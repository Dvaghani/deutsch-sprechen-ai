export type OrbPresenceState = "idle" | "listening" | "thinking" | "speaking";

export interface OrbFrame {
  readonly wave1: string;
  readonly wave2: string;
  readonly wave3: string;
  readonly haloR: number;
  readonly haloOpacity: number;
  readonly coreR: number;
  readonly nextPhase: number;
  readonly nextSmoothLevel: number;
}

const WAVE_POINTS = 28;
const ORB_CENTER_X = 90;
const ORB_CENTER_Y = 90;

/**
 * Builds a smooth closed quadratic SVG path from polar harmonic points.
 * Cheap string construction with no blur filters, designed for weak CPUs without GPU acceleration.
 */
export function buildClosedWavePath(
  baseR: number,
  freq1: number,
  amp1: number,
  phase1: number,
  freq2: number,
  amp2: number,
  phase2: number,
  tilt: number,
): string {
  const pts: { readonly x: number; readonly y: number }[] = [];
  for (let i = 0; i < WAVE_POINTS; i += 1) {
    const theta = (i / WAVE_POINTS) * Math.PI * 2;
    const r =
      baseR + Math.sin(theta * freq1 + phase1) * amp1 + Math.cos(theta * freq2 - phase2) * amp2;
    pts.push({
      x: ORB_CENTER_X + Math.cos(theta + tilt) * r,
      y: ORB_CENTER_Y + Math.sin(theta + tilt) * r,
    });
  }

  let d = "";
  for (let i = 0; i < WAVE_POINTS; i += 1) {
    const p0 = pts[i];
    const p1 = pts[(i + 1) % WAVE_POINTS];
    const prev = pts[WAVE_POINTS - 1];
    if (p0 === undefined || p1 === undefined || prev === undefined) {
      continue;
    }
    const mx = (p0.x + p1.x) * 0.5;
    const my = (p0.y + p1.y) * 0.5;
    if (i === 0) {
      const startX = (prev.x + p0.x) * 0.5;
      const startY = (prev.y + p0.y) * 0.5;
      d += `M${startX.toFixed(1)},${startY.toFixed(1)}`;
    }
    d += ` Q${p0.x.toFixed(1)},${p0.y.toFixed(1)} ${mx.toFixed(1)},${my.toFixed(1)}`;
  }
  return `${d} Z`;
}

/**
 * Static sculptural orb frame used on initial paint and when `prefers-reduced-motion: reduce` is active.
 */
export function buildStaticOrbFrame(state: OrbPresenceState): OrbFrame {
  const haloByState: Readonly<
    Record<OrbPresenceState, { readonly r: number; readonly op: number }>
  > = {
    idle: { r: 62, op: 0.16 },
    listening: { r: 68, op: 0.34 },
    thinking: { r: 65, op: 0.28 },
    speaking: { r: 67, op: 0.3 },
  };
  const halo = haloByState[state];
  const baseR = state === "listening" ? 51 : 49;

  return {
    wave1: buildClosedWavePath(baseR, 3, 5.5, 0.4, 2, 3.5, 1.0, 0.1),
    wave2: buildClosedWavePath(baseR - 2, 3, 5.0, 2.5, 2, 4.0, 0.3, -0.2),
    wave3: buildClosedWavePath(baseR - 4.5, 2, 5.5, 4.1, 3, 2.8, 1.9, 0.35),
    haloR: halo.r,
    haloOpacity: halo.op,
    coreR: state === "listening" ? 25 : 24,
    nextPhase: 0,
    nextSmoothLevel: 0,
  };
}

/**
 * Computes one animation frame for the harmonic wave-ribbon orb.
 * In `listening` state, motion is driven by the real microphone level (0..1).
 */
export function computeOrbFrame(
  state: OrbPresenceState,
  sec: number,
  dt: number,
  phase: number,
  smoothLevel: number,
  rawLevel: number,
): OrbFrame {
  const clampedLevel = Math.max(0, Math.min(1, rawLevel));
  const targetLevel = state === "listening" ? clampedLevel : 0;
  const nextSmoothLevel = smoothLevel + (targetLevel - smoothLevel) * 0.28;

  let speed: number;
  let baseR: number;
  let amp1: number;
  let amp2: number;
  let haloR: number;
  let haloOpacity: number;
  let coreR: number;

  if (state === "idle") {
    speed = 0.55;
    baseR = 47 + Math.sin(sec * 1.3) * 2.2;
    amp1 = 5.0;
    amp2 = 3.0;
    haloR = 62 + Math.sin(sec * 1.3) * 3;
    haloOpacity = 0.14;
    coreR = 23 + Math.sin(sec * 1.3) * 1.2;
  } else if (state === "listening") {
    speed = 0.9 + nextSmoothLevel * 3.1;
    baseR = 48 + nextSmoothLevel * 12;
    amp1 = 5.5 + nextSmoothLevel * 9.5;
    amp2 = 3.5 + nextSmoothLevel * 6.0;
    haloR = 66 + nextSmoothLevel * 16;
    haloOpacity = 0.2 + nextSmoothLevel * 0.45;
    coreR = 24 + nextSmoothLevel * 5.5;
  } else if (state === "thinking") {
    speed = 1.5;
    baseR = 47;
    amp1 = 9.5;
    amp2 = 2.0;
    haloR = 65;
    haloOpacity = 0.28;
    coreR = 22 + Math.sin(sec * 2.8) * 1.5;
  } else {
    // speaking: rhythmic acoustic cadence
    const beat = Math.max(0, Math.sin(sec * 5.6) * 0.58 + Math.sin(sec * 2.4) * 0.42);
    speed = 1.35 + beat * 1.4;
    baseR = 49 + beat * 8.5;
    amp1 = 6.5 + beat * 7.5;
    amp2 = 4.2 + beat * 4.5;
    const rippleOffset = (sec * 28) % 22;
    haloR = 64 + rippleOffset;
    haloOpacity = Math.max(0, 0.45 - rippleOffset * 0.02);
    coreR = 24 + beat * 4.0;
  }

  const nextPhase = phase + dt * speed;

  if (state === "thinking") {
    return {
      wave1: buildClosedWavePath(
        baseR,
        2,
        amp1,
        nextPhase,
        4,
        amp2,
        nextPhase * 0.5,
        nextPhase * 0.35,
      ),
      wave2: buildClosedWavePath(
        baseR,
        2,
        amp1,
        nextPhase + 2.09,
        4,
        amp2,
        nextPhase * 0.5,
        -nextPhase * 0.35,
      ),
      wave3: buildClosedWavePath(
        baseR - 2,
        2,
        amp1 * 0.85,
        nextPhase + 4.18,
        3,
        amp2,
        nextPhase * 0.5,
        nextPhase * 0.2,
      ),
      haloR,
      haloOpacity,
      coreR,
      nextPhase,
      nextSmoothLevel,
    };
  }

  return {
    wave1: buildClosedWavePath(
      baseR,
      3,
      amp1,
      nextPhase,
      2,
      amp2,
      nextPhase * 0.7,
      nextPhase * 0.14,
    ),
    wave2: buildClosedWavePath(
      baseR - 1.5,
      3,
      amp1 * 0.9,
      -nextPhase * 1.15 + 1.8,
      2,
      amp2 * 1.1,
      nextPhase * 0.6,
      -nextPhase * 0.12,
    ),
    wave3: buildClosedWavePath(
      baseR - 3,
      4,
      amp1 * 0.65,
      nextPhase * 0.85 + 3.4,
      3,
      amp2 * 0.9,
      -nextPhase * 0.8,
      nextPhase * 0.1,
    ),
    haloR,
    haloOpacity,
    coreR,
    nextPhase,
    nextSmoothLevel,
  };
}
