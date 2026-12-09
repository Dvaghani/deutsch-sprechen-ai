import numpy as np
import pytest

from app.adapters.tts.multivoice import DEFAULT_LANGUAGE_PAUSE_S, RoutedSpeaker
from app.domain.speech_markup import SpeechLanguage, SpeechSegment
from app.ports.speech import AudioClip, MissingVoiceError, SynthesizedSpeech, TextToSpeech


class FakeVoice:
    """One second per call is too long; each text gives ``len(text)`` samples of ``value``."""

    def __init__(self, value: float, sample_rate: int, inference_s: float = 0.5) -> None:
        self.value = value
        self.sample_rate = sample_rate
        self.inference_s = inference_s
        self.texts: list[str] = []

    def synthesize(self, text: str) -> SynthesizedSpeech:
        self.texts.append(text)
        samples = np.full(len(text) * 100, self.value, dtype=np.float32)
        return SynthesizedSpeech(AudioClip(samples, self.sample_rate), self.inference_s)


def seg(language: str, text: str) -> SpeechSegment:
    return SpeechSegment(language=language, text=text)


def make(
    rate_de: int = 1000,
    rate_en: int = 1000,
    pause_s: float = DEFAULT_LANGUAGE_PAUSE_S,
    output_sample_rate: int | None = None,
) -> tuple[RoutedSpeaker, FakeVoice, FakeVoice]:
    de, en = FakeVoice(0.5, rate_de), FakeVoice(-0.5, rate_en)
    return RoutedSpeaker({"de": de, "en": en}, pause_s, output_sample_rate), de, en


def test_segments_are_routed_to_the_voice_of_their_language() -> None:
    speaker, de, en = make()
    speaker.speak([seg("en", "so"), seg("de", "der"), seg("en", "or"), seg("de", "den")])
    assert en.texts == ["so", "or"]
    assert de.texts == ["der", "den"]


def test_pause_only_where_language_changes() -> None:
    speaker, _, _ = make(pause_s=0.1)
    one = speaker.speak([seg("en", "ab")]).audio.samples
    same = speaker.speak([seg("en", "ab"), seg("en", "cd")]).audio.samples
    switch = speaker.speak([seg("en", "ab"), seg("de", "cd")]).audio.samples
    assert len(same) == 400
    assert len(switch) == 400 + 100  # 0.1 s at 1000 Hz
    assert len(one) == 200
    assert switch[200:300].tolist() == [0.0] * 100
    assert switch[:200].tolist() == [-0.5] * 200
    assert switch[300:].tolist() == [0.5] * 200


def test_default_pause_is_configured_constant() -> None:
    speaker, _, _ = make()
    switch = speaker.speak([seg("en", "a"), seg("de", "b")]).audio
    assert len(switch.samples) == 200 + round(DEFAULT_LANGUAGE_PAUSE_S * 1000)


def test_different_rates_are_resampled_to_the_highest() -> None:
    speaker, _, _ = make(rate_de=2000, rate_en=1000, pause_s=0.0)
    speech = speaker.speak([seg("en", "ab"), seg("de", "cd")])
    assert speech.audio.sample_rate == 2000
    assert len(speech.audio.samples) == 400 + 200  # English doubled, German unchanged


def test_explicit_output_rate_is_used() -> None:
    speaker, _, _ = make(pause_s=0.0, output_sample_rate=500)
    speech = speaker.speak([seg("en", "ab")])
    assert speech.audio.sample_rate == 500
    assert len(speech.audio.samples) == 100


def test_inference_time_is_summed() -> None:
    speaker, _, _ = make()
    assert speaker.speak([seg("en", "a"), seg("de", "b"), seg("de", "c")]).inference_s == 1.5


def test_empty_input_gives_empty_clip() -> None:
    speaker, de, en = make()
    speech = speaker.speak([])
    assert len(speech.audio.samples) == 0
    assert speech.inference_s == 0
    assert de.texts == en.texts == []


@pytest.mark.parametrize("missing", ["de", "en"])
def test_missing_language_fails_at_construction(missing: SpeechLanguage) -> None:
    voices: dict[SpeechLanguage, TextToSpeech] = {
        "de": FakeVoice(0, 1000),
        "en": FakeVoice(0, 1000),
    }
    del voices[missing]
    with pytest.raises(MissingVoiceError, match=missing):
        RoutedSpeaker(voices)


def test_invalid_pause_and_rate_are_rejected() -> None:
    voices: dict[SpeechLanguage, TextToSpeech] = {
        "de": FakeVoice(0, 1000),
        "en": FakeVoice(0, 1000),
    }
    with pytest.raises(ValueError, match="Pause"):
        RoutedSpeaker(voices, pause_s=-1)
    with pytest.raises(ValueError, match="rate"):
        RoutedSpeaker(voices, output_sample_rate=0)
