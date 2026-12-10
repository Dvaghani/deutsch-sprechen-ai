"""A fake ``LLMClient`` for tests of code that uses the port."""

from collections.abc import AsyncIterator, Callable, Mapping, Sequence
from dataclasses import dataclass, field

from pydantic import BaseModel

from app.ports.llm import LLMCallError, LLMStreamEvent, ResponseT

ResponseProvider = BaseModel | Sequence[BaseModel] | Callable[[Mapping[str, str]], BaseModel]


@dataclass(frozen=True)
class RecordedCall:
    prompt_id: str
    variables: Mapping[str, str]
    response_model: type[BaseModel]


@dataclass
class FakeLLMClient:
    """Returns canned responses keyed by prompt id and records every call.

    Each entry in ``responses`` may be a single model (reused on every call), a sequence of models
    (consumed in order, repeating the last if called more times), or a callable taking variables.
    """

    responses: Mapping[str, ResponseProvider]
    calls: list[RecordedCall] = field(default_factory=list)
    stream_chunk_size: int = 12
    _counts: dict[str, int] = field(default_factory=dict, init=False, repr=False)

    def _resolve(
        self,
        prompt_id: str,
        variables: Mapping[str, str],
        response_model: type[ResponseT],
    ) -> ResponseT:
        self.calls.append(RecordedCall(prompt_id, dict(variables), response_model))
        provider = self.responses.get(prompt_id)
        if provider is None:
            raise LLMCallError(f"FakeLLMClient has no canned response for {prompt_id!r}")
        if isinstance(provider, BaseModel):
            canned: BaseModel = provider
        elif callable(provider):
            canned = provider(variables)
        else:
            if not provider:
                raise LLMCallError(f"FakeLLMClient has an empty response list for {prompt_id!r}")
            idx = self._counts.get(prompt_id, 0)
            self._counts[prompt_id] = idx + 1
            canned = provider[min(idx, len(provider) - 1)]
        # Re-validate so a wrongly shaped canned response fails like a real one would.
        return response_model.model_validate(canned.model_dump())

    async def generate(
        self,
        prompt_id: str,
        variables: Mapping[str, str],
        response_model: type[ResponseT],
    ) -> ResponseT:
        return self._resolve(prompt_id, variables, response_model)

    async def generate_stream(
        self,
        prompt_id: str,
        variables: Mapping[str, str],
        response_model: type[ResponseT],
        *,
        stream_field: str | None = None,
    ) -> AsyncIterator[LLMStreamEvent[ResponseT]]:
        result = self._resolve(prompt_id, variables, response_model)
        if stream_field is not None:
            raw_field = getattr(result, stream_field, None)
            text = raw_field if isinstance(raw_field, str) else ""
        else:
            text = result.model_dump_json()
        step = max(1, self.stream_chunk_size)
        for start in range(0, len(text), step):
            yield LLMStreamEvent(text_delta=text[start : start + step])
        yield LLMStreamEvent(final=result)
