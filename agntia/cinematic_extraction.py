"""Independent cinematic assets; never apply podcast render settings."""
import hashlib
import json
import math
import tempfile
from pathlib import Path
from . import media, storage

VERSION = "source-shot-h264-v1"

def clip_dir(cid: str) -> Path:
    return storage.DATA / "cinematic" / storage.identifier(cid)

def read_clip(cid: str) -> dict:
    return json.loads((clip_dir(cid) / "clip.json").read_text(encoding="utf-8"))

def list_clips(pid: str | None = None, aid: str | None = None) -> list[dict]:
    result = []
    for path in sorted((storage.DATA / "cinematic").glob("*/clip.json")):
        record = read_clip(path.parent.name)
        if any((pid is None or s["project_id"] == pid) and
               (aid is None or s["asset_id"] == aid) for s in record["sources"]):
            result.append(record)
    return result

def write_record(record: dict):
    target = clip_dir(record["id"]) / "clip.json"
    with storage.LOCK:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=target.parent,
                                         delete=False) as handle:
            temp = Path(handle.name)
            json.dump(record, handle, ensure_ascii=False, allow_nan=False)
        try:
            temp.replace(target)
        finally:
            temp.unlink(missing_ok=True)

def validate_intervals(shots: list[dict], duration: float):
    if not shots or not math.isfinite(duration) or duration <= 0:
        raise ValueError("Segmentación vacía o inválida")
    previous = 0.0
    for shot in shots:
        a, b = shot["start"], shot["end"]
        if not (math.isfinite(a) and math.isfinite(b) and a == previous and a < b <= duration):
            raise ValueError("Intervalos de plano inválidos")
        previous = b
    if previous != duration:
        raise ValueError("La segmentación no cubre el original")

def extract(pid: str, asset: dict, detection: dict, progress=lambda _: None) -> list[dict]:
    source = storage.asset_path(pid, asset)
    sha = storage.fingerprint(source)
    if sha != asset["sha256"] or sha != detection["source_sha256"]:
        raise ValueError("El original no coincide con la segmentación")
    meta = media.probe(source)
    shots = detection["shots"]
    if not meta["has_video"]:
        raise ValueError("Se necesita vídeo")
    validate_intervals(shots, meta["duration"])
    records = []
    for i, shot in enumerate(shots):
        a, b = shot["start"], shot["end"]
        key = json.dumps([VERSION, sha, a, b], separators=(",", ":"))
        cid = hashlib.sha256(key.encode()).hexdigest()[:32]
        directory = clip_dir(cid)
        directory.mkdir(parents=True, exist_ok=True)
        target = directory / "clip.mp4"
        thumb = directory / "thumbnail.jpg"
        origin = {"project_id": pid, "asset_id": asset["id"], "name": asset["name"],
                  "sha256": sha, "start": a, "end": b, "detector": detection["algorithm"]}
        progress(f"Extrayendo plano {i+1}/{len(shots)}")
        try:
            record = read_clip(cid)
        except FileNotFoundError:
            record = None
        if not (record and target.is_file() and thumb.is_file() and
                storage.fingerprint(target) == record["media_sha256"]):
            with tempfile.TemporaryDirectory(dir=directory) as work:
                video = Path(work) / "clip.mp4"
                image = Path(work) / "thumbnail.jpg"
                media.run(["ffmpeg","-nostdin","-v","error","-y","-ss",str(a),"-i",str(source),
                    "-t",str(b-a),"-map","0:V:0","-map","0:a:0?","-c:v","libx264",
                    "-preset","fast","-crf","17","-pix_fmt","yuv420p","-fps_mode","passthrough",
                    "-c:a","aac","-b:a","192k","-movflags","+faststart",str(video)])
                info = media.probe(video)
                if not info["has_video"] or abs(info["duration"]-(b-a)) > 0.15:
                    raise ValueError("La duración del clip extraído no coincide con el plano")
                media.run(["ffmpeg","-nostdin","-v","error","-y","-ss",str(info["duration"]/2),
                    "-i",str(video),"-frames:v","1","-vf","scale=480:-2",str(image)])
                digest = storage.fingerprint(video)
                video.replace(target)
                image.replace(thumb)
            record = {"id": cid, "schema_version": 1, "extraction_version": VERSION,
                "media_sha256": digest, "media": info, "sources": record["sources"] if record else [],
                "analysis_status": "pending", "cinematography": None}
        if origin not in record["sources"]:
            record["sources"].append(origin)
        write_record(record)
        records.append(record)
    return records
