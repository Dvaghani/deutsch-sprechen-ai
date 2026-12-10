import { useEffect, useId, useRef } from "react";

import {
  buildStaticOrbFrame,
  computeOrbFrame,
  type OrbFrame,
  type OrbPresenceState,
} from "../domain/orbWave";

export type PresenceState = OrbPresenceState;

export interface TutorPresenceProps {
  readonly state: PresenceState;
  /** Microphone level 0..1 while listening; drives how much the orb swells. */
  readonly level: number;
  readonly statusText: string;
  readonly actionLabel: string;
  readonly disabled?: boolean;
  readonly compact?: boolean;
  readonly onActivate: () => void;
}

/** Cap animation updates to ~30 fps so the orb stays smooth on weak CPUs with no GPU. */
const MIN_FRAME_INTERVAL_MS = 33;
const MAX_FRAME_DT_SECONDS = 0.06;

function queryPrefersReducedMotion(): MediaQueryList | null {
  if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
    return null;
  }
  return window.matchMedia("(prefers-reduced-motion: reduce)");
}

/**
 * The tutor's visible presence: sample B's sculptural SVG harmonic wave-ribbon orb.
 * Idle breathes gently, listening reacts directly to the real microphone level (0..1),
 * thinking weaves symmetrical orbital ribbons, and speaking ripples with an acoustic cadence.
 * The orb is also the main button (talk, finish talking, or interrupt).
 */
export function TutorPresence({
  state,
  level,
  statusText,
  actionLabel,
  disabled = false,
  compact = false,
  onActivate,
}: TutorPresenceProps) {
  const uid = useId().replace(/:/g, "");
  const coreGlowId = `${uid}-coreGlow`;
  const ribbon1Id = `${uid}-ribbon1`;
  const ribbon2Id = `${uid}-ribbon2`;
  const ribbon3Id = `${uid}-ribbon3`;
  const fillSoft1Id = `${uid}-fillSoft1`;
  const fillSoft2Id = `${uid}-fillSoft2`;
  const fillSoft3Id = `${uid}-fillSoft3`;

  const wave1Ref = useRef<SVGPathElement | null>(null);
  const wave2Ref = useRef<SVGPathElement | null>(null);
  const wave3Ref = useRef<SVGPathElement | null>(null);
  const haloRef = useRef<SVGCircleElement | null>(null);
  const coreRef = useRef<SVGCircleElement | null>(null);

  const clampedLevel = Math.max(0, Math.min(1, level));
  const stateRef = useRef<PresenceState>(state);
  const levelRef = useRef<number>(clampedLevel);

  useEffect(() => {
    stateRef.current = state;
  }, [state]);

  useEffect(() => {
    levelRef.current = clampedLevel;
  }, [clampedLevel]);

  const applyFrameToDom = (frame: OrbFrame): void => {
    wave1Ref.current?.setAttribute("d", frame.wave1);
    wave2Ref.current?.setAttribute("d", frame.wave2);
    wave3Ref.current?.setAttribute("d", frame.wave3);
    haloRef.current?.setAttribute("r", frame.haloR.toFixed(1));
    haloRef.current?.setAttribute("opacity", frame.haloOpacity.toFixed(3));
    coreRef.current?.setAttribute("r", frame.coreR.toFixed(1));
  };

  // Update the static orb snapshot when state changes under reduced motion.
  useEffect(() => {
    const mediaQuery = queryPrefersReducedMotion();
    if (mediaQuery?.matches === true) {
      applyFrameToDom(buildStaticOrbFrame(state));
    }
  }, [state]);

  useEffect(() => {
    let active = true;
    let rafId: number | null = null;
    let phase = 0;
    let smoothLevel = 0;
    let lastFrame = 0;

    const mediaQuery = queryPrefersReducedMotion();
    let reduceMotion = mediaQuery?.matches === true;

    const stopLoop = () => {
      if (rafId !== null) {
        window.cancelAnimationFrame(rafId);
        rafId = null;
      }
    };

    const tick = (now: number) => {
      rafId = null;
      if (!active || document.hidden || reduceMotion) {
        return;
      }

      if (lastFrame === 0 || now - lastFrame >= MIN_FRAME_INTERVAL_MS) {
        const dt =
          lastFrame === 0 ? 0.033 : Math.min(MAX_FRAME_DT_SECONDS, (now - lastFrame) / 1000);
        lastFrame = now;
        const frame = computeOrbFrame(
          stateRef.current,
          now * 0.001,
          dt,
          phase,
          smoothLevel,
          levelRef.current,
        );
        phase = frame.nextPhase;
        smoothLevel = frame.nextSmoothLevel;
        applyFrameToDom(frame);
      }

      rafId = window.requestAnimationFrame(tick);
    };

    const startLoop = () => {
      if (!active || document.hidden || reduceMotion || rafId !== null) {
        return;
      }
      lastFrame = 0;
      rafId = window.requestAnimationFrame(tick);
    };

    const handleVisibilityChange = () => {
      if (document.hidden) {
        stopLoop();
      } else {
        startLoop();
      }
    };

    const handleMotionChange = (event: MediaQueryListEvent) => {
      reduceMotion = event.matches;
      if (reduceMotion) {
        stopLoop();
        applyFrameToDom(buildStaticOrbFrame(stateRef.current));
      } else {
        startLoop();
      }
    };

    document.addEventListener("visibilitychange", handleVisibilityChange);
    mediaQuery?.addEventListener("change", handleMotionChange);

    if (reduceMotion) {
      applyFrameToDom(buildStaticOrbFrame(stateRef.current));
    } else {
      startLoop();
    }

    return () => {
      active = false;
      stopLoop();
      document.removeEventListener("visibilitychange", handleVisibilityChange);
      mediaQuery?.removeEventListener("change", handleMotionChange);
    };
  }, []);

  const initialFrame = buildStaticOrbFrame(state);

  return (
    <div
      className={`presence presence--${state}${compact ? " presence--compact" : ""}`}
      data-testid="tutor-presence"
      data-state={state}
    >
      <button
        type="button"
        className="presence__orb"
        aria-label={actionLabel}
        title={actionLabel}
        disabled={disabled}
        onClick={onActivate}
      >
        <svg className="presence__svg" viewBox="0 0 180 180" aria-hidden="true">
          <defs>
            <radialGradient id={coreGlowId} cx="42%" cy="36%" r="62%">
              <stop offset="0%" stopColor="var(--live-orb-core-0, #ffffff)" stopOpacity="0.96" />
              <stop offset="52%" stopColor="var(--live-orb-core-1, #e3f0ff)" stopOpacity="0.88" />
              <stop offset="100%" stopColor="var(--live-orb-core-2, #c9dcff)" stopOpacity="0.35" />
            </radialGradient>
            <linearGradient id={ribbon1Id} x1="0%" y1="0%" x2="100%" y2="100%">
              <stop offset="0%" stopColor="#0ea5e9" stopOpacity="0.82" />
              <stop offset="100%" stopColor="#6366f1" stopOpacity="0.72" />
            </linearGradient>
            <linearGradient id={ribbon2Id} x1="100%" y1="0%" x2="0%" y2="100%">
              <stop offset="0%" stopColor="#14b8a6" stopOpacity="0.75" />
              <stop offset="100%" stopColor="#38bdf8" stopOpacity="0.68" />
            </linearGradient>
            <linearGradient id={ribbon3Id} x1="0%" y1="100%" x2="100%" y2="0%">
              <stop offset="0%" stopColor="#a78bfa" stopOpacity="0.72" />
              <stop offset="100%" stopColor="#f472b6" stopOpacity="0.66" />
            </linearGradient>
            <radialGradient id={fillSoft1Id} cx="50%" cy="50%" r="50%">
              <stop offset="0%" stopColor="#38bdf8" stopOpacity="0.22" />
              <stop offset="100%" stopColor="#6366f1" stopOpacity="0.06" />
            </radialGradient>
            <radialGradient id={fillSoft2Id} cx="50%" cy="50%" r="50%">
              <stop offset="0%" stopColor="#c084fc" stopOpacity="0.18" />
              <stop offset="100%" stopColor="#f472b6" stopOpacity="0.05" />
            </radialGradient>
            <radialGradient id={fillSoft3Id} cx="50%" cy="50%" r="50%">
              <stop offset="0%" stopColor="#2dd4bf" stopOpacity="0.18" />
              <stop offset="100%" stopColor="#38bdf8" stopOpacity="0.04" />
            </radialGradient>
          </defs>

          <circle
            ref={haloRef}
            cx="90"
            cy="90"
            r={initialFrame.haloR.toFixed(1)}
            fill="none"
            stroke={`url(#${ribbon1Id})`}
            strokeWidth="1.2"
            opacity={initialFrame.haloOpacity.toFixed(3)}
          />
          <path
            ref={wave1Ref}
            d={initialFrame.wave1}
            fill={`url(#${fillSoft1Id})`}
            stroke={`url(#${ribbon1Id})`}
            strokeWidth="2.5"
          />
          <path
            ref={wave2Ref}
            d={initialFrame.wave2}
            fill={`url(#${fillSoft2Id})`}
            stroke={`url(#${ribbon3Id})`}
            strokeWidth="2.2"
          />
          <path
            ref={wave3Ref}
            d={initialFrame.wave3}
            fill={`url(#${fillSoft3Id})`}
            stroke={`url(#${ribbon2Id})`}
            strokeWidth="2.0"
          />
          <circle
            ref={coreRef}
            cx="90"
            cy="90"
            r={initialFrame.coreR.toFixed(1)}
            fill={`url(#${coreGlowId})`}
          />
          <circle cx="83" cy="82" r="7" fill="#ffffff" opacity="0.75" />
        </svg>
      </button>
      <p className="presence__status" role="status" aria-live="polite">
        {statusText}
      </p>
    </div>
  );
}
