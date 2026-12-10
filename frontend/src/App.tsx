import { Monitor, Moon, Square, Sun } from "lucide-react";
import { useEffect, useState } from "react";

import { defaultApiClient, type ApiClient } from "./api/client";
import { AudioSettingsButton } from "./components/AudioSettingsButton";
import { BlockGallery } from "./components/BlockGallery";
import { SourceCodeLink } from "./components/SourceCodeLink";
import { LessonCatalogView } from "./components/LessonCatalogView";
import { LessonWorkspaceView, type ThemeMode } from "./components/LessonWorkspaceView";
import { AudioPlaybackProvider } from "./contexts/AudioPlaybackProvider";
import { useAudioPlayback } from "./contexts/audioPlayback";
import { LexiconProvider } from "./contexts/LexiconProvider";
import { useHashRoute } from "./hooks/useHashRoute";

export interface AppProps {
  readonly apiClient?: ApiClient;
}

function GlobalAudioStopButton() {
  const audio = useAudioPlayback();
  if (!audio.isAnyActive) {
    return null;
  }
  return (
    <button
      type="button"
      className="btn btn--stop-audio btn--compact"
      onClick={audio.stopAll}
      data-testid="global-stop-audio"
      title="Stop all audio (Esc)"
    >
      <Square size={12} fill="currentColor" aria-hidden="true" />
      <span>Stop</span>
    </button>
  );
}

function AppContent({
  apiClient,
  theme,
  onCycleTheme,
}: {
  readonly apiClient: ApiClient;
  readonly theme: ThemeMode;
  readonly onCycleTheme: () => void;
}) {
  const { route, navigate } = useHashRoute();
  const audio = useAudioPlayback();
  const { stopAll: stopAllAudio } = audio;

  // Stop all audio whenever the top-level route changes (e.g. leaving a lesson or gallery).
  const routeKey =
    route.view === "lesson"
      ? `lesson:${route.lessonId}`
      : route.view === "catalog"
        ? `catalog:${route.level}`
        : "gallery";
  useEffect(() => {
    stopAllAudio();
  }, [routeKey, stopAllAudio]);

  const themeTitle =
    theme === "system" ? "Theme: Auto" : theme === "dark" ? "Theme: Dark" : "Theme: Light";
  const isWorkspace = route.view === "lesson";
  const isCatalog = route.view === "catalog";

  return (
    <div className={`app-shell${isWorkspace ? " app-shell--workspace" : ""}`}>
      {!isWorkspace ? (
        <header className={`app-header${isCatalog ? " app-header--wide" : ""}`}>
          <div className="app-header__inner">
            <a
              href="#/level/A1"
              className="app-brand"
              onClick={(event) => {
                event.preventDefault();
                navigate({ view: "catalog", level: "A1" });
              }}
            >
              German Tutor
            </a>

            <nav className="app-nav" aria-label="Primary navigation">
              <GlobalAudioStopButton />
              <a
                href="#/level/A1"
                className={`app-nav__link${route.view !== "gallery" ? " app-nav__link--active" : ""}`}
                aria-current={route.view !== "gallery" ? "page" : undefined}
                onClick={(event) => {
                  event.preventDefault();
                  navigate({
                    view: "catalog",
                    level: route.view === "catalog" ? route.level : "A1",
                  });
                }}
              >
                Lessons
              </a>
              <a
                href="#/gallery"
                className={`app-nav__link${route.view === "gallery" ? " app-nav__link--active" : ""}`}
                aria-current={route.view === "gallery" ? "page" : undefined}
                onClick={(event) => {
                  event.preventDefault();
                  navigate({ view: "gallery" });
                }}
              >
                Block Gallery
              </a>
              <AudioSettingsButton apiClient={apiClient} />
              <SourceCodeLink />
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
            </nav>
          </div>
        </header>
      ) : null}

      <main
        className={`app-main${isWorkspace ? " app-main--workspace" : ""}${isCatalog ? " app-main--catalog" : ""}`}
      >
        {route.view === "catalog" ? (
          <LessonCatalogView
            level={route.level}
            apiClient={apiClient}
            onSelectLevel={(nextLevel) => {
              navigate({ view: "catalog", level: nextLevel });
            }}
            onSelectLesson={(lessonId, options) => {
              navigate({
                view: "lesson",
                lessonId,
                startOver: options?.startOver,
                mode: options?.mode,
              });
            }}
          />
        ) : null}

        {route.view === "lesson" ? (
          <LessonWorkspaceView
            lessonId={route.lessonId}
            startOver={route.startOver}
            initialMode={route.mode}
            apiClient={apiClient}
            theme={theme}
            onCycleTheme={onCycleTheme}
            onBack={(level) => {
              navigate({ view: "catalog", level: level ?? "A1" });
            }}
            onSelectLesson={(nextLessonId) => {
              navigate({ view: "lesson", lessonId: nextLessonId });
            }}
          />
        ) : null}

        {route.view === "gallery" ? <BlockGallery /> : null}
      </main>
    </div>
  );
}

export default function App({ apiClient = defaultApiClient }: AppProps) {
  const [theme, setTheme] = useState<ThemeMode>("system");

  useEffect(() => {
    const root = document.documentElement;
    if (theme === "system") {
      root.removeAttribute("data-theme");
    } else {
      root.setAttribute("data-theme", theme);
    }
  }, [theme]);

  const cycleTheme = () => {
    setTheme((prev) => {
      if (prev === "system") {
        return "dark";
      }
      if (prev === "dark") {
        return "light";
      }
      return "system";
    });
  };

  return (
    <AudioPlaybackProvider apiClient={apiClient}>
      <LexiconProvider apiClient={apiClient}>
        <AppContent apiClient={apiClient} theme={theme} onCycleTheme={cycleTheme} />
      </LexiconProvider>
    </AudioPlaybackProvider>
  );
}
