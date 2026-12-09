"""Prompt file format: a ``version: N`` first line, then a template with ``{{name}}`` slots.

Pure logic, no I/O. Loading files is the job of ``app.adapters.llm.prompts``.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass

from app.ports.llm import PromptFormatError

PROMPT_ID_PATTERN = re.compile(r"[a-z][a-z0-9_]{0,63}")
_VERSION_LINE = re.compile(r"version: ([1-9][0-9]*)")
_PLACEHOLDER = re.compile(r"\{\{([a-z][a-z0-9_]*)\}\}")


def validate_prompt_id(prompt_id: str) -> str:
    """Return ``prompt_id`` if it is a safe file stem; raise ``PromptFormatError`` otherwise."""
    if not PROMPT_ID_PATTERN.fullmatch(prompt_id):
        raise PromptFormatError(
            f"Invalid prompt id {prompt_id!r}: use lowercase letters, digits and underscores, "
            "starting with a letter (max 64 characters)"
        )
    return prompt_id


@dataclass(frozen=True)
class PromptTemplate:
    prompt_id: str
    version: int
    body: str

    @property
    def placeholders(self) -> frozenset[str]:
        return frozenset(_PLACEHOLDER.findall(self.body))

    def render(self, variables: Mapping[str, str]) -> str:
        """Fill every ``{{name}}`` slot. Missing and unused variables are errors."""
        slots = self.placeholders
        missing = slots - variables.keys()
        unused = variables.keys() - slots
        if missing:
            raise PromptFormatError(
                f"Prompt {self.prompt_id!r} is missing variables: {sorted(missing)}"
            )
        if unused:
            raise PromptFormatError(
                f"Prompt {self.prompt_id!r} has unused variables: {sorted(unused)}"
            )
        # One pass, so a value that itself contains "{{x}}" is never expanded again.
        return _PLACEHOLDER.sub(lambda match: variables[match.group(1)], self.body)


def parse_prompt(prompt_id: str, text: str) -> PromptTemplate:
    """Split prompt file text into version and body; raise ``PromptFormatError`` if malformed."""
    validate_prompt_id(prompt_id)
    first_line, _, rest = text.partition("\n")
    match = _VERSION_LINE.fullmatch(first_line.rstrip("\r"))
    if match is None:
        raise PromptFormatError(
            f"Prompt {prompt_id!r} must start with a line 'version: <positive integer>'"
        )
    body = rest.strip()
    if not body:
        raise PromptFormatError(f"Prompt {prompt_id!r} has no text after the version line")
    return PromptTemplate(prompt_id=prompt_id, version=int(match.group(1)), body=body)
