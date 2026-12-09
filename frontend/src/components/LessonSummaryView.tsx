import { ArrowRight, CheckCircle2, RotateCcw } from "lucide-react";

import type { LessonProgressDetail } from "../domain/schemas";
import { GermanWords } from "./GermanWords";
import { ErrorState, LoadingState } from "./StateViews";

export interface LessonSummaryViewProps {
  readonly lessonGoal: string;
  readonly progress: LessonProgressDetail | null;
  readonly loading: boolean;
  readonly error: { readonly message: string; readonly details: string | null } | null;
  readonly nextLessonId: string | null;
  readonly nextLessonGoal: string | null;
  readonly onRetryLoad: () => void;
  readonly onRepeatLesson: () => void;
  readonly onNextLesson: () => void;
  readonly onBackToCatalog: () => void;
}

export function LessonSummaryView({
  lessonGoal,
  progress,
  loading,
  error,
  nextLessonId,
  nextLessonGoal,
  onRetryLoad,
  onRepeatLesson,
  onNextLesson,
  onBackToCatalog,
}: LessonSummaryViewProps) {
  if (loading && progress === null) {
    return (
      <section className="summary-stage" aria-label="Lesson summary">
        <LoadingState label="Loading lesson summary…" />
      </section>
    );
  }

  if (error !== null && progress === null) {
    return (
      <section className="summary-stage" aria-label="Lesson summary">
        <ErrorState
          title="Could not load lesson summary"
          message={error.message}
          details={error.details}
          onRetry={onRetryLoad}
        />
      </section>
    );
  }

  if (progress === null) {
    return null;
  }

  return (
    <section className="summary-stage" aria-labelledby="summary-heading">
      <div className="summary-card">
        <div className="summary-card__header">
          <div>
            <span className="summary-card__eyebrow">Lesson summary</span>
            <h2 id="summary-heading" className="summary-card__title">
              {lessonGoal}
            </h2>
          </div>
          <span className="summary-card__percent">{progress.percent}%</span>
        </div>

        <div
          className="progress-track progress-track--thin"
          role="progressbar"
          aria-label="Lesson completion"
          aria-valuenow={progress.percent}
          aria-valuemin={0}
          aria-valuemax={100}
        >
          <div className="progress-track__fill" style={{ width: `${String(progress.percent)}%` }} />
        </div>

        <dl className="summary-stats">
          <div className="summary-stat">
            <dt>Slides seen</dt>
            <dd>
              {progress.slides_seen}
              <span className="summary-stat__of"> / {progress.slide_count}</span>
            </dd>
          </div>
          <div className="summary-stat">
            <dt>Right first try</dt>
            <dd>
              {progress.exercises_correct_first_try}
              <span className="summary-stat__of"> / {progress.exercise_count}</span>
            </dd>
          </div>
          <div className="summary-stat">
            <dt>Correct in total</dt>
            <dd>
              {progress.exercises_correct}
              <span className="summary-stat__of"> / {progress.exercise_count}</span>
            </dd>
          </div>
        </dl>

        <div className="summary-mistakes">
          <h3>Review mistakes</h3>
          {progress.mistakes.length === 0 ? (
            <div className="summary-mistakes__empty">
              <CheckCircle2 size={17} aria-hidden="true" />
              <p>
                {progress.exercises_attempted === 0
                  ? "No exercises attempted yet."
                  : "No mistakes to review — great work."}
              </p>
            </div>
          ) : (
            <ul className="mistake-list">
              {progress.mistakes.map((mistake) => (
                <li key={mistake.exercise_id} className="mistake-item">
                  <div className="mistake-item__top">
                    <p className="mistake-item__prompt">{mistake.prompt_en}</p>
                    <span
                      className={`mistake-badge ${mistake.corrected_on_retry ? "mistake-badge--good" : "mistake-badge--soft"}`}
                    >
                      {mistake.corrected_on_retry ? "Fixed on retry" : "Needs review"}
                    </span>
                  </div>
                  {mistake.prompt_de !== null ? (
                    <p lang="de" className="mistake-item__prompt-de">
                      <GermanWords text={mistake.prompt_de} />
                    </p>
                  ) : null}
                  <div className="mistake-item__answers">
                    <p className="mistake-item__wrong">
                      <span>Your answer:</span>{" "}
                      <span lang="de">
                        <GermanWords text={mistake.learner_answer} />
                      </span>
                    </p>
                    {mistake.expected.length > 0 ? (
                      <p className="mistake-item__expected">
                        <span>Expected:</span>{" "}
                        <strong lang="de">
                          <GermanWords text={mistake.expected.join(" / ")} />
                        </strong>
                      </p>
                    ) : null}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="summary-card__actions">
          <button type="button" className="btn btn--secondary" onClick={onRepeatLesson}>
            <RotateCcw size={15} aria-hidden="true" />
            <span>Repeat lesson</span>
          </button>
          {nextLessonId !== null ? (
            <button
              type="button"
              className="btn btn--primary"
              onClick={onNextLesson}
              title={nextLessonGoal ?? undefined}
            >
              <span>Next lesson</span>
              <ArrowRight size={16} aria-hidden="true" />
            </button>
          ) : (
            <button type="button" className="btn btn--primary" onClick={onBackToCatalog}>
              <span>All lessons</span>
              <ArrowRight size={16} aria-hidden="true" />
            </button>
          )}
        </div>
      </div>
    </section>
  );
}
