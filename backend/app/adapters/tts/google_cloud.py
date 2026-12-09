"""Google Cloud Text-to-Speech (Chirp 3 HD voices) behind the ``TextToSpeech`` port.

Audio leaves the laptop and is billed to the GCP project. ``synthesize`` is blocking.
"""

import io
import logging
import re
import time
import wave
from pathlib import Path
from typing import Any

import numpy as np

from app.adapters.google_common import (
    google_call_errors,
    load_google_identity,
    translate_google_error,
)
from app.ports.speech import AudioClip, SpeechError, SynthesizedSpeech
from app.settings import GOOGLE_VOICE_NAME_PATTERN

logger = logging.getLogger(__name__)

OUTPUT_SAMPLE_RATE = 24_000  # Chirp 3 HD's native rate
_INT16_SCALE = 32768.0


def decode_linear16_wav(audio: bytes) -> AudioClip:
    """Decode the WAV container Google returns for LINEAR16 into a mono float32 clip."""
    try:
        with wave.open(io.BytesIO(audio), "rb") as reader:
            channels, width = reader.getnchannels(), reader.getsampwidth()
            rate, frames = reader.getframerate(), reader.readframes(reader.getnframes())
    except (wave.Error, EOFError) as exc:
        raise SpeechError(f"Google returned audio that is not a valid WAV: {exc}") from exc
    if channels != 1 or width != 2:
        raise SpeechError(
            f"Expected mono 16-bit audio from Google, got {channels} ch, {width * 8} bit"
        )
    samples = np.frombuffer(frames, dtype="<i2").astype(np.float32) / _INT16_SCALE
    return AudioClip(samples, rate)


class GoogleCloudTextToSpeech:
    """Creates the client once in the constructor; the voice name carries the language."""

    def __init__(
        self,
        voice_name: str,
        speaking_rate: float,
        credentials_file: Path | None,
        timeout_s: float,
        client: Any = None,
    ) -> None:
        match = re.fullmatch(GOOGLE_VOICE_NAME_PATTERN, voice_name)
        if match is None:
            raise ValueError(f"Invalid Google voice name {voice_name!r}")
        from google.cloud import texttospeech

        self._types = texttospeech
        self._voice = texttospeech.VoiceSelectionParams(
            name=voice_name, language_code="-".join(voice_name.split("-")[:2])
        )
        self._audio_config = texttospeech.AudioConfig(
            audio_encoding=texttospeech.AudioEncoding.LINEAR16,
            sample_rate_hertz=OUTPUT_SAMPLE_RATE,
            speaking_rate=speaking_rate,
        )
        self._timeout_s = timeout_s
        if client is None:
            identity = load_google_identity(credentials_file)
            client = texttospeech.TextToSpeechClient(credentials=identity.credentials)
        self._client = client

    def synthesize(self, text: str) -> SynthesizedSpeech:
        if not text.strip():
            empty = np.zeros(0, dtype=np.float32)
            return SynthesizedSpeech(AudioClip(empty, OUTPUT_SAMPLE_RATE), 0.0)
        request = {
            "input": self._types.SynthesisInput(text=text),
            "voice": self._voice,
            "audio_config": self._audio_config,
        }
        started = time.perf_counter()
        try:
            response = self._client.synthesize_speech(request=request, timeout=self._timeout_s)
        except google_call_errors() as exc:
            raise translate_google_error(exc, "text-to-speech") from exc
        inference_s = time.perf_counter() - started
        logger.info("Google TTS answered in %.2f s", inference_s)
        return SynthesizedSpeech(decode_linear16_wav(response.audio_content), inference_s)
