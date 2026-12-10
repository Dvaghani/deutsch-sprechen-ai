"""Runtime audio choices (how the app speaks and listens) and the shapes the settings API uses.

Pure data: no I/O. The choices are validated here; whether a choice is *available* (model files
present, Google configured) is decided by the adapters.
"""

from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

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


# Dialogue speakers: a female or male persona that is never the narrator's. Every name is a
# Chirp 3 HD persona of the matching gender (Google's voice list). The first entry is the default;
# a second speaker of the same gender in one dialogue gets the next persona of the list.
DialogueRole = Literal["narrator", "female", "male"]
DialogueVariant = Annotated[int, Field(ge=0, le=1)]
FEMALE_DIALOGUE_PERSONAS: tuple[str, ...] = ("Kore", "Aoede", "Leda", "Zephyr")
MALE_DIALOGUE_PERSONAS: tuple[str, ...] = ("Orus", "Puck", "Fenrir", "Charon")
DEFAULT_FEMALE_PERSONA = FEMALE_DIALOGUE_PERSONAS[0]
DEFAULT_MALE_PERSONA = MALE_DIALOGUE_PERSONAS[0]


def _one_of(allowed: tuple[str, ...]) -> AfterValidator:
    def check(value: str) -> str:
        if value not in allowed:
            raise ValueError(f"must be one of {', '.join(allowed)}")
        return value

    return AfterValidator(check)


FemalePersona = Annotated[str, _one_of(FEMALE_DIALOGUE_PERSONAS)]
MalePersona = Annotated[str, _one_of(MALE_DIALOGUE_PERSONAS)]


def persona_from_voice(voice_name: str) -> str | None:
    """``de-DE-Chirp3-HD-Charon`` -> ``Charon``; ``None`` for any other voice name."""
    prefix, _, persona = voice_name.partition("-Chirp3-HD-")
    return persona if prefix and persona else None


class AudioChoices(BaseModel):
    """The current choices, as stored and as returned by ``GET /api/audio-settings``."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    stt: SttChoice
    google_persona: Persona
    female_persona: FemalePersona = DEFAULT_FEMALE_PERSONA
    male_persona: MalePersona = DEFAULT_MALE_PERSONA


def dialogue_persona(role: DialogueRole, variant: int, choices: AudioChoices) -> str:
    """The persona that speaks ``role`` (variant 0 or 1) and is never the narrator's.

    The chosen persona of a gender comes first, then the rest of its list; the narrator's persona
    is skipped, so two speakers of one gender always sound different from each other and from
    the narrator.
    """
    if role == "narrator":
        return choices.google_persona
    chosen, allowed = (
        (choices.female_persona, FEMALE_DIALOGUE_PERSONAS)
        if role == "female"
        else (choices.male_persona, MALE_DIALOGUE_PERSONAS)
    )
    candidates = [p for p in (chosen, *allowed) if p != choices.google_persona]
    unique = list(dict.fromkeys(candidates))
    return unique[variant % len(unique)]


class AudioChoicesUpdate(BaseModel):
    """Body of ``PUT /api/audio-settings``: only the fields to change."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    stt: SttChoice | None = None
    google_persona: Persona | None = None
    female_persona: FemalePersona | None = None
    male_persona: MalePersona | None = None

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
    female_personas: list[PersonaOption]
    male_personas: list[PersonaOption]


class LlmModelOption(BaseModel):
    value: str
    label: str


class LlmSettingsView(BaseModel):
    """The live tutor models a learner may pick (empty when the tutor is unavailable)."""

    default: str = ""
    options: list[LlmModelOption] = Field(default_factory=list)


class AudioSettingsView(BaseModel):
    current: AudioChoices
    options: AudioOptions
    # The backend whose model is being loaded right now, if a switch is in progress.
    stt_switching: SttChoice | None = None
    # Public site: voice and recognition choices are fixed on the server (PUT answers 403).
    public_mode: bool = False
    llm: LlmSettingsView = Field(default_factory=LlmSettingsView)
