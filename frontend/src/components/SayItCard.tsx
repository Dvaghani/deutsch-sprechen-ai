import { ArrowRight, CheckCircle2, Keyboard, RotateCcw, Volume2 } from "lucide-react";
import { useCallback, useEffect, useRef, useState, type SyntheticEvent } from "react";

import type { ApiClient } from "../api/client";
import { checkExistingMicPermission, hasMicPermissionGranted } from "../audio/speechCapture";
import { useAudioPlayback } from "../contexts/audioPlayback";
import { matchExpectedAnswer } from "../domain/text";
import { useSpeechCapture } from "../hooks/useSpeechCapture";
import { GermanWords } from "./GermanWords";
import { MicButton } from "./MicButton";
import { SpeakButton } from "./SpeakButton";
import { SpokenDiff } from "./SpokenDiff";

export interface SayItCardProps {
  readonly sentence: string;
  readonly apiClient: ApiClient;
  readonly onContinue: () => void;
}

type SayItOutcome =
  | { readonly status: "idle" }
  | { readonly status: "matched"; readonly heard: string }
  | { readonly status: "retry"; readonly heard: string; readonly fromVoice: boolean };

const AUTO_CONTINUE_DELAY_MS = 1_300;

/**
 * Calm "Your turn" card shown when narration pauses at a slide's `say_it` moment.
 * Auto-starts listening if microphone permission was already granted; otherwise waits for
 * a click on the mic button or lets the learner type instead.
 */
export function SayItCard({ sentence, apiClient, onContinue }: SayItCardProps) {
  const audio = useAudioPlayback();
  const [outcome, setOutcome] = useState<SayItOutcome>({ status: "idle" });
  const [showTyping, setShowTyping] = useState(false);
  const [typedValue, setTypedValue] = useState("");

  const autoContinueTimerRef = useRef<number | null>(null);
  const autoStartedRef = useRef(false);
  const onContinueRef = useRef(onContinue);

  useEffect(() => {
    onContinueRef.current = onContinue;
  }, [onContinue]);

  const clearAutoTimer = useCallback(() => {
    if (autoContinueTimerRef.current !== null) {
      window.clearTimeout(autoContinueTimerRef.current);
      autoContinueTimerRef.current = null;
    }
  }, []);

  useEffect(() => {
    return () => {
      clearAutoTimer();
    };
  }, [clearAutoTimer]);

  const evaluateAnswer = useCallback(
    (rawText: string, fromVoice: boolean) => {
      const trimmed = rawText.trim();
      if (trimmed.length === 0) {
        return;
      }
      const matched = matchExpectedAnswer(trimmed, [sentence]);
      if (matched !== null) {
        setOutcome({ status: "matched", heard: trimmed });
        clearAutoTimer();
        autoContinueTimerRef.current = window.setTimeout(() => {
          onContinueRef.current();
        }, AUTO_CONTINUE_DELAY_MS);
      } else {
        setOutcome({ status: "retry", heard: trimmed, fromVoice });
      }
    },
    [clearAutoTimer, sentence],
  );

  const capture = useSpeechCapture({
    apiClient,
    onTranscript: (transcript) => {
      evaluateAnswer(transcript, true);
    },
  });

  // Start listening automatically ONLY if microphone permission was already granted earlier.
  useEffect(() => {
    if (autoStartedRef.current) {
      return;
    }
    let cancelled = false;
    const maybeAutoStart = async () => {
      const granted = hasMicPermissionGranted() || (await checkExistingMicPermission());
      if (!cancelled && granted && !autoStartedRef.current) {
        autoStartedRef.current = true;
        void capture.start();
      }
    };
    void maybeAutoStart();
    return () => {
      cancelled = true;
    };
  }, [capture]);

  const handleTryAgain = () => {
    clearAutoTimer();
    setOutcome({ status: "idle" });
    setTypedValue("");
    void capture.start();
  };

  const handleHearIt = () => {
    capture.cancel();
    void audio.playGerman(sentence);
  };

  const handleContinueNow = () => {
    clearAutoTimer();
    capture.cancel();
    audio.stopAll();
    onContinue();
  };

  const handleTypedSubmit = (event: SyntheticEvent<HTMLFormElement>) => {
    event.preventDefault();
    evaluateAnswer(typedValue, false);
  };

  return (
    <div
      className="say-it-card"
      role="region"
      aria-label="Your turn — say it aloud"
      data-testid="say-it-card"
    >
      <div className="say-it-card__top">
        <span className="say-it-card__eyebrow">Your turn</span>
        <div className="say-it-card__top-actions">
          <button
            type="button"
            className="btn btn--ghost btn--xs"
            onClick={() => {
              setShowTyping((prev) => !prev);
            }}
            aria-expanded={showTyping}
          >
            <Keyboard size={14} aria-hidden="true" />
            <span>{showTyping ? "Hide keyboard" : "Type instead"}</span>
          </button>
          <button type="button" className="btn btn--ghost btn--xs" onClick={handleContinueNow}>
            <span>Skip</span>
            <ArrowRight size={14} aria-hidden="true" />
          </button>
        </div>
      </div>

      <div className="say-it-card__sentence-row">
        <p lang="de" className="say-it-card__sentence">
          <GermanWords text={sentence} />
        </p>
        <SpeakButton text={sentence} size="sm" label={`Hear again: ${sentence}`} />
      </div>

      {outcome.status === "idle" ? (
        <div className="say-it-card__mic-area">
          <MicButton
            capture={capture}
            size="lg"
            idleLabel="Say it aloud"
            listeningLabel="Stop listening"
            showStatusText
          />
          <p className="say-it-card__hint">
            {capture.status === "listening"
              ? "Speak clearly, then pause for a moment — or tap again to finish."
              : capture.status === "thinking"
                ? "Checking what you said…"
                : "Tap the microphone to speak, or hold to talk."}
          </p>
        </div>
      ) : null}

      {capture.error !== null ? (
        <p className="mic-error" role="status">
          {capture.error}
        </p>
      ) : null}

      {outcome.status === "matched" ? (
        <div className="feedback feedback--good feedback--inline" role="status">
          <div className="feedback__lead">
            <CheckCircle2 size={18} aria-hidden="true" />
            <p>
              Sounded great —{" "}
              <strong lang="de">
                <GermanWords text={sentence} />
              </strong>
            </p>
          </div>
          <button
            type="button"
            className="btn btn--primary btn--compact"
            onClick={handleContinueNow}
          >
            <span>Continue</span>
            <ArrowRight size={15} aria-hidden="true" />
          </button>
        </div>
      ) : null}

      {outcome.status === "retry" ? (
        <div className="feedback feedback--soft" role="status">
          <p className="feedback__heard">
            {outcome.fromVoice ? "I heard: " : "You wrote: "}
            <SpokenDiff heard={outcome.heard} expected={sentence} />
          </p>
          <p className="feedback__gentle-note">
            Close — listen once more or try saying it again (speech recognition can sometimes
            mishear short endings).
          </p>
          <div className="feedback__actions">
            <button
              type="button"
              className="btn btn--primary btn--compact"
              onClick={handleTryAgain}
            >
              <RotateCcw size={14} aria-hidden="true" />
              <span>Try again</span>
            </button>
            <button
              type="button"
              className="btn btn--secondary btn--compact"
              onClick={handleHearIt}
            >
              <Volume2 size={14} aria-hidden="true" />
              <span>Hear it</span>
            </button>
            <button
              type="button"
              className="btn btn--ghost btn--compact"
              onClick={handleContinueNow}
            >
              <span>Continue</span>
              <ArrowRight size={14} aria-hidden="true" />
            </button>
          </div>
        </div>
      ) : null}

      {showTyping && outcome.status !== "matched" ? (
        <form className="say-it-card__type-form" onSubmit={handleTypedSubmit}>
          <label htmlFor="say-it-type-input" className="sr-only">
            Type the German sentence instead
          </label>
          <input
            id="say-it-type-input"
            type="text"
            className="answer-input-bar__input"
            lang="de"
            value={typedValue}
            onChange={(event) => {
              setTypedValue(event.target.value);
            }}
            placeholder="Type the sentence in German…"
          />
          <button
            type="submit"
            className="btn btn--secondary btn--compact"
            disabled={typedValue.trim().length === 0}
          >
            Check
          </button>
        </form>
      ) : null}
    </div>
  );
}
