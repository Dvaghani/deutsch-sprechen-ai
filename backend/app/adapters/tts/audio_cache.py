"""Per-segment on-disk cache of synthesised speech audio.

Every speech segment (language + normalized text) is cached in its own WAV file keyed by its
language, that language's resolved voice configuration (backend, voice, speaking rate) and the
normalized segment text. Multi-segment clips (narration steps, quick checks, tutor replies)
concatenate the cached segment WAVs with the language-switch pause rule and also cache the
concatenated result locally (no extra TTS calls) so replays are instant.

Files are written to a temporary name and atomically renamed so readers never see a partial WAV.
Per-key locks ensure concurrent requests for the same segment synthesise it only once. Old
step-level cache files (v1 ``<hash>.wav``) in the same directory are simply left unused.
"""

import hashlib
import json
import logging
import os
import tempfile
import threading
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from app.adapters.audio.wav import read_wav, write_wav
from app.adapters.tts.multivoice import DEFAULT_LANGUAGE_PAUSE_S, join_segment_clips
from app.adapters.tts.usage_log import TtsUsageLog
from app.domain.speech_markup import SPEECH_LANGUAGES, SpeechLanguage, SpeechSegment
from app.ports.speech import AudioClip, MultilingualSpeaker
from app.settings import Settings

logger = logging.getLogger(__name__)

SEGMENT_CACHE_FORMAT_VERSION = 2


def normalize_segment_text(text: str) -> str:
    """Trim and collapse internal whitespace so equivalent strings share one cache entry."""
    return " ".join(text.split())


def _language_voice(language: SpeechLanguage, settings: Settings) -> dict[str, object]:
    voice = settings.google_tts_voice_de if language == "de" else settings.google_tts_voice_en
    return {
        "backend": settings.tts_backend,
        "voice": voice,
        "rate": settings.google_tts_speaking_rate,
    }


def voice_configuration(settings: Settings) -> dict[str, dict[str, object]]:
    """Everything in the settings that changes how a text sounds, per language."""
    return {language: _language_voice(language, settings) for language in SPEECH_LANGUAGES}


def segment_cache_key(
    language: SpeechLanguage,
    text: str,
    voice_config: Mapping[str, object],
) -> str:
    """Stable cache filename stem for a single language segment."""
    payload = json.dumps(
        {
            "v": SEGMENT_CACHE_FORMAT_VERSION,
            "lang": language,
            "text": normalize_segment_text(text),
            "voice": dict(voice_config),
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    return f"seg-{language}-{digest}"


def composite_cache_key(
    segments: Sequence[SpeechSegment],
    voices: Mapping[str, Mapping[str, object]],
    *,
    pause_s: float = DEFAULT_LANGUAGE_PAUSE_S,
) -> str:
    """Stable cache filename stem for a concatenated multi-segment clip."""
    used_languages = sorted({segment.language for segment in segments})
    relevant_voices = {
        language: dict(voices[language]) for language in used_languages if language in voices
    }
    payload = json.dumps(
        {
            "v": SEGMENT_CACHE_FORMAT_VERSION,
            "pause_s": pause_s,
            "segments": [[s.language, normalize_segment_text(s.text)] for s in segments],
            "voices": relevant_voices,
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    return f"step-{digest}"


class AudioCache:
    """Thread-safe per-segment WAV cache with optional composite caching and usage logging."""

    def __init__(
        self,
        directory: Path,
        voices: Mapping[str, Mapping[str, object]],
        *,
        usage_log: TtsUsageLog | None = None,
        pause_s: float = DEFAULT_LANGUAGE_PAUSE_S,
    ) -> None:
        self._directory = directory
        self._voices: dict[str, dict[str, object]] = {
            lang: dict(cfg) for lang, cfg in voices.items()
        }
        self._usage_log = usage_log
        self._pause_s = pause_s
        self._guard = threading.Lock()
        self._locks: dict[str, tuple[threading.Lock, int]] = {}

    def _voice_for(self, language: SpeechLanguage) -> Mapping[str, object]:
        return self._voices.get(language, {})

    def _backend_name(self, language: SpeechLanguage) -> str:
        raw = self._voice_for(language).get("backend")
        return raw if isinstance(raw, str) and raw else "unknown"

    def path_for_segment(self, language: SpeechLanguage, text: str) -> Path:
        key = segment_cache_key(language, text, self._voice_for(language))
        return self._directory / f"{key}.wav"

    def path_for_segments(self, segments: Sequence[SpeechSegment]) -> Path:
        if not segments:
            raise ValueError("segments must not be empty")
        if len(segments) == 1:
            only = segments[0]
            return self.path_for_segment(only.language, only.text)
        key = composite_cache_key(segments, self._voices, pause_s=self._pause_s)
        return self._directory / f"{key}.wav"

    def get_or_create_segment(
        self,
        language: SpeechLanguage,
        text: str,
        synthesize: Callable[[SpeechSegment], AudioClip],
    ) -> tuple[Path, bool]:
        """Return ``(wav_path, was_synthesized)`` for one segment, calling ``synthesize`` only on
        a cache miss. Blocking: run in a worker thread."""
        normalized = normalize_segment_text(text)
        segment = SpeechSegment(language=language, text=normalized)
        path = self.path_for_segment(language, normalized)
        if path.exists():
            return path, False
        lock = self._acquire(path.stem)
        try:
            with lock:
                if path.exists():
                    return path, False
                clip = synthesize(segment)
                self._write(path, clip)
                if self._usage_log is not None:
                    self._usage_log.record(self._backend_name(language), language, len(normalized))
                return path, True
        finally:
            self._release(path.stem)

    def get_or_create_segments(
        self,
        segments: Sequence[SpeechSegment],
        speaker: MultilingualSpeaker,
    ) -> tuple[Path, int]:
        """Ensure every segment is cached, concatenate if needed, and return
        ``(wav_path, synthesized_segment_count)``. Blocking: run in a worker thread."""
        if not segments:
            raise ValueError("segments must not be empty")
        normalized = [
            SpeechSegment(language=seg.language, text=normalize_segment_text(seg.text))
            for seg in segments
        ]
        if len(normalized) == 1:
            only = normalized[0]
            path, missed = self.get_or_create_segment(
                only.language,
                only.text,
                lambda seg: speaker.speak([seg]).audio,
            )
            return path, 1 if missed else 0

        composite_path = self.path_for_segments(normalized)
        if composite_path.exists():
            return composite_path, 0

        segment_paths: list[Path] = []
        synthesized_count = 0
        for segment in normalized:
            seg_path, missed = self.get_or_create_segment(
                segment.language,
                segment.text,
                lambda seg: speaker.speak([seg]).audio,
            )
            segment_paths.append(seg_path)
            if missed:
                synthesized_count += 1

        lock = self._acquire(composite_path.stem)
        try:
            with lock:
                if not composite_path.exists():
                    clips = [read_wav(seg_path) for seg_path in segment_paths]
                    joined = join_segment_clips(normalized, clips, pause_s=self._pause_s)
                    self._write(composite_path, joined)
        finally:
            self._release(composite_path.stem)
        return composite_path, synthesized_count

    def _acquire(self, key: str) -> threading.Lock:
        with self._guard:
            lock, users = self._locks.get(key, (threading.Lock(), 0))
            self._locks[key] = (lock, users + 1)
            return lock

    def _release(self, key: str) -> None:
        with self._guard:
            lock, users = self._locks[key]
            if users <= 1:
                del self._locks[key]
            else:
                self._locks[key] = (lock, users - 1)

    def _write(self, path: Path, clip: AudioClip) -> None:
        self._directory.mkdir(parents=True, exist_ok=True)
        handle, temp_name = tempfile.mkstemp(dir=self._directory, suffix=".tmp")
        os.close(handle)
        temp = Path(temp_name)
        try:
            write_wav(temp, clip)
            temp.replace(path)
        except BaseException:
            temp.unlink(missing_ok=True)
            raise
        logger.info("cached speech audio %s (%.1f s)", path.name, clip.duration_s)
