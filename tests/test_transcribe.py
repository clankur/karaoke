"""Tests for the Cohere Transcribe wrapper."""

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from karaoke.transcribe import transcribe


class TestTranscribe:
    def test_missing_file_raises(self, tmp_path):
        with pytest.raises(FileNotFoundError, match="Audio file not found"):
            transcribe(tmp_path / "missing.wav")

    @patch("karaoke.transcribe._load_model")
    def test_successful_transcription(self, mock_load_model, tmp_path):
        audio = tmp_path / "vocals.wav"
        audio.touch()

        mock_model = MagicMock()
        mock_processor = MagicMock()
        mock_load_model.return_value = (mock_model, mock_processor)
        mock_model.transcribe.return_value = ["hello world"]

        result = transcribe(audio)

        assert result == "hello world"
        mock_model.transcribe.assert_called_once_with(
            processor=mock_processor,
            audio_files=[str(audio)],
            language="en",
        )

    @patch("karaoke.transcribe._load_model")
    def test_model_load_failure_raises(self, mock_load_model, tmp_path):
        audio = tmp_path / "vocals.wav"
        audio.touch()

        mock_load_model.side_effect = Exception("download failed")

        with pytest.raises(RuntimeError, match="Failed to load Cohere Transcribe model"):
            transcribe(audio)

    @patch("karaoke.transcribe._load_model")
    def test_transcription_error_raises(self, mock_load_model, tmp_path):
        audio = tmp_path / "vocals.wav"
        audio.touch()

        mock_model = MagicMock()
        mock_processor = MagicMock()
        mock_load_model.return_value = (mock_model, mock_processor)
        mock_model.transcribe.side_effect = Exception("inference error")

        with pytest.raises(RuntimeError, match="Cohere transcription failed"):
            transcribe(audio)

    @patch("karaoke.transcribe._load_model")
    def test_empty_result_raises(self, mock_load_model, tmp_path):
        audio = tmp_path / "vocals.wav"
        audio.touch()

        mock_model = MagicMock()
        mock_processor = MagicMock()
        mock_load_model.return_value = (mock_model, mock_processor)
        mock_model.transcribe.return_value = ["  "]

        with pytest.raises(RuntimeError, match="Cohere transcription returned empty text"):
            transcribe(audio)

    @patch("karaoke.transcribe._load_model")
    def test_language_passed_to_model(self, mock_load_model, tmp_path):
        audio = tmp_path / "vocals.wav"
        audio.touch()

        mock_model = MagicMock()
        mock_processor = MagicMock()
        mock_load_model.return_value = (mock_model, mock_processor)
        mock_model.transcribe.return_value = ["test text"]

        transcribe(audio, language="ja")

        mock_model.transcribe.assert_called_once_with(
            processor=mock_processor,
            audio_files=[str(audio)],
            language="ja",
        )

    @patch("karaoke.transcribe._load_model")
    def test_language_defaults_to_english(self, mock_load_model, tmp_path):
        """When no language is specified, defaults to 'en'."""
        audio = tmp_path / "vocals.wav"
        audio.touch()

        mock_model = MagicMock()
        mock_processor = MagicMock()
        mock_load_model.return_value = (mock_model, mock_processor)
        mock_model.transcribe.return_value = ["test text"]

        transcribe(audio)

        call_kwargs = mock_model.transcribe.call_args.kwargs
        assert call_kwargs["language"] == "en"
