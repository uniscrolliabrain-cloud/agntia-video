"""Local shot segmentation. Source timestamps, never montage timestamps."""
import math
import re
from pathlib import Path
from pydantic import Field
from . import media
from .models import StrictModel

VERSION = "ffmpeg-scene-v2"

class DetectionOptions(StrictModel):
    threshold: float = Field(default=0.30, gt=0, lt=1)
    gradual: bool = True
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
    candidates = [float(t) for t in re.findall(r"\bpts_time:([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)", result.stderr)]
    gradual = detect_gradual(path, progress) if options.gradual else []
    # Gradual candidates require operator review; do not silently split on brightness changes.
    return {"algorithm": VERSION, "options": options.model_dump(),
            "duration": meta["duration"], "candidate_count": len(candidates),
            "shots": partition(meta["duration"], candidates, options.min_shot_seconds),
            "transitions": gradual,
            "limitations": ["Gradual luminance ramps are candidates only; dissolves between similarly lit scenes are not reliably detected."]}

def gradual_candidates(samples, minimum_change=0.16):
    """Conservative monotonic luminance ramps, not arbitrary dissolves.
    Samples are (seconds, normalized mean luminance).
    """
    runs = []
    start = None
    direction = 0
    for i in range(1, len(samples)):
        t, value = samples[i]
        prev_t, prev = samples[i-1]
        delta = value - prev
        sign = 1 if delta >= 0.008 else -1 if delta <= -0.008 else 0
        if not sign or t-prev_t > 0.3 or sign != direction:
            if start is not None:
                runs.append((start, i-1))
            start = i-1 if sign else None
            direction = sign
    if start is not None:
        runs.append((start, len(samples)-1))
    found = []
    for a,b in runs:
        t0,v0=samples[a]
        t1,v1=samples[b]
        if 0.4 <= t1-t0 <= 3.0 and abs(v1-v0)>=minimum_change and (min(v0,v1)<=0.12 or max(v0,v1)>=0.88):
            found.append({"start":t0,"end":t1,"time":(t0+t1)/2,
                          "kind":"fade_candidate","review_required":True})
    return found

def detect_gradual(path, progress):
    progress("Buscando candidatos a fundidos")
    result=media.run(["ffmpeg","-nostdin","-hide_banner","-loglevel","error",
        "-i",str(path),"-map","0:V:0","-an","-sn","-dn","-vf",
        "setpts=PTS-STARTPTS,fps=10,scale=64:64,signalstats,metadata=mode=print:file=-",
        "-f","null","-"],timeout=1800)
    samples=[]
    stamp=None
    for line in result.stdout.splitlines():
        if line.startswith("frame:"):
            match=re.search(r"\bpts_time:([0-9.eE+-]+)",line)
            stamp=float(match.group(1)) if match else None
        elif line.startswith("lavfi.signalstats.YAVG=") and stamp is not None:
            value=float(line.split("=",1)[1])/255
            if math.isfinite(value) and math.isfinite(stamp):
                samples.append((stamp,value))
            stamp=None
    return gradual_candidates(samples)
