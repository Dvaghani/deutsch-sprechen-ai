"""German espeak-ng phonemization through the ``espeak-ng`` command line.

The phoneme CTC model was fine-tuned on espeak IPA as the ``phonemizer`` library's espeak backend
writes it: one token per phone, so ``aɪ`` and ``ts`` are single tokens but German ``əl`` is
``ə`` + ``l``. Only the command line reports espeak's own phone boundaries (``--sep=" "``); the
in-process bridge inside piper-tts returns unsegmented IPA, which merges phones into the wrong
tokens (``əl``, ``pf``, ``tʃ``) and so is not used. The text goes in on stdin, so a sentence that
starts with a dash cannot be read as an option.
"""

import logging
import re
import shutil
import subprocess
from pathlib import Path

from app.ports.speech import ModelNotFoundError, SpeechError

logger = logging.getLogger(__name__)

ESPEAK_BINARY = "espeak-ng"
GERMAN_VOICE = "de"
PHONEMIZE_TIMEOUT_S = 10.0
# espeak marks words it reads in another language as (en)...(de); the markers are not phones.
_LANGUAGE_SWITCH = re.compile(r"\([^)]*\)")


class PhonemizationError(SpeechError):
    """espeak-ng failed or timed out."""


class EspeakPhonemizer:
    """Text to IPA; phones are separated by spaces and words by wider gaps."""

    def __init__(self, voice: str = GERMAN_VOICE, binary: str = ESPEAK_BINARY) -> None:
        resolved = shutil.which(binary)
        if resolved is None:
            raise ModelNotFoundError(f"{binary} (install the espeak-ng package)")
        self._binary = Path(resolved)
        self._voice = voice

    def phonemize(self, text: str) -> str:
        command = [str(self._binary), "-v", self._voice, "-q", "--ipa", "--sep= "]
        try:
            result = subprocess.run(  # noqa: S603 - fixed binary, text goes through stdin
                command,
                input=text,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=PHONEMIZE_TIMEOUT_S,
                check=True,
            )
        except subprocess.TimeoutExpired as exc:
            raise PhonemizationError(f"espeak-ng timed out after {PHONEMIZE_TIMEOUT_S} s") from exc
        except subprocess.CalledProcessError as exc:
            raise PhonemizationError(f"espeak-ng exited with {exc.returncode}") from exc
        return _LANGUAGE_SWITCH.sub("", result.stdout)
