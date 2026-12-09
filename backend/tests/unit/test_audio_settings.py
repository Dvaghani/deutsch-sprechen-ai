import io
import json
import logging
import threading
import wave
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from app.adapters.audio.runtime import AudioRuntime, SwitchInProgressError
from app.adapters.audio.settings_file import AudioChoicesStore
from app.adapters.tts import factory as tts_factory
from app.adapters.tts.factory import CachingSpeakerFactory
from app.domain.audio_settings import AudioChoices, AudioChoicesUpdate, persona_from_voice
from app.main import create_app
from app.ports.speech import MultilingualSpeaker, SpeechCredentialsError, SpeechToText
from app.settings import Settings
from tests.fakes.speech import FakeSpeaker, FakeSpeechToText


def _wav() -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(16_000)
        writer.writeframes(b"\x00\x00" * 8_000)
    return buffer.getvalue()


@pytest.fixture
def models_dir(tmp_path: Path) -> Path:
    root = tmp_path / "models"
    (root / "faster-whisper-small").mkdir(parents=True)
    (root / "faster-whisper-small" / "model.bin").write_bytes(b"x")
    return root


@pytest.fixture
def key_file(tmp_path: Path) -> Path:
    path = tmp_path / "key.json"
    path.write_text(json.dumps({"project_id": "demo"}), encoding="utf-8")
    return path


@pytest.fixture
def settings(db_url: str, tmp_path: Path, models_dir: Path) -> Settings:
    """Google is NOT configured (the key file does not exist)."""
    return Settings(
        _env_file=None,
        database_url=db_url,
        models_dir=models_dir,
        audio_cache_dir=tmp_path / "audio",
        audio_settings_path=tmp_path / "audio-settings.json",
        tts_usage_log_path=tmp_path / "tts-usage.jsonl",
        frontend_dist_dir=tmp_path / "no-dist",
        google_credentials_file=tmp_path / "missing-key.json",
    )


@pytest.fixture
def configured(settings: Settings, key_file: Path) -> Settings:
    """The same settings with a Google key file present (no Google call is ever made)."""
    return settings.model_copy(update={"google_credentials_file": key_file})


class Recorder:
    """Speaker and speech-to-text factories that record what they were asked to build."""

    def __init__(self, fail_stt: set[str] | None = None) -> None:
        self.speakers: list[tuple[Settings, FakeSpeaker]] = []
        self.stt_backends: list[str] = []
        self._fail_stt = fail_stt or set()

    def speaker(self, settings: Settings) -> MultilingualSpeaker:
        speaker = FakeSpeaker()
        self.speakers.append((settings, speaker))
        return speaker

    def stt(self, settings: Settings) -> SpeechToText:
        if settings.stt_backend in self._fail_stt:
            raise RuntimeError("model could not be loaded")
        self.stt_backends.append(settings.stt_backend)
        return FakeSpeechToText(backend=settings.stt_backend)


def _client(settings: Settings, recorder: Recorder, engine: Engine) -> Iterator[TestClient]:
    _ = engine
    app = create_app(settings, speaker_factory=recorder.speaker, stt_factory=recorder.stt)
    with TestClient(app) as client:
        yield client


@pytest.fixture
def recorder() -> Recorder:
    return Recorder(fail_stt={"google"})


@pytest.fixture
def client(migrated_engine: Engine, settings: Settings, recorder: Recorder) -> Iterator[TestClient]:
    yield from _client(settings, recorder, migrated_engine)


@pytest.fixture
def configured_client(
    migrated_engine: Engine, configured: Settings, recorder: Recorder
) -> Iterator[TestClient]:
    yield from _client(configured, recorder, migrated_engine)


def _option(options: list[dict[str, object]], value: str) -> dict[str, object]:
    return next(option for option in options if option["value"] == value)


def test_get_reports_defaults_and_why_google_is_unavailable(client: TestClient) -> None:
    body = client.get("/api/audio-settings").json()

    assert body["current"] == {"stt": "whisper", "google_persona": "Charon"}
    stt = body["options"]["stt"]
    assert [option["value"] for option in stt] == ["whisper", "google"]
    assert _option(stt, "whisper")["available"] is True
    google = _option(stt, "google")
    assert google["available"] is False and google["billed"] is True
    assert "not found" in str(google["reason"])
    tts = body["options"]["tts"]
    assert tts["available"] is False and tts["billed"] is True
    assert "not found" in str(tts["reason"])
    assert "Charon" in [p["value"] for p in body["options"]["google_personas"]]
    assert body["stt_switching"] is None


def test_google_options_are_available_when_credentials_exist(
    configured_client: TestClient,
) -> None:
    body = configured_client.get("/api/audio-settings").json()

    assert body["options"]["tts"]["available"] is True
    assert _option(body["options"]["stt"], "google")["available"] is True


def test_missing_whisper_files_make_the_option_unavailable(
    client: TestClient, models_dir: Path
) -> None:
    (models_dir / "faster-whisper-small" / "model.bin").unlink()
    (models_dir / "faster-whisper-small").rmdir()

    whisper = _option(client.get("/api/audio-settings").json()["options"]["stt"], "whisper")

    assert whisper["available"] is False
    assert "make models" in str(whisper["reason"])


@pytest.mark.parametrize(
    "payload",
    [
        {"stt": "siri"},
        {"stt": "whisper-large"},
        {"tts_de": "google"},
        {"tts_en": "google"},
        {"google_persona": "charon"},
        {"google_persona": "Zzzz"},
        {"unknown_field": 1},
    ],
)
def test_put_rejects_unknown_values_with_422(
    client: TestClient, payload: dict[str, object]
) -> None:
    assert client.put("/api/audio-settings", json=payload).status_code == 422


def test_put_unavailable_google_gives_409_with_reason(client: TestClient) -> None:
    stt = client.put("/api/audio-settings", json={"stt": "google"})
    assert stt.status_code == 409
    assert "not found" in stt.json()["detail"]

    voice = client.put("/api/audio-settings", json={"google_persona": "Kore"})
    assert voice.status_code == 409
    assert "Google" in voice.json()["detail"]
    current = client.get("/api/audio-settings").json()["current"]
    assert current == {"stt": "whisper", "google_persona": "Charon"}


def test_switching_stt_swaps_the_model_used_by_the_endpoint(
    configured_client: TestClient, recorder: Recorder
) -> None:
    recorder._fail_stt.clear()
    files = {"file": ("a.wav", _wav(), "audio/wav")}
    assert configured_client.post("/api/stt", files=files).json()["backend"] == "whisper"

    response = configured_client.put("/api/audio-settings", json={"stt": "google"})

    assert response.status_code == 200
    assert response.json()["current"]["stt"] == "google"
    assert recorder.stt_backends == ["whisper", "google"]
    assert configured_client.post("/api/stt", files=files).json()["backend"] == "google"


def test_failed_stt_load_keeps_the_old_model_and_saves_nothing(
    configured_client: TestClient, recorder: Recorder, configured: Settings
) -> None:
    response = configured_client.put("/api/audio-settings", json={"stt": "google"})

    assert response.status_code == 503
    assert "could not be loaded" in response.json()["detail"]
    assert configured_client.get("/api/audio-settings").json()["current"]["stt"] == "whisper"
    files = {"file": ("a.wav", _wav(), "audio/wav")}
    assert configured_client.post("/api/stt", files=files).json()["backend"] == "whisper"
    assert not configured.audio_settings_path.exists()
    assert recorder.stt_backends == ["whisper"]


def test_persona_change_uses_the_new_voice_and_never_the_old_cached_audio(
    configured_client: TestClient, recorder: Recorder
) -> None:
    params = {"lang": "en", "text": "Hund is masculine."}
    assert configured_client.get("/api/say", params=params).status_code == 200
    first_speaker = recorder.speakers[-1][1]
    assert len(first_speaker.calls) == 1

    assert (
        configured_client.put("/api/audio-settings", json={"google_persona": "Kore"}).status_code
        == 200
    )
    assert configured_client.get("/api/say", params=params).status_code == 200

    new_settings, new_speaker = recorder.speakers[-1]
    assert new_settings.google_tts_voice_en == "en-US-Chirp3-HD-Kore"
    assert len(new_speaker.calls) == 1  # synthesised again: the old voice's file was not reused
    assert len(first_speaker.calls) == 1

    assert (
        configured_client.put("/api/audio-settings", json={"google_persona": "Charon"}).status_code
        == 200
    )
    configured_client.get("/api/say", params=params)
    assert len(recorder.speakers[-1][1].calls) == 0  # the first voice's clip is still cached


def test_google_persona_applies_to_both_languages(configured: Settings) -> None:
    recorder = Recorder()
    runtime = AudioRuntime(
        configured,
        speaker_factory=recorder.speaker,
        stt_factory=recorder.stt,
        store=AudioChoicesStore(configured.audio_settings_path),
    )
    runtime.start()

    runtime.apply(AudioChoicesUpdate(google_persona="Kore"))

    built = recorder.speakers[-1][0]
    assert built.google_tts_voice_de == "de-DE-Chirp3-HD-Kore"
    assert built.google_tts_voice_en == "en-US-Chirp3-HD-Kore"


def test_choices_persist_across_restarts(migrated_engine: Engine, configured: Settings) -> None:
    first = Recorder()
    for client in _client(configured, first, migrated_engine):
        assert client.put("/api/audio-settings", json={"stt": "google"}).status_code == 200
    saved = json.loads(configured.audio_settings_path.read_text(encoding="utf-8"))
    assert saved == {"stt": "google", "google_persona": "Charon"}

    second = Recorder()
    for client in _client(configured, second, migrated_engine):
        assert client.get("/api/audio-settings").json()["current"]["stt"] == "google"
    assert second.stt_backends == ["google"]


LEGACY_FILE = (
    '{"stt": "parakeet", "tts_de": "piper", "tts_en": "piper_accented", "google_persona": "Charon"}'
)


@pytest.mark.parametrize(
    "content", ["{not json", "[1]", '{"stt": "siri"}', '{"stt": "whisper"}', LEGACY_FILE]
)
def test_invalid_saved_file_falls_back_to_the_defaults(
    migrated_engine: Engine, settings: Settings, content: str
) -> None:
    settings.audio_settings_path.write_text(content, encoding="utf-8")

    for client in _client(settings, Recorder(), migrated_engine):
        body = client.get("/api/audio-settings").json()
        assert body["current"] == {"stt": "whisper", "google_persona": "Charon"}


def test_legacy_file_keeps_its_valid_fields_and_logs_the_rest(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    path = tmp_path / "audio-settings.json"
    path.write_text(
        '{"stt": "parakeet", "tts_de": "piper", "google_persona": "Kore"}', encoding="utf-8"
    )
    defaults = AudioChoices(stt="whisper", google_persona="Charon")

    with caplog.at_level(logging.WARNING):
        loaded = AudioChoicesStore(path).load(defaults)

    assert loaded == AudioChoices(stt="whisper", google_persona="Kore")
    assert "'stt' has an invalid value" in caplog.text
    assert "tts_de" in caplog.text


def test_saved_choice_that_is_no_longer_available_falls_back_to_the_defaults(
    migrated_engine: Engine, settings: Settings
) -> None:
    AudioChoicesStore(settings.audio_settings_path).save(
        AudioChoices(stt="google", google_persona="Charon")
    )

    for client in _client(settings, Recorder(), migrated_engine):
        assert client.get("/api/audio-settings").json()["current"]["stt"] == "whisper"


def test_second_switch_while_one_is_loading_is_refused(configured: Settings) -> None:
    loading, release = threading.Event(), threading.Event()

    def slow_stt(built_for: Settings) -> SpeechToText:
        if built_for.stt_backend == "google":
            loading.set()
            assert release.wait(timeout=5)
        return FakeSpeechToText(backend=built_for.stt_backend)

    runtime = AudioRuntime(
        configured,
        speaker_factory=Recorder().speaker,
        stt_factory=slow_stt,
        store=AudioChoicesStore(configured.audio_settings_path),
    )
    runtime.start()
    worker = threading.Thread(target=runtime.apply, args=(AudioChoicesUpdate(stt="google"),))
    worker.start()
    assert loading.wait(timeout=5)

    assert runtime.view().stt_switching == "google"
    assert runtime.state.stt is not None
    assert runtime.state.choices.stt != "google"
    with pytest.raises(SwitchInProgressError):
        runtime.apply(AudioChoicesUpdate(google_persona="Kore"))

    release.set()
    worker.join(timeout=5)
    assert runtime.view().current.stt == "google"
    assert runtime.view().stt_switching is None


def test_caching_speaker_factory_builds_each_voice_once(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    built: list[str] = []

    class FakeVoice:
        def __init__(self, tag: str) -> None:
            built.append(tag)

    def fake_create_tts(language: str, built_for: Settings) -> FakeVoice:
        voice = built_for.google_tts_voice_de if language == "de" else built_for.google_tts_voice_en
        return FakeVoice(voice)

    monkeypatch.setattr(tts_factory, "create_tts", fake_create_tts)
    factory: Callable[[Settings], MultilingualSpeaker] = CachingSpeakerFactory()
    kore = settings.model_copy(
        update={
            "google_tts_voice_de": "de-DE-Chirp3-HD-Kore",
            "google_tts_voice_en": "en-US-Chirp3-HD-Kore",
        }
    )

    factory(settings)
    factory(kore)
    factory(settings)

    assert built == [
        "de-DE-Chirp3-HD-Charon",
        "en-US-Chirp3-HD-Charon",
        "de-DE-Chirp3-HD-Kore",
        "en-US-Chirp3-HD-Kore",
    ]


def test_without_google_the_app_starts_and_speech_answers_503(
    migrated_engine: Engine, settings: Settings
) -> None:
    def no_credentials(_: Settings) -> MultilingualSpeaker:
        raise SpeechCredentialsError("no Google credentials")

    app = create_app(settings, speaker_factory=no_credentials, stt_factory=Recorder().stt)
    with TestClient(app) as client:
        assert client.get("/api/health").status_code == 200
        say = client.get("/api/say", params={"lang": "de", "text": "Hallo."})
        assert say.status_code == 503
        assert "Google Cloud text-to-speech is not configured" in say.json()["detail"]
        speech = client.post("/api/speech", json={"markup": "Hallo"})
        assert speech.status_code == 503
        tts = client.get("/api/audio-settings").json()["options"]["tts"]
        assert tts["available"] is False


def test_persona_is_read_from_a_voice_name() -> None:
    assert persona_from_voice("de-DE-Chirp3-HD-Charon") == "Charon"
    assert persona_from_voice("de-DE-Standard-A") is None
