"""Linear-interpolation resampling (good enough for speech tests; not for production audio)."""

import numpy as np

from app.ports.speech import AudioClip


def resample_linear(clip: AudioClip, target_rate: int) -> AudioClip:
    if target_rate <= 0:
        raise ValueError(f"Target rate must be positive, got {target_rate}")
    if clip.sample_rate == target_rate or len(clip.samples) == 0:
        return AudioClip(clip.samples, target_rate)
    new_length = max(1, round(len(clip.samples) * target_rate / clip.sample_rate))
    source_positions = np.arange(len(clip.samples), dtype=np.float64)
    target_positions = np.arange(new_length, dtype=np.float64) * clip.sample_rate / target_rate
    resampled = np.interp(target_positions, source_positions, clip.samples.astype(np.float64))
    return AudioClip(resampled.astype(np.float32), target_rate)
