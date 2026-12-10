import { describe, expect, it } from "vitest";

import { MIN_FIT_SCALE, fitScale, maxZoomForViewport } from "./fitScale";

const NATURAL = { width: 660, height: 500 };

describe("fitScale", () => {
  it("grows up to the tier maximum when there is room", () => {
    expect(fitScale(NATURAL, { width: 2000, height: 2000 }, 1.4)).toBe(1.4);
  });

  it("shrinks so the height fits", () => {
    expect(fitScale(NATURAL, { width: 2000, height: 400 }, 1.4)).toBeCloseTo(0.8);
  });

  it("shrinks so the width fits", () => {
    expect(fitScale(NATURAL, { width: 330, height: 2000 }, 1.25)).toBe(MIN_FIT_SCALE);
    expect(fitScale(NATURAL, { width: 528, height: 2000 }, 1.25)).toBeCloseTo(0.8);
  });

  it("never goes below the floor", () => {
    expect(fitScale(NATURAL, { width: 2000, height: 100 }, 1.4)).toBe(MIN_FIT_SCALE);
    expect(fitScale(NATURAL, { width: 2000, height: 100 }, 1.4, 0.7)).toBe(0.7);
  });

  it("returns 1 while a size is not measured yet", () => {
    expect(fitScale({ width: 0, height: 0 }, { width: 800, height: 600 }, 1.4)).toBe(1);
    expect(fitScale(NATURAL, { width: 0, height: 600 }, 1.4)).toBe(1);
  });
});

describe("maxZoomForViewport", () => {
  it("picks the large-screen tiers", () => {
    expect(maxZoomForViewport(1366, 768)).toBe(1);
    expect(maxZoomForViewport(1920, 1080)).toBe(1.25);
    expect(maxZoomForViewport(2560, 1440)).toBe(1.4);
    expect(maxZoomForViewport(2560, 1000)).toBe(1.25);
  });
});
