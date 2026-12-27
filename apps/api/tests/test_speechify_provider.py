"""Offline Speechify contracts. No keys, paid requests, GPU or network."""

from __future__ import annotations

import asyncio
import base64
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

from vozonda_api import dictation_speechify as dictation
from vozonda_api import render_speechify as renderer
from vozonda_api.plugins.types import Permission
from vozonda_api.providers import speechify, tts_engines


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    import os

    for name in list(os.environ):
        if name.startswith(("SPEECHIFY_", "VOZONDA_SPEECHIFY_")):
            monkeypatch.delenv(name)
    monkeypatch.setenv("SPEECHIFY_API_KEY", "fake-test-key")
    monkeypatch.setenv("SPEECHIFY_MODEL", "configured-model")
    monkeypatch.setenv("SPEECHIFY_VOICE", "taraneh")
    monkeypatch.setenv("SPEECHIFY_DICTATION_MODEL", "configured-dictation-model")
    monkeypatch.setattr(renderer.urllib.request, "urlopen", Mock(side_effect=AssertionError("unexpected network")))


def wav_bytes():
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setparams((1, 2, 24000, 0, "NONE", "not compressed"))
        wav.writeframes(b"\x01\0" * 2400)
    return buf.getvalue()


def response(monkeypatch, audio=None, *, stream=False):
    audio = wav_bytes() if audio is None else audio
    data = audio if stream else json.dumps({"audio_data": base64.b64encode(audio).decode(),
        "speech_marks": {"chunks": []}, "billable_characters_count": 4}).encode()
    call = Mock(side_effect=lambda *a, **k: io.BytesIO(data))
    monkeypatch.setattr(renderer.urllib.request, "urlopen", call)
    return call


def test_metadata_discovered_without_sdk_or_network():
    meta = tts_engines(refresh=True)["speechify"]
    assert meta == speechify.META
    assert Permission.NETWORK in meta.permissions
    assert not meta.supports_emotion_instructions
    assert not meta.supports_paralinguistic_tags
    assert Path(renderer.__file__).name == meta.renderer
    assert speechify.is_installed()


def test_configuration_precedence(monkeypatch):
    monkeypatch.setenv("VOZONDA_SPEECHIFY_MODEL", "prefixed-model")
    assert renderer.option("MODEL") == "prefixed-model"
    monkeypatch.delenv("VOZONDA_SPEECHIFY_MODEL")
    monkeypatch.delenv("SPEECHIFY_MODEL")
    assert not speechify.is_installed()


def test_approved_casts_are_language_specific():
    from vozonda_api.voices import SPEECHIFY_SPEAKERS, default_cast_for

    casts = default_cast_for('speechify')
    assert casts['fa'] == {'a': 'sohrab', 'b': 'taraneh', 'c': 'rudabeh', 'solo': 'taraneh'}
    assert casts['en']['a'] == 'rob'
    assert casts['en']['c'] == 'john-rhys-davies'
    assert not set(casts['en'].values()) & {'taraneh', 'sohrab', 'rudabeh'}
    assert {row['id'] for row in SPEECHIFY_SPEAKERS if row['native'] == 'Persian'} == {'taraneh', 'sohrab', 'rudabeh'}


def test_content_language_defaults_and_explicit_overrides(monkeypatch):
    from vozonda_api.podcast_content.config import load_settings
    from vozonda_api.podcast_content.speechify import configured_renderer

    monkeypatch.delenv('SPEECHIFY_VOICE')
    base = replace(load_settings(), tts_voice='', speaker_voices={})
    fa = configured_renderer(replace(base, language='fa'))
    en = configured_renderer(replace(base, language='en'))
    assert fa.voice == 'taraneh' and fa.speaker_voices['a'] == 'sohrab'
    assert en.voice == 'geffen_32' and en.speaker_voices['a'] == 'rob'
    assert en.speaker_voices['c'] == 'john-rhys-davies'
    monkeypatch.setenv('SPEECHIFY_VOICE_EN', 'rob')
    monkeypatch.setenv('SPEECHIFY_VOICE', 'taraneh')
    monkeypatch.setenv('SPEECHIFY_SPEAKER_VOICES_EN', '{"b":"john-rhys-davies"}')
    en = configured_renderer(replace(base, language='en'))
    assert en.voice == 'rob' and en.speaker_voices['b'] == 'john-rhys-davies'
    assert en.speaker_voices['solo'] == 'rob'
    explicit = configured_renderer(replace(base, language='en', tts_voice='taraneh', speaker_voices={'a': 'rudabeh'}))
    assert explicit.voice == 'taraneh' and explicit.speaker_voices['solo'] == 'taraneh'
    assert explicit.speaker_voices['a'] == 'rudabeh'


def test_json_audio_is_decoded_and_wav_validated(monkeypatch, tmp_path):
    call = response(monkeypatch)
    target = renderer.render_segment('سلام & <test>', 'taraneh', tmp_path / 'test.wav', language='fa')
    req = call.call_args.args[0]
    payload = json.loads(req.data)
    assert req.full_url.endswith('/audio/speech')
    assert req.get_header('Authorization') == 'Bearer fake-test-key'
    assert payload['model'] == 'configured-model'
    assert payload['language'] == 'fa-IR'
    assert payload['output_format'] == 'wav_24000'
    assert '&amp;' in payload['input'] and '&lt;test&gt;' in payload['input']
    assert payload['options'] == {'loudness_normalization': True, 'text_normalization': True}
    with wave.open(str(target), 'rb') as wav:
        assert (wav.getframerate(), wav.getnchannels(), wav.getsampwidth(), wav.getnframes()) == (24000, 1, 2, 2400)
    metadata = target.with_suffix('.speechify.json').read_text()
    assert 'speech_marks' in metadata
    assert 'fake-test-key' not in metadata and 'audio_data' not in metadata


def test_stream_pcm_wrapped_in_real_wav(monkeypatch, tmp_path):
    call = response(monkeypatch, b'\x01\0' * 2400, stream=True)
    path = renderer.render_segment('سلام', 'rob', tmp_path / 'stream.wav', voice_config={'mode': 'stream'})
    req = call.call_args.args[0]
    assert req.full_url.endswith('/audio/stream')
    assert req.get_header('Accept') == 'audio/pcm'
    assert json.loads(req.data)['output_format'] == 'pcm_24000'
    assert path.read_bytes().startswith(b'RIFF')


def test_streaming_wav_length_sentinels_are_finalized(monkeypatch, tmp_path):
    raw = bytearray(wav_bytes())
    raw[4:8] = b'\xff' * 4
    at = raw.index(b'data')
    raw[at + 4:at + 8] = b'\xff' * 4
    response(monkeypatch, bytes(raw))
    out = renderer.render_segment('hello', 'rob', tmp_path / 'sentinel.wav')
    with wave.open(str(out), 'rb') as wav:
        assert wav.getnframes() == 2400
        assert len(wav.readframes(2400)) == 4800


@pytest.mark.parametrize('ext,fmt', [('.mp3', 'mp3'), ('.ogg', 'ogg'), ('.aac', 'aac')])
@pytest.mark.parametrize('mode', ['speech', 'stream'])
def test_export_formats(monkeypatch, tmp_path, ext, fmt, mode):
    call = response(monkeypatch, b'encoded-audio', stream=mode == 'stream')
    out = renderer.render_segment('hello', 'rob', tmp_path / ('sample' + ext), voice_config={'mode': mode})
    payload = json.loads(call.call_args.args[0].data)
    assert payload.get('audio_format', payload.get('output_format')).startswith(fmt)
    assert out.read_bytes() == b'encoded-audio'


def test_delivery_controls_and_pronunciation(monkeypatch, tmp_path):
    call = response(monkeypatch)
    renderer.render_segment('hello', 'rob', tmp_path / 'test.wav', voice_config={
        'rate': '-10%', 'pitch': '-5%', 'volume': '-3dB', 'text_normalization': False,
        'loudness_normalization': False, 'pronunciations': [{'text': 'API', 'alias': 'A P I'}],
    })
    payload = json.loads(call.call_args.args[0].data)
    assert 'rate="-10%"' in payload['input']
    assert 'pitch="-5%"' in payload['input']
    assert 'volume="-3dB"' in payload['input']
    assert payload['pronunciations'][0]['text'] == 'API'
    assert payload['options']['text_normalization'] is False


@pytest.mark.parametrize('config', [{'rate': '-51%'}, {'pitch': '101%'}, {'volume': '21dB'},
    {'mode': 'invalid'}, {'ssml': True}, {'rate': '"/><bad>'}])
def test_invalid_controls_rejected_before_network(tmp_path, config):
    with pytest.raises(ValueError):
        renderer.render_segment('hello', 'rob', tmp_path / 'test.wav', voice_config=config)


def test_ssml_opt_in_and_limits(monkeypatch, tmp_path):
    call = response(monkeypatch)
    text = '<speak>hello<break time="250ms"/><sub alias="world">earth</sub></speak>'
    renderer.render_segment(text, 'rob', tmp_path / 'test.wav', voice_config={'ssml': True})
    assert json.loads(call.call_args.args[0].data)['input'] == text
    with pytest.raises(ValueError, match='limit'):
        renderer.render_segment('a' * 2001, 'rob', tmp_path / 'long.wav')
    with pytest.raises(ValueError):
        renderer.delivery('<!DOCTYPE speak><speak>hello</speak>', {'ssml': True})


@pytest.mark.parametrize('code,unknown', [(401, False), (402, False), (403, False), (429, False), (408, True), (503, True)])
def test_errors_sanitized_without_retry(monkeypatch, tmp_path, code, unknown):
    call = Mock(side_effect=urllib.error.HTTPError('https://api.speechify.ai', code, 'secret-value', {}, None))
    monkeypatch.setattr(renderer.urllib.request, 'urlopen', call)
    with pytest.raises(renderer.SynthesisUnknown if unknown else renderer.SynthesisRejected) as exc:
        renderer.render_segment('hello', 'rob', tmp_path / 'test.wav')
    assert call.call_count == 1
    assert 'secret-value' not in str(exc.value)
    assert not (tmp_path / 'test.wav').exists()


@pytest.mark.parametrize('audio', [b'', b'not-wav', b'RIFF'])
def test_invalid_audio_stays_unknown(monkeypatch, tmp_path, audio):
    response(monkeypatch, audio)
    with pytest.raises(renderer.SynthesisUnknown):
        renderer.render_segment('hello', 'rob', tmp_path / 'test.wav')


def test_config_multispeaker_and_timings(monkeypatch, tmp_path):
    call = response(monkeypatch)
    out = tmp_path / 'episode.wav'
    renderer.render_config({'segments': [{'speaker': 'A', 'text': 'سلام'}, {'speaker': 'B', 'text': 'درود'}, {'text': ''}],
        'voices': {'A': 'taraneh', 'B': {'timbre': 'sohrab', 'speed': 1.1}},
        'language': 'Persian', 'gap_ms': 50, 'out': str(out)})
    assert call.call_count == 2
    assert [json.loads(c.args[0].data)['voice_id'] for c in call.call_args_list] == ['taraneh', 'sohrab']
    assert json.loads(call.call_args.args[0].data)['language'] == 'fa-IR'
    assert 'rate="+10%"' in json.loads(call.call_args.args[0].data)['input']
    assert json.loads(out.with_suffix('.timing.json').read_text()) == [.15, .15, 0]


def test_plain_file_without_httpx_sdk_or_site_packages(tmp_path):
    wrapper = tmp_path / 'wrapper.py'
    wrapper.write_text(
        "import sys,runpy,io,json,base64,wave,urllib.request\n"
        "class Block:\n"
        " def find_spec(self,fullname,*args):\n"
        "  if fullname.split('.')[0] in ('httpx','speechify','torch','numpy','soundfile'):\n"
        "   raise ImportError('blocked dependency')\n"
        "sys.meta_path.insert(0,Block())\n"
        "buf=io.BytesIO()\n"
        "with wave.open(buf,'wb') as w:\n"
        " w.setparams((1,2,24000,0,'NONE','not compressed')); w.writeframes(b'\\x01\\x00'*2400)\n"
        "raw=json.dumps({'audio_data':base64.b64encode(buf.getvalue()).decode()}).encode()\n"
        "urllib.request.urlopen=lambda *a,**k:io.BytesIO(raw)\n"
        "script=sys.argv.pop(1)\nrunpy.run_path(script,run_name='__main__')\n", encoding='utf-8')
    out = tmp_path / 'plain.wav'
    config = tmp_path / 'config.json'
    config.write_text(json.dumps({'segments': [{'speaker': 'solo', 'text': 'hello'}],
        'voices': {'solo': 'rob'}, 'out': str(out), 'gap_ms': 0}), encoding='utf-8')
    result = subprocess.run([sys.executable, '-S', str(wrapper), renderer.__file__, '--config', str(config)],
        capture_output=True, timeout=10, check=False)
    assert result.returncode == 0, result.stderr.decode()
    assert out.read_bytes().startswith(b'RIFF')


def test_content_dispatch_cache_identity_and_unknown(monkeypatch, tmp_path):
    from vozonda_api.podcast_content.config import load_settings
    from vozonda_api.podcast_content.errors import ProviderUnknown
    from vozonda_api.podcast_content.tts_registry import create_renderer, renderer_identity, select_provider

    settings = replace(load_settings(), tts_engine='speechify', tts_voice='taraneh', tts_http_model='test-model',
                       language='fa', speaker_voices={'B': 'sohrab'})
    provider, reason = select_provider(settings)
    assert provider is not None, reason
    adapter = create_renderer(provider, settings)
    call = response(monkeypatch)
    adapter.render_for_speaker('سلام', tmp_path / 'content.wav', 'B')
    assert json.loads(call.call_args.args[0].data)['voice_id'] == 'sohrab'
    old = renderer_identity(adapter)
    adapter.voice_config['rate'] = '-15%'
    assert renderer_identity(adapter) != old
    call.side_effect = TimeoutError()
    with pytest.raises(ProviderUnknown):
        adapter.render('سلام', tmp_path / 'unknown.wav')
    provider, reason = select_provider(replace(settings, disabled_tts_providers=('speechify',)))
    assert provider is None and 'disabled' in reason


def test_secret_scoped_short_lived_and_header_only(monkeypatch):
    call = Mock(side_effect=lambda *a, **k: io.BytesIO(json.dumps({
        'value': 'sfcs_test', 'expires_in_seconds': 60, 'other': 'not-returned'}).encode()))
    monkeypatch.setattr(dictation.urllib.request, 'urlopen', call)
    result = dictation.mint_client_secret('casual')
    req = call.call_args.args[0]
    assert json.loads(req.data) == {'scopes': ['audio:dictation'], 'expires_in_seconds': 60}
    assert req.get_header('Authorization') == 'Bearer fake-test-key'
    assert 'fake-test-key' not in result['url']
    assert 'formatting_style=casual' in result['url']
    assert 'configured-dictation-model' in result['url']
    assert set(result) == {'value', 'url', 'expires_in_seconds'}


class FakeSocket:
    def __init__(self, error=False):
        self.sent = []
        self.closed_input = asyncio.Event()
        self.error = error

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def send(self, message):
        self.sent.append(message)
        if isinstance(message, str) and json.loads(message)['type'] == 'input.close':
            self.closed_input.set()

    def __aiter__(self):
        return self.events()

    async def events(self):
        yield json.dumps({'type': 'dictation.started'})
        yield json.dumps({'type': 'future.event'})
        yield json.dumps({'type': 'dictation.partial', 'text': 'do not insert partial'})
        await self.closed_input.wait()
        yield json.dumps({'type': 'dictation.error', 'error': {'code': 'secret-value'}} if self.error else
                         {'type': 'dictation.done', 'text': 'Finished text.', 'transcript': 'wrong field'})


@pytest.mark.asyncio
async def test_dictation_pcm_binary_close_and_final_only(monkeypatch):
    import websockets.asyncio.client

    socket = FakeSocket()
    connect = Mock(return_value=socket)
    monkeypatch.setattr(websockets.asyncio.client, 'connect', connect)

    async def audio():
        yield b'\0\0' * 1600
        yield b'\1\0' * 1600

    assert await dictation.transcribe_pcm(audio()) == 'Finished text.'
    assert len(socket.sent) == 3 and isinstance(socket.sent[0], bytes)
    assert json.loads(socket.sent[-1]) == {'type': 'input.close'}
    assert connect.call_count == 1
    assert connect.call_args.kwargs['additional_headers'] == {'Authorization': 'Bearer fake-test-key'}


@pytest.mark.asyncio
async def test_dictation_error_and_capture_failure_do_not_retry(monkeypatch):
    import websockets.asyncio.client

    connect = Mock(return_value=FakeSocket(error=True))
    monkeypatch.setattr(websockets.asyncio.client, 'connect', connect)

    async def audio():
        yield b'\0\0'

    with pytest.raises(RuntimeError, match='no final text'):
        await dictation.transcribe_pcm(audio())
    assert connect.call_count == 1

    async def invalid_audio():
        yield b'odd'

    connect.return_value = FakeSocket()
    with pytest.raises(ValueError, match='even-length'):
        await dictation.transcribe_pcm(invalid_audio())


def test_dictation_route_auth_and_no_store(api_client, monkeypatch):
    from vozonda_api.routers import speech

    call = Mock(return_value={'value': 'sfcs_fake', 'url': 'wss://api.speechify.ai', 'expires_in_seconds': 60})
    monkeypatch.setattr(speech, 'speech_service', call)
    monkeypatch.setenv('VOZONDA_TOKEN', 'test-write-token')
    denied = api_client.post('/speech/speechify/dictation-session', json={})
    assert denied.status_code == 401
    call.assert_not_called()
    ok = api_client.post('/speech/speechify/dictation-session', json={'formatting_style': 'formal'},
                         headers={'Authorization': 'Bearer test-write-token'})
    assert ok.status_code == 200
    assert ok.headers['cache-control'] == 'no-store'
    assert ok.json()['value'] == 'sfcs_fake'
    assert 'fake-test-key' not in ok.text
    bad = api_client.post('/speech/speechify/dictation-session', json={'formatting_style': 'invented'},
                          headers={'Authorization': 'Bearer test-write-token'})
    assert bad.status_code == 422


def test_browser_uses_pcm_worklet_and_inserts_only_done():
    root = Path(__file__).resolve().parents[2] / 'web'
    code = (root / 'src/lib/dictation.ts').read_text(encoding='utf-8')
    worklet = (root / 'public/dictation-pcm.js').read_text(encoding='utf-8')
    assert "['speechify', session.value]" in code
    assert "event.type === 'dictation.done'" in code
    assert 'onText(text)' in code
    assert 'new MediaRecorder' not in code
    assert 'sampleRate: 16000' in code
    assert 'setInt16(at * 2, this.buffer[at], true)' in worklet
