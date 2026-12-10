import asyncio
import sys
from pathlib import Path

import numpy as np
import pytest

from app.adapters.audio.wav import encode_wav_bytes
from app.domain.conductor import TUTOR_TURN_PROMPT_ID, TutorTurnReply
from app.main import create_app
from app.ports.speech import STT_SAMPLE_RATE, AudioClip
from app.settings import REPO_ROOT, Settings
from tests.fakes.llm import FakeLLMClient
from tests.fakes.speech import FakeCandidateScorer, FakeSpeaker, FakeSpeechToText

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from live_roundtrip import (
    RunOptions,
    TurnResult,
    format_header,
    format_row,
    format_summary,
    measure_turns,
    parse_sse_text,
    prepare_database,
    result_from_events,
    summarize,
)

SSE_BODY = (
    'event: transcript\\ndata: {"text": "Ich habe ein Hund.", "stt_ms": 640, "check_ms": 410}\\n\\n'
    'event: delta\\ndata: {"text": "Not"}\\n\\n'
    'event: actions\\ndata: {"evaluation": {"checked_by": "phoneme", "kind": "incorrect"}}\\n\\n'
    'event: done\\ndata: {"used_fallback": false, "timings_ms": '
    '{"stt": 640, "check": 410, "evaluate": 2, "first_delta": 1700.5, "total": 2400}}\\n\\n'
).replace("\\n", "\n")


def test_sse_body_is_parsed_into_events() -> None:
    events = parse_sse_text(SSE_BODY)
    assert [name for name, _ in events] == ["transcript", "delta", "actions", "done"]
    assert events[0][1]["text"] == "Ich habe ein Hund."


def test_result_reads_timings_and_checked_by() -> None:
    result = result_from_events(parse_sse_text(SSE_BODY))
    assert result.problem is None
    assert result.checked_by == "phoneme"
    assert result.timings_ms["first_delta"] == 1700.5
    assert result.transcript_ms == 640  # the later of stt (640) and check (410)
    assert result.column("first_sentence") is None


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ('event: error\ndata: {"detail": "boom"}\n\n', "error event: boom"),
        ("event: no_speech\ndata: {}\n\n", "no speech recognised in the clip"),
        (
            'event: done\ndata: {"used_fallback": true, "timings_ms": {}}\n\n',
            "the tutor fell back to a scripted line",
        ),
        ("event: delta\ndata: {}\n\n", "the stream ended without a done event"),
    ],
)
def test_error_no_speech_fallback_and_truncated_streams_are_problems(
    body: str, expected: str
) -> None:
    assert result_from_events(parse_sse_text(body)).problem == expected


def test_summary_uses_only_turns_that_measured_the_column() -> None:
    results = [
        TurnResult({"total": 100.0, "check": 10.0}, "phoneme", "", None),
        TurnResult({"total": 300.0}, "code", "", None),
        TurnResult({"total": 200.0}, "code", "", None),
    ]
    assert summarize(results, "total") == (200.0, 300.0)
    assert summarize(results, "check") == (10.0, 10.0)
    assert summarize(results, "first_sentence") is None
    median, worst = format_summary(results)
    assert median.startswith("median") and median.rstrip().endswith("200")
    assert worst.startswith("worst") and worst.rstrip().endswith("300")


def test_row_and_header_show_the_tts_column_only_when_asked() -> None:
    result = TurnResult({"total": 2400.0}, "phoneme", "", None, tts_ms=380.0)
    assert "tts ms" in format_header(True)
    assert "tts ms" not in format_header(False)
    assert format_row("1", result, True).rstrip().endswith("380  phoneme")
    assert format_row("1", result, False).rstrip().endswith("phoneme")


def test_measure_turns_drives_the_app_in_process_with_fakes(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'roundtrip.db'}"
    prepare_database(db_url, REPO_ROOT / "content")
    settings = Settings(
        _env_file=None,
        database_url=db_url,
        drill_checker="phoneme",
        audio_cache_dir=tmp_path / "audio",
        tts_usage_log_path=tmp_path / "tts-usage.jsonl",
        frontend_dist_dir=tmp_path / "no-dist",
    )
    llm = FakeLLMClient({TUTOR_TURN_PROMPT_ID: TutorTurnReply(say="Let us go on.", actions=())})
    app = create_app(
        settings,
        speaker_factory=lambda _s: FakeSpeaker(),
        stt_factory=lambda _s: FakeSpeechToText("Ich habe ein Hund."),
        llm_factory=lambda _s: llm,
        live_llm_factory=lambda _s: llm,
        drill_scorer_factory=lambda _s: FakeCandidateScorer("Ich habe einen Hund."),
    )
    wav = encode_wav_bytes(
        AudioClip(np.zeros(STT_SAMPLE_RATE // 2, dtype=np.float32), STT_SAMPLE_RATE)
    )

    results = asyncio.run(
        measure_turns(app, settings, RunOptions(clip_bytes=wav, turns=2, with_tts=True))
    )

    assert len(results) == 2
    assert all(r.problem is None for r in results)
    assert all(r.checked_by == "phoneme" for r in results)
    assert all({"stt", "check", "evaluate", "total"} <= set(r.timings_ms) for r in results)
    assert all(r.tts_ms is not None for r in results)
