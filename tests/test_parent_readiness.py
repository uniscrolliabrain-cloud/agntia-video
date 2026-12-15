from agntia.parent_readiness import check

def test_parent_readiness(tmp_path, monkeypatch):
    for key in ("DEEPSEEK_API_KEY", "GEMINI_API_KEY", "ELEVENLABS_API_KEY", "ANAM_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("AGNTIA_ACCESS_TOKEN", "x" * 32)
    monkeypatch.setattr("agntia.parent_readiness.shutil.which", lambda name: "/bin/" + name)
    assert check(tmp_path)["ready"]
    monkeypatch.setenv("GEMINI_API_KEY", "fixture")
    assert not check(tmp_path)["ready"]
    monkeypatch.delenv("GEMINI_API_KEY")
    monkeypatch.delenv("AGNTIA_ACCESS_TOKEN")
    assert not check(tmp_path)["ready"]

def test_missing_ffmpeg(tmp_path, monkeypatch):
    monkeypatch.setattr("agntia.parent_readiness.shutil.which", lambda name: None)
    assert not check(tmp_path)["ready"]
    assert not check(tmp_path)["ffmpeg"]

def test_storage_not_directory(tmp_path):
    file = tmp_path / "file"
    file.write_text("fixture")
    assert not check(file)["storage_writable"]
