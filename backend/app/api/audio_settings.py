"""Audio settings endpoints (``GET`` and ``PUT /api/audio-settings``).

``PUT`` is a plain ``def`` so FastAPI runs it in the thread pool: loading a speech model never
blocks the event loop.
"""

from fastapi import APIRouter, HTTPException

from app.adapters.audio.runtime import (
    SwitchFailedError,
    SwitchInProgressError,
    UnavailableChoiceError,
    UnknownChoiceError,
)
from app.api.deps import AudioRuntimeDep
from app.domain.audio_settings import AudioChoicesUpdate, AudioSettingsView

router = APIRouter(prefix="/api/audio-settings", tags=["speech"])


@router.get("", response_model=AudioSettingsView)
def get_audio_settings(runtime: AudioRuntimeDep) -> AudioSettingsView:
    return runtime.view()


@router.put("", response_model=AudioSettingsView)
def put_audio_settings(body: AudioChoicesUpdate, runtime: AudioRuntimeDep) -> AudioSettingsView:
    try:
        runtime.apply(body)
    except UnknownChoiceError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except (UnavailableChoiceError, SwitchInProgressError) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except SwitchFailedError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return runtime.view()
