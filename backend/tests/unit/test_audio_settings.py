import io
import json
import logging
import threading
import wave
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import Engine

from app.adapters.audio.runtime import AudioRuntime, SwitchInProgressError
from app.adapters.audio.settings_file import AudioChoicesStore
from app.adapters.tts import factory as tts_factory
from app.adapters.tts.audio_cache import segment_cache_key, voice_configuration
from app.adapters.tts.factory import CachingSpeakerFactory
from app.domain.audio_settings import (
    AudioChoices,
    AudioChoicesUpdate,
    DialogueRole,
    dialogue_persona,
    persona_from_voice,
)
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


DEFAULT_CURRENT = {
    "stt": "whisper",
    "google_persona": "Charon",
    "female_persona": "Kore",
    "male_persona": "Orus",
}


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

    assert body["current"] == DEFAULT_CURRENT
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
    assert [p["value"] for p in body["options"]["female_personas"]] == [
        "Kore",
        "Aoede",
        "Leda",
        "Zephyr",
    ]
    assert [p["value"] for p in body["options"]["male_personas"]] == [
        "Orus",
        "Puck",
        "Fenrir",
        "Charon",
    ]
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
        {"female_persona": "Orus"},
        {"male_persona": "Kore"},
        {"female_persona": "kore"},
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
    assert current == DEFAULT_CURRENT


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
    assert saved == {**DEFAULT_CURRENT, "stt": "google"}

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
        assert body["current"] == DEFAULT_CURRENT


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


# --- dialogue voices ---------------------------------------------------------------------------


def _choices(**changes: str) -> AudioChoices:
    return AudioChoices(stt="whisper", google_persona="Charon").model_copy(update=changes)


@pytest.mark.parametrize(
    ("role", "variant", "narrator", "expected"),
    [
        ("narrator", 0, "Charon", "Charon"),
        ("female", 0, "Charon", "Kore"),
        ("female", 1, "Charon", "Aoede"),
        ("male", 0, "Charon", "Orus"),
        ("male", 1, "Charon", "Puck"),
        ("male", 0, "Orus", "Puck"),  # the narrator's persona is skipped
        ("male", 1, "Orus", "Fenrir"),
        ("male", 1, "Fenrir", "Puck"),
        ("female", 0, "Kore", "Aoede"),
        ("female", 1, "Kore", "Leda"),
    ],
)
def test_dialogue_persona_is_never_the_narrators(
    role: DialogueRole, variant: int, narrator: str, expected: str
) -> None:
    assert dialogue_persona(role, variant, _choices(google_persona=narrator)) == expected


@pytest.mark.parametrize("narrator", ["Charon", "Fenrir", "Orus", "Kore", "Aoede"])
def test_no_dialogue_voice_ever_equals_the_narrator_and_variants_differ(narrator: str) -> None:
    choices = _choices(google_persona=narrator)
    for role in ("female", "male"):
        voices = [dialogue_persona(role, variant, choices) for variant in (0, 1)]
        assert narrator not in voices
        assert voices[0] != voices[1]


def test_the_chosen_dialogue_persona_comes_first() -> None:
    choices = _choices(female_persona="Aoede", male_persona="Fenrir")
    assert dialogue_persona("female", 0, choices) == "Aoede"
    assert dialogue_persona("female", 1, choices) == "Kore"
    assert dialogue_persona("male", 0, choices) == "Fenrir"
    assert dialogue_persona("male", 1, choices) == "Orus"


def _say(client: TestClient, **params: str | int) -> int:
    return client.get("/api/say", params={"lang": "de", "text": "Guten Tag!", **params}).status_code


def test_say_uses_a_female_or_male_dialogue_voice(
    configured_client: TestClient, recorder: Recorder
) -> None:
    for params in ({}, {"voice": "female"}, {"voice": "female", "variant": 1}):
        assert _say(configured_client, **params) == 200
    assert _say(configured_client, voice="male") == 200
    assert _say(configured_client, voice="male", variant=1) == 200

    voices = {s.google_tts_voice_de: len(sp.calls) for s, sp in recorder.speakers}
    assert voices == {
        "de-DE-Chirp3-HD-Charon": 1,
        "de-DE-Chirp3-HD-Kore": 1,
        "de-DE-Chirp3-HD-Aoede": 1,
        "de-DE-Chirp3-HD-Orus": 1,
        "de-DE-Chirp3-HD-Puck": 1,
    }
    english = {s.google_tts_voice_en for s, _ in recorder.speakers}
    assert "en-US-Chirp3-HD-Kore" in english


def test_each_voice_has_its_own_cached_clip_and_a_replay_is_free(
    configured_client: TestClient, recorder: Recorder
) -> None:
    for _ in range(3):
        assert _say(configured_client, voice="female") == 200
        assert _say(configured_client, voice="male") == 200

    calls = {s.google_tts_voice_de: len(sp.calls) for s, sp in recorder.speakers}
    assert calls == {
        "de-DE-Chirp3-HD-Charon": 0,  # the narrator, never asked
        "de-DE-Chirp3-HD-Kore": 1,
        "de-DE-Chirp3-HD-Orus": 1,
    }


def test_dialogue_speakers_are_built_once_per_persona(configured: Settings, tmp_path: Path) -> None:
    recorder = Recorder()
    runtime = AudioRuntime(
        configured,
        speaker_factory=recorder.speaker,
        stt_factory=recorder.stt,
        store=AudioChoicesStore(tmp_path / "s.json"),
    )
    runtime.start()

    first = runtime.voice("female", 0)
    again = runtime.voice("female", 0)
    runtime.voice("female", 1)

    assert first[0] is again[0] and first[1] is again[1]
    assert len(recorder.speakers) == 3  # narrator, Kore, Aoede


def test_dialogue_voice_keeps_the_narrators_persona_free_when_it_is_changed(
    configured_client: TestClient, recorder: Recorder
) -> None:
    assert (
        configured_client.put("/api/audio-settings", json={"google_persona": "Orus"}).status_code
        == 200
    )
    assert _say(configured_client, voice="male") == 200

    assert recorder.speakers[-1][0].google_tts_voice_de == "de-DE-Chirp3-HD-Puck"


def test_dialogue_personas_are_saved_and_old_files_load_with_the_defaults(
    migrated_engine: Engine, configured: Settings
) -> None:
    for client in _client(configured, Recorder(), migrated_engine):
        response = client.put(
            "/api/audio-settings", json={"female_persona": "Aoede", "male_persona": "Fenrir"}
        )
        assert response.status_code == 200
    saved = json.loads(configured.audio_settings_path.read_text(encoding="utf-8"))
    assert saved["female_persona"] == "Aoede" and saved["male_persona"] == "Fenrir"

    for client in _client(configured, Recorder(), migrated_engine):
        current = client.get("/api/audio-settings").json()["current"]
        assert (current["female_persona"], current["male_persona"]) == ("Aoede", "Fenrir")

    configured.audio_settings_path.write_text(
        '{"stt": "whisper", "google_persona": "Charon"}', encoding="utf-8"
    )
    for client in _client(configured, Recorder(), migrated_engine):
        assert client.get("/api/audio-settings").json()["current"] == DEFAULT_CURRENT


def test_dialogue_personas_can_be_changed_without_google(client: TestClient) -> None:
    response = client.put("/api/audio-settings", json={"male_persona": "Puck"})
    assert response.status_code == 200
    assert response.json()["current"]["male_persona"] == "Puck"


@pytest.mark.parametrize(
    "params", [{"voice": "robot"}, {"voice": "male", "variant": 2}, {"variant": -1}]
)
def test_say_rejects_an_unknown_voice_or_variant(
    configured_client: TestClient, recorder: Recorder, params: dict[str, str | int]
) -> None:
    assert _say(configured_client, **params) == 422
    assert all(not sp.calls for _, sp in recorder.speakers)


def test_dialogue_voice_without_google_answers_503(
    migrated_engine: Engine, settings: Settings
) -> None:
    def no_credentials(_: Settings) -> MultilingualSpeaker:
        raise SpeechCredentialsError("no Google credentials")

    app = create_app(settings, speaker_factory=no_credentials, stt_factory=Recorder().stt)
    with TestClient(app) as client:
        assert _say(client, voice="female") == 503


def test_the_segment_cache_key_depends_on_the_voice(settings: Settings) -> None:
    def key(persona: str) -> str:
        changed = settings.model_copy(update={"google_tts_voice_de": f"de-DE-Chirp3-HD-{persona}"})
        return segment_cache_key("de", "Guten Tag!", voice_configuration(changed)["de"])

    assert len({key(p) for p in ("Charon", "Kore", "Orus", "Puck", "Aoede")}) == 5


def test_settings_reject_a_dialogue_persona_of_the_wrong_gender() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, google_tts_persona_female="Orus")
    with pytest.raises(ValidationError):
        Settings(_env_file=None, google_tts_persona_male="Kore")
    assert (
        Settings(_env_file=None, google_tts_persona_male="Puck").google_tts_persona_male == "Puck"
    )
