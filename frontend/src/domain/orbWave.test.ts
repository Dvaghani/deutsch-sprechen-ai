import { describe, expect, it } from "vitest";

import { buildClosedWavePath, buildStaticOrbFrame, computeOrbFrame } from "./orbWave";

describe("orbWave SVG harmonic path helpers", () => {
  it("builds a closed quadratic SVG path starting with M and ending with Z", () => {
    const path = buildClosedWavePath(48, 3, 6, 0.5, 2, 3, 1.0, 0.1);
    expect(path.startsWith("M")).toBe(true);
    expect(path.includes(" Q")).toBe(true);
    expect(path.endsWith(" Z")).toBe(true);
  });

  it("returns valid static frames for every presence state", () => {
    for (const state of ["idle", "listening", "thinking", "speaking"] as const) {
      const frame = buildStaticOrbFrame(state);
      expect(frame.wave1.endsWith(" Z")).toBe(true);
      expect(frame.wave2.endsWith(" Z")).toBe(true);
      expect(frame.wave3.endsWith(" Z")).toBe(true);
      expect(frame.haloR).toBeGreaterThan(50);
      expect(frame.coreR).toBeGreaterThan(15);
    }
  });

  it("scales listening wave radius, halo, and core from the real mic level (0..1)", () => {
    const quiet = computeOrbFrame("listening", 1.0, 0.033, 0, 0, 0);
    const loud = computeOrbFrame("listening", 1.0, 0.033, 0, 0, 1);

    expect(loud.nextSmoothLevel).toBeGreaterThan(quiet.nextSmoothLevel);
    expect(loud.haloR).toBeGreaterThan(quiet.haloR);
    expect(loud.haloOpacity).toBeGreaterThan(quiet.haloOpacity);
    expect(loud.coreR).toBeGreaterThan(quiet.coreR);
    expect(loud.wave1).not.toBe(quiet.wave1);
  });

  it("clamps out-of-range mic levels safely", () => {
    const below = computeOrbFrame("listening", 1.0, 0.033, 0, 0, -5);
    const zero = computeOrbFrame("listening", 1.0, 0.033, 0, 0, 0);
    expect(below.haloR).toBe(zero.haloR);

    const above = computeOrbFrame("listening", 1.0, 0.033, 0, 0, 42);
    const one = computeOrbFrame("listening", 1.0, 0.033, 0, 0, 1);
    expect(above.haloR).toBe(one.haloR);
  });

  it("advances phase across thinking and speaking states", () => {
    const thinking = computeOrbFrame("thinking", 2.0, 0.033, 0.5, 0, 0);
    expect(thinking.nextPhase).toBeGreaterThan(0.5);
    expect(thinking.wave1.endsWith(" Z")).toBe(true);

    const speaking = computeOrbFrame("speaking", 2.0, 0.033, 0.5, 0, 0);
    expect(speaking.nextPhase).toBeGreaterThan(0.5);
    expect(speaking.haloOpacity).toBeGreaterThanOrEqual(0);
  });
});
