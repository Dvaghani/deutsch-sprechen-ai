import io
import wave
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
from google.api_core import exceptions as api

from app.adapters.tts.factory import create_tts
from app.adapters.tts.google_cloud import (
    OUTPUT_SAMPLE_RATE,
    GoogleCloudTextToSpeech,
    decode_linear16_wav,
)
from app.ports.speech import SpeechError, SpeechQuotaError
from app.settings import Settings


def wav_bytes(samples: list[int], rate: int = 24_000, channels: int = 1) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as writer:
        writer.setnchannels(channels)
        writer.setsampwidth(2)
        writer.setframerate(rate)
        writer.writeframes(np.array(samples, dtype="<i2").tobytes())
    return buffer.getvalue()


class FakeClient:
    def __init__(self, audio: bytes = b"", error: Exception | None = None) -> None:
        self.audio, self.error = audio, error
        self.calls: list[dict[str, Any]] = []

    def synthesize_speech(self, request: dict[str, Any], timeout: float) -> SimpleNamespace:
        self.calls.append({"request": request, "timeout": timeout})
        if self.error is not None:
            raise self.error
        return SimpleNamespace(audio_content=self.audio)


def make(client: FakeClient, voice: str = "de-DE-Chirp3-HD-Charon") -> GoogleCloudTextToSpeech:
    return GoogleCloudTextToSpeech(voice, 1.25, None, 7.0, client=client)


def test_decode_gives_float32_mono_in_range() -> None:
    clip = decode_linear16_wav(wav_bytes([0, 16384, -32768, 32767]))
    assert clip.sample_rate == 24_000
    assert clip.samples.dtype == np.float32
    assert clip.samples.tolist() == pytest.approx([0.0, 0.5, -1.0, 32767 / 32768])


def test_decode_rejects_garbage_and_stereo() -> None:
    with pytest.raises(SpeechError, match="not a valid WAV"):
        decode_linear16_wav(b"nope")
    with pytest.raises(SpeechError, match="mono 16-bit"):
        decode_linear16_wav(wav_bytes([0, 0], channels=2))


def test_synthesize_sends_voice_language_rate_and_timeout() -> None:
    client = FakeClient(wav_bytes([1, 2, 3]))
    speech = make(client).synthesize("Guten Tag.")
    request = client.calls[0]["request"]
    assert request["input"].text == "Guten Tag."
    assert request["voice"].name == "de-DE-Chirp3-HD-Charon"
    assert request["voice"].language_code == "de-DE"
    assert request["audio_config"].speaking_rate == 1.25
    assert request["audio_config"].sample_rate_hertz == OUTPUT_SAMPLE_RATE
    assert client.calls[0]["timeout"] == 7.0
    assert len(speech.audio.samples) == 3
    assert speech.inference_s >= 0


def test_english_voice_gets_its_own_language_code() -> None:
    client = FakeClient(wav_bytes([1]))
    make(client, "en-US-Chirp3-HD-Charon").synthesize("Hello.")
    assert client.calls[0]["request"]["voice"].language_code == "en-US"


def test_blank_text_makes_no_call() -> None:
    client = FakeClient()
    speech = make(client).synthesize("   ")
    assert client.calls == []
    assert len(speech.audio.samples) == 0


def test_service_errors_are_translated() -> None:
    with pytest.raises(SpeechQuotaError):
        make(FakeClient(error=api.ResourceExhausted("quota"))).synthesize("Hallo.")


def test_bad_voice_name_is_rejected() -> None:
    with pytest.raises(ValueError, match="Invalid Google voice name"):
        make(FakeClient(), "../evil")


def test_factory_builds_google_voice_from_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    created: list[tuple[str, float]] = []

    class Spy:
        def __init__(self, voice: str, rate: float, *_: object) -> None:
            created.append((voice, rate))

    monkeypatch.setattr("app.adapters.tts.factory.GoogleCloudTextToSpeech", Spy)
    settings = Settings(
        _env_file=None,
        tts_backend_de="google",
        tts_backend_en="google",
        google_tts_speaking_rate=0.9,
    )
    create_tts("de", settings)
    create_tts("en", settings)
    assert created == [("de-DE-Chirp3-HD-Charon", 0.9), ("en-US-Chirp3-HD-Charon", 0.9)]


def test_settings_validate_google_voice_and_rate() -> None:
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        Settings(_env_file=None, google_tts_voice_de="not a voice")
    with pytest.raises(ValidationError):
        Settings(_env_file=None, google_tts_speaking_rate=5.0)
    assert Settings(_env_file=None).tts_backend_de == "piper"
