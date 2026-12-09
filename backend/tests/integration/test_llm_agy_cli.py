"""One real call through the Antigravity CLI (uses Antigravity plan quota)."""

import asyncio
import shutil

import pytest

from app.adapters.llm.factory import create_llm
from app.domain.latency_probe import Article, NounFacts
from app.settings import get_settings

pytestmark = pytest.mark.integration


def test_latency_probe_returns_validated_noun_facts() -> None:
    settings = get_settings().model_copy(update={"llm_backend": "agy"})
    if shutil.which(settings.agy_command) is None:
        pytest.skip(f"{settings.agy_command!r} not found on PATH")
    llm = create_llm(settings)
    facts = asyncio.run(llm.generate("latency_probe", {"noun": "Hund"}, NounFacts))
    assert facts.article is Article.DER
    assert facts.plural == "Hunde"
