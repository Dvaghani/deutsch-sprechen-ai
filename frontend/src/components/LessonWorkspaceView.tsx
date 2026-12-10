import { AudioSettingsButton } from "./AudioSettingsButton";
import { SourceCodeLink } from "./SourceCodeLink";
import {
  ArrowLeft,
  BookOpen,
  HelpCircle,
  Monitor,
  Moon,
  RotateCcw,
  Square,
  Sun,
} from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";

import { ApiError, type ApiClient } from "../api/client";
import { useAudioPlayback } from "../contexts/audioPlayback";
import type {
  CefrLevel,
  Exercise,
  LessonBundle,
  LessonProgressDetail,
  LessonSummary,
} from "../domain/schemas";
import { useNarrationPlayer } from "../hooks/useNarrationPlayer";
import { LessonSummaryView } from "./LessonSummaryView";
import { LiveLessonView } from "./LiveLessonView";
import { NarrationTranscript } from "./NarrationTranscript";
import { ReferenceDrawer } from "./ReferenceDrawer";
import { SlidePlayer } from "./SlidePlayer";
import { ErrorState, LoadingState } from "./StateViews";
import { TutorChatPanel, type TutorFocusContext } from "./TutorChatPanel";
import {
  readStoredPanelOpen,
  readStoredPanelWidth,
  writeStoredPanelOpen,
  writeStoredPanelWidth,
  type SidePanelTab,
} from "./sidePanelStorage";
import { WorkspaceSidePanel } from "./WorkspaceSidePanel";
import { WritingDrillPane } from "./WritingDrillPane";

export type LessonStage = "live" | "slides" | "exercises" | "summary";
export type ThemeMode = "system" | "light" | "dark";

export interface LessonWorkspaceViewProps {
  readonly lessonId: string;
  readonly startOver?: boolean;
  readonly initialMode?: "live" | "review";
  readonly apiClient: ApiClient;
  readonly theme?: ThemeMode;
  readonly onCycleTheme?: () => void;
  readonly onBack: (level?: CefrLevel) => void;
  readonly onSelectLesson: (lessonId: string) => void;
}

type BundleResult =
  | {
      readonly requestKey: string;
      readonly status: "error";
      readonly message: string;
      readonly details: string | null;
    }
  | {
      readonly requestKey: string;
      readonly status: "ready";
      readonly bundle: LessonBundle;
      readonly initialProgress: LessonProgressDetail | null;
      readonly nextLesson: { readonly lessonId: string; readonly goal: string } | null;
    };

interface ActiveWorkspaceProps {
  readonly bundle: LessonBundle;
  readonly initialProgress: LessonProgressDetail | null;
  readonly startOver: boolean;
  readonly initialMode?: "live" | "review";
  readonly nextLesson: { readonly lessonId: string; readonly goal: string } | null;
  readonly apiClient: ApiClient;
  readonly theme?: ThemeMode;
  readonly onCycleTheme?: () => void;
  readonly onBack: (level?: CefrLevel) => void;
  readonly onSelectLesson: (lessonId: string) => void;
}

function initialSlideFor(
  bundle: LessonBundle,
  progress: LessonProgressDetail | null,
  startOver: boolean,
): number {
  const maxSeen = progress?.max_slide_seen ?? null;
  if (startOver || maxSeen === null) {
    return 0;
  }
  return Math.min(Math.max(0, maxSeen), Math.max(0, bundle.lesson.slides.length - 1));
}

function ActiveLessonWorkspace({
  bundle,
  initialProgress,
  startOver,
  initialMode,
  nextLesson,
  apiClient,
  theme = "system",
  onCycleTheme,
  onBack,
  onSelectLesson,
}: ActiveWorkspaceProps) {
  const { lesson, exercises } = bundle;
  const audio = useAudioPlayback();
  const { stopAll: stopAllAudio } = audio;

  const [stage, setStage] = useState<LessonStage>(initialMode === "live" ? "live" : "slides");
  const [slideIndex, setSlideIndex] = useState<number>(() =>
    initialSlideFor(bundle, initialProgress, startOver),
  );
  const [skipNarration, setSkipNarration] = useState(false);
  const [drillSessionKey, setDrillSessionKey] = useState(0);
  const [activeExercise, setActiveExercise] = useState<{
    readonly exercise: Exercise;
    readonly index: number;
  } | null>(null);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [shortcutsOpen, setShortcutsOpen] = useState(false);
  const [pauseSignal, setPauseSignal] = useState(0);

  // Side panel state persisted in localStorage.
  const [panelOpen, setPanelOpen] = useState<boolean>(readStoredPanelOpen);
  const [panelWidth, setPanelWidth] = useState<number>(readStoredPanelWidth);
  const [panelTab, setPanelTab] = useState<SidePanelTab>("transcript");

  const [summaryDetail, setSummaryDetail] = useState<LessonProgressDetail | null>(initialProgress);
  const [summaryLoading, setSummaryLoading] = useState(false);
  const [summaryError, setSummaryError] = useState<{
    readonly message: string;
    readonly details: string | null;
  } | null>(null);
  const [summaryReloadToken, setSummaryReloadToken] = useState(0);

  const shortcutsWrapRef = useRef<HTMLDivElement | null>(null);

  const currentSlide = lesson.slides[slideIndex];

  // Shared slide narration player powering both the Slide card cues and the side-panel Transcript.
  const slidePlayer = useNarrationPlayer({
    lessonId: lesson.lesson_id,
    slideIndex,
    narration: stage === "slides" ? (currentSlide?.narration ?? null) : null,
    hasSayIt: stage === "slides" && (currentSlide?.say_it ?? null) !== null,
    skipNarration,
    apiClient,
  });

  // Stop all audio when leaving the lesson or switching stages.
  useEffect(() => {
    stopAllAudio();
  }, [stage, stopAllAudio]);

  useEffect(() => {
    return () => {
      stopAllAudio();
    };
  }, [stopAllAudio]);

  // Close shortcuts popover on outside click or Escape.
  useEffect(() => {
    if (!shortcutsOpen) {
      return;
    }
    const onPointerDown = (event: MouseEvent) => {
      if (
        event.target instanceof Node &&
        shortcutsWrapRef.current !== null &&
        !shortcutsWrapRef.current.contains(event.target)
      ) {
        setShortcutsOpen(false);
      }
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setShortcutsOpen(false);
      }
    };
    document.addEventListener("mousedown", onPointerDown);
    window.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("mousedown", onPointerDown);
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [shortcutsOpen]);

  // Record slide seen whenever the learner views a slide.
  useEffect(() => {
    if (stage !== "slides") {
      return;
    }
    const controller = new AbortController();
    apiClient.recordSlideSeen(lesson.lesson_id, slideIndex, controller.signal).catch(() => {
      // Non-blocking: slide viewing must never fail if progress persistence is offline.
    });
    return () => {
      controller.abort();
    };
  }, [apiClient, lesson.lesson_id, slideIndex, stage]);

  // Refresh authoritative lesson progress when entering Summary.
  useEffect(() => {
    if (stage !== "summary") {
      return;
    }
    const controller = new AbortController();
    apiClient
      .getLessonProgress(lesson.lesson_id, controller.signal)
      .then((detail) => {
        if (!controller.signal.aborted) {
          setSummaryDetail(detail);
          setSummaryLoading(false);
          setSummaryError(null);
        }
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) {
          return;
        }
        setSummaryLoading(false);
        setSummaryError({
          message:
            error instanceof ApiError ? error.message : "Could not load lesson progress summary.",
          details: error instanceof ApiError ? error.details : null,
        });
      });
    return () => {
      controller.abort();
    };
  }, [apiClient, lesson.lesson_id, stage, summaryReloadToken]);

  const handlePanelOpenChange = useCallback((nextOpen: boolean) => {
    setPanelOpen(nextOpen);
    writeStoredPanelOpen(nextOpen);
  }, []);

  const handlePanelWidthChange = useCallback((nextWidth: number) => {
    setPanelWidth(nextWidth);
    writeStoredPanelWidth(nextWidth);
  }, []);

  const handleRequestTutorFocus = useCallback(() => {
    setPanelOpen(true);
    writeStoredPanelOpen(true);
    setPanelTab("tutor");
  }, []);

  const handleExerciseChecked = useCallback(() => {
    apiClient
      .getLessonProgress(lesson.lesson_id)
      .then((detail) => {
        setSummaryDetail(detail);
      })
      .catch(() => {
        // Non-blocking progress refresh.
      });
  }, [apiClient, lesson.lesson_id]);

  const handleExerciseChange = useCallback((exercise: Exercise | null, index: number) => {
    setActiveExercise(exercise !== null ? { exercise, index } : null);
  }, []);

  const handleLearnerTutorActivity = useCallback(() => {
    setPauseSignal((count) => count + 1);
  }, []);

  const handleSlideChange = useCallback(
    (nextIndex: number) => {
      stopAllAudio();
      setSlideIndex(nextIndex);
    },
    [stopAllAudio],
  );

  const handleStartOver = () => {
    stopAllAudio();
    setStage("slides");
    setSlideIndex(0);
    setDrillSessionKey((key) => key + 1);
    setActiveExercise(null);
  };

  const handleGoToExercises = () => {
    stopAllAudio();
    if (exercises.length === 0) {
      setSummaryLoading(true);
      setStage("summary");
      return;
    }
    setStage("exercises");
  };

  const handleGoToSummary = () => {
    stopAllAudio();
    setSummaryLoading(true);
    setSummaryError(null);
    setStage("summary");
  };

  const tutorFocus: TutorFocusContext =
    stage === "exercises" && activeExercise !== null
      ? {
          label: `Exercise ${String(activeExercise.index + 1)} – ${activeExercise.exercise.prompt_en}`,
          slideIndex: null,
          exerciseId: activeExercise.exercise.exercise_id,
        }
      : {
          label:
            currentSlide !== undefined
              ? `Slide ${String(slideIndex + 1)} – ${currentSlide.title}`
              : lesson.goal,
          slideIndex: currentSlide !== undefined ? slideIndex : null,
          exerciseId: null,
        };

  const hasReference = lesson.key_points.length > 0 || lesson.vocab.length > 0;
  const stageIndex = stage === "live" ? -1 : stage === "slides" ? 0 : stage === "exercises" ? 1 : 2;
  const themeTitle =
    theme === "system" ? "Theme: Auto" : theme === "dark" ? "Theme: Dark" : "Theme: Light";

  return (
    <div className="lesson-workspace">
      <header className="workspace-bar">
        <div className="workspace-bar__left">
          <button
            type="button"
            className="btn btn--ghost btn--compact workspace-back-btn"
            onClick={() => {
              stopAllAudio();
              onBack(lesson.level);
            }}
          >
            <ArrowLeft size={16} aria-hidden="true" />
            <span>Lessons</span>
          </button>
          <span className="workspace-bar__divider" aria-hidden="true" />
          <h1 className="workspace-bar__title" title={lesson.goal}>
            {lesson.goal}
          </h1>
        </div>

        <nav className="stage-segments" aria-label="Lesson stages">
          <button
            type="button"
            className={`stage-segment${stage === "live" ? " stage-segment--active" : ""}`}
            aria-current={stage === "live" ? "step" : undefined}
            onClick={() => {
              stopAllAudio();
              setStage("live");
            }}
          >
            <span className="stage-segment__label">Live lesson</span>
            <span className="stage-segment__line" aria-hidden="true" />
          </button>

          <button
            type="button"
            className={`stage-segment${stage === "slides" ? " stage-segment--active" : ""}${stageIndex > 0 ? " stage-segment--done" : ""}`}
            aria-current={stage === "slides" ? "step" : undefined}
            onClick={() => {
              stopAllAudio();
              setStage("slides");
            }}
          >
            <span className="stage-segment__label">Slides</span>
            <span className="stage-segment__line" aria-hidden="true" />
          </button>

          <button
            type="button"
            className={`stage-segment${stage === "exercises" ? " stage-segment--active" : ""}${stageIndex > 1 ? " stage-segment--done" : ""}`}
            aria-current={stage === "exercises" ? "step" : undefined}
            disabled={exercises.length === 0}
            onClick={handleGoToExercises}
          >
            <span className="stage-segment__label">Exercises</span>
            <span className="stage-segment__line" aria-hidden="true" />
          </button>

          <button
            type="button"
            className={`stage-segment${stage === "summary" ? " stage-segment--active" : ""}`}
            aria-current={stage === "summary" ? "step" : undefined}
            onClick={handleGoToSummary}
          >
            <span className="stage-segment__label">Summary</span>
            <span className="stage-segment__line" aria-hidden="true" />
          </button>
        </nav>

        <div className="workspace-bar__right">
          {audio.isAnyActive ? (
            <button
              type="button"
              className="btn btn--stop-audio btn--compact"
              onClick={stopAllAudio}
              data-testid="global-stop-audio"
              title="Stop all audio (Esc)"
            >
              <Square size={12} fill="currentColor" aria-hidden="true" />
              <span>Stop</span>
            </button>
          ) : null}

          {hasReference ? (
            <button
              type="button"
              className="icon-btn"
              aria-label="Key points & vocab"
              aria-haspopup="dialog"
              aria-expanded={drawerOpen}
              title={`Key points & vocabulary (${String(lesson.vocab.length)})`}
              onClick={() => {
                setDrawerOpen(true);
              }}
            >
              <BookOpen size={17} aria-hidden="true" />
            </button>
          ) : null}

          <div className="shortcuts-anchor" ref={shortcutsWrapRef}>
            <button
              type="button"
              className={`icon-btn${shortcutsOpen ? " icon-btn--active" : ""}`}
              aria-label="Keyboard shortcuts"
              aria-expanded={shortcutsOpen}
              aria-haspopup="dialog"
              title="Keyboard shortcuts"
              onClick={() => {
                setShortcutsOpen((prev) => !prev);
              }}
            >
              <HelpCircle size={17} aria-hidden="true" />
            </button>

            {shortcutsOpen ? (
              <div
                className="shortcuts-popover"
                role="dialog"
                aria-label="Keyboard shortcuts"
                data-testid="shortcuts-popover"
              >
                <p className="shortcuts-popover__title">Keyboard shortcuts</p>
                <dl className="shortcuts-popover__list">
                  <div>
                    <dt>Play / pause narration</dt>
                    <dd>
                      <kbd>Space</kbd>
                    </dd>
                  </div>
                  <div>
                    <dt>Replay current step</dt>
                    <dd>
                      <kbd>R</kbd>
                    </dd>
                  </div>
                  <div>
                    <dt>Previous / next slide</dt>
                    <dd>
                      <kbd>←</kbd> <kbd>→</kbd>
                    </dd>
                  </div>
                  <div>
                    <dt>Stop any audio</dt>
                    <dd>
                      <kbd>Esc</kbd>
                    </dd>
                  </div>
                </dl>
              </div>
            ) : null}
          </div>

          <button
            type="button"
            className="icon-btn"
            aria-label="Start over"
            title="Start lesson over"
            onClick={handleStartOver}
          >
            <RotateCcw size={16} aria-hidden="true" />
          </button>

          <AudioSettingsButton apiClient={apiClient} />
          <SourceCodeLink />

          {onCycleTheme !== undefined ? (
            <button
              type="button"
              className="icon-btn"
              aria-label={themeTitle}
              title={themeTitle}
              onClick={onCycleTheme}
            >
              {theme === "dark" ? (
                <Moon size={16} aria-hidden="true" />
              ) : theme === "light" ? (
                <Sun size={16} aria-hidden="true" />
              ) : (
                <Monitor size={16} aria-hidden="true" />
              )}
            </button>
          ) : null}
        </div>
      </header>

      <div
        className={`workspace-main${stage === "summary" || stage === "live" ? " workspace-main--single" : ""}`}
      >
        {stage === "live" ? (
          <LiveLessonView
            lessonId={lesson.lesson_id}
            lessonGoal={lesson.goal}
            apiClient={apiClient}
            onReviewSlides={() => {
              stopAllAudio();
              setStage("slides");
            }}
            onBackToCatalog={() => {
              stopAllAudio();
              onBack(lesson.level);
            }}
          />
        ) : null}

        {stage === "slides" ? (
          <div className="workspace-stage">
            <SlidePlayer
              lessonId={lesson.lesson_id}
              slides={lesson.slides}
              slideIndex={slideIndex}
              onSlideChange={handleSlideChange}
              pauseSignal={pauseSignal}
              hasExercises={exercises.length > 0}
              onGoToExercises={handleGoToExercises}
              apiClient={apiClient}
              externalPlayer={slidePlayer}
              skipNarration={skipNarration}
              onToggleSkipNarration={() => {
                setSkipNarration((prev) => !prev);
              }}
              showCompactCaption={!panelOpen || panelTab !== "transcript"}
            />
          </div>
        ) : null}

        {stage === "exercises" ? (
          <div className="workspace-stage">
            <WritingDrillPane
              key={`${lesson.lesson_id}-${String(drillSessionKey)}`}
              lessonId={lesson.lesson_id}
              exercises={exercises}
              apiClient={apiClient}
              onExerciseChange={handleExerciseChange}
              onExerciseChecked={handleExerciseChecked}
              onComplete={handleGoToSummary}
            />
          </div>
        ) : null}

        {stage === "summary" ? (
          <LessonSummaryView
            lessonGoal={lesson.goal}
            progress={summaryDetail}
            loading={summaryLoading}
            error={summaryError}
            nextLessonId={nextLesson?.lessonId ?? null}
            nextLessonGoal={nextLesson?.goal ?? null}
            onRetryLoad={() => {
              setSummaryLoading(true);
              setSummaryError(null);
              setSummaryReloadToken((token) => token + 1);
            }}
            onRepeatLesson={handleStartOver}
            onNextLesson={() => {
              if (nextLesson !== null) {
                stopAllAudio();
                onSelectLesson(nextLesson.lessonId);
              }
            }}
            onBackToCatalog={() => {
              stopAllAudio();
              onBack(lesson.level);
            }}
          />
        ) : null}

        {stage !== "summary" && stage !== "live" ? (
          <WorkspaceSidePanel
            open={panelOpen}
            width={panelWidth}
            activeTab={panelTab}
            showTranscriptTab={stage === "slides"}
            onOpenChange={handlePanelOpenChange}
            onWidthChange={handlePanelWidthChange}
            onTabChange={setPanelTab}
            transcriptContent={
              currentSlide !== undefined ? (
                <NarrationTranscript slide={currentSlide} player={slidePlayer} />
              ) : null
            }
            tutorContent={
              <TutorChatPanel
                key={lesson.lesson_id}
                lessonId={lesson.lesson_id}
                focus={tutorFocus}
                apiClient={apiClient}
                onLearnerActivity={handleLearnerTutorActivity}
                onRequestPanelFocus={handleRequestTutorFocus}
              />
            }
          />
        ) : null}
      </div>

      <ReferenceDrawer
        open={drawerOpen}
        keyPoints={lesson.key_points}
        vocab={lesson.vocab}
        onClose={() => {
          setDrawerOpen(false);
        }}
      />
    </div>
  );
}

function findNextLesson(
  lessons: readonly LessonSummary[],
  lessonId: string,
): { readonly lessonId: string; readonly goal: string } | null {
  const idx = lessons.findIndex((item) => item.lesson_id === lessonId);
  if (idx === -1) {
    return null;
  }
  const next = lessons[idx + 1];
  return next !== undefined ? { lessonId: next.lesson_id, goal: next.goal } : null;
}

export function LessonWorkspaceView({
  lessonId,
  startOver = false,
  initialMode,
  apiClient,
  theme,
  onCycleTheme,
  onBack,
  onSelectLesson,
}: LessonWorkspaceViewProps) {
  const [reloadToken, setReloadToken] = useState(0);
  const requestKey = `${lessonId}:${String(startOver)}:${initialMode ?? "review"}:${String(reloadToken)}`;
  const [result, setResult] = useState<BundleResult | null>(null);

  useEffect(() => {
    const controller = new AbortController();

    async function load() {
      const [bundle, initialProgress] = await Promise.all([
        apiClient.getLesson(lessonId, controller.signal),
        apiClient.getLessonProgress(lessonId, controller.signal).catch(() => null),
      ]);
      const levelLessons = await apiClient
        .listLessons(bundle.lesson.level, controller.signal)
        .catch(() => [] as readonly LessonSummary[]);
      if (!controller.signal.aborted) {
        setResult({
          requestKey,
          status: "ready",
          bundle,
          initialProgress,
          nextLesson: findNextLesson(levelLessons, bundle.lesson.lesson_id),
        });
      }
    }

    load().catch((error: unknown) => {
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

  if (currentResult === null) {
    return (
      <div className="lesson-workspace lesson-workspace--centered">
        <LoadingState label="Loading lesson…" />
      </div>
    );
  }

  if (currentResult.status === "error") {
    return (
      <div className="lesson-workspace lesson-workspace--centered">
        <div className="workspace-error-wrap">
          <button
            type="button"
            className="btn btn--secondary btn--compact"
            onClick={() => {
              onBack();
            }}
          >
            <ArrowLeft size={16} aria-hidden="true" />
            <span>All lessons</span>
          </button>
          <ErrorState
            title="Could not load lesson"
            message={currentResult.message}
            details={currentResult.details}
            onRetry={() => {
              setReloadToken((token) => token + 1);
            }}
          />
        </div>
      </div>
    );
  }

  return (
    <ActiveLessonWorkspace
      key={requestKey}
      bundle={currentResult.bundle}
      initialProgress={currentResult.initialProgress}
      startOver={startOver}
      initialMode={initialMode}
      nextLesson={currentResult.nextLesson}
      apiClient={apiClient}
      theme={theme}
      onCycleTheme={onCycleTheme}
      onBack={onBack}
      onSelectLesson={onSelectLesson}
    />
  );
}
