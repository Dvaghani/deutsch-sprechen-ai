from pathlib import Path

import pytest

from app.adapters.stt.factory import (
    LOCAL_STT_BACKENDS,
    STT_BACKENDS,
    create_stt,
    model_dir_for,
)
from app.ports.speech import ModelNotFoundError
from app.settings import Settings


def test_every_backend_has_its_own_model_dir(tmp_path: Path) -> None:
    settings = Settings(_env_file=None, models_dir=tmp_path)
    dirs = {model_dir_for(backend, settings) for backend in LOCAL_STT_BACKENDS}
    assert len(dirs) == len(LOCAL_STT_BACKENDS)


def test_backends_are_two_local_and_google() -> None:
    assert LOCAL_STT_BACKENDS == ("parakeet", "whisper")
    assert STT_BACKENDS == ("parakeet", "whisper", "google")


@pytest.mark.parametrize("backend", LOCAL_STT_BACKENDS)
def test_missing_model_files_raise_a_clear_error(backend: str, tmp_path: Path) -> None:
    settings = Settings(_env_file=None, models_dir=tmp_path)
    with pytest.raises(ModelNotFoundError, match="make models"):
        create_stt(backend, settings)  # type: ignore[arg-type]
