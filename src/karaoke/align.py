"""Alignment stage: align lyrics to vocals with word-level timestamps."""

import logging
from pathlib import Path

import stable_whisper

from karaoke.models import AlignmentResult, LyricsResult, SyncedLine, TimedLine, TimedWord
from karaoke.text_utils import tokenize_for_karaoke
from karaoke.transcribe import transcribe as cohere_transcribe

logger = logging.getLogger(__name__)

DEFAULT_MODEL_SIZE = "base"
WORDS_PER_LINE = 7


def _lang_kwargs(language: str | None) -> dict:
    """Build keyword args for stable_whisper, omitting language when None.

    stable_whisper raises TypeError when language=None is passed explicitly
    to a multilingual model. Only include language when actually specified.
    """
    if language is not None:
        return {"language": language}
    return {}


def align(
    vocals_path: Path,
    lyrics: LyricsResult | None = None,
    model_size: str = DEFAULT_MODEL_SIZE,
    words_per_line: int = WORDS_PER_LINE,
    language: str | None = None,
    original_audio_path: Path | None = None,
) -> AlignmentResult:
    """Align lyrics to vocals with word-level timestamps.

    When synced lyrics with LRC timestamps are available, uses whisper
    alignment for word-level timing and LRC timestamps for line grouping.
    Falls back to character-proportional word timing if whisper fails.

    Args:
        vocals_path: Path to the isolated vocals audio file.
        lyrics: LyricsResult with plain text and optional synced timestamps.
        model_size: Whisper model size (tiny, base, small, medium, large).
        words_per_line: Max words per karaoke line.
        language: Language code (e.g. 'ja', 'ko', 'hi', 'en'). None for auto-detect.
        original_audio_path: Path to the original full-mix audio. Used for
            Cohere transcription (which hallucinates on separated vocals).
            Falls back to vocals_path if not provided.

    Returns:
        AlignmentResult with timed lyrics lines.

    Raises:
        FileNotFoundError: If the vocals file doesn't exist.
        RuntimeError: If transcription/alignment fails.
    """
    if not vocals_path.exists():
        raise FileNotFoundError(f"Vocals file not found: {vocals_path}")

    # Cohere transcription uses the full mix to avoid hallucinating from
    # separation artifacts. Whisper alignment still uses isolated vocals.
    transcription_audio = original_audio_path or vocals_path

    logger.info("Loading whisper model '%s'", model_size)
    model = stable_whisper.load_model(model_size)

    if lyrics and lyrics.has_synced_timestamps:
        # Use whisper for word-level timing, LRC timestamps for line grouping
        logger.info("Aligning synced lyrics to vocals for word-level timing")
        try:
            result = model.align(str(vocals_path), lyrics.plain_text, **_lang_kwargs(language))
            all_words = _extract_words(result)
            lines = _group_words_by_synced_lines(
                all_words, lyrics.synced_lines, words_per_line
            )
            logger.info("Aligned %d words into %d lines using LRC timestamps", len(all_words), len(lines))
            return AlignmentResult(lines=lines)
        except Exception as e:
            logger.warning(
                "Whisper alignment failed, using LRC timestamps with estimated word timing: %s", e
            )
            lines = _lines_from_synced(lyrics.synced_lines, words_per_line)
            logger.info("Created %d lines from LRC timestamps (estimated word timing)", len(lines))
            return AlignmentResult(lines=lines)

    if lyrics and lyrics.plain_text:
        logger.info("Aligning fetched lyrics to vocals")
        try:
            result = model.align(str(vocals_path), lyrics.plain_text, **_lang_kwargs(language))
        except Exception as e:
            logger.warning("Lyrics alignment failed, falling back to transcription: %s", e)
            result = _transcribe(model, transcription_audio, vocals_path, language=language)
    else:
        logger.info("No lyrics provided, transcribing vocals")
        result = _transcribe(model, transcription_audio, vocals_path, language=language)

    all_words = _extract_words(result)
    lines = _group_words_into_lines(all_words, words_per_line)
    logger.info("Aligned %d words into %d lines", len(all_words), len(lines))
    return AlignmentResult(lines=lines)


def _extract_words(result) -> list[TimedWord]:
    """Extract TimedWord list from a stable-whisper result."""
    all_words: list[TimedWord] = []
    for segment in result.segments:
        for word in segment.words:
            all_words.append(
                TimedWord(
                    text=word.word.strip(),
                    start=word.start,
                    end=word.end,
                )
            )
    return all_words


def _group_words_by_synced_lines(
    words: list[TimedWord],
    synced_lines: list[SyncedLine],
    words_per_line: int,
) -> list[TimedLine]:
    """Group whisper-aligned words into lines using LRC timestamps as boundaries.

    Each word is assigned to the LRC line whose timestamp range contains it.
    This combines whisper's accurate word-level timing with LRC's accurate
    line-level timing.
    """
    if not words or not synced_lines:
        return []

    # Build time boundaries from LRC timestamps
    boundaries: list[tuple[float, float, str]] = []
    for i, sline in enumerate(synced_lines):
        line_start = sline.timestamp
        if i + 1 < len(synced_lines):
            line_end = synced_lines[i + 1].timestamp
        else:
            line_end = float("inf")
        boundaries.append((line_start, line_end, sline.text))

    # Assign each word to the LRC line it falls within
    line_words: list[list[TimedWord]] = [[] for _ in boundaries]
    boundary_idx = 0

    for word in words:
        word_mid = (word.start + word.end) / 2.0
        # Advance to the correct boundary
        while (
            boundary_idx < len(boundaries) - 1
            and word_mid >= boundaries[boundary_idx][1]
        ):
            boundary_idx += 1
        line_words[boundary_idx].append(word)

    # Convert to TimedLines, splitting long lines by words_per_line
    result: list[TimedLine] = []
    for group in line_words:
        if not group:
            continue
        for i in range(0, len(group), words_per_line):
            chunk = group[i : i + words_per_line]
            if chunk:
                result.append(TimedLine(words=chunk))

    return result


def _lines_from_synced(
    synced_lines: list[SyncedLine], words_per_line: int
) -> list[TimedLine]:
    """Convert synced lyrics lines into TimedLines with estimated word timing.

    Used as a fallback when whisper alignment fails but we still have
    LRC timestamps. Word timing is distributed proportionally by character count.
    """
    result: list[TimedLine] = []

    for i, sline in enumerate(synced_lines):
        if i + 1 < len(synced_lines):
            line_end = synced_lines[i + 1].timestamp
        else:
            line_end = sline.timestamp + 3.0

        words_text = tokenize_for_karaoke(sline.text)
        if not words_text:
            continue

        for chunk_start in range(0, len(words_text), words_per_line):
            chunk = words_text[chunk_start : chunk_start + words_per_line]
            chunk_fraction_start = chunk_start / len(words_text)
            chunk_fraction_end = min((chunk_start + len(chunk)) / len(words_text), 1.0)
            chunk_time_start = sline.timestamp + (line_end - sline.timestamp) * chunk_fraction_start
            chunk_time_end = sline.timestamp + (line_end - sline.timestamp) * chunk_fraction_end

            timed_words = _distribute_word_timing(chunk, chunk_time_start, chunk_time_end)
            result.append(TimedLine(words=timed_words))

    return result


def _distribute_word_timing(
    words: list[str], start: float, end: float
) -> list[TimedWord]:
    """Distribute timing across words proportionally by character length."""
    total_chars = sum(len(w) for w in words)
    if total_chars == 0:
        return []

    duration = end - start
    timed: list[TimedWord] = []
    cursor = start

    for word in words:
        word_duration = duration * (len(word) / total_chars)
        timed.append(TimedWord(text=word, start=cursor, end=cursor + word_duration))
        cursor += word_duration

    return timed


def _detect_language(model, vocals_path: Path) -> str:
    """Detect audio language by sampling multiple segments of the audio.

    Samples up to 3 non-overlapping 30-second chunks (start, middle, end)
    to avoid misdetection from instrumental intros or outros.
    """
    import whisper

    audio = whisper.load_audio(str(vocals_path))
    sr = whisper.audio.SAMPLE_RATE
    chunk_samples = whisper.audio.CHUNK_LENGTH * sr  # 30s in samples

    total_samples = len(audio)
    if total_samples <= chunk_samples:
        offsets = [0]
    elif total_samples <= 2 * chunk_samples:
        offsets = [0, total_samples - chunk_samples]
    else:
        mid = (total_samples - chunk_samples) // 2
        offsets = [0, mid, total_samples - chunk_samples]

    votes: dict[str, float] = {}
    for offset in offsets:
        chunk = audio[offset : offset + chunk_samples]
        chunk = whisper.pad_or_trim(chunk)
        mel = whisper.log_mel_spectrogram(chunk).to(model.device)
        _, probs = model.detect_language(mel)
        top_lang = max(probs, key=probs.get)
        votes[top_lang] = votes.get(top_lang, 0.0) + probs[top_lang]
        logger.debug("Language detection at offset %ds: %s (%.2f)", offset // sr, top_lang, probs[top_lang])

    lang = max(votes, key=votes.get)
    logger.info("Detected language: %s (from %d samples)", lang, len(offsets))
    return lang


def _transcribe(model, audio_path: Path, vocals_path: Path, language: str | None = None):
    """Transcribe with Cohere on full-mix audio, then align with stable_whisper on vocals.

    Args:
        model: Loaded stable_whisper model.
        audio_path: Full-mix audio for Cohere transcription (avoids hallucinations).
        vocals_path: Isolated vocals for whisper alignment (better word timing).
        language: Language code; detected from audio if None.
    """
    if language is None:
        language = _detect_language(model, audio_path)
    text = cohere_transcribe(audio_path, language=language)
    try:
        return model.align(str(vocals_path), text, **_lang_kwargs(language))
    except Exception as e:
        raise RuntimeError(f"stable-ts alignment of transcribed text failed: {e}") from e


def _group_words_into_lines(
    words: list[TimedWord], words_per_line: int
) -> list[TimedLine]:
    """Group words into display lines for karaoke rendering."""
    lines: list[TimedLine] = []
    for i in range(0, len(words), words_per_line):
        chunk = words[i : i + words_per_line]
        if chunk:
            lines.append(TimedLine(words=chunk))
    return lines
