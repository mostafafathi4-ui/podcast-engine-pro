import json
import wave

import pytest

from vozonda_api.podcast_content.english_probes import matrix


def test_local_dry_and_music_matrix(tmp_path):
    from vozonda_api.music import JINGLE_PALETTES

    manifest = [{"name": "A & B", "language": "en-US", "file": "voice-1.wav"}]
    (tmp_path / "voices.json").write_text(json.dumps(manifest))
    (tmp_path / "script.txt").write_text("One < two")
    with wave.open(str(tmp_path / "voice-1.wav"), "wb") as out:
        out.setparams((1, 2, 8000, 0, "NONE", ""))
        out.writeframes(b"\x00\x10\x00\xf0" * 32000)
    report = matrix(tmp_path)
    samples = report["baselines"][0]["samples"]
    assert report["signal_checks_passed"]
    assert {s["effect"] for s in samples} == {"dry", *JINGLE_PALETTES}
    assert all(s["qa"]["duration_s"] > 8 for s in samples[1:])
    assert len({(tmp_path / s["file"]).read_bytes() for s in samples}) == len(samples)
    assert "A &amp; B" in (tmp_path / "index.html").read_text()
    assert 'role="main"' in (tmp_path / "index.html").read_text()
    assert all(r["status"] == "not rendered" for r in report["curated_english_voices"])
    with pytest.raises(FileExistsError):
        matrix(tmp_path)


@pytest.mark.parametrize("name,lang", [("../voice-1.wav", "en"), ("voice-1.wav", "fa")])
def test_manifest_is_local_english_only(tmp_path, name, lang):
    (tmp_path / "voices.json").write_text(json.dumps([{"name": "A", "language": lang, "file": name}]))
    (tmp_path / "script.txt").write_text("One")
    with pytest.raises(ValueError, match="manifest"):
        matrix(tmp_path)
    assert not (tmp_path / "mixes").exists()
