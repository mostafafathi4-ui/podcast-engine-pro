"""Gate: no unused CSS selectors in Svelte components.

Runs ``svelte-check --output machine`` and fails on any
``css_unused_selector`` diagnostic (the old 52 warnings from the
compose UI the source tray replaced).

The fresh-worktree approach (git archive + npm ci) is used so the
test is independent of the workspace's read-only node_modules.
"""

import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from _web_gate import web_gate_lock


def _get_repo_root() -> Path:
    """Return the git repo root directory."""
    result = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"],
        capture_output=True,
        text=True,
        check=False,
    )
    return Path(result.stdout.strip())


def _node_env() -> dict[str, str]:
    """Give Node enough heap for svelte-check on a small machine."""
    options = os.environ.get("NODE_OPTIONS", "")
    return {**os.environ, "NODE_OPTIONS": f"{options} --max-old-space-size=1536".strip()}


def test_no_unused_css_selectors() -> None:
    """svelte-check must not report css_unused_selector warnings."""
    with tempfile.TemporaryDirectory() as tmpdir:
        clone_dir = Path(tmpdir) / "apps" / "web"
        clone_dir.mkdir(parents=True)

        # Use git archive to get a clean copy of the repo
        repo_root = _get_repo_root()
        archive_proc = subprocess.run(
            ["git", "archive", "HEAD"],
            capture_output=True,
            cwd=str(repo_root),
            check=False,
        )
        if archive_proc.returncode != 0:
            raise RuntimeError(
                f"git archive failed: {archive_proc.stderr.decode()}"
            )

        # Extract the archive. Windows tar cannot read an archive from a pipe
        # (it tries to open a tape device), so hand it a real file. The archive
        # holds the repo root, so it unpacks into tmpdir itself.
        archive_path = Path(tmpdir) / "repo.tar"
        archive_path.write_bytes(archive_proc.stdout)
        tar_proc = subprocess.run(
            ["tar", "-xf", str(archive_path), "-C", str(tmpdir)],
            capture_output=True,
            check=False,
        )
        if tar_proc.returncode != 0:
            raise RuntimeError(
                f"tar extraction failed: {tar_proc.stderr.decode()}"
            )

        # npm and npx are .cmd shims on Windows, which CreateProcess does not
        # run without a shell; resolve them to their full path first.
        npm = shutil.which("npm")
        npx = shutil.which("npx")
        if not npm or not npx:
            raise RuntimeError("npm and npx must be on PATH to run svelte-check")

        # One web gate at a time: three concurrent Node builds exhaust the RAM.
        with web_gate_lock():
            # Install deps (fresh install in the temp directory). Parallel
            # workers share one npm cache, so a lock clash is retried once.
            for attempt in range(2):
                install = subprocess.run(
                    [npm, "ci", "--no-audit", "--no-fund"],
                    cwd=str(clone_dir),
                    capture_output=True,
                    text=True,
                    check=False,
                )
                if install.returncode == 0:
                    break
                if attempt == 0:
                    time.sleep(3)
            else:
                raise RuntimeError(
                    f"npm ci failed: {install.stdout[-1000:]} {install.stderr[-1000:]}"
                )

            # Run svelte-check in machine-output mode
            result = subprocess.run(
                [npx, "svelte-check", "--output", "machine", "--threshold", "warning"],
                capture_output=True,
                text=True,
                cwd=str(clone_dir),
                check=False,
                env=_node_env(),
            )
        output = result.stdout + result.stderr
        # a crashed run prints no diagnostics, so check the run itself
        if result.returncode != 0 and "css_unused_selector" not in output:
            raise RuntimeError(f"svelte-check failed: {output[-2000:]}")

        # Clean up the clone directory
        shutil.rmtree(str(clone_dir))

        # Parse machine output for css_unused_selector diagnostics
        unused_lines: list[str] = []
        for line in output.splitlines():
            if "css_unused_selector" in line:
                unused_lines.append(line.strip())

        if unused_lines:
            sys.stderr.write(
                f"FAIL: {len(unused_lines)} css_unused_selector warnings remain\n"
            )
            for ul in unused_lines:
                sys.stderr.write(f"  {ul}\n")
            sys.exit(1)


def test_launch_status_css_present() -> None:
    """The .launch-status rule and @keyframes editorialFade must exist in App.svelte.

    This catches regressions where a CSS rule used in markup is accidentally
    removed during a cleanup pass.  Without the fix this test fails because the
    selector .launch-status and keyframes editorialFade are missing from the
    <style> block.
    """
    app_path = _get_repo_root() / "apps" / "web" / "src" / "App.svelte"
    content = app_path.read_text(encoding="utf-8")

    # The markup at line 1530 uses class="launch-status" — the CSS rule must exist.
    assert ".launch-status" in content, (
        "CSS selector .launch-status missing; markup at line 1530 uses it"
    )

    # The fade-in animation that gives the status element its visual behaviour.
    assert "@keyframes editorialFade" in content, (
        "@keyframes editorialFade missing; referenced by .launch-status animation"
    )


if __name__ == "__main__":
    test_no_unused_css_selectors()
