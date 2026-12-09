"""Google Cloud Speech-to-Text v2 (Chirp 3 by default) behind the ``SpeechToText`` port.

Audio leaves the laptop and is billed to the GCP project. German is forced (``de-DE``);
``transcribe`` is blocking and uses synchronous recognition, which Google limits to one minute.
"""

import logging
import time
from datetime import timedelta
from pathlib import Path
from typing import Any

import numpy as np

from app.adapters.google_common import (
    google_call_errors,
    load_google_identity,
    translate_google_error,
)
from app.ports.speech import (
    STT_SAMPLE_RATE,
    AudioClip,
    SpeechCredentialsError,
    Transcript,
    UnsupportedAudioError,
    WordTiming,
    require_stt_sample_rate,
)

logger = logging.getLogger(__name__)

BACKEND_NAME = "google"
LANGUAGE_CODE = "de-DE"
MAX_SYNC_AUDIO_S = 60.0
_INT16_MAX = 32767.0


def to_linear16(clip: AudioClip) -> bytes:
    """Little-endian 16-bit PCM bytes of the clip."""
    return bytes((np.clip(clip.samples, -1.0, 1.0) * _INT16_MAX).astype("<i2").tobytes())


def _seconds(offset: timedelta | None) -> float:
    return offset.total_seconds() if offset is not None else 0.0


class GoogleCloudSpeechToText:
    """Creates the client once in the constructor.

    ``location`` is a region or multi-region (``eu``, ``us``, ...) that must serve ``model``;
    ``project_id`` falls back to the project in the credentials.
    """

    def __init__(
        self,
        model: str,
        location: str,
        project_id: str | None,
        credentials_file: Path | None,
        timeout_s: float,
        client: Any = None,
    ) -> None:
        from google.cloud.speech_v2.types import cloud_speech

        self._types = cloud_speech
        self._timeout_s = timeout_s
        resolved_project = project_id
        if client is None:
            from google.api_core.client_options import ClientOptions
            from google.cloud.speech_v2 import SpeechClient

            identity = load_google_identity(credentials_file)
            resolved_project = project_id or identity.project_id
            endpoint = None if location == "global" else f"{location}-speech.googleapis.com"
            client = SpeechClient(
                credentials=identity.credentials,
                client_options=ClientOptions(api_endpoint=endpoint),
            )
        if not resolved_project:
            raise SpeechCredentialsError(
                "No Google project id: set TUTOR_GOOGLE_PROJECT_ID (the key file has none)"
            )
        self._client = client
        self._recognizer = f"projects/{resolved_project}/locations/{location}/recognizers/_"
        self._config = cloud_speech.RecognitionConfig(
            explicit_decoding_config=cloud_speech.ExplicitDecodingConfig(
                encoding=cloud_speech.ExplicitDecodingConfig.AudioEncoding.LINEAR16,
                sample_rate_hertz=STT_SAMPLE_RATE,
                audio_channel_count=1,
            ),
            language_codes=[LANGUAGE_CODE],
            model=model,
            features=cloud_speech.RecognitionFeatures(enable_word_time_offsets=True),
        )

    def transcribe(self, clip: AudioClip) -> Transcript:
        require_stt_sample_rate(clip)
        if clip.duration_s > MAX_SYNC_AUDIO_S:
            raise UnsupportedAudioError(
                f"Google synchronous recognition takes at most {MAX_SYNC_AUDIO_S:.0f} s of audio, "
                f"got {clip.duration_s:.1f} s"
            )
        request = self._types.RecognizeRequest(
            recognizer=self._recognizer, config=self._config, content=to_linear16(clip)
        )
        started = time.perf_counter()
        try:
            response = self._client.recognize(request=request, timeout=self._timeout_s)
        except google_call_errors() as exc:
            raise translate_google_error(exc, "speech-to-text") from exc
        inference_s = time.perf_counter() - started
        logger.info("Google STT answered in %.2f s", inference_s)
        alternatives = [r.alternatives[0] for r in response.results if r.alternatives]
        words = tuple(
            WordTiming(word.word, _seconds(word.start_offset), _seconds(word.end_offset))
            for alternative in alternatives
            for word in alternative.words
        )
        text = " ".join(a.transcript.strip() for a in alternatives).strip()
        return Transcript(
            text=text,
            words=words,
            backend=BACKEND_NAME,
            inference_s=inference_s,
            audio_s=clip.duration_s,
        )
