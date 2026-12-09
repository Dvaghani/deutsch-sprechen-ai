import { useEffect, useState } from "react";

import type { ApiClient } from "../api/client";
import type { NarrationCue, QuickCheck, Slide } from "../domain/schemas";
import { matchExpectedAnswer } from "../domain/text";
import { useNarrationPlayer } from "../hooks/useNarrationPlayer";
import { AnswerInputBar } from "./AnswerInputBar";
import { BlockRenderer } from "./blocks/BlockRenderer";
import { HighlightedGerman } from "./HighlightedGerman";
import { SpeechCaption } from "./SpeechCaption";

export interface SlidePlayerProps {
  readonly lessonId: string;
  readonly slides: readonly Slide[];
  readonly apiClient: ApiClient;
}

type CheckFeedback =
  | { readonly status: "idle" }
  | { readonly status: "matched"; readonly matched: string }
  | { readonly status: "retry"; readonly expected: readonly string[]; readonly submitted: string };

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
  readonly onContinue: () => void;
}

function QuickCheckPanel({
  inputId,
  check,
  checkIndex,
  totalChecks,
  onContinue,
}: QuickCheckPanelProps) {
  const [answer, setAnswer] = useState("");
  const [feedback, setFeedback] = useState<CheckFeedback>({ status: "idle" });
  const [showHint, setShowHint] = useState(false);

  const handleSubmit = () => {
    const matched = matchExpectedAnswer(answer, check.expected);
    if (matched !== null) {
      setFeedback({ status: "matched", matched });
    } else {
      setFeedback({
        status: "retry",
        expected: check.expected,
        submitted: answer.trim(),
      });
    }
  };

  return (
    <div
      className="quick-check"
      role="region"
      aria-label={`Quick check ${String(checkIndex + 1)} of ${String(totalChecks)}`}
      data-testid="quick-check-panel"
    >
      <div className="quick-check__header">
        <span className="pill">
          Quick check {checkIndex + 1} of {totalChecks}
        </span>
        {check.hint_en !== null ? (
          <button
            type="button"
            className="btn btn--chip"
            aria-expanded={showHint}
            onClick={() => {
              setShowHint((prev) => !prev);
            }}
          >
            {showHint ? "Hide hint" : "Show hint"}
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
        inputLabel="Quick check answer in German"
        submitLabel="Check"
        disabled={feedback.status === "matched"}
      />

      {feedback.status === "matched" ? (
        <div className="feedback feedback--good" role="status">
          <p>
            Nice work! <strong lang="de">{feedback.matched}</strong>
          </p>
          <button type="button" className="btn btn--primary" onClick={onContinue}>
            {checkIndex + 1 < totalChecks ? "Next quick check" : "Finish slide"}
          </button>
        </div>
      ) : null}

      {feedback.status === "retry" ? (
        <div className="feedback feedback--soft" role="status">
          <p>
            Almost there — try <strong lang="de">{feedback.expected[0]}</strong>
            {feedback.expected.length > 1 ? (
              <>
                {" "}
                (also accepted: <span lang="de">{feedback.expected.slice(1).join(" / ")}</span>)
              </>
            ) : null}
            .
          </p>
          <div className="feedback__actions">
            <button
              type="button"
              className="btn btn--secondary"
              onClick={() => {
                setAnswer("");
                setFeedback({ status: "idle" });
              }}
            >
              Try again
            </button>
            <button type="button" className="btn btn--link" onClick={onContinue}>
              Continue anyway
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
  readonly apiClient: ApiClient;
  readonly onToggleSkipNarration: () => void;
  readonly onPreviousSlide: () => void;
  readonly onNextSlide: () => void;
}

function SlideStageView({
  lessonId,
  slideIndex,
  slideCount,
  slide,
  skipNarration,
  apiClient,
  onToggleSkipNarration,
  onPreviousSlide,
  onNextSlide,
}: SlideStageViewProps) {
  const player = useNarrationPlayer({
    lessonId,
    slideIndex,
    narration: slide.narration,
    skipNarration,
    apiClient,
  });

  const hasPreviousSlide = slideIndex > 0;
  const hasNextSlide = slideIndex + 1 < slideCount;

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
        !(event.target instanceof HTMLAnchorElement)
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
      <div className="slide-player__topbar">
        <span className="slide-player__counter" aria-live="polite">
          Slide {slideIndex + 1} of {slideCount}
        </span>

        <div className="slide-player__nav">
          <button
            type="button"
            className="btn btn--secondary"
            onClick={onPreviousSlide}
            disabled={!hasPreviousSlide}
            aria-keyshortcuts="ArrowLeft"
          >
            ← Previous slide
          </button>
          <button
            type="button"
            className="btn btn--secondary"
            onClick={onNextSlide}
            disabled={!hasNextSlide}
            aria-keyshortcuts="ArrowRight"
          >
            Next slide →
          </button>
        </div>
      </div>

      {slide.narration !== null ? (
        <div className="narration-bar" aria-label="Narration controls">
          <div className="narration-bar__controls">
            <button
              type="button"
              className="btn btn--primary"
              onClick={player.togglePlayPause}
              disabled={skipNarration}
              aria-keyshortcuts="Space"
            >
              {player.isPlaying ? "Pause" : "Play narration"}
            </button>

            <button
              type="button"
              className="btn btn--secondary"
              onClick={player.replayCurrent}
              disabled={skipNarration}
              aria-keyshortcuts="r"
            >
              Replay step
            </button>

            {player.stage === "step" ? (
              <button type="button" className="btn btn--secondary" onClick={player.nextStep}>
                {player.stepIndex + 1 < player.totalSteps ? "Next step" : "Go to quick check"}
              </button>
            ) : null}

            <button
              type="button"
              className="btn btn--chip"
              aria-pressed={skipNarration}
              onClick={() => {
                player.stopPlayback();
                onToggleSkipNarration();
              }}
            >
              {skipNarration ? "Skip narration: On" : "Skip narration"}
            </button>
          </div>

          {player.audioUnavailable && !skipNarration ? (
            <p className="narration-bar__notice" role="status">
              Audio unavailable — reading captions instead. Use “Next step” to continue.
            </p>
          ) : null}

          {player.stage === "step" && player.currentStep !== null ? (
            <div className="caption-box" aria-live="polite" data-testid="narration-caption">
              <div className="caption-box__meta">
                <span>
                  Step {player.stepIndex + 1} of {player.totalSteps}
                </span>
                {skipNarration ? (
                  <button type="button" className="btn btn--link" onClick={player.jumpToChecks}>
                    Jump to quick check
                  </button>
                ) : null}
              </div>
              <p className="caption-box__text">
                <SpeechCaption markup={player.currentStep.say} />
              </p>
            </div>
          ) : null}

          {player.stage === "check" && player.currentCheck !== null ? (
            <QuickCheckPanel
              key={`${lessonId}-${String(slideIndex)}-check-${String(player.checkIndex)}`}
              inputId={`quick-check-${lessonId}-${String(slideIndex)}-${String(player.checkIndex)}`}
              check={player.currentCheck}
              checkIndex={player.checkIndex}
              totalChecks={player.totalChecks}
              onContinue={player.advanceCheck}
            />
          ) : null}

          {player.stage === "done" ? (
            <div className="feedback feedback--good" role="status">
              <p>Slide narration and quick checks complete.</p>
              <div className="feedback__actions">
                <button type="button" className="btn btn--secondary" onClick={player.replayCurrent}>
                  Replay slide
                </button>
                {hasNextSlide ? (
                  <button type="button" className="btn btn--primary" onClick={onNextSlide}>
                    Next slide →
                  </button>
                ) : null}
              </div>
            </div>
          ) : null}
        </div>
      ) : (
        <p className="narration-bar__notice">No narration script on this slide.</p>
      )}

      <article className="slide-card">
        <h2
          className={`slide-card__title${isCueFor(cue, "title") ? " cue-target--active" : ""}`}
          data-cue-active={isCueFor(cue, "title") ? "true" : "false"}
        >
          {slide.title}
        </h2>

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
                  <p className="slide-example__de">
                    <HighlightedGerman text={example.de} highlight={example.highlight} />
                  </p>
                  <p className="slide-example__en">{example.en}</p>
                </li>
              );
            })}
          </ul>
        ) : null}

        {slide.say_it !== null ? (
          <div
            className={`slide-say-it${isCueFor(cue, "say_it") ? " cue-target--active" : ""}`}
            data-cue-active={isCueFor(cue, "say_it") ? "true" : "false"}
          >
            <span className="slide-say-it__label">Say it aloud</span>
            <p lang="de" className="slide-say-it__text">
              {slide.say_it}
            </p>
          </div>
        ) : null}

        {slide.blocks.length > 0 ? (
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
      </article>

      <p className="slide-player__shortcuts">
        Shortcuts: <kbd>Space</kbd> play/pause · <kbd>R</kbd> replay step · <kbd>←</kbd> /{" "}
        <kbd>→</kbd> slides
      </p>
    </section>
  );
}

export function SlidePlayer({ lessonId, slides, apiClient }: SlidePlayerProps) {
  const [slideIndex, setSlideIndex] = useState(0);
  const [skipNarration, setSkipNarration] = useState(false);

  const safeIndex = Math.min(slideIndex, Math.max(0, slides.length - 1));
  const slide = slides[safeIndex];

  if (slide === undefined) {
    return null;
  }

  return (
    <SlideStageView
      key={`${lessonId}-${String(safeIndex)}`}
      lessonId={lessonId}
      slideIndex={safeIndex}
      slideCount={slides.length}
      slide={slide}
      skipNarration={skipNarration}
      apiClient={apiClient}
      onToggleSkipNarration={() => {
        setSkipNarration((prev) => !prev);
      }}
      onPreviousSlide={() => {
        setSlideIndex((prev) => Math.max(0, prev - 1));
      }}
      onNextSlide={() => {
        setSlideIndex((prev) => Math.min(slides.length - 1, prev + 1));
      }}
    />
  );
}
