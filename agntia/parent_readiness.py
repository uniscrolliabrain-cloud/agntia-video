"""Fail-closed readiness for the dedicated parent executor (no provider calls)."""
import os
import shutil
import tempfile
from pathlib import Path

def check(data: Path) -> dict:
    token = os.getenv("AGNTIA_ACCESS_TOKEN", "")
    authenticated = len(token) >= 32
    offline = not any(os.getenv(key) for key in ("DEEPSEEK_API_KEY", "GEMINI_API_KEY", "ELEVENLABS_API_KEY", "ANAM_API_KEY"))
    ffmpeg = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))
    writable = False
    try:
        data.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryFile(dir=data) as probe:
            probe.write(b"agntia-ready")
            probe.flush()
            os.fsync(probe.fileno())
        writable = True
    except OSError:
        pass
    return {"ready": authenticated and offline and ffmpeg and writable,
            "authentication_configured": authenticated, "offline": offline,
            "ffmpeg": ffmpeg, "storage_writable": writable}
