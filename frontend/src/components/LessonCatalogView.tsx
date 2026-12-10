import { ArrowRight, BookOpen, Check, MessageCircle, RotateCcw } from "lucide-react";
import { useEffect, useState } from "react";

import { ApiError, pictureUrl, type ApiClient } from "../api/client";
import {
  CEFR_LEVELS,
  type CefrLevel,
  type LessonStatus,
  type LessonSummary,
  type LevelProgressSummary,
} from "../domain/schemas";
import { EmptyState, ErrorState, LoadingState } from "./StateViews";

export interface LessonCatalogViewProps {
  readonly level: CefrLevel;
  readonly apiClient: ApiClient;
  readonly onSelectLevel: (level: CefrLevel) => void;
  readonly onSelectLesson: (
    lessonId: string,
    options?: { readonly startOver?: boolean; readonly mode?: "live" | "review" },
  ) => void;
}

type CatalogResult =
  | {
      readonly requestKey: string;
      readonly status: "error";
      readonly message: string;
      readonly details: string | null;
    }
  | {
      readonly requestKey: string;
      readonly status: "ready";
      readonly lessons: readonly LessonSummary[];
      readonly levelProgress: LevelProgressSummary | null;
    };

const ACTION_LABELS: Readonly<Record<LessonStatus, string>> = {
  not_started: "Start",
  in_progress: "Continue",
  done: "Review",
};

export function LessonCatalogView({
  level,
  apiClient,
  onSelectLevel,
  onSelectLesson,
}: LessonCatalogViewProps) {
  const [reloadToken, setReloadToken] = useState(0);
  const requestKey = `${level}:${String(reloadToken)}`;
  const [result, setResult] = useState<CatalogResult | null>(null);

  useEffect(() => {
    const controller = new AbortController();

    Promise.all([
      apiClient.listLessons(level, controller.signal),
      apiClient.getLevelProgress(level, controller.signal).catch(() => null),
    ])
      .then(([lessons, levelProgress]) => {
        if (!controller.signal.aborted) {
          setResult({ requestKey, status: "ready", lessons, levelProgress });
        }
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) {
          return;
        }
        const message =
          error instanceof ApiError ? error.message : "Could not load lessons for this level.";
        const details = error instanceof ApiError ? error.details : null;
        setResult({ requestKey, status: "error", message, details });
      });

    return () => {
      controller.abort();
    };
  }, [apiClient, level, requestKey]);

  const currentResult = result?.requestKey === requestKey ? result : null;
  const levelProgress = currentResult?.status === "ready" ? currentResult.levelProgress : null;

  return (
    <section className="catalog" aria-labelledby="catalog-heading">
      <div className="catalog__header">
        <div className="catalog__header-left">
          <h1 id="catalog-heading" className="catalog__title">
            Lessons
          </h1>

          <div className="level-picker" role="tablist" aria-label="CEFR levels">
            {CEFR_LEVELS.map((itemLevel) => {
              const isSelected = itemLevel === level;
              return (
                <button
                  key={itemLevel}
                  type="button"
                  role="tab"
                  aria-selected={isSelected}
                  className={`level-picker__btn${isSelected ? " level-picker__btn--active" : ""}`}
                  onClick={() => {
                    onSelectLevel(itemLevel);
                  }}
                >
                  {itemLevel}
                </button>
              );
            })}
          </div>
        </div>

        {levelProgress !== null && levelProgress.lesson_count > 0 ? (
          <div className="level-progress" data-testid="level-progress-card">
            <span className="level-progress__stats">
              {levelProgress.lessons_done} of {levelProgress.lesson_count} completed
            </span>
            <div
              className="progress-track progress-track--thin"
              role="progressbar"
              aria-label={`${level} overall progress`}
              aria-valuenow={levelProgress.percent}
              aria-valuemin={0}
              aria-valuemax={100}
            >
              <div
                className="progress-track__fill"
                style={{ width: `${String(levelProgress.percent)}%` }}
              />
            </div>
          </div>
        ) : null}
      </div>

      <div className="catalog__body" role="tabpanel" aria-label={`${level} lessons`}>
        {currentResult === null ? <LoadingState label={`Loading ${level} lessons…`} /> : null}

        {currentResult?.status === "error" ? (
          <ErrorState
            title={`Could not load ${level} lessons`}
            message={currentResult.message}
            details={currentResult.details}
            onRetry={() => {
              setReloadToken((token) => token + 1);
            }}
          />
        ) : null}

        {currentResult?.status === "ready" && currentResult.lessons.length === 0 ? (
          <EmptyState
            title={`No ${level} lessons yet`}
            message={`Lessons for level ${level} have not been added yet. Switch to A1 to start learning.`}
          />
        ) : null}

        {currentResult?.status === "ready" && currentResult.lessons.length > 0 ? (
          <ul className="lesson-list">
            {currentResult.lessons.map((lesson) => {
              const { progress } = lesson;
              const isDone = progress.status === "done";
              return (
                <li
                  key={lesson.lesson_id}
                  className={`lesson-card${isDone ? " lesson-card--done" : ""}`}
                >
                  <div className="lesson-card__top">
                    <div className="lesson-card__thumb" aria-hidden="true">
                      {lesson.picture !== null ? (
                        <img
                          src={pictureUrl(lesson.picture)}
                          alt=""
                          width={34}
                          height={34}
                          loading="lazy"
                        />
                      ) : (
                        <BookOpen size={22} className="lesson-card__fallback-icon" />
                      )}
                    </div>

                    {isDone ? (
                      <span className="lesson-card__done-mark" aria-label="Completed">
                        <Check size={14} aria-hidden="true" />
                      </span>
                    ) : null}
                  </div>

                  <h2 className="lesson-card__goal">{lesson.goal}</h2>

                  <div className="lesson-card__footer">
                    <div
                      className="progress-track progress-track--thin"
                      role="progressbar"
                      aria-label={`${lesson.goal} progress`}
                      aria-valuenow={progress.percent}
                      aria-valuemin={0}
                      aria-valuemax={100}
                    >
                      <div
                        className="progress-track__fill"
                        style={{ width: `${String(progress.percent)}%` }}
                      />
                    </div>

                    <div className="lesson-card__actions">
                      <button
                        type="button"
                        className="btn btn--compact btn--primary"
                        onClick={() => {
                          onSelectLesson(lesson.lesson_id, { mode: "live" });
                        }}
                      >
                        <MessageCircle size={14} aria-hidden="true" />
                        <span>Start live lesson</span>
                      </button>

                      <button
                        type="button"
                        className="btn btn--compact btn--secondary"
                        onClick={() => {
                          onSelectLesson(lesson.lesson_id);
                        }}
                      >
                        <span>{ACTION_LABELS[progress.status]}</span>
                        <ArrowRight size={14} aria-hidden="true" />
                      </button>

                      {progress.status !== "not_started" ? (
                        <button
                          type="button"
                          className="icon-btn"
                          aria-label={`Start over: ${lesson.goal}`}
                          title="Start over"
                          onClick={() => {
                            onSelectLesson(lesson.lesson_id, { startOver: true });
                          }}
                        >
                          <RotateCcw size={14} aria-hidden="true" />
                        </button>
                      ) : null}
                    </div>
                  </div>
                </li>
              );
            })}
          </ul>
        ) : null}
      </div>
    </section>
  );
}
