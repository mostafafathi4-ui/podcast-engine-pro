#!/usr/bin/env python3
"""Render the پادکست سازیتو identity from the master microphone mark."""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[1]
BRAND = REPO_ROOT / "brand"
PUBLIC = REPO_ROOT / "apps" / "web" / "public"
NAME = "پادکست سازیتو"
TAGLINE = "از نوشته‌هایتان پادکست بسازید"
PAPER = "#faf6ef"
INK = "#1a1815"
GREEN = "#4a7300"
DARK_INK = "#ede8dd"
DARK_GREEN = "#84b832"
FONT = "Vazirmatn, 'Noto Sans Arabic', 'Segoe UI', Tahoma, sans-serif"


def _find_chrome() -> str:
    for cmd in ("google-chrome-stable", "google-chrome", "chromium", "/snap/bin/chromium"):
        p = shutil.which(cmd)
        if p:
            return p
    playwright = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "ms-playwright"
    installed = sorted(playwright.glob("chromium-*/chrome-win64/chrome.exe"), reverse=True)
    if installed:
        return str(installed[0])
    raise RuntimeError("No headless chrome/chromium found to render SVGs")


def render_html_to_png(body: str, width: int, height: int, chrome: str) -> Image.Image:
    html = f'''<!doctype html><html lang="fa"><meta charset="utf-8">
<style>
body {{ margin:0; position:absolute; top:0; left:0; width:{width}px; height:{height}px; display:grid; place-content:center;
        justify-items:center; background:{PAPER}; color:{INK}; font-family:{FONT}; }}
svg {{ display:block; width:100%; }}
p {{ margin:28px 0 0; font-size:38px; color:{GREEN}; }}
</style><body dir="rtl">{body}</body></html>'''
    with tempfile.TemporaryDirectory() as tmp:
        page = Path(tmp) / 'index.html'
        png = page.with_suffix('.png')
        page.write_text(html, encoding='utf-8')
        subprocess.run([
            chrome, '--headless', '--disable-gpu', '--disable-background-networking', '--no-first-run',
            '--hide-scrollbars', '--force-device-scale-factor=1', f'--window-size={max(800, width)},{height + 200}',
            f'--screenshot={png}', page.as_uri(),
        ], capture_output=True, check=True, timeout=60)
        with Image.open(png) as im:
            # Desktop Chromium reserves space for its toolbar even in some headless builds.
            return im.crop((0, 0, width, height)).convert('RGB')


def _svg(content: str, box: str) -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{box}" role="img" aria-label="{NAME}">\n'
            f'  <title>{NAME}</title>\n{content}\n</svg>\n')


def vectors() -> dict[str, str]:
    source = (BRAND / 'sazito-mark.svg').read_text(encoding='utf-8')
    mark = source.split('</title>\n', 1)[1].split('\n</svg>', 1)[0]
    mono = mark.replace(GREEN, 'currentColor').replace(INK, 'currentColor')
    switch = f'''  <style>
    :root {{ color: {GREEN}; }}
    @media (prefers-color-scheme: dark) {{ :root {{ color: {DARK_GREEN}; }} }}
  </style>'''
    result = {
        'sazito-mark-mono.svg': _svg(mono, '0 0 64 64'),
        'favicon.svg': _svg(f'{switch}\n{mono}', '0 0 64 64'),
    }
    for suffix, ink, green, bg in [('', INK, GREEN, PAPER), ('-dark', DARK_INK, DARK_GREEN, '#1f1d14')]:
        symbol = mark.replace(GREEN, green).replace(INK, ink)
        word = (f'  <text x="104" y="42" text-anchor="middle" direction="rtl" lang="fa" '
                f'font-family="{FONT}" font-size="28" font-weight="700" fill="{ink}">{NAME}</text>')
        result[f'sazito-mark{suffix}.svg'] = _svg(symbol, '0 0 64 64')
        result[f'sazito-icon{suffix}.svg'] = _svg(
            f'  <rect x="-8" y="-8" width="80" height="80" fill="{bg}"/>\n{symbol}', '-8 -8 80 80')
        result[f'sazito-lockup{suffix}.svg'] = _svg(
            f'{word}\n  <g transform="translate(212 0)">\n{symbol}\n  </g>', '0 -4 280 72')
        if not suffix:
            result['sazito-wordmark.svg'] = _svg(word, '0 0 208 64')
    return result


def generate_all(output_dir: Path = PUBLIC) -> None:
    chrome = _find_chrome()
    output_dir.mkdir(parents=True, exist_ok=True)
    assets = vectors()
    for name in ('sazito-mark.svg', 'sazito-mark-dark.svg', 'favicon.svg'):
        (output_dir / name).write_text(assets[name], encoding='utf-8', newline='\n')
    # Render once per layout. Smaller icons share the same antialiased edges and safe area.
    icon_svg = assets['sazito-icon.svg']
    icon = render_html_to_png(f'<div style="width:1024px">{icon_svg}</div>', 1024, 1024, chrome)
    for name, size in [('icon-192', 192), ('icon-512', 512), ('nostr-avatar', 1024),
                       ('apple-touch-icon', 180), ('icon-maskable-512', 512)]:
        scale = int(size * 0.92) if 'maskable' in name else size
        image = Image.new('RGB', (size, size), PAPER)
        pad = (size - scale) // 2
        image.paste(icon.resize((scale, scale), Image.Resampling.LANCZOS), (pad, pad))
        image.save(output_dir / f'{name}.png')
    lockup = assets['sazito-lockup.svg']
    body = f'<div style="width:800px">{lockup}</div><p>{TAGLINE}</p>'
    social = render_html_to_png(body, 1280, 640, chrome)
    social.save(output_dir / 'github-social.png')
    social.crop((40, 5, 1240, 635)).save(output_dir / 'og-default.png')


if __name__ == '__main__':
    for filename, svg in vectors().items():
        if filename not in ('sazito-mark.svg', 'favicon.svg'):
            (BRAND / filename).write_text(svg, encoding='utf-8', newline='\n')
    generate_all()
