import threading
import time

import pytest

from agntia import jobs, storage, media


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DATA", tmp_path)
    monkeypatch.setattr(jobs, "JOBS", {})
    monkeypatch.setattr(jobs, "CANCELLATIONS", {})


def wait_terminal(pid, jid):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        job = jobs.get_job(pid, jid)
        if job["status"] in ("done", "cancelled", "error", "unknown"):
            return job
        time.sleep(0.01)
    raise AssertionError("job did not terminate")


def test_operation_replay_and_binding(isolated):
    pid, jid = "a" * 32, "b" * 32
    calls = []
    def work(progress, cancellation):
        calls.append(1)
        return {"outputs": []}
    binding = {"revision": 3, "mode": "preview"}
    job = jobs.submit(pid, "preview", work, binding=binding, cancellable=True, operation_id=jid)
    assert job["revision"] == 3 and job["mode"] == "preview"
    assert wait_terminal(pid, jid)["status"] == "done"
    assert jobs.submit(pid, "preview", work, binding=binding, cancellable=True, operation_id=jid)["id"] == jid
    assert calls == [1]
    with pytest.raises(ValueError):
        jobs.submit(pid, "preview", work, binding={**binding, "revision": 4}, cancellable=True, operation_id=jid)


def test_running_cancel_and_isolation(isolated):
    pid, other, jid = "a" * 32, "c" * 32, "b" * 32
    started = threading.Event()
    def work(progress, cancellation):
        started.set()
        if cancellation.wait(5):
            raise jobs.Cancelled()
        raise AssertionError("not cancelled")
    jobs.submit(pid, "preview", work, cancellable=True, operation_id=jid)
    assert started.wait(3)
    with pytest.raises(FileNotFoundError):
        jobs.cancel(other, jid)
    jobs.cancel(pid, jid)
    assert wait_terminal(pid, jid)["status"] == "cancelled"


def test_cancel_before_process_dispatch():
    signal = threading.Event()
    signal.set()
    with pytest.raises(jobs.Cancelled):
        media.run(["nonexistent-fixture-command"], cancellation=signal)


def test_restart_is_unknown_not_replayed(isolated):
    pid, jid = "a" * 32, "b" * 32
    jobs.update({"id": jid, "project_id": pid, "kind": "preview", "status": "running", "revision": 1})
    assert jobs.get_job(pid, jid)["status"] == "unknown"
    replay = jobs.submit(pid, "preview", lambda _: pytest.fail("must not dispatch"), binding={"revision": 1}, operation_id=jid)
    assert replay["status"] == "unknown"
