"""Material ligero para ver y editar sin generar el vídeo.

Copia ligera (MP4 480 px, 25 fps, clave cada 0,5 s), onda (50 picos/s) y tira
de fotogramas (160 px como máximo, hasta 300). Va en la cola de fondo y un
fallo aquí nunca impide editar.
"""
import array
import math
import shutil
import sys
import tempfile
from pathlib import Path

from . import media, storage

KINDS = ("proxy", "wave", "strip", "image")
MEDIA_KINDS = KINDS[:3]
NAMES = {"proxy": "proxy.mp4", "wave": "wave.bin", "strip": "strip.jpg", "image": "image.png"}
PROXY_HEIGHT = 480
WAVE_RATE = 50
STRIP_MAX_SIDE = 160
STRIP_MAX_FRAMES = 300


def material_dir(pid: str, aid: str) -> Path:
    return storage.project_dir(pid) / "materials" / storage.identifier(aid)


def material_path(pid: str, aid: str, kind: str) -> Path:
    if kind not in KINDS:
        raise ValueError("Material desconocido")
    return material_dir(pid, aid) / NAMES[kind]


def _ffmpeg(args: list[str]) -> list[str]:
    # Prioridad baja y un solo hilo: nunca compite con una exportación.
    prefix = ["nice", "-n", "10"] if shutil.which("nice") else []
    return prefix + args[:-1] + ["-threads", "1", "-filter_threads", "1", "-filter_complex_threads", "1"] + args[-1:]


def make_proxy(pid: str, asset: dict, target: Path) -> None:
    source = storage.asset_path(pid, asset)
    duration = f"{float(asset['duration']):.6f}"
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(target.stem + ".tmp.mp4")
    args = ["ffmpeg", "-nostdin", "-v", "error", "-y"]
    portrait = int(asset.get("height", 0)) > int(asset.get("width", 0))
    if asset["has_video"]:
        scale = f"scale={PROXY_HEIGHT}:-2" if portrait else f"scale=-2:{PROXY_HEIGHT}"
        args += ["-i", str(source), "-t", duration, "-vf", f"{scale},fps=25,setsar=1"]
    else:
        args += ["-f", "lavfi", "-i", "color=c=0x10121a:s=480x480:r=25", "-i", str(source), "-t", duration]
    args += ["-map", "0:v:0"]
    if asset["has_audio"]:
        args += ["-map", "0:a:0" if asset["has_video"] else "1:a:0", "-af", "aresample=48000",
                 "-c:a", "aac", "-b:a", "96k", "-ac", "2", "-ar", "48000"]
    else:
        args += ["-an"]
    args += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "28", "-pix_fmt", "yuv420p",
             "-g", "12", "-keyint_min", "12", "-sc_threshold", "0", "-r", "25", "-fps_mode", "cfr",
             "-movflags", "+faststart", str(temp)]
    try:
        media.run(_ffmpeg(args), timeout=3600)
        temp.replace(target)
    finally:
        temp.unlink(missing_ok=True)


def make_wave(pid: str, asset: dict, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(target.name + ".tmp")
    if not asset["has_audio"]:
        temp.write_bytes(b"")
        temp.replace(target)
        return
    source = storage.asset_path(pid, asset)
    with tempfile.TemporaryDirectory(dir=target.parent) as directory:
        raw = Path(directory) / "audio.raw"
        media.run(_ffmpeg(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(source), "-vn", "-ac", "1",
                           "-ar", "8000", "-f", "s16le", str(raw)]), timeout=3600)
        data = raw.read_bytes()
    samples = array.array("h")
    samples.frombytes(data[: len(data) // 2 * 2])
    if sys.byteorder != "little":
        samples.byteswap()
    window = 8000 // WAVE_RATE
    count = max(1, int(round(float(asset["duration"]) * WAVE_RATE)))
    peaks = bytearray()
    for index in range(count):
        chunk = samples[index * window:(index + 1) * window]
        peak = max((abs(value) for value in chunk), default=0) / 32768
        peaks.append(min(255, int(round(peak * 255))))
    temp.write_bytes(bytes(peaks))
    temp.replace(target)


def strip_layout(asset: dict) -> dict:
    duration = float(asset["duration"])
    if not asset["has_video"]:
        return {"count": 1, "cols": 1, "rows": 1, "step": duration, "frame_width": STRIP_MAX_SIDE, "frame_height": STRIP_MAX_SIDE}
    step = max(1.0, duration / STRIP_MAX_FRAMES)
    count = max(1, min(STRIP_MAX_FRAMES, int(math.ceil(duration / step - 1e-9))))
    portrait = int(asset.get("height", 0)) > int(asset.get("width", 0))
    cols = min(count, 8 if portrait else 10)
    rows = int(math.ceil(count / cols))
    width, height = int(asset.get("width") or 16), int(asset.get("height") or 9)
    if portrait:
        frame_height = STRIP_MAX_SIDE
        frame_width = max(2, round(width / height * STRIP_MAX_SIDE / 2) * 2)
    else:
        frame_width = STRIP_MAX_SIDE
        frame_height = max(2, round(height / width * STRIP_MAX_SIDE / 2) * 2)
    return {"count": count, "cols": cols, "rows": rows, "step": step, "frame_width": frame_width, "frame_height": frame_height}


def make_strip(pid: str, asset: dict, target: Path) -> dict:
    layout = strip_layout(asset)
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(target.stem + ".tmp.jpg")
    source = storage.asset_path(pid, asset)
    if asset["has_video"]:
        scale = f"scale=-2:{layout['frame_height']}" if layout["frame_height"] == STRIP_MAX_SIDE else f"scale={layout['frame_width']}:-2"
        args = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(source), "-t", f"{float(asset['duration']):.3f}",
                "-vf", f"fps=1/{layout['step']:.6f},{scale},tile={layout['cols']}x{layout['rows']}",
                "-frames:v", "1", "-q:v", "5", str(temp)]
    else:
        args = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(source),
                "-filter_complex", "aformat=channel_layouts=mono,showwavespic=s=160x160:colors=0x9d6bf0",
                "-frames:v", "1", "-q:v", "5", str(temp)]
    try:
        media.run(_ffmpeg(args), timeout=3600)
        temp.replace(target)
    finally:
        temp.unlink(missing_ok=True)
    return layout


def make_image(pid: str, asset: dict, target: Path) -> None:
    """Una imagen subida, reducida y con su transparencia."""
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name("image.tmp.png")
    try:
        media.run(_ffmpeg(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(storage.asset_path(pid, asset)),
                           "-vf", "scale='min(1080,iw)':'min(1080,ih)':force_original_aspect_ratio=decrease,format=rgba", "-frames:v", "1", str(temp)]), timeout=120)
        temp.replace(target)
    finally:
        temp.unlink(missing_ok=True)


def pending_for(asset: dict) -> dict:
    return {"image": "pending"} if asset.get("is_image") else {kind: "pending" for kind in MEDIA_KINDS}


def _save_status(pid: str, aid: str, prepared: dict) -> None:
    with storage.LOCK:
        project = storage.read(pid)
        asset = next((a for a in project["assets"] if a["id"] == aid), None)
        if not asset:
            return
        asset["prepared"] = prepared
        storage.write(project)


def prepare_asset(pid: str, aid: str, progress=lambda message: None) -> dict:
    project = storage.read(pid)
    asset = next((a for a in project["assets"] if a["id"] == aid), None)
    if not asset:
        return {}
    prepared = pending_for(asset)
    errors: dict[str, str] = {}
    makers = {"wave": make_wave, "strip": make_strip, "proxy": make_proxy, "image": make_image}
    for kind, maker in ((kind, maker) for kind, maker in makers.items() if kind in prepared):
        progress(f"Preparando {kind}")
        try:
            target = material_path(pid, aid, kind)
            if maker is make_strip:
                layout = maker(pid, asset, target)
                prepared["strip_meta"] = layout
            else:
                maker(pid, asset, target)
            prepared[kind] = "ready"
        except Exception as exc:  # un fallo aquí no impide editar
            prepared[kind] = "error"
            errors[kind] = str(exc)[:300]
            prepared["errors"] = errors
        # Cada pieza se ve en cuanto está: no se espera a la última.
        _save_status(pid, aid, dict(prepared))
    return prepared


def schedule(pid: str, aid: str):
    from . import jobs
    return jobs.submit(pid, "materials", lambda progress: prepare_asset(pid, aid, progress),
                       lane="background", dedupe=f"materials:{aid}")


def ensure(pid: str, project: dict) -> None:
    """Al abrir un montaje: prepara lo que falte, sin duplicar trabajos."""
    from . import jobs
    changed = False
    pending: list[str] = []
    for asset in project.get("assets", []):
        prepared = asset.get("prepared")
        if not isinstance(prepared, dict):
            asset["prepared"] = pending_for(asset)
            changed = True
            pending.append(asset["id"])
            continue
        states = [prepared.get(kind) for kind in pending_for(asset)]
        if any(state == "pending" for state in states):
            pending.append(asset["id"])
    if changed:
        with storage.LOCK:
            current = storage.read(pid)
            for asset in current["assets"]:
                asset.setdefault("prepared", pending_for(asset))
            storage.write(current)
    for aid in pending:
        if not jobs.find_active(pid, f"materials:{aid}"):
            schedule(pid, aid)
