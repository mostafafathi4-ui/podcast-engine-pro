"""Offline Fish contracts. No network, real credentials or synthesis."""
from __future__ import annotations

import asyncio
import base64
import io
import json
import os
import subprocess
import sys
import urllib.error
import wave
from dataclasses import replace

import msgpack
import pytest

from vozonda_api import dictation_fish as asr
from vozonda_api import render_fish as renderer
from vozonda_api.providers import fish


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    monkeypatch.setattr('vozonda_api.envfile.load_env_file', lambda *a, **kw: None)
    for name in list(os.environ):
        if 'FISH_' in name:
            monkeypatch.delenv(name)
    monkeypatch.setenv('FISH_API_KEY', 'fake-key')
    monkeypatch.setenv('FISH_MODEL', 'test-model')
    monkeypatch.setenv('FISH_ALLOWED_MODELS', 'test-model,other-model')
    monkeypatch.setenv('FISH_DIALOGUE_MODELS', 'test-model')
    monkeypatch.setenv('FISH_VOICE', 'voice-a')
    monkeypatch.setenv('FISH_ASR_MODEL', 'asr-model')
    monkeypatch.setenv('FISH_ALLOWED_ORIGINS', '["http://localhost:4173"]')


def wav_bytes(rate=44100):
    buf = io.BytesIO()
    with wave.open(buf, 'wb') as wav:
        wav.setparams((1, 2, rate, 0, 'NONE', 'not compressed'))
        wav.writeframes(b'\x01\x00' * 200)
    return buf.getvalue()


def test_discovery_and_defaults(monkeypatch):
    from vozonda_api.providers import tts_engines
    from vozonda_api.voices import default_cast_for

    monkeypatch.setattr(renderer.urllib.request, 'urlopen', lambda *a, **kw: pytest.fail('discovery did HTTP'))
    assert 'fish' in tts_engines()
    assert fish.is_installed()
    assert default_cast_for('fish')['fa']['a'] == fish.SPEAKERS[0]['id']
    assert default_cast_for('fish')['fa']['b'] == fish.SPEAKERS[1]['id']
    monkeypatch.setenv('FISH_MODEL', 'typo')
    assert not fish.is_installed()


@pytest.mark.parametrize('config', [
    {'speed': .49}, {'volume': float('nan')}, {'temperature': 1.1}, {'top_p': -1},
    {'sample_rate': 48000}, {'latency': 'instant'}, {'normalize': 'yes'},
    {'chunk_length': 99}, {'max_new_tokens': 2.5}, {'mp3_bitrate': 256},
    {'features': 'quality-guard'}, {'normalize_loudness': 'false'},
    {'pronunciation_dictionary': [{'id': 'x'}]},
    {'pronunciation_dictionary': [{'items': [{'key': 'a', 'value': '<|bad|>', 'type': 'alias'}]}]},
    {'pronunciation_dictionary': [{'items': []}, {'id': 'abc', 'version': 'one'}]},
])
def test_invalid_config_rejected_before_request(monkeypatch, tmp_path, config):
    monkeypatch.setattr(renderer.urllib.request, 'urlopen', lambda *a, **kw: pytest.fail('invalid options did HTTP'))
    with pytest.raises(ValueError):
        renderer.render_segment('hello', 'voice-a', tmp_path / 'bad.wav', voice_config=config)


def test_model_typo_rejected_before_request(monkeypatch, tmp_path):
    monkeypatch.setattr(renderer.urllib.request, 'urlopen', lambda *a, **kw: pytest.fail('typo did HTTP'))
    with pytest.raises(ValueError, match='ALLOWED_MODELS'):
        renderer.render_segment('hello', 'voice-a', tmp_path / 'bad.wav', model='typo')


def test_free_speed_and_safe_rejection(monkeypatch, tmp_path):
    calls = []

    def reject(request, **kwargs):
        calls.append(json.loads(request.data))
        raise urllib.error.HTTPError(request.full_url, 400, 'bad', {}, io.BytesIO(b'prosody.speed private'))

    monkeypatch.setattr(renderer.urllib.request, 'urlopen', reject)
    monkeypatch.setenv('FISH_SPEED', '.97')
    monkeypatch.setenv('FISH_ALLOWED_MODELS', 'test-free')
    with pytest.raises(renderer.SynthesisRejected, match='prosody.speed') as err:
        renderer.render_segment('hello', 'voice-a', tmp_path / 'audio.wav', model='test-free')
    assert len(calls) == 1 and 'prosody' not in calls[0] and 'private' not in str(err.value)


def test_normal_speed_omits_restricted_parameters():
    body = renderer.payload('آزمایش', 'test', 'wav', {'speed': 1.0}, 'Persian')
    assert 'prosody' not in body and body['language'] == 'fa'
    assert renderer.payload('one', 'test', 'wav', {'volume': -2}, 'English')['prosody'] == {'volume': -2}


def test_controls_and_real_wav(monkeypatch, tmp_path):
    captured = []
    def respond(request, **kwargs):
        captured.append(request)
        return io.BytesIO(wav_bytes())
    monkeypatch.setattr(renderer.urllib.request, 'urlopen', respond)
    out = renderer.render_segment('[calm] سلام <emphasis>جهان</emphasis>', 'voice-a', tmp_path / 'fa.wav',
        language='fa', voice_config={'speed': .97, 'volume': -1, 'normalize': True,
        'temperature': .6, 'top_p': .8, 'repetition_penalty': 1.2, 'latency': 'normal',
        'condition_on_previous_chunks': True, 'features': ['quality-guard'],
        'pronunciation_dictionary': [{'items': [{'key': 'AI', 'value': 'هوش مصنوعی', 'type': 'alias'}]}]})
    assert len(captured) == 1
    request = captured[0]
    body = json.loads(request.data)
    assert request.get_header('Model') == 'test-model'
    assert request.get_header('Authorization') == 'Bearer fake-key'
    assert body['reference_id'] == 'voice-a'
    assert body['prosody'] == {'speed': .97, 'volume': -1}
    assert body['text'].startswith('[calm]') and body['language'] == 'fa'
    assert 'fake-key' not in out.with_suffix('.wav.metadata.json').read_text(encoding='utf-8')
    with wave.open(str(out)) as wav:
        assert wav.getframerate() == 44100 and wav.getnframes() == 200


@pytest.mark.parametrize('extension,signature,rate', [('mp3', b'ID3abc', 44100), ('opus', b'OggSabc', 48000), ('pcm', b'\0\0', 16000)])
def test_exports(monkeypatch, tmp_path, extension, signature, rate):
    monkeypatch.setattr(renderer.urllib.request, 'urlopen', lambda *a, **kw: io.BytesIO(signature))
    out = renderer.render_segment('hello', 'voice-a', tmp_path / f'export.{extension}', voice_config={'sample_rate': rate})
    assert out.read_bytes() == signature


def test_sse_latest_alignment_and_offsets(monkeypatch, tmp_path):
    audio = wav_bytes()
    events = []
    for i, (seq, offset, text) in enumerate([(0, 0, 'stale'), (0, 0, 'final'), (1, 2, 'second')]):
        events.append({'audio_base64': base64.b64encode(audio if i == 0 else b'').decode(),
            'chunk_seq': seq, 'chunk_audio_offset_sec': offset, 'alignment': {'segments': [{'text': text, 'start': 0, 'end': 1}]}})
    stream = b''.join(b'event: message\r\ndata: ' + json.dumps(e).encode() + b'\r\n\r\n' for e in events)
    monkeypatch.setattr(renderer.urllib.request, 'urlopen', lambda *a, **kw: io.BytesIO(stream))
    out = renderer.render_segment('hello', 'voice-a', tmp_path / 'time.wav', voice_config={'mode': 'timestamps'})
    timeline = json.loads(out.with_suffix('.wav.metadata.json').read_text(encoding='utf-8'))['timeline']
    assert [row['text'] for row in timeline] == ['final', 'second']
    assert timeline[1]['start'] == 2


def test_variable_streaming_header():
    data = bytearray(wav_bytes())
    data[36:36] = b'fshw' + (94).to_bytes(4, 'little') + bytes(94)
    data[4:8] = (0xffffff00 + 138).to_bytes(4, 'little')
    data[142:146] = (0xffffff00).to_bytes(4, 'little')
    fixed = renderer.finalized_wav(bytes(data), 44100)
    assert fixed[146:] == wav_bytes()[44:]
    assert int.from_bytes(fixed[4:8], 'little') == len(data) - 8
    with pytest.raises(ValueError):
        renderer.finalized_wav(bytes(data[:-1]), 44100)


def test_streaming_wav_sentinel():
    audio = bytearray(wav_bytes())
    audio[4:8] = b'\xff' * 4
    audio[40:44] = b'\xff' * 4
    assert renderer.finalized_wav(bytes(audio), 44100) == wav_bytes()
    audio[4:8] = (0xffffff24).to_bytes(4, 'little')
    audio[40:44] = (0xffffff00).to_bytes(4, 'little')
    assert renderer.finalized_wav(bytes(audio), 44100) == wav_bytes()
    with pytest.raises(ValueError):
        renderer.finalized_wav(wav_bytes()[:-10], 44100)


@pytest.mark.parametrize('status,kind', [(400, renderer.SynthesisRejected), (401, renderer.SynthesisRejected),
    (402, renderer.SynthesisRejected), (429, renderer.SynthesisRejected), (500, renderer.SynthesisUnknown)])
def test_no_retries_or_secret_error(monkeypatch, tmp_path, status, kind):
    calls = []
    def error(request, **kwargs):
        calls.append(request)
        raise urllib.error.HTTPError(request.full_url, status, 'fake-key', {}, io.BytesIO(b'private'))
    monkeypatch.setattr(renderer.urllib.request, 'urlopen', error)
    with pytest.raises(kind) as exc:
        renderer.render_segment('hello', 'voice-a', tmp_path / 'no.wav')
    assert len(calls) == 1 and 'fake-key' not in str(exc.value)
    assert not (tmp_path / 'no.wav').exists()


def test_corrupt_success_is_unknown_and_preserves_existing(monkeypatch, tmp_path):
    monkeypatch.setattr(renderer.urllib.request, 'urlopen', lambda *a, **kw: io.BytesIO(b'broken'))
    out = tmp_path / 'existing.wav'
    out.write_bytes(b'original')
    with pytest.raises(renderer.SynthesisUnknown):
        renderer.render_segment('hello', 'voice-a', out)
    assert out.read_bytes() == b'original'


def test_native_dialogue_validation():
    body = renderer.payload('<|speaker:0|>سلام<|speaker:1|>درود', ['a', 'b'], 'wav', {}, 'fa')
    assert body['reference_id'] == ['a', 'b']
    with pytest.raises(ValueError):
        renderer.payload('<|speaker:2|>bad', ['a', 'b'], 'wav', {}, 'fa')


def test_content_registry_cache_and_unknown(monkeypatch, tmp_path):
    from vozonda_api.podcast_content.config import load_settings
    from vozonda_api.podcast_content.errors import ProviderUnknown
    from vozonda_api.podcast_content.tts_registry import create_renderer, renderer_identity, select_provider

    config = replace(load_settings(), tts_engine='fish', language='fa', tts_voice='', tts_http_model='', speaker_voices={})
    provider, reason = select_provider(config)
    assert provider is not None and not reason
    adapted = create_renderer(provider, config)
    assert adapted.available()
    identity = renderer_identity(adapted)
    adapted.voice_config['speed'] = .9
    assert renderer_identity(adapted) != identity
    def fail(*args, **kwargs):
        raise renderer.SynthesisUnknown('UNKNOWN')
    monkeypatch.setattr(fish, 'render_segment', fail)
    with pytest.raises(ProviderUnknown):
        adapted.render('hello', tmp_path / 'out.wav')
    en = create_renderer(provider, replace(config, language='en'))
    # Explicit language-specific configuration wins over a generic fallback.
    monkeypatch.setenv('FISH_VOICE_EN', fish.SPEAKERS[2]['id'])
    en = create_renderer(provider, replace(config, language='en'))
    assert en.voice == fish.SPEAKERS[2]['id']


def test_plain_file_stdlib_pipeline(tmp_path):
    wrapper = tmp_path / 'wrapper.py'
    wrapper.write_text("import io,runpy,sys,urllib.request,wave\n"
        "buf=io.BytesIO()\nw=wave.open(buf,'wb')\nw.setparams((1,2,44100,0,'NONE','not compressed'))\n"
        "w.writeframes(b'\\0\\0'*200)\nw.close()\n"
        "urllib.request.urlopen=lambda *a,**k:io.BytesIO(buf.getvalue())\n"
        "script=sys.argv.pop(1)\nrunpy.run_path(script,run_name='__main__')\n", encoding='utf-8')
    config = tmp_path / 'cfg.json'
    out = tmp_path / 'out.wav'
    config.write_text(json.dumps({'segments': [{'speaker': 'a', 'text': 'one'}, {'speaker': 'b', 'text': 'two'}],
                                 'voices': {'a': 'voice-a', 'b': 'voice-b'}, 'out': str(out), 'gap_ms': 0}), encoding='utf-8')
    result = subprocess.run([sys.executable, '-S', str(wrapper), renderer.__file__, '--config', str(config)],
                            capture_output=True, timeout=15, check=False)
    assert result.returncode == 0, result.stderr.decode()
    with wave.open(str(out)) as wav:
        assert wav.getnframes() == 400
    assert len(json.loads(out.with_suffix('.timing.json').read_text())) == 2


def test_pipeline_preflights_later_voice_and_core_shape(monkeypatch, tmp_path):
    monkeypatch.setattr(renderer.urllib.request, 'urlopen', lambda *a, **kw: pytest.fail('invalid later voice did HTTP'))
    cfg = {'segments': [{'speaker': 'a', 'text': 'one'}, {'speaker': 'b', 'text': 'two'}],
           'voices': {'a': {'timbre': 'voice-a', 'speed': .95}, 'b': {'timbre': 'invalid / voice'}},
           'out': str(tmp_path / 'out.wav')}
    with pytest.raises(ValueError):
        renderer.render_config(cfg)
    monkeypatch.setattr(renderer.urllib.request, 'urlopen', lambda *a, **kw: io.BytesIO(wav_bytes()))
    cfg['voices']['b'] = {'timbre': 'voice-b', 'voice_config': {'temperature': .5}}
    renderer.render_config(cfg)
    assert len(json.loads((tmp_path / 'out.timing.json').read_text())) == 2


def test_native_pipeline_single_request(monkeypatch, tmp_path):
    calls = []
    def respond(request, **kw):
        calls.append(json.loads(request.data))
        return io.BytesIO(wav_bytes())
    monkeypatch.setattr(renderer.urllib.request, 'urlopen', respond)
    renderer.render_config({'segments': [{'speaker': 'a', 'text': 'one'}, {'speaker': 'b', 'text': 'two'}],
        'voices': {'a': {'timbre': 'voice-a'}, 'b': {'timbre': 'voice-b'}},
        'out': str(tmp_path / 'native.wav'), 'native_dialogue': True})
    assert len(calls) == 1 and calls[0]['reference_id'] == ['voice-a', 'voice-b']
    assert calls[0]['text'] == '<|speaker:0|>one<|speaker:1|>two'


def test_token_scope_origin_and_no_key_return(monkeypatch):
    calls = []
    def respond(request, **kwargs):
        calls.append(request)
        return io.BytesIO(json.dumps({'token': 'ek-fish-test', 'expires_in': 60}).encode())
    monkeypatch.setattr(asr.urllib.request, 'urlopen', respond)
    result = asr.mint_client_token()
    assert 'fake-key' not in json.dumps(result)
    body = json.loads(calls[0].data)
    assert body['single_use'] is True and body['scopes'] == ['stt:write']
    assert body['max_session_duration_seconds'] == 120
    assert body['allowed_origins'] == ['http://localhost:4173']
    monkeypatch.setenv('FISH_ALLOWED_ORIGINS', '["https://example.org/path"]')
    with pytest.raises(ValueError):
        asr.mint_client_token()


def test_asr_binary_protocol_final_only(monkeypatch):
    sent = []
    class Socket:
        async def __aenter__(self): return self
        async def __aexit__(self, *args): return None
        async def send(self, message): sent.append(msgpack.unpackb(message, raw=False))
        async def recv(self): return msgpack.packb({'type': 'session_started', 'config': {'model': 'asr-model'}}, use_bin_type=True)
        def __aiter__(self): return self.events()
        async def events(self):
            # Yield to allow the sender to complete, then deliver finals.
            await asyncio.sleep(0)
            for event in [{'type': 'draft', 'text': 'wrong'}, {'type': 'committed', 'text': 'سلام', 'turn_index': 0},
                          {'type': 'committed', 'text': 'درود', 'turn_index': 1}, {'type': 'session_done'}]:
                yield msgpack.packb(event, use_bin_type=True)
    monkeypatch.setattr('websockets.asyncio.client.connect', lambda *a, **kw: Socket())
    async def audio(): yield b'\1\0' * 200
    assert asyncio.run(asr.transcribe_pcm(audio())) == 'سلام درود'
    assert sent[0]['type'] == 'config'
    assert sent[1]['data'] == b'\1\0' * 200
    assert sent[-1]['type'] == 'audio_done'


def test_authenticated_catalog_and_session(api_client, monkeypatch):
    monkeypatch.setenv('VOZONDA_TOKEN', 'test-write-token')
    assert api_client.get('/speech/fish/catalog/voices').status_code == 401
    monkeypatch.setattr(fish, 'catalog', lambda kind: {'items': []})
    result = api_client.get('/speech/fish/catalog/voices', headers={'Authorization': 'Bearer test-write-token'})
    assert result.status_code == 200
    monkeypatch.setattr(asr, 'mint_client_token', lambda: {'token': 'ek-fish-test', 'url': asr.socket_url()})
    result = api_client.post('/speech/fish/dictation-session', json={}, headers={'Authorization': 'Bearer test-write-token'})
    assert result.status_code == 200 and result.headers['cache-control'] == 'no-store'
