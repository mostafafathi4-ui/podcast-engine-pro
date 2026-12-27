# Shared writer and optional cloud speech

For the Persian interface and local startup see [Windows setup](windows-install.md).
Cloud services receive submitted text or microphone audio and can incur charges.
Selecting a writer does not select a voice provider or authorize cloud uploads.

## Writer

Choose `llm.engine` in settings. For a custom OpenAI-compatible HTTP writer,
set `llm.custom_base` and `llm.custom_model`. Set `llm.api_key_env` to the
**name** of the server environment variable holding the credential. If the
named credential is missing, the writer does not reuse another key.

With `VOZONDA_CONTENT_LLM_SOURCE=project`, Full Content and Book Adaptation
snapshot the primary project writer. Independent content headers are excluded.
Changing the destination or model after the snapshot stops the run. Shared mode
requires a compatible HTTP writer, not a native Anthropic or CLI-only endpoint.
The default `content` mode uses its own settings and supports an explicitly
simulated writer for offline verification. A catalog response is not proof of
successful generation. Verify script, audio, final state and playback separately.

## Speech

Use the server process environment or the ignored root `.env.local`. Process
variables take precedence. An explicit `VOZONDA_ENV_FILE` selects just that
file. Restart the API when changing environment variables. Do not put credentials
in the frontend, saved casts, or example files.

The renderers use standard-library HTTP. There is no cloud SDK install step.
The API lock includes `websockets` for streaming and `msgpack` for Fish dictation.
Use a provider's model and voice IDs from its approved configuration:

| Engine | Server settings | Notes |
|---|---|---|
| `speechify` | `SPEECHIFY_API_KEY`, `SPEECHIFY_MODEL`, `SPEECHIFY_VOICE_FA`, `SPEECHIFY_SPEAKER_VOICES_FA` | Persian defaults: Sohrab, Taraneh and Rudabeh. Solo: Taraneh. |
| `elevenlabs` | `ELEVENLABS_API_KEY`, `ELEVENLABS_MODEL`, `ELEVENLABS_VOICE`, `ELEVENLABS_LANGUAGE` | Verify voice and output format access for the account. |
| `fish` | `FISH_API_KEY`, `FISH_MODEL`, `FISH_ALLOWED_MODELS`, `FISH_VOICE_FA` | Engine IDs and voice IDs are distinct. Dictation also requires an approved browser origin. |
| `camb` | `CAMB_API_KEY`, `CAMB_MODEL`, `CAMB_ALLOWED_MODELS`, `CAMB_VOICE`, `CAMB_CAPABILITIES_FILE` | Experimental. Requires a numeric voice ID and reviewed capabilities. |
| `tts_ai` | `TTS_AI_API_KEY`, `TTS_AI_MODEL`, `TTS_AI_ALLOWED_MODELS`, `TTS_AI_VOICE_FA` | Experimental. The exposed Persian preset is non-commercial. |

Core selection uses settings or `VOZONDA_TTS_ENGINE`. The content workflow uses
`VOZONDA_CONTENT_TTS_ENGINE` and `VOZONDA_CONTENT_TTS_STATE=external` for cloud
speech. Explicit content overrides can take precedence over provider defaults.
Keep existing casts unless changing them deliberately. Catalog access does not
verify a live synthesis, voice license, balance or spending limit. An `UNKNOWN`
outcome may already have consumed quota. Reconcile it before any further action;
never automatically resubmit it.
