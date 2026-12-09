import { useCallback, useEffect, useState } from "react";

import { CefrLevelSchema, type CefrLevel } from "../domain/schemas";

export type AppRoute =
  | { readonly view: "catalog"; readonly level: CefrLevel }
  | { readonly view: "lesson"; readonly lessonId: string }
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
    const lessonId = decodeURIComponent(cleaned.slice("lesson/".length));
    if (lessonId.length > 0) {
      return { view: "lesson", lessonId };
    }
  }
  return { view: "catalog", level: DEFAULT_LEVEL };
}

export function formatHashRoute(route: AppRoute): string {
  switch (route.view) {
    case "catalog":
      return `#/level/${route.level}`;
    case "lesson":
      return `#/lesson/${encodeURIComponent(route.lessonId)}`;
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
