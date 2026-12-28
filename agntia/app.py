import copy
import hmac
import json
import os
import shutil
import time
import uuid
from typing import Any
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi import Response
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import Field

import re

from . import analysis, audio, captions as caption_tools, director, jobs, materials, media, providers, speech, storage, timing
from .models import Plan, Settings, StrictModel, captions_to_subtitles, slice_plan, validate_plan, validate_settings

app = FastAPI(title="Agntia-video", version="0.4.0")
STATIC = Path(__file__).parent / "static"


@app.middleware("http")
async def authenticate(request: Request, call_next):
    token = os.getenv("AGNTIA_ACCESS_TOKEN", "")
    if request.url.path.startswith("/api/") and request.url.path != "/api/login":
        supplied = request.cookies.get("agntia_token", "") or request.headers.get("authorization", "").removeprefix("Bearer ")
        if token and not hmac.compare_digest(supplied.encode(), token.encode()):
            return JSONResponse({"detail": "Introduce el token de acceso del servidor"}, status_code=401)
        # A server without a token must never accept remote clients.
        if not token and request.client and request.client.host not in ("127.0.0.1", "::1", "testclient"):
            return JSONResponse({"detail": "Configura AGNTIA_ACCESS_TOKEN para acceso remoto"}, status_code=403)
    origin = request.headers.get("origin")
    if request.method not in ("GET", "HEAD", "OPTIONS") and origin and origin != str(request.base_url).rstrip("/"):
        return JSONResponse({"detail": "Origen no permitido"}, status_code=403)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "same-origin"
    response.headers["Content-Security-Policy"] = "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; media-src 'self' blob:; connect-src 'self'; frame-ancestors 'none'"
    return response


@app.exception_handler(ValueError)
async def value_error(request, exc):
    return JSONResponse({"detail": str(exc)}, status_code=400)


@app.exception_handler(FileNotFoundError)
async def missing(request, exc):
    return JSONResponse({"detail": "No se ha encontrado el proyecto o archivo"}, status_code=404)


@app.exception_handler(storage.RevisionConflict)
async def revision_conflict(request, exc):
    return JSONResponse({"detail": "El proyecto ha cambiado. Lee la versión actual antes de editar.", "error": "revision"}, status_code=409)


@app.exception_handler(storage.LaterChanges)
async def later_changes(request, exc):
    return JSONResponse({"detail": "Hay cambios posteriores a ese encargo. Confirma si quieres perderlos.", "error": "later_changes"}, status_code=409)


GROUP_ID = re.compile(r"^[a-zA-Z0-9_-]{1,80}$")
TOOL_ID = re.compile(r"^[a-z_]{1,40}$")


def change_meta(request: Request | None) -> tuple[str | None, str, str]:
    """Grupo y autor del cambio desde cabeceras validadas; sin ellas, persona."""
    if request is None:
        return None, "person", "edit"
    group = request.headers.get("x-change-group", "")
    actor = request.headers.get("x-change-actor", "")
    tool = request.headers.get("x-change-tool", "")
    return (group if GROUP_ID.fullmatch(group) else None,
            actor if actor in ("agent", "person") else "person",
            tool if TOOL_ID.fullmatch(tool) else "edit")


class Login(StrictModel):
    token: str = Field(max_length=500)


@app.post("/api/login")
def login(data: Login, request: Request):
    token = os.getenv("AGNTIA_ACCESS_TOKEN", "")
    if not token or not hmac.compare_digest(data.token.encode(), token.encode()):
        raise HTTPException(401, "Token incorrecto")
    response = JSONResponse({"ok": True})
    response.set_cookie("agntia_token", data.token, httponly=True, samesite="strict", secure=request.url.scheme == "https", max_age=86400)
    return response


@app.get("/api/status")
def status():
    return {"providers": providers.available(), "live_editor": 3, "vision": bool(providers.available().get("gemini")), "styles": [{"key": k, **v} for k, v in director.STYLES.items()], "brand": director.read_brand(), "face_detector": analysis.CASCADE.is_file(), "captions": caption_tools.active().available(), "ffmpeg": bool(shutil.which("ffmpeg") and shutil.which("ffprobe")), "audio": audio.capabilities(), "inbox": str(storage.INBOX)}


@app.get("/api/openapi.json", include_in_schema=False)
def agent_openapi():
    return app.openapi()


@app.get("/api/projects")
def projects():
    values = []
    for path in sorted((storage.DATA / "projects").glob("*/project.json"), key=lambda item: item.stat().st_mtime, reverse=True):
        p = storage.read(path.parent.name)
        values.append({"id": p["id"], "name": p["name"], "updated_at": path.stat().st_mtime})
    return values


class NewProject(StrictModel):
    name: str = Field(min_length=1, max_length=100)


@app.post("/api/projects")
def create(data: NewProject):
    return storage.create(data.name.strip() or "Mi podcast")


@app.get("/api/projects/{pid}")
def project(pid: str):
    p = storage.read(pid)
    materials.ensure(pid, p)
    return storage.read(pid)


class ProjectEdit(StrictModel):
    revision: int
    settings: Settings
    plan: Plan
    briefing: str = Field(max_length=20000)


def with_bound_captions(current: dict, incoming: dict) -> dict:
    """Lo que va ligado al montaje no se pierde ni se descoloca al cambiar los cortes."""
    if incoming["segments"] != current["segments"] and incoming["overlays"] == current["overlays"]:
        incoming = {**incoming, "overlays": timing.follow_overlays(current, incoming)}
    if (current.get("subtitles") is None and incoming.get("subtitles") is None
            and current.get("captions") and incoming.get("captions") is None):
        converted = captions_to_subtitles(Plan.model_validate(current))
        if converted:
            incoming = {**incoming, "subtitles": converted}
    return incoming


@app.put("/api/projects/{pid}")
def save(pid: str, data: ProjectEdit, request: Request):
    group, actor, tool = change_meta(request)
    with storage.LOCK:
        p = storage.read(pid)
        if data.revision != p["revision"]:
            raise HTTPException(409, "El proyecto ha cambiado. Recárgalo antes de guardar.")
        before_plan, before_settings = copy.deepcopy(p["plan"]), copy.deepcopy(p["settings"])
        incoming = with_bound_captions(p["plan"], data.plan.model_dump())
        validate_plan(Plan.model_validate(incoming), p["assets"])
        validate_settings(data.settings, p["assets"])
        if data.settings.voice_enhancement == "ai" and not audio.capabilities()["voice_ai"]:
            raise ValueError("Tu FFmpeg no incluye arnndn o falta el modelo RNNoise. Usa limpieza clásica o instala FFmpeg con arnndn.")
        p.update(settings=data.settings.model_dump(), plan=incoming, briefing=data.briefing, revision=p["revision"] + 1)
        storage.record(p, before_plan, before_settings, actor=actor, tool=tool, group=group)
        storage.write(p)
    return p


class ProjectPatch(StrictModel):
    revision: int
    briefing: str | None = Field(default=None, max_length=20000)
    settings: dict[str, Any] | None = None
    plan: Plan | None = None


@app.patch("/api/projects/{pid}")
def patch_project(pid: str, data: ProjectPatch, request: Request):
    """Apply partial settings atomically, without losing another editor's changes."""
    group, actor, tool = change_meta(request)
    with storage.LOCK:
        p = storage.read(pid)
        if data.revision != p["revision"]:
            raise HTTPException(409, "El proyecto ha cambiado. Lee la versión actual antes de editar.")
        before_plan, before_settings = copy.deepcopy(p["plan"]), copy.deepcopy(p["settings"])
        settings = copy.deepcopy(p["settings"])
        if data.settings is not None:
            for key, value in data.settings.items():
                if key == "music" and isinstance(value, dict):
                    settings["music"].update(value)
                elif key == "caption_style" and isinstance(value, dict):
                    settings["caption_style"].update(value)
                else:
                    settings[key] = value
        validated = validate_settings(Settings.model_validate(settings), p["assets"])
        if validated.voice_enhancement == "ai" and not audio.capabilities()["voice_ai"]:
            raise ValueError("La mejora RNNoise no está disponible en este servidor")
        incoming = None
        if data.plan is not None:
            incoming = with_bound_captions(p["plan"], data.plan.model_dump())
            validate_plan(Plan.model_validate(incoming), p["assets"])
        if incoming is not None:
            p["plan"] = incoming
        if data.briefing is not None:
            p["briefing"] = data.briefing
        p["settings"] = validated.model_dump()
        p["revision"] += 1
        storage.record(p, before_plan, before_settings, actor=actor, tool=tool, group=group)
        storage.write(p)
    return p


def register(pid: str, path: Path, name: str):
    try:
        metadata = media.probe(path)
        sha = storage.fingerprint(path)
        with storage.LOCK:
            p = storage.read(pid)
            existing = next((a for a in p["assets"] if a["sha256"] == sha), None)
            if existing:
                path.unlink()
                return existing
            asset = {"id": uuid.uuid4().hex, "name": name, "stored_name": path.name, "sha256": sha,
                     "role": "image" if metadata.get("is_image") else "dialogue" if metadata["has_audio"] else "broll", **metadata,
                     "prepared": materials.pending_for(metadata)}
            p["assets"].append(asset)
            p["revision"] += 1
            storage.write(p)
        # Material ligero en la cola de fondo: no retrasa ni bloquea la subida.
        materials.schedule(pid, asset["id"])
        return asset
    except Exception:
        path.unlink(missing_ok=True)
        raise


@app.post("/api/projects/{pid}/upload")
def upload(pid: str, file: UploadFile = File(...)):
    storage.read(pid)
    name = (file.filename or "archivo").replace("\\", "/").split("/")[-1]
    suffix = Path(name).suffix.lower()
    if suffix not in media.EXTENSIONS:
        raise ValueError("Formato no admitido. Usa vídeo, audio o una imagen (MP4, MOV, WAV, MP3, PNG, JPG…).")
    directory = storage.project_dir(pid) / "media"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{uuid.uuid4().hex}{suffix}"
    limit = float(os.getenv("AGNTIA_MAX_UPLOAD_GB", "10")) * 1024 ** 3
    try:
        size = 0
        with path.open("wb") as target:
            while chunk := file.file.read(1024 * 1024):
                size += len(chunk)
                if size > limit:
                    raise ValueError("El archivo supera AGNTIA_MAX_UPLOAD_GB")
                target.write(chunk)
        return register(pid, path, name)
    except Exception:
        path.unlink(missing_ok=True)
        raise
    finally:
        file.file.close()


@app.post("/api/projects/{pid}/import-inbox")
def import_inbox(pid: str):
    storage.read(pid)
    def work(progress):
        storage.INBOX.mkdir(parents=True, exist_ok=True)
        directory = storage.project_dir(pid) / "media"
        directory.mkdir(parents=True, exist_ok=True)
        count = 0
        for path in sorted(storage.INBOX.iterdir()):
            if path.is_symlink() or not path.is_file() or path.suffix.lower() not in media.EXTENSIONS:
                continue
            progress(f"Importando {path.name}")
            if path.stat().st_size > float(os.getenv("AGNTIA_MAX_UPLOAD_GB", "10")) * 1024 ** 3:
                raise ValueError(f"{path.name} supera el límite por archivo")
            target = directory / f"{uuid.uuid4().hex}{path.suffix.lower()}"
            shutil.copyfile(path, target)
            register(pid, target, path.name)
            count += 1
        return {"imported": count}
    return jobs.submit(pid, "import", work)


class NewUpload(StrictModel):
    name: str = Field(min_length=1, max_length=300)
    size: int = Field(gt=0)


PIECE = 8 * 1024 * 1024


def upload_files(pid: str, uid: str):
    storage.read(pid)
    directory = storage.project_dir(pid) / "uploads"
    return directory / f"{storage.identifier(uid)}.part", directory / f"{uid}.json"


@app.post("/api/projects/{pid}/uploads")
def start_upload(pid: str, data: NewUpload):
    """Upload in pieces: a phone that loses the connection continues where it was."""
    name = data.name.replace("\\", "/").split("/")[-1]
    if Path(name).suffix.lower() not in media.EXTENSIONS:
        raise ValueError("Formato no admitido. Usa vídeo, audio o una imagen (MP4, MOV, WAV, MP3, PNG, JPG…).")
    if data.size > float(os.getenv("AGNTIA_MAX_UPLOAD_GB", "10")) * 1024 ** 3:
        raise ValueError("El archivo supera AGNTIA_MAX_UPLOAD_GB")
    uid = uuid.uuid4().hex
    part, info = upload_files(pid, uid)
    part.parent.mkdir(parents=True, exist_ok=True)
    for old in part.parent.iterdir():
        if time.time() - old.stat().st_mtime > 86400:
            old.unlink(missing_ok=True)
    if shutil.disk_usage(part.parent).free < data.size + 5 * 1024 ** 3:
        raise ValueError("No queda espacio suficiente en el servidor")
    info.write_text(json.dumps({"name": name, "size": data.size}), encoding="utf-8")
    part.touch()
    return {"id": uid, "received": 0, "piece": PIECE}


@app.get("/api/projects/{pid}/uploads/{uid}")
def upload_state(pid: str, uid: str):
    part, _ = upload_files(pid, uid)
    return {"id": uid, "received": part.stat().st_size, "piece": PIECE}


@app.put("/api/projects/{pid}/uploads/{uid}/{offset}")
async def upload_piece(pid: str, uid: str, offset: int, request: Request):
    part, info = upload_files(pid, uid)
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > PIECE:
            raise HTTPException(413, "Trozo demasiado grande")
    def save():
        with storage.LOCK:
            data, received = json.loads(info.read_text(encoding="utf-8")), part.stat().st_size
            if offset != received or not body or received + len(body) > data["size"]:
                # A repeated piece is not written twice; the client continues from `received`.
                raise HTTPException(409, f"received={received}")
            with part.open("ab") as target:
                target.write(body)
            if received + len(body) < data["size"]:
                return {"id": uid, "received": received + len(body), "piece": PIECE}
            directory = storage.project_dir(pid) / "media"
            directory.mkdir(parents=True, exist_ok=True)
            path = directory / f"{uuid.uuid4().hex}{Path(data['name']).suffix.lower()}"
            part.replace(path)
            info.unlink(missing_ok=True)
        return {"id": uid, "received": data["size"], "asset": register(pid, path, data["name"])}
    return await run_in_threadpool(save)


class SilenceRequest(StrictModel):
    revision: int
    threshold: float = Field(default=-35, ge=-70, le=-10)
    minimum: float = Field(default=0.6, ge=0.2, le=10)
    padding: float = Field(default=0.12, ge=0, le=1)


@app.post("/api/projects/{pid}/remove-silences")
def remove_silences(pid: str, data: SilenceRequest, request: Request):
    group, actor, tool = change_meta(request)
    snapshot = storage.read(pid)
    if snapshot["revision"] != data.revision:
        raise HTTPException(409, "El proyecto ha cambiado. Lee la versión actual antes de editar.")
    def work(progress):
        plan, removed = audio.without_silences(snapshot, data.threshold, data.minimum, data.padding, progress)
        with storage.LOCK:
            p = storage.read(pid)
            if p["revision"] != snapshot["revision"]:
                raise ValueError("El proyecto cambió mientras se buscaban silencios. Vuelve a intentarlo.")
            before_plan, before_settings = copy.deepcopy(p["plan"]), copy.deepcopy(p["settings"])
            p["plan"] = plan.model_dump()
            p["revision"] += 1
            storage.record(p, before_plan, before_settings, actor=actor, tool=tool if tool != "edit" else "remove_silences", group=group)
            storage.write(p)
        return {"removed_seconds": round(removed, 1), "cuts": len(plan.segments), "revision": p["revision"]}
    return jobs.submit(pid, "silences", work)


@app.post("/api/projects/{pid}/undo")
def undo_edit(pid: str):
    p = storage.undo(pid)
    if p is None:
        raise HTTPException(409, "No hay nada que deshacer")
    return p


@app.get("/api/projects/{pid}/assets/{aid}/frames/{second}")
def source_frame(pid: str, aid: str, second: float):
    p = storage.read(pid)
    a = next((a for a in p["assets"] if a["id"] == aid), None)
    if not a or not 0 <= second < 86400:
        raise HTTPException(404, "Archivo no encontrado")
    return FileResponse(media.frame(p, a, second), media_type="image/jpeg")


@app.get("/api/projects/{pid}/live")
def live(pid: str):
    """What an editor on screen needs to follow the work of an agent."""
    p = storage.read(pid)
    materials.ensure(pid, p)
    p = storage.read(pid)
    return {"project": {k: v for k, v in p.items() if k not in ("messages", "beat_undo", "changes")},
            "live_editor": 3, "captions_ready": caption_tools.active().available(), "can_undo": storage.can_undo(pid), "jobs": jobs.list_jobs(pid)[:12]}


class AssetRole(StrictModel):
    role: Literal["dialogue", "avatar", "broll", "audio", "music", "image"]


@app.patch("/api/projects/{pid}/assets/{aid}")
def asset_role(pid: str, aid: str, data: AssetRole):
    with storage.LOCK:
        p = storage.read(pid)
        asset = next((a for a in p["assets"] if a["id"] == aid), None)
        if not asset:
            raise HTTPException(404, "Archivo no encontrado")
        asset["role"] = data.role
        p["revision"] += 1
        storage.write(p)
    return asset


@app.get("/api/projects/{pid}/assets/{aid}/media")
def source_media(pid: str, aid: str):
    p = storage.read(pid)
    a = next((a for a in p["assets"] if a["id"] == aid), None)
    if not a:
        raise HTTPException(404, "Archivo no encontrado")
    return FileResponse(storage.asset_path(pid, a))


@app.get("/api/projects/{pid}/assets/{aid}/thumbnail")
def source_thumbnail(pid: str, aid: str):
    p = storage.read(pid)
    a = next((a for a in p["assets"] if a["id"] == aid), None)
    if not a:
        raise HTTPException(404, "Archivo no encontrado")
    return FileResponse(media.thumbnail(p, a), media_type="image/png")


@app.post("/api/projects/{pid}/analyze")
def analyze(pid: str):
    p = storage.read(pid)
    if not providers.available()["gemini"]:
        raise ValueError("Gemini pendiente de configurar. Añade la clave al .env y reinicia.")
    if not p["assets"]:
        raise ValueError("Carga archivos antes de analizar")
    def work(progress):
        for asset in p["assets"]:
            if asset.get("is_image") or asset["role"] == "music" or asset["id"] == p["settings"]["music"]["asset_id"]:
                continue
            analysis = providers.analyze(p, asset, progress)
            with storage.LOCK:
                current = storage.read(pid)
                next(a for a in current["assets"] if a["id"] == asset["id"])["analysis"] = analysis
                current["revision"] += 1
                storage.write(current)
    return jobs.submit(pid, "analysis", work)


@app.post("/api/projects/{pid}/assets/{aid}/beats")
def detect_music_beats(pid: str, aid: str):
    p = storage.read(pid)
    asset = next((a for a in p["assets"] if a["id"] == aid), None)
    if not asset or not asset["has_audio"]:
        raise ValueError("Selecciona un archivo que tenga audio")
    def work(progress):
        result = audio.detect_beats(p, asset, progress)
        with storage.LOCK:
            current = storage.read(pid)
            next(a for a in current["assets"] if a["id"] == aid)["beats"] = result
            current["revision"] += 1
            storage.write(current)
        return {"beat_count": len(result["times"]), "bpm": result["bpm"]}
    return jobs.submit(pid, "beats", work)


class BeatSnapRequest(StrictModel):
    revision: int
    tolerance: float = Field(default=0.2, gt=0, le=1)
    minimum: float = Field(default=0.5, ge=0.2, le=10)


@app.post("/api/projects/{pid}/snap-beats")
def snap_music_beats(pid: str, data: BeatSnapRequest, request: Request):
    group, actor, tool = change_meta(request)
    with storage.LOCK:
        p = storage.read(pid)
        if p["revision"] != data.revision:
            raise HTTPException(409, "El proyecto ha cambiado. Recárgalo antes de ajustar los beats.")
        plan, changed = audio.snap_to_beats(p, data.tolerance, data.minimum)
        if changed:
            before = copy.deepcopy(p["plan"])
            p["plan"] = plan.model_dump()
            p["beat_undo"] = {"before": before, "after": copy.deepcopy(p["plan"])}
            p["revision"] += 1
            storage.record(p, before, p["settings"], actor=actor, tool=tool if tool != "edit" else "match_beats", group=group)
            storage.write(p)
    return {"project": p, "changed": changed}


class UndoBeatsRequest(StrictModel):
    revision: int


@app.post("/api/projects/{pid}/undo-beats")
def undo_music_beats(pid: str, data: UndoBeatsRequest):
    with storage.LOCK:
        p = storage.read(pid)
        undo = p.get("beat_undo")
        same = undo and Plan.model_validate(undo["after"]).model_dump() == p["plan"]
        if data.revision != p["revision"] or not same:
            raise HTTPException(409, "El montaje cambió o no hay un ajuste de beats que deshacer")
        before = p["plan"]
        p["plan"] = Plan.model_validate(undo["before"]).model_dump()
        p.pop("beat_undo")
        p["revision"] += 1
        storage.record(p, before, p["settings"], tool="undo_beats")
        storage.write(p)
    return p


class ChatMessage(StrictModel):
    message: str = Field(min_length=1, max_length=10000)


@app.post("/api/projects/{pid}/chat")
def chat(pid: str, data: ChatMessage):
    snapshot = storage.read(pid)
    if not providers.available()["deepseek"]:
        raise ValueError("DeepSeek pendiente de configurar. Puedes escribir el briefing y editar cortes manualmente.")
    def work(progress):
        progress("El agente está revisando tu briefing y el montaje")
        answer = providers.chat(snapshot, data.message)
        with storage.LOCK:
            p = storage.read(pid)
            if p["revision"] != snapshot["revision"]:
                raise ValueError("El proyecto cambió durante la respuesta. Envía tu indicación de nuevo.")
            p["briefing"] = answer["briefing"]
            before = copy.deepcopy(p["plan"])
            if answer.get("plan") is not None:
                p["plan"] = with_bound_captions(before, Plan.model_validate(answer["plan"]).model_dump())
            p["messages"] += [{"role": "user", "content": data.message}, {"role": "assistant", "content": answer["reply"]}]
            p["revision"] += 1
            storage.record(p, before, p["settings"], actor="agent", tool="chat")
            storage.write(p)
        return {"reply": answer["reply"]}
    return jobs.submit(pid, "chat", work)


class RenderRequest(StrictModel):
    mode: Literal["preview", "export"] = "preview"
    format: Literal["horizontal", "vertical", "square"] | None = None


@app.post("/api/projects/{pid}/render")
def render(pid: str, data: RenderRequest):
    p = copy.deepcopy(storage.read(pid))
    plan = validate_plan(Plan.model_validate(p["plan"]), p["assets"])
    if not plan.segments:
        raise ValueError("Añade cortes al montaje antes de previsualizar")
    def work(progress):
        group = uuid.uuid4().hex
        directory = storage.project_dir(pid) / "renders" / group
        outputs = []
        variants = [("podcast", plan, media.is_vertical(p, plan), 0)] + [(f"clip-{n:02d}", slice_plan(plan, c.start, c.end), True, c.start) for n, c in enumerate(plan.clips, 1)]
        for label, variant, vertical, timeline_start in variants:
            square = data.format == "square" and label == "podcast"
            if data.format and label == "podcast":
                vertical = data.format == "vertical" or (data.format == "auto" and vertical)
            stage = f"{'Previsualizando' if data.mode == 'preview' else 'Exportando'} {label}"
            progress(stage)
            cues = None
            language = p["settings"]["subtitles"]
            if language != "off":
                cues = media.timeline_cues(p, variant)
                if not cues and variant.captions != [] and variant.subtitles is None:
                    raise ValueError("No hay transcripción para subtitular. Analiza los audios o selecciona sin subtítulos.")
                if cues and language != "original":
                    cues = providers.translate(cues, language)
            target = directory / f"{label}.mp4"
            media.render(p, variant, target, vertical=vertical, preview=data.mode == "preview", cues=cues, timeline_start=timeline_start, clip=label != "podcast", square=square,
                         progress=lambda step, stage=stage: progress(f"{stage} · {step}"))
            outputs.append({"name": label, "url": f"/api/projects/{pid}/renders/{group}/{target.name}",
                            "srt": f"/api/projects/{pid}/renders/{group}/{label}.srt" if cues else None,
                            "ass": f"/api/projects/{pid}/renders/{group}/{label}.ass" if cues else None})
        if data.mode == "preview":
            storage.cleanup_previews(pid, group)
        return {"outputs": outputs, "revision": p["revision"], "mode": data.mode}
    return jobs.submit(pid, data.mode, work)


@app.get("/api/projects/{pid}/jobs")
def project_jobs(pid: str):
    storage.read(pid)
    return jobs.list_jobs(pid)


@app.get("/api/projects/{pid}/jobs/{jid}")
def project_job(pid: str, jid: str):
    storage.read(pid)
    return jobs.get_job(pid, jid)


@app.get("/api/projects/{pid}/renders/{group}/{filename}")
def output(pid: str, group: str, filename: str):
    storage.read(pid)
    storage.identifier(group)
    if filename != "podcast.mp4" and filename != "podcast.srt" and filename != "podcast.ass" and not re.fullmatch(r"clip-\d{2}\.(mp4|srt|ass)", filename):
        raise HTTPException(404, "Exportación no encontrada")
    path = storage.project_dir(pid) / "renders" / group / filename
    if not path.is_file():
        raise HTTPException(404, "Exportación no encontrada")
    return FileResponse(path)


def ranged_file(path: Path, media_type: str, request: Request):
    size = path.stat().st_size
    headers = {"accept-ranges": "bytes", "cache-control": "private, max-age=3600"}
    if size == 0:
        return Response(content=b"", media_type=media_type, headers=headers)
    start, end, status = 0, size - 1, 200
    header = request.headers.get("range")
    if header:
        found = re.fullmatch(r"bytes=(\d{0,15})-(\d{0,15})", header.strip())
        if not found or (not found.group(1) and not found.group(2)):
            raise HTTPException(416, "Rango no válido", headers={"Content-Range": f"bytes */{size}"})
        if found.group(1):
            start = int(found.group(1))
            end = int(found.group(2)) if found.group(2) else size - 1
        else:
            start = max(0, size - int(found.group(2)))
        if start >= size or end < start:
            raise HTTPException(416, "Rango no válido", headers={"Content-Range": f"bytes */{size}"})
        end = min(end, size - 1)
        status = 206
        headers["content-range"] = f"bytes {start}-{end}/{size}"
    length = end - start + 1
    headers["content-length"] = str(length)

    def chunks():
        with path.open("rb") as handle:
            handle.seek(start)
            left = length
            while left > 0:
                data = handle.read(min(65536, left))
                if not data:
                    break
                left -= len(data)
                yield data

    return StreamingResponse(chunks(), status_code=status, media_type=media_type, headers=headers)


@app.get("/api/projects/{pid}/assets/{aid}/preview/{kind}")
def asset_preview(pid: str, aid: str, kind: str, request: Request):
    """Solo material ligero del montaje: copia, onda o tira. La clave del motor va en el puente."""
    p = storage.read(pid)
    storage.identifier(aid)
    if kind not in materials.KINDS:
        raise HTTPException(404, "Material no encontrado")
    asset = next((a for a in p["assets"] if a["id"] == aid), None)
    if not asset:
        raise HTTPException(404, "Archivo no encontrado")
    if kind == "image" and not asset.get("is_image"):
        raise HTTPException(404, "Material no encontrado")
    path = materials.material_path(pid, aid, kind)
    if not path.is_file() or (asset.get("prepared", {}).get(kind) != "ready"):
        raise HTTPException(404, "Material no preparado")
    return ranged_file(path, {"proxy": "video/mp4", "wave": "application/octet-stream", "strip": "image/jpeg", "image": "image/png"}[kind], request)


@app.get("/api/projects/{pid}/changes")
def project_changes(pid: str, after: int = 0):
    storage.read(pid)
    if after < 0:
        raise ValueError("Cursor no válido")
    return storage.changes_since(pid, after)


class GroupRevision(StrictModel):
    revision: int
    force: bool = False


@app.post("/api/projects/{pid}/changes/{group}/apply")
def apply_changes(pid: str, group: str, data: GroupRevision):
    if not GROUP_ID.fullmatch(group):
        raise HTTPException(404, "Cambio no encontrado")
    try:
        return storage.apply_group(pid, group, data.revision)
    except ValueError as exc:
        raise HTTPException(404, str(exc) or "Cambio no encontrado")


@app.post("/api/projects/{pid}/changes/{group}/undo")
def undo_changes(pid: str, group: str, data: GroupRevision):
    if not GROUP_ID.fullmatch(group):
        raise HTTPException(404, "Cambio no encontrado")
    try:
        return storage.undo_group(pid, group, data.revision, data.force)
    except ValueError as exc:
        raise HTTPException(404, str(exc) or "Cambio no encontrado")


class CaptionRequest(StrictModel):
    language: Literal["auto", "es", "en", "fr"] = "es"
    asset: str | None = None


@app.post("/api/projects/{pid}/captions")
def make_captions(pid: str, data: CaptionRequest, request: Request):
    """Transcribe con tiempo por palabra y coloca subtitulos por tandas (cola principal)."""
    group, actor, _ = change_meta(request)
    p = storage.read(pid)
    if data.asset:
        storage.identifier(data.asset)
        asset = next((a for a in p["assets"] if a["id"] == data.asset), None)
    else:
        asset = None
    # Sin archivo concreto: todas las voces que suenan en el montaje, por orden.
    used = [asset["id"]] if asset else list(dict.fromkeys(s["audio_id"] or s["asset_id"] for s in p["plan"]["segments"]))
    voices = [a["id"] for aid in used for a in p["assets"] if a["id"] == aid and a["has_audio"] and a["role"] != "music"]
    if not voices:
        raise ValueError("No hay ningún archivo con voz para transcribir")
    if not caption_tools.active().available():
        raise ValueError(caption_tools.UNAVAILABLE)
    run_group = group or uuid.uuid4().hex

    def work(progress):
        results = [caption_tools.transcribe_project(pid, aid, data.language, run_group, actor, "captions", progress) for aid in voices]
        return {**results[-1], "added": sum(r["added"] for r in results), "blocks": sum(r["blocks"] for r in results)}

    return jobs.submit(pid, "captions", work)


@app.delete("/api/projects/{pid}")
def remove_project(pid: str):
    storage.delete_project(pid)
    return {"deleted": True, "id": pid}


@app.post("/api/projects/{pid}/cancel")
def cancel_project(pid: str):
    storage.read(pid)
    return {"requested": True, "cancelled": jobs.cancel(pid)}



# ---------------------------------------------------------------- estilo guapo: marca, ficha, vision, limpieza, polish, cortos

@app.get("/api/brand")
def get_brand():
    return {"brand": director.read_brand(), "styles": [{"key": k, **v} for k, v in director.STYLES.items()]}


@app.put("/api/brand")
def put_brand(data: dict[str, Any]):
    return {"brand": director.write_brand(data)}


@app.post("/api/brand/logo")
def upload_brand_logo(file: UploadFile = File(...)):
    limit = 5 * 1024 * 1024
    content = file.file.read(limit + 1)
    file.file.close()
    if len(content) > limit:
        raise ValueError("El logo no puede pasar de 5 MB")
    return {"brand": director.save_brand_logo(file.filename or "logo.png", content)}


@app.get("/api/brand/logo")
def get_brand_logo():
    path = director.brand_logo_path()
    if not path:
        raise FileNotFoundError("logo")
    return FileResponse(path)


@app.get("/api/projects/{pid}/assets/{aid}/film")
def asset_film(pid: str, aid: str):
    p = storage.read(pid)
    asset = next((a for a in p["assets"] if a["id"] == aid), None)
    if not asset:
        raise HTTPException(404, "Archivo no encontrado")
    return analysis.film(p, asset)


@app.post("/api/projects/{pid}/assets/{aid}/film")
def build_film(pid: str, aid: str):
    p = storage.read(pid)
    asset = next((a for a in p["assets"] if a["id"] == aid), None)
    if not asset:
        raise HTTPException(404, "Archivo no encontrado")
    def work(progress):
        return {"film": analysis.film(p, asset, progress)}
    return jobs.submit(pid, "film", work, lane="background", dedupe=f"film:{aid}")


class SeeRequest(StrictModel):
    start: float = Field(default=0, ge=0)
    end: float | None = Field(default=None, ge=0)


@app.post("/api/projects/{pid}/see")
def see_video(pid: str, data: SeeRequest):
    p = storage.read(pid)
    plan = validate_plan(Plan.model_validate(p["plan"]), p["assets"])
    return director.see(p, plan, data.start, data.end)


class CleanSpeechRequest(StrictModel):
    revision: int
    level: Literal["suave", "normal", "fuerte"] = "suave"
    apply: bool = False


@app.post("/api/projects/{pid}/clean-speech")
def clean_speech(pid: str, data: CleanSpeechRequest, request: Request):
    group, actor, tool = change_meta(request)
    with storage.LOCK:
        p = storage.read(pid)
        if p["revision"] != data.revision:
            raise HTTPException(409, "El proyecto ha cambiado. Lee la versión actual antes de editar.")
        return speech.clean(p, data.level, data.apply, group, actor, tool or "clean_speech")


class AutoZoomRequest(StrictModel):
    revision: int
    style: Literal["dynamic", "elegant", "interview", "ad"] = "dynamic"


@app.post("/api/projects/{pid}/auto-zoom")
def zoom_auto(pid: str, data: AutoZoomRequest, request: Request):
    group, actor, tool = change_meta(request)
    with storage.LOCK:
        p = storage.read(pid)
        if p["revision"] != data.revision:
            raise HTTPException(409, "El proyecto ha cambiado. Lee la versión actual antes de editar.")
        before_plan, before_settings = copy.deepcopy(p["plan"]), copy.deepcopy(p["settings"])
        plan, changed, notes = director.auto_zoom(p, data.style)
        if changed:
            p["plan"] = plan.model_dump()
            p["revision"] += 1
            storage.record(p, before_plan, before_settings, actor=actor, tool=tool if tool != "edit" else "auto_zoom", group=group)
            storage.write(p)
        return {"changed": changed, "notes": notes, "revision": p["revision"]}


class PolishRequest(StrictModel):
    revision: int | None = None
    style: Literal["dynamic", "elegant", "interview", "ad"] = "dynamic"
    duration: Literal[30, 60, 90] | None = None
    format: Literal["horizontal", "vertical", "auto"] | None = None


@app.post("/api/projects/{pid}/polish")
def polish_video(pid: str, data: PolishRequest, request: Request):
    group, actor, _ = change_meta(request)
    p = storage.read(pid)
    if data.revision is not None and data.revision != p["revision"]:
        raise HTTPException(409, "El proyecto ha cambiado. Lee la versión actual antes de editar.")
    run_group = group or uuid.uuid4().hex
    snapshot_revision = p["revision"]
    def work(progress):
        return director.polish(pid, data.style, float(data.duration) if data.duration else None, data.format,
                               run_group, actor, progress)
    return jobs.submit(pid, "polish", work)


class ShortPick(StrictModel):
    start: float = Field(ge=0)
    end: float = Field(gt=0)
    title: str | None = Field(default=None, max_length=120)
    text: str | None = Field(default=None, max_length=4000)


class ShortsRequest(StrictModel):
    revision: int | None = None
    picks: list[ShortPick] = Field(min_length=1, max_length=8)


@app.get("/api/projects/{pid}/shorts")
def shorts_list(pid: str, count: int | None = None):
    p = storage.read(pid)
    if count is not None and not 3 <= count <= 8:
        raise ValueError("Pide entre 3 y 8 cortos.")
    return director.propose_shorts(p, Plan.model_validate(p["plan"]), count)


@app.post("/api/projects/{pid}/shorts")
def shorts_create(pid: str, data: ShortsRequest):
    p = storage.read(pid)
    if data.revision is not None and data.revision != p["revision"]:
        raise HTTPException(409, "El proyecto ha cambiado. Lee la versión actual antes de editar.")
    made = director.create_shorts(p, [pick.model_dump() for pick in data.picks])
    return {"projects": made}


@app.get("/api/projects/{pid}/covers")
def covers_list(pid: str):
    p = storage.read(pid)
    return director.propose_covers(p, Plan.model_validate(p["plan"]))


@app.get("/api/projects/{pid}/covers/{index}.png")
def cover_file(pid: str, index: int):
    if index < 0 or index > 2:
        raise HTTPException(404, "Portada no encontrada")
    p = storage.read(pid)
    plan = validate_plan(Plan.model_validate(p["plan"]), p["assets"])
    return FileResponse(director.cover_image(p, plan, index), media_type="image/png")


@app.get("/api/projects/{pid}/texts")
def publish_texts(pid: str):
    p = storage.read(pid)
    return director.publish_texts(p, Plan.model_validate(p["plan"]))


@app.get("/api/projects/{pid}/vision")
def project_vision(pid: str):
    p = storage.read(pid)
    return {"vision": bool(p["settings"].get("vision")), "available": bool(providers.available().get("gemini")), "usage": providers.vision_usage()}

@app.get("/api/projects/{pid}/download-plan")
def download_plan(pid: str):
    p = storage.read(pid)
    return JSONResponse({k: p[k] for k in ("name", "briefing", "settings", "plan")}, headers={"Content-Disposition": 'attachment; filename="agntia-plan.json"'})


app.mount("/", StaticFiles(directory=STATIC, html=True), name="studio")
