"""Core/content use the same configured cloud writer, with no live requests."""
from __future__ import annotations

import asyncio
import json
from dataclasses import replace

import httpx
import pytest

from vozonda_api import main, pipeline, providers
from vozonda_api import settings_store as ss
from vozonda_api.podcast_content.config import as_public_dict, load_settings
from vozonda_api.podcast_content.errors import ProviderError, ProviderUnknown, ValidationError
from vozonda_api.podcast_content.llm import LLMClient
from vozonda_api.podcast_content.models import EpisodePlan
from vozonda_api.podcast_content.scriptwriter import validate_script, write_episode
from vozonda_api.providers.script import script_call


@pytest.mark.parametrize("language", ["fa", "FA", "Persian", " persian "])
def test_core_accepts_persian_as_a_language_code(language):
    assert main.JobIn(text="متن آزمایشی", language=language).language == "fa"
    assert pipeline.LANGUAGES["fa"] == "Persian"


def test_persian_job_route_accepts_the_real_smoke_parameters(api_client, monkeypatch):
    async def queued_only(job_id, runner=None):
        return None

    monkeypatch.setattr(main, "_run", queued_only)
    response = api_client.post("/jobs", json={
        "text": "کتابخانهٔ محله شنبه کارگاه رایگان برگزار می‌کند. " * 4,
        "language": "Persian", "style": "balanced", "format": "dialog",
        "hosts": 2, "target_minutes": 1, "review_script": True,
    })
    assert response.status_code == 200, response.text
    assert response.json()["language"] == "fa"


def test_persian_script_prompt_and_actual_writer_provenance(monkeypatch):
    prompts = []

    async def generate(prompt, prov, **kwargs):
        prompts.append(prompt)
        return [{"speaker": "A", "text": "کتابخانهٔ محله شنبه کارگاه رایگان دارد."},
                {"speaker": "B", "text": "خانواده‌ها بدون ثبت‌نام می‌توانند در این برنامه شرکت کنند."},
                {"speaker": "A", "text": "کودکان دربارهٔ داستان‌ها گفت‌وگو می‌کنند."},
                {"speaker": "B", "text": "این برنامه مسابقه نیست."}], "کارگاه کتابخانه"

    async def rhythm(lines, *args):
        return lines

    monkeypatch.setattr(pipeline, "_script_direct", generate)
    monkeypatch.setattr(pipeline, "_role_and_rhythm", rhythm)
    meta = {}
    lines, _ = asyncio.run(pipeline._script("کتابخانهٔ محله", language="fa", length_meta=meta))
    assert lines and "Write the entire output in Persian." in prompts[0]
    assert meta["llm_provider"] == "custom"
    assert meta["llm_model"] == "vendor/configured-writer"
    assert "fake-server-only-key" not in json.dumps(meta)


@pytest.fixture(autouse=True)
def shared_writer(tmp_path, monkeypatch):
    monkeypatch.setattr(ss, "DB_PATH", tmp_path / "settings.db")
    ss.ensure_table()
    monkeypatch.setenv("VOZONDA_CONTENT_LLM_SOURCE", "project")
    monkeypatch.setenv("TEST_WRITER_KEY", "fake-server-only-key")
    ss.set_setting("llm.engine", "custom")
    ss.set_setting("llm.backup_engine", "none")
    ss.set_setting("llm.custom_base", "https://writer.example/v1")
    ss.set_setting("llm.custom_model", "vendor/configured-writer")
    ss.set_setting("llm.api_key_env", "TEST_WRITER_KEY")
    monkeypatch.setattr(providers, "is_local_provider", lambda p: p.get("base", "").startswith("http://127.0.0.1"))


@pytest.mark.asyncio
async def test_explicit_responses_destination_for_episode_and_content(monkeypatch):
    from vozonda_api.providers.script import catalog_request

    endpoint = 'https://writer.example/v1/responses'
    ss.set_setting('llm.custom_base', endpoint)
    assert catalog_request(endpoint, '')[0] == 'https://writer.example/v1/models'
    writer = providers.project_writer()
    text = '[{"speaker":"A","text":"سلام"}]'

    def respond(req):
        assert str(req.url) == endpoint
        assert req.headers['Authorization'] == 'Bearer fake-server-only-key'
        data = json.loads(req.content)
        assert data['input'][-1]['content'] == 'test' and data['store'] is False and data['stream'] is True
        assert data['max_output_tokens'] > 0 and data['model'] == writer['model']
        event = json.dumps({'type': 'response.output_text.delta', 'delta': text})
        return httpx.Response(200, text=f'event: response.output_text.delta\ndata: {event}\n\ndata: [DONE]\n')

    transport = httpx.MockTransport(respond)
    assert await LLMClient(load_settings(), transport=transport)._request('task', 'test', 'example') == text
    factory = httpx.AsyncClient
    monkeypatch.setattr(httpx, 'AsyncClient', lambda **kw: factory(transport=transport, **kw))
    assert await pipeline._chat_completion_once(writer, 'test', 160) == text
    turns, _ = await script_call(prompt='test', **{k: writer[k] for k in ('base', 'key', 'model')})
    assert turns == json.loads(text)


def test_single_source_overrides_stale_content_configuration(monkeypatch):
    monkeypatch.setenv("VOZONDA_CONTENT_LLM_BASE", "http://stale.invalid/v1")
    monkeypatch.setenv("VOZONDA_CONTENT_LLM_MODEL", "stale-model")
    monkeypatch.setenv("VOZONDA_CONTENT_LLM_STATE", "stale-invalid-state")
    monkeypatch.setenv("VOZONDA_CONTENT_LLM_HEADERS", '{"X-API-Key":"stale-independent-key"}')
    settings = load_settings()
    writer = providers.llm_chain()[0]
    assert settings.llm_source == "project"
    assert settings.llm_state == "external"
    assert settings.llm_headers == {}
    assert (settings.llm_base, settings.llm_model) == (writer["base"], writer["model"])
    assert writer["key"] == "fake-server-only-key"
    public = json.dumps(as_public_dict(settings))
    assert "fake-server-only-key" not in public
    assert ss.get_setting("llm.api_key") is None


def test_content_requests_use_shared_key_and_model_without_serializing_key():
    calls = []

    def respond(request):
        calls.append(request)
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"ok":true}'}}]})

    client = LLMClient(load_settings(), transport=httpx.MockTransport(respond))
    result = asyncio.run(client.call_json(task="smoke", prompt="write", system="JSON", validate=lambda x: x))
    assert result == {"ok": True} and not client.simulated
    assert len(calls) == 1
    assert calls[0].headers["Authorization"] == "Bearer fake-server-only-key"
    assert json.loads(calls[0].content)["model"] == "vendor/configured-writer"


@pytest.mark.asyncio
async def test_content_override_and_long_persian_turn(monkeypatch, tmp_path):
    config = tmp_path / "writer.env"
    config.write_text("VOZONDA_CONTENT_LLM_SOURCE=project\nVOZONDA_CONTENT_LLM_MODEL=old\n")
    monkeypatch.setenv("VOZONDA_ENV_FILE", str(config))
    monkeypatch.setenv("VOZONDA_CONTENT_LLM_SOURCE", "content")
    monkeypatch.setenv("VOZONDA_CONTENT_LLM_STATE", "external")
    monkeypatch.setenv("VOZONDA_CONTENT_LLM_MODEL", "vendor/override")
    monkeypatch.setenv("VOZONDA_CONTENT_LLM_BASE", "https://alternate.invalid/v1")
    monkeypatch.setenv("VOZONDA_CONTENT_LLM_KEY_ENV", "ALTERNATE_KEY")
    monkeypatch.setenv("ALTERNATE_KEY", "fake-alternate")
    settings = replace(load_settings(), language="fa", speaker_mode="dialog")
    sentence = "چرا زمان پاسخ‌گویی تیم کوچک را بررسی کردند؟"
    text = " ".join(f"پرسش {i}: {sentence}" for i in range(80))
    lines = [{"speaker": "A", "text": text, "pause_ms": 420, "coverage_item_ids": ["i"]},
             {"speaker": "b", "text": "برای سنجش زمان انتظار."}]
    calls = []

    def respond(request):
        calls.append(request)
        assert str(request.url) == "https://alternate.invalid/v1/chat/completions"
        assert json.loads(request.content)["model"] == "vendor/override"
        assert request.headers["Authorization"] == "Bearer fake-alternate"
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps({"lines": lines})}}]})

    client = LLMClient(settings, transport=httpx.MockTransport(respond))
    plan = EpisodePlan(episode_id="ep", title="تیم", order_index=0, coverage_item_ids=[], target_words=500)
    segments = await write_episode(mode="full", plan=plan, items=[], settings=settings, llm=client)
    assert len(calls) == 1 and len(segments) > 2
    assert providers.project_writer()["model"] == "vendor/configured-writer"
    assert " ".join(s.text for s in segments[:-1]) == text
    assert all(s.episode_id == "ep" and 0 < len(s.text) <= 900 for s in segments)
    assert all(s.text.endswith("؟") and s.speaker == "a" and s.coverage_item_ids == ["i"] for s in segments[:-1])
    assert all(s.pause_ms == 0 for s in segments[:-2]) and segments[-2].pause_ms == 420
    assert segments[-1].to_contract_line() == lines[-1]
    with pytest.raises(ValidationError, match="longer than 900"):
        validate_script(lines, ["a", "b"])
    lines[0]["text"] = " ".join([sentence] * 80)
    with pytest.raises(ValidationError, match="excessive repetition"):
        await write_episode(mode="full", plan=plan, items=[], settings=settings, llm=client)
    assert len(calls) == 2  # No repair request for a looping answer.


def test_content_reasoning_effort_is_forwarded_only_when_configured(monkeypatch):
    calls = []

    def respond(request):
        calls.append(request)
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"ok":true}'}}]})

    monkeypatch.delenv("VOZONDA_CONTENT_LLM_REASONING_EFFORT", raising=False)
    default_settings = load_settings()
    assert default_settings.llm_reasoning_effort == ""
    client = LLMClient(default_settings, transport=httpx.MockTransport(respond))
    asyncio.run(client.call_json(task="smoke", prompt="write", system="JSON", validate=lambda x: x))
    assert "reasoning" not in json.loads(calls[0].content)

    monkeypatch.setenv("VOZONDA_CONTENT_LLM_REASONING_EFFORT", " low ")
    low_settings = load_settings()
    assert low_settings.llm_reasoning_effort == "low"
    assert as_public_dict(low_settings)["llm_reasoning_effort"] == "low"
    client = LLMClient(low_settings, transport=httpx.MockTransport(respond))
    asyncio.run(client.call_json(task="smoke", prompt="write", system="JSON", validate=lambda x: x))
    assert json.loads(calls[1].content)["reasoning"] == {"effort": "low"}


def test_content_reasoning_effort_rejects_unknown_value(monkeypatch):
    monkeypatch.setenv("VOZONDA_CONTENT_LLM_REASONING_EFFORT", "extreme")
    with pytest.raises(ValidationError, match="reasoning effort"):
        load_settings()


def test_core_script_and_auxiliary_calls_use_same_cloud_configuration(monkeypatch):
    real_client = httpx.AsyncClient
    calls = []

    def respond(request):
        calls.append(request)
        body = json.loads(request.content)
        if body.get("stream"):
            event = {"choices": [{"delta": {"content": '[{"speaker":"A","text":"سلام."}]'}}]}
            return httpx.Response(200, text="data: " + json.dumps(event) + "\n\ndata: [DONE]\n\n")
        return httpx.Response(200, json={"choices": [{"message": {"content": "عنوان فارسی"}}]})

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: real_client(transport=httpx.MockTransport(respond), **kwargs))
    writer = providers.llm_chain()[0]
    lines, _ = asyncio.run(script_call(prompt="write", base=writer["base"], model=writer["model"], key=writer["key"]))
    assert lines[0]["text"] == "سلام."
    assert asyncio.run(pipeline._chat_completion(writer, "title")) == "عنوان فارسی"
    assert len(calls) == 2
    assert all(str(call.url) == "https://writer.example/v1/chat/completions" for call in calls)
    assert all(call.headers["Authorization"] == "Bearer fake-server-only-key" for call in calls)
    assert all(json.loads(call.content)["model"] == load_settings().llm_model for call in calls)


def test_changed_destination_stops_before_request():
    settings = load_settings()
    ss.set_setting("llm.custom_base", "https://another.example/v1")
    client = LLMClient(settings, transport=httpx.MockTransport(lambda r: pytest.fail("credential sent to changed destination")))
    with pytest.raises(ProviderError, match="changed"):
        asyncio.run(client.call_json(task="smoke", prompt="write", system="JSON", validate=lambda x: x))


def test_local_only_privacy_blocks_shared_cloud_writer():
    settings = load_settings()
    token = providers.LOCAL_ONLY.set(True)
    try:
        assert providers.llm_chain() == []
        with pytest.raises(ValidationError, match="local-only"):
            load_settings()
        client = LLMClient(settings, transport=httpx.MockTransport(lambda r: pytest.fail("privacy leak")))
        with pytest.raises(ProviderError, match="local-only"):
            asyncio.run(client.call_json(task="smoke", prompt="write", system="JSON", validate=lambda x: x))
    finally:
        providers.LOCAL_ONLY.reset(token)


def test_unknown_is_not_retried_or_replaced_by_local_writer():
    calls = []

    def timeout(request):
        calls.append(request)
        raise httpx.ReadTimeout("unknown", request=request)

    client = LLMClient(replace(load_settings(), llm_retries=5), transport=httpx.MockTransport(timeout))
    with pytest.raises(ProviderUnknown):
        asyncio.run(client.call_json(task="smoke", prompt="write", system="JSON", validate=lambda x: x))
    assert len(calls) == 1


def test_simulated_content_mode_is_still_explicit_and_offline(monkeypatch):
    monkeypatch.setenv("VOZONDA_CONTENT_LLM_SOURCE", "content")
    monkeypatch.setenv("VOZONDA_CONTENT_LLM_STATE", "simulated")
    client = LLMClient(load_settings(), transport=httpx.MockTransport(lambda r: pytest.fail("simulation did HTTP")))
    assert asyncio.run(client.call_json(task="x", prompt="x", system="x", validate=lambda x: x, fallback=lambda: {"ok": True})) == {"ok": True}
    assert client.simulated and client.calls == 0


def test_invalid_source_and_non_http_project_writer_fail_closed(monkeypatch):
    monkeypatch.setenv("VOZONDA_CONTENT_LLM_SOURCE", "typo")
    with pytest.raises(ValidationError, match="source"):
        load_settings()
    monkeypatch.setenv("VOZONDA_CONTENT_LLM_SOURCE", "project")
    # project_writer resolves the primary engine chain directly, so the chain
    # itself is what has to fail closed on a non-HTTP writer
    monkeypatch.setattr(
        providers, "_engine_chain", lambda engine, backup=False: [{"base": "opencode:", "model": "vendor/model"}]
    )
    with pytest.raises(ValidationError, match="OpenAI-compatible"):
        load_settings()


def test_env_reference_does_not_fall_back_to_a_different_stored_credential(monkeypatch):
    ss.set_setting("llm.api_key", "different-old-key")
    monkeypatch.delenv("TEST_WRITER_KEY")
    assert providers.custom_api_key() == ""
    with pytest.raises(ValidationError, match="credential"):
        load_settings()
    with pytest.raises(ValueError, match="environment variable"):
        ss.set_setting("llm.api_key_env", "not a variable!")


@pytest.mark.parametrize("changed_base", [False, True])
def test_probe_key_is_only_sent_to_configured_destination(monkeypatch, changed_base):
    calls = []
    real_client = httpx.AsyncClient

    def respond(request):
        calls.append(request)
        return httpx.Response(200, json={"data": [{"id": "vendor/configured-writer"}]})

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: real_client(transport=httpx.MockTransport(respond), **kwargs))
    base = "https://another.example/v1" if changed_base else None
    result = asyncio.run(main._probe_llm("custom", base, None, None))
    assert result["status"] == "ok" and result["location"] == "cloud"
    assert result["generation_verified"] is False
    assert "fake-server-only-key" not in json.dumps(result)
    assert ("Authorization" in calls[0].headers) is not changed_base


def test_model_catalog_success_cannot_hide_missing_selected_model(monkeypatch):
    real_client = httpx.AsyncClient
    transport = httpx.MockTransport(lambda r: httpx.Response(200, json={"data": [{"id": "vendor/other"}]}))
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: real_client(transport=transport, **kwargs))
    result = asyncio.run(main._probe_llm("custom", None, None, None))
    assert result["status"] == "model_missing" and result["installed"] is False
    assert result["model_id"] == "vendor/configured-writer"


def test_models_and_stage_probe_use_configured_endpoint_not_old_local(monkeypatch):
    real_client = httpx.AsyncClient
    calls = []

    def respond(request):
        calls.append(request)
        return httpx.Response(200, json={"data": [{"id": "vendor/configured-writer"}]})

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: real_client(transport=httpx.MockTransport(respond), **kwargs))
    result = asyncio.run(main.list_llm_models("custom"))
    assert result["models"] == ["vendor/configured-writer"]
    assert asyncio.run(providers._probe_uncached("script_llm")) is True
    assert len(calls) == 2
    assert all(str(r.url) == "https://writer.example/v1/models" for r in calls)
    assert all(r.headers["Authorization"] == "Bearer fake-server-only-key" for r in calls)
