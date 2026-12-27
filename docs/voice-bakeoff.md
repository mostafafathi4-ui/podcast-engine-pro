# Comparing installed voices offline

From `apps/api`, give the command a UTF-8 plain-text script and a fresh output directory:

```sh
uv run --offline --no-sync --extra tts python -m vozonda_api.podcast_content.voice_bakeoff tests/fixtures/voice_bakeoff_fa.txt ../../output/integration/bakeoff-fa-01 --language fa --engines piper
```

The default compares Piper and Kokoro. Use `--engines piper` for a single local probe. The command uses the existing voice settings and registry. It does not change the active engine. Piper needs an installed binary and a matching model. Kokoro needs a supported language, the installed ONNX package and files at `KOKORO_ONNX` and `KOKORO_VOICES`. A configured HTTP endpoint blocks that engine. Kokoro does not support Persian.

The script fingerprint, per-engine result, elapsed seconds, real-time factor (render seconds divided by audio seconds), signal QA and WAV names are written to `report.json` after each engine. A nonzero exit means at least one engine failed or was blocked, or the invocation was invalid. An existing destination is never overwritten. Passing signal checks does not rate pronunciation or listening quality.

## English voice and music comparisons

For an existing folder of local recordings, run from `apps/api`:

```powershell
uv run --offline --no-sync --extra tts python -m vozonda_api.podcast_content.english_probes ../../output/integration/english-probes-01
```

Open `index.html` locally to compare the dry WAV with each of the application's procedural intro/outro mixes. `matrix.json` records the script fingerprint, durations and signal QA. A voice marked `not rendered` has no comparable take.

The matrix CLI also accepts a local folder with `script.txt`, a UTF-8 `voices.json` array of `{"name":"speaker label","language":"en-US","file":"voice-1.wav"}` entries and the corresponding numbered PCM WAV files. Use the same text for each recording. Keep the folder intact when moving the gallery.
