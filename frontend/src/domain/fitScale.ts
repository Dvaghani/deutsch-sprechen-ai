/** Smallest scale a stage card may shrink to before it would become unreadable. */
export const MIN_FIT_SCALE = 0.6;

export interface Size {
  readonly width: number;
  readonly height: number;
}

/**
 * The scale that makes a card of its natural size fit the available area: never above `maxZoom`
 * (the large-screen tier), never below `floor`. Unmeasured sizes (zero or negative) give 1.
 */
export function fitScale(
  natural: Size,
  available: Size,
  maxZoom: number,
  floor: number = MIN_FIT_SCALE,
): number {
  if (natural.width <= 0 || natural.height <= 0 || available.width <= 0 || available.height <= 0) {
    return 1;
  }
  const fitting = Math.min(
    maxZoom,
    available.height / natural.height,
    available.width / natural.width,
  );
  return Math.max(floor, fitting);
}

/** The most the stage card may grow on this viewport (the large-screen tiers). */
export function maxZoomForViewport(viewportWidth: number, viewportHeight: number): number {
  if (viewportWidth >= 2200 && viewportHeight >= 1200) {
    return 1.4;
  }
  if (viewportWidth >= 1600 && viewportHeight >= 900) {
    return 1.25;
  }
  return 1;
}
