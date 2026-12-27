"""Offline ElevenLabs contracts. No credentials, cloud calls, or model downloads."""

from __future__ import annotations

import http.client
import io
import json
import subprocess
import sys
import urllib.error
import wave
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock

import pytest

from vozonda_api import render_elevenlabs as renderer
from vozonda_api.envfile import load_env_file
from vozonda_api.plugins.types import Permission
from vozonda_api.providers import elevenlabs, get_provider_capabilities, tts_engines
from vozonda_api.voices import ELEVENLABS_SPEAKERS, default_cast_for

VOICE = "Xb7hH8MSUJpSbSDYk0k2"
OTHER = "pqHfZKP75CvOlQylNhV4"
# Signature fixtures only, not generated speech or codec-decoding goldens.
MP3_FRAME = b"\xff\xfb\x90\x64" + b"\x00" * 413
MP3_ID3 = b"ID3\x04\x00\x00\x00\x00\x00\x00" + MP3_FRAME
OPUS = b"OggS\x00\x02" + b"\x00" * 20 + b"\x01\x13OpusHead\x01\x01" + b"\x00" * 9


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    for prefix in ("", "VOZONDA_"):
        for name in ("API_KEY", "MODEL", "VOICE", "LANGUAGE", "STABILITY", "CONTROL_PROFILE",
                     "SIMILARITY_BOOST", "STYLE", "SPEED", "USE_SPEAKER_BOOST", "CLONE_STRENGTH",
                     "SEED", "TEXT_NORMALIZATION", "OUTPUT_FORMAT"):
            monkeypatch.delenv(f"{prefix}ELEVENLABS_{name}", raising=False)
    monkeypatch.setenv("ELEVENLABS_API_KEY", "test-not-a-real-key")
    monkeypatch.setenv("ELEVENLABS_MODEL", "configured-test-model")
    monkeypatch.setattr(renderer.urllib.request, "urlopen", Mock(side_effect=AssertionError("unexpected HTTP")))


def response(monkeypatch, audio=b"\x01\x00" * 2400):
    call = Mock(side_effect=lambda *args, **kwargs: io.BytesIO(audio))
    monkeypatch.setattr(renderer.urllib.request, "urlopen", call)
    return call


def test_discovered_metadata_and_renderer_location():
    meta = tts_engines(refresh=True)["elevenlabs"]
    assert meta == elevenlabs.META
    assert Permission.NETWORK in meta.permissions
    assert not meta.supports_instructions
    assert meta.supports_paralinguistic_tags
    assert get_provider_capabilities("elevenlabs")["supports_paralinguistic_tags"]
    assert Path(renderer.__file__).name == meta.renderer
    assert (Path(elevenlabs.__file__).parents[1] / meta.renderer).is_file()


def test_key_precedence_and_secrets_fallback(monkeypatch, tmp_path):
    monkeypatch.setenv("VOZONDA_ELEVENLABS_API_KEY", "prefixed")
    assert elevenlabs._get_api_key() == "prefixed"
    monkeypatch.delenv("VOZONDA_ELEVENLABS_API_KEY")
    assert elevenlabs._get_api_key() == "test-not-a-real-key"
    monkeypatch.delenv("ELEVENLABS_API_KEY")
    monkeypatch.setattr(elevenlabs, "VOZONDA_SECRETS_DIR", tmp_path)
    assert elevenlabs._get_api_key() == ""
    (tmp_path / "elevenlabs_api.key").write_text("secret-file\n", encoding="utf-8")
    assert elevenlabs._get_api_key() == "secret-file"


def test_installed_is_configuration_only(monkeypatch):
    assert elevenlabs.is_installed()
    monkeypatch.delenv("ELEVENLABS_MODEL")
    assert not elevenlabs.is_installed()


def test_pcm_is_real_wav_and_request_is_correct(monkeypatch, tmp_path):
    call = response(monkeypatch)
    target = renderer.render_segment("سلام", VOICE, tmp_path / "speech.wav", language="fa")
    req = call.call_args.args[0]
    assert req.get_header("Xi-api-key") == "test-not-a-real-key"
    assert req.full_url.endswith(f"{VOICE}?output_format=pcm_24000")
    body = json.loads(req.data)
    assert body == {
        "text": "سلام", "model_id": "configured-test-model", "language_code": "fa",
        "voice_settings": {"stability": 0.5}, "apply_text_normalization": "auto",
    }
    assert call.call_args.kwargs["timeout"] == 40
    with wave.open(str(target), "rb") as wav:
        assert (wav.getframerate(), wav.getnchannels(), wav.getsampwidth()) == (24000, 1, 2)
        assert wav.getnframes() == 2400


def test_mp3_does_not_masquerade_as_wav(monkeypatch, tmp_path):
    call = response(monkeypatch, MP3_ID3)
    path = elevenlabs.render_segment("hello", VOICE, tmp_path / "speech.mp3")
    assert path.read_bytes() == MP3_ID3
    assert call.call_args.args[0].full_url.endswith("output_format=mp3_44100_128")


@pytest.mark.parametrize("text,voice,ext,stability", [
    ("", VOICE, ".wav", 0.5), ("hello", "../invalid", ".wav", 0.5),
    ("hello", VOICE, ".ogg", 0.5), ("hello", VOICE, ".wav", -1),
    ("hello", VOICE, ".wav", float("nan")),
])
def test_validation_before_network(tmp_path, text, voice, ext, stability):
    with pytest.raises(ValueError):
        renderer.render_segment(text, voice, tmp_path / f"speech{ext}", stability=stability)


@pytest.mark.parametrize("code,unknown", [(401, False), (402, False), (403, False), (429, False), (408, True), (500, True)])
def test_errors_are_sanitized_and_never_retried(monkeypatch, tmp_path, code, unknown):
    call = Mock(side_effect=urllib.error.HTTPError("https://api.elevenlabs.io", code, "secret", {}, None))
    monkeypatch.setattr(renderer.urllib.request, "urlopen", call)
    expected = renderer.SynthesisUnknown if unknown else renderer.SynthesisRejected
    with pytest.raises(expected) as exc:
        renderer.render_segment("hello", VOICE, tmp_path / "speech.wav")
    assert "secret" not in str(exc.value)
    assert not (tmp_path / "speech.wav").exists()
    assert call.call_count == 1


@pytest.mark.parametrize("audio", [b"", b"\x01"])
def test_empty_and_invalid_pcm_remain_unknown(monkeypatch, tmp_path, audio):
    response(monkeypatch, audio)
    with pytest.raises(renderer.SynthesisUnknown):
        renderer.render_segment("hello", VOICE, tmp_path / "speech.wav")


def test_timeout_is_unknown_without_retry(monkeypatch, tmp_path):
    call = Mock(side_effect=TimeoutError())
    monkeypatch.setattr(renderer.urllib.request, "urlopen", call)
    with pytest.raises(renderer.SynthesisUnknown, match="UNKNOWN"):
        renderer.render_segment("hello", VOICE, tmp_path / "speech.wav")
    assert call.call_count == 1


def test_config_voices_gaps_and_timing(monkeypatch, tmp_path):
    call = response(monkeypatch)
    out = tmp_path / "episode.wav"
    renderer.render_config({
        "segments": [{"speaker": "A", "text": "سلام"}, {"speaker": "B", "text": "درود"}, {"text": ""}],
        "voices": {"A": VOICE, "B": {"timbre": OTHER}}, "language": "Persian", "gap_ms": 50, "out": str(out),
    })
    assert call.call_count == 2
    assert VOICE in call.call_args_list[0].args[0].full_url
    assert OTHER in call.call_args_list[1].args[0].full_url
    assert json.loads(call.call_args.args[0].data)["language_code"] == "fa"
    assert json.loads(out.with_suffix(".timing.json").read_text()) == [0.15, 0.15, 0.0]
    with wave.open(str(out), "rb") as wav:
        assert wav.getnframes() == 7200


@pytest.mark.parametrize("key_source", ["environment", "secret_file"])
def test_plain_file_with_httpx_sdk_and_site_packages_blocked(monkeypatch, tmp_path, key_source):
    secrets = tmp_path / "secrets"
    secrets.mkdir()
    (secrets / "elevenlabs_api.key").write_text("test-file-key", encoding="utf-8")
    if key_source == "secret_file":
        monkeypatch.delenv("ELEVENLABS_API_KEY")
    recorded = tmp_path / "requests.json"
    wrapper = tmp_path / "wrapper.py"
    wrapper.write_text(
        "import sys,runpy,io,json,urllib.request\n"
        "class Block:\n"
        " def find_spec(self,fullname,*args):\n"
        "  if fullname.split('.')[0] in ('httpx','elevenlabs','torch','numpy','soundfile'):\n"
        "   raise ImportError('blocked dependency')\n"
        "sys.meta_path.insert(0,Block())\n"
        f"sys.path.insert(0, {str(Path(renderer.__file__).parents[1])!r})\n"
        "from pathlib import Path\n"
        "import vozonda_api.config as config\n"
        f"config.VOZONDA_SECRETS_DIR=Path({str(secrets)!r})\n"
        "def respond(request,**kwargs):\n"
        f" Path({str(recorded)!r}).write_text(json.dumps(json.loads(request.data)),encoding='utf-8')\n"
        " return io.BytesIO(b'\\x01\\x00'*2400)\n"
        "urllib.request.urlopen=respond\n"
        "script=sys.argv.pop(1)\n"
        "runpy.run_path(script,run_name='__main__')\n", encoding="utf-8",
    )
    config = tmp_path / "config.json"
    out = tmp_path / "plain.wav"
    config.write_text(json.dumps({
        "segments": [{"speaker": "solo", "text": "hello"}],
        "voices": {"solo": VOICE}, "out": str(out), "gap_ms": 0,
    }), encoding="utf-8")
    result = subprocess.run(
        [sys.executable, "-S", str(wrapper), renderer.__file__, "--config", str(config)],
        capture_output=True, timeout=10, check=False,
    )
    assert result.returncode == 0, result.stderr.decode()
    assert out.read_bytes().startswith(b"RIFF")
    assert json.loads(recorded.read_text(encoding="utf-8"))["model_id"] == "configured-test-model"


def test_local_env_precedence_and_explicit_isolation(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("VOZONDA_ENV_FILE", raising=False)
    (tmp_path / ".env").write_text("EL_TEST=base\nEL_OTHER=base\n", encoding="utf-8")
    (tmp_path / ".env.local").write_text("EL_TEST=local\nEL_REAL=local\n", encoding="utf-8")
    monkeypatch.setenv("EL_REAL", "environment")
    monkeypatch.delenv("EL_TEST", raising=False)
    monkeypatch.delenv("EL_OTHER", raising=False)
    assert set(load_env_file()) == {"EL_TEST", "EL_OTHER"}
    import os
    assert os.environ["EL_TEST"] == "local"
    assert os.environ["EL_REAL"] == "environment"
    monkeypatch.delenv("EL_TEST")
    monkeypatch.setenv("VOZONDA_ENV_FILE", str(tmp_path / "absent"))
    assert load_env_file() == []
    assert "EL_TEST" not in os.environ


def test_default_cast_preserves_explicit_opt_outs():
    opted_out = {s["id"] for s in ELEVENLABS_SPEAKERS if not s.get("default", True)}
    for cast in default_cast_for("elevenlabs").values():
        assert not (set(cast.values()) & opted_out)


def test_content_dispatch_identity_and_unknown_errors(monkeypatch, tmp_path):
    from vozonda_api.podcast_content.config import load_settings
    from vozonda_api.podcast_content.errors import ProviderUnknown
    from vozonda_api.podcast_content.tts_registry import create_renderer, renderer_identity, select_provider

    settings = replace(load_settings(), tts_engine="elevenlabs", tts_voice=VOICE, language="fa", speaker_voices={"B": OTHER})
    provider, reason = select_provider(settings)
    assert provider is not None, reason
    assert provider.location == "cloud"
    adapter = create_renderer(provider, settings)
    call = response(monkeypatch)
    adapter.render_for_speaker("سلام", tmp_path / "content.wav", "B")
    assert OTHER in call.call_args.args[0].full_url
    old = renderer_identity(adapter)
    adapter.voice_config["stability"] = 1.0
    assert renderer_identity(adapter) != old
    call.side_effect = TimeoutError()
    with pytest.raises(ProviderUnknown):
        adapter.render("سلام", tmp_path / "unknown.wav")


def test_content_disabled_gate():
    from vozonda_api.podcast_content.config import load_settings
    from vozonda_api.podcast_content.tts_registry import select_provider

    provider, reason = select_provider(replace(
        load_settings(), tts_engine="elevenlabs", disabled_tts_providers=("elevenlabs",),
    ))
    assert provider is None
    assert "disabled" in reason


@pytest.mark.parametrize("kwargs", [
    {"speed": 1.1}, {"style": 0.1}, {"similarity_boost": 0.75},
    {"use_speaker_boost": False}, {"stability": 0.7}, {"control_profile": "made-up"},
    {"control_profile": "similarity", "speed": 1.1},
    {"control_profile": "similarity", "similarity_boost": float("inf")},
    {"control_profile": "similarity", "clone_strength": -1},
    {"control_profile": "legacy", "speed": 1.21},
    {"control_profile": "legacy", "style": True},
    {"control_profile": "legacy", "use_speaker_boost": "true"},
    {"seed": -1}, {"seed": 4294967296}, {"seed": True}, {"seed": 1.1},
    {"apply_text_normalization": "sometimes"}, {"language": "Persian"},
    {"output_format": "pcm_12345"}, {"output_format": "mp3_44100_128"}, {"clarity": 0.7},
])
def test_extended_validation_is_offline(tmp_path, kwargs):
    with pytest.raises(ValueError):
        renderer.render_segment("سلام", VOICE, tmp_path / "x.wav", **kwargs)


def test_similarity_controls_seed_normalization_and_environment(monkeypatch, tmp_path):
    monkeypatch.setenv("ELEVENLABS_CONTROL_PROFILE", "similarity")
    monkeypatch.setenv("ELEVENLABS_SIMILARITY_BOOST", "0.25")
    monkeypatch.setenv("ELEVENLABS_CLONE_STRENGTH", "0")
    monkeypatch.setenv("ELEVENLABS_SEED", "42")
    monkeypatch.setenv("ELEVENLABS_TEXT_NORMALIZATION", "off")
    call = response(monkeypatch)
    renderer.render_segment("سلام", VOICE, tmp_path / "x.wav", stability=0.3)
    body = json.loads(call.call_args.args[0].data)
    assert body["voice_settings"] == {"stability": 0.3, "similarity_boost": 0.25, "clone_strength": 0.0}
    assert body["seed"] == 42 and body["apply_text_normalization"] == "off"
    assert "control_profile" not in body


def test_legacy_controls_are_opt_in_only(monkeypatch, tmp_path):
    call = response(monkeypatch)
    renderer.render_segment("hello", VOICE, tmp_path / "x.wav", control_profile="legacy",
                            speed=0.8, style=0.2, similarity_boost=0.9, use_speaker_boost=False)
    assert json.loads(call.call_args.args[0].data)["voice_settings"] == {
        "stability": 0.5, "speed": 0.8, "style": 0.2, "similarity_boost": 0.9, "use_speaker_boost": False,
    }


@pytest.mark.parametrize("rate", [8000, 16000, 22050, 24000, 32000, 44100, 48000])
def test_pcm_sample_rates_and_native_wav(monkeypatch, tmp_path, rate):
    response(monkeypatch)
    pcm = renderer.render_segment("hello", VOICE, tmp_path / "pcm.wav", output_format=f"pcm_{rate}")
    with wave.open(str(pcm)) as wav:
        assert wav.getframerate() == rate
    call = response(monkeypatch, pcm.read_bytes())
    native = renderer.render_segment("hello", VOICE, tmp_path / "native.wav", output_format=f"wav_{rate}")
    assert native.read_bytes() == pcm.read_bytes()
    assert call.call_count == 1


def test_invalid_native_wav_is_unknown(monkeypatch, tmp_path):
    call = response(monkeypatch, b"not wav")
    with pytest.raises(renderer.SynthesisUnknown):
        renderer.render_segment("hello", VOICE, tmp_path / "x.wav", output_format="wav_24000")
    assert call.call_count == 1


def test_opus_and_format_extension_validation(monkeypatch, tmp_path):
    call = response(monkeypatch, OPUS)
    out = renderer.render_segment("hello", VOICE, tmp_path / "x.opus", output_format="opus_48000_64")
    assert out.read_bytes() == OPUS
    assert "opus_48000_64" in call.call_args.args[0].full_url
    with pytest.raises(ValueError):
        renderer.render_segment("hello", VOICE, tmp_path / "x.ogg", output_format="opus_48000_64")


def test_all_turns_preflight_before_first_billable_call(monkeypatch, tmp_path):
    call = response(monkeypatch)
    out = tmp_path / "x.wav"
    out.write_bytes(b"existing-good-audio")
    with pytest.raises(ValueError):
        renderer.render_config({
            "out": str(out), "voices": {"A": VOICE, "B": "bad"},
            "segments": [{"speaker": "A", "text": "hello"}, {"speaker": "B", "text": "hello"}],
        })
    call.assert_not_called()
    assert out.read_bytes() == b"existing-good-audio"


def test_core_controls_and_nondefault_rate(monkeypatch, tmp_path):
    call = response(monkeypatch)
    out = tmp_path / "x.wav"
    renderer.render_config({
        "out": str(out), "voices": {"solo": VOICE}, "segments": [{"text": "hello"}],
        "control_profile": "similarity", "voice_settings": {"stability": 0.3, "similarity_boost": 0.4},
        "seed": 12, "apply_text_normalization": "on", "output_format": "pcm_16000", "gap_ms": 50,
    })
    body = json.loads(call.call_args.args[0].data)
    assert body["voice_settings"] == {"stability": 0.3, "similarity_boost": 0.4}
    assert body["seed"] == 12 and body["apply_text_normalization"] == "on"
    with wave.open(str(out)) as wav:
        assert wav.getframerate() == 16000 and wav.getnframes() == 3200


def test_content_controls_and_every_setting_in_cache_identity(monkeypatch, tmp_path):
    from vozonda_api.podcast_content.config import load_settings
    from vozonda_api.podcast_content.elevenlabs import configured_renderer
    from vozonda_api.podcast_content.tts_registry import renderer_identity

    monkeypatch.setenv("ELEVENLABS_CONTROL_PROFILE", "similarity")
    monkeypatch.setenv("ELEVENLABS_SIMILARITY_BOOST", "0.3")
    monkeypatch.setenv("ELEVENLABS_OUTPUT_FORMAT", "pcm_16000")
    monkeypatch.setenv("ELEVENLABS_SEED", "42")
    adapter = configured_renderer(replace(load_settings(), tts_voice=VOICE, language="fa"))
    call = response(monkeypatch)
    adapter.render("سلام", tmp_path / "content.wav")
    body = json.loads(call.call_args.args[0].data)
    assert body["voice_settings"]["similarity_boost"] == 0.3 and body["seed"] == 42
    assert call.call_args.args[0].full_url.endswith("pcm_16000")
    for key, value in {"stability": 1.0, "similarity_boost": 0.8, "seed": 9,
                       "output_format": "wav_24000", "apply_text_normalization": "off",
                       "control_profile": "legacy", "language": "en", "style": 0.4,
                       "speed": 0.8, "use_speaker_boost": False, "clone_strength": 0.2}.items():
        old = renderer_identity(adapter)
        adapter.voice_config[key] = value
        assert renderer_identity(adapter) != old, key


def test_received_audio_save_failure_is_unknown(monkeypatch, tmp_path):
    response(monkeypatch)
    monkeypatch.setattr(Path, "write_bytes", Mock(side_effect=OSError("disk full")))
    with pytest.raises(renderer.SynthesisUnknown, match="could not be saved"):
        renderer.render_segment("hello", VOICE, tmp_path / "x.wav")


def test_incomplete_response_remains_unknown(monkeypatch, tmp_path):
    call = Mock(side_effect=http.client.IncompleteRead(b"partial"))
    monkeypatch.setattr(renderer.urllib.request, "urlopen", call)
    with pytest.raises(renderer.SynthesisUnknown, match="UNKNOWN"):
        renderer.render_segment("hello", VOICE, tmp_path / "x.wav")
    assert call.call_count == 1


def test_content_per_run_options_override_environment_and_affect_identity(monkeypatch, tmp_path):
    from vozonda_api.podcast_content.config import load_settings
    from vozonda_api.podcast_content.elevenlabs import configured_renderer
    from vozonda_api.podcast_content.tts_registry import renderer_identity

    monkeypatch.setenv("ELEVENLABS_STABILITY", "0.5")
    base = replace(load_settings(), tts_voice=VOICE, extra={})
    tuned = replace(base, extra={"elevenlabs": {
        "control_profile": "similarity", "stability": 0.4, "similarity_boost": 0.3,
        "seed": 7, "apply_text_normalization": "off", "output_format": "wav_24000",
    }})
    adapter = configured_renderer(tuned)
    assert renderer_identity(adapter) != renderer_identity(configured_renderer(base))
    # Native WAV response, locally built without synthesis.
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(24000)
        wav.writeframes(b"\x01\x00" * 2400)
    call = response(monkeypatch, buf.getvalue())
    adapter.render("سلام", tmp_path / "x.wav")
    payload = json.loads(call.call_args.args[0].data)
    assert payload["voice_settings"] == {"stability": 0.4, "similarity_boost": 0.3}
    assert payload["seed"] == 7 and payload["apply_text_normalization"] == "off"
    for invalid in ({"api_key": "never-accept-in-content-options"}, {"language": "en"}):
        with pytest.raises(ValueError, match="unsupported"):
            configured_renderer(replace(base, extra={"elevenlabs": invalid}))
    with pytest.raises(TypeError, match="must be an object"):
        configured_renderer(replace(base, extra={"elevenlabs": []}))


def test_direct_content_adapter_language_in_cache_identity():
    from vozonda_api.podcast_content.elevenlabs import ElevenLabsRenderer
    from vozonda_api.podcast_content.tts_registry import renderer_identity

    assert renderer_identity(ElevenLabsRenderer(voice=VOICE, language="fa")) != renderer_identity(
        ElevenLabsRenderer(voice=VOICE, language="en"),
    )


def test_core_nested_non_voice_options_rejected_offline(tmp_path):
    with pytest.raises(ValueError, match="unsupported controls"):
        renderer.render_config({
            "out": str(tmp_path / "x.wav"), "voices": {"solo": VOICE},
            "segments": [{"text": "hello"}], "voice_settings": {"api_key": "not-allowed"},
        })


@pytest.mark.parametrize("audio", [MP3_FRAME, MP3_ID3])
def test_mp3_frame_sync_or_id3_signature_accepted(monkeypatch, tmp_path, audio):
    call = response(monkeypatch, audio)
    target = renderer.render_segment("hello", VOICE, tmp_path / "x.mp3")
    assert target.read_bytes() == audio
    assert call.call_count == 1


@pytest.mark.parametrize("fmt,suffix,audio", [
    ("mp3_44100_128", ".mp3", b"arbitrary nonempty bytes"),
    ("mp3_44100_128", ".mp3", b'{"error":"not audio"}'),
    ("mp3_44100_128", ".mp3", b"ID3-test"),
    ("mp3_44100_128", ".mp3", MP3_ID3[:10]),
    ("mp3_44100_128", ".mp3", MP3_FRAME[:20]),
    ("mp3_44100_128", ".mp3", b"ID3\x04\x00\x00\x80\x00\x00\x00" + MP3_FRAME),
    ("mp3_44100_128", ".mp3", b"\xff\xff\xff\xff" + b"\x00" * 500),
    ("opus_48000_64", ".opus", b"arbitrary nonempty bytes"),
    ("opus_48000_64", ".opus", b"OggS-test"),
    ("opus_48000_64", ".opus", b"OggSOpusHead"),
    ("opus_48000_64", ".opus", OPUS.replace(b"OpusHead", b"vorbis!!")),
    ("opus_48000_64", ".opus", OPUS[:-1]),
    ("opus_48000_64", ".opus", OPUS[:4] + b"\x01" + OPUS[5:]),
    ("pcm_24000", ".wav", b"\x01"),
    ("wav_24000", ".wav", b"not a WAV"),
])
@pytest.mark.parametrize("existing", [False, True])
def test_corrupt_audio_unknown_no_retry_and_destination_untouched(monkeypatch, tmp_path, fmt, suffix, audio, existing):
    call = response(monkeypatch, audio)
    target = tmp_path / ("existing" + suffix)
    original = b"previously-approved-audio"
    if existing:
        target.write_bytes(original)
    with pytest.raises(renderer.SynthesisUnknown, match="UNKNOWN"):
        renderer.render_segment("hello", VOICE, target, output_format=fmt)
    assert call.call_count == 1
    assert target.read_bytes() == original if existing else not target.exists()


def test_renderer_runtime_key_fallback_preserves_configured_model(monkeypatch, tmp_path):
    from vozonda_api import config

    monkeypatch.delenv("ELEVENLABS_API_KEY")
    monkeypatch.setattr(config, "VOZONDA_SECRETS_DIR", tmp_path)
    assert renderer.get_api_key() == ""
    (tmp_path / "elevenlabs_api.key").write_text("fake-offline-file-key\n", encoding="utf-8")
    assert renderer.get_api_key() == "fake-offline-file-key"
    request, _, _ = renderer.prepare_request("hello", VOICE, tmp_path / "out.wav")
    assert request.get_header("Xi-api-key") == "fake-offline-file-key"
    assert json.loads(request.data)["model_id"] == "configured-test-model"
    monkeypatch.setenv("VOZONDA_ELEVENLABS_API_KEY", "fake-prefixed-key")
    assert renderer.get_api_key() == "fake-prefixed-key"
