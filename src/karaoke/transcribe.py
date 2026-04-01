"""Transcription stage: transcribe audio to text using Cohere Transcribe."""

import logging
import os
from pathlib import Path

import torch
from transformers import AutoModelForSpeechSeq2Seq, AutoProcessor

logger = logging.getLogger(__name__)

MODEL_ID = "CohereLabs/cohere-transcribe-03-2026"


def _get_hf_token() -> str | None:
    """Read HuggingFace token from environment."""
    return os.environ.get("HF_TOKEN") or os.environ.get("HUGGING_FACE_HUB_TOKEN")


def _load_model():
    """Load the Cohere Transcribe model and processor."""
    token = _get_hf_token()
    if token is None:
        raise RuntimeError(
            "HuggingFace token not found. Set the HF_TOKEN environment variable. "
            "The Cohere Transcribe model is a gated repo that requires authentication: "
            "https://huggingface.co/CohereLabs/cohere-transcribe-03-2026"
        )
    device = "cuda:0" if torch.cuda.is_available() else "cpu"
    processor = AutoProcessor.from_pretrained(MODEL_ID, trust_remote_code=True, token=token)
    model = AutoModelForSpeechSeq2Seq.from_pretrained(
        MODEL_ID, trust_remote_code=True, token=token
    ).to(device)
    model.eval()
    return model, processor


def transcribe(audio_path: Path, language: str = "en") -> str:
    """Transcribe audio to text using the Cohere Transcribe model.

    Args:
        audio_path: Path to audio file (wav, mp3, flac, ogg).
        language: ISO 639-1 language code (e.g. 'en', 'ja'). Required by the
            Cohere model — it does not support auto-detection.

    Returns:
        Transcribed text string.

    Raises:
        FileNotFoundError: If audio file doesn't exist.
        RuntimeError: If transcription fails.
    """
    if not audio_path.exists():
        raise FileNotFoundError(f"Audio file not found: {audio_path}")

    logger.info("Loading Cohere Transcribe model")
    try:
        model, processor = _load_model()
    except Exception as e:
        raise RuntimeError(f"Failed to load Cohere Transcribe model: {e}") from e

    logger.info("Transcribing audio with Cohere Transcribe (language=%s)", language)
    try:
        texts = model.transcribe(
            processor=processor,
            audio_files=[str(audio_path)],
            language=language,
        )
    except Exception as e:
        raise RuntimeError(f"Cohere transcription failed: {e}") from e

    if not texts or not texts[0].strip():
        raise RuntimeError("Cohere transcription returned empty text")

    return texts[0].strip()
