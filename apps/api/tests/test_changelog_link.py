"""The Persian UI shows version numbers without navigating to external sites.

No file in apps/web references dev.html; scripts/gen-dev-page.py does not exist.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
WEB_SRC = ROOT / "apps" / "web" / "src"
APP_SVELTE = WEB_SRC / "App.svelte"
FAQ_SVELTE = WEB_SRC / "lib" / "components" / "FaqScreen.svelte"


def test_version_visible_without_outbound_changelog():
    for path, label in [(APP_SVELTE, 'v{meta.version}'), (FAQ_SVELTE, 'v{info.version}')]:
        src = path.read_text(encoding='utf-8')
        assert label in src
        assert 'vozonda.com/changelog' not in src
        assert not re.search(r'<a\b[^>]*>\s*' + re.escape(label), src)


def test_no_static_external_website_links():
    for path in WEB_SRC.rglob('*.svelte'):
        assert not re.search(r'''\bhref\s*=\s*['"](?:https?:)?//''', path.read_text(encoding='utf-8'), re.IGNORECASE), path


def test_no_dev_html_references_in_web():
    """No .svelte file in apps/web/src should reference dev.html."""
    for f in sorted(WEB_SRC.rglob("*.svelte")):
        src = f.read_text(encoding="utf-8")
        assert "dev.html" not in src, f"{f} still references dev.html"
    for f in sorted(WEB_SRC.rglob("*.ts")):
        src = f.read_text(encoding="utf-8")
        assert "dev.html" not in src, f"{f} still references dev.html"


def test_gen_dev_page_does_not_exist():
    gen = ROOT / "scripts" / "gen-dev-page.py"
    assert not gen.exists(), "scripts/gen-dev-page.py must not exist"
