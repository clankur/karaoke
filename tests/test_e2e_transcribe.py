"""End-to-end test for Cohere Transcribe model loading.

Exercises the real model loading path (no mocks).
"""

import os

import pytest

from karaoke.transcribe import transcribe


def test_missing_hf_token_raises_clear_error(tmp_path, monkeypatch):
    """Without an HF token, transcribe raises immediately with a helpful message."""
    monkeypatch.delenv("HF_TOKEN", raising=False)
    monkeypatch.delenv("HUGGING_FACE_HUB_TOKEN", raising=False)

    audio = tmp_path / "silence.wav"
    audio.write_bytes(b"\x00" * 1000)

    with pytest.raises(RuntimeError, match="HuggingFace token not found"):
        transcribe(audio)


@pytest.mark.skipif(
    not (os.environ.get("HF_TOKEN") or os.environ.get("HUGGING_FACE_HUB_TOKEN")),
    reason="HF_TOKEN not set — cannot test gated model loading",
)
def test_model_loads_with_token(tmp_path):
    """With a valid HF token, the model loads without a 401."""
    from karaoke.transcribe import _load_model

    model, processor = _load_model()
    assert model is not None
    assert processor is not None
