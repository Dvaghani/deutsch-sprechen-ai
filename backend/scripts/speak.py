"""Speak text with mixed languages: English by default, German inside ``{de:...}``.

Uses the configured text-to-speech (Google Cloud Chirp 3 HD): every run sends the text to Google
and is billed to the GCP project, and needs credentials (GOOGLE_APPLICATION_CREDENTIALS).

Example: make speak ARGS='"Hund is masculine, so {de:der} becomes {de:den}."'
"""

import argparse
import logging
import sys
import time
from pathlib import Path

from app.adapters.audio.devices import play
from app.adapters.audio.wav import write_wav
from app.adapters.tts.factory import create_speaker
from app.domain.speech_markup import SpeechMarkupError, parse_speech_markup
from app.ports.speech import SpeechError
from app.settings import get_settings

logger = logging.getLogger("speak")


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("text", help="text with {de:...} markup for German parts")
    parser.add_argument("--out", type=Path, help="write the audio to this WAV file")
    parser.add_argument("--no-playback", action="store_true", help="do not play the audio")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    try:
        segments = parse_speech_markup(args.text)
    except SpeechMarkupError as exc:
        logger.error("%s", exc)
        return 2
    if not segments:
        logger.error("Nothing to speak")
        return 2
    settings = get_settings()
    try:
        started = time.perf_counter()
        speaker = create_speaker(settings)
        print(f"Built voices in {time.perf_counter() - started:.2f} s")
        # Each segment is timed on its own for the printout, then the whole text is joined.
        for segment in segments:
            spoken = speaker.speak([segment])
            print(
                f"  [{segment.language}] {segment.text!r}: synthesis {spoken.inference_s:.3f} s, "
                f"audio {spoken.audio.duration_s:.2f} s"
            )
        result = speaker.speak(segments)
        print(
            f"Total: synthesis {result.inference_s:.3f} s, audio {result.audio.duration_s:.2f} s "
            f"at {result.audio.sample_rate} Hz"
        )
        if args.out is not None:
            write_wav(args.out, result.audio)
            print(f"Wrote {args.out}")
        if not args.no_playback:
            play(result.audio)
    except SpeechError as exc:
        logger.error("%s", exc)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
