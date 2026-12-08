"""The drill-answer scorer: the espeak-phoneme wav2vec2 model wired to ``CtcCandidateScorer``."""

from pathlib import Path

from pydantic import TypeAdapter

from app.adapters.stt.ctc import CtcCandidateScorer, CtcModelConfig
from app.adapters.stt.espeak_phonemes import EspeakPhonemizer
from app.domain.ctc_targets import CtcTargets, phonemes_to_targets
from app.ports.speech import ModelNotFoundError
from app.settings import Settings

MODEL_FILE = "model.onnx"
VOCAB_FILE = "vocab.json"
PHONEME_BLANK = "<pad>"

# espeak-ng spells short German ü as ``ʏ``, which the model's vocabulary lacks (it has ``y``).
ESPEAK_RESPELLINGS = {"ʏ": "y"}

_VOCAB_SCHEMA = TypeAdapter(dict[str, int])


def load_vocab(path: Path) -> dict[str, int]:
    if not path.is_file():
        raise ModelNotFoundError(path)
    return _VOCAB_SCHEMA.validate_json(path.read_text(encoding="utf-8"))


def create_phoneme_scorer(
    settings: Settings, model_filename: str = MODEL_FILE
) -> CtcCandidateScorer:
    """wav2vec2 fine-tuned on espeak phonemes; ``model_filename`` picks the fp16/fp32/int8 file."""
    vocab = load_vocab(settings.phoneme_dir / VOCAB_FILE)
    phonemizer = EspeakPhonemizer()

    def to_targets(text: str) -> CtcTargets:
        return phonemes_to_targets(phonemizer.phonemize(text), vocab, ESPEAK_RESPELLINGS)

    config = CtcModelConfig(
        name="phoneme",
        model_path=settings.phoneme_dir / model_filename,
        vocab=vocab,
        blank_id=vocab[PHONEME_BLANK],
        normalize_waveform=True,
        text_to_targets=to_targets,
    )
    return CtcCandidateScorer.load(config, settings.stt_threads)
