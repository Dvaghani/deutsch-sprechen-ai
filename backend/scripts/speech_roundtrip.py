"""Record (or load a WAV), transcribe, and speak the transcript back; print time per stage.

The transcript is spoken with the configured text-to-speech (Google Cloud Chirp 3 HD): each turn
sends text to Google and is billed to the GCP project. ``--stt google`` bills speech-to-text too.
"""

import argparse
import logging
import sys
import time
from pathlib import Path

from app.adapters.audio.devices import play, record_until_silence
from app.adapters.audio.endpointer import EndpointerConfig
from app.adapters.audio.resample import resample_linear
from app.adapters.audio.wav import read_wav
from app.adapters.stt.factory import STT_BACKENDS, SttBackend, create_stt
from app.adapters.tts.factory import create_tts
from app.ports.speech import STT_SAMPLE_RATE, AudioClip, SpeechError, SpeechToText, TextToSpeech
from app.settings import get_settings

logger = logging.getLogger("speech_roundtrip")


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stt", choices=STT_BACKENDS, default="whisper")
    parser.add_argument("--once", action="store_true", help="run one turn, then exit")
    parser.add_argument("--input-wav", type=Path, help="use this file instead of the microphone")
    parser.add_argument("--no-playback", action="store_true", help="do not play the audio")
    parser.add_argument("--silence-s", type=float, default=EndpointerConfig.silence_s)
    return parser.parse_args(argv)


def load_input_wav(path: Path) -> AudioClip:
    clip = read_wav(path)
    if clip.sample_rate != STT_SAMPLE_RATE:
        print(f"note: resampling {path.name} from {clip.sample_rate} Hz to {STT_SAMPLE_RATE} Hz")
        clip = resample_linear(clip, STT_SAMPLE_RATE)
    return clip


def run_turn(
    stt: SpeechToText,
    tts: TextToSpeech,
    clip: AudioClip,
    record_s: float,
    playback: bool,
) -> None:
    transcript = stt.transcribe(clip)
    print(f"Heard ({transcript.backend}): {transcript.text!r}")
    if transcript.words:
        print("  words: " + " ".join(f"{w.word}@{w.start_s:.2f}" for w in transcript.words))
    playback_s = 0.0
    tts_s = 0.0
    speech_s = 0.0
    if transcript.text:
        spoken = tts.synthesize(transcript.text)
        tts_s, speech_s = spoken.inference_s, spoken.audio.duration_s
        if playback:
            started = time.perf_counter()
            play(spoken.audio)
            playback_s = time.perf_counter() - started
    print(
        f"  record {record_s:.2f} s | STT {transcript.inference_s:.3f} s | TTS {tts_s:.3f} s | "
        f"playback {playback_s:.2f} s"
    )
    tts_rtf = tts_s / speech_s if speech_s else 0.0
    print(
        f"  input audio {transcript.audio_s:.2f} s, STT RTF {transcript.real_time_factor:.3f} | "
        f"output audio {speech_s:.2f} s, TTS RTF {tts_rtf:.3f}"
    )


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    settings = get_settings()
    backend: SttBackend = args.stt
    try:
        started = time.perf_counter()
        stt = create_stt(backend, settings)
        print(f"Loaded STT {backend} in {time.perf_counter() - started:.2f} s")
        started = time.perf_counter()
        tts = create_tts("de", settings)
        print(f"Built TTS in {time.perf_counter() - started:.2f} s")
        config = EndpointerConfig(silence_s=args.silence_s)
        while True:
            if args.input_wav is not None:
                clip, record_s = load_input_wav(args.input_wav), 0.0
            else:
                print("Speak now (calibrating for 0.3 s, then stops after silence)...")
                started = time.perf_counter()
                clip, reason = record_until_silence(config)
                record_s = time.perf_counter() - started
                print(f"  recording ended: {reason.value}")
            run_turn(stt, tts, clip, record_s, playback=not args.no_playback)
            if args.once or args.input_wav is not None:
                return 0
    except SpeechError as exc:
        logger.error("%s", exc)
        return 1
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    sys.exit(main())
