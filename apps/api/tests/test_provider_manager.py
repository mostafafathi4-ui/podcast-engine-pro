"""Provider manager: named LLM writer profiles and cloud TTS keys.

Profiles persist in the same isolated DB as settings, keys are masked on the
way out, and writing the mask keeps the stored value. Probe calls exercise the
endpoint but never return a credential.
"""

from __future__ import annotations

import json
import os
import sys
import wave

import httpx
import pytest
from fastapi.testclient import TestClient

from vozonda_api import provider_profiles as profiles
from vozonda_api.main import app

client = TestClient(app)


@pytest.fixture(autouse=True)
def isolated_settings(tmp_path, monkeypatch):
    from vozonda_api import settings_store

    monkeypatch.setattr(settings_store, 'DB_PATH', tmp_path / 'providers.db')
    settings_store.ensure_table()
    profiles.initialize()


def _profile(name="gap", base="https://api.example.com/v1", key="sk-secret", models=None):
    return {
        "name": name,
        "base": base,
        "key": key,
        "models": models or [{"id": "m-1", "name": "Model 1"}],
    }


def test_llm_profile_create_masks_key():
    created = client.post("/managed/llm", json=_profile()).json()
    assert created["has_key"] is True
    assert created["key"] == profiles.MASK
    assert "sk-secret" not in json.dumps(created)


def test_llm_profile_update_keeps_stored_key_with_mask():
    created = client.post("/managed/llm", json=_profile()).json()
    pid = created["id"]
    updated = client.put(
        f"/managed/llm/{pid}",
        json={"name": "renamed", "base": created["base"], "key": profiles.MASK, "models": created["models"]},
    ).json()
    assert updated["name"] == "renamed"
    assert updated["key"] == profiles.MASK
    assert profiles.get_llm_profile(pid)["key"] == "sk-secret"


def test_llm_profile_update_replaces_key():
    created = client.post("/managed/llm", json=_profile()).json()
    pid = created["id"]
    assert client.put(f"/managed/llm/{pid}", json=_profile(key='sk-new')).is_success
    assert profiles.get_llm_profile(pid)["key"] == "sk-new"


def test_llm_profile_delete_clears_selection():
    created = client.post("/managed/llm", json=_profile()).json()
    pid = created["id"]
    from vozonda_api.settings_store import get_setting, set_setting

    set_setting("llm.profile_id", pid)
    assert client.delete(f"/managed/llm/{pid}").status_code == 200
    assert (get_setting("llm.profile_id") or "") == ""


def test_llm_profile_validation_and_unknown_ids():
    assert client.post("/managed/llm", json=_profile(base="ftp://example.com")).status_code == 422
    assert client.post("/managed/llm", json=_profile(name=" ")).status_code == 422
    assert client.post("/managed/llm", json=_profile(name="x" * 70)).status_code == 422
    assert client.put("/managed/llm/nope", json=_profile()).status_code == 404
    assert client.delete("/managed/llm/nope").status_code == 404
    assert client.post("/managed/llm/nope/probe").status_code == 404


class _FakeResponse:
    status_code = 200

    def json(self):
        return {"data": [{"id": "m-1", "name": "Model 1"}, {"id": "m-2"}]}


class _FakeClient:
    def __init__(self, status: int = 200):
        self.status = status

    async def get(self, url, headers=None):
        assert url.endswith("/models")
        assert headers and "Bearer sk-secret" in headers.get("Authorization", "")
        if self.status != 200:
            return _FakeResponse.__new__(_FakeResponse)
        response = _FakeResponse()
        response.status_code = self.status
        return response


class _FakeAsyncClient:
    def __init__(self, *args, **kwargs):
        pass

    async def __aenter__(self):
        return _FakeClient(200)

    async def __aexit__(self, *args):
        return None


def test_llm_probe_ok_with_stored_key(monkeypatch):
    created = client.post("/managed/llm", json=_profile(key="sk-secret")).json()
    monkeypatch.setattr(httpx, "AsyncClient", _FakeAsyncClient)
    result = client.post(f"/managed/llm/{created['id']}/probe").json()
    assert result["status"] == "ok"
    assert result["models"] == [{"id": "m-1", "name": "Model 1"}, {"id": "m-2", "name": "m-2"}]


def test_llm_probe_error_does_not_leak_key(monkeypatch):
    created = client.post("/managed/llm", json=_profile(key="sk-secret")).json()

    class _Down:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            raise OSError("boom")

        async def __aexit__(self, *args):
            return None

    monkeypatch.setattr(httpx, "AsyncClient", _Down)
    result = client.post(f"/managed/llm/{created['id']}/probe").json()
    assert result["status"] == "error"
    assert "sk-secret" not in json.dumps(result)


def test_tts_key_set_makes_engine_installed(monkeypatch):
    monkeypatch.delenv('VOZONDA_ELEVENLABS_API_KEY', raising=False)
    assert client.put("/managed/builtin/elevenlabs", json={"key": "el-key", "model":"test"}).json()["has_key"] is True
    assert os.environ.get("VOZONDA_ELEVENLABS_API_KEY") == "el-key"

    from vozonda_api.providers import _probe_installed_engines

    listing = {e["id"]: e for e in _probe_installed_engines()}
    assert listing["elevenlabs"]["installed"] is True

    client.delete("/managed/builtin/elevenlabs")
    assert not os.environ.get("VOZONDA_ELEVENLABS_API_KEY")


def test_tts_key_mask_keeps_stored_value(monkeypatch):
    var = 'VOZONDA_SPEECHIFY_API_KEY'
    monkeypatch.setenv(var, 'from-file')
    url = '/managed/builtin/speechify'
    for entry, expected in [('sp-key','sp-key'), (profiles.MASK,'sp-key'), ('new-key','new-key')]:
        assert client.put(url, json={'key':entry}).json()['has_key']
        assert os.environ[var] == expected
        assert expected not in client.get('/managed/builtin').text
    client.delete(url)
    assert os.environ[var] == 'from-file'


def test_tts_unknown_engine_rejected():
    assert client.put("/managed/builtin/nope", json={"key": "x"}).status_code == 422


def test_speech_overrides_restart_disable_and_remove(monkeypatch):
    from vozonda_api import voices
    from vozonda_api.providers import engine_blocked_reason
    from vozonda_api.settings_store import get_setting, set_setting

    url = '/managed/builtin/elevenlabs'
    monkeypatch.setenv('VOZONDA_ELEVENLABS_API_KEY', 'server-secret')
    monkeypatch.setenv('VOZONDA_ELEVENLABS_MODEL', 'initial')

    def change(**params):
        response = client.put(url, json={'key': '', **params})
        assert response.status_code == 200 and 'secret' not in response.text
        return response.json()

    try:
        assert client.put(url, json={'key': '', 'voice': '../bad'}).status_code == 422
        assert not change(model='new', voice='my-voice')['has_key']
        assert os.environ['VOZONDA_ELEVENLABS_API_KEY'] == 'server-secret'
        assert voices.default_cast_for('elevenlabs')['fa']['solo'] == 'my-voice'
        assert voices.normalize_voice({'a.timbre': 'my-voice'}) == {'a.timbre': 'my-voice'}
        assert change(key='panel-secret', model='new', voice='my-voice')['server_model'] == 'initial'
        set_setting('tts.engine', 'elevenlabs')
        assert change(action='disable')['disabled']
        profiles.initialize()
        assert get_setting('tts.engine') == 'piper' and engine_blocked_reason('elevenlabs')
        assert not change(action='enable')['disabled']
        assert os.environ['VOZONDA_ELEVENLABS_API_KEY'] == 'panel-secret'
        assert change(action='clear')['voice'] == 'my-voice'
        assert os.environ['VOZONDA_ELEVENLABS_API_KEY'] == 'server-secret'
        removed = change(action='remove')
        assert removed['disabled'] and not removed['voice'] and not removed['model']
        assert os.environ['VOZONDA_ELEVENLABS_MODEL'] == 'initial'
    finally:
        change(action='enable')
        client.delete(url)


def test_native_catalog_and_trial_do_not_activate_or_echo(monkeypatch):
    from vozonda_api.routers import managed

    base = 'https://api.anthropic.com/v1'
    pid = client.post('/managed/llm', json=_profile(base=base)).json()['id']
    url = '/managed/llm/' + pid

    async def catalog(self, endpoint, headers):
        assert endpoint == base + '/models'
        assert headers['x-api-key'] == 'sk-secret' and 'Authorization' not in headers
        return httpx.Response(200, json={'data': [{'id': 'one', 'display_name': 'First'}, {'id': 'sk-secret'}]})

    calls = []

    async def generate(**kwargs):
        calls.append(kwargs)
        if len(calls) > 1:
            raise httpx.ReadTimeout('sk-secret')
        return [{'text': 'sk-secret'}], ''

    monkeypatch.setattr(httpx.AsyncClient, 'get', catalog)
    monkeypatch.setattr(managed, 'script_call', generate)
    assert client.post(url+'/probe').json()['models'] == [{'id': 'one', 'name': 'First'}]
    assert client.post(url+'/trial', json={'id': 'missing'}).status_code == 422
    assert client.post(url+'/trial', json={'id': 'm-1'}).json() == {'status': 'ok'}
    assert client.post(url+'/trial', json={'id': 'm-1'}).json() == {'status': 'unknown'}
    assert len(calls) == 2 and calls[0]['key'] == 'sk-secret' and calls[0]['base'] == base
    assert profiles.selected('llm') is None


def test_managed_backup_is_independent_and_fails_over(monkeypatch):
    import asyncio

    from vozonda_api import pipeline, providers

    draft = _profile(models=[{'id':'one'}, {'id':'two'}])
    a = '/managed/llm/' + client.post('/managed/llm', json=draft).json()['id']
    b = '/managed/llm/' + client.post('/managed/llm', json=_profile(name='second',key='other')).json()['id']
    assert client.post(a+'/select', json={'id':'one'}).is_success
    assert client.post(a+'/select?backup=true', json={'id':'two'}).is_success
    assert [p['model'] for p in providers.llm_chain()] == ['one','two']
    assert client.put(a,json=_profile(models=[{'id':'one'}])).status_code == 422
    assert client.post(b+'/select?backup=true', json={'id':'missing'}).status_code == 422
    assert client.post(b+'/select?backup=true', json={'id':'m-1'}).is_success
    assert providers.project_writer()['model'] == 'one'
    calls = []

    async def translate(prov, *args, **kwargs):
        calls.append((prov['model'], prov['key']))
        if len(calls) == 1:
            raise ValueError('rejected')
        return 'ترجمهٔ آزمایشی'

    monkeypatch.setattr(pipeline, '_chat_completion', translate)
    asyncio.run(pipeline._narration_script('test', 'fa', 'en', None, 'test'))
    assert calls == [('one','sk-secret'), ('m-1','other')]
    token = providers.LOCAL_ONLY.set(True)
    try:
        assert providers.llm_chain() == []
    finally:
        providers.LOCAL_ONLY.reset(token)
    assert client.delete(a).is_success
    assert providers.llm_chain()[0]['key'] == 'other'
    with pytest.raises(ValueError):
        providers.project_writer()
    assert client.delete(b).is_success
    assert client.get('/settings').json()['settings']['llm.backup_engine'] == 'none'


def test_selected_writer_is_bound_to_its_destination():
    from vozonda_api.providers import project_writer

    draft = _profile(models=[{'id':'one'}, {'id':'\u200btwo'}])
    url = '/managed/llm/' + client.post('/managed/llm', json=draft).json()['id']
    assert client.post(url+'/select', json={'id':'missing'}).status_code == 422
    assert client.post(url+'/select', json={'id':'two'}).is_success
    assert project_writer()['model'] == 'two'
    assert project_writer()['key'] == 'sk-secret'
    draft.update(base='https://other.example.org/v1', key=profiles.MASK)
    assert client.put(url, json=draft).status_code == 422
    assert project_writer()['base'] == _profile()['base']
    assert client.put(url, json={**draft, 'key':'replacement'}).is_success
    assert project_writer()['key'] == 'replacement'
    assert client.put(url, json={**draft, 'clear_key':True}).is_success
    assert project_writer()['key'] == ''
    assert client.delete(url).is_success
    assert client.get('/settings').json()['settings']['llm.engine'] == 'none'


def test_write_only_credentials():
    for base in ['https://user:pass@example.org', 'http://example.org', 'https://example.org?key=test']:
        result = client.post('/managed/llm', json=_profile(base=base))
        assert result.status_code == 422 and 'sk-secret' not in result.text
    result = client.put('/settings/llm.api_key', json={'value':'dummy-write-only'})
    assert result.json()['value'] == profiles.MASK and 'dummy-write-only' not in result.text


def test_profile_auth(monkeypatch):
    monkeypatch.setenv('VOZONDA_TOKEN', 'fixture-token')
    assert client.get('/managed/llm').status_code == 401
    assert client.post('/managed/llm',json=_profile()).status_code == 401
    assert client.get('/managed/builtin',headers={'Authorization':'Bearer fixture-token'}).is_success


@pytest.mark.asyncio
async def test_writer_dispatch(monkeypatch):
    from vozonda_api.providers import project_writer
    from vozonda_api.providers.script import script_call_nonstreaming

    pid = client.post('/managed/llm', json=_profile()).json()['id']
    assert client.post(f'/managed/llm/{pid}/select', json={'id':'m-1'}).is_success
    writer = project_writer()

    def respond(request):
        assert str(request.url) == _profile()['base']+'/chat/completions'
        assert request.headers['authorization'] == 'Bearer sk-secret'
        assert json.loads(request.content)['model'] == 'm-1'
        return httpx.Response(200, json={'choices':[{'message':{'content':'[{"speaker":"A","text":"test"}]'}}]})

    factory = httpx.AsyncClient
    monkeypatch.setattr(httpx, 'AsyncClient', lambda **kw: factory(transport=httpx.MockTransport(respond), **kw))
    result, _ = await script_call_nonstreaming(prompt='test', **{k:writer[k] for k in ('base','key','model')})
    assert result[0]['text'] == 'test'


@pytest.mark.asyncio
async def test_speech_renderer_runs_as_file_without_httpx(tmp_path, monkeypatch):
    from vozonda_api.pipeline import render_tts_config
    from vozonda_api.providers import LOCAL_ONLY, _probe_installed_engines

    # Install a stdlib HTTP fixture in the child interpreter only.
    (tmp_path/'sitecustomize.py').write_text('''
import io, wave, json, sys, urllib.request
sys.modules['httpx'] = None
def fake(self, req, **kwargs):
    assert req.full_url == 'https://api.example.com/v1/audio/speech'
    assert req.get_header('Authorization') == 'Bearer sk-secret'
    assert json.loads(req.data) == dict(model='m-1', voice='sample', input='hello', response_format='wav')
    buf = io.BytesIO()
    with wave.open(buf,'wb') as dst:
        dst.setparams((1,2,16000,0,'NONE','not compressed'))
        dst.writeframes(bytes(3200))
    buf.seek(0)
    return buf
urllib.request.OpenerDirector.open = fake
''', encoding='utf8')
    monkeypatch.setenv('PYTHONPATH', str(tmp_path))
    draft = {**_profile(), 'voice':'sample'}
    url = '/managed/tts/' + client.post('/managed/tts', json=draft).json()['id']
    assert client.post(url+'/select', json={'id':'m-1'}).is_success
    assert any(p['id']=='speech_http' and p['installed'] for p in _probe_installed_engines())
    cfg = tmp_path/'config.json'
    cfg.write_text(json.dumps({'out':str(tmp_path/'sample.wav'), 'segments':[{'text':'hello'}]}))
    token = LOCAL_ONLY.set(True)
    try:
        with pytest.raises(ValueError, match='local-only'):
            await render_tts_config('speech_http',cfg,job_id='fixture',python=sys.executable,strict=True)
    finally:
        LOCAL_ONLY.reset(token)
    path = await render_tts_config('speech_http',cfg,job_id='fixture',python=sys.executable,strict=True)
    with wave.open(str(path)) as wav:
        assert wav.getnframes() == 4800
    assert 'sk-secret' not in cfg.read_text()
    assert client.delete(url).is_success
    assert not profiles.selected('tts')
