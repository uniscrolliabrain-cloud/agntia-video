"""Local shot segmentation. Source timestamps, never montage timestamps."""
import math
import re
from pathlib import Path
from pydantic import Field
from . import media
from .models import StrictModel

VERSION = "ffmpeg-scene-v1"

class DetectionOptions(StrictModel):
    threshold: float = Field(default=0.30, gt=0, lt=1)
    min_shot_seconds: float = Field(default=0.25, gt=0, le=5)

def partition(duration: float, candidates: list[float], minimum: float) -> list[dict]:
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("Duración inválida")
    if not math.isfinite(minimum) or minimum <= 0:
        raise ValueError("Separación inválida")
    boundaries = [0.0]
    for t in sorted(set(candidates)):
        if math.isfinite(t) and t - boundaries[-1] >= minimum and duration - t >= minimum:
            boundaries.append(t)
    boundaries.append(duration)
    return [{"index": i, "start": a, "end": b, "duration": b-a,
             "boundary": "source_start" if i == 0 else "hard_cut_candidate"}
            for i, (a,b) in enumerate(zip(boundaries, boundaries[1:]))]

def detect(path: Path, options: DetectionOptions, progress=lambda _: None) -> dict:
    meta = media.probe(path)
    if not meta["has_video"]:
        raise ValueError("El archivo no contiene vídeo")
    progress("Detectando cambios de plano localmente")
    # Keep native frame timing; downscale spatially only. Normalize source PTS.
    vf = f"setpts=PTS-STARTPTS,scale=320:-2,select='gt(scene,{options.threshold})',showinfo"
    result = media.run(["ffmpeg","-nostdin","-hide_banner","-loglevel","info",
        "-i",str(path),"-map","0:V:0","-an","-sn","-dn","-vf",vf,
        "-fps_mode","vfr","-f","null","-"], timeout=1800)
    candidates = [float(t) for t in re.findall(r"\\bpts_time:([+-]?(?:\\d+(?:\\.\\d*)?|\\.\\d+)(?:[eE][+-]?\\d+)?)", result.stderr)]
    return {"algorithm": VERSION, "options": options.model_dump(),
            "duration": meta["duration"], "candidate_count": len(candidates),
            "shots": partition(meta["duration"], candidates, options.min_shot_seconds),
            "limitations": ["Hard-cut candidates only; gradual transitions require review."]}
