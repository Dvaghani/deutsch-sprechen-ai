import { useEffect, useState } from "react";

import { defaultApiClient, type ApiClient } from "./api/client";
import { BlockGallery } from "./components/BlockGallery";
import { LessonCatalogView } from "./components/LessonCatalogView";
import { LessonWorkspaceView } from "./components/LessonWorkspaceView";
import { useHashRoute } from "./hooks/useHashRoute";

export interface AppProps {
  readonly apiClient?: ApiClient;
}

type ThemePreference = "system" | "light" | "dark";

export default function App({ apiClient = defaultApiClient }: AppProps) {
  const { route, navigate } = useHashRoute();
  const [theme, setTheme] = useState<ThemePreference>("system");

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

  const themeLabel =
    theme === "system" ? "Theme: Auto" : theme === "dark" ? "Theme: Dark" : "Theme: Light";

  return (
    <div className="app-shell">
      <header className="app-header">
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
            <a
              href="#/level/A1"
              className={`app-nav__link${route.view !== "gallery" ? " app-nav__link--active" : ""}`}
              aria-current={route.view !== "gallery" ? "page" : undefined}
              onClick={(event) => {
                event.preventDefault();
                navigate({ view: "catalog", level: route.view === "catalog" ? route.level : "A1" });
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
            <button type="button" className="btn btn--chip" onClick={cycleTheme}>
              {themeLabel}
            </button>
          </nav>
        </div>
      </header>

      <main className="app-main">
        {route.view === "catalog" ? (
          <LessonCatalogView
            level={route.level}
            apiClient={apiClient}
            onSelectLevel={(nextLevel) => {
              navigate({ view: "catalog", level: nextLevel });
            }}
            onSelectLesson={(lessonId) => {
              navigate({ view: "lesson", lessonId });
            }}
          />
        ) : null}

        {route.view === "lesson" ? (
          <LessonWorkspaceView
            lessonId={route.lessonId}
            apiClient={apiClient}
            onBack={() => {
              navigate({ view: "catalog", level: "A1" });
            }}
          />
        ) : null}

        {route.view === "gallery" ? <BlockGallery /> : null}
      </main>
    </div>
  );
}
