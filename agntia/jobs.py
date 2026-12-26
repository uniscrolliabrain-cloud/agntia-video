import copy
import json
import os
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

from . import storage

# Dos colas: la principal (lo que pide el fundador) y una de fondo de prioridad
# baja para copias ligeras, ondas, tiras y transcripciones. Cada una de un
# trabajo a la vez; la de fondo no retrasa a la principal.
MAIN = ThreadPoolExecutor(max_workers=1, thread_name_prefix="agntia")
BACKGROUND = ThreadPoolExecutor(max_workers=1, thread_name_prefix="agntia-bg")
LANES = {"main": MAIN, "background": BACKGROUND}
JOBS = {}
LOCK = threading.RLock()
CANCELLED = set()
CURRENT = threading.local()


def update(job, **values):
    with LOCK:
        job.update(values)
        path = storage.project_dir(job["project_id"]) / "jobs"
        path.mkdir(parents=True, exist_ok=True)
        target = path / f"{job['id']}.json"
        temp = target.with_suffix(".tmp")
        temp.write_text(json.dumps(job, ensure_ascii=False), encoding="utf-8")
        temp.replace(target)


def active(pid: str) -> list[dict]:
    with LOCK:
        return [copy.deepcopy(j) for j in JOBS.values()
                if j["project_id"] == pid and j["status"] in ("queued", "running")]


def find_active(pid: str, dedupe: str) -> dict | None:
    with LOCK:
        for job in JOBS.values():
            if job["project_id"] == pid and job.get("dedupe") == dedupe and job["status"] in ("queued", "running"):
                return copy.deepcopy(job)
    return None


def cancel(pid: str) -> list[str]:
    """Marca para parar los trabajos en marcha del proyecto (Parar)."""
    with LOCK:
        marked = []
        for job in JOBS.values():
            # Las copias ligeras no se paran: sin ellas el panel no puede enseñar el vídeo.
            if job["project_id"] == pid and job.get("lane", "main") == "main" and job["status"] in ("queued", "running"):
                CANCELLED.add(job["id"])
                marked.append(job["id"])
        return marked


def cancelled() -> bool:
    """True si el trabajo del hilo actual ha recibido la orden de parar."""
    job_id = getattr(CURRENT, "job_id", None)
    return bool(job_id and job_id in CANCELLED)


def interrupted(pid: str, job: dict) -> dict:
    if job["id"] not in JOBS and job["status"] in ("queued", "running"):
        stale = copy.deepcopy(job)
        stale.update(status="error", message="Interrumpido al reiniciar. Puedes volver a lanzarlo.")
        return stale
    return job


def submit(pid: str, kind: str, function, lane: str = "main", dedupe: str | None = None):
    if lane not in LANES:
        raise ValueError("Cola desconocida")
    with LOCK:
        if dedupe:
            existing = find_active(pid, dedupe)
            if existing:
                return existing
        running = [j for j in JOBS.values() if j.get("lane", "main") == lane and j["status"] in ("queued", "running")]
        if len(running) >= 20:
            raise ValueError("Hay demasiados trabajos pendientes; espera a que terminen")
        job = {"id": uuid.uuid4().hex, "project_id": pid, "kind": kind, "lane": lane, "status": "queued",
               "message": "En cola", "outputs": [], "created_at": time.time()}
        if dedupe:
            job["dedupe"] = dedupe
        JOBS[job["id"]] = job
        update(job)

    def work():
        CURRENT.job_id = job["id"]
        if lane == "background":
            # Prioridad baja real en Linux; si el sistema no lo permite, sigue igual.
            try:
                os.setpriority(os.PRIO_PROCESS, threading.get_native_id(), 10)
            except (AttributeError, OSError):
                pass
        update(job, status="running", message="Preparando")
        try:
            if job["id"] in CANCELLED:
                update(job, status="error", message="Cancelado")
                return
            result = function(lambda message: update(job, message=message))
            if job["id"] in CANCELLED:
                update(job, status="error", message="Cancelado")
                return
            update(job, status="done", message="Terminado", **(result or {}))
        except Exception as exc:
            # Provider errors have already been sanitized; don't expose traceback or env.
            update(job, status="error", message=str(exc)[:2000])
        finally:
            CURRENT.job_id = None

    LANES[lane].submit(work)
    return copy.deepcopy(job)


def list_jobs(pid: str):
    with LOCK:
        directory = storage.project_dir(pid) / "jobs"
        values = []
        for path in sorted(directory.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:50]:
            job = json.loads(path.read_text(encoding="utf-8"))
            values.append(interrupted(pid, job))
        return values


def get_job(pid: str, jid: str):
    storage.identifier(jid)
    with LOCK:
        path = storage.project_dir(pid) / "jobs" / f"{jid}.json"
        job = json.loads(path.read_text(encoding="utf-8"))
        return interrupted(pid, job)
