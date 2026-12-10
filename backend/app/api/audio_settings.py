"""Audio settings endpoints (``GET`` and ``PUT /api/audio-settings``).

``PUT`` is a plain ``def`` so FastAPI runs it in the thread pool: loading a speech model never
blocks the event loop.
"""

from fastapi import APIRouter, HTTPException

from app.adapters.audio.runtime import (
    AudioRuntime,
    SwitchFailedError,
    SwitchInProgressError,
    UnavailableChoiceError,
    UnknownChoiceError,
)
from app.api.deps import AudioRuntimeDep, LiveLlmChoicesDep, SettingsDep
from app.domain.audio_settings import (
    AudioChoicesUpdate,
    AudioSettingsView,
    LlmModelOption,
    LlmSettingsView,
)
from app.ports.llm import LlmChoices
from app.settings import Settings

router = APIRouter(prefix="/api/audio-settings", tags=["speech"])

PUBLIC_SETTINGS_LOCKED_DETAIL = "Voice and speech settings are fixed on the public site."


def _full_view(
    runtime: AudioRuntime, settings: Settings, llm_choices: LlmChoices | None
) -> AudioSettingsView:
    llm = (
        LlmSettingsView(
            default=llm_choices.default_id,
            options=[LlmModelOption(value=o.value, label=o.label) for o in llm_choices.options()],
        )
        if llm_choices is not None
        else LlmSettingsView()
    )
    return runtime.view().model_copy(update={"public_mode": settings.public_mode, "llm": llm})


@router.get("", response_model=AudioSettingsView)
def get_audio_settings(
    runtime: AudioRuntimeDep, settings: SettingsDep, llm_choices: LiveLlmChoicesDep
) -> AudioSettingsView:
    return _full_view(runtime, settings, llm_choices)


@router.put("", response_model=AudioSettingsView)
def put_audio_settings(
    body: AudioChoicesUpdate,
    runtime: AudioRuntimeDep,
    settings: SettingsDep,
    llm_choices: LiveLlmChoicesDep,
) -> AudioSettingsView:
    if settings.public_mode:
        raise HTTPException(status_code=403, detail=PUBLIC_SETTINGS_LOCKED_DETAIL)
    try:
        runtime.apply(body)
    except UnknownChoiceError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except (UnavailableChoiceError, SwitchInProgressError) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except SwitchFailedError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return _full_view(runtime, settings, llm_choices)
