"""Explicit text embeddings; no network on ordinary lexical search."""
import hashlib
import json
import math
import os
import tempfile
from pathlib import Path
from . import cinematic_extraction as library, providers, storage

VERSION = "cinematic-text-v1"
DIMENSIONS = 768

def model():
    return os.getenv("GEMINI_EMBEDDING_MODEL", "gemini-embedding-001")

def normalize(values):
    if not isinstance(values,list) or len(values)!=DIMENSIONS or any(isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) for v in values):
        raise ValueError("Vector de embeddings inválido")
    norm = math.hypot(*values)
    if not math.isfinite(norm) or norm<=0:
        raise ValueError("Vector sin magnitud válida")
    return [v/norm for v in values]

def embed(text, task, selected_model):
    key=os.getenv("GEMINI_API_KEY")
    if not key:
        raise ValueError("Configura GEMINI_API_KEY para embeddings")
    result=providers.request_json(
        f"https://generativelanguage.googleapis.com/v1beta/models/{selected_model}:embedContent",
        {"x-goog-api-key":key},
        {"model":"models/"+selected_model,"content":{"parts":[{"text":text}]},
         "taskType":task,"outputDimensionality":DIMENSIONS})
    try:
        return normalize(result["embedding"]["values"])
    except (KeyError,TypeError):
        raise ValueError("El proveedor no devolvió un vector válido") from None

def document(record):
    card=record.get("cinematography")
    if not card:
        return None
    # Canonical serialization; do not embed filenames or private project references.
    return json.dumps(card,ensure_ascii=False,sort_keys=True,separators=(",",":"))

def identity(record, selected_model):
    text=document(record)
    if text is None:
        return None
    return hashlib.sha256(json.dumps([VERSION,selected_model,DIMENSIONS,text],ensure_ascii=False).encode()).hexdigest()

def cached(record, selected_model):
    key=identity(record,selected_model)
    if not key:
        return None
    path=storage.DATA/"cinematic_embeddings"/(key+".json")
    try:
        data=json.loads(path.read_text(encoding="utf-8"))
        if data.get("key")!=key or data.get("model")!=selected_model:
            return None
        return normalize(data["vector"])
    except (FileNotFoundError,ValueError,TypeError,KeyError):
        return None

def index(record, selected_model):
    text=document(record)
    if text is None:
        return "missing_card"
    if cached(record,selected_model) is not None:
        return "cached"
    key=identity(record,selected_model)
    vector=embed(text,"RETRIEVAL_DOCUMENT",selected_model)
    with storage.LOCK:
        current=library.read_clip(record["id"])
        if identity(current,selected_model)!=key:
            raise ValueError("La ficha cambió durante la indexación")
        target=storage.DATA/"cinematic_embeddings"/(key+".json")
        target.parent.mkdir(parents=True,exist_ok=True)
        with tempfile.NamedTemporaryFile(mode="w",encoding="utf-8",dir=target.parent,delete=False) as handle:
            temp=Path(handle.name)
            json.dump({"key":key,"model":selected_model,"vector":vector},handle,allow_nan=False)
        try:
            temp.replace(target)
        finally:
            temp.unlink(missing_ok=True)
    return "indexed"

def index_batch(records, progress=lambda _:None):
    selected_model=model()
    result={"indexed":0,"cached":0,"missing_card":0,"errors":[]}
    for i,record in enumerate(records,1):
        progress(f"Indexando ficha {i}/{len(records)}")
        try:
            result[index(record,selected_model)]+=1
        except Exception:
            result["errors"].append({"clip_id":record["id"],"message":"No se pudo indexar la ficha"})
    return {"embedding_index":result,"embedding_model":selected_model}

def query_vector(query,selected_model):
    return embed(query,"RETRIEVAL_QUERY",selected_model)

def similarity(a,b):
    return max(-1.0,min(1.0,math.fsum(x*y for x,y in zip(a,b))))
