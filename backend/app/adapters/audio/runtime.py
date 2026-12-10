"""The app's current audio choices and the speaker, speech-to-text model and audio cache they
select. One instance lives on ``app.state``; the request dependencies read ``state`` from it.

Switching (``apply``) is blocking and must run in a worker thread. It builds everything new
first, persists the choices, and only then swaps one immutable ``AudioState`` in, so a failed
switch changes nothing. Speech-to-text keeps serving the old model while the new one loads;
after the swap the old reference is dropped, so at most one model stays in memory (and two only
during the load).
"""

import gc
import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass

from app.adapters.audio.availability import stt_reason, tts_reason
from app.adapters.audio.settings_file import AudioChoicesStore
from app.adapters.tts.audio_cache import AudioCache, voice_configuration
from app.adapters.tts.usage_log import TtsUsageLog
from app.domain.audio_settings import (
    DEFAULT_PERSONA,
    FEMALE_DIALOGUE_PERSONAS,
    GOOGLE_PERSONAS,
    MALE_DIALOGUE_PERSONAS,
    AudioChoices,
    AudioChoicesUpdate,
    AudioOption,
    AudioOptions,
    AudioSettingsView,
    DialogueRole,
    PersonaOption,
    SttChoice,
    dialogue_persona,
    persona_from_voice,
)
from app.ports.speech import MultilingualSpeaker, SpeechToText
from app.settings import Settings

logger = logging.getLogger(__name__)

SpeakerFactory = Callable[[Settings], MultilingualSpeaker]
SttFactory = Callable[[Settings], SpeechToText]


class AudioSettingsError(Exception):
    """Base class for errors the settings API turns into an HTTP response."""


class UnknownChoiceError(AudioSettingsError):
    """A value that is well-formed but not offered (422)."""


class UnavailableChoiceError(AudioSettingsError):
    """A known option that cannot run right now; the message says why (409)."""


class SwitchInProgressError(AudioSettingsError):
    """Another switch is still loading (409)."""


class SwitchFailedError(AudioSettingsError):
    """Building or saving the new choices failed; nothing changed (503)."""


@dataclass(frozen=True)
class AudioState:
    choices: AudioChoices
    settings: Settings  # the effective settings these choices produce
    speaker: MultilingualSpeaker | None
    stt: SpeechToText | None
    cache: AudioCache


def default_choices(settings: Settings) -> AudioChoices:
    persona = persona_from_voice(settings.google_tts_voice_en) or DEFAULT_PERSONA
    return AudioChoices(
        stt=settings.stt_backend,
        google_persona=persona,
        female_persona=settings.google_tts_persona_female,
        male_persona=settings.google_tts_persona_male,
    )


def _persona_options(names: tuple[str, ...]) -> list[PersonaOption]:
    return [PersonaOption(value=name, label=name) for name in names]


class AudioRuntime:
    def __init__(
        self,
        base: Settings,
        *,
        speaker_factory: SpeakerFactory,
        stt_factory: SttFactory,
        store: AudioChoicesStore,
        usage_log: TtsUsageLog | None = None,
    ) -> None:
        self._base = base
        self._speaker_factory = speaker_factory
        self._stt_factory = stt_factory
        self._store = store
        self._usage_log = usage_log
        self._defaults = default_choices(base)
        self._switch_lock = threading.Lock()
        self._stt_switching: SttChoice | None = None
        self._state: AudioState | None = None
        self._persona_voices: dict[str, tuple[MultilingualSpeaker, AudioCache]] = {}
        self._persona_lock = threading.Lock()

    @property
    def state(self) -> AudioState:
        if self._state is None:
            raise RuntimeError("AudioRuntime.start() has not run")
        return self._state

    # -- startup -----------------------------------------------------------------------------

    def start(self) -> None:
        """Load the saved (or default) choices. A backend that cannot be built is logged and
        left ``None``; the app still serves lessons and the endpoints answer 503."""
        choices = self._store.load(self._defaults)
        if choices != self._defaults and self._first_reason(choices, choices_changed=None):
            logger.warning("Saved audio choices are not available; using the defaults")
            choices = self._defaults
        settings = self._effective_settings(choices)
        speaker = self._try_build("text-to-speech speaker", self._speaker_factory, settings)
        stt = self._try_build("speech-to-text model", self._stt_factory, settings)
        self._state = AudioState(choices, settings, speaker, stt, self._make_cache(settings))

    @staticmethod
    def _try_build[T](what: str, factory: Callable[[Settings], T], settings: Settings) -> T | None:
        try:
            return factory(settings)
        except Exception:  # startup boundary: log it, keep the rest of the app available
            logger.exception("Could not build the %s; the feature is disabled", what)
            return None

    # -- voices ------------------------------------------------------------------------------

    def voice(
        self, role: DialogueRole, variant: int
    ) -> tuple[MultilingualSpeaker | None, AudioCache]:
        """The speaker and cache for a narrator or dialogue voice; the speaker is ``None`` when
        it cannot be built (no credentials). Blocking the first time a persona is used."""
        state = self.state
        if role == "narrator":
            return state.speaker, state.cache
        if state.speaker is None:
            return None, state.cache
        persona = dialogue_persona(role, variant, state.choices)
        with self._persona_lock:
            if persona not in self._persona_voices:
                settings = self._base.model_copy(
                    update={
                        "google_tts_voice_de": f"de-DE-Chirp3-HD-{persona}",
                        "google_tts_voice_en": f"en-US-Chirp3-HD-{persona}",
                    }
                )
                speaker = self._try_build(f"{persona} speaker", self._speaker_factory, settings)
                if speaker is None:
                    return None, state.cache
                self._persona_voices[persona] = (speaker, self._make_cache(settings))
            return self._persona_voices[persona]

    # -- settings ----------------------------------------------------------------------------

    def _effective_settings(self, choices: AudioChoices) -> Settings:
        base = self._base
        update: dict[str, object] = {"stt_backend": choices.stt}
        if choices.google_persona != self._defaults.google_persona:
            update["google_tts_voice_de"] = f"de-DE-Chirp3-HD-{choices.google_persona}"
            update["google_tts_voice_en"] = f"en-US-Chirp3-HD-{choices.google_persona}"
        return base.model_copy(update=update)

    def _make_cache(self, settings: Settings) -> AudioCache:
        return AudioCache(
            settings.audio_cache_dir, voice_configuration(settings), usage_log=self._usage_log
        )

    def _first_reason(
        self, choices: AudioChoices, *, choices_changed: set[str] | None
    ) -> str | None:
        """The first reason a (changed) choice cannot run; ``None`` when all can."""
        settings = self._effective_settings(choices)
        checks: tuple[tuple[str, str | None], ...] = (
            ("stt", stt_reason(choices.stt, settings)),
            ("google_persona", tts_reason(settings.tts_backend, settings)),
        )
        for name, reason in checks:
            if reason is not None and (choices_changed is None or name in choices_changed):
                return reason
        return None

    # -- the API view ------------------------------------------------------------------------

    def view(self) -> AudioSettingsView:
        state = self.state
        settings = state.settings
        stt_options = [
            AudioOption(
                value=value,
                label=label,
                available=(reason := stt_reason(value, settings)) is None,
                reason=reason,
                billed=value == "google",
            )
            for value, label in (
                ("whisper", "Whisper small"),
                ("google", "Google Chirp 3"),
            )
        ]
        return AudioSettingsView(
            current=state.choices,
            options=AudioOptions(
                stt=stt_options,
                tts=self._tts_option(),
                google_personas=self._personas(),
                female_personas=_persona_options(FEMALE_DIALOGUE_PERSONAS),
                male_personas=_persona_options(MALE_DIALOGUE_PERSONAS),
            ),
            stt_switching=self._stt_switching,
        )

    def _tts_option(self) -> AudioOption:
        settings = self.state.settings
        reason = tts_reason(settings.tts_backend, settings)
        return AudioOption(
            value=settings.tts_backend,
            label="Google Chirp 3 HD",
            available=reason is None,
            reason=reason,
            billed=True,
        )

    def _personas(self) -> list[PersonaOption]:
        personas = [PersonaOption(value=name, label=label) for name, label in GOOGLE_PERSONAS]
        if self._defaults.google_persona not in {p.value for p in personas}:
            default = self._defaults.google_persona
            personas.insert(0, PersonaOption(value=default, label=default))
        return personas

    # -- switching ---------------------------------------------------------------------------

    def apply(self, update: AudioChoicesUpdate) -> AudioState:
        """Validate, build, persist and swap in the new choices. Blocking."""
        if not self._switch_lock.acquire(blocking=False):
            raise SwitchInProgressError("Another audio change is still loading; try again shortly")
        try:
            return self._apply_locked(update)
        finally:
            self._stt_switching = None
            self._switch_lock.release()

    def _apply_locked(self, update: AudioChoicesUpdate) -> AudioState:
        current = self.state
        persona = update.google_persona
        if persona is not None and persona not in {p.value for p in self._personas()}:
            raise UnknownChoiceError(f"Unknown Google voice {persona!r}")
        new = update.apply_to(current.choices)
        changed = {
            name
            for name in AudioChoices.model_fields
            if getattr(new, name) != getattr(current.choices, name)
        }
        reason = self._first_reason(new, choices_changed=changed)
        if reason is not None:
            raise UnavailableChoiceError(reason)
        if not changed:
            return current

        settings = self._effective_settings(new)
        voices_changed = voice_configuration(settings) != voice_configuration(current.settings)
        stt_changed = "stt" in changed
        try:
            speaker = self._speaker_factory(settings) if voices_changed else current.speaker
            stt = current.stt
            if stt_changed:
                self._stt_switching = new.stt
                stt = self._stt_factory(settings)
            self._store.save(new)
        except Exception as exc:  # boundary: report why, keep the running backends
            logger.exception("Audio switch failed; keeping the current choices")
            raise SwitchFailedError(f"Could not switch: {exc}") from exc

        cache = self._make_cache(settings) if voices_changed else current.cache
        self._state = AudioState(new, settings, speaker, stt, cache)
        if stt_changed:
            del current  # drop the old model's last reference held here
            gc.collect()
        logger.info("Audio choices changed: %s", sorted(changed))
        return self._state
