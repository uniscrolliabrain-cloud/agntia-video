"""Process already uploaded assets; paid analysis is explicit opt-in."""
import os
from pydantic import Field
from .models import StrictModel
from .cinematic_detection import DetectionOptions
from . import cinematic_detection as detection, cinematic_extraction as library, cinematic_analysis as analysis, storage

class Batch(StrictModel):
    asset_ids: list[str] = Field(min_length=1,max_length=100)
    detection: DetectionOptions = Field(default_factory=DetectionOptions)
    analyze: bool = False

def validate(pid, options):
    project = storage.read(pid)
    index = {a["id"]:a for a in project["assets"]}
    ids = list(dict.fromkeys(options.asset_ids))
    for aid in ids:
        storage.identifier(aid)
        if aid not in index or not index[aid]["has_video"]:
            raise ValueError("La selección contiene un archivo que no es vídeo o no pertenece al proyecto")
    if options.analyze and not os.getenv("GEMINI_API_KEY"):
        raise ValueError("Configura GEMINI_API_KEY antes de solicitar análisis")
    return ids

def run(pid, options: Batch, progress=lambda _:None):
    ids = validate(pid,options)
    results = []
    for n, aid in enumerate(ids,1):
        item = {"asset_id":aid,"status":"done","clip_ids":[],"errors":[]}
        try:
            progress(f"Vídeo {n}/{len(ids)}: detectando planos")
            asset = next(a for a in storage.read(pid)["assets"] if a["id"] == aid)
            if storage.fingerprint(storage.asset_path(pid,asset)) != asset["sha256"]:
                raise ValueError("El original cambió")
            found = asset.get("shot_detection") or {}
            if not (found.get("source_sha256")==asset["sha256"] and found.get("algorithm")==detection.VERSION and found.get("options")==options.detection.model_dump()):
                found = detection.detect(storage.asset_path(pid,asset),options.detection,progress)
                found["source_sha256"]=asset["sha256"]
                with storage.LOCK:
                    current=storage.read(pid)
                    target=next(a for a in current["assets"] if a["id"]==aid and a["sha256"]==asset["sha256"])
                    target["shot_detection"]=found
                    current["revision"]+=1
                    storage.write(current)
            records=library.extract(pid,asset,found,progress)
            item["clip_ids"]=[r["id"] for r in records]
            if options.analyze:
                for i, record in enumerate(records,1):
                    progress(f"Vídeo {n}/{len(ids)}: ficha {i}/{len(records)}")
                    try:
                        analysis.analyze(record["id"],progress)
                    except Exception:
                        item["errors"].append({"clip_id":record["id"],"stage":"analysis","message":"No se pudo completar la ficha; vuelve a intentar"})
        except Exception:
            item["errors"].append({"stage":"source","message":"No se pudo completar el procesamiento del vídeo; revisa el original y reintenta"})
        if item["errors"]:
            item["status"]="partial" if item["clip_ids"] else "error"
        results.append(item)
    return {"results":results,"clip_count":len({cid for item in results for cid in item["clip_ids"]}),
            "batch_status":"done" if all(i["status"]=="done" for i in results) else "partial" if any(i["clip_ids"] for i in results) else "error"}
