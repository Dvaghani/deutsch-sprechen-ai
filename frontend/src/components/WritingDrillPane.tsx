import { useState } from "react";

import { ApiError, type ApiClient } from "../api/client";
import type {
  Exercise,
  ExerciseCheckResponse,
  ExerciseMode,
  ExerciseType,
} from "../domain/schemas";
import { AnswerInputBar } from "./AnswerInputBar";
import { BlockRenderer } from "./blocks/BlockRenderer";
import { EmptyState, ErrorState } from "./StateViews";

export interface WritingDrillPaneProps {
  readonly lessonId: string;
  readonly exercises: readonly Exercise[];
  readonly apiClient: ApiClient;
}

const MODE_LABELS: Readonly<Record<ExerciseMode, string>> = {
  write: "Write",
  speak: "Speak (type for now)",
  listen: "Listen",
};

const TYPE_LABELS: Readonly<Record<ExerciseType, string>> = {
  fill_blank: "Fill in the blank",
  reorder: "Word order",
  translate: "Translate",
  read_aloud: "Read aloud",
  answer_question: "Answer question",
  describe_picture: "Describe picture",
  roleplay: "Roleplay",
  multiple_choice: "Multiple choice",
  dictation: "Dictation",
};

interface SubmissionState {
  readonly loading: boolean;
  readonly result: ExerciseCheckResponse | null;
  readonly error: { readonly message: string; readonly details: string | null } | null;
  readonly selectedChoice: string | null;
}

const INITIAL_SUBMISSION: SubmissionState = {
  loading: false,
  result: null,
  error: null,
  selectedChoice: null,
};

export function WritingDrillPane({ exercises, apiClient }: WritingDrillPaneProps) {
  const [exerciseIndex, setExerciseIndex] = useState(0);
  const [answer, setAnswer] = useState("");
  const [showHint, setShowHint] = useState(false);
  const [submission, setSubmission] = useState<SubmissionState>(INITIAL_SUBMISSION);
  const [completedCount, setCompletedCount] = useState(0);
  const [finished, setFinished] = useState(false);

  if (exercises.length === 0) {
    return (
      <section className="drill-pane" aria-label="Writing drill">
        <EmptyState
          title="No exercises yet"
          message="This lesson does not have any practice exercises yet."
        />
      </section>
    );
  }

  const restartDrill = () => {
    setExerciseIndex(0);
    setAnswer("");
    setShowHint(false);
    setSubmission(INITIAL_SUBMISSION);
    setCompletedCount(0);
    setFinished(false);
  };

  if (finished) {
    return (
      <section className="drill-pane" aria-label="Writing drill summary">
        <div className="drill-card drill-card--complete">
          <h2>Drill complete</h2>
          <p>
            You finished all {exercises.length} exercises ({completedCount} answered correctly).
          </p>
          <button type="button" className="btn btn--primary" onClick={restartDrill}>
            Practise again
          </button>
        </div>
      </section>
    );
  }

  const safeIndex = Math.min(exerciseIndex, exercises.length - 1);
  const exercise = exercises[safeIndex];
  if (exercise === undefined) {
    return null;
  }

  const submitAnswer = async (value: string, choiceValue: string | null = null) => {
    setSubmission({
      loading: true,
      result: null,
      error: null,
      selectedChoice: choiceValue,
    });

    try {
      const result = await apiClient.checkExercise(exercise.exercise_id, value);
      setSubmission({
        loading: false,
        result,
        error: null,
        selectedChoice: choiceValue,
      });
      if (result.correct) {
        setCompletedCount((prev) => prev + 1);
      }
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
      });
    }
  };

  const handleNext = () => {
    if (safeIndex + 1 < exercises.length) {
      setExerciseIndex(safeIndex + 1);
      setAnswer("");
      setShowHint(false);
      setSubmission(INITIAL_SUBMISSION);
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

  return (
    <section className="drill-pane" aria-label="Tutor and exercises">
      <div className="drill-pane__header">
        <h2 className="drill-pane__title">Practice Drill</h2>
        <span className="drill-pane__counter" aria-live="polite">
          Exercise {safeIndex + 1} of {exercises.length}
        </span>
      </div>

      <article className="drill-card">
        <div className="drill-card__badges">
          <span className="pill">{MODE_LABELS[exercise.mode]}</span>
          <span className="pill pill--subtle">{TYPE_LABELS[exercise.type]}</span>
          <span
            className="pill pill--subtle"
            aria-label={`Difficulty ${String(exercise.difficulty)} of 5`}
          >
            Difficulty {exercise.difficulty}/5
          </span>
        </div>

        <p className="drill-card__prompt-en">{exercise.prompt_en}</p>

        {exercise.prompt_de !== null ? (
          <p lang="de" className="drill-card__prompt-de">
            {exercise.prompt_de}
          </p>
        ) : null}

        {isListenExercise ? (
          <div className="listen-box">
            <button
              type="button"
              className="btn btn--secondary"
              disabled
              aria-label="Play listening prompt audio (TTS audio coming in a later phase)"
            >
              ▶ Play audio
            </button>
            <p className="listen-box__note">
              Listening audio playback will use German TTS in a later phase.
            </p>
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
              className="btn btn--chip"
              aria-expanded={showHint}
              onClick={() => {
                setShowHint((prev) => !prev);
              }}
            >
              {showHint ? "Hide hint" : "Show hint"}
            </button>
            {showHint ? <p className="drill-card__hint">{exercise.hint_en}</p> : null}
          </div>
        ) : null}

        {isMultipleChoice ? (
          <div className="mc-options" role="group" aria-label="Answer choices">
            {exercise.choices.map((choice) => {
              const isSelected = submission.selectedChoice === choice;
              return (
                <button
                  key={choice}
                  type="button"
                  lang="de"
                  className={`btn btn--choice${isSelected ? " btn--choice-selected" : ""}`}
                  disabled={submission.loading || isCorrect}
                  onClick={() => {
                    void submitAnswer(choice, choice);
                  }}
                >
                  {choice}
                </button>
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
            onSubmit={() => {
              void submitAnswer(answer);
            }}
            inputLabel="Your German exercise answer"
            submitLabel="Check answer"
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
                void submitAnswer(retryValue, submission.selectedChoice);
              }
            }}
          />
        ) : null}

        {submission.result?.correct ? (
          <div className="feedback feedback--good" role="status">
            <p>
              Great job!{" "}
              {submission.result.matched !== null ? (
                <strong lang="de">{submission.result.matched}</strong>
              ) : null}
            </p>
            <button type="button" className="btn btn--primary" onClick={handleNext}>
              {safeIndex + 1 < exercises.length ? "Next exercise →" : "Finish drill"}
            </button>
          </div>
        ) : null}

        {submission.result !== null && !submission.result.correct ? (
          <div className="feedback feedback--soft" role="status">
            <p>
              Almost there — expected:{" "}
              {submission.result.expected.length > 0 ? (
                <strong lang="de">{submission.result.expected.join(" / ")}</strong>
              ) : (
                "check the lesson rule on the left"
              )}
              .
            </p>
            <div className="feedback__actions">
              <button type="button" className="btn btn--secondary" onClick={handleRetry}>
                Try again
              </button>
              <button type="button" className="btn btn--link" onClick={handleNext}>
                {safeIndex + 1 < exercises.length ? "Skip to next" : "Finish drill"}
              </button>
            </div>
          </div>
        ) : null}
      </article>
    </section>
  );
}
