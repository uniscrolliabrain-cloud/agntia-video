import copy
import json
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor

from . import storage

EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="agntia")
JOBS = {}
LOCK = threading.RLock()
CANCELLATIONS = {}


class Cancelled(Exception):
    pass


def update(job, **values):
    with LOCK:
        job.update(values)
        path = storage.project_dir(job["project_id"]) / "jobs"
        path.mkdir(parents=True, exist_ok=True)
        target = path / f"{job['id']}.json"
        temp = target.with_suffix(".tmp")
        temp.write_text(json.dumps(job, ensure_ascii=False), encoding="utf-8")
        temp.replace(target)


def submit(pid: str, kind: str, function, *, binding=None, cancellable=False, operation_id=None):
    with LOCK:
        if operation_id is not None:
            storage.identifier(operation_id)
            path = storage.project_dir(pid) / "jobs" / f"{operation_id}.json"
            if path.exists():
                existing = get_job(pid, operation_id)
                if existing["kind"] != kind or any(existing.get(k) != v for k, v in (binding or {}).items()):
                    raise ValueError("Operación ya vinculada a otra revisión")
                return existing
        active = [j for j in JOBS.values() if j["status"] in ("queued", "running")]
        if len(active) >= 20:
            raise ValueError("Hay demasiados trabajos pendientes; espera a que terminen")
        job = {"id": operation_id or uuid.uuid4().hex, "project_id": pid, "kind": kind, "status": "queued", "message": "En cola", "outputs": []}
        if binding is not None:
            job.update(binding)
        update(job)
        JOBS[(pid, job["id"])] = job
        cancellation = threading.Event()
        if cancellable:
            CANCELLATIONS[(pid, job["id"])] = cancellation

    def work():
        with LOCK:
            if cancellation.is_set():
                CANCELLATIONS.pop((pid, job["id"]), None)
                return
            update(job, status="running", message="Preparando")
        try:
            progress = lambda message: update(job, message=message)
            result = function(progress, cancellation) if cancellable else function(progress)
            with LOCK:
                if cancellation.is_set():
                    raise Cancelled()
                update(job, status="done", message="Terminado", **(result or {}))
        except Cancelled:
            update(job, status="cancelled", message="Cancelado", outputs=[])
        except Exception as exc:
            update(job, status="error", message="Error de renderizado" if cancellable else str(exc)[:2000])
        finally:
            with LOCK:
                CANCELLATIONS.pop((pid, job["id"]), None)
    EXECUTOR.submit(work)
    with LOCK:
        return copy.deepcopy(job)


def cancel(pid: str, jid: str):
    with LOCK:
        job = get_job(pid, jid)
        live = JOBS.get((pid, jid))
        signal = CANCELLATIONS.get((pid, jid))
        if live is None or live["project_id"] != pid or signal is None:
            return job
        if live["status"] in ("queued", "running"):
            signal.set()
            if live["status"] == "queued":
                update(live, status="cancelled", message="Cancelado antes de ejecutar", outputs=[])
            else:
                update(live, message="Cancelación solicitada")
        return copy.deepcopy(live)


def list_jobs(pid: str):
    with LOCK:
        directory = storage.project_dir(pid) / "jobs"
        values = []
        for path in sorted(directory.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:50]:
            job = json.loads(path.read_text(encoding="utf-8"))
            if (pid, job["id"]) not in JOBS and job["status"] in ("queued", "running"):
                job.update(status="unknown", message="Interrumpido al reiniciar; resultado no verificado")
            values.append(job)
        return values


def get_job(pid: str, jid: str):
    storage.identifier(jid)
    with LOCK:
        path = storage.project_dir(pid) / "jobs" / f"{jid}.json"
        job = json.loads(path.read_text(encoding="utf-8"))
        if (pid, job["id"]) not in JOBS and job["status"] in ("queued", "running"):
            job.update(status="unknown", message="Interrumpido al reiniciar; resultado no verificado")
        return job
