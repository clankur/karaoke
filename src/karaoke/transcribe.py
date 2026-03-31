"""Transcription stage: transcribe audio to text using Cohere Transcribe."""

import logging
from pathlib import Path

import torch
from transformers import AutoModelForSpeechSeq2Seq, AutoProcessor

logger = logging.getLogger(__name__)

MODEL_ID = "CohereLabs/cohere-transcribe-03-2026"


def _load_model():
    """Load the Cohere Transcribe model and processor."""
    device = "cuda:0" if torch.cuda.is_available() else "cpu"
    processor = AutoProcessor.from_pretrained(MODEL_ID, trust_remote_code=True)
    model = AutoModelForSpeechSeq2Seq.from_pretrained(
        MODEL_ID, trust_remote_code=True
    ).to(device)
    model.eval()
    return model, processor


def transcribe(audio_path: Path, language: str | None = None) -> str:
    """Transcribe audio to text using the Cohere Transcribe model.

    Args:
        audio_path: Path to audio file (wav, mp3, flac, ogg).
        language: Language code (e.g. 'en', 'ja'). None for auto-detect.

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

    logger.info("Transcribing audio with Cohere Transcribe")
    try:
        kwargs = {"processor": processor, "audio_files": [str(audio_path)]}
        if language is not None:
            kwargs["language"] = language
        texts = model.transcribe(**kwargs)
    except Exception as e:
        raise RuntimeError(f"Cohere transcription failed: {e}") from e

    if not texts or not texts[0].strip():
        raise RuntimeError("Cohere transcription returned empty text")

    return texts[0].strip()
