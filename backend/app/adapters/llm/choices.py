"""The live tutor's selectable models: allow-list, labels and one client per model."""

import logging

from app.adapters.llm.factory import build_backend, configured_model
from app.ports.llm import LlmChoices
from app.settings import LlmBackend, Settings

logger = logging.getLogger(__name__)

# Human labels for the model picker; an id missing here is shown as itself.
MODEL_LABELS: dict[str, str] = {
    "qwen/qwen3.8-27b": "Qwen 3.8 27B",
    "openai/gpt-oss-120b": "GPT-OSS 120B",
    "openai/gpt-oss-20b": "GPT-OSS 20B",
    "sonnet": "Claude Sonnet",
    "haiku": "Claude Haiku",
    "opus": "Claude Opus",
}

_DEFAULT_MODELS: dict[LlmBackend, tuple[str, ...]] = {
    "groq": ("qwen/qwen3.8-27b", "openai/gpt-oss-120b", "openai/gpt-oss-20b"),
    "claude_code": ("sonnet", "haiku", "opus"),
}


def live_model_ids(settings: Settings) -> list[str]:
    """The allowed live models, the configured one first (added when the list lacks it)."""
    backend = settings.live_llm_backend
    default = configured_model(backend, settings)
    allowed = (
        list(settings.live_llm_models)
        if settings.live_llm_models is not None
        else list(_DEFAULT_MODELS.get(backend, ()))
    )
    return [default, *(model for model in allowed if model != default)]


def create_live_llm_choices(settings: Settings) -> LlmChoices:
    """Build one live client per allowed model. Blocking; call once at startup."""
    backend = settings.live_llm_backend
    ids = live_model_ids(settings)
    clients = {model: build_backend(backend, settings, model) for model in ids}
    logger.info("Live tutor models: %s (default %s)", ", ".join(ids), ids[0])
    return LlmChoices(clients, MODEL_LABELS, ids[0])
