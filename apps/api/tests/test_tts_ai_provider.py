"""Offline TTS.ai contracts. No credentials, network, model downloads or paid calls."""
from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import urllib.error
import wave

import pytest

from vozonda_api import render_tts_ai as renderer
from vozonda_api.providers import tts_ai


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    for name in list(os.environ):
        if "TTS_AI_" in name:
            monkeypatch.delenv(name)
    monkeypatch.setenv("TTS_AI_API_KEY", "fake-secret")
    monkeypatch.setenv("TTS_AI_MODEL", "test-model")
    monkeypatch.setenv("TTS_AI_ALLOWED_MODELS", "test-model,other-model")
    monkeypatch.setenv("TTS_AI_VOICE", "voice-a")
    monkeypatch.setattr(renderer, "open_request", lambda *a, **kw: pytest.fail("unexpected HTTP"))


def wav_bytes(rate=24000):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        wav.writeframes(b"\x01\x00" * 240)
    return buf.getvalue()


def test_discovery_is_light_and_readiness(monkeypatch):
    assert tts_ai.META.id == "tts_ai" and tts_ai.META.renderer == "render_tts_ai.py"
    assert tts_ai.META.commercial_use is False
    assert tts_ai.is_installed()
    assert tts_ai.SPEAKERS[0]["id"] == "fa_IR-amir-medium"
    monkeypatch.setenv("TTS_AI_MODEL", "typo")
    assert not tts_ai.is_installed()
    monkeypatch.setenv("TTS_AI_MODEL", "")
    assert not tts_ai.is_installed()


@pytest.mark.parametrize("config", [
    {"speed": .49}, {"speed": 2.01}, {"speed": True}, {"speed": float("nan")},
    {"pitch": 1}, {"temperature": .5}, {"exaggeration": .5}, {"stream": True},
    {"mode": "stream"}, {"max_chars": 0}, {"poll_timeout": 301},
    {"instructions": "calm"}, {"pronunciations": "no"},
    {"instructions": False}, {"allowed_models": "test-model"},
    {"pronunciations": {"a": 3}}, {"pronunciations": [{"word": "a"}]},
    {"pronunciations": [{"word": "a", "replacement": "b", "case_sensitive": "yes"}]},
])
def test_invalid_controls_fail_before_http(tmp_path, config):
    with pytest.raises(ValueError):
        renderer.render_segment("سلام", "voice-a", tmp_path / "bad.wav", voice_config=config)


@pytest.mark.parametrize("speed", [.5, .9, 1, 1.1, 2])
@pytest.mark.parametrize("language,expected", [("Persian", "fa"), ("fa-IR", "fa"), ("auto", None)])
def test_supported_speed_language(speed, language, expected):
    body = renderer.payload("سلام", "voice-a", "test-model", "wav", {"speed": speed}, language)
    assert body["speed"] == speed and body.get("language") == expected
    assert body["stream"] is False


@pytest.mark.parametrize("rules", [{"AI": "هوش مصنوعی"}, [{"word": "AI", "replacement": "هوش مصنوعی", "case_sensitive": True}]])
def test_instructions_and_pronunciations(rules):
    cfg = {"instructions": "calm", "instruction_models": ["test-model"], "pronunciations": rules}
    body = renderer.payload("AI", "voice-a", "test-model", "wav", cfg)
    assert body["instructions"] == "calm" and body["pronunciations"] == rules
    with pytest.raises(ValueError):
        renderer.payload("AI", "a", "test-model", "wav", {**cfg, "instructions": "x" * 501})


def test_voice_config_env(monkeypatch):
    monkeypatch.setenv("TTS_AI_VOICE_CONFIG", '{"speed":0.9}')
    assert renderer.settings() == {"speed": .9}


@pytest.mark.parametrize("voice", ["", "uv_example", "marketplace:paid", "bad\nvoice"])
def test_invalid_or_surcharged_voices(voice):
    with pytest.raises(ValueError):
        renderer.payload("hello", voice, "test-model", "wav", {})


def test_direct_wav_controls_and_metadata(monkeypatch, tmp_path):
    requests = []
    def respond(request, **kw):
        requests.append(request)
        return io.BytesIO(wav_bytes())
    monkeypatch.setattr(renderer, "open_request", respond)
    out = tts_ai.render_segment("سلام", "voice-a", tmp_path / "ok.wav", language="fa",
                                voice_config={"speed": .95})
    body = json.loads(requests[0].data)
    assert requests[0].full_url == renderer.BASE + "/tts/"
    assert body["model"] == "test-model" and body["speed"] == .95
    metadata = out.with_suffix(".wav.metadata.json").read_text(encoding="utf-8")
    assert "fake-secret" not in metadata and json.loads(metadata)["duration_s"] == .01


def test_queued_poll_download_without_bearer(monkeypatch, tmp_path):
    requests = []
    replies = [json.dumps({"uuid": "a" * 32, "status": "queued", "credits_used": 3}).encode(),
               b'{"status":"processing"}',
               b'{"status":"completed","result_url":"https://api.tts.ai/static/downloads/file/output.wav?sig=private"}',
               wav_bytes()]
    def respond(request, **kw):
        requests.append(request)
        return io.BytesIO(replies.pop(0))
    monkeypatch.setattr(renderer, "open_request", respond)
    monkeypatch.setattr(renderer.time, "sleep", lambda _: None)
    out = renderer.render_segment("hi", "voice-a", tmp_path / "queue.wav")
    assert [r.get_method() for r in requests] == ["POST", "GET", "GET", "GET"]
    assert requests[1].get_header("Authorization") == "Bearer fake-secret"
    assert requests[-1].get_header("Authorization") is None
    metadata = out.with_suffix(".wav.metadata.json").read_text(encoding="utf-8")
    assert "private" not in metadata and "result_url" not in metadata


@pytest.mark.parametrize("status", ["failed", "unrecognized"])
def test_failed_job_is_unknown_never_reposted(monkeypatch, tmp_path, status):
    captured = []
    replies = [json.dumps({"uuid": "a" * 32}).encode(), json.dumps({"status": status, "error": "private"}).encode()]
    def respond(req, **kw):
        captured.append(req)
        return io.BytesIO(replies.pop(0))
    monkeypatch.setattr(renderer, "open_request", respond)
    with pytest.raises(renderer.SynthesisUnknown) as exc:
        renderer.render_segment("hi", "voice-a", tmp_path / "failed.wav")
    assert [r.get_method() for r in captured] == ["POST", "GET"]
    assert "private" not in str(exc.value)


def test_poll_deadline_never_reposts(monkeypatch, tmp_path):
    captured = []
    def respond(req, **kw):
        captured.append(req)
        return io.BytesIO(json.dumps({"uuid": "a" * 32}).encode())
    clock = iter([0, 2])
    monkeypatch.setattr(renderer, "open_request", respond)
    monkeypatch.setattr(renderer.time, "monotonic", lambda: next(clock))
    with pytest.raises(renderer.SynthesisUnknown) as exc:
        renderer.render_segment("hi", "voice-a", tmp_path / "deadline.wav", voice_config={"poll_timeout": 1})
    assert len(captured) == 1
    assert exc.value.diagnostic == {"category": "poll_deadline", "stage": "poll", "http_status": None}


def test_redirects_disabled():
    assert renderer.NoRedirect().redirect_request(None, None, 302, "", {}, "https://evil.test/") is None


@pytest.mark.parametrize("error,category,status", [
    (TimeoutError("private body or key"), "timeout", None),
    (urllib.error.URLError(TimeoutError("private signed URL")), "timeout", None),
    (urllib.error.URLError("private exception text"), "transport_error", None),
    (ValueError("private body"), "invalid_body", None),
    (urllib.error.HTTPError("https://private.test/?key=private", 503, "private", {}, None), "http_error", 503),
    (urllib.error.HTTPError("https://private.test/?key=private", 408, "private", {}, None), "http_error", 408),
])
def test_safe_submit_diagnostic_categories(monkeypatch, tmp_path, error, category, status):
    calls = []
    def respond(req, **kw):
        calls.append(req)
        raise error
    monkeypatch.setattr(renderer, "open_request", respond)
    with pytest.raises(renderer.SynthesisUnknown) as exc:
        renderer.render_segment("hi", "voice-a", tmp_path / "unknown.wav")
    assert len(calls) == 1
    assert exc.value.diagnostic == {"category": category, "stage": "submit", "http_status": status}
    assert "private" not in str(exc.value) + json.dumps(exc.value.diagnostic)


@pytest.mark.parametrize("raw,category", [
    (b'{"uuid":', "invalid_body"), (b'{"status":"queued"}', "missing_uuid"),
    (b'{"uuid":"private-invalid"}', "missing_uuid"), (b'{"error":"private"}', "invalid_body"),
])
def test_safe_submit_response_diagnostic(monkeypatch, tmp_path, raw, category):
    monkeypatch.setattr(renderer, "open_request", lambda *a, **kw: io.BytesIO(raw))
    with pytest.raises(renderer.SynthesisUnknown) as exc:
        renderer.render_segment("hi", "voice-a", tmp_path / "bad.wav")
    assert exc.value.diagnostic == {"category": category, "stage": "submit_response", "http_status": None}
    assert "private" not in str(exc.value) + json.dumps(exc.value.diagnostic)


@pytest.mark.parametrize("reply,category,status", [
    (urllib.error.HTTPError("https://private.test", 403, "private", {}, None), "http_error", 403),
    (TimeoutError("private"), "timeout", None),
    (b'{"status":"failed","error":"private"}', "job_failed", None),
    (b'{"status":"private"}', "unknown_job_status", None),
    (b'{"status":"completed","result_url":"https://private.test/?key=private"}', "unsafe_result_url", None),
    (b'private-invalid-json', "invalid_body", None),
])
def test_safe_poll_diagnostics_never_repost(monkeypatch, tmp_path, reply, category, status):
    calls = []
    def respond(req, **kw):
        calls.append(req)
        if len(calls) == 1:
            return io.BytesIO(json.dumps({"uuid": "a" * 32}).encode())
        if isinstance(reply, Exception):
            raise reply
        return io.BytesIO(reply)
    monkeypatch.setattr(renderer, "open_request", respond)
    with pytest.raises(renderer.SynthesisUnknown) as exc:
        renderer.render_segment("hi", "voice-a", tmp_path / "bad.wav")
    assert [r.get_method() for r in calls] == ["POST", "GET"]
    assert exc.value.diagnostic == {"category": category, "stage": "poll", "http_status": status}
    assert "private" not in str(exc.value) + json.dumps(exc.value.diagnostic)


def test_safe_download_diagnostic(monkeypatch, tmp_path):
    calls = []
    def respond(req, **kw):
        calls.append(req)
        if len(calls) == 1:
            return io.BytesIO(json.dumps({"uuid": "a" * 32}).encode())
        if len(calls) == 2:
            return io.BytesIO(b'{"status":"completed","result_url":"https://api.tts.ai/static/downloads/a/output.wav?sig=private"}')
        raise urllib.error.HTTPError(req.full_url, 503, "private", {}, None)
    monkeypatch.setattr(renderer, "open_request", respond)
    with pytest.raises(renderer.SynthesisUnknown) as exc:
        renderer.render_segment("hi", "voice-a", tmp_path / "bad.wav")
    assert [r.get_method() for r in calls] == ["POST", "GET", "GET"]
    assert calls[-1].get_header("Authorization") is None
    assert exc.value.diagnostic == {"category": "http_error", "stage": "download", "http_status": 503}
    assert "private" not in str(exc.value) + json.dumps(exc.value.diagnostic)


def test_safe_invalid_audio_diagnostic(monkeypatch, tmp_path):
    monkeypatch.setattr(renderer, "open_request", lambda *a, **kw: io.BytesIO(b"private-not-audio"))
    with pytest.raises(renderer.SynthesisUnknown) as exc:
        renderer.render_segment("hi", "voice-a", tmp_path / "bad.wav")
    assert exc.value.diagnostic == {"category": "invalid_audio", "stage": "validate_audio", "http_status": None}
    assert "private" not in str(exc.value) + json.dumps(exc.value.diagnostic)


def test_legacy_unknown_is_undiagnosed():
    assert renderer.SynthesisUnknown("UNKNOWN").diagnostic == {
        "category": "undiagnosed", "stage": "unknown", "http_status": None}


@pytest.mark.parametrize("url", ["http://api.tts.ai/static/downloads/a", "https://evil.test/a",
    "https://api.tts.ai@example.org/static/downloads/a", "https://api.tts.ai:8443/static/downloads/a",
    "https://api.tts.ai/v1/tts/", "file:///etc/passwd"])
def test_download_ssrf_guard(url):
    with pytest.raises(ValueError):
        renderer.audio_url(url)


@pytest.mark.parametrize("status,kind", [(400, renderer.SynthesisRejected), (401, renderer.SynthesisRejected),
    (402, renderer.SynthesisRejected), (429, renderer.SynthesisRejected), (408, renderer.SynthesisUnknown),
    (500, renderer.SynthesisUnknown), (302, renderer.SynthesisUnknown)])
def test_no_retry_and_safe_errors(monkeypatch, tmp_path, status, kind):
    requests = []
    def fail(request, **kw):
        requests.append(request)
        raise urllib.error.HTTPError(request.full_url, status, "fake-secret", {}, io.BytesIO(b"fake-secret"))
    monkeypatch.setattr(renderer, "open_request", fail)
    with pytest.raises(kind) as exc:
        renderer.render_segment("hi", "voice-a", tmp_path / "bad.wav")
    assert len(requests) == 1 and "fake-secret" not in str(exc.value)


@pytest.mark.parametrize("body", [b'{"error":"private"}', b'{"status":"queued"}', b'{}', b'<html>error</html>', b''])
def test_invalid_success_unknown_preserves_existing(monkeypatch, tmp_path, body):
    monkeypatch.setattr(renderer, "open_request", lambda *a, **kw: io.BytesIO(body))
    out = tmp_path / "existing.wav"
    out.write_bytes(b"original")
    with pytest.raises(renderer.SynthesisUnknown):
        renderer.render_segment("hi", "voice-a", out)
    assert out.read_bytes() == b"original"


@pytest.mark.parametrize("fmt,data", [("mp3", b"ID3example"), ("ogg", b"OggSexample"), ("flac", b"fLaCexample")])
def test_compressed_signature_only(monkeypatch, tmp_path, fmt, data):
    monkeypatch.setattr(renderer, "open_request", lambda *a, **kw: io.BytesIO(data))
    out = renderer.render_segment("hi", "voice-a", tmp_path / ("ok." + fmt))
    assert json.loads(out.with_suffix(out.suffix + ".metadata.json").read_text())["duration_s"] is None


def test_truncated_wav_rejected():
    with pytest.raises(ValueError):
        renderer.validate_audio(wav_bytes()[:-4], "wav")


def test_catalog_read_only(monkeypatch):
    captured = []
    def respond(req, **kw):
        captured.append(req)
        return io.BytesIO(b'{"voices":[]}')
    monkeypatch.setattr(renderer, "open_request", respond)
    assert tts_ai.catalog("voices") == {"voices": []}
    assert captured[0].get_method() == "GET"


def test_preflight_all_turns_before_any_http(tmp_path):
    cfg = {"out": str(tmp_path / "out.wav"), "segments": [{"speaker": "a", "text": "one"},
           {"speaker": "b", "text": "two"}], "voices": {"a": "voice-a", "b": "bad\nvoice"}}
    with pytest.raises(ValueError):
        renderer.render_config(cfg)


def test_plain_file_stdlib_pipeline_httpx_blocked(tmp_path):
    wrapper = tmp_path / "wrapper.py"
    wrapper.write_text("import builtins,io,runpy,sys,urllib.request,wave\n"
        "old=builtins.__import__\n"
        "def guard(name,*a,**kw):\n"
        " if name.split('.')[0] in ('httpx','torch','requests'): raise AssertionError('heavy import')\n"
        " return old(name,*a,**kw)\n"
        "builtins.__import__=guard\n"
        "buf=io.BytesIO()\nw=wave.open(buf,'wb')\nw.setparams((1,2,24000,0,'NONE','not compressed'))\n"
        "w.writeframes(b'\\0\\0'*240)\nw.close()\n"
        "class Opener:\n def open(self,*a,**kw): return io.BytesIO(buf.getvalue())\n"
        "urllib.request.build_opener=lambda *a,**kw:Opener()\n"
        "script=sys.argv.pop(1)\nrunpy.run_path(script,run_name='__main__')\n", encoding="utf-8")
    out = tmp_path / "out.wav"
    cfg = tmp_path / "cfg.json"
    cfg.write_text(json.dumps({"out": str(out), "gap_ms": 0, "segments": [
        {"speaker": "a", "text": "one"}, {"speaker": "b", "text": "two"}],
        "voices": {"a": {"timbre": "voice-a", "speed": .95}, "b": "voice-b"}}), encoding="utf-8")
    environment = dict(os.environ, VOZONDA_ENV_FILE=str(tmp_path / "nonexistent.env"))
    result = subprocess.run([sys.executable, "-S", str(wrapper), renderer.__file__, "--config", str(cfg)],
        env=environment, capture_output=True, timeout=15, check=False)
    assert result.returncode == 0, result.stderr.decode()
    with wave.open(str(out)) as wav:
        assert wav.getnframes() == 480
    assert len(json.loads(out.with_suffix(".timing.json").read_text())) == 2
