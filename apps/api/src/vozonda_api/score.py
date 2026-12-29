"""Original instrumental miniatures. One identity, seven different arrangements."""
from typing import Any

import numpy as np

ROLES = {'intro': 'آغاز', 'bed': 'زمینه', 'break': 'میان‌پرده', 'transition': 'گذار',
         'chapter': 'فصل', 'accent': 'تأکید', 'outro': 'پایان'}
BEATS = dict(zip(ROLES, (16, 48, 12, 4, 8, 2, 16), strict=True))
# Persian name, texture, mood, tempo, energy, tonic, bass contour, 16th-note pulse
THEMES = {
    'estuary': ('مصب', 'افروهاوس', 'گرم', 119, 4, 45, (0, 5, 2, 7), (0, 3, 6, 10, 13)),
    'delta': ('دلتا', 'افروهاوس', 'روشن', 123, 5, 41, (0, 7, 5, 2), (0, 4, 7, 9, 12, 15)),
    'prism': ('منشور', 'گاراژ شکسته', 'پرشتاب', 132, 5, 43, (0, -2, 5, 3), (0, 3, 7, 10, 14)),
    'switch': ('تغییر مسیر', 'گاراژ شکسته', 'کنجکاو', 128, 4, 46, (0, 3, -2, 5), (0, 6, 9, 11, 14)),
    'glass': ('شیشهٔ مات', 'مینیمال', 'متمرکز', 97, 2, 48, (0, 7, 3, 5), (0, 6, 12)),
    'mist': ('مه نقره‌ای', 'امبینت', 'آرام', 68, 1, 40, (0, 5, 7, 3), (0, 10)),
    'coast': ('کرانه', 'امبینت', 'روشن', 76, 1, 42, (0, 2, 7, 5), (0, 7, 14)),
    'orbit': ('مدار', 'الکترونیک', 'دقیق', 112, 3, 47, (0, 3, 5, -2), (0, 4, 10, 12)),
    'silk': ('تار و پود', 'نئوسول', 'گرم', 88, 2, 44, (0, 5, -2, 3), (0, 5, 8, 14)),
    'ember': ('اخگر', 'سینمایی', 'پرتعلیق', 84, 3, 38, (0, -2, 3, 7), (0, 3, 8, 11)),
    'rain': ('باران ریز', 'پیانوی بافت‌دار', 'صمیمی', 79, 2, 49, (0, -5, 2, 7), (0, 6, 9, 14)),
    'trail': ('رد نور', 'ضربی ارگانیک', 'امیدوار', 106, 3, 43, (0, 2, 5, 7), (0, 3, 7, 12)),
    'harbor': ('بندرگاه', 'چیل‌هاوس', 'گرم', 102, 3, 47, (0, 4, 7, 5), (0, 5, 7, 10, 14)),
    'dune': ('تپهٔ شنی', 'هاوس کلاسیک', 'پرانرژی', 126, 5, 40, (0, 7, 3, 2), (0, 3, 6, 10)),
    'neon': ('نئون', 'تکنو', 'دقیق', 134, 5, 44, (0, 5, -2, 4), (0, 2, 6, 9, 14)),
    'vault': ('گاوصندوق', 'لو-فی', 'خونسرد', 87, 2, 45, (0, 3, 7, -2), (0, 4, 7, 11, 13)),
    'paper': ('کاغذ بافت‌دار', 'تریپ‌هاپ', 'متمرکز', 92, 2, 43, (0, 5, 3, 7), (0, 3, 8, 10, 14)),
    'lagoon': ('آبگیر', 'داون‌تمپو', 'آرام', 72, 1, 50, (0, 7, 5, 3), (0, 6, 12, 15)),
    'copper': ('مس', 'فانک', 'گرم', 110, 4, 39, (0, 5, 3, 2), (0, 2, 5, 9, 13)),
    'lantern': ('پروژکتور', 'سینث‌ویو', 'امیدوار', 118, 4, 48, (0, 3, 7, 10), (0, 4, 7, 11, 14)),
    'ridge': ('ستیغ', 'پست‌راک', 'پرتعلیق', 96, 3, 37, (0, 7, 10, 5), (0, 5, 10, 15)),
    'velvet': ('مخمل', 'سول تاریک', 'رمانتیک', 82, 2, 46, (0, 3, -5, 2), (0, 4, 9, 12)),
    'metro': ('مترو', 'الکترو فانک', 'پرشتاب', 124, 4, 49, (0, 5, 7, -2), (0, 3, 7, 10, 14)),
    'orchard': ('باغ میوه', 'فولک مدرن', 'صمیمی', 98, 2, 41, (0, 4, 7, 5), (0, 5, 7, 12)),
    'slate': ('سنگ لوح', 'مینیمال تیره', 'متمرکز', 90, 2, 45, (0, 7, -2, 3), (0, 6, 10)),
    'flare': ('شعله', 'دراوم‌بیس', 'پرتش', 140, 5, 42, (0, 3, 5, 7), (0, 4, 6, 10, 14)),
    'mirage': ('سراب', 'امبینت الکترونیک', 'رویایی', 64, 1, 51, (0, 7, 3, 10), (0, 8, 16)),
    'quartz': ('کوارتز', 'هاوس عمیق', 'گرم', 121, 4, 43, (0, 5, 2, 7), (0, 4, 7, 9, 13)),
    'dawn': ('سحرگاه', 'پیانوی مدرن', 'آرام', 74, 1, 46, (0, 4, 5, 7), (0, 7, 12, 15)),
    'bazaar': ('بازار', 'ضربی مدرن', 'شاد', 114, 4, 40, (0, 3, 5, 7), (0, 2, 6, 10, 12)),
}


def catalog() -> dict[str, dict[str, Any]]:
    tracks = {}
    for theme, (name, genre, mood, bpm, energy, *_) in THEMES.items():
        for role, label in ROLES.items():
            key = f'{theme}-{role}'
            tracks[key] = {'id': key, 'title': f'{name} · {label}', 'role': role, 'genre': genre, 'mood': mood,
                               'bpm': bpm, 'energy': max(1, energy - int(role == 'bed')), 'origin': 'اختصاصی ۲۰۲۶',
                               'duration': round(60 * BEATS[role] / bpm, 3)}
    return tracks


def synth(key: str, rate: int = 24000) -> np.ndarray:
    theme, role = key.split('-')
    _, _, _, bpm, energy, root, progression, pattern = THEMES[theme]
    colour = list(THEMES).index(theme)
    part = list(ROLES).index(role)
    beat = 60 / bpm
    rng = np.random.default_rng(1500 + 20 * colour + part)
    bus = np.zeros(round(rate * beat * BEATS[role]))

    def note(at: float, length: float, midi: int, gain: float, kind: str) -> None:
        pos = round(at * beat * rate)
        target = bus[pos:pos + round(length * beat * rate)]
        if not target.size:
            return
        t = np.arange(target.size) / rate
        u = t / (beat * length)
        p = 2 * np.pi * 440 * 2 ** ((midi - 69) / 12) * t
        if kind == 'pad':
            wave = (np.sin(p) + .65 * np.sin(1.003 * p) + .18 * np.sin(p * 2)) * np.sin(np.pi * u) ** 2
        elif kind == 'kick':
            wave = np.sin(2 * np.pi * (51 * t - 2.2 * np.exp(-34 * t))) * np.exp(-18 * t)
        elif kind == 'brush':
            wave = np.diff(rng.standard_normal(len(t) + 1)) * np.exp(-7 * u)
        else:
            index = .18 + (colour % 5) * .21 if kind == 'keys' else .12
            wave = np.sin(p + index * np.sin(p * (2 + colour % 3)) * np.exp(-10 * t)) * np.exp(-4 * u)
        target += gain * wave * np.minimum(1, t * 300) * np.minimum(1, (len(t) / rate - t) * 45)

    quiet = role == 'bed'
    for bar in range((BEATS[role] + 3) // 4):
        start = bar * 4
        degree = progression[(bar + part) % 4]
        bass = root + (0 if role == 'outro' and bar == 3 else degree)
        chord = (0, 3 if degree in (0, 2, 7) else 4, 7, 14 if colour % 2 else 10)
        for interval in chord:
            note(start, 4.5, bass + 12 + interval, .058, 'pad')
        note(start, 3.7, bass - 12, .22, 'bass')
        for j, step in enumerate(pattern):
            at = start + step / 4 + (.055 if step % 2 and colour % 6 in (2, 3) else 0)
            if not quiet or j == 1:
                pitch = bass + 12 + chord[(j + part + bar + colour) % 4] + 12 * int(j % 3 == 1)
                note(at, 1.35 + colour % 3 * .32, pitch, .055 if quiet else .18 / (1 + .2 * j), 'keys')
            if energy >= 3:
                note(at, .19, 0, .009 if quiet else .025, 'brush')
        if energy >= 3 and role not in ('accent', 'outro'):
            for kick in ((0, 2.5) if colour % 6 in (2, 3) else (0, 1, 2, 3) if energy > 3 else (0, 2)):
                note(start + kick, .45, 0, .085 if quiet else .23, 'kick')
        if role in ('chapter', 'transition', 'break'):
            note(start + 1.5, 2, bass + 31, .115, 'keys')
    delay = round(.75 * beat * rate)
    bus[delay:] += .19 * bus[:-delay]
    fade = min(len(bus) // 3, round(rate * (.85 if role == 'outro' else .18)))
    bus[-fade:] *= np.linspace(1, 0, fade)
    return (.76 * bus / max(.01, np.max(np.abs(bus)))).astype('float32')
