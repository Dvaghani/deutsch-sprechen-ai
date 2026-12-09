import { useEffect, useState } from "react";

import { ApiError, type ApiClient } from "../api/client";
import { CEFR_LEVELS, type CefrLevel, type LessonSummary } from "../domain/schemas";
import { EmptyState, ErrorState, LoadingState } from "./StateViews";

export interface LessonCatalogViewProps {
  readonly level: CefrLevel;
  readonly apiClient: ApiClient;
  readonly onSelectLevel: (level: CefrLevel) => void;
  readonly onSelectLesson: (lessonId: string) => void;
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

    apiClient
      .listLessons(level, controller.signal)
      .then((lessons) => {
        if (!controller.signal.aborted) {
          setResult({ requestKey, status: "ready", lessons });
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

  return (
    <section className="catalog" aria-labelledby="catalog-heading">
      <div className="catalog__header">
        <h1 id="catalog-heading">Choose your level</h1>
        <p className="catalog__subtitle">
          Pick a CEFR level to browse narrated lessons and writing drills.
        </p>
      </div>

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
            {currentResult.lessons.map((lesson) => (
              <li key={lesson.lesson_id} className="lesson-card">
                <div className="lesson-card__content">
                  <div className="lesson-card__top">
                    <span className="pill">{level}</span>
                    <span className="lesson-card__id">{lesson.lesson_id}</span>
                  </div>
                  <h2 className="lesson-card__goal">{lesson.goal}</h2>
                  <p className="lesson-card__meta">
                    {lesson.slide_count} {lesson.slide_count === 1 ? "slide" : "slides"} ·{" "}
                    {lesson.exercise_count} {lesson.exercise_count === 1 ? "exercise" : "exercises"}
                  </p>
                </div>
                <button
                  type="button"
                  className="btn btn--primary"
                  onClick={() => {
                    onSelectLesson(lesson.lesson_id);
                  }}
                >
                  Open lesson
                </button>
              </li>
            ))}
          </ul>
        ) : null}
      </div>
    </section>
  );
}
