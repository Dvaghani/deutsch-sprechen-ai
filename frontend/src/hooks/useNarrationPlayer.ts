import { useCallback, useEffect, useRef, useState } from "react";

import type { ApiClient } from "../api/client";
import type { Narration, NarrationCue, NarrationStep, QuickCheck } from "../domain/schemas";

export type NarrationStage = "no_narration" | "step" | "check" | "done";

export interface NarrationPlayerState {
  readonly stage: NarrationStage;
  readonly stepIndex: number;
  readonly checkIndex: number;
  readonly isPlaying: boolean;
  readonly audioUnavailable: boolean;
  readonly currentStep: NarrationStep | null;
  readonly currentCheck: QuickCheck | null;
  readonly activeCue: NarrationCue | null;
  readonly totalSteps: number;
  readonly totalChecks: number;
  readonly play: () => void;
  readonly pause: () => void;
  readonly togglePlayPause: () => void;
  readonly replayCurrent: () => void;
  readonly nextStep: () => void;
  readonly previousStep: () => void;
  readonly jumpToChecks: () => void;
  readonly advanceCheck: () => void;
  readonly stopPlayback: () => void;
}

export interface UseNarrationPlayerOptions {
  readonly lessonId: string;
  readonly slideIndex: number;
  readonly narration: Narration | null;
  readonly skipNarration: boolean;
  readonly apiClient: ApiClient;
}

interface ActiveAudioHandle {
  readonly audio: HTMLAudioElement;
  readonly url: string;
  readonly cleanup: () => void;
}

/**
 * Per-slide narration playback hook.
 * Callers mount this inside a component keyed by `${lessonId}-${slideIndex}` so slide changes
 * cleanly dispose active audio and reset local state without cascading effects.
 */
export function useNarrationPlayer({
  lessonId,
  slideIndex,
  narration,
  skipNarration,
  apiClient,
}: UseNarrationPlayerOptions): NarrationPlayerState {
  const [stage, setStage] = useState<NarrationStage>(narration !== null ? "step" : "no_narration");
  const [stepIndex, setStepIndex] = useState(0);
  const [checkIndex, setCheckIndex] = useState(0);
  const [isPlaying, setIsPlaying] = useState(false);
  const [audioUnavailable, setAudioUnavailable] = useState(false);

  const audioHandleRef = useRef<ActiveAudioHandle | null>(null);
  const skipNarrationRef = useRef(skipNarration);

  const disposeAudio = useCallback(() => {
    const handle = audioHandleRef.current;
    if (handle !== null) {
      handle.cleanup();
      handle.audio.pause();
      audioHandleRef.current = null;
    }
  }, []);

  const stopPlayback = useCallback(() => {
    disposeAudio();
    setIsPlaying(false);
  }, [disposeAudio]);

  useEffect(() => {
    skipNarrationRef.current = skipNarration;
    if (skipNarration) {
      disposeAudio();
    }
  }, [skipNarration, disposeAudio]);

  // Clean up audio on unmount.
  useEffect(() => disposeAudio, [disposeAudio]);

  const playUrl = useCallback(
    (url: string, onEnded: () => void) => {
      disposeAudio();
      if (skipNarrationRef.current) {
        setIsPlaying(false);
        return;
      }

      setAudioUnavailable(false);

      let audio: HTMLAudioElement;
      try {
        audio = new Audio(url);
      } catch {
        setAudioUnavailable(true);
        setIsPlaying(false);
        return;
      }

      let disposed = false;

      const handleEnded = () => {
        if (disposed) {
          return;
        }
        cleanup();
        audioHandleRef.current = null;
        setIsPlaying(false);
        onEnded();
      };

      const handleError = () => {
        if (disposed) {
          return;
        }
        cleanup();
        audioHandleRef.current = null;
        setIsPlaying(false);
        setAudioUnavailable(true);
      };

      const cleanup = () => {
        disposed = true;
        audio.removeEventListener("ended", handleEnded);
        audio.removeEventListener("error", handleError);
      };

      audio.addEventListener("ended", handleEnded);
      audio.addEventListener("error", handleError);
      audioHandleRef.current = { audio, url, cleanup };
      setIsPlaying(true);

      try {
        const playResult: unknown = audio.play();
        if (
          playResult !== null &&
          typeof playResult === "object" &&
          "catch" in playResult &&
          typeof playResult.catch === "function"
        ) {
          (playResult as Promise<void>).catch(() => {
            if (!disposed) {
              cleanup();
              audioHandleRef.current = null;
              setIsPlaying(false);
              setAudioUnavailable(true);
            }
          });
        }
      } catch {
        cleanup();
        audioHandleRef.current = null;
        setIsPlaying(false);
        setAudioUnavailable(true);
      }
    },
    [disposeAudio],
  );

  const playCheckAudio = useCallback(
    (index: number) => {
      if (narration === null || skipNarrationRef.current) {
        return;
      }
      const url = apiClient.narrationCheckAudioUrl(lessonId, slideIndex, index);
      // Stay paused at the quick check after the question audio finishes.
      playUrl(url, () => {
        setIsPlaying(false);
      });
    },
    [apiClient, lessonId, narration, playUrl, slideIndex],
  );

  const playStepAudio = useCallback(
    (startIndex: number) => {
      if (narration === null || skipNarrationRef.current) {
        return;
      }
      const runStep = (index: number) => {
        const url = apiClient.narrationStepAudioUrl(lessonId, slideIndex, index);
        playUrl(url, () => {
          if (index + 1 < narration.steps.length) {
            const nextIdx = index + 1;
            setStepIndex(nextIdx);
            runStep(nextIdx);
          } else {
            setStage("check");
            setCheckIndex(0);
            playCheckAudio(0);
          }
        });
      };
      runStep(startIndex);
    },
    [apiClient, lessonId, narration, playCheckAudio, playUrl, slideIndex],
  );

  const play = useCallback(() => {
    if (narration === null || skipNarrationRef.current) {
      return;
    }
    if (stage === "done") {
      setStage("step");
      setStepIndex(0);
      playStepAudio(0);
      return;
    }
    if (stage === "step") {
      const activeHandle = audioHandleRef.current;
      const expectedUrl = apiClient.narrationStepAudioUrl(lessonId, slideIndex, stepIndex);
      if (activeHandle?.url === expectedUrl && activeHandle.audio.paused) {
        setIsPlaying(true);
        const resumeResult: unknown = activeHandle.audio.play();
        if (
          resumeResult !== null &&
          typeof resumeResult === "object" &&
          "catch" in resumeResult &&
          typeof resumeResult.catch === "function"
        ) {
          (resumeResult as Promise<void>).catch(() => {
            stopPlayback();
            setAudioUnavailable(true);
          });
        }
        return;
      }
      playStepAudio(stepIndex);
    } else if (stage === "check") {
      playCheckAudio(checkIndex);
    }
  }, [
    apiClient,
    checkIndex,
    lessonId,
    narration,
    playCheckAudio,
    playStepAudio,
    slideIndex,
    stage,
    stepIndex,
    stopPlayback,
  ]);

  const pause = useCallback(() => {
    const activeHandle = audioHandleRef.current;
    if (activeHandle !== null) {
      activeHandle.audio.pause();
    }
    setIsPlaying(false);
  }, []);

  const togglePlayPause = useCallback(() => {
    if (isPlaying) {
      pause();
    } else {
      play();
    }
  }, [isPlaying, pause, play]);

  const replayCurrent = useCallback(() => {
    if (narration === null) {
      return;
    }
    if (stage === "step") {
      playStepAudio(stepIndex);
    } else if (stage === "check") {
      playCheckAudio(checkIndex);
    } else if (stage === "done") {
      setStage("step");
      setStepIndex(0);
      playStepAudio(0);
    }
  }, [checkIndex, narration, playCheckAudio, playStepAudio, stage, stepIndex]);

  const nextStep = useCallback(() => {
    if (narration === null) {
      return;
    }
    const wasPlaying = isPlaying;
    stopPlayback();
    setAudioUnavailable(false);

    if (stage === "step") {
      if (stepIndex + 1 < narration.steps.length) {
        const nextIdx = stepIndex + 1;
        setStepIndex(nextIdx);
        if (wasPlaying && !skipNarrationRef.current) {
          playStepAudio(nextIdx);
        }
      } else {
        setStage("check");
        setCheckIndex(0);
        if (!skipNarrationRef.current && wasPlaying) {
          playCheckAudio(0);
        }
      }
    }
  }, [isPlaying, narration, playCheckAudio, playStepAudio, stage, stepIndex, stopPlayback]);

  const previousStep = useCallback(() => {
    if (narration === null) {
      return;
    }
    stopPlayback();
    setAudioUnavailable(false);

    if (stage === "check" || stage === "done") {
      setStage("step");
      setStepIndex(narration.steps.length - 1);
    } else if (stage === "step" && stepIndex > 0) {
      setStepIndex(stepIndex - 1);
    }
  }, [narration, stage, stepIndex, stopPlayback]);

  const jumpToChecks = useCallback(() => {
    if (narration === null) {
      return;
    }
    stopPlayback();
    setAudioUnavailable(false);
    setStage("check");
    setCheckIndex(0);
  }, [narration, stopPlayback]);

  const advanceCheck = useCallback(() => {
    if (narration === null) {
      return;
    }
    stopPlayback();
    setAudioUnavailable(false);

    if (checkIndex + 1 < narration.checks.length) {
      const nextIdx = checkIndex + 1;
      setCheckIndex(nextIdx);
      if (!skipNarrationRef.current) {
        playCheckAudio(nextIdx);
      }
    } else {
      setStage("done");
    }
  }, [checkIndex, narration, playCheckAudio, stopPlayback]);

  const currentStep =
    narration !== null && stage === "step" ? (narration.steps[stepIndex] ?? null) : null;
  const currentCheck =
    narration !== null && stage === "check" ? (narration.checks[checkIndex] ?? null) : null;
  const activeCue = currentStep?.cue ?? null;
  const effectiveIsPlaying = skipNarration ? false : isPlaying;

  return {
    stage,
    stepIndex,
    checkIndex,
    isPlaying: effectiveIsPlaying,
    audioUnavailable: skipNarration ? false : audioUnavailable,
    currentStep,
    currentCheck,
    activeCue,
    totalSteps: narration?.steps.length ?? 0,
    totalChecks: narration?.checks.length ?? 0,
    play,
    pause,
    togglePlayPause,
    replayCurrent,
    nextStep,
    previousStep,
    jumpToChecks,
    advanceCheck,
    stopPlayback,
  };
}
