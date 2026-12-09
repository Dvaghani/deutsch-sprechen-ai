import { Mic, Volume2 } from "lucide-react";
import { useEffect, useRef } from "react";

import type { Slide } from "../domain/schemas";
import type { NarrationPlayerState } from "../hooks/useNarrationPlayer";
import { GermanWords } from "./GermanWords";
import { SpeechCaption } from "./SpeechCaption";

export interface NarrationTranscriptProps {
  readonly slide: Slide;
  readonly player: NarrationPlayerState;
}

/**
 * Interactive slide transcript displayed in the side panel.
 * - Shows every narration step as a clean, readable line with styled, clickable German words.
 * - Highlights the current line and scrolls it smoothly into view during playback.
 * - Clicking any line jumps to that step and plays narration from there onward (with slide cue).
 * - Quick checks appear at the end as "Your turn" items.
 */
export function NarrationTranscript({ slide, player }: NarrationTranscriptProps) {
  const activeItemRef = useRef<HTMLDivElement | null>(null);
  const { narration } = slide;

  useEffect(() => {
    const el = activeItemRef.current;
    if (el !== null && typeof el.scrollIntoView === "function") {
      el.scrollIntoView({ block: "nearest", behavior: "smooth" });
    }
  }, [player.stage, player.stepIndex, player.checkIndex]);

  if (narration === null) {
    return (
      <div className="transcript-empty" data-testid="transcript-empty">
        <p>This slide doesn’t have a narration script.</p>
      </div>
    );
  }

  const hasSayItCueStep = narration.steps.some((step) => step.cue?.target === "say_it");
  const isWordClick = (target: EventTarget | null): boolean =>
    target instanceof HTMLElement && target.closest(".de-word, .speak-btn") !== null;

  return (
    <div
      className="transcript"
      role="region"
      aria-label="Slide transcript"
      data-testid="transcript-panel"
    >
      <div className="transcript__list">
        {narration.steps.map((step, index) => {
          const isCurrent = player.stage === "step" && player.stepIndex === index;
          const isPast =
            player.stage === "check" ||
            player.stage === "done" ||
            (player.stage === "step" && index < player.stepIndex);

          return (
            <div
              key={index}
              ref={isCurrent ? activeItemRef : null}
              role="button"
              tabIndex={0}
              className={`transcript-line${isCurrent ? " transcript-line--active" : ""}${isPast ? " transcript-line--past" : ""}`}
              aria-current={isCurrent ? "true" : undefined}
              data-testid={`transcript-step-${String(index)}`}
              data-active={isCurrent ? "true" : "false"}
              onClick={(event) => {
                if (isWordClick(event.target)) {
                  return;
                }
                player.jumpToStep(index, true);
              }}
              onKeyDown={(event) => {
                if (event.target !== event.currentTarget) {
                  return;
                }
                if (event.key === "Enter" || event.key === " ") {
                  event.preventDefault();
                  player.jumpToStep(index, true);
                }
              }}
            >
              <span className="transcript-line__gutter" aria-hidden="true">
                {isCurrent && player.isPlaying ? (
                  <Volume2 size={14} className="transcript-line__playing-icon" />
                ) : (
                  <span className="transcript-line__index">{index + 1}</span>
                )}
              </span>
              <p className="transcript-line__text">
                <SpeechCaption markup={step.say} />
              </p>
            </div>
          );
        })}

        {slide.say_it !== null ? (
          <div
            ref={player.stage === "say_it" ? activeItemRef : null}
            role="button"
            tabIndex={0}
            className={`transcript-turn${player.stage === "say_it" ? " transcript-turn--active" : ""}`}
            aria-current={player.stage === "say_it" ? "true" : undefined}
            data-testid="transcript-say-it"
            onClick={(event) => {
              if (isWordClick(event.target)) {
                return;
              }
              player.jumpToSayIt();
            }}
            onKeyDown={(event) => {
              if (event.target !== event.currentTarget) {
                return;
              }
              if (event.key === "Enter" || event.key === " ") {
                event.preventDefault();
                player.jumpToSayIt();
              }
            }}
          >
            <span className="transcript-turn__label">
              <Mic size={13} aria-hidden="true" />
              <span>
                {hasSayItCueStep ? "Your turn · Say it aloud" : "Your turn · Say it aloud"}
              </span>
            </span>
            <p lang="de" className="transcript-turn__text">
              <GermanWords text={slide.say_it} />
            </p>
          </div>
        ) : null}

        {narration.checks.length > 0 ? (
          <div className="transcript__checks" aria-label="Quick checks">
            {narration.checks.map((check, index) => {
              const isCurrent = player.stage === "check" && player.checkIndex === index;
              return (
                <div
                  key={index}
                  ref={isCurrent ? activeItemRef : null}
                  role="button"
                  tabIndex={0}
                  className={`transcript-turn${isCurrent ? " transcript-turn--active" : ""}`}
                  aria-current={isCurrent ? "true" : undefined}
                  data-testid={`transcript-check-${String(index)}`}
                  data-active={isCurrent ? "true" : "false"}
                  onClick={(event) => {
                    if (isWordClick(event.target)) {
                      return;
                    }
                    player.jumpToCheck(index, true);
                  }}
                  onKeyDown={(event) => {
                    if (event.target !== event.currentTarget) {
                      return;
                    }
                    if (event.key === "Enter" || event.key === " ") {
                      event.preventDefault();
                      player.jumpToCheck(index, true);
                    }
                  }}
                >
                  <span className="transcript-turn__label">
                    <Mic size={13} aria-hidden="true" />
                    <span>
                      Your turn
                      {narration.checks.length > 1 ? ` · ${String(index + 1)}` : ""}
                    </span>
                  </span>
                  <p className="transcript-turn__text">
                    <SpeechCaption markup={check.question} />
                  </p>
                </div>
              );
            })}
          </div>
        ) : null}
      </div>
    </div>
  );
}
