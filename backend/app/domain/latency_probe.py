"""Response model of the ``latency_probe`` prompt: a tiny task for timing LLM calls."""

from enum import StrEnum

from pydantic import BaseModel


class Article(StrEnum):
    DER = "der"
    DIE = "die"
    DAS = "das"


class NounFacts(BaseModel):
    noun: str
    article: Article
    plural: str
