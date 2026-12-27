"""PDF subprocess failures stay actionable and always clean temporary input."""

import subprocess
from pathlib import Path

import pytest

from vozonda_api import fetcher


@pytest.mark.parametrize(("error", "message"), [
    (FileNotFoundError("missing executable"), "requires pdftotext"),
    (subprocess.TimeoutExpired("pdftotext", 15), "timed out"),
    (PermissionError("not executable"), "could not run pdftotext"),
])
def test_pdf_launch_failure_cleans_input(monkeypatch, error, message):
    inputs = []

    def run(argv, **kwargs):
        path = Path(argv[2])
        assert path.read_bytes() == b"PDF input"
        assert kwargs["timeout"] == 15.0
        assert kwargs["check"] is False
        inputs.append(path)
        raise error

    monkeypatch.setattr(fetcher.subprocess, "run", run)
    with pytest.raises(fetcher.FetchError, match=message) as caught:
        fetcher._extract_pdf_text(b"PDF input")
    assert caught.value.__cause__ is error
    assert inputs and not inputs[0].exists()


@pytest.mark.parametrize(("returncode", "stdout"), [(1, "invalid PDF"), (0, "  ")])
def test_invalid_or_empty_pdf_result_is_rejected(monkeypatch, returncode, stdout):
    inputs = []

    def run(argv, **kwargs):
        inputs.append(Path(argv[2]))
        return subprocess.CompletedProcess(argv, returncode, stdout, "invalid input")

    monkeypatch.setattr(fetcher.subprocess, "run", run)
    with pytest.raises(fetcher.FetchError, match="empty or scanned"):
        fetcher._extract_pdf_text(b"not a valid pdf content")
    assert not inputs[0].exists()


def test_pdf_success_cleans_input(monkeypatch):
    inputs = []

    def run(argv, **kwargs):
        inputs.append(Path(argv[2]))
        return subprocess.CompletedProcess(argv, 0, "  extracted text\n", "")

    monkeypatch.setattr(fetcher.subprocess, "run", run)
    assert fetcher._extract_pdf_text(b"PDF input") == "extracted text"
    assert not inputs[0].exists()
