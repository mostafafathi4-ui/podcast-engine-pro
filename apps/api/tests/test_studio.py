import asyncio
import io
import json

import numpy as np
import pytest
import soundfile as sf
from fastapi.testclient import TestClient

from vozonda_api import jobs, main, music_library, pipeline, settings_store, studio


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(jobs, 'DB_PATH', tmp_path / 'jobs.db')
    monkeypatch.setattr(settings_store, 'DB_PATH', jobs.DB_PATH)
    settings_store.ensure_table()
    monkeypatch.setattr(main, 'store', jobs.JobStore())
    monkeypatch.setattr(main, '_run', lambda *_: asyncio.sleep(0))
    return TestClient(main.app)


def sample(fmt='WAV'):
    buf = io.BytesIO()
    t = np.arange(16000 * 23) / 16000
    track = .3 * np.sin(2 * np.pi * t * 196) * np.exp(-10 * (t % .5))
    track[:16000] = 0
    sf.write(buf, np.column_stack([track, track]), 16000, format=fmt)
    return buf.getvalue()


@pytest.mark.parametrize('fmt', ['WAV', 'FLAC', 'MP3', 'OGG'])
def test_import_and_preview(client, fmt):
    audio = sample(fmt)
    response = client.post('/music/upload', content=audio, params={'title': 'قطعهٔ خودم'})
    assert response.status_code == 200, response.text
    entry = response.json()
    key = entry['id']
    assert 118 <= entry['bpm'] <= 122 and len(entry['cuts']) > 1 and len(entry['peaks']) == 96
    assert entry['cuts'][0]['start'] >= .96
    assert (music_library.root() / key / 'original').read_bytes() == audio
    assert client.post('/music/upload', content=audio).json() == entry
    assert len(client.get('/music/library').json()['tracks']) == 211
    preview = client.get(f'/music/preview/{key}?start=1&end=3')
    assert sf.info(io.BytesIO(preview.content)).duration == 2
    assert client.get(f'/music/preview/{key}?start=4&end=1').status_code == 422


def test_bad_inputs(client):
    for audio in (b'', b'not audio'):
        assert client.post('/music/upload', content=audio).status_code == 422
    with pytest.raises(ValueError):
        music_library.analyse(np.zeros(24000))
    for cue in ({'track': 'unknown'}, {'track': 'mist-accent', 'end': 8}, {'gain': 2}, {'start': 4}):
        plan = {'cues': {'intro': cue}}
        response = client.post('/jobs', json={'verbatim': True, 'text': 'الف', 'studio': plan})
        assert response.status_code == 422
    assert client.get('/music/preview/mist-accent').content.startswith(b'RIFF')


def test_settings_snapshot(client):
    config = {'mode': 'custom', 'cues': {'bed': {'track': 'orbit-bed', 'length': 23}}}
    assert client.put('/settings/music.studio', json={'value': json.dumps(config)}).status_code == 200
    payload = {'text': 'خوانش', 'verbatim': True}
    first = client.post('/jobs', json=payload).json()
    second = client.post('/jobs', json={**payload, 'studio': {'mode': 'off'}}).json()
    assert first['voice_profile']['studio'] == config
    assert not pipeline._is_music_enabled(main.store, second['id'])
    assert json.loads(client.get('/settings').json()['settings']['music.studio']) == config


def test_duck_fade_and_musical_clock(tmp_path):
    rate = 8000
    speech = np.zeros(rate * 70, dtype='float32')
    speech[rate:rate*5] = .2
    gain = studio.envelope(speech, rate, -16)
    assert gain[0] > .9 and gain[80] < .2 and gain[350] > .95
    loop = studio.fit(np.linspace(-.4, .4, rate), rate * 5, rate, .2)
    assert abs(loop[0]) + abs(loop[-1]) == 0 and np.abs(np.diff(loop)).max() < .005
    path = tmp_path / 'episode.wav'
    sf.write(path, speech, rate)
    roles = ['intro', 'transition', 'break', 'accent', 'chapter', 'outro', 'bed']
    plan = studio.Plan(mode='custom', cues={r: studio.Cue(track='mist-accent') for r in roles})
    job = {'script': [{'text': 'test'}] * 7, 'chapters': [{'word_offset': 4}]}
    result = studio.mix(path, plan, job, [10.] * 7)
    output, _ = sf.read(path)
    assert len(output) == len(speech) and np.max(np.abs(output)) <= .901
    times = {x['role']: x['from'] for x in result['cues']}
    assert set(times) == set(roles) and times['chapter'] == 40 and times['transition'] == 20
    assert np.std(output[rate * 55:]) > .0001


def test_recover_before_replace(client, tmp_path):
    path = tmp_path / 'speech.wav'
    path.write_bytes(sample())
    before = path.read_bytes()
    plan = studio.Plan(mode='custom', cues={'bed': studio.Cue(track='missing')})
    with pytest.raises(FileNotFoundError):
        studio.mix(path, plan, {}, None)
    assert path.read_bytes() == before
