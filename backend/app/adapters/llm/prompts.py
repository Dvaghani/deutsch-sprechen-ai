"""Load prompt files from a directory."""

from pathlib import Path

from app.domain.prompts import PromptTemplate, parse_prompt, validate_prompt_id
from app.ports.llm import PromptFormatError, PromptNotFoundError

PROMPT_SUFFIX = ".md"


class FilePromptLoader:
    def __init__(self, prompts_dir: Path) -> None:
        self._prompts_dir = prompts_dir

    def load(self, prompt_id: str) -> PromptTemplate:
        path = self._prompts_dir / f"{validate_prompt_id(prompt_id)}{PROMPT_SUFFIX}"
        try:
            text = path.read_text(encoding="utf-8")
        except FileNotFoundError as exc:
            raise PromptNotFoundError(f"No prompt file for {prompt_id!r} at {path}") from exc
        except (OSError, UnicodeDecodeError) as exc:
            raise PromptFormatError(f"Cannot read prompt file {path}: {exc}") from exc
        return parse_prompt(prompt_id, text)
