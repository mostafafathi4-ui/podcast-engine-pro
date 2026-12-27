"""Compare installed local renderers against one UTF-8 script without changing settings."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import time
from dataclasses import asdict, replace
from pathlib import Path
from typing import Any

from .audio import qa_wav
from .config import ContentSettings, load_settings
from .tts_registry import create_renderer, select_provider

LOCAL_ENGINES = ("piper", "kokoro")


def _probe(engine: str, settings: ContentSettings, text: str, dest: Path) -> dict[str, Any]:
    config = replace(settings, tts_engine=engine, tts_state="local", dry_run_voice=False)
    if engine == "kokoro":
        if os.getenv("KOKORO_URL") or os.getenv("VOZONDA_KOKORO_URL"):
            return {"status": "blocked", "reason": "HTTP rendering is disabled for comparisons"}
        if not Path(os.getenv("KOKORO_VOICES", "")).is_file():
            return {"status": "blocked", "reason": "local voice pack missing"}
    if engine == "piper":
        sidecar = Path(config.piper_model + ".json")
        if sidecar.is_file():
            voice_lang = json.loads(sidecar.read_text(encoding="utf-8")).get("language", {}).get("code")
            if voice_lang and voice_lang[:2].lower() != config.language[:2].lower():
                return {"status": "blocked", "reason": "Piper model language mismatch"}
    provider, reason = select_provider(config)
    if provider is None or provider.location != "local" or provider.provider_id != engine:
        return {"status": "blocked", "reason": reason or "local provider required"}
    renderer = create_renderer(provider, config)
    if renderer.state != "local" or not renderer.available():
        return {"status": "blocked", "reason": "local renderer unavailable"}
    path = dest / f"{engine}.wav"
    start = time.perf_counter()
    renderer.render(text, path)
    elapsed = time.perf_counter() - start
    qa = qa_wav(path)
    return {
        "status": "passed" if qa.ok else "failed",
        "wav": path.name if path.is_file() else None,
        "elapsed_s": round(elapsed, 4),
        "real_time_factor": round(elapsed / qa.duration_s, 4) if qa.duration_s else None,
        "qa": asdict(qa),
    }


def compare(text: str, engines: list[str], settings: ContentSettings, dest: Path) -> dict[str, Any]:
    if not text.strip() or not engines or len(set(engines)) != len(engines):
        raise ValueError("provide non-empty text and distinct engines")
    if any(engine not in LOCAL_ENGINES for engine in engines):
        raise ValueError("only local file-based engines are allowed")
    dest.mkdir(parents=True, exist_ok=False)
    results: dict[str, dict[str, Any]] = {}
    report = {
        "script_sha256": hashlib.sha256(text.encode()).hexdigest(),
        "language": settings.language,
        "results": results,
    }
    for engine in engines:
        try:
            results[engine] = _probe(engine, settings, text, dest)
        except Exception as exc:
            # Do not write subprocess output, private paths or provider credentials.
            results[engine] = {"status": "failed", "error_type": type(exc).__name__}
        pending = dest / "report.tmp"
        pending.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        pending.replace(dest / "report.json")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("script", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--language", required=True)
    parser.add_argument("--engines", nargs="+", choices=LOCAL_ENGINES, default=list(LOCAL_ENGINES))
    args = parser.parse_args()
    try:
        settings = replace(load_settings(), language=args.language)
        report = compare(args.script.read_text(encoding="utf-8-sig"), args.engines, settings, args.destination)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    for engine, result in report["results"].items():
        print(f"{engine}: {result['status']}")
    return int(any(r["status"] != "passed" for r in report["results"].values()))


if __name__ == "__main__":
    raise SystemExit(main())
