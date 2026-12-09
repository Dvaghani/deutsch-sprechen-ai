"""A fake ``LLMClient`` for tests of code that uses the port."""

from collections.abc import Mapping
from dataclasses import dataclass, field

from pydantic import BaseModel

from app.ports.llm import LLMCallError, ResponseT


@dataclass(frozen=True)
class RecordedCall:
    prompt_id: str
    variables: Mapping[str, str]
    response_model: type[BaseModel]


@dataclass
class FakeLLMClient:
    """Returns canned responses keyed by prompt id and records every call."""

    responses: Mapping[str, BaseModel]
    calls: list[RecordedCall] = field(default_factory=list)

    async def generate(
        self,
        prompt_id: str,
        variables: Mapping[str, str],
        response_model: type[ResponseT],
    ) -> ResponseT:
        self.calls.append(RecordedCall(prompt_id, dict(variables), response_model))
        canned = self.responses.get(prompt_id)
        if canned is None:
            raise LLMCallError(f"FakeLLMClient has no canned response for {prompt_id!r}")
        # Re-validate so a wrongly shaped canned response fails like a real one would.
        return response_model.model_validate(canned.model_dump())
