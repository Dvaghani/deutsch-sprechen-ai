import json
import threading
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pytest

from app.adapters.audio.wav import read_wav
from app.adapters.tts.audio_cache import (
    AudioCache,
    normalize_segment_text,
    segment_cache_key,
    voice_configuration,
)
from app.adapters.tts.usage_log import TtsUsageLog, summarize_usage_lines
from app.domain.speech_markup import SpeechSegment, parse_speech_markup
from app.ports.speech import AudioClip
from app.settings import Settings
from tests.fakes.speech import FakeSpeaker

VOICES: dict[str, dict[str, object]] = {
    "de": {"backend": "google", "voice": "de-DE-Chirp3-HD-Charon", "rate": 1.0},
    "en": {"backend": "google", "voice": "en-US-Chirp3-HD-Charon", "rate": 1.0},
}


def tone(_segment: SpeechSegment | None = None) -> AudioClip:
    return AudioClip(np.full(800, 0.1, dtype=np.float32), 8000)


def test_miss_synthesises_and_hit_does_not(tmp_path: Path) -> None:
    usage = TtsUsageLog(tmp_path / "usage.jsonl")
    cache = AudioCache(tmp_path / "cache", VOICES, usage_log=usage)
    calls: list[SpeechSegment] = []

    def synthesize(segment: SpeechSegment) -> AudioClip:
        calls.append(segment)
        return tone()

    first, missed1 = cache.get_or_create_segment("de", "Hallo", synthesize)
    second, missed2 = cache.get_or_create_segment("de", "  Hallo  ", synthesize)
    assert first == second
    assert missed1 is True
    assert missed2 is False
    assert len(calls) == 1
    assert read_wav(first).sample_rate == 8000
    assert [p.name for p in (tmp_path / "cache").iterdir()] == [first.name]
    summary = usage.summarize()
    assert summary.today.total_chars == 5
    assert summary.today.by_backend == {"google": 5}


def test_same_sentence_via_two_different_steps_synthesises_once(tmp_path: Path) -> None:
    usage = TtsUsageLog(tmp_path / "usage.jsonl")
    cache = AudioCache(tmp_path / "cache", VOICES, usage_log=usage)
    speaker = FakeSpeaker()

    step1 = parse_speech_markup("Look closely. {de:Ich sehe den Hund.}")
    step2 = parse_speech_markup("Now you say it. {de:Ich sehe den Hund.}")

    path1, synth1 = cache.get_or_create_segments(step1, speaker)
    path2, synth2 = cache.get_or_create_segments(step2, speaker)

    assert path1 != path2
    assert path1.exists() and path2.exists()
    assert synth1 == 2
    assert synth2 == 1  # German sentence reused from segment cache!
    german_calls = [c for c in speaker.calls if c[0][0] == "de"]
    assert german_calls == [(("de", "Ich sehe den Hund."),)]
    expected_chars = len("Look closely.") + len("Ich sehe den Hund.") + len("Now you say it.")
    assert usage.summarize().today.total_chars == expected_chars


def test_narration_step_then_replay_button_does_not_resynthesise(tmp_path: Path) -> None:
    usage = TtsUsageLog(tmp_path / "usage.jsonl")
    cache = AudioCache(tmp_path / "cache", VOICES, usage_log=usage)
    speaker = FakeSpeaker()

    step = parse_speech_markup("Listen again. {de:Ich sehe den Hund.}")
    cache.get_or_create_segments(step, speaker)
    calls_after_step = len(speaker.calls)
    chars_after_step = usage.summarize().today.total_chars

    replay_path, synth_count = cache.get_or_create_segments(
        [SpeechSegment(language="de", text="Ich sehe den Hund.")], speaker
    )
    assert replay_path.exists()
    assert synth_count == 0
    assert len(speaker.calls) == calls_after_step
    assert usage.summarize().today.total_chars == chars_after_step


def test_voice_change_triggers_new_synthesis_only_for_changed_language(tmp_path: Path) -> None:
    cache_dir = tmp_path / "cache"
    speaker = FakeSpeaker()

    cache_a = AudioCache(cache_dir, VOICES)
    step = parse_speech_markup("Look! {de:Der Hund.}")
    cache_a.get_or_create_segments(step, speaker)
    assert len(speaker.calls) == 2

    # Change ONLY the English voice: German segment remains a cache hit.
    voices_b = {
        "de": VOICES["de"],
        "en": {"backend": "google", "voice": "en-US-Chirp3-HD-Fenrir", "rate": 1.0},
    }
    cache_b = AudioCache(cache_dir, voices_b)
    _, synth_b = cache_b.get_or_create_segments(step, speaker)
    assert synth_b == 1
    assert speaker.calls[-1] == (("en", "Look!"),)

    # Change German speaking rate: German segment re-synthesises.
    voices_c = {
        "de": {"backend": "google", "voice": "de-DE-Chirp3-HD-Charon", "rate": 0.9},
        "en": voices_b["en"],
    }
    cache_c = AudioCache(cache_dir, voices_c)
    _, synth_c = cache_c.get_or_create_segments(step, speaker)
    assert synth_c == 1
    assert speaker.calls[-1] == (("de", "Der Hund."),)


def test_key_normalizes_whitespace_and_ignores_dict_order() -> None:
    assert normalize_segment_text("  Ich   sehe\n den\tHund. ") == "Ich sehe den Hund."
    k1 = segment_cache_key("de", "Ich  sehe  den Hund.", {"a": 1, "b": 2})
    k2 = segment_cache_key("de", "  Ich sehe den Hund. ", {"b": 2, "a": 1})
    assert k1 == k2


def test_voice_settings_change_the_configuration() -> None:
    base = Settings(_env_file=None)
    other_voice = Settings(_env_file=None, google_tts_voice_en="en-US-Chirp3-HD-Kore")
    rate = Settings(_env_file=None, google_tts_speaking_rate=1.2)
    configs = [voice_configuration(s) for s in (base, other_voice, rate)]
    en_keys = {segment_cache_key("en", "hello", c["en"]) for c in configs}
    de_keys = {segment_cache_key("de", "hallo", c["de"]) for c in configs}
    assert len(en_keys) == 3
    assert len(de_keys) == 2  # a new English voice leaves the German key alone, a new rate not


def test_concurrent_same_key_synthesises_once(tmp_path: Path) -> None:
    usage = TtsUsageLog(tmp_path / "usage.jsonl")
    cache = AudioCache(tmp_path / "cache", VOICES, usage_log=usage)
    speaker = FakeSpeaker(delay_s=0.15)
    segment = [SpeechSegment(language="de", text="Guten Morgen.")]

    paths: list[Path] = []
    lock = threading.Lock()

    def worker() -> None:
        p, _ = cache.get_or_create_segments(segment, speaker)
        with lock:
            paths.append(p)

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert len(speaker.calls) == 1
    assert len(set(paths)) == 1
    assert usage.summarize().today.total_chars == len("Guten Morgen.")


def test_failed_synthesis_leaves_no_file_or_usage_and_can_be_retried(tmp_path: Path) -> None:
    usage = TtsUsageLog(tmp_path / "usage.jsonl")
    cache = AudioCache(tmp_path / "cache", VOICES, usage_log=usage)

    def boom(_seg: SpeechSegment) -> AudioClip:
        raise RuntimeError("down")

    with pytest.raises(RuntimeError):
        cache.get_or_create_segment("de", "Hallo", boom)
    assert not (tmp_path / "cache").exists() or list((tmp_path / "cache").iterdir()) == []
    assert usage.summarize().today.total_chars == 0

    path, missed = cache.get_or_create_segment("de", "Hallo", tone)
    assert path.exists()
    assert missed is True
    assert usage.summarize().today.total_chars == 5


def test_usage_summary_splits_today_and_month_by_backend() -> None:
    now = datetime(2026, 12, 9, 15, 0, tzinfo=UTC)
    lines = [
        json.dumps({"ts": "2026-12-09T10:00:00Z", "backend": "google", "lang": "de", "chars": 20}),
        json.dumps({"ts": "2026-12-09T11:00:00Z", "backend": "legacy", "lang": "en", "chars": 15}),
        json.dumps({"ts": "2026-12-02T09:00:00Z", "backend": "google", "lang": "de", "chars": 100}),
        json.dumps({"ts": "2026-11-30T23:59:00Z", "backend": "google", "lang": "de", "chars": 500}),
        "not valid json",
        "",
    ]
    summary = summarize_usage_lines(lines, now)
    assert summary.today.total_chars == 35
    assert summary.today.by_backend == {"google": 20, "legacy": 15}
    assert summary.month.total_chars == 135
    assert summary.month.by_backend == {"google": 120, "legacy": 15}
