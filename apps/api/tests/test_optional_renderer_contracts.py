"""Renderer shape and dependency-boundary contracts without loading models."""

from __future__ import annotations

import json
import runpy
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from vozonda_api import render_dia2, render_higgs, render_vibevoice


def test_vibevoice_conversation_batch_preserves_turn_and_template_shapes(tmp_path):
    sample = tmp_path / "host.wav"
    sample.write_bytes(b"mock reference")
    conversations = render_vibevoice.build_conversation(
        [
            {"speaker": "A", "text": "[laughs] hello"},
            {"speaker": "B", "text": "there"},
            {"speaker": "A", "text": "again"},
        ],
        {"A": {"timbre": "host.wav"}}, tmp_path,
    )
    assert len(conversations) == 1
    assert [turn["role"] for turn in conversations[0]] == ["0", "1", "0"]
    templates = [render_vibevoice._to_template_format(conversation) for conversation in conversations]
    assert templates == [[
        {"role": "0", "content": [{"type": "text", "text": "hello"}, {"type": "audio", "url": str(sample)}]},
        {"role": "1", "content": [{"type": "text", "text": "there"}]},
        {"role": "0", "content": [{"type": "text", "text": "again"}]},
    ]]


def test_vibevoice_main_passes_a_conversation_not_a_turn_to_processor(monkeypatch, tmp_path):
    output = tmp_path / "episode.wav"
    config = tmp_path / "config.json"
    config.write_text(json.dumps({
        "segments": [{"speaker": "A", "text": "hello"}, {"speaker": "B", "text": "there"}],
        "out": str(output),
    }), encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["render_vibevoice.py", "--config", str(config)])
    monkeypatch.setenv("VOZONDA_VIBEVOICE_VOICES", str(tmp_path))

    class Inputs(dict):
        def to(self, device, dtype):
            assert (device, dtype) == ("mock-device", "mock-dtype")
            return self

    processor = SimpleNamespace(apply_chat_template=Mock(return_value=Inputs(input_ids="mock-input")))
    waveform = SimpleNamespace(cpu=lambda: SimpleNamespace(float=lambda: SimpleNamespace(
        numpy=lambda: np.zeros((1, 24000), dtype=np.float32),
    )))
    model = SimpleNamespace(
        device="mock-device", dtype="mock-dtype", eval=Mock(),
        generation_config=SimpleNamespace(), generate=Mock(return_value=[waveform]),
    )
    auto_processor = Mock(return_value=processor)
    auto_model = Mock(return_value=model)
    monkeypatch.setitem(sys.modules, "transformers", SimpleNamespace(
        AutoProcessor=SimpleNamespace(from_pretrained=auto_processor),
        AutoModelForTextToWaveform=SimpleNamespace(from_pretrained=auto_model),
    ))
    from contextlib import nullcontext

    monkeypatch.setitem(sys.modules, "torch", SimpleNamespace(bfloat16="bf16", inference_mode=nullcontext))
    write = Mock()
    monkeypatch.setitem(sys.modules, "soundfile", SimpleNamespace(write=write))
    render_vibevoice.main()

    processor.apply_chat_template.assert_called_once_with(
        [
            {"role": "0", "content": [{"type": "text", "text": "hello"}]},
            {"role": "1", "content": [{"type": "text", "text": "there"}]},
        ],
        return_dict=True, tokenize=True, add_generation_prompt=True,
    )
    model.generate.assert_called_once_with(input_ids="mock-input")
    assert model.generation_config.max_new_tokens == 400
    assert write.call_args.args[0] == str(output)
    assert write.call_args.args[1].shape == (24000,)
    assert write.call_args.args[2] == 24000
    assert json.loads(output.with_suffix(".json").read_text())["turns"] == [0.5, 0.5]
    assert json.loads((tmp_path / "episode.timing.json").read_text()) == [0.5, 0.5]


@pytest.mark.parametrize("missing_second_reference", [False, True])
def test_dia2_curated_references_are_all_or_nothing(monkeypatch, tmp_path, missing_second_reference):
    output = tmp_path / "episode.wav"
    config = tmp_path / "config.json"
    config.write_text(json.dumps({
        "segments": [{"speaker": "A", "text": "hello"}, {"speaker": "B", "text": "there"}],
        "out": str(output), "language": "en",
    }), encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["render_dia2.py", "--config", str(config)])
    monkeypatch.setattr(render_dia2, "voices_dir", lambda: tmp_path)

    def curated_reference(directory, timbre):
        if missing_second_reference and timbre == render_dia2.DEFAULT_VOICES["[S2]"]:
            return None
        return (str(tmp_path / f"{timbre}.wav"), [("hello", 0.0)]) if timbre else None

    monkeypatch.setattr(render_dia2, "curated_reference", curated_reference)
    # Keep this test about prefix shape, not generated reference extraction.
    monkeypatch.setattr(render_dia2, "reference_spans", lambda *args: {})
    waveform = SimpleNamespace(detach=lambda: SimpleNamespace(float=lambda: SimpleNamespace(
        cpu=lambda: SimpleNamespace(numpy=lambda: np.zeros(48000, dtype=np.float32)),
    )))
    generate = Mock(return_value=SimpleNamespace(waveform=waveform, timestamps=[("hello", 0.0), ("there", 1.0)]))
    voice_clone = SimpleNamespace(WhisperWord=lambda **kwargs: kwargs)
    monkeypatch.setitem(sys.modules, "dia2", SimpleNamespace(
        Dia2=SimpleNamespace(from_repo=Mock(return_value=SimpleNamespace(sample_rate=24000, generate=generate))),
        GenerationConfig=lambda **kwargs: kwargs, SamplingConfig=lambda **kwargs: kwargs,
    ))
    monkeypatch.setitem(sys.modules, "dia2.runtime", SimpleNamespace(voice_clone=voice_clone))
    monkeypatch.setitem(sys.modules, "torch", SimpleNamespace(manual_seed=Mock()))
    monkeypatch.setitem(sys.modules, "soundfile", SimpleNamespace(write=Mock()))
    render_dia2.main()

    kwargs = generate.call_args.kwargs
    if missing_second_reference:
        assert set(kwargs) == {"config"}
    else:
        assert kwargs["prefix_speaker_1"].endswith(f"{render_dia2.DEFAULT_VOICES['[S1]']}.wav")
        assert kwargs["prefix_speaker_2"].endswith(f"{render_dia2.DEFAULT_VOICES['[S2]']}.wav")
        assert voice_clone.transcribe_words(kwargs["prefix_speaker_1"], "cpu") == [
            {"text": "hello", "start": 0.0, "end": 0.3},
        ]
    assert json.loads((tmp_path / "episode.timing.json").read_text()) == [1.0, 1.25]


@pytest.mark.parametrize("renderer,name", [
    (render_higgs, "HIGGS_VOICES"), (render_vibevoice, "VIBEVOICE_VOICES"),
])
def test_renderer_env_wrapper_preserves_string_default_and_optional_lookup(monkeypatch, renderer, name):
    monkeypatch.delenv(f"VOZONDA_{name}", raising=False)
    assert renderer._env(name) is None
    assert renderer._env(name, "default-path") == "default-path"
    monkeypatch.setenv(f"VOZONDA_{name}", "configured-path")
    assert renderer._env(name, "default-path") == "configured-path"


def test_qwen_renderer_helpers_import_without_model_packages(monkeypatch):
    monkeypatch.setitem(sys.modules, "torch", None)
    monkeypatch.setitem(sys.modules, "qwen_tts", None)
    script = Path(render_vibevoice.__file__).with_name("render_vozonda.py")
    helpers = runpy.run_path(str(script), run_name="renderer_import_contract")
    path = helpers["turn_cache_path"](Path("cache"), 0, "A", "text", "voice", "instruction", "en")
    assert path.parent == Path("cache")
    assert path.suffix == ".wav"
