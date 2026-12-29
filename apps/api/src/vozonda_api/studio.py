"""Render an episode score against the actual speech clock, without moving it."""
import tempfile
from pathlib import Path
from typing import Literal

import numpy as np
import soundfile as sf  # type: ignore[import-untyped]
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .music_library import RATE, clip, library
from .score import ROLES, THEMES


class Cue(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    track: str = 'auto'
    start: float = Field(default=0, ge=0, le=600)
    end: float = Field(default=0, ge=0, le=600)
    length: float = Field(default=0, ge=0, le=600)
    at: float | None = Field(default=None, ge=0, le=86400)
    gain: float = Field(default=-6, ge=-36, le=0)
    fade: float = Field(default=.4, ge=.01, le=10)


class Plan(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    mode: Literal['auto', 'custom', 'off', 'legacy'] = 'auto'
    theme: str = 'auto'
    duck: float = Field(default=-15, ge=-30, le=0)
    cues: dict[str, Cue] = Field(default_factory=dict, max_length=7)


def validate_plan(value: dict) -> dict:
    try:
        plan = Plan.model_validate(value)
    except ValidationError as exc:
        raise ValueError('مقادیر استودیو معتبر نیست. زمان، محوشدن و سطح صدا را بررسی کنید.') from exc
    if plan.theme not in {*THEMES, 'auto'} or set(plan.cues) - ROLES.keys():
        raise ValueError('تم یا نقش ناشناخته است. دوباره از کتابخانه انتخاب کنید.')
    tracks = library()
    for role, cue in plan.cues.items():
        if cue.track == 'off':
            continue
        if cue.track == 'auto':
            if cue.start or cue.end:
                raise ValueError('ابتدا برای برش، قطعهٔ مشخص انتخاب کنید.')
            continue
        info = tracks.get(cue.track)
        if not info:
            raise ValueError(f'قطعهٔ {ROLES[role]} در کتابخانه پیدا نشد. دوباره انتخاب کنید.')
        if cue.end > info['duration'] or (cue.end or info['duration']) - cue.start < .19999:
            raise ValueError(f'برش {ROLES[role]} باید داخل قطعه و حداقل دو دهم ثانیه باشد.')
    return plan.model_dump(exclude_unset=True)


def envelope(speech: np.ndarray, sr: int, db: float) -> np.ndarray:
    # 20 ms blocks, 80 ms look-ahead and a slow release across breaths.
    step = max(1, sr // 50)
    blocks = np.pad(speech, (0, -len(speech) % step)).reshape(-1, step)
    rms = np.sqrt(np.mean(blocks ** 2, axis=1))
    active = rms > max(.0005, float(np.percentile(rms, 90)) * .09)
    hold = np.convolve(active, np.ones(14), 'full')[4:4 + len(active)] > 0
    level = 0.
    result = np.empty(len(active), dtype='float32')
    for i, on in enumerate(hold):
        level += (float(on) - level) * (.55 if on else .055)
        result[i] = 10 ** (db * level / 20)
    return result


def fit(audio: np.ndarray, size: int, sr: int, fade: float) -> np.ndarray:
    if size <= len(audio):
        result = audio[:size].copy()
    else:
        overlap = min(len(audio) // 4, round(.12 * sr))
        ramp = np.linspace(0, 1, overlap, dtype='float32')
        result = np.empty(size, dtype='float32')
        result[:len(audio)] = audio
        pos = len(audio)
        while pos < size:
            result[pos - overlap:pos] *= 1 - ramp
            result[pos - overlap:pos] += audio[:overlap] * ramp
            count = min(size - pos, len(audio) - overlap)
            result[pos:pos + count] = audio[overlap:overlap + count]
            pos += count
    n = min(size // 2, round(fade * sr))
    if n:
        ramp = np.linspace(0, 1, n, dtype='float32')
        result[:n] *= ramp
        result[-n:] *= ramp[::-1]
    return result


def boundaries(job: dict, durations: list | None, seconds: float) -> tuple[list[float], list[float]]:
    lines = job.get('script') or []
    weights = [max(1, len(line['text'].split())) for line in lines]
    if not durations or any(not isinstance(x, (float, int)) or not np.isfinite(x) or x <= 0 for x in durations):
        durations = weights
    if not durations:
        return [], []
    starts = np.cumsum([0, *durations[:-1]]) * seconds / sum(durations)
    words = np.cumsum(weights)
    chapters = []
    for chapter in job.get('chapters') or []:
        offset = chapter.get('word_offset') or 0
        if offset and len(weights) == len(starts):
            idx = int(np.searchsorted(words, offset, side='right'))
            if 0 < idx < len(starts):
                chapters.append(float(starts[idx]))
    return starts[1:].tolist(), chapters


def mix(path: Path, plan: Plan, job: dict, durations: list | None, speed: float = 1) -> dict:
    data, sr = sf.read(str(path), dtype='float32', always_2d=True)
    total = len(data) / sr
    speech = data.mean(axis=1)
    level = envelope(speech, sr, plan.duck)
    speech_rms = max(.01, float(np.sqrt(np.mean(speech ** 2))))
    turns, chapters = boundaries(job, durations, total)
    theme = plan.theme
    if theme == 'auto':
        theme = {'analytical': 'glass', 'story': 'ember', 'entertaining': 'prism', 'concise': 'orbit',
                 'news': 'switch', 'educational': 'rain'}.get(job.get('style') or '', 'estuary')
    tracks = library()
    default = dict(intro=8., bed=total, outro=9., chapter=3., transition=2., accent=1., **{'break': 5.})
    events: list[dict] = []
    missed = []
    for role in ('intro', 'outro', 'chapter', 'break', 'transition', 'accent', 'bed'):
        cue = plan.cues.get(role, Cue())
        if cue.track == 'off' or (role not in plan.cues and plan.mode == 'custom'):
            continue
        if role not in plan.cues and role in ('accent', 'break', 'bed'):
            continue
        if role not in plan.cues and role == 'transition' and total < 90:
            continue
        wanted = cue.length * speed or default[role]
        if role in ('intro', 'outro') and not cue.length:
            wanted = min(wanted, total * .46)
        if cue.at is not None:
            times = [cue.at * speed]
        elif role == 'outro':
            times = [max(0., total - wanted)]
        elif role in ('intro', 'bed'):
            times = [0.]
        elif role == 'chapter':
            times = chapters
        else:
            ideal = total * {'transition': .33, 'break': .5, 'accent': .71}[role]
            times = sorted(turns, key=lambda x: abs(x - ideal))
        placed: list[tuple[float, float]] = []
        for when in times:
            if when >= total - .1:
                continue
            if role not in ('intro', 'outro', 'bed') and cue.at is None:
                if any(a - 2 < when + wanted and when < b + 2 for a, b in placed):
                    continue
                if any(e['from'] - 2 < when + wanted and when < e['until'] + 2 for e in events):
                    continue
            placed.append((when, min(total, when + wanted)))
            if role != 'chapter' or len(placed) == 32:
                break
        if not placed:
            if role in plan.cues:
                missed.append(ROLES[role])
            continue
        key = f'{theme}-{role}' if cue.track == 'auto' else cue.track
        info = tracks.get(key)
        if not info:
            raise FileNotFoundError(key)
        start, end = cue.start, cue.end
        if info.get('cuts') and not start and not end:
            cuts = sorted(info['cuts'], key=lambda x: x['power'])
            cut = cuts[0 if role == 'bed' else -1]
            start, end = cut['start'], cut['end']
        music = clip(key, start, end)
        if sr != RATE:
            music = np.interp(np.linspace(0, len(music) - 1, round(len(music) * sr / RATE)),
                              np.arange(len(music)), music).astype('float32')
        volume = speech_rms * 10 ** (cue.gain / 20) / max(.001, float(np.sqrt(np.mean(music ** 2))))
        for when, until in placed:
            left, right = round(when * sr), round(until * sr)
            if right <= left:
                continue
            bed = fit(music, right - left, sr, cue.fade * speed)
            for i in range(0, len(bed), sr):
                chunk = bed[i:i + sr]
                chunk *= volume * np.interp((left + i + np.arange(len(chunk))) / (sr // 50), np.arange(len(level)), level)
            data[left:right] += bed[:, None]
            events.append({'role': role, 'track': key, 'title': info['title'], 'from': when, 'until': until,
                           'start': start, 'end': end or info['duration']})
    if events:
        data /= max(1., float(np.max(np.abs(data))) / .9)
        with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
            target = Path(tmp) / 'mix.wav'
            sf.write(str(target), data, sr, subtype='PCM_24')
            target.replace(path)
    for event in events:
        event['from'] = round(event['from'] / speed, 2)
        event['until'] = round(event['until'] / speed, 2)
    return {'music_status': 'studio' if events else 'off', 'music_bed': bool(events),
                'cues': sorted(events, key=lambda e: e['from']), 'skipped': missed}
