"""Offline CAMB contract coverage. No real API keys, network or synthesis."""
from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import urllib.error
import wave

import pytest

from vozonda_api import render_camb as renderer
from vozonda_api.providers import camb

MODELS = ["mars-8.1-flash-beta", "mars-8.1-pro-beta", "mars-flash", "mars-pro", "mars-instruct"]
FORMATS = ["wav", "mp3", "flac", "adts", "pcm_s16le", "pcm_s16be", "pcm_s32be", "pcm_s32le", "pcm_f32le", "pcm_f32be"]


def profiles():
    result = {}
    for model in MODELS:
        beta, instruct = "beta" in model, "instruct" in model
        result[model] = {
            "languages": ["en-us"] + (["fa-ir"] if beta or instruct else []),
            "formats": [fmt for fmt in FORMATS if not instruct or fmt not in ("mp3", "pcm_s16be")],
            "controls": ["speaking_rate", "enhance_reference_audio_quality"] + ([] if beta else [
                "maintain_source_accent", "apply_enhancement", "enhance_named_entities_pronunciation",
                "stability", "temperature", "inference_steps", "speaker_similarity", "acoustic_quality_boost"])
                + (["user_instructions"] if instruct else []),
        }
    return result


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    monkeypatch.setattr(camb, "load_env_file", lambda *a, **kw: None)
    for name in list(os.environ):
        if "CAMB_" in name:
            monkeypatch.delenv(name)
    monkeypatch.setenv("CAMB_API_KEY", "fake-secret")
    monkeypatch.setenv("CAMB_MODEL", MODELS[0])
    monkeypatch.setenv("CAMB_ALLOWED_MODELS", ",".join(MODELS))
    monkeypatch.setenv("CAMB_CAPABILITIES", json.dumps(profiles()))
    monkeypatch.setenv("CAMB_VOICE", "147339")
    monkeypatch.setenv("CAMB_LANGUAGE", "fa-ir")
    monkeypatch.setattr(renderer, "open_request", lambda *a, **kw: pytest.fail("unexpected HTTP"))


def wav_bytes(rate=48000):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        wav.writeframes(b"\1\0" * 480)
    return buf.getvalue()


def test_discovery_and_configuration(monkeypatch):
    assert camb.META.id == "camb" and camb.META.renderer == "render_camb.py"
    assert camb.META.commercial_use is False
    assert camb.is_installed()
    monkeypatch.setenv("CAMB_MODEL", "undocumented-typo")
    assert not camb.is_installed()


def test_language_specific_voice_and_server_envfile_seam(monkeypatch):
    calls = []
    monkeypatch.setattr(camb, "load_env_file", lambda: calls.append(True))
    monkeypatch.delenv("CAMB_VOICE")
    monkeypatch.setenv("CAMB_VOICE_FA", "147328")
    assert renderer.configured_voice("fa-ir") == "147328" and camb.is_installed()
    assert calls == [True]
    monkeypatch.setenv("CAMB_VOICE_CONFIG", '{"speed":1.1}')
    assert renderer.settings() == {"speed": 1.1}
    monkeypatch.setenv("CAMB_MODEL", MODELS[0])
    monkeypatch.delenv("CAMB_API_KEY")
    assert not camb.is_installed()


@pytest.mark.parametrize("model", MODELS)
@pytest.mark.parametrize("fmt", FORMATS)
def test_every_documented_model_format_combination(model, fmt):
    supported = fmt in profiles()[model]["formats"]
    if not supported:
        with pytest.raises(ValueError, match="format"):
            renderer.payload("Hello world", "147339", model, fmt, {}, "en-us")
    else:
        body = renderer.payload("Hello world", "147339", model, fmt, {}, "en-us")
        assert body["speech_model"] == model and body["output_configuration"]["format"] == fmt


@pytest.mark.parametrize("model", MODELS)
def test_persian_is_model_specific(model):
    if "fa-ir" in profiles()[model]["languages"]:
        assert renderer.payload("سلام دنیا", "147339", model, "wav", {}, "fa")["language"] == "fa-ir"
    else:
        with pytest.raises(ValueError, match="language"):
            renderer.payload("سلام دنیا", "147339", model, "wav", {}, "fa")


@pytest.mark.parametrize("model", MODELS)
@pytest.mark.parametrize("control", ["speaking_rate", "enhance_reference_audio_quality", "maintain_source_accent",
                                     "apply_enhancement", "enhance_named_entities_pronunciation", "user_instructions"])
def test_controls_are_model_specific(model, control):
    value = 1.05 if control == "speaking_rate" else "Warm conversational delivery" if control == "user_instructions" else True
    config = {control: value}
    if control not in profiles()[model]["controls"]:
        with pytest.raises(ValueError, match=control):
            renderer.payload("Hello world", "147339", model, "wav", config, "en-us")
    else:
        body = renderer.payload("Hello world", "147339", model, "wav", config, "en-us")
        target = body["output_configuration"] if control == "apply_enhancement" else body["voice_settings"] if control in (
            "speaking_rate", "enhance_reference_audio_quality", "maintain_source_accent") else body
        assert target[control] == value


@pytest.mark.parametrize("model", MODELS)
@pytest.mark.parametrize("control,value", [("stability", .5), ("temperature", .7), ("inference_steps", 60),
                                          ("speaker_similarity", .8), ("acoustic_quality_boost", True)])
def test_inference_controls_are_model_specific(model, control, value):
    config = {"inference_options": {control: value}}
    if control not in profiles()[model]["controls"]:
        with pytest.raises(ValueError, match=control):
            renderer.payload("Hello world", "147339", model, "wav", config, "en-us")
    else:
        body = renderer.payload("Hello world", "147339", model, "wav", config, "en-us")
        assert body["inference_options"][control] == value


@pytest.mark.parametrize("inference", [{"temperature": 0}, {"stability": 2}, {"inference_steps": True},
    {"inference_steps": 1.5}, {"speaker_similarity": -1}, {"acoustic_quality_boost": "yes"},
    {"localize_speaker_weight": .5}, []])
def test_invalid_inference_never_posts(tmp_path, inference):
    with pytest.raises((ValueError, TypeError)):
        renderer.render_segment("Hello world", "147339", tmp_path / "bad.wav", model="mars-instruct", language="en",
                                voice_config={"inference_options": inference})
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("config", [{"speed": .1}, {"speed": float("nan")}, {"sample_rate": True},
    {"sample_rate": 0}, {"temperature": .5}, {"duration": 4}, {"timestamps": True}, {"pitch": 2},
    {"enhance_reference_audio_quality": "true"}, {"allowed_models": []}])
def test_invalid_configuration_never_posts(tmp_path, config):
    with pytest.raises((ValueError, TypeError)):
        renderer.render_segment("سلام دنیا", "147339", tmp_path / "bad.wav", voice_config=config)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("voice", ["Rob", "1/evil", "0", "-1", "001", "1?token=secret"])
def test_invalid_voice_never_posts(tmp_path, voice):
    with pytest.raises(ValueError, match="voice"):
        renderer.render_segment("سلام دنیا", voice, tmp_path / "bad.wav")


def test_success_prewrite_receipt_key_safety_and_no_regeneration(monkeypatch, tmp_path):
    calls = []
    out = tmp_path / "test.wav"
    receipt = out.with_suffix(".wav.request.json")
    def respond(request, **kw):
        calls.append(request)
        assert json.loads(receipt.read_text(encoding="utf-8"))["outcome"] == "UNKNOWN"
        assert request.full_url == renderer.BASE + "/tts-stream"
        assert request.get_header("X-api-key") == "fake-secret"
        return io.BytesIO(wav_bytes())
    monkeypatch.setattr(renderer, "open_request", respond)
    assert camb.render_segment("سلام دنیا", "147339", out, voice_config={"speed": 1.05}) == out
    saved = json.loads(receipt.read_text(encoding="utf-8"))
    assert saved["outcome"] == "SUCCEEDED" and saved["duration_s"] == .01
    assert saved["request"]["voice_settings"]["speaking_rate"] == 1.05
    assert len(saved["sha256"]) == 64 and "fake-secret" not in receipt.read_text(encoding="utf-8")
    with pytest.raises(ValueError, match="already exists"):
        camb.render_segment("سلام دنیا", "147339", out)
    assert len(calls) == 1


@pytest.mark.parametrize("code,kind", [(400, renderer.SynthesisRejected), (401, renderer.SynthesisRejected),
    (402, renderer.SynthesisRejected), (403, renderer.SynthesisRejected), (408, renderer.SynthesisUnknown),
    (422, renderer.SynthesisRejected), (429, renderer.SynthesisRejected), (500, renderer.SynthesisUnknown),
    (302, renderer.SynthesisUnknown)])
def test_http_failures_no_retry_no_secret(monkeypatch, tmp_path, code, kind):
    calls = []
    def fail(request, **kw):
        calls.append(request)
        raise urllib.error.HTTPError(request.full_url, code, "fake-secret", {}, io.BytesIO(b"fake-secret"))
    monkeypatch.setattr(renderer, "open_request", fail)
    out = tmp_path / "bad.wav"
    with pytest.raises(kind) as error:
        renderer.render_segment("سلام دنیا", "147339", out)
    assert "fake-secret" not in str(error.value) and error.value.__cause__ is None
    assert len(calls) == 1 and not out.exists()
    with pytest.raises(ValueError, match="already exists"):
        renderer.render_segment("سلام دنیا", "147339", out)


@pytest.mark.parametrize("failure", [TimeoutError("fake-secret"), OSError("fake-secret"), ValueError("fake-secret")])
def test_transport_failure_is_durable_unknown(monkeypatch, tmp_path, failure):
    def fail(*a, **kw):
        raise failure
    monkeypatch.setattr(renderer, "open_request", fail)
    out = tmp_path / "bad.wav"
    with pytest.raises(renderer.SynthesisUnknown) as error:
        renderer.render_segment("سلام دنیا", "147339", out)
    assert "fake-secret" not in str(error.value)
    assert json.loads(out.with_suffix(".wav.request.json").read_text(encoding="utf-8"))["outcome"] == "UNKNOWN"


def test_streaming_wav_sentinel_and_truncation():
    audio = bytearray(wav_bytes())
    audio[4:8] = b"\xff" * 4
    audio[40:44] = b"\xff" * 4
    assert renderer.finalized_wav(bytes(audio))[0] == wav_bytes()
    for bad in (wav_bytes()[:-2], b"not wav"):
        with pytest.raises(ValueError):
            renderer.finalized_wav(bad)


def test_episode_preflight_and_two_voices(monkeypatch, tmp_path):
    cfg = {"out": str(tmp_path / "episode.wav"), "segments": [
        {"speaker": "a", "text": "سلام دنیا"}, {"speaker": "b", "text": "درود دوست من"}],
        "voices": {"a": {"timbre": "147328", "speed": 1.05}, "b": "invalid"}, "gap_ms": 100}
    with pytest.raises(ValueError):
        renderer.render_config(cfg)
    calls = []
    def respond(request, **kw):
        calls.append(json.loads(request.data))
        return io.BytesIO(wav_bytes())
    monkeypatch.setattr(renderer, "open_request", respond)
    cfg["voices"]["b"] = "147339"
    renderer.render_config(cfg)
    assert [body["voice_id"] for body in calls] == [147328, 147339]
    durations = json.loads((tmp_path / "episode.timing.json").read_text())
    assert durations == [.11, .01]
    assert len(list((tmp_path / "episode.camb-parts").glob("*.request.json"))) == 2
    with pytest.raises(ValueError):
        renderer.render_config({**cfg, "out": str(tmp_path / "native.wav"), "native_dialogue": True})


def test_catalog_shapes_and_secret_filter(monkeypatch):
    def respond(request, **kw):
        assert request.get_header("X-api-key") == "fake-secret"
        return io.BytesIO(json.dumps({"voices": [{"id": 1, "voice_name": "real", "preview_url": "private",
                                                "transcript": "private"}]}).encode())
    monkeypatch.setattr(camb, "open_request", respond)
    result = camb.catalog("voices")
    assert result["voices"] == [{"id": 1, "voice_name": "real"}]
    monkeypatch.setattr(camb, "open_request", lambda *a, **kw: io.BytesIO(json.dumps({
        "components": {"schemas": {"SpeechModels": {"enum": MODELS}}}}).encode()))
    assert camb.catalog("models")["models"] == MODELS


def test_redirect_refuses_credential_forwarding():
    assert renderer.NoRedirect().redirect_request(None, None, 302, "", {}, "https://evil.invalid") is None


def test_plain_file_stdlib_no_httpx(monkeypatch, tmp_path):
    monkeypatch.setenv("VOZONDA_ENV_FILE", str(tmp_path / "empty.env"))
    wrapper = tmp_path / "wrapper.py"
    wrapper.write_text("import importlib.abc,io,runpy,sys,wave\n"
        "class Block(importlib.abc.MetaPathFinder):\n"
        " def find_spec(self,fullname,path=None,target=None):\n"
        "  if fullname.split('.')[0] in ('httpx','camb','torch','numpy'): raise ImportError(fullname)\n"
        "sys.meta_path.insert(0,Block())\n"
        "module=runpy.run_path(sys.argv[1])\n"
        "buf=io.BytesIO();w=wave.open(buf,'wb');w.setparams((1,2,48000,0,'NONE','not compressed'));"
        "w.writeframes(b'\\0\\0'*480);w.close()\n"
        "module['render_segment'].__globals__['open_request']=lambda *a,**kw:io.BytesIO(buf.getvalue())\n"
        "module['render_config']({'segments':[{'text':'hello'}],'voices':{'solo':'147339'},'out':sys.argv[2]})\n",
        encoding="utf-8")
    result = subprocess.run([sys.executable, "-S", str(wrapper), renderer.__file__, str(tmp_path / "plain.wav")],
                             capture_output=True, check=False, timeout=20)
    assert result.returncode == 0, result.stderr.decode()
