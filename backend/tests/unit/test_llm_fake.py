import asyncio

import pytest
from pydantic import BaseModel

from app.domain.latency_probe import Article, NounFacts
from app.ports.llm import LLMCallError, LLMClient
from tests.fakes.llm import FakeLLMClient


class Unrelated(BaseModel):
    x: int


async def ask(llm: LLMClient, noun: str) -> NounFacts:
    return await llm.generate("latency_probe", {"noun": noun}, NounFacts)


def test_fake_satisfies_the_port_and_returns_canned_response() -> None:
    fake = FakeLLMClient(
        {"latency_probe": NounFacts(noun="Hund", article=Article.DER, plural="Hunde")}
    )
    facts = asyncio.run(ask(fake, "Hund"))
    assert facts.plural == "Hunde"
    assert fake.calls[0].prompt_id == "latency_probe"
    assert fake.calls[0].variables == {"noun": "Hund"}


def test_fake_raises_for_unknown_prompt() -> None:
    with pytest.raises(LLMCallError):
        asyncio.run(FakeLLMClient({}).generate("nope", {}, Unrelated))


def test_fake_rejects_canned_response_of_wrong_shape() -> None:
    fake = FakeLLMClient({"latency_probe": Unrelated(x=1)})
    with pytest.raises(ValueError, match="noun"):
        asyncio.run(ask(fake, "Hund"))
