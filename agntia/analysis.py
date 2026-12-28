"""Ficha local del archivo: escenas, luz, color, movimiento, caras y voz.

Se calcula sin claves y se guarda por huella del archivo. El detector de caras
solo dice donde hay una cara; nunca identifica a la persona.
"""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

from . import storage

RESOURCES = Path(__file__).parent / "resources"


def _cascade() -> Path:
    local = RESOURCES / "haarcascade_frontalface_default.xml"
    if local.is_file():
        return local
    try:
        import cv2
        return Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml"
    except Exception:
        return local


CASCADE = _cascade()
VERSION = 1
SAMPLE_FPS = 2
W, H = 128, 72
FACE_W, FACE_H = 160, 90


def cache_path(sha256: str) -> Path:
    return storage.DATA / "films" / f"{sha256}.json"


def cached(asset: dict) -> dict | None:
    """Solo lee la ficha guardada; nunca calcula durante una vista previa."""
    path = cache_path(asset.get("sha256", ""))
    if not path.is_file():
        return None
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) and value.get("version") == VERSION else None
    except (OSError, ValueError):
        return None


def _raw(args: list[str], timeout: int = 600) -> bytes:
    from . import jobs
    if jobs.cancelled():
        raise ValueError("Cancelado")
    result = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
    if jobs.cancelled():
        raise ValueError("Cancelado")
    if result.returncode:
        raise ValueError("FFmpeg: " + result.stderr.decode("utf-8", "replace")[-800:])
    return result.stdout


def _stats(path: Path, duration: float) -> dict:
    import numpy as np
    frames = _raw(["ffmpeg", "-nostdin", "-v", "error", "-i", str(path), "-an", "-vf",
                   f"fps={SAMPLE_FPS},scale={W}:{H}", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"])
    frame_bytes = W * H * 3
    count = len(frames) // frame_bytes
    if not count:
        return {"brightness": 0.0, "contrast": 0.0, "tone": 0.0, "dark_zones": 1.0, "motion": 0.0,
                "series": [], "scenes": []}
    pixels = np.frombuffer(frames[: count * frame_bytes], dtype=np.uint8).reshape(count, H, W, 3).astype(np.float32)
    luma = pixels[:, :, :, 0] * 0.213 + pixels[:, :, :, 1] * 0.715 + pixels[:, :, :, 2] * 0.072
    brightness = float(luma.mean() / 255)
    contrast = float(luma.std() / 255)
    tone = float(((pixels[:, :, :, 0] - pixels[:, :, :, 2]).mean()) / 255)
    dark = float((luma < 45).mean())
    motion = float(np.abs(np.diff(pixels, axis=0)).mean() / 255) if count > 1 else 0.0
    blocks = luma[:, : H // 8 * 8, : W // 8 * 8].reshape(count, H // 8, 8, W // 8, 8).mean(axis=(2, 4))
    dark_zones = float((blocks < 45).mean())
    series = []
    for second in range(max(1, int(duration) + 1)):
        a, b = second * SAMPLE_FPS, (second + 1) * SAMPLE_FPS
        if a >= count:
            break
        series.append(round(float(luma[a:b].mean() / 255), 3))
    return {"brightness": round(brightness, 4), "contrast": round(contrast, 4), "tone": round(tone, 4),
            "dark_zones": round(dark_zones, 4), "motion": round(motion, 5), "series": series}


def _scenes(path: Path) -> list[dict]:
    probe = subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-nostats", "-i", str(path), "-an", "-vf", "scdet=threshold=10",
                            "-f", "null", "-"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=600)
    log = probe.stderr.decode("utf-8", "replace")
    found = []
    for match in re.finditer(r"lavfi\.scd\.time:\s*([\d.]+)", log):
        found.append({"time": round(float(match.group(1)), 3)})
    return found


def _faces(path: Path, duration: float) -> tuple[list[dict], str | None]:
    """Caras cada segundo (caja normalizada). Si falta OpenCV, se dice y no se inventa."""
    try:
        import cv2
        import numpy as np
    except Exception:
        return [], "Detector de caras no instalado en este servidor: no se sabe dónde hay caras."
    cascade_file = CASCADE if CASCADE.is_file() else Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml"
    detector = cv2.CascadeClassifier(str(cascade_file))
    if detector.empty():
        return [], "No se ha podido cargar el detector de caras local."
    seconds = max(1, int(duration))
    # Mismo aspecto que el archivo: estirar un video vertical a 16:9 rompe la deteccion.
    from . import media as media_tools
    details = media_tools.probe(path)
    source_w, source_h = max(1, int(details.get("width") or 16)), max(1, int(details.get("height") or 9))
    if source_w >= source_h:
        fw, fh = FACE_W, max(2, int(round(FACE_W * source_h / source_w / 2)) * 2)
    else:
        fh, fw = FACE_H, max(2, int(round(FACE_H * source_w / source_h / 2)) * 2)
    raw = _raw(["ffmpeg", "-nostdin", "-v", "error", "-i", str(path), "-an", "-vf",
                f"fps=1,scale={fw}:{fh},format=gray", "-f", "rawvideo", "-"])
    size = fw * fh
    count = len(raw) // size
    faces: list[dict] = []
    for index in range(min(count, seconds)):
        frame = np.frombuffer(raw[index * size:(index + 1) * size], dtype=np.uint8).reshape(fh, fw)
        boxes = detector.detectMultiScale(cv2.equalizeHist(frame), scaleFactor=1.1, minNeighbors=5, minSize=(20, 20))
        best = None
        for x, y, w, h in boxes:
            item = {"t": index, "x": round(float(x) / fw, 3), "y": round(float(y) / fh, 3),
                    "w": round(float(w) / fw, 3), "h": round(float(h) / fh, 3), "size": round(float(w * h) / (fw * fh), 4)}
            if best is None or item["size"] > best["size"]:
                best = item
        if best:
            faces.append(best)
    return faces, None


def _audio(path: Path, duration: float, has_audio: bool) -> dict:
    if not has_audio:
        return {"mean_volume_db": None, "max_volume_db": None, "voiced": [], "silences": []}
    from . import media
    log = media.run(["ffmpeg", "-nostdin", "-hide_banner", "-nostats", "-vn", "-i", str(path), "-af",
                     "volumedetect,silencedetect=noise=-35dB:d=0.35", "-f", "null", "-"], timeout=600).stderr
    mean = re.search(r"mean_volume:\s*(-?[\d.]+)\s*dB", log)
    peak = re.search(r"max_volume:\s*(-?[\d.]+)\s*dB", log)
    silences, start = [], None
    for word, value in re.findall(r"silence_(start|end):\s*(-?[\d.]+)", log):
        if word == "start":
            start = max(0.0, float(value))
        elif start is not None:
            silences.append([round(start, 3), round(float(value), 3)])
            start = None
    if start is not None:
        silences.append([round(start, 3), round(duration, 3)])
    voiced, cursor = [], 0.0
    for left, right in silences:
        if left - cursor >= 0.15:
            voiced.append([round(cursor, 3), round(left, 3)])
        cursor = max(cursor, right)
    if duration - cursor >= 0.15:
        voiced.append([round(cursor, 3), round(duration, 3)])
    return {"mean_volume_db": round(float(mean.group(1)), 1) if mean else None,
            "max_volume_db": round(float(peak.group(1)), 1) if peak else None,
            "voiced": voiced, "silences": silences}


def film(project: dict, asset: dict, progress=lambda message: None) -> dict:
    """Ficha del archivo guardada por huella. Se calcula una vez."""
    if not asset.get("has_video"):
        # Audio o imagen: solo lo que se puede medir.
        path = storage.asset_path(project["id"], asset)
        result = {"version": VERSION, "sha256": asset["sha256"], "duration": float(asset["duration"]), "has_video": False,
                  "is_image": bool(asset.get("is_image")), "brightness": None, "contrast": None, "tone": None,
                  "dark_zones": None, "motion": None, "series": [], "scenes": [], "faces": [], "face_detector": None,
                  "faces_note": "Este archivo no tiene imagen en movimiento.", "summary": "Audio o imagen.",
                  **_audio(path, float(asset["duration"]), bool(asset.get("has_audio")))}
        _save(asset["sha256"], result)
        return result
    existing = cached(asset)
    if existing:
        return existing
    path = storage.asset_path(project["id"], asset)
    duration = float(asset["duration"])
    progress(f"Mirando {asset['name']}")
    stats = _stats(path, duration)
    progress(f"Buscando cambios de plano en {asset['name']}")
    scenes = _scenes(path)
    progress(f"Buscando caras en {asset['name']}")
    faces, faces_note = _faces(path, duration)
    voice = _audio(path, duration, bool(asset.get("has_audio")))
    if stats["brightness"] < 0.22:
        light = "Luz baja"
    elif stats["brightness"] > 0.72:
        light = "Muy iluminado"
    else:
        light = "Luz correcta"
    result = {"version": VERSION, "sha256": asset["sha256"], "duration": duration, "has_video": True, "is_image": False,
              **stats, "scenes": scenes, "faces": faces, "face_detector": "opencv-haar-frontalface" if faces or faces_note is None else None,
              "faces_note": faces_note, **voice,
              "summary": f"{light}. {len(scenes)} cambios de plano, {len(faces)} instantes con cara, {len(voice['voiced'])} tramos de voz."}
    _save(asset["sha256"], result)
    progress("Ficha lista")
    return result


def _save(sha256: str, result: dict) -> None:
    path = cache_path(sha256)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    temp.replace(path)


def face_at(ficha: dict | None, second: float) -> dict | None:
    """Cara mas cercana a un segundo del archivo (tolerancia 1,2 s)."""
    if not ficha:
        return None
    best = None
    for face in ficha.get("faces", []):
        distance = abs(float(face["t"]) - second)
        if distance <= 1.2 and (best is None or distance < abs(float(best["t"]) - second)):
            best = face
    return best
