"""Single voice /audio/speech renderer. Credentials are never in the job file."""

import argparse
import io
import json
import os
import urllib.request
import wave
from pathlib import Path


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def render_config(cfg: dict) -> None:
    target = Path(cfg['out'])
    url = os.environ['SPEECH_HTTP_BASE'] + '/audio/speech'
    headers = {'Content-Type': 'application/json'}
    if key := os.environ.get('SPEECH_HTTP_KEY'):
        headers['Authorization'] = 'Bearer ' + key
    body = {'model': os.environ['SPEECH_HTTP_SELECTED'], 'voice': os.environ['SPEECH_HTTP_VOICE'],
            'response_format': 'wav'}
    turns = [(s['text'].strip(), int(s.get('gap_ms', cfg.get('gap_ms', 200)))) for s in cfg['segments']]
    if not any(text for text, _ in turns) or any(not 0 <= gap <= 10000 for _, gap in turns):
        raise ValueError('Invalid speech segments')
    opener = urllib.request.build_opener(NoRedirect())
    timings = []
    rate = 0
    target.parent.mkdir(exist_ok=True, parents=True)
    temp = target.with_suffix('.part')
    try:
        with wave.open(str(temp), 'wb') as dest:
            for text, gap in turns:
                if not text:
                    timings.append(0.0)
                    continue
                data = json.dumps({**body, 'input': text}).encode()
                req = urllib.request.Request(url, data=data, headers=headers)
                with opener.open(req, timeout=60) as response:
                    audio = response.read(32 * 1024 * 1024)
                with wave.open(io.BytesIO(audio)) as src:
                    if src.getnchannels() != 1 or src.getsampwidth() != 2 or not src.getnframes():
                        raise ValueError('Expected 16-bit mono WAV')
                    if not rate:
                        rate = src.getframerate()
                        if not 8000 <= rate <= 192000:
                            raise ValueError('Unsupported rate')
                        dest.setparams((1, 2, rate, 0, 'NONE', 'not compressed'))
                    frames = src.readframes(src.getnframes())
                    if rate != src.getframerate() or len(frames) != 2 * src.getnframes():
                        raise ValueError('Inconsistent audio')
                frames += b'\0\0' * (rate * gap // 1000)
                dest.writeframes(frames)
                timings.append(len(frames) / (rate * 2))
        temp.replace(target)
        target.with_suffix('.timing.json').write_text(json.dumps(timings), encoding='utf-8')
    finally:
        temp.unlink(missing_ok=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--config', required=True)
    try:
        render_config(json.loads(Path(parser.parse_args().config).read_text(encoding='utf-8')))
    except Exception:
        parser.exit(1, 'Speech request failed; outcome UNKNOWN, do not retry automatically\n')
