"""Offline audiovisual planning; not a render command."""
from typing import Annotated, Literal
from pydantic import Field, StringConstraints, model_validator
from .models import StrictModel

Ref = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=256)]
Millis = Annotated[int, Field(strict=True, ge=0, le=86400000)]
Digest = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]

class Scene(StrictModel):
    id: Ref
    narrative_ref: Ref
    duration_ms: Annotated[int, Field(strict=True, gt=0, le=86400000)]
    asset_refs: list[Ref] = Field(max_length=100)

class MediaRights(StrictModel):
    asset_ref: Ref
    status: Literal["licensed", "original", "unknown", "reference_only"]
    evidence_ref: Ref | None = None

class Storyboard(StrictModel):
    project_ref: Ref
    script_ref: Ref
    brand_revision_ref: Ref | None = None
    format: Literal["vertical", "landscape", "square"]
    scenes: list[Scene] = Field(min_length=1, max_length=500)
    rights: list[MediaRights] = Field(max_length=2000)

def prepare_storyboard(raw):
    x = Storyboard.model_validate(raw)
    if len({s.id for s in x.scenes}) != len(x.scenes) or len({a.asset_ref for a in x.rights}) != len(x.rights):
        raise ValueError("DUPLICATE_ID")
    rights = {a.asset_ref: a for a in x.rights}
    blockers = [] if x.brand_revision_ref else ["brand_revision"]
    cursor = 0
    timeline = []
    for s in x.scenes:
        for ref in s.asset_refs:
            a = rights.get(ref)
            if not a or a.status not in ("licensed", "original") or not a.evidence_ref:
                blockers.append("rights:" + ref)
        timeline.append({"scene_id": s.id, "start_ms": cursor, "end_ms": cursor + s.duration_ms})
        cursor += s.duration_ms
    if cursor > 86400000:
        raise ValueError("STORYBOARD_TOO_LONG")
    return {"project_ref": x.project_ref, "timeline": timeline, "duration_ms": cursor,
            "blockers": list(dict.fromkeys(blockers)), "state": "needs_input" if blockers else "review_required",
            "authorizes_render": False}

class ExportEvidence(StrictModel):
    project_ref: Ref
    revision_hash: Digest
    kind: Literal["preview", "final_export"]
    artifact_ref: Ref

class ExportPresentation(StrictModel):
    project_ref: Ref
    revision_hash: Digest
    state: Literal["draft", "rendering", "preview_ready", "exported", "unknown", "failed"]
    evidence: ExportEvidence | None = None

def describe_export(raw):
    x = ExportPresentation.model_validate(raw)
    e = x.evidence
    bound = e is not None and e.project_ref == x.project_ref and e.revision_hash == x.revision_hash
    ready = bound and ((x.state == "preview_ready" and e.kind == "preview") or (x.state == "exported" and e.kind == "final_export"))
    return {"claim": x.state if ready else "unconfirmed",
            "phase": "result_explanation" if ready else "explanation" if x.state == "draft" else "blocked_explanation",
            "authorizes_delivery": False}
