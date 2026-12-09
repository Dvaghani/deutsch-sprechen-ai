"""Download the allow-listed speech models into ``<repo>/models`` (idempotent).

Only the files listed in ``DOWNLOADS`` are fetched; nothing else is ever requested. Files that
already exist with content are skipped. Each file is retried a bounded number of times.
"""

import argparse
import logging
import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from app.settings import (
    DEFAULT_VOICE_DE,
    DEFAULT_VOICE_EN,
    PARAKEET_DIRNAME,
    PHONEME_DIRNAME,
    PIPER_DIRNAME,
    WHISPER_DIRNAME,
    Settings,
    get_settings,
)

logger = logging.getLogger("download_models")

HF_TIMEOUT_S = "60"
MAX_ATTEMPTS = 3
BACKOFF_S = 5.0


@dataclass(frozen=True)
class ModelFile:
    repo_id: str
    filename: str  # path inside the repo
    target_dir: str  # directory under models_dir; the file keeps its repo path below it
    strip_prefix: str = ""  # leading repo path removed locally


PIPER_REPO = "rhasspy/piper-voices"
# Piper voice name -> folder in the repo. Both voices are CC0.
PIPER_VOICE_REPO_PATHS = {
    DEFAULT_VOICE_DE: "de/de_DE/thorsten/medium",
    DEFAULT_VOICE_EN: "en/en_US/mike/medium",
}

DOWNLOADS: tuple[ModelFile, ...] = (
    *(
        ModelFile("istupakov/parakeet-tdt-0.6b-v3-onnx", name, PARAKEET_DIRNAME)
        for name in (
            "encoder-model.int8.onnx",
            "decoder_joint-model.int8.onnx",
            "nemo128.onnx",
            "vocab.txt",
            "config.json",
        )
    ),
    *(
        ModelFile("Systran/faster-whisper-small", name, WHISPER_DIRNAME)
        for name in ("model.bin", "config.json", "tokenizer.json", "vocabulary.txt")
    ),
    *(
        ModelFile("sadda-speech/wav2vec2-espeak-ctc", name, PHONEME_DIRNAME)
        for name in ("model.onnx", "vocab.json")
    ),
    *(
        ModelFile(PIPER_REPO, f"{repo_path}/{name}", PIPER_DIRNAME, repo_path)
        for voice, repo_path in PIPER_VOICE_REPO_PATHS.items()
        for name in (f"{voice}.onnx", f"{voice}.onnx.json")
    ),
    ModelFile(
        PIPER_REPO,
        f"{PIPER_VOICE_REPO_PATHS[DEFAULT_VOICE_DE]}/MODEL_CARD",
        PIPER_DIRNAME,
        PIPER_VOICE_REPO_PATHS[DEFAULT_VOICE_DE],
    ),
)


def local_path(settings: Settings, item: ModelFile) -> Path:
    relative = item.filename.removeprefix(item.strip_prefix).lstrip("/")
    return settings.models_dir / item.target_dir / relative


def fetch(settings: Settings, item: ModelFile) -> Path:
    """Download one file (or skip it) and return its final path."""
    from huggingface_hub import hf_hub_download

    target = local_path(settings, item)
    if target.is_file() and target.stat().st_size > 0:
        logger.info("skip (present): %s", target.relative_to(settings.models_dir))
        return target
    # local_dir keeps the repo layout, so piper files land in a nested path first; move them.
    staging = settings.models_dir / item.target_dir
    staging.mkdir(parents=True, exist_ok=True)
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            downloaded = Path(
                hf_hub_download(
                    repo_id=item.repo_id, filename=item.filename, local_dir=str(staging)
                )
            )
            break
        except OSError as exc:
            if attempt == MAX_ATTEMPTS:
                raise
            logger.warning("attempt %d failed for %s: %s", attempt, item.filename, exc)
            time.sleep(BACKOFF_S * attempt)
    if downloaded != target:
        target.parent.mkdir(parents=True, exist_ok=True)
        downloaded.replace(target)
    logger.info("downloaded: %s (%.1f MB)", target.name, target.stat().st_size / 1e6)
    return target


def prune_empty_dirs(root: Path) -> None:
    for path in sorted(root.rglob("*"), reverse=True):
        if path.is_dir() and not any(path.iterdir()):
            path.rmdir()


def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser(description=__doc__).parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    os.environ.setdefault("HF_HUB_DOWNLOAD_TIMEOUT", HF_TIMEOUT_S)
    os.environ.setdefault("HF_HUB_ETAG_TIMEOUT", HF_TIMEOUT_S)
    settings = get_settings()
    for item in DOWNLOADS:
        fetch(settings, item)
    prune_empty_dirs(settings.models_dir)
    logger.info("all models present under %s", settings.models_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
