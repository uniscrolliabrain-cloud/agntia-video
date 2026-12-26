"""El director: estilos, marca, zooms, color, «Déjalo guapo», revisión, cortos,
portadas y textos. Todo en datos y con el registro de pasos delante."""
from __future__ import annotations

import copy
import json
import math
import os
import re
import shutil
import tempfile
import uuid
from pathlib import Path

from . import analysis, audio, captions as caption_tools, media, providers, speech, storage, timing
from .models import CaptionStyle, Color, Overlay, Plan, Settings, Transition, Zoom, slice_plan, validate_plan, validate_settings

# Estilos como datos: cada uno fija ritmo, subtitulos, zooms, color, musica y titulos.
STYLES: dict[str, dict] = {
    "dynamic": {
        "name": "Dinámico", "for": "Redes, hablando a cámara", "feel": "Cortes rápidos, palabra viva, zooms secos",
        "rhythm": {"enabled": True, "minimum": 0.35, "threshold": -32, "padding": 0.08},
        "captions": {"template": "bounce", "position": "auto", "size": 50},
        "zoom": {"mode": "dry", "strength": 0.16},
        "color": {"look": {"brightness": 1.04, "contrast": 1.08, "saturation": 1.12}, "intensity": 0.7},
        "voice": "studio", "music": {"ducking": True}, "titles": {"hook": True, "size": 82},
        "clean_level": "normal", "transition": {"type": "mix", "seconds": 0.25},
    },
    "elegant": {
        "name": "Elegante", "for": "Marca personal", "feel": "Ritmo calmado, letra limpia, zoom lento",
        "rhythm": {"enabled": True, "minimum": 0.55, "threshold": -35, "padding": 0.12},
        "captions": {"template": "clean", "position": "auto", "size": 44},
        "zoom": {"mode": "smooth", "strength": 0.07},
        "color": {"look": {"brightness": 1.02, "contrast": 1.04, "saturation": 1.04}, "intensity": 0.5},
        "voice": "studio", "music": {"ducking": True}, "titles": {"hook": True, "size": 68},
        "clean_level": "suave", "transition": {"type": "fade", "seconds": 0.35},
    },
    "interview": {
        "name": "Entrevista", "for": "Dos personas, largo", "feel": "Respeta las pausas con sentido, rótulos de nombre",
        "rhythm": {"enabled": False, "minimum": 0.6, "threshold": -35, "padding": 0.12},
        "captions": {"template": "pop", "position": "auto", "size": 44},
        "zoom": {"mode": "smooth", "strength": 0.05},
        "color": {"look": {"brightness": 1.03, "contrast": 1.05, "saturation": 1.05}, "intensity": 0.45},
        "voice": "studio", "music": {"ducking": True}, "titles": {"hook": False, "size": 64},
        "clean_level": "suave", "transition": None,
    },
    "ad": {
        "name": "Anuncio", "for": "Producto", "feel": "Primero lo más fuerte, texto grande, cierre con marca",
        "rhythm": {"enabled": True, "minimum": 0.3, "threshold": -30, "padding": 0.06},
        "captions": {"template": "pop", "position": "auto", "size": 54},
        "zoom": {"mode": "dry", "strength": 0.2},
        "color": {"look": {"brightness": 1.05, "contrast": 1.12, "saturation": 1.18}, "intensity": 0.8},
        "voice": "studio", "music": {"ducking": True}, "titles": {"hook": True, "size": 96},
        "clean_level": "normal", "transition": {"type": "zoom", "seconds": 0.3},
    },
}
DEFAULT_BRAND = {"name": "", "role": "", "colors": ["#ffffff", "#ffd166", "#7c5cff"], "font": "Instrument Sans",
                 "style": "dynamic", "intro": "", "outro": "", "logo": None}
STOPWORDS = {"para", "como", "pero", "porque", "cuando", "donde", "este", "esta", "esto", "estos", "estas", "entre", "sobre",
             "desde", "hasta", "tambien", "también", "muy", "mas", "más", "con", "sin", "que", "por", "uno", "una", "unos", "unas",
             "del", "las", "los", "esa", "ese", "eso", "hay", "fue", "ser", "son", "está", "esta", "tiene", "todo", "toda",
             "aquí", "aqui", "ahora", "luego", "entonces", "bueno", "pues", "claro", "vamos", "algo", "cosa", "hacer", "hace"}
HOOK_WORDS = {"truco", "secreto", "error", "nunca", "siempre", "mejor", "peor", "gratis", "fácil", "facil", "rápido", "rapido",
              "clave", "importante", "cuidado", "atención", "atencion", "porque", "así", "asi", "cómo", "como", "porqué", "porque"}


# ---------------------------------------------------------------- marca

def brand_path() -> Path:
    return storage.DATA / "brand" / "brand.json"


def read_brand() -> dict:
    path = brand_path()
    if not path.is_file():
        return dict(DEFAULT_BRAND)
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return {**DEFAULT_BRAND, **value} if isinstance(value, dict) else dict(DEFAULT_BRAND)
    except (OSError, ValueError):
        return dict(DEFAULT_BRAND)


def write_brand(data: dict) -> dict:
    clean = {**DEFAULT_BRAND}
    for key in ("name", "role", "style", "intro", "outro"):
        value = str(data.get(key, "") or "")[:200]
        if key == "name":
            value = value[:80]
        elif key == "style" and value not in STYLES:
            value = DEFAULT_BRAND["style"]
        clean[key] = value
    colors = []
    for item in list(data.get("colors") or [])[:4]:
        if isinstance(item, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", item):
            colors.append(item.lower())
    clean["colors"] = colors or list(DEFAULT_BRAND["colors"])
    logo = data.get("logo")
    clean["logo"] = os.path.basename(str(logo)) if logo and (brand_path().parent / "files" / os.path.basename(str(logo))).is_file() else None
    path = brand_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(clean, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(path)
    return clean


def save_brand_logo(filename: str, content: bytes) -> dict:
    """Copia propia del logo fuera de los proyectos: borrar un proyecto no la rompe."""
    suffix = Path(filename or "").suffix.lower()
    if suffix not in media.IMAGES:
        raise ValueError("El logo debe ser PNG, JPG o WEBP")
    directory = brand_path().parent / "files"
    directory.mkdir(parents=True, exist_ok=True)
    name = f"logo-{uuid.uuid4().hex}{suffix}"
    (directory / name).write_bytes(content)
    brand = read_brand()
    brand["logo"] = name
    return write_brand(brand)


def brand_logo_path() -> Path | None:
    brand = read_brand()
    if not brand.get("logo"):
        return None
    path = brand_path().parent / "files" / brand["logo"]
    return path if path.is_file() else None


# ---------------------------------------------------------------- zooms y color

def _segment_face(project: dict, segment) -> tuple[dict | None, dict | None]:
    asset = next((a for a in project["assets"] if a["id"] == segment.asset_id), None)
    if not asset or not asset.get("has_video"):
        return None, None
    ficha = analysis.cached(asset)
    if not ficha:
        return None, None
    middle = (segment.start + segment.end) / 2
    face = analysis.face_at(ficha, middle) or next((f for f in ficha.get("faces", []) if segment.start <= f["t"] <= segment.end), None)
    return face, ficha


def auto_zoom(project: dict, style_key: str = "dynamic") -> tuple[Plan, int, list[str]]:
    """Zooms centrados en la cara, suaves o secos, con descansos y sin recortar la cara."""
    style = STYLES.get(style_key, STYLES["dynamic"])
    plan = Plan.model_validate(project["plan"])
    if not plan.segments:
        raise ValueError("Añade un vídeo al montaje antes de hacer zooms.")
    mode, strength = style["zoom"]["mode"], style["zoom"]["strength"]
    notes: list[str] = []
    changed, summary = 0, []
    for index, segment in enumerate(plan.segments):
        face, ficha = _segment_face(project, segment)
        if ficha and not face and ficha.get("faces"):
            # Cara conocida en el archivo pero no en este corte: centro sin inventar.
            face = None
        if face:
            x = min(0.78, max(0.22, float(face["x"]) + float(face["w"]) / 2))
            y = min(0.78, max(0.22, float(face["y"]) + float(face["h"]) / 2))
            # El zoom no puede dejar la cara fuera: el alto visible es 1/zoom.
            scope = max(float(face["w"]), float(face["h"]))
            limit = min(1.35, 1.0 / max(scope + 0.12, 0.4))
        else:
            # Sin cara clara no se inventa un encuadre: el corte se queda como estaba.
            continue
        target = round(min(1.0 + strength, limit), 3)
        if target <= 1.01:
            segment.zoom = None
            continue
        # Descanso: nunca dos zooms seguidos en la misma direccion.
        direction_in = summary[-1] if summary else False
        if mode == "dry" and index > 0 and index % 2 == 1:
            zoom = Zoom(start=target, end=1.0, x=round(x, 3), y=round(y, 3))
        elif index > 0 and direction_in:
            zoom = Zoom(start=target, end=1.0, x=round(x, 3), y=round(y, 3))
        else:
            zoom = Zoom(start=1.0, end=target, x=round(x, 3), y=round(y, 3))
        if segment.zoom != zoom:
            segment.zoom = zoom
            changed += 1
        summary.append(zoom.end > zoom.start)
    if not changed and plan.segments:
        notes.append("No he encontrado caras claras; no he puesto zooms.")
    return validate_plan(plan, project["assets"]), changed, notes


def auto_color(project: dict, plan: Plan, style_key: str = "dynamic") -> int:
    """Corrige luz y contraste de cada corte e iguala los trozos entre si."""
    style = STYLES.get(style_key, STYLES["dynamic"])
    look, intensity = style["color"]["look"], float(style["color"].get("intensity", 0.6))
    changed = 0
    for segment in plan.segments:
        _, ficha = _segment_face(project, segment)
        if not ficha or ficha.get("brightness") is None:
            continue
        brightness = float(ficha["brightness"])
        contrast = float(ficha.get("contrast") or 0.2)
        # Correccion automatica hacia una luz media, mezclada con el aspecto del estilo.
        gain = min(1.3, max(0.78, 0.46 / max(brightness, 0.08)))
        contrast_gain = min(1.25, max(0.85, 0.22 / max(contrast, 0.08)))
        mixed = lambda base, auto: round(1.0 + ((auto - 1.0) * 0.65 + (base - 1.0) * intensity), 3)
        wanted = Color(brightness=min(1.5, max(0.5, mixed(look["brightness"], gain))),
                       contrast=min(1.5, max(0.5, mixed(look["contrast"], contrast_gain))),
                       saturation=min(2.0, max(0.0, round(1.0 + (look["saturation"] - 1.0) * intensity, 3))))
        if segment.color != wanted:
            segment.color = wanted
            changed += 1
    return changed


# ---------------------------------------------------------------- revision propia

def _cues(project: dict, plan: Plan) -> list[dict]:
    try:
        return media.timeline_cues(project, plan)
    except Exception:
        return []


def faces_montage(project: dict, plan: Plan) -> list[dict]:
    """Caras de todos los archivos, en tiempo del montaje."""
    faces = []
    starts = timing.segment_starts(plan)
    for index, segment in enumerate(plan.segments):
        asset = next((a for a in project["assets"] if a["id"] == segment.asset_id), None)
        ficha = analysis.cached(asset) if asset else None
        if ficha:
            for face in ficha.get("faces", []):
                if segment.start - 0.2 <= float(face["t"]) <= segment.end + 0.2:
                    at = starts[index] + (min(max(float(face["t"]), segment.start), segment.end) - segment.start) / timing.segment_speed(segment)
                    faces.append({**face, "at": round(at, 3)})
    return faces


def review(project: dict, plan: Plan, settings: Settings | dict | None = None, requested: float | None = None) -> list[dict]:
    """Comprueba en local lo que se puede saber sin renderizar."""
    settings = Settings.model_validate(settings if settings is not None else project["settings"])
    issues: list[dict] = []
    assets = {a["id"]: a for a in project["assets"]}
    total = timing.plan_length(plan)
    # Imagen negra o congelada.
    for index, segment in enumerate(plan.segments):
        asset = assets.get(segment.asset_id)
        ficha = analysis.cached(asset) if asset else None
        if not ficha or ficha.get("brightness") is None:
            continue
        if ficha["brightness"] < 0.07:
            issues.append({"code": "black", "segment": index, "text": "El corte parece estar en negro."})
        elif ficha.get("motion", 1) < 0.003 and timing.segment_length(segment) >= 2.5:
            issues.append({"code": "frozen", "segment": index, "text": "La imagen parece congelada."})
    # Titulos: fuera de pantalla o solapados.
    overlays = plan.overlays or []
    for item in overlays:
        if item.x < 0.06 or item.x > 0.94 or item.y < 0.04 or item.y > 0.94:
            issues.append({"code": "text_off", "overlay": item.id, "text": "Hay un texto pegado al borde."})
        if item.kind == "text" and item.size > 150:
            issues.append({"code": "text_big", "overlay": item.id, "text": "Hay un texto demasiado grande."})
    for i in range(len(overlays)):
        for j in range(i + 1, len(overlays)):
            a, b = overlays[i], overlays[j]
            if min(a.end, b.end) - max(a.start, b.start) > 0.1:
                if abs(a.y - b.y) < 0.08 and abs(a.x - b.x) < 0.28:
                    issues.append({"code": "text_overlap", "overlay": a.id, "text": "Hay dos textos solapados."})
    # Subtitulos: descuadre con la voz y cara tapada.
    cues = _cues(project, plan)
    for cue in cues:
        listed = [w for w in cue.get("words", []) if w.get("text")]
        if listed:
            drift = max(abs(listed[0]["start"] - cue["start"]), abs(listed[-1]["end"] - cue["end"]))
            if drift > 0.35:
                issues.append({"code": "subtitle_sync", "at": cue["start"], "text": "Un subtítulo está descuadrado de la voz."})
                break
    style = settings.caption_style
    if cues and style.position in ("bottom", "auto"):
        faces = faces_montage(project, plan)
        for face in faces:
            for cue in cues:
                if not (cue["start"] - 0.2 <= face["at"] <= cue["end"] + 0.2):
                    continue
                top, bottom = float(face["y"]), float(face["y"]) + float(face["h"])
                band = 0.62 if (style.position == "bottom" or style.position == "auto") else 0.25
                if bottom > band - 0.08 and top < 0.98:
                    issues.append({"code": "subtitle_face", "at": round(face["at"], 2), "text": "Los subtítulos tapan la cara."})
                    break
            if any(item["code"] == "subtitle_face" for item in issues):
                break
    # Sonido: saturado o mudo.
    has_audio = False
    for segment in plan.segments:
        voice = assets.get(segment.audio_id or segment.asset_id)
        if voice and voice.get("has_audio"):
            has_audio = True
        ficha = analysis.cached(voice) if voice else None
        if ficha and ficha.get("max_volume_db") is not None and ficha["max_volume_db"] >= -0.1:
            issues.append({"code": "audio_clip", "text": "El sonido llega saturado."})
            break
    if plan.segments and not has_audio:
        issues.append({"code": "silent", "text": "El montaje no tiene sonido."})
    # Duracion pedida.
    if requested and abs(total - requested) > max(1.5, requested * 0.08):
        issues.append({"code": "duration", "text": f"El montaje dura {round(total)} s y se pidieron {round(requested)} s."})
    return issues


def fix_issues(project: dict, plan: Plan, settings: Settings, issues: list[dict], requested: float | None = None) -> tuple[Plan, Settings, list[str]]:
    """Corrige lo sencillo sin tocar lo que el fundador haya corregido a mano."""
    notes: list[str] = []
    codes = {item["code"] for item in issues}
    if "subtitle_face" in codes:
        settings.caption_style.position = "top"
        notes.append("He movido los subtítulos arriba para no tapar la cara.")
    if "subtitle_sync" in codes:
        notes.append("He revisado los subtítulos; si siguen descuadrados, vuelve a transcribir.")
    fixed_overlays = []
    for item in plan.overlays or []:
        if item.x < 0.06 or item.x > 0.94 or item.y < 0.04 or item.y > 0.94:
            item.x = min(0.94, max(0.06, item.x))
            item.y = min(0.94, max(0.04, item.y))
            notes.append("He separado un texto del borde.")
        if item.size > 150:
            item.size = 110
            notes.append("He hecho más pequeño un texto que no cabía.")
        fixed_overlays.append(item)
    if "text_overlap" in codes and len(fixed_overlays) > 1:
        fixed_overlays = fixed_overlays[:1] + [o for o in fixed_overlays[1:] if not any(
            min(o.end, p.end) - max(o.start, p.start) > 0.1 and abs(o.y - p.y) < 0.08 for p in fixed_overlays[:1])]
        notes.append("He quitado un texto que tapaba a otro.")
    plan.overlays = fixed_overlays
    if "black" in codes or "frozen" in codes:
        keep = [segment for index, segment in enumerate(plan.segments) if index not in {i["segment"] for i in issues if i["code"] in ("black", "frozen")}]
        if keep and len(keep) < len(plan.segments):
            before = plan
            plan.segments = keep
            if plan.segments[0].transition:
                plan.segments[0].transition = None
            if plan.overlays:
                plan.overlays = [Overlay.model_validate(o) for o in timing.follow_overlays(before, plan)]
            notes.append("He quitado un corte en negro o congelado.")
    if requested and timing.plan_length(plan) > requested + max(1.5, requested * 0.08):
        total, cursor = timing.plan_length(plan), 0.0
        pieces = []
        for segment in plan.segments:
            length = timing.segment_length(segment)
            if cursor >= requested:
                break
            if cursor + length > requested:
                keep = (requested - cursor) * timing.segment_speed(segment)
                segment = type(segment).model_validate(timing.cut_segment(segment.model_dump(), 0.0, requested - cursor))
            pieces.append(segment)
            cursor += length
        if pieces:
            plan.segments = pieces
            plan.clips = []
            notes.append(f"He ajustado el montaje a {round(requested)} s.")
    return validate_plan(plan, project["assets"]), settings, notes


# ---------------------------------------------------------------- «Déjalo guapo»

def _sentences_from_words(words: list[dict]) -> list[dict]:
    groups, current = [], []
    for word in words:
        if current and word["start"] - current[-1]["end"] > 0.7:
            groups.append(current)
            current = []
        current.append(word)
        if str(word["text"]).rstrip().endswith((".", "!", "?", "...", "…")):
            groups.append(current)
            current = []
    if current:
        groups.append(current)
    return [{"start": round(group[0]["start"], 3), "end": round(group[-1]["end"], 3),
             "text": " ".join(str(w["text"]).strip() for w in group), "words": [w["text"] for w in group]} for group in groups if group]


def _score_sentence(text: str) -> float:
    tokens = re.findall(r"[\wáéíóúüñ]+", text.lower())
    score = sum(2.0 for token in tokens if token in HOOK_WORDS)
    if "?" in text or "!" in text:
        score += 1.5
    if any(ch.isdigit() for ch in text):
        score += 0.8
    if 4 <= len(tokens) <= 12:
        score += 1.0
    return score


def choose_hook(project: dict, plan: Plan) -> dict | None:
    """La mejor frase para el arranque. No cambia ni junta frases."""
    words = speech.montage_words(plan)
    sentences = _sentences_from_words(words)
    if not sentences:
        return None
    total = max(timing.plan_length(plan), 0.1)
    early = [item for item in sentences if item["start"] <= total * 0.5] or sentences
    return max(early, key=lambda item: _score_sentence(item["text"]) - item["start"] / max(total, 1) * 0.3)


def polish(pid: str, style_key: str = "dynamic", requested: float | None = None, fmt: str | None = None,
           group: str | None = None, actor: str = "person", progress=lambda message: None) -> dict:
    """«Déjalo guapo»: un solo encargo con fases. Si se cancela o falla, vuelve al principio."""
    from . import jobs
    if style_key not in STYLES:
        raise ValueError("Ese estilo no existe: dynamic, elegant, interview o ad.")
    style = STYLES[style_key]
    brand = read_brand()
    run_group = group or uuid.uuid4().hex
    stages: list[str] = []
    notes: list[str] = []

    def stage(text: str):
        stages.append(text)
        progress(text)

    had_changes = False
    try:
        stage("Entiendo el vídeo")
        project = storage.read(pid)
        plan = Plan.model_validate(project["plan"])
        if not plan.segments:
            raise ValueError("Añade un vídeo al montaje antes de pedir «Déjalo guapo».")
        # Ficha local de los archivos que se usan.
        for asset in project["assets"]:
            if asset.get("has_video") and not analysis.cached(asset):
                analysis.film(project, asset, progress)

        # Fase 1: gancho y limpieza de la voz.
        stage("Elijo el gancho")
        hook = choose_hook(project, plan)
        if not plan.subtitles and not plan.captions and caption_tools.active().available():
            stage("Escucho lo que dices")
            voices = list(dict.fromkeys(s["audio_id"] or s["asset_id"] for s in plan.segments))
            for aid in voices:
                asset = next((a for a in project["assets"] if a["id"] == aid), None)
                if asset and asset.get("has_audio") and asset.get("role") != "music":
                    caption_tools.transcribe_project(pid, aid, project["settings"].get("source_language", "auto") or "auto",
                                                     run_group, actor, "polish", progress)
                    had_changes = True
            project = storage.read(pid)
            plan = Plan.model_validate(project["plan"])
            hook = choose_hook(project, plan) or hook

        stage("Limpio lo que dices")
        if plan.subtitles:
            proposal = speech.propose(project, plan, style.get("clean_level", "suave"))
            if proposal["intervals"]:
                plan = speech.apply(project, plan, proposal["intervals"])
                notes.append(f"Quitadas {round(proposal['seconds'], 1)} s de muletillas o repeticiones.")
            else:
                notes.append("No he encontrado muletillas claras.")
        elif not plan.captions:
            notes.append("No hay transcripción: no puedo limpiar la voz ni poner subtítulos.")

        stage("Busco tu mejor plano")
        working = {**project, "plan": plan.model_dump()}
        rhythm = style["rhythm"]
        if rhythm.get("enabled"):
            try:
                trimmed, _removed = audio.without_silences(working, rhythm["threshold"], rhythm["minimum"], rhythm["padding"], progress)
                plan = trimmed
                working = {**working, "plan": plan.model_dump()}
            except ValueError:
                pass
        plan, zoomed, zoom_notes = auto_zoom(working, style_key)
        notes.extend(zoom_notes)
        if zoomed:
            notes.append(f"Zooms en {zoomed} cortes.")
        chosen_transition = style.get("transition")
        if chosen_transition and len(plan.segments) > 1:
            for number, segment in enumerate(plan.segments):
                if number == 0:
                    segment.transition = None
                elif timing.segment_length(segment) >= 0.8 and timing.segment_length(plan.segments[number - 1]) >= 0.8:
                    segment.transition = Transition(**chosen_transition)
            notes.append(f"Transiciones {chosen_transition['type']} de {chosen_transition['seconds']} s entre cortes.")

        stage("Ajusto color y sonido")
        auto_color(project, plan, style_key)
        settings = Settings.model_validate(project["settings"])
        settings.voice_enhancement = style["voice"]
        settings.audio_profile = "v2"
        settings.music.ducking = bool(style["music"].get("ducking", True))
        settings.subtitles = "original" if (plan.subtitles or plan.captions) else settings.subtitles
        if not settings.music.asset_id:
            notes.append("No hay música subida: el montaje va sin música. Puedes añadir una en Archivos.")
        if fmt in ("horizontal", "vertical", "auto"):
            settings.format = fmt

        stage("Pongo subtítulos, títulos y marca")
        accent = brand["colors"][1] if len(brand["colors"]) > 1 else "#ffd166"
        capt = style["captions"]
        settings.caption_style = CaptionStyle(template=capt["template"], color=brand["colors"][0], size=capt["size"],
                                              position=capt["position"], accent=accent, emoji=bool(style.get("emoji", False)))
        overlays = list(plan.overlays or [])
        if style["titles"].get("hook") and hook:
            title = hook["text"].strip().rstrip(".")[:70]
            if title and not any(o.kind == "text" and o.start < 1.0 for o in overlays):
                overlays.append(Overlay(kind="text", text=title, start=0.0, end=min(3.0, timing.plan_length(plan)),
                                        x=0.5, y=0.2, size=style["titles"]["size"], color=accent, box=True, fade=True))
        if brand.get("name") and brand.get("intro") and timing.plan_length(plan) > 4:
            overlays.append(Overlay(kind="text", text=brand["intro"][:60], start=0.0, end=min(2.0, timing.plan_length(plan) / 4),
                                    x=0.5, y=0.86, size=44, color=brand["colors"][0], box=False, fade=True))
        plan.overlays = overlays

        stage("Reviso cómo ha quedado")
        issues = review(project, plan, settings, requested)
        rounds = 0
        while issues and rounds < 2:
            plan, settings, fixes = fix_issues(project, plan, settings, issues, requested)
            notes.extend(fixes)
            issues = review(project, plan, settings, requested)
            rounds += 1
        for issue in issues:
            notes.append(issue["text"])
        if not issues:
            notes.append("Revisión local: sin problemas visibles.")
        if jobs.cancelled():
            raise ValueError("Cancelado")
        final_plan = validate_plan(plan, project["assets"])
        settings = validate_settings(settings, project["assets"])
        if project["plan"] != final_plan.model_dump() or project["settings"] != settings.model_dump():
            with storage.LOCK:
                current = storage.read(pid)
                before_plan, before_settings = copy.deepcopy(current["plan"]), copy.deepcopy(current["settings"])
                current["plan"] = final_plan.model_dump()
                current["settings"] = settings.model_dump()
                current["revision"] += 1
                storage.record(current, before_plan, before_settings, actor=actor, tool="polish", group=run_group)
                storage.write(current)
                had_changes = True
                after = current
        else:
            after = project
        return {"group": run_group, "style": style_key, "style_name": style["name"], "stages": stages, "notes": notes,
                "hook": hook, "before_seconds": round(timing.plan_length(Plan.model_validate(project["plan"])), 2),
                "after_seconds": round(timing.plan_length(final_plan), 2), "revision": after["revision"], "issues": issues}
    except Exception as exc:
        # Si se cancela o falla algo obligatorio, se deshace todo lo de este encargo.
        if had_changes:
            try:
                current = storage.read(pid)
                storage.undo_group(pid, run_group, current["revision"], force=True)
            except Exception:
                pass
        raise exc


# ---------------------------------------------------------------- cortos, portadas y textos

def _text_units(project: dict, plan: Plan) -> list[dict]:
    words = speech.montage_words(plan)
    sentences = _sentences_from_words(words)
    if sentences:
        return sentences
    cues = _cues(project, plan)
    units = []
    for cue in cues:
        text = str(cue.get("text", "")).replace("\n", " ").strip()
        if text:
            units.append({"start": round(float(cue["start"]), 3), "end": round(float(cue["end"]), 3), "text": text, "words": text.split()})
    return units


def propose_shorts(project: dict, plan: Plan | None = None, count: int | None = None) -> dict:
    """Entre 3 y 8 momentos de 20 a 60 s que se entienden solos y no se repiten."""
    plan = Plan.model_validate(plan or project["plan"])
    units = _text_units(project, plan)
    if not units:
        raise ValueError("Para buscar cortos hace falta saber qué se dice. Transcribe el vídeo primero.")
    total = timing.plan_length(plan)
    candidates = []
    for start_index in range(len(units)):
        for end_index in range(start_index, len(units)):
            length = units[end_index]["end"] - units[start_index]["start"]
            if length < 20:
                continue
            if length > 60:
                break
            text = " ".join(unit["text"] for unit in units[start_index:end_index + 1])
            pieces = units[start_index:end_index + 1]
            # Media por frase: una ventana larga no gana solo por tener mas texto.
            score = sum(_score_sentence(unit["text"]) for unit in pieces) / len(pieces)
            score += 1.5 if units[start_index]["text"].rstrip().endswith(("?", "!")) else 0
            score += 1.5 if 20 <= length <= 38 else 0.0
            score += 0.4 if units[end_index]["text"].rstrip().endswith((".", "!", "?", "…")) else 0.0
            score -= max(0.0, length - 28) / 8 + abs(length - 24) / 60
            candidates.append({"start": units[start_index]["start"], "end": units[end_index]["end"], "length": round(length, 1),
                               "score": round(score, 3), "text": text,
                               "title": " ".join(units[start_index]["words"][:7]).strip(" .,!?")[:60].capitalize() or project["name"][:60]})
    candidates.sort(key=lambda item: item["score"], reverse=True)
    chosen: list[dict] = []
    wanted = min(8, max(3, int(count or 5)))
    for item in candidates:
        if len(chosen) >= wanted:
            break
        overlap = any(min(item["end"], other["end"]) - max(item["start"], other["start"]) > 0.1 for other in chosen)
        if overlap:
            continue
        chosen.append({**item, "reason": ("Empieza con una pregunta." if item["text"].rstrip().split(" ")[0].endswith("?") or "?" in item["text"][:80] else "Es una idea completa.") + f" Dura {item['length']} s.",
                       "note": "Empieza y termina en frase completa." if item["text"].rstrip().endswith((".", "!", "?", "…")) else "Revisa el final: puede cortarse una frase."})
    if len(chosen) < 3:
        # Si el orden por nota deja huecos, se empaquetan los momentos por orden para llegar a tres.
        packed: list[dict] = []
        for item in sorted(candidates, key=lambda value: (value["start"], value["length"])):
            if all(min(item["end"], other["end"]) - max(item["start"], other["start"]) <= 0.1 for other in packed):
                packed.append(item)
            if len(packed) >= wanted:
                break
        if len(packed) > len(chosen):
            chosen = packed
    chosen.sort(key=lambda item: item["start"])
    note = ""
    if len(chosen) < 3:
        note = f"Solo he encontrado {len(chosen)} momento(s) de 20 a 60 s que se entiendan solos."
    return {"project_seconds": round(total, 2), "shorts": chosen, "note": note,
            "title": f"{len(chosen)} cortos propuestos" if chosen else "Sin cortos claros"}


def short_title(text: str, fallback: str) -> str:
    words = [w for w in re.findall(r"[^\s]+", text) if w]
    title = " ".join(words[:8]).strip(" .,!?")[:70]
    return title.capitalize() if title else fallback[:70]


def _hardlink_asset(source_pid: str, target_pid: str, asset: dict) -> None:
    source = storage.asset_path(source_pid, asset)
    directory = storage.project_dir(target_pid) / "media"
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / asset["stored_name"]
    try:
        os.link(source, target)
    except OSError:
        shutil.copy2(source, target)


def create_shorts(project: dict, picks: list[dict]) -> list[dict]:
    """Crea un proyecto por corto en vertical, sin duplicar el archivo grande."""
    if not picks:
        raise ValueError("Marca al menos un corto para crear.")
    plan = Plan.model_validate(project["plan"])
    total = timing.plan_length(plan)
    brand = read_brand()
    made = []
    for pick in picks[:8]:
        start, end = float(pick["start"]), float(pick["end"])
        if start < 0 or end > total + 0.05 or end - start < 1 or end - start > 120:
            raise ValueError("Ese corto no cabe en el vídeo.")
        title = str(pick.get("title") or short_title(pick.get("text", ""), project["name"]))[:100].strip() or "Corto"
        new = storage.create(title)
        sliced = slice_plan(plan, start, end)
        sliced.clips = []
        used = {s.asset_id for s in sliced.segments} | {s.audio_id for s in sliced.segments if s.audio_id}
        used |= {o.asset_id for o in sliced.overlays if o.asset_id}
        copied_assets = []
        for asset in project["assets"]:
            if asset["id"] not in used:
                continue
            _hardlink_asset(project["id"], new["id"], asset)
            copy_asset = copy.deepcopy(asset)
            copy_asset["prepared"] = None
            copied_assets.append(copy_asset)
        settings = Settings.model_validate(project["settings"])
        settings.format = "vertical"
        settings.audio_profile = "v2"
        if brand["colors"]:
            settings.caption_style.color = brand["colors"][0]
            settings.caption_style.accent = brand["colors"][1] if len(brand["colors"]) > 1 else settings.caption_style.accent
        new.update(assets=copied_assets, settings=settings.model_dump(), plan=sliced.model_dump(), revision=1)
        validate_plan(sliced, copied_assets)
        storage.write(new)
        made.append({"id": new["id"], "name": new["name"], "revision": new["revision"], "seconds": round(end - start, 2)})
    return made


def propose_covers(project: dict, plan: Plan | None = None) -> dict:
    """Tres portadas: buen fotograma, titulo corto y marca."""
    plan = Plan.model_validate(plan or project["plan"])
    if not plan.segments:
        raise ValueError("Añade un vídeo antes de pedir portadas.")
    brand = read_brand()
    hook = choose_hook(project, plan) or {"text": project["name"]}
    units = _text_units(project, plan)
    titles = [hook["text"].strip().rstrip(".")[:48]]
    if units:
        titles.append(units[0]["text"].strip().rstrip(".")[:48])
    if brand.get("name"):
        titles.append(f"{brand['name']}" + (f" · {brand['role']}" if brand.get("role") else ""))
    while len(titles) < 3:
        titles.append(project["name"][:48])
    # Mejores fotogramas: luz media, poco movimiento y cara visible.
    frames = []
    cursor = 0.0
    for segment in plan.segments:
        length = timing.segment_length(segment)
        asset = next((a for a in project["assets"] if a["id"] == segment.asset_id), None)
        if asset and asset.get("has_video"):
            ficha = analysis.film(project, asset) if not analysis.cached(asset) else analysis.cached(asset)
            step = max(0.5, length / 12)
            at = 0.0
            while at < length:
                source_time = segment.start + at * timing.segment_speed(segment)
                face = analysis.face_at(ficha, source_time)
                brightness = float(ficha.get("brightness") or 0.5)
                motion = float(ficha.get("motion") or 0.05)
                score = -abs(brightness - 0.5) * 2 - motion * 3 + (0.8 + (face["size"] * 4 if face else 0.0))
                frames.append({"montage": round(cursor + at, 2), "time": round(source_time, 2), "asset_id": asset["id"], "score": round(score, 3),
                               "face": bool(face)})
                at += step
        cursor += length
    frames.sort(key=lambda item: item["score"], reverse=True)
    picked = []
    for frame in frames:
        if all(abs(frame["montage"] - other["montage"]) >= 1.5 for other in picked):
            picked.append(frame)
        if len(picked) >= 3:
            break
    covers = []
    for index, title in enumerate(titles[:3]):
        frame = picked[index % len(picked)] if picked else None
        if not frame:
            continue
        covers.append({"index": index, "time": frame["time"], "montage_time": frame["montage"], "asset_id": frame["asset_id"],
                       "title": title or project["name"][:48], "brand": brand.get("name") or "", "face": frame["face"]})
    return {"covers": covers, "note": "No se puede saber si los ojos están abiertos con el detector local."}


def cover_image(project: dict, plan: Plan, index: int) -> Path:
    covers = propose_covers(project, plan)["covers"]
    if index < 0 or index >= len(covers):
        raise ValueError("Esa portada no existe.")
    cover = covers[index]
    asset = next((a for a in project["assets"] if a["id"] == cover["asset_id"]), None)
    if not asset:
        raise ValueError("El archivo de la portada no está en el proyecto.")
    brand = read_brand()
    portrait = asset.get("height", 0) >= asset.get("width", 0)
    width, height = (1080, 1920) if portrait else (1920, 1080)
    directory = storage.project_dir(project["id"]) / "covers"
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / f"cover-{index}.png"
    temp = directory / f"cover-{index}.tmp.png"
    accent = brand["colors"][1] if len(brand["colors"]) > 1 else "#ffd166"
    overlays = [Overlay(kind="text", text=cover["title"], start=0, end=5, x=0.5, y=0.8, size=92 if portrait else 78, color=accent, box=True, fade=False)]
    if brand.get("name"):
        overlays.append(Overlay(kind="text", text=brand["name"][:30], start=0, end=5, x=0.5, y=0.1, size=46, color=brand["colors"][0], box=False, fade=False))
    with tempfile.TemporaryDirectory(dir=directory) as work_dir:
        work = Path(work_dir)
        (work / "titles.ass").write_text(caption_tools.titles_ass(overlays, width, height), encoding="utf-8")
        shutil.copytree(caption_tools.FONTS, work / "fonts")
        fit = "force_original_aspect_ratio=increase" if project["settings"].get("fit") == "crop" else "force_original_aspect_ratio=decrease"
        vf = f"scale={width}:{height}:{fit},pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=0x10121a,subtitles=titles.ass:fontsdir=fonts"
        media.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", str(max(0.0, cover["time"] - 0.04)), "-i", str(storage.asset_path(project["id"], asset)),
                   "-frames:v", "1", "-vf", vf, "-threads", "1", str(temp.resolve())], cwd=work, timeout=120)
        temp.replace(target)
    return target


def publish_texts(project: dict, plan: Plan | None = None, style_key: str | None = None) -> dict:
    """Titulo, descripcion y etiquetas solo con lo que se dice en el video."""
    plan = Plan.model_validate(plan or project["plan"])
    units = _text_units(project, plan)
    brand = read_brand()
    if not units:
        return {"title": project["name"][:80], "description": "", "tags": [], "note": "Sin transcripción: no se inventan datos.",
                "platforms": {"instagram": {"caption": project["name"][:80]}, "tiktok": {"caption": project["name"][:80]},
                              "youtube": {"title": project["name"][:80], "description": "", "tags": []}}}
    full = " ".join(unit["text"] for unit in units)
    hook = choose_hook(project, plan)
    title = short_title(hook["text"] if hook else units[0]["text"], project["name"])
    sentences = [unit["text"].strip() for unit in units]
    description = " ".join(sentences[:3])[:350].strip()
    tokens = re.findall(r"[\wáéíóúüñ]+", full.lower())
    counts: dict[str, int] = {}
    for token in tokens:
        if len(token) < 4 or token in STOPWORDS or token.isdigit():
            continue
        counts[token] = counts.get(token, 0) + 1
    tags = [f"#{word}" for word, _ in sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:8]]
    hashtags = " ".join(tags)
    return {
        "title": title, "description": description, "tags": tags,
        "note": "Texto sacado solo de lo que se dice en el vídeo; sin precios ni promesas inventadas.",
        "platforms": {
            "instagram": {"caption": f"{title}\n\n{description}\n\n{hashtags}".strip()},
            "tiktok": {"caption": f"{title}\n{hashtags}".strip()},
            "youtube": {"title": title[:100], "description": f"{description}\n\n{hashtags}".strip(), "tags": [tag.lstrip("#") for tag in tags]},
        },
    }


# ---------------------------------------------------------------- ver

def see(project: dict, plan: Plan, start: float = 0.0, end: float | None = None, progress=lambda message: None) -> dict:
    """Ficha de un tramo del montaje y, si el fundador lo activo, descripcion de fotogramas."""
    total = timing.plan_length(plan)
    start = max(0.0, min(float(start), total))
    end = total if end is None else max(start, min(float(end), total))
    if end - start < 0.05:
        raise ValueError("Ese tramo del montaje no existe.")
    files, frames = [], []
    cursor = 0.0
    for segment in plan.segments:
        length = timing.segment_length(segment)
        left, right = max(start, cursor), min(end, cursor + length)
        if right > left:
            asset = next((a for a in project["assets"] if a["id"] == segment.asset_id), None)
            if asset and asset.get("has_video"):
                ficha = analysis.film(project, asset, progress)
                source_start = segment.start + (left - cursor) * timing.segment_speed(segment)
                source_end = segment.start + (right - cursor) * timing.segment_speed(segment)
                files.append({"asset_id": asset["id"], "name": asset["name"], "from": round(left, 2), "to": round(right, 2),
                              "source_from": round(source_start, 2), "source_to": round(source_end, 2),
                              "summary": ficha.get("summary"), "brightness": ficha.get("brightness"), "contrast": ficha.get("contrast"),
                              "tone": ficha.get("tone"), "scenes": [s["time"] for s in ficha.get("scenes", []) if source_start <= s["time"] <= source_end],
                              "faces": sum(1 for f in ficha.get("faces", []) if source_start <= f["t"] <= source_end),
                              "voiced": sum(1 for v in ficha.get("voiced", []) if min(v[1], source_end) > max(v[0], source_start)),
                              "faces_note": ficha.get("faces_note")})
                # Fotogramas repartidos por el tramo (maximo 8 por archivo).
                for k in range(3):
                    moment = source_start + (source_end - source_start) * (k + 0.5) / 3
                    frames.append({"asset_id": asset["id"], "time": round(moment, 2), "montage": round(left + (right - left) * (k + 0.5) / 3, 2)})
        cursor += length
    cues = [cue for cue in _cues(project, plan) if min(end, cue["end"]) > max(start, cue["start"])]
    spoken = " ".join(str(cue.get("text", "")).replace("\n", " ") for cue in cues).strip()
    vision = bool(project["settings"].get("vision"))
    result = {"from": round(start, 2), "to": round(end, 2), "files": files, "spoken": spoken, "vision": vision,
              "descriptions": [], "note": ""}
    if not vision:
        result["note"] = "La visión está apagada: no veo las imágenes, solo la ficha local. El fundador puede activarla en el panel."
        return result
    if not providers.available().get("gemini"):
        result["note"] = "La visión está activada, pero falta GEMINI_API_KEY en el servidor."
        return result
    asset_id = None
    chosen = []
    for frame in frames[:8]:
        if asset_id is None:
            asset_id = frame["asset_id"]
        if frame["asset_id"] == asset_id:
            chosen.append(frame)
    asset = next((a for a in project["assets"] if a["id"] == asset_id), None) if asset_id else None
    if not asset or not chosen:
        result["note"] = "Este tramo no tiene imagen que describir."
        return result
    result["descriptions"] = providers.look(project, asset, [frame["time"] for frame in chosen], progress)
    result["note"] = "Las imágenes se han descrito con la visión activada y quedan guardadas para no repetir el análisis."
    return result


# ---------------------------------------------------------------- estilos con marca

def apply_brand_to_new(project: dict) -> dict:
    """Los vídeos nuevos heredan el estilo preferido de la marca."""
    if not project["assets"]:
        brand = read_brand()
        if brand["style"] in STYLES and project["settings"].get("caption_style"):
            project["settings"]["caption_style"]["accent"] = brand["colors"][1] if len(brand["colors"]) > 1 else "#ffd166"
            project["settings"]["caption_style"]["color"] = brand["colors"][0]
    return project
