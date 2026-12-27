"""Build a listening matrix from local English baselines and procedural music."""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
from dataclasses import asdict
from pathlib import Path
from typing import Any

from ..voices import SPEAKER_TABLES
from .audio import qa_wav


def matrix(folder: Path) -> dict[str, Any]:
    import soundfile as sf  # type: ignore[import-untyped,import-not-found]

    from ..music import JINGLE_PALETTES, mix_music_beds

    voices = json.loads((folder / "voices.json").read_text(encoding="utf-8-sig"))
    prompt = (folder / "script.txt").read_text(encoding="utf-8-sig").strip()
    if not prompt or not isinstance(voices, list) or not voices:
        raise ValueError("English samples and common script required")
    files: set[str] = set()
    for row in voices:
        name = row["file"]
        if (not re.fullmatch(r"voice-[1-9]\d*\.wav", name) or name in files
                or not re.fullmatch(r"en(?:-[A-Za-z]+)?", row["language"]) or not row["name"]
                or (folder / name).resolve().parent != folder.resolve()):
            raise ValueError("invalid voice manifest")
        files.add(name)

    dest = folder / "mixes"
    dest.mkdir(exist_ok=False)
    catalog = [{"engine": engine, "voice": v["id"], "language": v["native"], "status": "not rendered"}
               for engine, entries in SPEAKER_TABLES.items() for v in entries
               if v.get("native", "").startswith("English")]
    results: list[dict[str, Any]] = []
    page = ['<!doctype html><html lang="en"><head><meta charset="utf-8"><title>English voice probes</title></head><body>',
            '<main role="main" aria-label="English listening samples"><h1>English listening samples</h1>', f'<p>{html.escape(prompt)}</p>']
    for row in voices:
        source = folder / row["file"]
        qa = qa_wav(source)
        page.append(f'<h2>{html.escape(row["name"])} ({row["language"]})</h2>')
        samples = [{"effect": "dry", "file": source.name, "qa": asdict(qa)}]
        if qa.ok:
            speech, rate = sf.read(source, dtype="float32")
            for palette in JINGLE_PALETTES:
                mixed = mix_music_beds(speech, sr=rate, jingle_palette=palette)
                path = dest / f"{source.stem}-{palette}.wav"
                sf.write(path, mixed, rate, subtype="PCM_16")
                samples.append({"effect": palette, "file": path.relative_to(folder).as_posix(),
                                "qa": asdict(qa_wav(path))})
        for sample in samples:
            label = html.escape(str(sample["effect"]))
            page.append(f'<p>{label} <audio controls preload="none" aria-label="{label}" src="{sample["file"]}"></audio></p>')
        results.append({**row, "samples": samples})
    report = {"script_sha256": hashlib.sha256(prompt.encode()).hexdigest(), "baselines": results,
              "curated_english_voices": catalog,
              "signal_checks_passed": all(s["qa"]["ok"] for r in results for s in r["samples"])}
    (folder / "matrix.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    (folder / "index.html").write_text("\n".join(page) + "</main></body></html>", encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    report = matrix(args.folder)
    print("baselines:", len(report["baselines"]), "catalog:", len(report["curated_english_voices"]))
    print("samples:", sum(len(row["samples"]) for row in report["baselines"]),
          "signal checks:", report["signal_checks_passed"])
    return int(not report["signal_checks_passed"])


if __name__ == "__main__":
    raise SystemExit(main())
