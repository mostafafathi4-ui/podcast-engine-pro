"""Tests for Vozonda brand assets.

Ensures:
- Every generated brand asset exists with the right pixel dimensions.
- favicon.svg contains the prefers-color-scheme dark switch.
- manifest.webmanifest lists the brand icons.
- gen_brand_assets generator is deterministic.
"""
from __future__ import annotations

import json
import runpy
import subprocess
from pathlib import Path

import pytest
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[3]
PUBLIC = REPO_ROOT / "apps" / "web" / "public"


EXPECTED_SIZES: dict[str, tuple[int, int]] = {
    "icon-192.png": (192, 192),
    "icon-512.png": (512, 512),
    "icon-maskable-512.png": (512, 512),
    "apple-touch-icon.png": (180, 180),
    "og-default.png": (1200, 630),
    "github-social.png": (1280, 640),
    "nostr-avatar.png": (1024, 1024),
}


def test_brand_assets_exist_with_correct_dimensions():
    for name, expected in EXPECTED_SIZES.items():
        path = PUBLIC / name
        assert path.exists(), f"Missing brand asset: {name}"
        with Image.open(path) as im:
            assert im.size == expected, f"{name} size is {im.size}, expected {expected}"


def test_favicon_svg_dark_switch():
    fav = PUBLIC / "favicon.svg"
    assert fav.exists(), "Missing favicon.svg"
    content = fav.read_text(encoding="utf-8")
    assert "prefers-color-scheme: dark" in content, "favicon.svg must contain prefers-color-scheme: dark"
    assert "Vozonda" in content


def test_manifest_names_brand_icons():
    manifest_file = PUBLIC / "manifest.webmanifest"
    assert manifest_file.exists(), "Missing manifest.webmanifest"
    data = json.loads(manifest_file.read_text(encoding="utf-8"))
    assert data.get("name") == "وزوندا · ساخت پادکست"
    assert data.get("lang") == "fa" and data.get("dir") == "rtl"
    icons = data.get("icons", [])
    icon_srcs = {i.get("src") for i in icons}
    assert "/icon-192.png" in icon_srcs, "Missing /icon-192.png in manifest"
    assert "/icon-512.png" in icon_srcs, "Missing /icon-512.png in manifest"
    assert any("maskable" in i.get("purpose", "") for i in icons), "Missing maskable icon in manifest"


def _chrome_cannot_start(chrome: str) -> str | None:
    """Why headless Chrome cannot run here, or None. The generator renders with it; where it
    cannot start at all (no Chrome, or a sandbox without AF_UNIX sockets such as the agent
    fleet's gate) the determinism check cannot run. A generator that fails while Chrome works
    still fails the test."""
    try:
        probe = subprocess.run([chrome, "--headless", "--disable-gpu", "--disable-background-networking",
                                "--no-first-run", "--dump-dom", "about:blank"],
                               capture_output=True, text=True, timeout=60, check=False)
    except (OSError, subprocess.TimeoutExpired) as e:
        return f"headless Chrome does not start: {e}"
    if probe.returncode != 0:
        lines = [line for line in probe.stderr.splitlines() if "FATAL" in line] or probe.stderr.splitlines()
        return f"headless Chrome does not start here: {(lines[-1] if lines else 'exit ' + str(probe.returncode))[:200]}"
    return None


def test_generator_deterministic(tmp_path):
    generator = runpy.run_path(str(REPO_ROOT / "scripts" / "gen_brand_assets.py"))
    try:
        chrome = generator["_find_chrome"]()
    except RuntimeError as exc:
        pytest.skip(str(exc))
    why = _chrome_cannot_start(chrome)
    if why:
        pytest.skip(why)
    first, second = tmp_path / "first", tmp_path / "second"
    generator["generate_all"](first)
    generator["generate_all"](second)
    for name, expected in EXPECTED_SIZES.items():
        with Image.open(first / name) as a, Image.open(second / name) as b:
            assert a.size == b.size == expected, name
            assert a.convert("RGB").getcolors(maxcolors=1) is None, f"Blank image: {name}"
            assert a.convert("RGBA").tobytes() == b.convert("RGBA").tobytes(), name
