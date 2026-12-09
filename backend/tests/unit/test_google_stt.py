from datetime import timedelta
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
from google.api_core import exceptions as api

from app.adapters.stt.factory import create_stt
from app.adapters.stt.google_cloud import GoogleCloudSpeechToText, to_linear16
from app.ports.speech import (
    AudioClip,
    SpeechAuthError,
    SpeechCredentialsError,
    UnsupportedAudioError,
)
from app.settings import Settings


def clip(seconds: float = 1.0, rate: int = 16_000) -> AudioClip:
    return AudioClip(np.full(int(seconds * rate), 0.5, dtype=np.float32), rate)


def word(text: str, start: float, end: float) -> SimpleNamespace:
    return SimpleNamespace(
        word=text, start_offset=timedelta(seconds=start), end_offset=timedelta(seconds=end)
    )


class FakeClient:
    def __init__(self, results: list[Any] | None = None, error: Exception | None = None) -> None:
        self.results, self.error = results or [], error
        self.calls: list[dict[str, Any]] = []

    def recognize(self, request: Any, timeout: float) -> SimpleNamespace:
        self.calls.append({"request": request, "timeout": timeout})
        if self.error is not None:
            raise self.error
        return SimpleNamespace(results=self.results)


def make(client: FakeClient, project: str | None = "proj") -> GoogleCloudSpeechToText:
    return GoogleCloudSpeechToText("chirp_3", "eu", project, None, 9.0, client=client)


def test_transcript_joins_results_and_keeps_word_timings() -> None:
    results = [
        SimpleNamespace(
            alternatives=[SimpleNamespace(transcript=" Ich habe ", words=[word("Ich", 0.0, 0.2)])]
        ),
        SimpleNamespace(alternatives=[SimpleNamespace(transcript="einen Hund", words=[])]),
        SimpleNamespace(alternatives=[]),
    ]
    transcript = make(FakeClient(results)).transcribe(clip(2.0))
    assert transcript.text == "Ich habe einen Hund"
    assert transcript.backend == "google"
    assert transcript.audio_s == 2.0
    assert [(w.word, w.start_s, w.end_s) for w in transcript.words] == [("Ich", 0.0, 0.2)]


def test_request_forces_german_model_recognizer_and_timeout() -> None:
    client = FakeClient()
    make(client).transcribe(clip())
    call = client.calls[0]
    request = call["request"]
    assert request.recognizer == "projects/proj/locations/eu/recognizers/_"
    assert list(request.config.language_codes) == ["de-DE"]
    assert request.config.model == "chirp_3"
    assert request.config.explicit_decoding_config.sample_rate_hertz == 16_000
    assert request.config.features.enable_word_time_offsets
    assert len(request.content) == 2 * 16_000
    assert call["timeout"] == 9.0


def test_empty_recognition_gives_empty_transcript() -> None:
    assert make(FakeClient()).transcribe(clip()).text == ""


def test_wrong_rate_and_overlong_audio_are_rejected() -> None:
    adapter = make(FakeClient())
    with pytest.raises(UnsupportedAudioError, match="16000"):
        adapter.transcribe(clip(rate=8_000))
    with pytest.raises(UnsupportedAudioError, match="at most"):
        adapter.transcribe(clip(61.0))


def test_service_error_is_translated() -> None:
    with pytest.raises(SpeechAuthError):
        make(FakeClient(error=api.PermissionDenied("no"))).transcribe(clip())


def test_missing_project_is_a_credentials_error() -> None:
    with pytest.raises(SpeechCredentialsError, match="TUTOR_GOOGLE_PROJECT_ID"):
        make(FakeClient(), project=None)


def test_linear16_conversion_clips_and_scales() -> None:
    audio = AudioClip(np.array([0.0, 1.0, -1.0, 2.0], dtype=np.float32), 16_000)
    assert np.frombuffer(to_linear16(audio), dtype="<i2").tolist() == [0, 32767, -32767, 32767]


def test_factory_reports_missing_credentials(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    settings = Settings(_env_file=None, google_credentials_file=tmp_path / "none.json")
    with pytest.raises(SpeechCredentialsError, match="not found"):
        create_stt("google", settings)
