import {
  ArrowRight,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Mic,
  Pause,
  Play,
  RotateCcw,
  SkipBack,
  SkipForward,
  Square,
  Volume2,
  VolumeX,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";

import type { ApiClient } from "../api/client";
import { useAudioPlayback } from "../contexts/audioPlayback";
import type { NarrationCue, QuickCheck, Slide } from "../domain/schemas";
import { matchExpectedAnswer } from "../domain/text";
import { useNarrationPlayer, type NarrationPlayerState } from "../hooks/useNarrationPlayer";
import { AnswerInputBar } from "./AnswerInputBar";
import { BlockRenderer } from "./blocks/BlockRenderer";
import { GermanWords } from "./GermanWords";
import { HighlightedGerman } from "./HighlightedGerman";
import { SayItCard } from "./SayItCard";
import { SpeakButton } from "./SpeakButton";
import { SpeechCaption } from "./SpeechCaption";
import { SpokenDiff } from "./SpokenDiff";

export interface SlidePlayerProps {
  readonly lessonId: string;
  readonly slides: readonly Slide[];
  readonly apiClient: ApiClient;
  readonly slideIndex?: number;
  readonly onSlideChange?: (nextIndex: number) => void;
  readonly pauseSignal?: number;
  readonly hasExercises?: boolean;
  readonly onGoToExercises?: () => void;
  /** Optional externally managed narration player (shared with side-panel Transcript). */
  readonly externalPlayer?: NarrationPlayerState;
  readonly skipNarration?: boolean;
  readonly onToggleSkipNarration?: () => void;
  /** Show a subtle one-line caption whisper above the floating pill (e.g. when side panel is collapsed). */
  readonly showCompactCaption?: boolean;
}

type CheckFeedback =
  | { readonly status: "idle" }
  | { readonly status: "matched"; readonly matched: string }
  | {
      readonly status: "retry";
      readonly expected: readonly string[];
      readonly submitted: string;
      readonly fromVoice: boolean;
    };

function isCueFor(
  cue: NarrationCue | null,
  target: NarrationCue["target"],
  index?: number,
): boolean {
  if (cue?.target !== target) {
    return false;
  }
  if (index !== undefined) {
    return cue.index === index;
  }
  return true;
}

function isEditableTarget(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) {
    return false;
  }
  const tagName = target.tagName;
  return (
    tagName === "INPUT" ||
    tagName === "TEXTAREA" ||
    tagName === "SELECT" ||
    target.isContentEditable
  );
}

interface QuickCheckPanelProps {
  readonly inputId: string;
  readonly check: QuickCheck;
  readonly checkIndex: number;
  readonly totalChecks: number;
  readonly apiClient: ApiClient;
  readonly onContinue: () => void;
}

function QuickCheckPanel({
  inputId,
  check,
  checkIndex,
  totalChecks,
  apiClient,
  onContinue,
}: QuickCheckPanelProps) {
  const audio = useAudioPlayback();
  const [answer, setAnswer] = useState("");
  const [feedback, setFeedback] = useState<CheckFeedback>({ status: "idle" });
  const [showHint, setShowHint] = useState(false);

  const handleSubmit = (overrideValue?: string, fromVoice = false) => {
    const candidate = overrideValue ?? answer;
    const matched = matchExpectedAnswer(candidate, check.expected);
    if (matched !== null) {
      setFeedback({ status: "matched", matched });
    } else {
      setFeedback({
        status: "retry",
        expected: check.expected,
        submitted: candidate.trim(),
        fromVoice,
      });
    }
  };

  const primaryExpected = check.expected[0] ?? "";

  return (
    <div
      className="quick-check"
      role="region"
      aria-label={`Quick check ${String(checkIndex + 1)} of ${String(totalChecks)}`}
      data-testid="quick-check-panel"
    >
      <div className="quick-check__header">
        <span className="quick-check__eyebrow">
          Your turn{totalChecks > 1 ? ` · ${String(checkIndex + 1)} of ${String(totalChecks)}` : ""}
        </span>
        {check.hint_en !== null ? (
          <button
            type="button"
            className="btn btn--ghost btn--xs"
            aria-expanded={showHint}
            onClick={() => {
              setShowHint((prev) => !prev);
            }}
          >
            {showHint ? "Hide hint" : "Hint"}
          </button>
        ) : null}
      </div>

      <p className="quick-check__question">
        <SpeechCaption markup={check.question} />
      </p>

      {showHint && check.hint_en !== null ? (
        <p className="quick-check__hint">{check.hint_en}</p>
      ) : null}

      <AnswerInputBar
        id={inputId}
        value={answer}
        onChange={(nextValue) => {
          setAnswer(nextValue);
          if (feedback.status === "retry") {
            setFeedback({ status: "idle" });
          }
        }}
        onSubmit={handleSubmit}
        apiClient={apiClient}
        inputLabel="Quick check answer in German"
        submitLabel="Check"
        disabled={feedback.status === "matched"}
      />

      {feedback.status === "matched" ? (
        <div className="feedback feedback--good feedback--inline" role="status">
          <div className="feedback__lead">
            <CheckCircle2 size={17} aria-hidden="true" />
            <p>
              Nice work —{" "}
              <strong lang="de">
                <GermanWords text={feedback.matched} />
              </strong>
            </p>
          </div>
          <button type="button" className="btn btn--primary btn--compact" onClick={onContinue}>
            <span>{checkIndex + 1 < totalChecks ? "Next check" : "Finish slide"}</span>
            <ArrowRight size={15} aria-hidden="true" />
          </button>
        </div>
      ) : null}

      {feedback.status === "retry" ? (
        <div className="feedback feedback--soft" role="status">
          {feedback.fromVoice ? (
            <p className="feedback__heard">
              I heard: <SpokenDiff heard={feedback.submitted} expected={primaryExpected} />
            </p>
          ) : null}
          <p>
            Almost there — try{" "}
            <strong lang="de">
              <GermanWords text={primaryExpected} />
            </strong>
            {feedback.expected.length > 1 ? (
              <>
                {" "}
                (also accepted:{" "}
                <span lang="de">
                  <GermanWords text={feedback.expected.slice(1).join(" / ")} />
                </span>
                )
              </>
            ) : null}
            .
          </p>
          <div className="feedback__actions">
            <button
              type="button"
              className="btn btn--secondary btn--compact"
              onClick={() => {
                setAnswer("");
                setFeedback({ status: "idle" });
              }}
            >
              <RotateCcw size={14} aria-hidden="true" />
              <span>Try again</span>
            </button>
            {primaryExpected.length > 0 ? (
              <button
                type="button"
                className="btn btn--secondary btn--compact"
                onClick={() => {
                  void audio.playGerman(primaryExpected);
                }}
              >
                <Volume2 size={14} aria-hidden="true" />
                <span>Hear it</span>
              </button>
            ) : null}
            <button type="button" className="btn btn--ghost btn--compact" onClick={onContinue}>
              <span>Continue</span>
              <ArrowRight size={14} aria-hidden="true" />
            </button>
          </div>
        </div>
      ) : null}
    </div>
  );
}

interface SlideStageViewProps {
  readonly lessonId: string;
  readonly slideIndex: number;
  readonly slideCount: number;
  readonly slide: Slide;
  readonly skipNarration: boolean;
  readonly pauseSignal: number;
  readonly apiClient: ApiClient;
  readonly hasExercises: boolean;
  readonly player: NarrationPlayerState;
  readonly showCompactCaption: boolean;
  readonly onToggleSkipNarration: () => void;
  readonly onPreviousSlide: () => void;
  readonly onNextSlide: () => void;
  readonly onGoToExercises?: () => void;
}

function SlideStageView({
  lessonId,
  slideIndex,
  slideCount,
  slide,
  skipNarration,
  pauseSignal,
  apiClient,
  hasExercises,
  player,
  showCompactCaption,
  onToggleSkipNarration,
  onPreviousSlide,
  onNextSlide,
  onGoToExercises,
}: SlideStageViewProps) {
  const lastPauseSignalRef = useRef(pauseSignal);
  useEffect(() => {
    if (pauseSignal !== lastPauseSignalRef.current) {
      lastPauseSignalRef.current = pauseSignal;
      player.pause();
    }
  }, [pauseSignal, player]);

  const hasPreviousSlide = slideIndex > 0;
  const hasNextSlide = slideIndex + 1 < slideCount;
  const hasBlocks = slide.blocks.length > 0;

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.metaKey || event.ctrlKey || event.altKey || isEditableTarget(event.target)) {
        return;
      }
      if (event.key === "ArrowLeft" && hasPreviousSlide) {
        event.preventDefault();
        onPreviousSlide();
      } else if (event.key === "ArrowRight" && hasNextSlide) {
        event.preventDefault();
        onNextSlide();
      } else if (
        event.key === " " &&
        !(event.target instanceof HTMLButtonElement) &&
        !(event.target instanceof HTMLAnchorElement) &&
        !(event.target instanceof HTMLElement && event.target.getAttribute("role") === "button")
      ) {
        event.preventDefault();
        player.togglePlayPause();
      } else if (event.key === "r" || event.key === "R") {
        event.preventDefault();
        player.replayCurrent();
      }
    };

    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [hasNextSlide, hasPreviousSlide, onNextSlide, onPreviousSlide, player]);

  const cue = player.activeCue;

  return (
    <section className="slide-player" aria-label="Lesson slides">
      <article className="slide-card">
        <div className="slide-card__header">
          <h2
            className={`slide-card__title${isCueFor(cue, "title") ? " cue-target--active" : ""}`}
            data-cue-active={isCueFor(cue, "title") ? "true" : "false"}
          >
            {slide.title}
          </h2>
          <span className="slide-card__index" aria-live="polite">
            {slideIndex + 1} / {slideCount}
          </span>
        </div>

        <div className={`slide-card__body${hasBlocks ? " slide-card__body--split" : ""}`}>
          <div className="slide-card__copy">
            <p
              className={`slide-card__explanation${isCueFor(cue, "explanation") ? " cue-target--active" : ""}`}
              data-cue-active={isCueFor(cue, "explanation") ? "true" : "false"}
            >
              {slide.explanation_en}
            </p>

            {slide.examples.length > 0 ? (
              <ul className="slide-examples" aria-label="German examples">
                {slide.examples.map((example, index) => {
                  const active = isCueFor(cue, "example", index);
                  return (
                    <li
                      key={`${example.de}-${String(index)}`}
                      className={`slide-example${active ? " cue-target--active" : ""}`}
                      data-cue-active={active ? "true" : "false"}
                      data-example-index={index}
                    >
                      <div className="de-row">
                        <p className="slide-example__de">
                          <HighlightedGerman text={example.de} highlight={example.highlight} />
                        </p>
                        <SpeakButton text={example.de} size="xs" />
                      </div>
                      <p className="slide-example__en">{example.en}</p>
                    </li>
                  );
                })}
              </ul>
            ) : null}

            {slide.say_it !== null && player.stage !== "say_it" ? (
              <div
                className={`slide-say-it${isCueFor(cue, "say_it") ? " cue-target--active" : ""}`}
                data-cue-active={isCueFor(cue, "say_it") ? "true" : "false"}
              >
                <div className="slide-say-it__header">
                  <span className="slide-say-it__label">Say it aloud</span>
                  <div className="slide-say-it__actions">
                    <SpeakButton text={slide.say_it} size="xs" />
                    <button
                      type="button"
                      className="btn btn--ghost btn--xs"
                      onClick={() => {
                        player.jumpToSayIt();
                      }}
                    >
                      <Mic size={13} aria-hidden="true" />
                      <span>Practice</span>
                    </button>
                  </div>
                </div>
                <p lang="de" className="slide-say-it__text">
                  <GermanWords text={slide.say_it} />
                </p>
              </div>
            ) : null}
          </div>

          {hasBlocks ? (
            <div className="slide-blocks">
              {slide.blocks.map((block, index) => (
                <BlockRenderer
                  key={`${block.type}-${String(index)}`}
                  block={block}
                  active={isCueFor(cue, "block", index)}
                />
              ))}
            </div>
          ) : null}
        </div>
      </article>

      {/* Interactive turn cards calmly docked below the slide card (never overlapping slide content) */}
      {player.stage === "say_it" && slide.say_it !== null ? (
        <SayItCard
          key={`${lessonId}-${String(slideIndex)}-say-it`}
          sentence={slide.say_it}
          apiClient={apiClient}
          onContinue={() => {
            player.completeSayIt(true);
          }}
        />
      ) : null}

      {player.stage === "check" && player.currentCheck !== null ? (
        <QuickCheckPanel
          key={`${lessonId}-${String(slideIndex)}-check-${String(player.checkIndex)}`}
          inputId={`quick-check-${lessonId}-${String(slideIndex)}-${String(player.checkIndex)}`}
          check={player.currentCheck}
          checkIndex={player.checkIndex}
          totalChecks={player.totalChecks}
          apiClient={apiClient}
          onContinue={player.advanceCheck}
        />
      ) : null}

      {player.stage === "done" ? (
        <div className="feedback feedback--good feedback--inline slide-done-banner" role="status">
          <div className="feedback__lead">
            <CheckCircle2 size={17} aria-hidden="true" />
            <p>Slide complete.</p>
          </div>
          <div className="feedback__actions">
            <button
              type="button"
              className="btn btn--secondary btn--compact"
              onClick={player.replayCurrent}
            >
              <RotateCcw size={14} aria-hidden="true" />
              <span>Replay</span>
            </button>
            {hasNextSlide ? (
              <button type="button" className="btn btn--primary btn--compact" onClick={onNextSlide}>
                <span>Next slide</span>
                <ArrowRight size={15} aria-hidden="true" />
              </button>
            ) : hasExercises && onGoToExercises !== undefined ? (
              <button
                type="button"
                className="btn btn--primary btn--compact"
                onClick={onGoToExercises}
              >
                <span>Start exercises</span>
                <ArrowRight size={15} aria-hidden="true" />
              </button>
            ) : null}
          </div>
        </div>
      ) : null}

      {/* Calm footer dock: optional whisper caption + floating narration pill + slide arrows */}
      <div className="slide-dock">
        {player.audioUnavailable && !skipNarration ? (
          <p className="slide-dock__notice" role="status">
            Audio unavailable — follow along in the transcript or step through manually.
          </p>
        ) : null}

        {showCompactCaption &&
        slide.narration !== null &&
        player.stage === "step" &&
        player.currentStep !== null ? (
          <div className="caption-whisper" aria-live="polite" data-testid="narration-caption">
            <SpeechCaption markup={player.currentStep.say} />
          </div>
        ) : null}

        <div className="slide-dock__row">
          <button
            type="button"
            className="btn btn--ghost btn--compact slide-nav-btn"
            onClick={onPreviousSlide}
            disabled={!hasPreviousSlide}
            aria-keyshortcuts="ArrowLeft"
            aria-label="Previous slide"
          >
            <ChevronLeft size={18} aria-hidden="true" />
            <span>Previous</span>
          </button>

          {slide.narration !== null ? (
            <div className="narration-pill" role="toolbar" aria-label="Narration controls">
              <button
                type="button"
                className="icon-btn"
                onClick={player.previousStep}
                disabled={player.stage === "step" && player.stepIndex === 0}
                aria-label="Previous step"
                title="Previous step"
              >
                <SkipBack size={15} aria-hidden="true" />
              </button>

              <button
                type="button"
                className="narration-pill__play"
                onClick={player.togglePlayPause}
                disabled={skipNarration}
                aria-label={player.isPlaying ? "Pause narration" : "Play narration"}
                aria-keyshortcuts="Space"
                title={player.isPlaying ? "Pause (Space)" : "Play narration (Space)"}
              >
                {player.isPlaying ? (
                  <Pause size={16} fill="currentColor" aria-hidden="true" />
                ) : (
                  <Play size={16} fill="currentColor" aria-hidden="true" />
                )}
              </button>

              {player.isPlaying ? (
                <button
                  type="button"
                  className="icon-btn narration-pill__stop"
                  onClick={player.stopPlayback}
                  aria-label="Stop narration"
                  title="Stop (Esc)"
                >
                  <Square size={13} fill="currentColor" aria-hidden="true" />
                </button>
              ) : null}

              <button
                type="button"
                className="icon-btn"
                onClick={player.nextStep}
                disabled={player.stage === "done"}
                aria-label={
                  player.stage === "step" && player.stepIndex + 1 >= player.totalSteps
                    ? "Go to quick check"
                    : "Next step"
                }
                title="Next step"
              >
                <SkipForward size={15} aria-hidden="true" />
              </button>

              <div className="narration-dots" aria-label="Narration progress">
                {slide.narration.steps.map((_, idx) => {
                  const isActive = player.stage === "step" && player.stepIndex === idx;
                  const isDone =
                    player.stage === "say_it" ||
                    player.stage === "check" ||
                    player.stage === "done" ||
                    (player.stage === "step" && idx < player.stepIndex);
                  return (
                    <button
                      key={idx}
                      type="button"
                      className={`narration-dot${isActive ? " narration-dot--active" : ""}${isDone ? " narration-dot--done" : ""}`}
                      aria-label={`Jump to step ${String(idx + 1)}`}
                      aria-current={isActive ? "step" : undefined}
                      onClick={() => {
                        player.jumpToStep(idx, true);
                      }}
                    />
                  );
                })}
              </div>

              <button
                type="button"
                className={`icon-btn${skipNarration ? " icon-btn--active" : ""}`}
                aria-pressed={skipNarration}
                aria-label={skipNarration ? "Narration muted" : "Mute narration"}
                title={skipNarration ? "Turn narration back on" : "Mute narration"}
                onClick={() => {
                  player.stopPlayback();
                  onToggleSkipNarration();
                }}
              >
                {skipNarration ? (
                  <VolumeX size={15} aria-hidden="true" />
                ) : (
                  <Volume2 size={15} aria-hidden="true" />
                )}
              </button>
            </div>
          ) : (
            <div />
          )}

          {hasNextSlide ? (
            <button
              type="button"
              className="btn btn--ghost btn--compact slide-nav-btn"
              onClick={onNextSlide}
              aria-keyshortcuts="ArrowRight"
              aria-label="Next slide"
            >
              <span>Next</span>
              <ChevronRight size={18} aria-hidden="true" />
            </button>
          ) : hasExercises && onGoToExercises !== undefined ? (
            <button
              type="button"
              className="btn btn--primary btn--compact slide-nav-btn"
              onClick={onGoToExercises}
            >
              <span>Start exercises</span>
              <ArrowRight size={16} aria-hidden="true" />
            </button>
          ) : (
            <button
              type="button"
              className="btn btn--ghost btn--compact slide-nav-btn"
              disabled
              aria-label="Next slide"
            >
              <span>Next</span>
              <ChevronRight size={18} aria-hidden="true" />
            </button>
          )}
        </div>
      </div>
    </section>
  );
}

interface StandaloneSlideStageProps {
  readonly lessonId: string;
  readonly slideIndex: number;
  readonly slideCount: number;
  readonly slide: Slide;
  readonly skipNarration: boolean;
  readonly pauseSignal: number;
  readonly apiClient: ApiClient;
  readonly hasExercises: boolean;
  readonly showCompactCaption: boolean;
  readonly onToggleSkipNarration: () => void;
  readonly onPreviousSlide: () => void;
  readonly onNextSlide: () => void;
  readonly onGoToExercises?: () => void;
}

function StandaloneSlideStage(props: StandaloneSlideStageProps) {
  const player = useNarrationPlayer({
    lessonId: props.lessonId,
    slideIndex: props.slideIndex,
    narration: props.slide.narration,
    hasSayIt: props.slide.say_it !== null,
    skipNarration: props.skipNarration,
    apiClient: props.apiClient,
  });

  return <SlideStageView {...props} player={player} />;
}

export function SlidePlayer({
  lessonId,
  slides,
  apiClient,
  slideIndex: controlledSlideIndex,
  onSlideChange,
  pauseSignal = 0,
  hasExercises = false,
  onGoToExercises,
  externalPlayer,
  skipNarration: controlledSkipNarration,
  onToggleSkipNarration: controlledToggleSkipNarration,
  showCompactCaption = true,
}: SlidePlayerProps) {
  const [uncontrolledSlideIndex, setUncontrolledSlideIndex] = useState(0);
  const [uncontrolledSkipNarration, setUncontrolledSkipNarration] = useState(false);

  const rawIndex = controlledSlideIndex ?? uncontrolledSlideIndex;
  const safeIndex = Math.min(Math.max(0, rawIndex), Math.max(0, slides.length - 1));
  const slide = slides[safeIndex];
  const skipNarration = controlledSkipNarration ?? uncontrolledSkipNarration;
  const toggleSkipNarration =
    controlledToggleSkipNarration ??
    (() => {
      setUncontrolledSkipNarration((prev) => !prev);
    });

  const updateSlideIndex = (nextIndex: number) => {
    const clamped = Math.min(Math.max(0, nextIndex), Math.max(0, slides.length - 1));
    if (onSlideChange !== undefined) {
      onSlideChange(clamped);
    } else {
      setUncontrolledSlideIndex(clamped);
    }
  };

  if (slide === undefined) {
    return null;
  }

  const stageProps = {
    lessonId,
    slideIndex: safeIndex,
    slideCount: slides.length,
    slide,
    skipNarration,
    pauseSignal,
    apiClient,
    hasExercises,
    showCompactCaption,
    onToggleSkipNarration: toggleSkipNarration,
    onPreviousSlide: () => {
      updateSlideIndex(safeIndex - 1);
    },
    onNextSlide: () => {
      updateSlideIndex(safeIndex + 1);
    },
    onGoToExercises,
  };

  if (externalPlayer !== undefined) {
    return <SlideStageView {...stageProps} player={externalPlayer} />;
  }

  return <StandaloneSlideStage key={`${lessonId}-${String(safeIndex)}`} {...stageProps} />;
}
