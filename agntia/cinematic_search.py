"""Local lexical retrieval over current cards. No paid calls or stale index."""
import json
import re
import unicodedata
import uuid
import tempfile
from pathlib import Path
from typing import Literal
from . import cinematic_embeddings as embeddings
from pydantic import Field, model_validator
from . import cinematic_extraction as library, storage
from .models import StrictModel

def tokens(value):
    text = unicodedata.normalize("NFKD", str(value).casefold())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return set(re.findall(r"\w+", text)) - {"de","del","la","el","los","las","un","una","con","y","en","para","que"}

class Search(StrictModel):
    query: str = Field(default="", max_length=1000)
    mode: Literal["lexical","semantic","hybrid"] = "lexical"
    pid: str | None = None
    aid: str | None = None
    collection: str | None = None
    analyzed: bool | None = None
    minimum: float = Field(default=0, ge=0)
    maximum: float | None = Field(default=None, gt=0)
    axes: dict[str, str] = Field(default_factory=dict, max_length=10)
    tags: list[str] = Field(default_factory=list, max_length=20)
    offset: int = Field(default=0, ge=0)
    limit: int = Field(default=50, ge=1, le=200)

    @model_validator(mode="after")
    def validate_filters(self):
        from .cinematic_analysis import Axes
        if self.maximum is not None and self.maximum < self.minimum:
            raise ValueError("Duraciones invertidas")
        if not set(self.axes) <= set(Axes.model_fields):
            raise ValueError("Eje cinematográfico desconocido")
        return self

def search(options: Search):
    if options.pid:
        storage.read(options.pid)
    if options.aid:
        storage.identifier(options.aid)
    selected = set(read_collection(options.collection)["clip_ids"]) if options.collection else None
    query = tokens(options.query)
    semantic = options.mode != "lexical" and bool(options.query.strip())
    selected_model = embeddings.model() if semantic else None
    qvector = embeddings.query_vector(options.query, selected_model) if semantic else None
    indexed = 0
    missing = 0
    matches = []
    for record in library.list_clips(options.pid, options.aid):
        if selected is not None and record["id"] not in selected:
            continue
        card = record.get("cinematography") or {}
        duration = record["media"]["duration"]
        if duration < options.minimum or (options.maximum is not None and duration > options.maximum):
            continue
        if options.analyzed is not None and bool(card) != options.analyzed:
            continue
        if any(not tokens(v) <= tokens(card.get("axes",{}).get(k,"")) for k,v in options.axes.items()):
            continue
        if any(not tokens(t) <= tokens(card.get("tags",[])) for t in options.tags):
            continue
        title = tokens(card.get("title",""))
        tags = tokens(card.get("tags",[]))
        fields = tokens(json.dumps(card,ensure_ascii=False)) | tokens([s["name"] for s in record["sources"]])
        score = len(query & fields) + 3*len(query & title) + 2*len(query & tags)
        if semantic:
            vector = embeddings.cached(record, selected_model)
            if vector is None:
                missing += 1
                if options.mode == "semantic" or not score:
                    continue
                score = 0.3 * score / max(1, 6 * len(query))
            else:
                indexed += 1
                cosine = embeddings.similarity(qvector, vector)
                score = cosine if options.mode == "semantic" else 0.7 * ((cosine + 1)/2) + 0.3 * score / max(1, 6 * len(query))
        elif query and not score:
            continue
        matches.append({"score":score,"clip":record})
    matches.sort(key=lambda x:(-x["score"],x["clip"]["id"]))
    return {"total":len(matches),"offset":options.offset,"items":matches[options.offset:options.offset+options.limit],
            "ranking":options.mode+"-v1" if semantic else "lexical-v1",
            "indexed":indexed,"missing_embeddings":missing}

class CollectionInput(StrictModel):
    name: str = Field(min_length=1,max_length=120)
    description: str = Field(default="",max_length=2000)
    clip_ids: list[str] = Field(default_factory=list,max_length=10000)

def collection_path(cid):
    return storage.DATA / "cinematic_collections" / (storage.identifier(cid)+".json")

def read_collection(cid):
    return json.loads(collection_path(cid).read_text(encoding="utf-8"))

def list_collections():
    return [read_collection(p.stem) for p in sorted((storage.DATA/"cinematic_collections").glob("*.json"))]

def save_collection(data: CollectionInput, cid=None):
    with storage.LOCK:
        if cid is not None:
            read_collection(cid)
        else:
            cid = uuid.uuid4().hex
        ids = list(dict.fromkeys(data.clip_ids))
        for clip_id in ids:
            library.read_clip(clip_id)
        record = {**data.model_dump(),"id":cid,"clip_ids":ids}
        target = collection_path(cid)
        target.parent.mkdir(parents=True,exist_ok=True)
        with tempfile.NamedTemporaryFile(mode="w",encoding="utf-8",dir=target.parent,delete=False) as handle:
            tmp=Path(handle.name)
            json.dump(record,handle,ensure_ascii=False)
        try:
            tmp.replace(target)
        finally:
            tmp.unlink(missing_ok=True)
        return record
