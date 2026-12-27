"""Offline registry/content contracts for two additional cloud speech seams."""

from __future__ import annotations

import asyncio
import json
import os
import sys
from dataclasses import replace
from types import SimpleNamespace

import pytest

from vozonda_api.podcast_content.config import load_settings
from vozonda_api.podcast_content.errors import AudioError, ProviderUnknown
from vozonda_api.podcast_content.new_cloud_speech import configured_renderer
from vozonda_api.podcast_content.tts_registry import renderer_identity


@pytest.fixture
def settings(monkeypatch):
    monkeypatch.setenv("VOZONDA_CONTENT_LLM_SOURCE", "content")
    monkeypatch.setenv("VOZONDA_CONTENT_LLM_STATE", "simulated")
    return replace(load_settings(), language="fa", tts_voice="", tts_http_model="", speaker_voices={})


@pytest.mark.parametrize("engine", ["camb", "tts_ai"])
def test_server_config_and_per_speaker_rendering(engine, settings, monkeypatch, tmp_path):
    calls = []
    options = {"MODEL": "configured-model", "VOICE_FA": "persian-voice",
               "SPEAKER_VOICES_FA": '{"A":"first","B":"second"}',
               "VOICE_CONFIG": '{"speed":0.95}'}

    class Unknown(RuntimeError):
        pass

    module = SimpleNamespace(option=lambda name, default="": options.get(name, default), SynthesisUnknown=Unknown)
    provider = SimpleNamespace(is_installed=lambda: True, render_segment=lambda *args, **kwargs: calls.append((args, kwargs)))
    monkeypatch.setitem(sys.modules, f"vozonda_api.render_{engine}", module)
    monkeypatch.setitem(sys.modules, f"vozonda_api.providers.{engine}", provider)
    renderer = configured_renderer(engine, settings)
    assert renderer.available() and renderer.state == "external"
    renderer.render_for_speaker("سلام", tmp_path / "clip.wav", "B")
    assert calls[0][0][1] == "second"
    assert calls[0][1] == {"model": "configured-model", "language": "fa", "voice_config": {"speed": 0.95}}
    original = renderer_identity(renderer)
    renderer.voice_config["speed"] = 1.0
    assert renderer_identity(renderer) != original
    original = renderer_identity(renderer)
    renderer.language = "en"
    assert renderer_identity(renderer) != original

    def uncertain(*args, **kwargs):
        raise Unknown("uncertain synthesis; never resend")

    provider.render_segment = uncertain
    with pytest.raises(ProviderUnknown, match="never resend"):
        renderer.render("سلام", tmp_path / "clip.wav")


@pytest.mark.parametrize("engine", ["camb", "tts_ai"])
def test_missing_voice_does_not_fall_back_to_an_english_speaker(engine, settings, monkeypatch):
    module = SimpleNamespace(option=lambda name, default="": {"MODEL": "configured"}.get(name, default))
    monkeypatch.setitem(sys.modules, f"vozonda_api.render_{engine}", module)
    monkeypatch.setitem(sys.modules, f"vozonda_api.providers.{engine}", SimpleNamespace(is_installed=lambda: True))
    renderer = configured_renderer(engine, settings)
    assert renderer.voice == "" and not renderer.available()


def test_adapter_whitelist_and_json_validation(settings, monkeypatch):
    with pytest.raises(AudioError, match="unsupported"):
        configured_renderer("arbitrary_module", settings)
    module = SimpleNamespace(option=lambda name, default="": "[]" if name == "VOICE_CONFIG" else default)
    monkeypatch.setitem(sys.modules, "vozonda_api.render_camb", module)
    with pytest.raises(AudioError, match="JSON objects"):
        configured_renderer("camb", settings)


def test_real_tts_ai_adapter_passes_its_strict_payload_contract(settings, monkeypatch, tmp_path):
    from vozonda_api import render_tts_ai
    from vozonda_api.podcast_content import tts_registry
    from vozonda_api.providers import tts_ai

    for key, value in {"API_KEY": "fake-adapter-test-key", "MODEL": "test-model", "ALLOWED_MODELS": "test-model",
                       "VOICE_FA": "test-persian-voice", "VOICE_CONFIG": '{"speed":0.95}'}.items():
        monkeypatch.setenv("TTS_AI_" + key, value)
        monkeypatch.delenv("VOZONDA_TTS_AI_" + key, raising=False)
    calls = []

    def offline_render(text, voice, path, **kwargs):
        calls.append(render_tts_ai.payload(text, voice, kwargs["model"], "wav", kwargs["voice_config"], kwargs["language"]))
        return path

    monkeypatch.setattr(tts_ai, "render_segment", offline_render)
    provider = tts_registry.PROVIDERS["tts_ai"]
    renderer = tts_registry.create_renderer(provider, settings)
    renderer.render("سلام", tmp_path / "clip.wav")
    assert calls[0]["language"] == "fa" and calls[0]["speed"] == 0.95
    assert provider.commercial_use is False and not provider.multi_speaker


def test_real_camb_adapter_strict_payload_and_readiness(settings, monkeypatch, tmp_path):
    from vozonda_api import render_camb
    from vozonda_api.podcast_content import tts_registry
    from vozonda_api.providers import camb

    for key in list(os.environ):
        if "CAMB_" in key:
            monkeypatch.delenv(key)
    monkeypatch.setattr(camb, "load_env_file", lambda: None)
    profile = {"configured-model": {"languages": ["fa-ir"], "formats": ["wav"], "controls": ["speaking_rate"]}}
    for key, value in {"API_KEY": "fake-camb-key", "MODEL": "configured-model", "ALLOWED_MODELS": "configured-model",
                       "VOICE_FA": "147339", "LANGUAGE": "fa-ir", "CAPABILITIES": json.dumps(profile),
                       "VOICE_CONFIG": '{"speaking_rate":0.95}',
                       "SPEAKER_VOICES_FA": '{"A":"147328","B":"147339"}'}.items():
        monkeypatch.setenv("CAMB_" + key, value)
    calls = []

    def offline_render(text, voice, path, **kwargs):
        calls.append(render_camb.payload(text, voice, kwargs["model"], "wav", kwargs["voice_config"], kwargs["language"]))
        return path

    monkeypatch.setattr(camb, "render_segment", offline_render)
    monkeypatch.setattr(render_camb, "open_request", lambda *a, **kw: pytest.fail("network forbidden"))
    provider = tts_registry.PROVIDERS["camb"]
    renderer = tts_registry.create_renderer(provider, settings)
    assert renderer.available()
    renderer.render_for_speaker("سلام دنیا", tmp_path / "clip.wav", "A")
    assert calls[0]["voice_id"] == 147328 and calls[0]["language"] == "fa-ir"
    assert calls[0]["voice_settings"] == {"speaking_rate": 0.95}
    assert provider.multi_speaker and not provider.commercial_use
    monkeypatch.delenv("CAMB_VOICE_FA")
    assert not camb.is_installed()
    assert renderer.available()  # Explicit content voices do not need a core default.
    renderer.model = "not-approved"
    assert not renderer.available()
    renderer.model = "configured-model"
    renderer.speaker_voices["A"] = "ryan"
    assert not renderer.available()


def test_audition_only_camb_has_no_cross_provider_default_cast():
    from vozonda_api.voices import default_cast_for, speakers_for

    assert speakers_for("camb")
    assert default_cast_for("camb") == {}


@pytest.mark.parametrize("engine", ["camb", "tts_ai"])
def test_bad_config_is_not_installed(engine, settings, monkeypatch):
    from vozonda_api.podcast_content import tts_registry

    monkeypatch.setattr("vozonda_api.providers.engine_blocked_reason", lambda name: "")
    monkeypatch.setenv(engine.upper() + "_VOICE_CONFIG", "[]")
    monkeypatch.delenv("VOZONDA_" + engine.upper() + "_VOICE_CONFIG", raising=False)
    assert not tts_registry._installed_new_cloud(tts_registry.PROVIDERS[engine], settings)


def test_core_audition_only_cast_does_not_invent_qwen_ids(monkeypatch, tmp_path):
    from vozonda_api import pipeline

    monkeypatch.setattr("vozonda_api.settings_store.get_setting", lambda key: "camb" if key == "tts.engine" else None)
    monkeypatch.setattr(pipeline, "_voice_profile", lambda *args: {})
    monkeypatch.setattr(pipeline, "_pacing", lambda *args: (1.0, 220))
    calls = []

    async def offline_dispatch(engine, path, **kwargs):
        calls.append((engine, json.loads(path.read_text(encoding="utf-8"))))
        return tmp_path / "not-generated.wav"

    class Store:
        def get(self, job_id):
            return {}

        def add_stage_meta(self, *args, **kwargs):
            pass

    monkeypatch.setattr(pipeline, "render_tts_config", offline_dispatch)
    asyncio.run(pipeline._voice_local(Store(), "audition-only", [{"speaker": "A", "text": "سلام دنیا"}],
                                     tmp_path, language="fa"))
    assert calls[0][0] == "camb"
    assert calls[0][1]["voices"]["A"]["timbre"] == ""
    assert calls[0][1]["language"] == "Persian"
