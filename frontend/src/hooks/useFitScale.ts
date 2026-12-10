import { useLayoutEffect, useRef, useState, useSyncExternalStore, type RefObject } from "react";

import { fitScale, maxZoomForViewport, type Size } from "../domain/fitScale";

export interface FitScale {
  readonly areaRef: RefObject<HTMLDivElement | null>;
  readonly cardRef: RefObject<HTMLElement | null>;
  /** Scale to apply to the card (1 when fitting is off or nothing is measured yet). */
  readonly scale: number;
  /** The card's natural (unscaled) size, or null until measured. */
  readonly natural: Size | null;
}

/**
 * Scales a card so it fits its area without scrolling: min(tier zoom, height ratio, width ratio),
 * floored. Measures the card's layout size (unaffected by transforms) and the area, and
 * re-measures whenever either changes size.
 */
export function useFitScale(enabled: boolean): FitScale {
  const areaRef = useRef<HTMLDivElement | null>(null);
  const cardRef = useRef<HTMLElement | null>(null);
  const [state, setState] = useState<{ scale: number; natural: Size | null }>({
    scale: 1,
    natural: null,
  });

  useLayoutEffect(() => {
    const area = areaRef.current;
    const card = cardRef.current;
    if (!enabled || area === null || card === null) {
      setState((prev) =>
        prev.scale === 1 && prev.natural === null ? prev : { scale: 1, natural: null },
      );
      return;
    }
    const measure = () => {
      const natural = { width: card.offsetWidth, height: card.offsetHeight };
      const scale = fitScale(
        natural,
        { width: area.clientWidth, height: area.clientHeight },
        maxZoomForViewport(window.innerWidth, window.innerHeight),
      );
      setState((prev) =>
        prev.scale === scale &&
        prev.natural?.width === natural.width &&
        prev.natural.height === natural.height
          ? prev
          : { scale, natural },
      );
    };
    measure();
    if (typeof ResizeObserver === "undefined") {
      return;
    }
    const observer = new ResizeObserver(measure);
    observer.observe(area);
    observer.observe(card);
    return () => {
      observer.disconnect();
    };
  }, [enabled]);

  return { areaRef, cardRef, scale: state.scale, natural: state.natural };
}

/** Widest viewport (px) that keeps the stacked phone layout, where nothing is scaled. */
const PHONE_LAYOUT_MAX_WIDTH_PX = 860;
const DESKTOP_QUERY = `(min-width: ${String(PHONE_LAYOUT_MAX_WIDTH_PX + 1)}px)`;

function subscribeDesktop(onChange: () => void): () => void {
  if (typeof window.matchMedia !== "function") {
    return () => undefined;
  }
  const query = window.matchMedia(DESKTOP_QUERY);
  query.addEventListener("change", onChange);
  return () => {
    query.removeEventListener("change", onChange);
  };
}

function isDesktop(): boolean {
  return typeof window.matchMedia === "function" && window.matchMedia(DESKTOP_QUERY).matches;
}

/** True on the side-by-side layout (above the phone breakpoint), where the stage fits to height. */
export function useDesktopLayout(): boolean {
  return useSyncExternalStore(subscribeDesktop, isDesktop, () => false);
}
