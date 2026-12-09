"""Download the allow-listed local speech models into ``<repo>/models`` (idempotent).

Only two models are fetched, nothing else: faster-whisper ``small`` (open transcription) and the
phoneme CTC model (drill-answer scoring). Text-to-speech is cloud-only and needs no download.
Files that already exist with content are skipped. Each file is retried a bounded number of times.
"""

import argparse
import logging
import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from app.settings import PHONEME_DIRNAME, WHISPER_DIRNAME, Settings, get_settings

logger = logging.getLogger("download_models")

HF_TIMEOUT_S = "60"
MAX_ATTEMPTS = 3
BACKOFF_S = 5.0


@dataclass(frozen=True)
class ModelFile:
    repo_id: str
    filename: str  # path inside the repo
    target_dir: str  # directory under models_dir; the file keeps its repo path below it


DOWNLOADS: tuple[ModelFile, ...] = (
    *(
        ModelFile("Systran/faster-whisper-small", name, WHISPER_DIRNAME)
        for name in ("model.bin", "config.json", "tokenizer.json", "vocabulary.txt")
    ),
    *(
        ModelFile("sadda-speech/wav2vec2-espeak-ctc", name, PHONEME_DIRNAME)
        for name in ("model.onnx", "vocab.json")
    ),
)


def local_path(settings: Settings, item: ModelFile) -> Path:
    return settings.models_dir / item.target_dir / item.filename


def fetch(settings: Settings, item: ModelFile) -> Path:
    """Download one file (or skip it) and return its final path."""
    from huggingface_hub import hf_hub_download

    target = local_path(settings, item)
    if target.is_file() and target.stat().st_size > 0:
        logger.info("skip (present): %s", target.relative_to(settings.models_dir))
        return target
    staging = settings.models_dir / item.target_dir
    staging.mkdir(parents=True, exist_ok=True)
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            hf_hub_download(repo_id=item.repo_id, filename=item.filename, local_dir=str(staging))
            break
        except OSError as exc:
            if attempt == MAX_ATTEMPTS:
                raise
            logger.warning("attempt %d failed for %s: %s", attempt, item.filename, exc)
            time.sleep(BACKOFF_S * attempt)
    logger.info("downloaded: %s (%.1f MB)", target.name, target.stat().st_size / 1e6)
    return target


def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser(description=__doc__).parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    os.environ.setdefault("HF_HUB_DOWNLOAD_TIMEOUT", HF_TIMEOUT_S)
    os.environ.setdefault("HF_HUB_ETAG_TIMEOUT", HF_TIMEOUT_S)
    settings = get_settings()
    for item in DOWNLOADS:
        fetch(settings, item)
    logger.info("all models present under %s", settings.models_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
