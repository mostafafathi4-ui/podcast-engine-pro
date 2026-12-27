"""Source boundary regressions without network, subprocesses or model loading."""

import io
import json
import socket
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import pytest
from PIL import Image, ImageFont

from vozonda_api import audio_source, cover, fetcher, pipeline, pronunciation, sources, style_registry
from vozonda_api.watchlist_poller import parse_feed


@pytest.fixture
def serve(monkeypatch):
    def install(body, content_type):
        headers = {"content-type": content_type} if content_type else {}
        transport = httpx.MockTransport(lambda request: httpx.Response(200, content=body, headers=headers))
        monkeypatch.setattr(fetcher, "guard_url", lambda url: None)
        monkeypatch.setattr(fetcher, "guarded_client", lambda **kwargs: httpx.AsyncClient(transport=transport, **kwargs))

    return install


@pytest.mark.asyncio
@pytest.mark.parametrize(("url", "ctype"), [
    ("https://example.org/download", "audio/mpeg"),
    ("https://example.org/speech.mp3", None),
])
async def test_audio_fetch_preserves_original_bytes(serve, url, ctype):
    payload = b"ID3\x00\xff\xfe\x80original audio"
    serve(payload, ctype)
    assert await fetcher.fetch_document(url) == ("audio", payload)
    assert await fetcher.fetch_article(url) == payload


@pytest.mark.asyncio
async def test_text_fetch_stays_text(serve):
    serve("<html>متن source</html>".encode(), "text/html; charset=utf-8")
    assert await fetcher.fetch_document("https://example.org/page") == ("article", "<html>متن source</html>")
    assert await fetcher.fetch_article("https://example.org/page") == "<html>متن source</html>"


@pytest.mark.asyncio
@pytest.mark.parametrize("url", ["https://example.org/speech.mp3", "https://example.org/download"])
async def test_read_url_transcribes_only_audio_bytes(monkeypatch, serve, url):
    payload = b"ID3\x00\xfforiginal audio"
    serve(payload, "audio/mpeg")
    transcript = "A complete transcript of the recorded source."
    transcribe = AsyncMock(return_value=("Recorded source", transcript, 10, "en"))
    extract = AsyncMock(side_effect=AssertionError("audio must not reach HTML extraction"))
    detect = AsyncMock(side_effect=AssertionError("audio must not reach text metadata detection"))
    monkeypatch.setattr(audio_source, "transcribe_audio", transcribe)
    monkeypatch.setattr(pipeline, "_extract", extract)
    monkeypatch.setattr(sources, "detect_lightning_address", detect)
    assert await sources.read_url(url) == ("audio", "Recorded source", transcript, None, None)
    transcribe.assert_awaited_once_with(file_bytes=payload)
    extract.assert_not_awaited()
    detect.assert_not_awaited()


@pytest.mark.asyncio
async def test_audio_extension_does_not_override_server_html(monkeypatch, serve):
    url = "https://example.org/recording.mp3"
    html = "<html><p>This is an article, not an audio file.</p></html>"
    body = "This is an article, not an audio file."
    serve(html.encode(), "text/html")
    transcribe = AsyncMock(side_effect=AssertionError("HTML must not reach Whisper"))
    extract = AsyncMock(return_value=("Article", body, None))
    detect = AsyncMock(return_value=(None, None))
    monkeypatch.setattr(audio_source, "transcribe_audio", transcribe)
    monkeypatch.setattr(pipeline, "_extract", extract)
    monkeypatch.setattr(sources, "detect_lightning_address", detect)
    assert await sources.read_url(url) == ("article", "Article", body, None, None)
    extract.assert_awaited_once_with(url, html=html, max_chars=None)
    detect.assert_awaited_once_with(url, html)
    transcribe.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(("kind", "content"), [("audio", "not bytes"), ("pdf", b"not extracted text")])
async def test_invalid_document_payload_is_rejected_before_consumers(monkeypatch, kind, content):
    monkeypatch.setattr(sources, "fetch_document", AsyncMock(return_value=(kind, content)))
    transcribe = AsyncMock(side_effect=AssertionError("invalid payload reached Whisper"))
    extract = AsyncMock(side_effect=AssertionError("invalid payload reached extraction"))
    monkeypatch.setattr(audio_source, "transcribe_audio", transcribe)
    monkeypatch.setattr(pipeline, "_extract", extract)
    with pytest.raises(sources.SourceError) as caught:
        await sources.read_url("https://example.org/document")
    assert caught.value.code == "unsupported_type"
    transcribe.assert_not_awaited()
    extract.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("fails", [False, True])
async def test_audio_temp_file_is_closed_before_transcription_and_removed(monkeypatch, tmp_path, fails):
    payload = b"ID3\x00audio data"
    paths = []
    monkeypatch.setattr(audio_source.tempfile, "tempdir", str(tmp_path))
    monkeypatch.setattr(audio_source, "_get_audio_duration", lambda path: 12.0)

    def whisper(path, timeout):
        temporary = Path(path)
        paths.append(temporary)
        assert temporary.read_bytes() == payload
        # Reopening for writing also checks Windows does not retain the temporary handle.
        with temporary.open("ab"):
            pass
        assert timeout == audio_source.whisper_timeout(12.0)
        if fails:
            raise sources.SourceError("unreadable", "mock transcription failed")
        return {"text": " recorded speech ", "language": None}

    monkeypatch.setattr(audio_source, "_run_whisper_sync", whisper)
    if fails:
        with pytest.raises(sources.SourceError, match="mock transcription failed"):
            await audio_source.transcribe_audio(file_bytes=payload)
    else:
        assert await audio_source.transcribe_audio(file_bytes=payload) == (
            "Audio source (12s)", "recorded speech", 12, None,
        )
    assert len(paths) == 1
    assert not paths[0].exists()


@pytest.mark.asyncio
async def test_audio_input_path_is_never_removed(monkeypatch, tmp_path):
    path = tmp_path / "recording.mp3"
    path.write_bytes(b"ID3 original")
    monkeypatch.setattr(audio_source, "_get_audio_duration", lambda path: 5.0)
    monkeypatch.setattr(audio_source, "_run_whisper_sync", lambda path, timeout: {"text": "speech", "language": "en"})
    assert (await audio_source.transcribe_audio(file_path=str(path)))[1] == "speech"
    assert path.read_bytes() == b"ID3 original"


@pytest.mark.parametrize("normalize", [fetcher._shrink_image, sources._normalize_image])
@pytest.mark.parametrize("mode", ["RGBA", "P", "RGB", "L"])
def test_image_normalization_accepts_converted_and_original_image_types(normalize, mode):
    original = io.BytesIO()
    Image.new(mode, (20, 12)).save(original, format="PNG")
    normalized, mime = normalize(original.getvalue())
    assert mime == "image/jpeg"
    with Image.open(io.BytesIO(normalized)) as result:
        assert result.format == "JPEG"
        assert result.mode in ("RGB", "L")
        assert result.size == (20, 12)


def test_cover_uses_default_font_when_system_fonts_are_missing(monkeypatch, tmp_path):
    default = ImageFont.load_default()

    def missing_font(*args, **kwargs):
        raise OSError("mock missing system font")

    monkeypatch.setattr(ImageFont, "truetype", missing_font)
    monkeypatch.setattr(ImageFont, "load_default", lambda: default)
    path = tmp_path / "cover.png"
    assert cover.generate_template_cover("Source title", output=path, size=360) == path
    with Image.open(path) as image:
        assert image.size == (360, 360)
        assert image.mode == "RGB"


def test_atom_fallback_skips_missing_href_and_uses_enclosure():
    xml = """<feed xmlns="http://www.w3.org/2005/Atom"><entry>
      <id>episode-a</id><title>Recorded source</title>
      <link rel="enclosure"/><link rel="enclosure" href=" https://example.org/audio.mp3 "/>
    </entry></feed>"""
    assert parse_feed(xml) == [
        {"guid": "episode-a", "title": "Recorded source", "link": "https://example.org/audio.mp3"},
    ]


def test_pronunciation_validation_and_show_override_keep_typed_fields():
    global_entries = [{"term": " Vozonda ", "say": " vo zon da ", "match_case": False}]
    local_entries = [{"term": "VOZONDA", "say": "show pronunciation", "match_case": True}]
    validated = pronunciation.validate_entries(global_entries)
    assert validated == [{"term": "Vozonda", "say": "vo zon da", "match_case": False}]
    settings = {"tts.pronunciations": json.dumps(global_entries),
                "show.1.pronunciations": json.dumps(local_entries)}
    merged = pronunciation.entries_from_global_and_show(settings.get, show_num="1")
    assert merged == local_entries
    assert pronunciation.apply_pronunciations("VOZONDA and Vozonda", merged) == "show pronunciation and Vozonda"
    assert pronunciation.validate_entries([{"term": True, "say": "invalid"}]) is None


def test_registry_missing_override_uses_global_numeric_defaults(monkeypatch):
    configured = dict(style_registry.SCRIPT_PARAMS)
    configured.pop("balanced")
    monkeypatch.setattr(style_registry, "SCRIPT_PARAMS", configured)
    styles = {style.id: style for style in style_registry._build_registry()}
    assert styles["balanced"].script_params == style_registry._GLOBAL_SCRIPT_PARAMS
    assert styles["balanced"].script_params is not style_registry._GLOBAL_SCRIPT_PARAMS
    assert styles["balanced"].script_params
    assert all(isinstance(value, int) for value in styles["balanced"].script_params.values())


@pytest.mark.parametrize("family", [socket.AF_INET, socket.AF_INET6])
def test_public_address_returns_validated_ip_text(monkeypatch, family):
    ip = "8.8.8.8" if family == socket.AF_INET else "2606:4700:4700::1111"
    address = (ip, 0) if family == socket.AF_INET else (ip, 0, 0, 0)
    monkeypatch.setattr(fetcher.socket, "getaddrinfo", lambda *args, **kwargs: [
        (family, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", address),
    ])
    assert fetcher._public_address("example.org") == ip
