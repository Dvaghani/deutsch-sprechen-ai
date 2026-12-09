"""Find the recorded STT test clips (``NN.wav`` plus ``NN.json``) in a folder.

``NN-correct.wav`` is the learner saying the corrected sentence. It belongs to clip ``NN`` and is
never a mistake clip of its own.
"""

from dataclasses import dataclass
from pathlib import Path

from pydantic import ValidationError

from app.domain.clip_review import REVIEW_FILE_NAME
from app.domain.stt_eval import ClipSpec

CORRECT_SUFFIX = "-correct"


@dataclass(frozen=True)
class Clip:
    name: str
    wav: Path
    spec: ClipSpec
    correct_wav: Path | None = None  # the corrected sentence, when recorded


def correct_wav_path(clips_dir: Path, name: str) -> Path:
    return clips_dir / f"{name}{CORRECT_SUFFIX}.wav"


def discover(clips_dir: Path) -> tuple[list[Clip], list[str]]:
    """Pair NN.wav with NN.json. Returns the valid clips and human-readable problems."""
    problems: list[str] = []
    wavs = {
        path.stem: path
        for path in clips_dir.glob("*.wav")
        if not path.stem.endswith(CORRECT_SUFFIX)
    }
    jsons = {path.stem: path for path in clips_dir.glob("*.json") if path.name != REVIEW_FILE_NAME}
    clips: list[Clip] = []
    for name in sorted(wavs.keys() | jsons.keys()):
        if name not in jsons:
            problems.append(f"{name}.wav has no {name}.json (skipped)")
        elif name not in wavs:
            problems.append(f"{name}.json has no {name}.wav (not recorded yet, skipped)")
        else:
            try:
                spec = ClipSpec.model_validate_json(jsons[name].read_text(encoding="utf-8"))
            except ValidationError as exc:
                problems.append(f"{name}.json is invalid (skipped): {exc}")
                continue
            correct_wav = correct_wav_path(clips_dir, name)
            clips.append(
                Clip(name, wavs[name], spec, correct_wav if correct_wav.is_file() else None)
            )
    return clips, problems
