import pytest
from agntia.procedural import prepare_storyboard, describe_export

base = dict(project_ref="p", script_ref="s", brand_revision_ref="b", format="vertical", scenes=[dict(id="1", narrative_ref="n", duration_ms=1500, asset_refs=["a"]), dict(id="2", narrative_ref="n2", duration_ms=2500, asset_refs=[])], rights=[])

def test_timeline_and_rights():
    result = prepare_storyboard(base)
    assert result["duration_ms"] == 4000
    assert result["timeline"][1]["start_ms"] == 1500
    assert result["blockers"] == ["rights:a"]
    assert not result["authorizes_render"]

def test_duplicate_scene():
    with pytest.raises(ValueError):
        prepare_storyboard(dict(base, scenes=[base["scenes"][0]] * 2))

def test_preview_is_not_export():
    x = dict(project_ref="p", revision_hash="a"*64, state="exported")
    e = dict(project_ref="p", revision_hash=x["revision_hash"], kind="preview", artifact_ref="a")
    assert describe_export(dict(x, evidence=e))["claim"] == "unconfirmed"
    assert describe_export(dict(x, evidence=dict(e, kind="final_export")))["claim"] == "exported"
    assert describe_export(dict(x, evidence=dict(e, kind="final_export", revision_hash="b"*64)))["claim"] == "unconfirmed"
