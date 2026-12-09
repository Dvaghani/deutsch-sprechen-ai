import { ArrowRight, CheckCircle2, Circle, HelpCircle, RotateCcw, Volume2 } from "lucide-react";
import { useEffect, useState } from "react";

import { ApiError, type ApiClient } from "../api/client";
import { useAudioPlayback } from "../contexts/audioPlayback";
import type { Exercise, ExerciseCheckResponse } from "../domain/schemas";
import { AnswerInputBar } from "./AnswerInputBar";
import { BlockRenderer } from "./blocks/BlockRenderer";
import { GermanWords } from "./GermanWords";
import { SpeakButton } from "./SpeakButton";
import { SpokenDiff } from "./SpokenDiff";
import { EmptyState, ErrorState } from "./StateViews";

export interface WritingDrillPaneProps {
  readonly lessonId: string;
  readonly exercises: readonly Exercise[];
  readonly apiClient: ApiClient;
  readonly onExerciseChange?: (exercise: Exercise | null, index: number) => void;
  readonly onExerciseChecked?: () => void;
  readonly onComplete?: () => void;
}

interface SubmissionState {
  readonly loading: boolean;
  readonly result: ExerciseCheckResponse | null;
  readonly error: { readonly message: string; readonly details: string | null } | null;
  readonly selectedChoice: string | null;
  readonly submittedValue: string;
  readonly fromVoice: boolean;
}

const INITIAL_SUBMISSION: SubmissionState = {
  loading: false,
  result: null,
  error: null,
  selectedChoice: null,
  submittedValue: "",
  fromVoice: false,
};

export function WritingDrillPane({
  exercises,
  apiClient,
  onExerciseChange,
  onExerciseChecked,
  onComplete,
}: WritingDrillPaneProps) {
  const audio = useAudioPlayback();
  const [exerciseIndex, setExerciseIndex] = useState(0);
  const [answer, setAnswer] = useState("");
  const [showHint, setShowHint] = useState(false);
  const [submission, setSubmission] = useState<SubmissionState>(INITIAL_SUBMISSION);
  const [completedCount, setCompletedCount] = useState(0);
  const [finished, setFinished] = useState(false);

  const safeIndex = exercises.length > 0 ? Math.min(exerciseIndex, exercises.length - 1) : 0;
  const activeExercise = finished ? null : (exercises[safeIndex] ?? null);

  useEffect(() => {
    onExerciseChange?.(activeExercise, safeIndex);
  }, [activeExercise, onExerciseChange, safeIndex]);

  if (exercises.length === 0) {
    return (
      <section className="drill-pane" aria-label="Practice exercises">
        <div className="drill-stage__center">
          <EmptyState
            title="No exercises yet"
            message="This lesson does not have any practice exercises yet."
          />
          {onComplete !== undefined ? (
            <button type="button" className="btn btn--primary" onClick={onComplete}>
              <span>View lesson summary</span>
              <ArrowRight size={16} aria-hidden="true" />
            </button>
          ) : null}
        </div>
      </section>
    );
  }

  const restartDrill = () => {
    audio.stopAll();
    setExerciseIndex(0);
    setAnswer("");
    setShowHint(false);
    setSubmission(INITIAL_SUBMISSION);
    setCompletedCount(0);
    setFinished(false);
  };

  if (finished) {
    return (
      <section className="drill-pane" aria-label="Practice summary">
        <div className="drill-stage__center">
          <div className="drill-card drill-card--complete">
            <h2>Practice complete</h2>
            <p>
              You finished all {exercises.length} exercises ({completedCount} answered correctly).
            </p>
            <button type="button" className="btn btn--primary" onClick={restartDrill}>
              Practise again
            </button>
          </div>
        </div>
      </section>
    );
  }

  const exercise = exercises[safeIndex];
  if (exercise === undefined) {
    return null;
  }

  const submitAnswer = async (
    value: string,
    choiceValue: string | null = null,
    fromVoice = false,
  ) => {
    const trimmed = value.trim();
    if (trimmed.length === 0) {
      return;
    }
    setSubmission({
      loading: true,
      result: null,
      error: null,
      selectedChoice: choiceValue,
      submittedValue: trimmed,
      fromVoice,
    });

    try {
      const result = await apiClient.checkExercise(exercise.exercise_id, trimmed);
      setSubmission({
        loading: false,
        result,
        error: null,
        selectedChoice: choiceValue,
        submittedValue: trimmed,
        fromVoice,
      });
      if (result.correct) {
        setCompletedCount((prev) => prev + 1);
      }
      onExerciseChecked?.();
    } catch (error) {
      const message =
        error instanceof ApiError
          ? error.message
          : "Could not check your answer. Please try again.";
      const details = error instanceof ApiError ? error.details : null;
      setSubmission({
        loading: false,
        result: null,
        error: { message, details },
        selectedChoice: choiceValue,
        submittedValue: trimmed,
        fromVoice,
      });
    }
  };

  const handleNext = () => {
    audio.stopAll();
    if (safeIndex + 1 < exercises.length) {
      setExerciseIndex(safeIndex + 1);
      setAnswer("");
      setShowHint(false);
      setSubmission(INITIAL_SUBMISSION);
    } else if (onComplete !== undefined) {
      onComplete();
    } else {
      setFinished(true);
    }
  };

  const handleRetry = () => {
    setSubmission(INITIAL_SUBMISSION);
    if (exercise.type !== "multiple_choice") {
      setAnswer("");
    }
  };

  const isListenExercise = exercise.mode === "listen" || exercise.audio_de !== null;
  const isMultipleChoice = exercise.type === "multiple_choice";
  const isCorrect = submission.result?.correct === true;
  const progressPercent = Math.round(((safeIndex + (isCorrect ? 1 : 0)) / exercises.length) * 100);
  const primaryExpected = submission.result?.expected[0] ?? "";

  return (
    <section className="drill-pane" aria-label="Practice exercises">
      <div className="drill-stage__scroll">
        <div className="drill-stage__center">
          <div className="drill-progress-header">
            <div
              className="progress-track progress-track--thin"
              role="progressbar"
              aria-label="Exercise progress"
              aria-valuenow={safeIndex + 1}
              aria-valuemin={1}
              aria-valuemax={exercises.length}
            >
              <div
                className="progress-track__fill"
                style={{ width: `${String(progressPercent)}%` }}
              />
            </div>
            <span className="drill-pane__counter" aria-live="polite">
              {safeIndex + 1} / {exercises.length}
            </span>
          </div>

          <article className="drill-card drill-card--large">
            <p className="drill-card__prompt-en">{exercise.prompt_en}</p>

            {exercise.prompt_de !== null ? (
              <div className="drill-card__prompt-de-row">
                <p lang="de" className="drill-card__prompt-de">
                  <GermanWords text={exercise.prompt_de} />
                </p>
                <SpeakButton text={exercise.prompt_de} size="sm" />
              </div>
            ) : null}

            {isListenExercise ? (
              <div className="listen-box">
                {exercise.audio_de !== null ? (
                  <>
                    <SpeakButton
                      text={exercise.audio_de}
                      label="Play listening prompt audio"
                      size="md"
                      className="btn btn--secondary btn--compact"
                    >
                      Play audio
                    </SpeakButton>
                    <p className="listen-box__note">
                      Listen carefully, then speak or type your answer.
                    </p>
                  </>
                ) : (
                  <p className="listen-box__note">
                    Play the dialogue lines below using the speaker icons.
                  </p>
                )}
              </div>
            ) : null}

            {exercise.blocks.length > 0 ? (
              <div className="drill-card__blocks">
                {exercise.blocks.map((block, index) => (
                  <BlockRenderer key={`${block.type}-${String(index)}`} block={block} />
                ))}
              </div>
            ) : null}

            {exercise.hint_en !== null ? (
              <div className="drill-card__hint-area">
                <button
                  type="button"
                  className="btn btn--ghost btn--xs"
                  aria-expanded={showHint}
                  onClick={() => {
                    setShowHint((prev) => !prev);
                  }}
                >
                  <HelpCircle size={14} aria-hidden="true" />
                  <span>{showHint ? "Hide hint" : "Hint"}</span>
                </button>
                {showHint ? <p className="drill-card__hint">{exercise.hint_en}</p> : null}
              </div>
            ) : null}

            {isMultipleChoice ? (
              <div className="mc-options" role="group" aria-label="Answer choices">
                {exercise.choices.map((choice) => {
                  const isSelected = submission.selectedChoice === choice;
                  const isDisabled = submission.loading || isCorrect;
                  return (
                    <div
                      key={choice}
                      role="button"
                      tabIndex={isDisabled ? -1 : 0}
                      aria-disabled={isDisabled ? "true" : undefined}
                      lang="de"
                      className={`btn btn--choice${isSelected ? " btn--choice-selected" : ""}${isDisabled ? " btn--choice-disabled" : ""}`}
                      onClick={() => {
                        if (!isDisabled) {
                          void submitAnswer(choice, choice, false);
                        }
                      }}
                      onKeyDown={(event) => {
                        if (event.target !== event.currentTarget) {
                          return;
                        }
                        if ((event.key === "Enter" || event.key === " ") && !isDisabled) {
                          event.preventDefault();
                          void submitAnswer(choice, choice, false);
                        }
                      }}
                    >
                      <span className="mc-choice__radio" aria-hidden="true">
                        {isSelected ? <CheckCircle2 size={17} /> : <Circle size={17} />}
                      </span>
                      <span className="mc-choice__text">
                        <GermanWords text={choice} />
                      </span>
                    </div>
                  );
                })}
              </div>
            ) : (
              <AnswerInputBar
                id={`drill-input-${exercise.exercise_id}`}
                value={answer}
                onChange={(nextValue) => {
                  setAnswer(nextValue);
                  if (submission.result !== null && !submission.result.correct) {
                    setSubmission(INITIAL_SUBMISSION);
                  }
                }}
                onSubmit={(overrideValue, fromVoice) => {
                  void submitAnswer(overrideValue ?? answer, null, fromVoice === true);
                }}
                apiClient={apiClient}
                inputLabel="Your German exercise answer"
                submitLabel="Check"
                disabled={isCorrect}
                submitting={submission.loading}
              />
            )}

            {submission.error !== null ? (
              <ErrorState
                title="Could not check answer"
                message={submission.error.message}
                details={submission.error.details}
                onRetry={() => {
                  const retryValue = submission.selectedChoice ?? answer;
                  if (retryValue.trim().length > 0) {
                    void submitAnswer(retryValue, submission.selectedChoice, submission.fromVoice);
                  }
                }}
              />
            ) : null}

            {submission.result?.correct ? (
              <div className="feedback feedback--good feedback--inline" role="status">
                <div className="feedback__lead">
                  <CheckCircle2 size={18} aria-hidden="true" />
                  <p>
                    Nice work —{" "}
                    {submission.result.matched !== null ? (
                      <strong lang="de">
                        <GermanWords text={submission.result.matched} />
                      </strong>
                    ) : null}
                  </p>
                </div>
                <button
                  type="button"
                  className="btn btn--primary btn--compact"
                  onClick={handleNext}
                >
                  <span>{safeIndex + 1 < exercises.length ? "Next exercise" : "See summary"}</span>
                  <ArrowRight size={15} aria-hidden="true" />
                </button>
              </div>
            ) : null}

            {submission.result !== null && !submission.result.correct ? (
              <div className="feedback feedback--soft" role="status">
                {submission.fromVoice && primaryExpected.length > 0 ? (
                  <p className="feedback__heard">
                    I heard:{" "}
                    <SpokenDiff heard={submission.submittedValue} expected={primaryExpected} />
                  </p>
                ) : null}
                <p>
                  Almost there — expected:{" "}
                  {submission.result.expected.length > 0 ? (
                    <strong lang="de">
                      <GermanWords text={submission.result.expected.join(" / ")} />
                    </strong>
                  ) : (
                    "ask the tutor on the right for a hint"
                  )}
                  .
                </p>
                <div className="feedback__actions">
                  <button
                    type="button"
                    className="btn btn--secondary btn--compact"
                    onClick={handleRetry}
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
                  <button
                    type="button"
                    className="btn btn--ghost btn--compact"
                    onClick={handleNext}
                  >
                    <span>{safeIndex + 1 < exercises.length ? "Skip" : "See summary"}</span>
                    <ArrowRight size={14} aria-hidden="true" />
                  </button>
                </div>
              </div>
            ) : null}
          </article>
        </div>
      </div>
    </section>
  );
}
