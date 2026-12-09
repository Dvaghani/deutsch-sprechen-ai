import { useCallback, useEffect, useState } from "react";

import { CefrLevelSchema, type CefrLevel } from "../domain/schemas";

export type AppRoute =
  | { readonly view: "catalog"; readonly level: CefrLevel }
  | { readonly view: "lesson"; readonly lessonId: string; readonly startOver?: boolean }
  | { readonly view: "gallery" };

const DEFAULT_LEVEL: CefrLevel = "A1";

export function parseHashRoute(hash: string): AppRoute {
  const cleaned = hash.replace(/^#\/?/, "").trim();
  if (cleaned === "" || cleaned === "/") {
    return { view: "catalog", level: DEFAULT_LEVEL };
  }
  if (cleaned === "gallery") {
    return { view: "gallery" };
  }
  if (cleaned.startsWith("level/")) {
    const rawLevel = decodeURIComponent(cleaned.slice("level/".length));
    const parsed = CefrLevelSchema.safeParse(rawLevel);
    return { view: "catalog", level: parsed.success ? parsed.data : DEFAULT_LEVEL };
  }
  if (cleaned.startsWith("lesson/")) {
    const rest = cleaned.slice("lesson/".length);
    const [rawId = "", rawQuery = ""] = rest.split("?");
    const lessonId = decodeURIComponent(rawId);
    if (lessonId.length > 0) {
      const params = new URLSearchParams(rawQuery);
      const startOver = params.get("restart") === "1";
      return startOver
        ? { view: "lesson", lessonId, startOver: true }
        : { view: "lesson", lessonId };
    }
  }
  return { view: "catalog", level: DEFAULT_LEVEL };
}

export function formatHashRoute(route: AppRoute): string {
  switch (route.view) {
    case "catalog":
      return `#/level/${route.level}`;
    case "lesson": {
      const base = `#/lesson/${encodeURIComponent(route.lessonId)}`;
      return route.startOver ? `${base}?restart=1` : base;
    }
    case "gallery":
      return "#/gallery";
  }
}

export function useHashRoute(): {
  readonly route: AppRoute;
  readonly navigate: (route: AppRoute) => void;
} {
  const [route, setRoute] = useState<AppRoute>(() => parseHashRoute(window.location.hash));

  useEffect(() => {
    const onHashChange = () => {
      setRoute(parseHashRoute(window.location.hash));
    };
    window.addEventListener("hashchange", onHashChange);
    return () => {
      window.removeEventListener("hashchange", onHashChange);
    };
  }, []);

  const navigate = useCallback((nextRoute: AppRoute) => {
    const nextHash = formatHashRoute(nextRoute);
    if (window.location.hash !== nextHash) {
      window.location.hash = nextHash;
    } else {
      setRoute(nextRoute);
    }
  }, []);

  return { route, navigate };
}
