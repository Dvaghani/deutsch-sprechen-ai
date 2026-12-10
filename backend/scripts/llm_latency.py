"""Measure the delay of LLM calls through the configured backend (real calls, plan usage)."""

import argparse
import asyncio
import logging
import statistics
import sys
import time
from typing import get_args

from app.adapters.llm.factory import create_llm
from app.domain.latency_probe import NounFacts
from app.ports.llm import AsyncCloseable, LLMClient, LLMError
from app.settings import LlmBackend, Settings, get_settings

DEFAULT_CALLS = 5
PROBE_PROMPT_ID = "latency_probe"
PROBE_NOUNS = ("Hund", "Haus", "Katze", "Buch", "Tisch", "Auto", "Frau", "Kind")


async def time_calls(llm: LLMClient, calls: int) -> list[float]:
    """Run ``calls`` sequential probe calls; print each; return latencies of the successful ones."""
    latencies: list[float] = []
    for index in range(calls):
        noun = PROBE_NOUNS[index % len(PROBE_NOUNS)]
        started = time.perf_counter()
        try:
            facts = await llm.generate(PROBE_PROMPT_ID, {"noun": noun}, NounFacts)
        except LLMError as exc:
            elapsed = time.perf_counter() - started
            print(f"  call {index + 1}: {elapsed:.2f} s  FAILED  {type(exc).__name__}: {exc}")
            continue
        elapsed = time.perf_counter() - started
        latencies.append(elapsed)
        print(
            f"  call {index + 1}: {elapsed:.2f} s  ok  "
            f"{noun} -> {facts.article.value} {facts.noun}, plural {facts.plural}"
        )
    return latencies


MODEL_FIELDS: dict[str, str] = {"agy": "agy_model", "groq": "groq_model"}


def apply_overrides(settings: Settings, backend: LlmBackend | None, model: str | None) -> Settings:
    """Return settings with the chosen backend, and ``model`` set on that backend's model field."""
    updates: dict[str, str] = {}
    if backend:
        updates["llm_backend"] = backend
    selected = backend or settings.llm_backend
    if model:
        updates[MODEL_FIELDS.get(selected, "llm_model")] = model
    return settings.model_copy(update=updates)


def active_model(settings: Settings) -> str:
    return str(getattr(settings, MODEL_FIELDS.get(settings.llm_backend, "llm_model")))


async def main(args: argparse.Namespace) -> int:
    settings = apply_overrides(get_settings(), args.backend, args.model)
    model = active_model(settings)
    llm = create_llm(settings)
    print(f"LLM backend {settings.llm_backend}, model {model}, {args.calls} calls")
    try:
        latencies = await time_calls(llm, args.calls)
    finally:
        if isinstance(llm, AsyncCloseable):
            await llm.aclose()
    failed = args.calls - len(latencies)
    if latencies:
        print(
            f"median {statistics.median(latencies):.2f} s, worst {max(latencies):.2f} s "
            f"(model {model}, {len(latencies)} ok, {failed} failed)"
        )
    else:
        print(f"all {failed} calls failed")
    return 1 if failed else 0


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--calls", type=int, default=DEFAULT_CALLS, help="number of calls")
    parser.add_argument(
        "--backend",
        choices=get_args(LlmBackend),
        help="override TUTOR_LLM_BACKEND (default: from settings)",
    )
    parser.add_argument(
        "--model",
        help="model for the chosen backend, overriding TUTOR_LLM_MODEL, TUTOR_AGY_MODEL or "
        "TUTOR_GROQ_MODEL (e.g. haiku, sonnet, opus for claude_code; gemini-4-neon-low for agy; "
        "openai/gpt-oss-120b for groq)",
    )
    args = parser.parse_args(argv)
    if args.calls < 1:
        parser.error("--calls must be at least 1")
    return args


if __name__ == "__main__":
    logging.basicConfig(
        level=get_settings().log_level, format="%(levelname)s %(name)s: %(message)s"
    )
    sys.exit(asyncio.run(main(parse_args(sys.argv[1:]))))
