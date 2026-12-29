"""Private source files and reversible cuts. Nothing here reads a network URL."""
import hashlib
import io
import json
import re
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf  # type: ignore[import-untyped]

from . import jobs
from .score import catalog, synth

RATE = 24000
MAX_BYTES = 32_000_000


def root() -> Path:
    return jobs.DB_PATH.parent / 'studio'


def library() -> dict[str, dict]:
    tracks = catalog()
    for path in root().glob('user-*/track.json'):
        try:
            entry = json.loads(path.read_text(encoding='utf8'))
            if entry['id'] == path.parent.name:
                tracks[entry['id']] = entry
        except (ValueError, OSError, KeyError, TypeError):
            continue
    return tracks


def analyse(audio: np.ndarray) -> dict:
    # 20 ms frames: estimate pulse from onset recurrence, not pitch.
    size = RATE // 50
    frames = audio[:len(audio) // size * size].reshape(-1, size)
    levels = np.sqrt(np.mean(frames ** 2, axis=1))
    if not np.isfinite(levels).all() or levels.max() < .0001:
        raise ValueError('در فایل صدای قابل استفاده پیدا نشد. فایل غیرساکت انتخاب کنید.')
    levels /= levels.max()
    onsets = np.maximum(0, np.diff(levels))
    bpm = None
    if len(levels) >= 250:
        onsets -= onsets.mean()
        corr = np.array([np.sum(onsets[i:] * onsets[:-i]) for i in range(17, 51)])
        if corr.max() > .18 * np.sum(onsets ** 2):
            # The double-period peak can win by a fraction after lossy encoding.
            period = 17 + int(corr.argmax())
            half = round(period / 2)
            if half >= 17 and corr[half - 17] >= .85 * corr.max():
                period = half
            bpm = round(3000 / period)
    active = np.flatnonzero(levels > .06)
    first, last = int(active[0]), int(active[-1]) + 1
    if last - first < 25:
        raise ValueError('بخش شنیدنی کمتر از نیم ثانیه است. فایل بلندتری انتخاب کنید.')
    # Split long sections at nearby minima; a short gap never creates an empty cut.
    cuts = []
    start = first
    span = round(50 * 16 * 60 / bpm) if bpm else 500
    while start < last:
        end = last
        if last - start > span + 100:
            lo = start + span - 35
            end = lo + int(levels[lo:lo + 70].argmin())
        if levels[start:end].max() > .06:
            cuts.append({'start': start / 50, 'end': end / 50, 'power': round(float(levels[start:end].mean()), 3)})
        start = end
    return {'duration': round(len(audio) / RATE, 3), 'bpm': bpm, 'cuts': cuts,
                'energy': min(5, 1 + int(levels.mean() * 7)),
                'peaks': [round(float(x.max()), 3) for x in np.array_split(levels, min(96, len(levels)))]}


def ingest(data: bytes, title: str) -> dict:
    if not 0 < len(data) <= MAX_BYTES:
        raise ValueError('فایل خالی است یا از ۳۲ مگابایت بزرگ‌تر است.')
    key = 'user-' + hashlib.sha256(data).hexdigest()[:32]
    folder = root() / key
    if folder.exists():
        return json.loads((folder / 'track.json').read_text(encoding='utf8'))
    try:
        with sf.SoundFile(io.BytesIO(data)) as source:
            if source.format not in {'WAV', 'WAVEX', 'FLAC', 'MP3', 'OGG'}:
                raise ValueError('قالب صدا پشتیبانی نمی‌شود. WAV، MP3، FLAC یا OGG انتخاب کنید.')
            rate = source.samplerate
            if not 8000 <= rate <= 96000 or source.channels > 2 or not rate <= source.frames <= 600 * rate:
                raise ValueError('صدای یک یا دو کاناله، ۸ تا ۹۶ کیلوهرتز و ۱ تا ۶۰۰ ثانیه انتخاب کنید.')
            blocks = []
            # libsndfile seeks between blocks, which loses the MP3 bit reservoir.
            # Decode that stream once, then slice the decoded frames in memory.
            if source.format == 'MP3':
                decoded = source.read(dtype='float32', always_2d=True)
                chunks = (decoded[i:i + rate] for i in range(0, len(decoded), rate))
            else:
                chunks = source.blocks(blocksize=rate, dtype='float32', always_2d=True)
            for block in chunks:
                mono = block.mean(axis=1)
                blocks.append(np.interp(np.arange(round(len(mono) * RATE / rate)) * rate / RATE,
                                        np.arange(len(mono)), mono).astype('float32'))
    except (RuntimeError, EOFError) as exc:
        raise ValueError('رمزگشایی صدا ناموفق بود. فایل سالم WAV، MP3، FLAC یا OGG انتخاب کنید.') from exc
    if not blocks or sum(map(len, blocks)) < RATE:
        raise ValueError('فایل ناقص یا کوتاه‌تر از یک ثانیه است.')
    audio = np.concatenate(blocks)
    info = analyse(audio)
    track = dict(id=key, title=title.strip()[:80] or 'موسیقی من', role='all', genre='شخصی',
                 mood='تحلیل محلی', origin='فایل من', **info)
    root().mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root()) as tmp:
        stage = Path(tmp) / 'pending'
        stage.mkdir()
        (stage / 'original').write_bytes(data)
        sf.write(str(stage / 'audio.wav'), audio, RATE)
        (stage / 'track.json').write_text(json.dumps(track), encoding='utf8')
        try:
            stage.rename(folder)
        except OSError:
            if not folder.exists():
                raise
    return json.loads((folder / 'track.json').read_text(encoding='utf8'))


def clip(key: str, start: float = 0, end: float = 0) -> np.ndarray:
    if re.fullmatch(r'user-[a-f0-9]{32}', key):
        path = root() / key / 'audio.wav'
        if not path.is_file():
            raise FileNotFoundError('فایل شخصی پیدا نشد. آن را دوباره وارد کنید.')
        audio, _ = sf.read(str(path), dtype='float32')
    elif key in catalog():
        audio = synth(key)
    else:
        raise ValueError('قطعه در کتابخانه نیست. دوباره انتخاب کنید.')
    stop = round(end * RATE) if end else len(audio)
    begin = round(start * RATE)
    if begin < 0 or stop > len(audio) + 24 or stop - begin < RATE // 5:
        raise ValueError('بازهٔ برش باید داخل قطعه و حداقل دو دهم ثانیه باشد.')
    return audio[begin:stop]
