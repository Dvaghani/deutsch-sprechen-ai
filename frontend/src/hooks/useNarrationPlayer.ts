import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";

import type { ApiClient } from "../api/client";
import {
  AudioController,
  type AudioControllerSnapshot,
  type AudioPlayRequest,
} from "../audio/audioController";
import { useAudioPlayback } from "../contexts/audioPlayback";
import type { Narration, NarrationCue, NarrationStep, QuickCheck } from "../domain/schemas";

const EMPTY_SNAPSHOT: AudioControllerSnapshot = {
  activeId: null,
  loadingId: null,
  isAnyActive: false,
  usageVersion: 0,
};

export type NarrationStage = "no_narration" | "step" | "say_it" | "check" | "done";

export interface NarrationPlayerState {
  readonly stage: NarrationStage;
  readonly stepIndex: number;
  readonly checkIndex: number;
  readonly isPlaying: boolean;
  readonly isLoadingAudio: boolean;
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
  readonly jumpToStep: (index: number, autoPlay?: boolean) => void;
  readonly jumpToSayIt: () => void;
  readonly jumpToCheck: (index: number, autoPlay?: boolean) => void;
  readonly jumpToChecks: () => void;
  readonly completeSayIt: (autoPlay?: boolean) => void;
  readonly advanceCheck: () => void;
  readonly stopPlayback: () => void;
}

export interface UseNarrationPlayerOptions {
  readonly lessonId: string;
  readonly slideIndex: number;
  readonly narration: Narration | null;
  readonly hasSayIt?: boolean;
  readonly skipNarration: boolean;
  readonly apiClient: ApiClient;
}

function narrationPrefix(lessonId: string, slideIndex: number): string {
  return `narration:${lessonId}:${String(slideIndex)}:`;
}

/**
 * Per-slide narration playback hook backed exclusively by the single global AudioController.
 *
 * Never instantiates HTMLAudioElement directly. Every play/pause/step/unmount goes through the
 * global controller so stale fetches or previous steps can never keep playing.
 */
export function useNarrationPlayer({
  lessonId,
  slideIndex,
  narration,
  hasSayIt = false,
  skipNarration,
  apiClient,
}: UseNarrationPlayerOptions): NarrationPlayerState {
  const audioContext = useAudioPlayback();

  // Standalone fallback controller when rendered outside AudioPlaybackProvider (e.g. isolated tests).
  const [fallbackController] = useState<AudioController | null>(() =>
    audioContext.hasProvider ? null : new AudioController(),
  );

  const fallbackSnapshot = useSyncExternalStore(
    useCallback(
      (listener: () => void) =>
        fallbackController !== null ? fallbackController.subscribe(listener) : () => undefined,
      [fallbackController],
    ),
    useCallback(
      () => (fallbackController !== null ? fallbackController.getSnapshot() : EMPTY_SNAPSHOT),
      [fallbackController],
    ),
  );

  const {
    hasProvider,
    activeId: contextActiveId,
    loadingId: contextLoadingId,
    playClip: contextPlayClip,
    stopAll: contextStopAll,
  } = audioContext;

  const isPlayingRef = useRef(false);

  const playClip = useCallback(
    (request: AudioPlayRequest) => {
      if (hasProvider) {
        return contextPlayClip(request);
      }
      return fallbackController !== null
        ? fallbackController.play(request)
        : Promise.resolve("aborted" as const);
    },
    [hasProvider, contextPlayClip, fallbackController],
  );

  const stopGlobalAudio = useCallback(() => {
    isPlayingRef.current = false;
    if (hasProvider) {
      contextStopAll();
    } else {
      fallbackController?.stop();
    }
  }, [hasProvider, contextStopAll, fallbackController]);

  const activeId = hasProvider ? contextActiveId : fallbackSnapshot.activeId;
  const loadingId = hasProvider ? contextLoadingId : fallbackSnapshot.loadingId;

  const prefix = narrationPrefix(lessonId, slideIndex);
  const isPlaying =
    !skipNarration &&
    (Boolean(activeId?.startsWith(prefix)) || Boolean(loadingId?.startsWith(prefix)));
  const isLoadingAudio = !skipNarration && Boolean(loadingId?.startsWith(prefix));

  const [stage, setStageState] = useState<NarrationStage>(
    narration !== null ? "step" : "no_narration",
  );
  const [stepIndex, setStepIndexState] = useState(0);
  const [checkIndex, setCheckIndexState] = useState(0);
  const [audioUnavailable, setAudioUnavailable] = useState(false);

  // Synchronous refs eliminate stale-closure races on rapid next/prev/jump calls.
  const stageRef = useRef<NarrationStage>(stage);
  const stepIndexRef = useRef(stepIndex);
  const checkIndexRef = useRef(checkIndex);
  const resumeStepAfterSayItRef = useRef<number>(narration?.steps.length ?? 0);
  const skipNarrationRef = useRef(skipNarration);
  const hasSayItRef = useRef(hasSayIt);

  useEffect(() => {
    skipNarrationRef.current = skipNarration;
  }, [skipNarration]);

  useEffect(() => {
    hasSayItRef.current = hasSayIt;
  }, [hasSayIt]);

  useEffect(() => {
    isPlayingRef.current = isPlaying;
  }, [isPlaying]);

  const setStage = useCallback((next: NarrationStage) => {
    stageRef.current = next;
    setStageState(next);
  }, []);

  const setStepIndex = useCallback((next: number) => {
    stepIndexRef.current = next;
    setStepIndexState(next);
  }, []);

  const setCheckIndex = useCallback((next: number) => {
    checkIndexRef.current = next;
    setCheckIndexState(next);
  }, []);

  const stopPlayback = useCallback(() => {
    stopGlobalAudio();
  }, [stopGlobalAudio]);

  useEffect(() => {
    if (skipNarration) {
      stopGlobalAudio();
    }
  }, [skipNarration, stopGlobalAudio]);

  // Reset slide-local narration state and stop audio whenever the slide or lesson changes.
  const slideKey = `${lessonId}:${String(slideIndex)}:${narration !== null ? "1" : "0"}`;
  const lastSlideKeyRef = useRef(slideKey);
  useEffect(() => {
    if (lastSlideKeyRef.current !== slideKey) {
      lastSlideKeyRef.current = slideKey;
      stopGlobalAudio();
      const nextStage: NarrationStage = narration !== null ? "step" : "no_narration";
      setStage(nextStage);
      setStepIndex(0);
      setCheckIndex(0);
      setAudioUnavailable(false);
      resumeStepAfterSayItRef.current = narration?.steps.length ?? 0;
    }
  }, [narration, setCheckIndex, setStage, setStepIndex, slideKey, stopGlobalAudio]);

  // Stop all audio on slide change or unmount.
  useEffect(() => {
    return () => {
      stopGlobalAudio();
    };
  }, [lessonId, slideIndex, stopGlobalAudio]);

  // Dispose standalone fallback controller on unmount.
  useEffect(() => {
    return () => {
      fallbackController?.dispose();
    };
  }, [fallbackController]);

  const hasSayItCueInSteps = Boolean(
    narration?.steps.some((step) => step.cue?.target === "say_it"),
  );

  const playUrl = useCallback(
    (clipId: string, url: string, onEnded?: () => void) => {
      if (skipNarrationRef.current) {
        stopGlobalAudio();
        return;
      }
      isPlayingRef.current = true;
      setAudioUnavailable(false);
      void playClip({
        id: clipId,
        cacheKey: `narration:${url}`,
        fetcher: (signal) => apiClient.fetchAudioUrl(url, signal),
        fallbackDirectUrl: url,
        onEnded,
        onError: () => {
          isPlayingRef.current = false;
          setAudioUnavailable(true);
        },
      });
    },
    [apiClient, playClip, stopGlobalAudio],
  );

  const playCheckAudio = useCallback(
    (index: number) => {
      if (narration === null || skipNarrationRef.current) {
        return;
      }
      const url = apiClient.narrationCheckAudioUrl(lessonId, slideIndex, index);
      playUrl(`${prefix}check:${String(index)}`, url);
    },
    [apiClient, lessonId, narration, playUrl, prefix, slideIndex],
  );

  const playStepAudio = useCallback(
    (startIndex: number) => {
      if (narration === null || skipNarrationRef.current) {
        return;
      }
      const runStep = (index: number) => {
        const step = narration.steps[index];
        if (step === undefined) {
          return;
        }
        const url = apiClient.narrationStepAudioUrl(lessonId, slideIndex, index);
        playUrl(`${prefix}step:${String(index)}`, url, () => {
          // If this step cues say_it, PAUSE narration for the learner's "Your turn" card.
          if (hasSayItRef.current && step.cue?.target === "say_it") {
            resumeStepAfterSayItRef.current = index + 1;
            setStage("say_it");
            return;
          }
          if (index + 1 < narration.steps.length) {
            const nextIdx = index + 1;
            setStepIndex(nextIdx);
            runStep(nextIdx);
          } else if (hasSayItRef.current && !hasSayItCueInSteps) {
            // Slide has a say_it line without an explicit say_it cue: pause for it after narration.
            resumeStepAfterSayItRef.current = narration.steps.length;
            setStage("say_it");
          } else if (narration.checks.length > 0) {
            setStage("check");
            setCheckIndex(0);
            playCheckAudio(0);
          } else {
            setStage("done");
          }
        });
      };
      runStep(startIndex);
    },
    [
      apiClient,
      hasSayItCueInSteps,
      lessonId,
      narration,
      playCheckAudio,
      playUrl,
      prefix,
      setCheckIndex,
      setStage,
      setStepIndex,
      slideIndex,
    ],
  );

  const play = useCallback(() => {
    if (narration === null || skipNarrationRef.current) {
      return;
    }
    const currentStage = stageRef.current;
    if (currentStage === "done") {
      setStage("step");
      setStepIndex(0);
      playStepAudio(0);
      return;
    }
    if (currentStage === "step") {
      playStepAudio(stepIndexRef.current);
    } else if (currentStage === "check") {
      playCheckAudio(checkIndexRef.current);
    } else if (currentStage === "say_it") {
      // In say_it stage, pressing Play resumes from the next step/check.
      const resumeIdx = resumeStepAfterSayItRef.current;
      if (resumeIdx < narration.steps.length) {
        setStage("step");
        setStepIndex(resumeIdx);
        playStepAudio(resumeIdx);
      } else if (narration.checks.length > 0) {
        setStage("check");
        setCheckIndex(0);
        playCheckAudio(0);
      } else {
        setStage("done");
      }
    }
  }, [narration, playCheckAudio, playStepAudio, setCheckIndex, setStage, setStepIndex]);

  const pause = useCallback(() => {
    stopGlobalAudio();
  }, [stopGlobalAudio]);

  const togglePlayPause = useCallback(() => {
    if (isPlayingRef.current) {
      pause();
    } else {
      play();
    }
  }, [pause, play]);

  const replayCurrent = useCallback(() => {
    if (narration === null) {
      return;
    }
    const currentStage = stageRef.current;
    if (currentStage === "step") {
      playStepAudio(stepIndexRef.current);
    } else if (currentStage === "check") {
      playCheckAudio(checkIndexRef.current);
    } else if (currentStage === "done") {
      setStage("step");
      setStepIndex(0);
      playStepAudio(0);
    }
  }, [narration, playCheckAudio, playStepAudio, setStage, setStepIndex]);

  const jumpToStep = useCallback(
    (index: number, autoPlay = true) => {
      if (narration === null) {
        return;
      }
      const clamped = Math.min(Math.max(0, index), narration.steps.length - 1);
      stopGlobalAudio();
      setAudioUnavailable(false);
      setStage("step");
      setStepIndex(clamped);
      if (autoPlay && !skipNarrationRef.current) {
        playStepAudio(clamped);
      }
    },
    [narration, playStepAudio, setStage, setStepIndex, stopGlobalAudio],
  );

  const jumpToSayIt = useCallback(() => {
    stopGlobalAudio();
    setAudioUnavailable(false);
    if (narration !== null) {
      const cueIdx = narration.steps.findIndex((s) => s.cue?.target === "say_it");
      resumeStepAfterSayItRef.current = cueIdx >= 0 ? cueIdx + 1 : narration.steps.length;
    }
    setStage("say_it");
  }, [narration, setStage, stopGlobalAudio]);

  const jumpToCheck = useCallback(
    (index: number, autoPlay = false) => {
      if (narration === null || narration.checks.length === 0) {
        return;
      }
      const clamped = Math.min(Math.max(0, index), narration.checks.length - 1);
      stopGlobalAudio();
      setAudioUnavailable(false);
      setStage("check");
      setCheckIndex(clamped);
      if (autoPlay && !skipNarrationRef.current) {
        playCheckAudio(clamped);
      }
    },
    [narration, playCheckAudio, setCheckIndex, setStage, stopGlobalAudio],
  );

  const nextStep = useCallback(() => {
    if (narration === null) {
      return;
    }
    const wasPlaying = isPlayingRef.current;
    stopGlobalAudio();
    setAudioUnavailable(false);

    if (stageRef.current === "step") {
      const currentIdx = stepIndexRef.current;
      const currentStepObj = narration.steps[currentIdx];
      if (hasSayItRef.current && currentStepObj?.cue?.target === "say_it") {
        resumeStepAfterSayItRef.current = currentIdx + 1;
        setStage("say_it");
        return;
      }
      if (currentIdx + 1 < narration.steps.length) {
        const nextIdx = currentIdx + 1;
        setStepIndex(nextIdx);
        if (wasPlaying && !skipNarrationRef.current) {
          playStepAudio(nextIdx);
        }
      } else if (hasSayItRef.current && !hasSayItCueInSteps) {
        resumeStepAfterSayItRef.current = narration.steps.length;
        setStage("say_it");
      } else if (narration.checks.length > 0) {
        setStage("check");
        setCheckIndex(0);
        if (wasPlaying && !skipNarrationRef.current) {
          playCheckAudio(0);
        }
      } else {
        setStage("done");
      }
    } else if (stageRef.current === "say_it") {
      const resumeIdx = resumeStepAfterSayItRef.current;
      if (resumeIdx < narration.steps.length) {
        setStage("step");
        setStepIndex(resumeIdx);
        if (wasPlaying && !skipNarrationRef.current) {
          playStepAudio(resumeIdx);
        }
      } else if (narration.checks.length > 0) {
        setStage("check");
        setCheckIndex(0);
        if (wasPlaying && !skipNarrationRef.current) {
          playCheckAudio(0);
        }
      } else {
        setStage("done");
      }
    }
  }, [
    hasSayItCueInSteps,
    narration,
    playCheckAudio,
    playStepAudio,
    setCheckIndex,
    setStage,
    setStepIndex,
    stopGlobalAudio,
  ]);

  const previousStep = useCallback(() => {
    if (narration === null) {
      return;
    }
    const wasPlaying = isPlayingRef.current;
    stopGlobalAudio();
    setAudioUnavailable(false);

    if (stageRef.current === "check" || stageRef.current === "done") {
      const lastIdx = narration.steps.length - 1;
      setStage("step");
      setStepIndex(lastIdx);
      if (wasPlaying && !skipNarrationRef.current) {
        playStepAudio(lastIdx);
      }
    } else if (stageRef.current === "say_it") {
      const prevIdx = Math.max(
        0,
        Math.min(narration.steps.length - 1, resumeStepAfterSayItRef.current - 1),
      );
      setStage("step");
      setStepIndex(prevIdx);
      if (wasPlaying && !skipNarrationRef.current) {
        playStepAudio(prevIdx);
      }
    } else if (stageRef.current === "step" && stepIndexRef.current > 0) {
      const prevIdx = stepIndexRef.current - 1;
      setStepIndex(prevIdx);
      if (wasPlaying && !skipNarrationRef.current) {
        playStepAudio(prevIdx);
      }
    }
  }, [narration, playStepAudio, setStage, setStepIndex, stopGlobalAudio]);

  const jumpToChecks = useCallback(() => {
    jumpToCheck(0, false);
  }, [jumpToCheck]);

  const completeSayIt = useCallback(
    (autoPlay = true) => {
      stopGlobalAudio();
      setAudioUnavailable(false);
      if (narration === null) {
        setStage("no_narration");
        return;
      }
      const resumeIdx = resumeStepAfterSayItRef.current;
      if (resumeIdx < narration.steps.length) {
        setStage("step");
        setStepIndex(resumeIdx);
        if (autoPlay && !skipNarrationRef.current) {
          playStepAudio(resumeIdx);
        }
      } else if (narration.checks.length > 0) {
        setStage("check");
        setCheckIndex(0);
        if (autoPlay && !skipNarrationRef.current) {
          playCheckAudio(0);
        }
      } else {
        setStage("done");
      }
    },
    [
      narration,
      playCheckAudio,
      playStepAudio,
      setCheckIndex,
      setStage,
      setStepIndex,
      stopGlobalAudio,
    ],
  );

  const advanceCheck = useCallback(() => {
    if (narration === null) {
      return;
    }
    stopGlobalAudio();
    setAudioUnavailable(false);

    if (checkIndexRef.current + 1 < narration.checks.length) {
      const nextIdx = checkIndexRef.current + 1;
      setCheckIndex(nextIdx);
      if (!skipNarrationRef.current) {
        playCheckAudio(nextIdx);
      }
    } else {
      setStage("done");
    }
  }, [narration, playCheckAudio, setCheckIndex, setStage, stopGlobalAudio]);

  const currentStep =
    narration !== null && stage === "step" ? (narration.steps[stepIndex] ?? null) : null;
  const currentCheck =
    narration !== null && stage === "check" ? (narration.checks[checkIndex] ?? null) : null;
  const activeCue: NarrationCue | null =
    stage === "say_it" ? { target: "say_it", index: null } : (currentStep?.cue ?? null);

  return {
    stage,
    stepIndex,
    checkIndex,
    isPlaying,
    isLoadingAudio,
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
    jumpToStep,
    jumpToSayIt,
    jumpToCheck,
    jumpToChecks,
    completeSayIt,
    advanceCheck,
    stopPlayback,
  };
}
