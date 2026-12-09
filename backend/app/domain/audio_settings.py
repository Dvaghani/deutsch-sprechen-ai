"""Runtime audio choices (how the app speaks and listens) and the shapes the settings API uses.

Pure data: no I/O. The choices are validated here; whether a choice is *available* (model files
present, Google configured) is decided by the adapters.
"""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

SttChoice = Literal["whisper", "google"]

PERSONA_PATTERN = r"^[A-Z][a-z]+$"
Persona = Annotated[str, Field(pattern=PERSONA_PATTERN, max_length=32)]
DEFAULT_PERSONA = "Charon"

# Chirp 3 HD personas offered in the UI. One persona is used for both languages. Names and
# genders are from Google's Chirp 3: HD voice list (every persona exists in every locale).
GOOGLE_PERSONAS: tuple[tuple[str, str], ...] = (
    ("Charon", "Charon (male)"),
    ("Fenrir", "Fenrir (male)"),
    ("Orus", "Orus (male)"),
    ("Kore", "Kore (female)"),
    ("Aoede", "Aoede (female)"),
)


def persona_from_voice(voice_name: str) -> str | None:
    """``de-DE-Chirp3-HD-Charon`` -> ``Charon``; ``None`` for any other voice name."""
    prefix, _, persona = voice_name.partition("-Chirp3-HD-")
    return persona if prefix and persona else None


class AudioChoices(BaseModel):
    """The current choices, as stored and as returned by ``GET /api/audio-settings``."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    stt: SttChoice
    google_persona: Persona


class AudioChoicesUpdate(BaseModel):
    """Body of ``PUT /api/audio-settings``: only the fields to change."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    stt: SttChoice | None = None
    google_persona: Persona | None = None

    def apply_to(self, current: AudioChoices) -> AudioChoices:
        changes = self.model_dump(exclude_none=True)
        return current.model_copy(update=changes)


class AudioOption(BaseModel):
    value: str
    label: str
    available: bool
    reason: str | None = None
    billed: bool = False


class PersonaOption(BaseModel):
    value: str
    label: str


class AudioOptions(BaseModel):
    stt: list[AudioOption]
    # The only text-to-speech engine (Google Chirp 3 HD): whether it can run, and why not.
    tts: AudioOption
    google_personas: list[PersonaOption]


class AudioSettingsView(BaseModel):
    current: AudioChoices
    options: AudioOptions
    # The backend whose model is being loaded right now, if a switch is in progress.
    stt_switching: SttChoice | None = None
