from pathlib import Path

import numpy as np
import pytest

from app.adapters.audio.resample import resample_linear
from app.adapters.audio.wav import read_wav, write_wav
from app.ports.speech import (
    AudioClip,
    ModelNotFoundError,
    Transcript,
    UnsupportedAudioError,
    require_stt_sample_rate,
)


def test_audio_clip_accepts_mono_float32() -> None:
    clip = AudioClip(np.zeros(8000, dtype=np.float32), 16_000)
    assert clip.duration_s == pytest.approx(0.5)


@pytest.mark.parametrize(
    "samples",
    [
        np.zeros((4, 2), dtype=np.float32),
        np.zeros(4, dtype=np.float64),
        np.zeros(4, dtype=np.int16),
    ],
)
def test_audio_clip_rejects_wrong_shape_or_dtype(samples: np.ndarray) -> None:
    with pytest.raises(ValueError, match="AudioClip"):
        AudioClip(samples, 16_000)


@pytest.mark.parametrize("rate", [0, -16_000])
def test_audio_clip_rejects_non_positive_rate(rate: int) -> None:
    with pytest.raises(ValueError, match="Sample rate"):
        AudioClip(np.zeros(4, dtype=np.float32), rate)


def test_stt_rate_check_rejects_other_rates_loudly() -> None:
    with pytest.raises(UnsupportedAudioError, match="22050"):
        require_stt_sample_rate(AudioClip(np.zeros(4, dtype=np.float32), 22_050))
    require_stt_sample_rate(AudioClip(np.zeros(4, dtype=np.float32), 16_000))


def test_model_not_found_error_points_at_make_models() -> None:
    assert "make models" in str(ModelNotFoundError(Path("x.onnx")))


def test_transcript_real_time_factor() -> None:
    transcript = Transcript("hallo", (), "fake", inference_s=0.5, audio_s=2.0)
    assert transcript.real_time_factor == pytest.approx(0.25)


def test_wav_round_trip_preserves_rate_and_samples(tmp_path: Path) -> None:
    samples = np.sin(np.linspace(0, 20, 1600)).astype(np.float32) * 0.5
    path = tmp_path / "clip.wav"
    write_wav(path, AudioClip(samples, 16_000))
    loaded = read_wav(path)
    assert loaded.sample_rate == 16_000
    assert loaded.samples.dtype == np.float32
    np.testing.assert_allclose(loaded.samples, samples, atol=1e-3)


def test_wav_writer_clips_out_of_range_samples(tmp_path: Path) -> None:
    path = tmp_path / "loud.wav"
    write_wav(path, AudioClip(np.array([2.0, -2.0], dtype=np.float32), 16_000))
    assert np.abs(read_wav(path).samples).max() <= 1.0


def test_read_wav_rejects_garbage(tmp_path: Path) -> None:
    path = tmp_path / "bad.wav"
    path.write_bytes(b"not a wav")
    with pytest.raises(UnsupportedAudioError, match=r"bad\.wav"):
        read_wav(path)


def test_resample_changes_length_and_rate() -> None:
    clip = AudioClip(np.zeros(22_050, dtype=np.float32), 22_050)
    out = resample_linear(clip, 16_000)
    assert out.sample_rate == 16_000
    assert len(out.samples) == 16_000
    assert out.samples.dtype == np.float32


def test_resample_preserves_a_low_frequency_tone() -> None:
    rate = 22_050
    t = np.arange(rate) / rate
    clip = AudioClip(np.sin(2 * np.pi * 100 * t).astype(np.float32), rate)
    out = resample_linear(clip, 16_000)
    expected = np.sin(2 * np.pi * 100 * np.arange(16_000) / 16_000)
    np.testing.assert_allclose(out.samples, expected, atol=0.02)


def test_resample_same_rate_and_empty_are_passthrough() -> None:
    clip = AudioClip(np.ones(10, dtype=np.float32), 16_000)
    np.testing.assert_array_equal(resample_linear(clip, 16_000).samples, clip.samples)
    assert len(resample_linear(AudioClip(np.zeros(0, dtype=np.float32), 8000), 16_000).samples) == 0


def test_resample_rejects_bad_target() -> None:
    with pytest.raises(ValueError, match="Target rate"):
        resample_linear(AudioClip(np.zeros(4, dtype=np.float32), 8000), 0)
