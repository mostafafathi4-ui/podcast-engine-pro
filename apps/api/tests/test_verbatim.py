import asyncio
import json
import subprocess

import pytest
from fastapi.testclient import TestClient

from vozonda_api import doctor, jobs, main, pipeline, pronunciation, providers


@pytest.fixture()
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(jobs, 'DB_PATH', tmp_path / 'jobs.db')
    monkeypatch.setattr(main, 'store', jobs.JobStore())
    monkeypatch.setattr(main, '_run', lambda *_: asyncio.sleep(0))
    monkeypatch.setattr(pipeline, 'MEDIA_DIR', tmp_path)
    return TestClient(main.app)


@pytest.mark.parametrize('text', ['  این متن من است.\r\n\r\n  برای ضبط.  ', 'Hi!', 'https://example.org/a',
                                  'A longer text for reading. ' * 3600, 'س' * 100000], ids=['fa', 'short', 'url', 'long', 'limit'])
def test_no_writer_or_fetch(client, monkeypatch, text):
    def forbidden(*a, **kw):
        pytest.fail('unexpected rewrite or network path')

    for key in ('llm_chain', 'script_call', '_attach_insights', '_generate_episode_title', '_run_from_body', '_chat_completion'):
        monkeypatch.setattr(pipeline, key, forbidden)
    monkeypatch.setattr(pronunciation, 'apply_pronunciations_segments', forbidden)
    monkeypatch.setattr(doctor, '_llm_ok', forbidden)
    monkeypatch.setattr(providers, '_probe_installed_engines', lambda: [])
    for key in ('_tts_python_ok', '_tts_renderable', '_ffmpeg_ok', '_media_writable', '_model_cache_hint'):
        monkeypatch.setattr(doctor, key, lambda: (True, 'ok'))
    job = client.post('/jobs', json={'verbatim': True, 'text': text, 'hosts': 3}).json()
    assert job['hosts'] == job['voice_profile']['count'] == 1 and job['format'] == 'narration'
    if text == 'Hi!':
        main.store.create('local', text, fmt='narration', hosts=1, voice=job['voice_profile'], local_only=True)
        job = main.store.get('local')
    rendered = []

    async def render(store, job_id, lines, workdir, **kw):
        assert pipeline.LOCAL_ONLY.get() == bool(job['local_only'])
        assert kw['fmt'] == 'narration'
        rendered.extend(x['text'] for x in lines)
        (workdir / f'{job_id}.timing.json').write_text(json.dumps([1] * len(lines)))
        return workdir / f'{job_id}.wav'

    async def drain():
        return [j async for j in pipeline.run_job(main.store, job['id'])][-1]

    monkeypatch.setattr(pipeline, '_voice_local', render)
    monkeypatch.setattr(pipeline, '_master', lambda *a, **kw: asyncio.sleep(0))
    monkeypatch.setattr(pipeline, '_spawn_background', lambda coro: coro.close())
    monkeypatch.setattr(subprocess, 'run', lambda *a, **kw: subprocess.CompletedProcess([], 0, stdout='10'))
    result = asyncio.run(drain())
    assert result['state'] == 'done'
    assert ''.join(rendered) == ''.join(x['text'] for x in result['script']) == text
    assert all(x.strip() and len(x) <= 900 for x in rendered)


@pytest.mark.parametrize('changes', [{'text': '  '}, {'text': 'x' * 100001}, {'language': 'fa'},
                                     {'research_mode': True}, {'url': 'https://example.org'}, {'review_script': True},
                                     {'target_minutes': 4}, {'digest': True}, {'focus': 'change'}])
def test_incompatible(client, changes):
    response = client.post('/jobs', json={'verbatim': True, 'text': 'سلام', **changes})
    assert response.status_code == 422 and 'خوانش' in response.text
