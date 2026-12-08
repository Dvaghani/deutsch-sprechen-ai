from pathlib import Path

import pytest

from app.adapters.stt.factory import STT_BACKENDS, create_stt, model_dir_for
from app.ports.speech import ModelNotFoundError
from app.settings import Settings


def test_every_backend_has_its_own_model_dir(tmp_path: Path) -> None:
    settings = Settings(_env_file=None, models_dir=tmp_path)
    dirs = {model_dir_for(backend, settings) for backend in STT_BACKENDS}
    assert len(dirs) == len(STT_BACKENDS)


def test_backends_are_parakeet_and_whisper() -> None:
    assert STT_BACKENDS == ("parakeet", "whisper")


@pytest.mark.parametrize("backend", STT_BACKENDS)
def test_missing_model_files_raise_a_clear_error(backend: str, tmp_path: Path) -> None:
    settings = Settings(_env_file=None, models_dir=tmp_path)
    with pytest.raises(ModelNotFoundError, match="make models"):
        create_stt(backend, settings)  # type: ignore[arg-type]
