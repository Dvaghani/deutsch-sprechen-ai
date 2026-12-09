"""Measure the delay of LLM calls through the configured backend (real calls, Pro plan usage)."""

import argparse
import asyncio
import logging
import statistics
import sys
import time

from app.adapters.llm.factory import create_llm
from app.domain.latency_probe import NounFacts
from app.ports.llm import LLMClient, LLMError
from app.settings import get_settings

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


async def main(args: argparse.Namespace) -> int:
    settings = get_settings()
    if args.model:
        settings = settings.model_copy(update={"llm_model": args.model})
    llm = create_llm(settings)
    print(f"LLM backend {settings.llm_backend}, model {settings.llm_model}, {args.calls} calls")
    latencies = await time_calls(llm, args.calls)
    failed = args.calls - len(latencies)
    if latencies:
        print(
            f"median {statistics.median(latencies):.2f} s, worst {max(latencies):.2f} s "
            f"(model {settings.llm_model}, {len(latencies)} ok, {failed} failed)"
        )
    else:
        print(f"all {failed} calls failed")
    return 1 if failed else 0


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--calls", type=int, default=DEFAULT_CALLS, help="number of calls")
    parser.add_argument("--model", help="override TUTOR_LLM_MODEL (e.g. haiku, sonnet, opus)")
    args = parser.parse_args(argv)
    if args.calls < 1:
        parser.error("--calls must be at least 1")
    return args


if __name__ == "__main__":
    logging.basicConfig(
        level=get_settings().log_level, format="%(levelname)s %(name)s: %(message)s"
    )
    sys.exit(asyncio.run(main(parse_args(sys.argv[1:]))))
