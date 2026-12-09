import { useEffect, useState } from "react";

import { ApiError, type ApiClient } from "../api/client";
import { detectLeadingArticle } from "../domain/grammar";
import type { LessonBundle } from "../domain/schemas";
import { SlidePlayer } from "./SlidePlayer";
import { ErrorState, LoadingState } from "./StateViews";
import { WritingDrillPane } from "./WritingDrillPane";

export interface LessonWorkspaceViewProps {
  readonly lessonId: string;
  readonly apiClient: ApiClient;
  readonly onBack: () => void;
}

type BundleResult =
  | {
      readonly requestKey: string;
      readonly status: "error";
      readonly message: string;
      readonly details: string | null;
    }
  | { readonly requestKey: string; readonly status: "ready"; readonly bundle: LessonBundle };

export function LessonWorkspaceView({ lessonId, apiClient, onBack }: LessonWorkspaceViewProps) {
  const [reloadToken, setReloadToken] = useState(0);
  const requestKey = `${lessonId}:${String(reloadToken)}`;
  const [result, setResult] = useState<BundleResult | null>(null);

  useEffect(() => {
    const controller = new AbortController();

    apiClient
      .getLesson(lessonId, controller.signal)
      .then((bundle) => {
        if (!controller.signal.aborted) {
          setResult({ requestKey, status: "ready", bundle });
        }
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) {
          return;
        }
        const message = error instanceof ApiError ? error.message : "Could not load this lesson.";
        const details = error instanceof ApiError ? error.details : null;
        setResult({ requestKey, status: "error", message, details });
      });

    return () => {
      controller.abort();
    };
  }, [apiClient, lessonId, requestKey]);

  const currentResult = result?.requestKey === requestKey ? result : null;

  return (
    <div className="lesson-workspace">
      <div className="lesson-workspace__bar">
        <button type="button" className="btn btn--secondary" onClick={onBack}>
          ← All lessons
        </button>
        {currentResult?.status === "ready" ? (
          <div className="lesson-workspace__heading">
            <span className="pill">{currentResult.bundle.lesson.level}</span>
            <h1>{currentResult.bundle.lesson.goal}</h1>
          </div>
        ) : (
          <span className="lesson-workspace__id">{lessonId}</span>
        )}
      </div>

      {currentResult === null ? <LoadingState label="Loading lesson…" /> : null}

      {currentResult?.status === "error" ? (
        <ErrorState
          title="Could not load lesson"
          message={currentResult.message}
          details={currentResult.details}
          onRetry={() => {
            setReloadToken((token) => token + 1);
          }}
        />
      ) : null}

      {currentResult?.status === "ready" ? (
        <div className="two-pane">
          <div className="two-pane__left">
            <SlidePlayer
              key={currentResult.bundle.lesson.lesson_id}
              lessonId={currentResult.bundle.lesson.lesson_id}
              slides={currentResult.bundle.lesson.slides}
              apiClient={apiClient}
            />

            {currentResult.bundle.lesson.key_points.length > 0 ||
            currentResult.bundle.lesson.vocab.length > 0 ? (
              <details className="lesson-reference">
                <summary className="lesson-reference__summary">
                  Key points & vocabulary ({currentResult.bundle.lesson.vocab.length})
                </summary>
                <div className="lesson-reference__body">
                  {currentResult.bundle.lesson.key_points.length > 0 ? (
                    <div>
                      <h3>Key points</h3>
                      <ul className="key-points-list">
                        {currentResult.bundle.lesson.key_points.map((point, index) => (
                          <li key={index}>{point}</li>
                        ))}
                      </ul>
                    </div>
                  ) : null}

                  {currentResult.bundle.lesson.vocab.length > 0 ? (
                    <div>
                      <h3>Vocabulary</h3>
                      <ul className="vocab-ref-list">
                        {currentResult.bundle.lesson.vocab.map((item, index) => {
                          const article = detectLeadingArticle(item.de);
                          const genderClass = article !== null ? ` gender-${article}` : "";
                          return (
                            <li
                              key={`${item.de}-${String(index)}`}
                              className={`vocab-ref-item${genderClass}`}
                            >
                              <span lang="de" className="vocab-ref-item__de">
                                {item.de}
                              </span>
                              <span className="vocab-ref-item__en">{item.en}</span>
                            </li>
                          );
                        })}
                      </ul>
                    </div>
                  ) : null}
                </div>
              </details>
            ) : null}
          </div>

          <div className="two-pane__right">
            <WritingDrillPane
              key={currentResult.bundle.lesson.lesson_id}
              lessonId={currentResult.bundle.lesson.lesson_id}
              exercises={currentResult.bundle.exercises}
              apiClient={apiClient}
            />
          </div>
        </div>
      ) : null}
    </div>
  );
}
