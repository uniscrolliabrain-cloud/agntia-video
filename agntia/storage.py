import copy
import hashlib
import json
import os
import re
import shutil
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv

from .models import Plan, Settings

load_dotenv()
DATA = Path(os.getenv("AGNTIA_DATA_DIR", "./data")).resolve()
INBOX = Path(os.getenv("AGNTIA_INBOX_DIR", "./inbox")).resolve()
LOCK = threading.RLock()


class RevisionConflict(Exception):
    """La revisión enviada no es la actual."""


class LaterChanges(Exception):
    """Hay cambios posteriores al encargo que se quiere deshacer."""


def identifier(value: str) -> str:
    if not re.fullmatch(r"[a-f0-9]{32}", value):
        raise ValueError("Identificador inválido")
    return value


def project_dir(pid: str) -> Path:
    return DATA / "projects" / identifier(pid)


def read(pid: str) -> dict:
    with LOCK:
        project = json.loads((project_dir(pid) / "project.json").read_text(encoding="utf-8"))
        project["settings"] = Settings.model_validate(project["settings"]).model_dump()
        # Un montaje antiguo gana aquí los campos nuevos: así compararlo no da cambios falsos.
        project["plan"] = Plan.model_validate(project["plan"]).model_dump()
        project.setdefault("changes", [])
        project.setdefault("change_seq", 0)
        project.setdefault("seen_groups", [])
        return project


def write(project: dict):
    with LOCK:
        path = project_dir(project["id"]) / "project.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps(project, ensure_ascii=False, indent=2), encoding="utf-8")
        temp.replace(path)


# history.json de montajes antiguos: se sigue leyendo, ya no se escribe.
HISTORY = 20
CHANGES = 50


def undo(pid: str) -> dict | None:
    """Deshace el último cambio guardado. Los montajes antiguos usan history.json."""
    with LOCK:
        project = read(pid)
        changes = project.get("changes") or []
        if changes:
            change = changes.pop()
            # Los subtítulos entran por tandas: para la persona son un solo cambio.
            while change["before"] is None and changes:
                change = changes.pop()
            project["changes"] = changes
            project["plan"] = copy.deepcopy(change["before"]["plan"])
            project["settings"] = Settings.model_validate(change["before"]["settings"]).model_dump()
            project["revision"] += 1
            write(project)
            return project
        path = project_dir(pid) / "history.json"
        past = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
        current = {"plan": project["plan"], "settings": project["settings"]}
        while past and past[-1] == current:
            past.pop()
        if not past:
            return None
        project.update(past.pop())
        project["revision"] += 1
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps(past, ensure_ascii=False), encoding="utf-8")
        temp.replace(path)
        write(project)
        return project


def can_undo(pid: str) -> bool:
    project = read(pid)
    if project.get("changes"):
        return True
    path = project_dir(pid) / "history.json"
    return path.exists() and path.read_text(encoding="utf-8") != "[]"


def record(project: dict, before_plan: dict, before_settings: dict, *, actor: str = "person",
           tool: str = "edit", group: str | None = None) -> dict | None:
    """Anota un cambio dentro del mismo bloqueo y antes de escribir el montaje."""
    from .changes import steps
    before = {"plan": copy.deepcopy(before_plan), "settings": copy.deepcopy(before_settings)}
    after = {"plan": copy.deepcopy(project["plan"]), "settings": copy.deepcopy(project["settings"])}
    if before == after:
        return None
    project["change_seq"] = int(project.get("change_seq", 0)) + 1
    change = {
        "id": uuid.uuid4().hex,
        "seq": project["change_seq"],
        "group": group or uuid.uuid4().hex,
        "actor": actor if actor in ("agent", "person") else "person",
        "tool": tool,
        "at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "before_revision": max(0, project["revision"] - 1),
        "after_revision": project["revision"],
        "before": before,
        "after": after,
        "steps": steps(before, after, tool),
    }
    changes = project.get("changes") or []
    if changes and tool == "captions" and changes[-1]["tool"] == tool and changes[-1]["group"] == change["group"]:
        # Tanda siguiente del mismo encargo: basta el principio de la primera y el final de la última.
        changes[-1]["after"] = None
        change["before"] = None
    changes.append(change)
    while len(changes) > CHANGES:
        first = changes.pop(0)
        if changes[0]["before"] is None:
            changes[0]["before"] = first["before"]
    project["changes"] = changes
    return change


def changes_since(pid: str, after: int = 0) -> dict:
    project = read(pid)
    changes = [c for c in project.get("changes", []) if c.get("seq", 0) > after]
    return {"cursor": project.get("change_seq", 0), "changes": changes}


def apply_group(pid: str, group: str, revision: int) -> dict:
    """«Me vale»: el encargo queda visto. No cambia el montaje ni la revisión."""
    with LOCK:
        project = read(pid)
        if revision != project["revision"]:
            raise RevisionConflict()
        if not any(c["group"] == group for c in project.get("changes", [])):
            raise ValueError("No existe ese encargo")
        seen = [g for g in project.get("seen_groups", []) if g != group] + [group]
        project["seen_groups"] = seen[-CHANGES:]
        write(project)
        return {"seen": True, "group": group, "revision": project["revision"]}


def undo_group(pid: str, group: str, revision: int, force: bool = False) -> dict:
    """Deshace un encargo entero en una sola operación y lo deja registrado."""
    with LOCK:
        project = read(pid)
        if revision != project["revision"]:
            raise RevisionConflict()
        changes = project.get("changes", [])
        group_changes = [c for c in changes if c["group"] == group]
        if not group_changes:
            raise ValueError("No existe ese encargo")
        later = [c for c in changes if c.get("seq", 0) > group_changes[-1].get("seq", 0)]
        if later and not force:
            raise LaterChanges()
        before_plan, before_settings = copy.deepcopy(project["plan"]), copy.deepcopy(project["settings"])
        project["plan"] = copy.deepcopy(group_changes[0]["before"]["plan"])
        project["settings"] = Settings.model_validate(group_changes[0]["before"]["settings"]).model_dump()
        project["revision"] += 1
        record(project, before_plan, before_settings, actor="person", tool="undo_group")
        write(project)
        return project


def delete_project(pid: str):
    """Borra el montaje y sus derivados. Rechaza si hay trabajo en marcha."""
    with LOCK:
        from . import jobs
        if jobs.active(pid):
            raise ValueError("Hay un trabajo en marcha: espera o pulsa Parar antes de borrar")
        target = project_dir(pid).resolve()
        root = (DATA / "projects").resolve()
        if target.parent != root or not target.is_dir() or target.is_symlink():
            raise FileNotFoundError("proyecto")
        shutil.rmtree(target)


def cleanup_previews(pid: str, keep_group: str) -> list[str]:
    """Tras una vista previa correcta: conserva esa y todas las exportaciones.

    Nunca toca los originales (media/) ni los archivos de trabajo (materials/).
    """
    directory = project_dir(pid) / "renders"
    if not directory.is_dir():
        return []
    exported = set()
    jobs_dir = project_dir(pid) / "jobs"
    if jobs_dir.is_dir():
        for path in jobs_dir.glob("*.json"):
            try:
                job = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if job.get("mode") != "export":
                continue
            for output in job.get("outputs", []) or []:
                found = re.search(r"/renders/([a-f0-9]{32})/", str(output.get("url", "")))
                if found:
                    exported.add(found.group(1))
    removed = []
    for folder in directory.iterdir():
        name = folder.name
        if not re.fullmatch(r"[a-f0-9]{32}", name) or name == keep_group or name in exported:
            continue
        if folder.is_dir() and not folder.is_symlink():
            shutil.rmtree(folder)
            removed.append(name)
    return removed


def delete_preview_group(pid: str, group: str):
    identifier(group)
    directory = project_dir(pid) / "renders" / group
    if directory.is_dir() and not directory.is_symlink():
        shutil.rmtree(directory)


def create(name: str) -> dict:
    settings = Settings().model_dump()
    # Los montajes nuevos nacen con el nivel de sonido nuevo (-14 LUFS) y la vision apagada.
    settings.update(audio_profile="v2", vision=False)
    project = {"id": uuid.uuid4().hex, "name": name, "assets": [], "briefing": "", "messages": [],
               "settings": settings,
               "plan": {"segments": [], "clips": []}, "revision": 0,
               "changes": [], "change_seq": 0, "seen_groups": []}
    write(project)
    return project


def fingerprint(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def asset_path(pid: str, asset: dict) -> Path:
    # Uploaded names are never interpreted as filesystem paths.
    return project_dir(pid) / "media" / asset["stored_name"]
