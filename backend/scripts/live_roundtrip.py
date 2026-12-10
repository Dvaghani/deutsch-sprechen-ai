"""Measure the server side of a spoken live-lesson turn with the real STT, drill checker and LLM.

A throw-away SQLite database in a temporary folder is migrated and loaded with ``content/``, so
the learner's real data is never touched. The app is started in-process (its real lifespan loads
the configured speech-to-text model and the phoneme checker) and ``POST .../turn-audio`` is called
once per turn with the same WAV. Every turn starts a fresh session jumped to ``--phase`` (default
``drill``, item 1), by saving that phase into the temporary database after the session is created,
so each turn grades the same item. It uses the configured live LLM (plan usage, or billed for
``gemini_vertex``), and with ``--tts`` also Google text-to-speech (billed).

Not measured here, because they happen in the browser: the end-of-turn wait of the voice activity
detector (``VAD_REDEMPTION_MS`` = 1200 ms in ``frontend/src/audio/speechCapture.ts``), the upload,
and decoding and starting the tutor's audio.
"""

import argparse
import asyncio
import json
import logging
import statistics
import sys
import tempfile
import time
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, get_args

import httpx2
from alembic import command
from alembic.config import Config
from fastapi import FastAPI

from app.adapters.content.loader import load_content
from app.adapters.db.engine import SessionFactory, create_db_engine, session_scope
from app.adapters.db.repositories import SqlLiveSessionRepository
from app.domain.conductor import LivePhase
from app.domain.speech_markup import parse_speech_markup
from app.main import create_app
from app.settings import REPO_ROOT, Settings, get_settings

DEFAULT_LESSON = "A1-akk-01"
DEFAULT_PHASE: LivePhase = "drill"
DEFAULT_TURNS = 3
BROWSER_NOTE = (
    "Not measured here (browser side): VAD end-of-turn wait VAD_REDEMPTION_MS = 1200 ms "
    "(frontend/src/audio/speechCapture.ts), the upload, and audio decode and playback start."
)
COLUMNS = ("transcript", "stt", "check", "evaluate", "first_delta", "first_sentence", "total")


@dataclass(frozen=True)
class RunOptions:
    clip_bytes: bytes
    lesson: str = DEFAULT_LESSON
    phase: LivePhase = DEFAULT_PHASE
    turns: int = DEFAULT_TURNS
    with_tts: bool = False
    timeout_s: float = 120.0


@dataclass(frozen=True)
class TurnResult:
    """One measured turn. Times are milliseconds from the start of the server's handling."""

    timings_ms: dict[str, float]
    checked_by: str
    transcript: str
    problem: str | None  # an error event, a scripted fallback or a non-200 answer
    tts_ms: float | None = None

    @property
    def transcript_ms(self) -> float | None:
        """When the transcript event could be sent: after both the STT and the checker finished."""
        stt = self.timings_ms.get("stt")
        if stt is None:
            return None
        return max(stt, self.timings_ms.get("check", 0.0))

    def column(self, name: str) -> float | None:
        return self.transcript_ms if name == "transcript" else self.timings_ms.get(name)


def parse_sse_text(text: str) -> list[tuple[str, dict[str, Any]]]:
    """The ``(event, data)`` pairs of a complete Server-Sent Events body."""
    events: list[tuple[str, dict[str, Any]]] = []
    for block in text.split("\n\n"):
        name = "message"
        data: list[str] = []
        for line in block.splitlines():
            if line.startswith("event:"):
                name = line.removeprefix("event:").strip()
            elif line.startswith("data:"):
                data.append(line.removeprefix("data:").strip())
        if data:
            events.append((name, json.loads("\n".join(data))))
    return events


def result_from_events(events: Sequence[tuple[str, dict[str, Any]]]) -> TurnResult:
    """Read the timings, evaluation and any problem out of one turn's events."""
    by_name = {name: payload for name, payload in events}
    transcript = str(by_name.get("transcript", {}).get("text", ""))
    problem: str | None = None
    if "error" in by_name:
        problem = f"error event: {by_name['error'].get('detail')}"
    elif "no_speech" in by_name:
        problem = "no speech recognised in the clip"
    elif "done" not in by_name:
        problem = "the stream ended without a done event"
    elif by_name["done"].get("used_fallback"):
        problem = "the tutor fell back to a scripted line"
    evaluation = by_name.get("actions", {}).get("evaluation") or {}
    done = by_name.get("done", {})
    return TurnResult(
        timings_ms={k: float(v) for k, v in done.get("timings_ms", {}).items()},
        checked_by=str(evaluation.get("checked_by", "-")),
        transcript=transcript,
        problem=problem,
    )


def format_ms(value: float | None) -> str:
    return "-" if value is None else f"{value:.0f}"


def _cells(values: Sequence[float | None]) -> str:
    return " ".join(f"{format_ms(v):>14}" for v in values)


def format_header(with_tts: bool) -> str:
    names = " ".join(f"{name + ' ms':>14}" for name in COLUMNS)
    tts = f" {'tts ms':>9}" if with_tts else ""
    return f"{'turn':<8}{names}{tts}  checked_by"


def format_row(label: str, result: TurnResult, with_tts: bool) -> str:
    tts = f" {format_ms(result.tts_ms):>9}" if with_tts else ""
    return f"{label:<8}{_cells([result.column(n) for n in COLUMNS])}{tts}  {result.checked_by}"


def summarize(results: Sequence[TurnResult], name: str) -> tuple[float, float] | None:
    """Median and worst of one column over the turns that measured it."""
    values = [v for r in results if (v := r.column(name)) is not None]
    return (statistics.median(values), max(values)) if values else None


def format_summary(results: Sequence[TurnResult]) -> list[str]:
    """Median and worst rows, aligned under the turn table's time columns."""
    rows: list[str] = []
    for label, index in (("median", 0), ("worst", 1)):
        stats = [summarize(results, name) for name in COLUMNS]
        rows.append(f"{label:<8}{_cells([s[index] if s else None for s in stats])}")
    return rows


def prepare_database(db_url: str, content_dir: Path) -> None:
    """Create the schema in a fresh database and load ``content_dir`` into it."""
    cfg = Config(str(REPO_ROOT / "backend" / "alembic.ini"))
    cfg.set_main_option("script_location", str(REPO_ROOT / "backend" / "migrations"))
    cfg.set_main_option("sqlalchemy.url", db_url.replace("%", "%%"))
    command.upgrade(cfg, "head")
    engine = create_db_engine(db_url)
    try:
        load_content(content_dir, engine)
    finally:
        engine.dispose()


def _jump_to_phase(
    factory: SessionFactory, learner_id: str, session_id: str, phase: LivePhase
) -> None:
    with session_scope(factory) as session:
        repo = SqlLiveSessionRepository(session)
        state = repo.get(learner_id, session_id)
        if state is None:
            raise RuntimeError(f"session {session_id} vanished")
        repo.save(
            learner_id,
            state.model_copy(update={"phase": phase, "item_index": 0}),
            datetime.now(UTC),
        )


async def _time_first_sentence(app: FastAPI, markup: str) -> float | None:
    """Milliseconds to synthesise the first tutor sentence with the app's speaker (billed)."""
    speaker = app.state.audio_runtime.state.speaker
    if speaker is None:
        print("  tts: no speaker available (Google credentials?)")
        return None
    segments = parse_speech_markup(markup)
    started = time.perf_counter()
    await asyncio.to_thread(speaker.speak, segments)
    return (time.perf_counter() - started) * 1000


async def _one_turn(
    app: FastAPI, client: httpx2.AsyncClient, settings: Settings, options: RunOptions
) -> TurnResult:
    started = await client.post("/api/live/sessions", json={"lesson_id": options.lesson})
    started.raise_for_status()
    session_id = started.json()["session_id"]
    _jump_to_phase(app.state.session_factory, settings.learner_id, session_id, options.phase)
    response = await client.post(
        f"/api/live/sessions/{session_id}/turn-audio",
        files={"file": ("answer.wav", options.clip_bytes, "audio/wav")},
        timeout=options.timeout_s,
    )
    if response.status_code != 200:
        return TurnResult({}, "-", "", f"HTTP {response.status_code}: {response.text[:200]}")
    events = parse_sse_text(response.text)
    result = result_from_events(events)
    first_sentence = next((p["markup"] for n, p in events if n == "sentence"), None)
    if options.with_tts and first_sentence is not None:
        result = replace(result, tts_ms=await _time_first_sentence(app, first_sentence))
    return result


async def measure_turns(app: FastAPI, settings: Settings, options: RunOptions) -> list[TurnResult]:
    """Run the app's lifespan and ``options.turns`` spoken turns against it, printing each."""
    results: list[TurnResult] = []
    async with app.router.lifespan_context(app):
        transport = httpx2.ASGITransport(app=app)
        async with httpx2.AsyncClient(transport=transport, base_url="http://roundtrip") as client:
            print(format_header(options.with_tts))
            for index in range(options.turns):
                result = await _one_turn(app, client, settings, options)
                results.append(result)
                print(format_row(str(index + 1), result, options.with_tts))
                if result.problem:
                    print(f"        PROBLEM: {result.problem}")
    return results


async def main(options: RunOptions) -> int:
    base = get_settings()
    print(
        f"STT {base.stt_backend} (the saved audio settings may override it), drill checker "
        f"{base.drill_checker}, live LLM {base.live_llm_backend}, lesson {options.lesson}, "
        f"phase {options.phase}, {options.turns} turns"
    )
    if options.with_tts:
        print("WARNING: --tts synthesises the first tutor sentence with Google (billed).")
    with tempfile.TemporaryDirectory(prefix="live-roundtrip-") as tmp:
        db_url = f"sqlite:///{Path(tmp) / 'roundtrip.db'}"
        prepare_database(db_url, base.content_dir)
        settings = base.model_copy(update={"database_url": db_url})
        results = await measure_turns(create_app(settings), settings, options)
    print()
    for line in format_summary(results):
        print(line)
    print(BROWSER_NOTE)
    failed = sum(1 for r in results if r.problem)
    print(f"{len(results) - failed} turns ok, {failed} with problems")
    return 1 if failed else 0


def parse_args(argv: Sequence[str] | None) -> RunOptions:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("--clip", type=Path, required=True, help="16 kHz mono WAV of the answer")
    parser.add_argument("--lesson", default=DEFAULT_LESSON, help=f"default {DEFAULT_LESSON}")
    parser.add_argument(
        "--phase", choices=get_args(LivePhase), default=DEFAULT_PHASE, help="phase to jump to"
    )
    parser.add_argument("--turns", type=int, default=DEFAULT_TURNS)
    parser.add_argument("--timeout-s", type=float, default=120.0, help="per-turn HTTP timeout")
    parser.add_argument("--tts", action="store_true", help="also time the first sentence (billed)")
    args = parser.parse_args(argv)
    if args.turns < 1:
        parser.error("--turns must be at least 1")
    if not args.clip.is_file():
        parser.error(f"--clip {args.clip} is not a file")
    return RunOptions(
        clip_bytes=args.clip.read_bytes(),
        lesson=args.lesson,
        phase=args.phase,
        turns=args.turns,
        with_tts=args.tts,
        timeout_s=args.timeout_s,
    )


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    sys.exit(asyncio.run(main(parse_args(sys.argv[1:]))))
