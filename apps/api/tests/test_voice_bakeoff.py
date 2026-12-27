import json
import wave
from dataclasses import replace
from types import SimpleNamespace

import pytest

from vozonda_api.podcast_content import voice_bakeoff as bake


@pytest.fixture
def settings(monkeypatch, tmp_path):
    voices = tmp_path / "voices.bin"
    voices.touch()
    monkeypatch.setenv("KOKORO_VOICES", str(voices))
    monkeypatch.delenv("KOKORO_URL", raising=False)
    monkeypatch.delenv("VOZONDA_KOKORO_URL", raising=False)
    return replace(bake.load_settings(), language="en", piper_model="")


def test_identical_input_and_separate_outputs(settings, tmp_path, monkeypatch):
    seen = []

    def renderer(provider, config):
        def render(text, path):
            seen.append((provider.provider_id, text))
            with wave.open(str(path), "wb") as out:
                out.setparams((1, 2, 8000, 0, "NONE", ""))
                out.writeframes(b"\x00\x10\x00\xf0" * 8000)

        return SimpleNamespace(state="local", available=lambda: True, render=render)

    monkeypatch.setattr(bake, "select_provider", lambda s: (SimpleNamespace(
        provider_id=s.tts_engine, location="local"), ""))
    monkeypatch.setattr(bake, "create_renderer", renderer)
    folder = tmp_path / "trial"
    report = bake.compare("same\ntext", ["kokoro", "piper"], settings, folder)
    assert seen == [("kokoro", "same\ntext"), ("piper", "same\ntext")]
    assert json.loads((folder / "report.json").read_text()) == report
    for name, result in report["results"].items():
        assert result["status"] == "passed" and result["qa"]["duration_s"] == 2
        assert result["wav"] == f"{name}.wav" and (folder / result["wav"]).is_file()
    with pytest.raises(FileExistsError):
        bake.compare("other", ["piper"], settings, folder)


def test_remote_and_invalid_inputs_never_dispatch(settings, tmp_path, monkeypatch):
    monkeypatch.setattr(bake, "select_provider", lambda s: pytest.fail("unexpected provider lookup"))
    for text, engines in [("", ["piper"]), ("x", ["piper", "piper"]), ("x", ["cloud"])]:
        with pytest.raises(ValueError):
            bake.compare(text, engines, settings, tmp_path / "invalid")
    monkeypatch.setenv("KOKORO_URL", "https://example.org")
    row = bake.compare("x", ["kokoro"], settings, tmp_path / "blocked")["results"]["kokoro"]
    assert row["status"] == "blocked"


def test_failed_provider_does_not_hide_next_result(settings, tmp_path, monkeypatch):
    def select(s):
        if s.tts_engine == "piper":
            raise RuntimeError("private error")
        return None, "unavailable"

    monkeypatch.setattr(bake, "select_provider", select)
    report = bake.compare("x", ["piper", "kokoro"], settings, tmp_path / "trial")
    assert [r["status"] for r in report["results"].values()] == ["failed", "blocked"]
    assert "private error" not in str(report)
