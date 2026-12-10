import {
  ChevronLeft,
  ChevronRight,
  Flag,
  Keyboard,
  Mic,
  Radio,
  RotateCcw,
  Send,
  Sparkles,
  Square,
  Target,
  Volume2,
  VolumeX,
} from "lucide-react";
import { useCallback, useEffect, useId, useRef, useState, type SyntheticEvent } from "react";

import { ApiError, type ApiClient, type LiveTurnStreamHandlers } from "../api/client";
import { useAudioPlayback } from "../contexts/audioPlayback";
import {
  applyTurnActionsToStage,
  checkKindLabel,
  focusChipLabel,
  createEmptyStageState,
  isPastStageItem,
  resolveStageView,
  selectTranscriptWindow,
  setStageFocusIndex,
  stageDotWindow,
  stageItemLabel,
  stageStateFromSnapshot,
  type StageItem,
  type StageState,
} from "../domain/liveStage";
import {
  MAX_LIVE_TURN_CHARS,
  type LiveEvaluationView,
  type LiveMessage,
  type LivePhase,
  type LiveSessionSnapshot,
  type Pattern,
  type PhaseStatusView,
  type SessionSummary,
} from "../domain/schemas";
import { useSentenceSpeechQueue } from "../hooks/useSentenceSpeechQueue";
import { useDesktopLayout, useFitScale } from "../hooks/useFitScale";
import { useSpeechCapture } from "../hooks/useSpeechCapture";
import { BlockRenderer } from "./blocks/BlockRenderer";
import { LiveVisual } from "./LiveVisual";
import { SpeechCaption } from "./SpeechCaption";
import { ErrorState, LoadingState } from "./StateViews";
import { TutorPresence, type PresenceState } from "./TutorPresence";

export interface LiveLessonViewProps {
  readonly lessonId: string;
  readonly lessonGoal: string;
  readonly apiClient: ApiClient;
  readonly onReviewSlides: () => void;
  readonly onBackToCatalog: () => void;
}

/** The id of a stage item that shows a dialogue the learner should hear first, else null. */
function dialogueStageItemId(item: StageItem): string | null {
  if (isPastStageItem(item)) {
    return null; // an earlier card never holds up the microphone
  }
  if (item.kind === "block") {
    return item.boardItem.block.type === "dialogue" ? item.id : null;
  }
  if (item.kind === "check") {
    return item.check.blocks.some((blk) => blk.type === "dialogue") ? item.id : null;
  }
  return null;
}

const LIVE_SPEAK_STORAGE_KEY = "tutor.liveSpeakReplies";
const LIVE_HANDS_FREE_STORAGE_KEY = "tutor.liveHandsFree";
const LIVE_TRANSCRIPT_STORAGE_KEY = "tutor.liveTranscript";

/** Short, neutral sound while the tutor thinks after a spoken turn (never praise). */
const THINKING_FILLER = "Mhm.";
/** Distance from the bottom (px) within which the transcript keeps following new text. */
const FEED_PIN_SLACK_PX = 24;
const TUTOR_SPEECH_ID_PREFIX = "live:";
const NO_SPEECH_HINT = "Didn't catch any words. Try speaking a little louder, or type below.";

/** Dev-only: one line per turn with server timings and the browser-side wait for the reply. */
function logTurnTiming(
  serverTimings: Record<string, number>,
  capturedAtMs: number | null,
  firstSentenceMs: number | null,
): void {
  const browser =
    capturedAtMs !== null && firstSentenceMs !== null
      ? { vad_end_to_first_sentence: Math.round(firstSentenceMs - capturedAtMs) }
      : {};
  console.info("[live-turn] timings_ms", { ...serverTimings, ...browser });
}

/** What starts a turn: typed (or opening) text, or the learner's recorded WAV. */
type TurnInput =
  | { readonly kind: "text"; readonly text: string; readonly opening: boolean }
  | { readonly kind: "audio"; readonly wav: Blob; readonly capturedAtMs: number };

/** Soft replay row shown on the check card after an unsure or phoneme-flagged answer. */
interface AnswerReplay {
  readonly evaluation: LiveEvaluationView;
  /** Check the evaluation belongs to; the row hides once another check is on the stage. */
  readonly checkItemId: string;
  /** True when the learner's own recording is still held in memory for this answer. */
  readonly hasRecording: boolean;
}

const LEARNER_ANSWER_PREFIX = "live-answer:";
const MODEL_ANSWER_ID = "live-model-answer";

function needsSoftReplay(evaluation: LiveEvaluationView): boolean {
  return (
    evaluation.kind === "unsure" ||
    (evaluation.checked_by === "phoneme" && evaluation.correct === false)
  );
}

function readBoolPref(key: string, fallback: boolean): boolean {
  try {
    const raw = window.localStorage.getItem(key);
    return raw === null ? fallback : raw === "true";
  } catch {
    return fallback;
  }
}

function writeBoolPref(key: string, enabled: boolean): void {
  try {
    window.localStorage.setItem(key, enabled ? "true" : "false");
  } catch {
    // Ignore storage quota or private mode errors.
  }
}

interface LiveLessonSessionProps extends LiveLessonViewProps {
  readonly onRestart: () => void;
}

function LiveLessonSession({
  lessonId,
  lessonGoal,
  apiClient,
  onReviewSlides,
  onBackToCatalog,
  onRestart,
}: LiveLessonSessionProps) {
  const transcriptFeedId = useId();
  const audioPlayback = useAudioPlayback();
  const { stopAll: stopAllAudio, playSpeechMarkup } = audioPlayback;
  // Hands-free turn-taking: the mic opens once the tutor's reply is done AND fully spoken.
  const awaitingLearnerRef = useRef(false);
  const openMicIfReadyRef = useRef<() => void>(() => undefined);
  // Dialogues the learner has listened to this session; hands-free waits for the focused one.
  const listenedDialoguesRef = useRef<Set<string>>(new Set());
  const focusedDialogueIdRef = useRef<string | null>(null);
  const [listenedDialogues, setListenedDialogues] = useState<ReadonlySet<string>>(new Set());
  const handleSpeechDrained = useCallback(() => {
    openMicIfReadyRef.current();
  }, []);
  const speechQueue = useSentenceSpeechQueue(apiClient, { onDrained: handleSpeechDrained });
  const { clear: clearSpeechQueue, enqueue: enqueueSentence, isBusy: isSpeechBusy } = speechQueue;

  const [sessionId, setSessionId] = useState<string | null>(null);
  const [phase, setPhase] = useState<LivePhase>("warmup");
  const [phases, setPhases] = useState<readonly PhaseStatusView[]>([]);
  const [stage, setStage] = useState<StageState>(createEmptyStageState);
  const [messages, setMessages] = useState<readonly LiveMessage[]>([]);
  const [activePatterns, setActivePatterns] = useState<readonly Pattern[]>([]);
  const [completed, setCompleted] = useState(false);
  const [summary, setSummary] = useState<SessionSummary | null>(null);

  const [initializing, setInitializing] = useState(true);
  const [initError, setInitError] = useState<{
    readonly message: string;
    readonly details: string | null;
  } | null>(null);
  const [streamingText, setStreamingText] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  const [ending, setEnding] = useState(false);
  const [turnError, setTurnError] = useState<string | null>(null);
  const [input, setInput] = useState("");
  const [speakReplies, setSpeakReplies] = useState<boolean>(() =>
    readBoolPref(LIVE_SPEAK_STORAGE_KEY, true),
  );
  const [handsFree, setHandsFree] = useState<boolean>(() =>
    readBoolPref(LIVE_HANDS_FREE_STORAGE_KEY, true),
  );
  const [showTranscript, setShowTranscript] = useState<boolean>(() =>
    readBoolPref(LIVE_TRANSCRIPT_STORAGE_KEY, false),
  );
  const [transcriptExpanded, setTranscriptExpanded] = useState(false);
  const [showComposer, setShowComposer] = useState(false);

  const speakRepliesRef = useRef(speakReplies);
  const handsFreeRef = useRef(handsFree);
  const completedRef = useRef(completed);
  const composerInputRef = useRef<HTMLInputElement | null>(null);
  const streamAbortRef = useRef<AbortController | null>(null);
  const turnCounterRef = useRef(0);
  const feedRef = useRef<HTMLUListElement | null>(null);
  // Follow the newest text unless the learner scrolled up to reread something.
  const feedPinnedRef = useRef(true);
  // The learner's last spoken answer, kept in memory only (never uploaded elsewhere or persisted).
  const answerRecordingRef = useRef<{ readonly wav: Blob; readonly cacheKey: string } | null>(null);
  const [speechHint, setSpeechHint] = useState<string | null>(null);
  const [answerReplay, setAnswerReplay] = useState<AnswerReplay | null>(null);

  useEffect(() => {
    speakRepliesRef.current = speakReplies;
  }, [speakReplies]);

  useEffect(() => {
    handsFreeRef.current = handsFree;
  }, [handsFree]);

  useEffect(() => {
    completedRef.current = completed;
  }, [completed]);

  useEffect(() => {
    if (showComposer) {
      composerInputRef.current?.focus();
    }
  }, [showComposer]);

  useEffect(() => {
    feedPinnedRef.current = true;
  }, [showTranscript, transcriptExpanded, messages.length]);

  useEffect(() => {
    const feed = feedRef.current;
    if (feed !== null && feedPinnedRef.current) {
      feed.scrollTop = feed.scrollHeight;
    }
  }, [messages.length, streamingText, showTranscript, transcriptExpanded]);

  const handleFeedScroll = () => {
    const feed = feedRef.current;
    if (feed !== null) {
      feedPinnedRef.current =
        feed.scrollHeight - feed.scrollTop - feed.clientHeight <= FEED_PIN_SLACK_PX;
    }
  };

  const runStreamTurn = useCallback(
    async (targetSessionId: string, input: TurnInput) => {
      // Barge-in: stop any in-flight stream and queued/playing tutor speech immediately.
      streamAbortRef.current?.abort();
      clearSpeechQueue();

      const controller = new AbortController();
      streamAbortRef.current = controller;
      const turnId = `${targetSessionId}-t${String(++turnCounterRef.current)}`;
      const isAudio = input.kind === "audio";
      const isOpening = input.kind === "text" && input.opening;

      setTurnError(null);
      setSpeechHint(null);
      setAnswerReplay(null);
      setSending(true);
      setStreamingText("");
      awaitingLearnerRef.current = false;
      if (isAudio && speakRepliesRef.current) {
        // A soft "Mhm." so the learner hears they were heard; the first real sentence replaces it.
        void playSpeechMarkup(`live-filler:${turnId}`, THINKING_FILLER);
      }

      let latestPhase: LivePhase = phase;
      let latestActions: LiveMessage["actions"] = [];
      let firstSentenceMs: number | null = null;

      const handlers: LiveTurnStreamHandlers = {
        onTranscript: (ev) => {
          // A blank transcript is followed by no_speech: nothing to show as the learner's words.
          if (controller.signal.aborted || ev.text.trim().length === 0) {
            return;
          }
          setMessages((prev) => [
            ...prev,
            { role: "learner", text: ev.text, phase: latestPhase, actions: [] },
          ]);
        },
        onNoSpeech: () => {
          if (controller.signal.aborted) {
            return;
          }
          // No learner message, no tutor reply, and the mic stays closed to avoid noise loops.
          clearSpeechQueue();
          stopAllAudio();
          setStreamingText(null);
          setSpeechHint(NO_SPEECH_HINT);
        },
        onDelta: (chunk) => {
          if (controller.signal.aborted) {
            return;
          }
          setStreamingText((prev) => `${prev ?? ""}${chunk}`);
        },
        onSentence: (index, markup) => {
          if (controller.signal.aborted) {
            return;
          }
          firstSentenceMs ??= performance.now();
          if (speakRepliesRef.current) {
            enqueueSentence(turnId, index, markup);
          }
        },
        // The server sends a replace only when nothing of this turn was spoken yet; spoken
        // sentences are never taken back, and `done` sets the final transcript text.
        onReplace: (say) => {
          if (controller.signal.aborted) {
            return;
          }
          clearSpeechQueue();
          setStreamingText(say);
        },
        onActions: (ev) => {
          if (controller.signal.aborted) {
            return;
          }
          latestPhase = ev.phase;
          latestActions = ev.actions;
          setPhase(ev.phase);
          setPhases(ev.phases);
          setStage((prevStage) =>
            applyTurnActionsToStage(prevStage, {
              actions: ev.actions,
              board: ev.board,
              activeCheck: ev.active_check,
            }),
          );
          if (
            isAudio &&
            ev.evaluation !== null &&
            ev.active_check !== null &&
            needsSoftReplay(ev.evaluation)
          ) {
            setAnswerReplay({
              evaluation: ev.evaluation,
              checkItemId: ev.active_check.item_id,
              hasRecording: answerRecordingRef.current !== null,
            });
          }
        },
        onDone: (ev) => {
          if (controller.signal.aborted) {
            return;
          }
          if (import.meta.env.DEV) {
            logTurnTiming(ev.timings_ms, isAudio ? input.capturedAtMs : null, firstSentenceMs);
          }
          setStreamingText(null);
          setPhase(ev.phase);
          setCompleted(ev.completed);
          if (ev.summary !== null) {
            setSummary(ev.summary);
          }
          setMessages((prev) => [
            ...prev,
            {
              role: "tutor",
              text: ev.say,
              phase: latestPhase,
              actions: latestActions,
            },
          ]);
          if (!ev.completed) {
            awaitingLearnerRef.current = true;
            // Wait for the queued speech to finish; opens at once when nothing is queued.
            queueMicrotask(() => {
              openMicIfReadyRef.current();
            });
          }
        },
        onError: (detail) => {
          if (!controller.signal.aborted) {
            setTurnError(detail);
          }
        },
      };

      try {
        if (input.kind === "audio") {
          await apiClient.streamLiveAudioTurn(
            targetSessionId,
            input.wav,
            handlers,
            controller.signal,
          );
        } else {
          await apiClient.streamLiveTurn(
            targetSessionId,
            { text: input.text, source: "text", opening: isOpening },
            handlers,
            controller.signal,
          );
        }
      } catch (error) {
        if (error instanceof Error && error.name === "AbortError") {
          return;
        }
        setStreamingText(null);
        setTurnError(
          error instanceof ApiError
            ? error.message
            : "Could not reach the live tutor right now. Please try again.",
        );
      } finally {
        if (streamAbortRef.current === controller) {
          streamAbortRef.current = null;
          setSending(false);
          setStreamingText(null);
        }
      }
    },
    [apiClient, clearSpeechQueue, enqueueSentence, phase, playSpeechMarkup, setStage, stopAllAudio],
  );

  // Start a new live session on mount and stream the opening tutor turn.
  useEffect(() => {
    let active = true;
    const controller = new AbortController();

    apiClient
      .startLiveSession(lessonId, controller.signal)
      .then((snapshot: LiveSessionSnapshot) => {
        if (!active || controller.signal.aborted) {
          return;
        }
        setSessionId(snapshot.session_id);
        setPhase(snapshot.phase);
        setPhases(snapshot.phases);
        setStage(
          stageStateFromSnapshot({
            messages: snapshot.messages,
            board: snapshot.board,
            activeCheck: snapshot.active_check,
          }),
        );
        setMessages(snapshot.messages);
        setActivePatterns(snapshot.active_patterns);
        setCompleted(snapshot.completed);
        setSummary(snapshot.summary);
        setInitializing(false);

        if (!snapshot.completed && snapshot.messages.length === 0) {
          void runStreamTurn(snapshot.session_id, { kind: "text", text: "", opening: true });
        }
      })
      .catch((error: unknown) => {
        if (!active || controller.signal.aborted) {
          return;
        }
        setInitializing(false);
        setInitError({
          message:
            error instanceof ApiError ? error.message : "Could not start the live lesson session.",
          details: error instanceof ApiError ? error.details : null,
        });
      });

    return () => {
      active = false;
      controller.abort();
      streamAbortRef.current?.abort();
      clearSpeechQueue();
    };
    // runStreamTurn intentionally excluded so starting a session only triggers on mount/lessonId.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [apiClient, lessonId]);

  const sendLearnerTurn = useCallback(
    async (rawText: string) => {
      if (sessionId === null || completed || ending) {
        return;
      }
      const trimmed = rawText.trim();
      setInput("");
      setMessages((prev) => [
        ...prev,
        {
          role: "learner",
          text: trimmed.length > 0 ? trimmed : "(silence)",
          phase,
          actions: [],
        },
      ]);
      await runStreamTurn(sessionId, { kind: "text", text: trimmed, opening: false });
    },
    [completed, ending, phase, runStreamTurn, sessionId],
  );

  const { forgetClip, playClip } = audioPlayback;
  const forgetAnswerRecording = useCallback(() => {
    const held = answerRecordingRef.current;
    answerRecordingRef.current = null;
    if (held !== null) {
      forgetClip(held.cacheKey);
    }
  }, [forgetClip]);

  const sendLearnerAudio = useCallback(
    (wav: Blob) => {
      if (sessionId === null || completed || ending) {
        return;
      }
      forgetAnswerRecording();
      answerRecordingRef.current = {
        wav,
        cacheKey: `${LEARNER_ANSWER_PREFIX}${sessionId}:${String(turnCounterRef.current + 1)}`,
      };
      void runStreamTurn(sessionId, { kind: "audio", wav, capturedAtMs: performance.now() });
    },
    [completed, ending, forgetAnswerRecording, runStreamTurn, sessionId],
  );

  useEffect(() => forgetAnswerRecording, [forgetAnswerRecording]);

  const voiceCapture = useSpeechCapture({
    apiClient,
    onListeningStart: () => {
      // Barge-in: starting the microphone immediately halts tutor streaming and TTS queue.
      streamAbortRef.current?.abort();
      clearSpeechQueue();
    },
    onAudio: sendLearnerAudio,
  });

  const { start: startListening, status: captureStatus } = voiceCapture;

  const stageView = resolveStageView(stage, completed);
  const { areaRef, cardRef, scale, natural } = useFitScale(useDesktopLayout());
  const fitBoxStyle =
    natural === null ? undefined : { width: natural.width * scale, height: natural.height * scale };
  const fitCardStyle = natural === null ? undefined : { transform: `scale(${String(scale)})` };
  const dotWindow =
    stageView.mode === "item"
      ? stageDotWindow(stageView.total, stageView.index)
      : { start: 0, end: 0 };
  const stageDots = stage.items
    .map((item, idx) => ({ item, idx }))
    .slice(dotWindow.start, dotWindow.end);
  const stageItemIsPast = stageView.mode === "item" && isPastStageItem(stageView.item);
  const focusedDialogueId = stageView.mode === "item" ? dialogueStageItemId(stageView.item) : null;
  const waitingForDialogue =
    focusedDialogueId !== null && !listenedDialogues.has(focusedDialogueId);
  useEffect(() => {
    focusedDialogueIdRef.current = focusedDialogueId;
  }, [focusedDialogueId]);

  const handleDialogueFinished = useCallback((stageItemId: string) => {
    listenedDialoguesRef.current.add(stageItemId);
    setListenedDialogues((prev) => new Set(prev).add(stageItemId));
    openMicIfReadyRef.current();
  }, []);

  useEffect(() => {
    openMicIfReadyRef.current = () => {
      const pendingDialogueId = focusedDialogueIdRef.current;
      if (pendingDialogueId !== null && !listenedDialoguesRef.current.has(pendingDialogueId)) {
        return; // let the learner hear the conversation first; awaitingLearnerRef stays true
      }
      if (
        !awaitingLearnerRef.current ||
        !handsFreeRef.current ||
        completedRef.current ||
        isSpeechBusy() ||
        captureStatus !== "idle"
      ) {
        return;
      }
      awaitingLearnerRef.current = false;
      void startListening();
    };
  }, [captureStatus, isSpeechBusy, startListening]);

  const tutorSpeaking =
    audioPlayback.activeId?.startsWith(TUTOR_SPEECH_ID_PREFIX) === true &&
    audioPlayback.loadingId === null;
  const presenceState: PresenceState =
    captureStatus === "listening" || captureStatus === "starting"
      ? "listening"
      : captureStatus === "thinking"
        ? "thinking"
        : tutorSpeaking
          ? "speaking"
          : sending || audioPlayback.loadingId?.startsWith(TUTOR_SPEECH_ID_PREFIX) === true
            ? "thinking"
            : "idle";

  const presenceStatus = completed
    ? "Lesson finished"
    : captureStatus === "starting"
      ? "Opening the microphone…"
      : presenceState === "listening"
        ? "Listening… take your time. Tap when you're done."
        : captureStatus === "thinking"
          ? "Got it…"
          : presenceState === "thinking"
            ? "Thinking…"
            : presenceState === "speaking"
              ? "Speaking… tap to interrupt"
              : waitingForDialogue
                ? handsFree
                  ? "Listen to the conversation — I'll listen after it"
                  : "Listen to the conversation, then tap to talk"
                : "Your turn: tap to talk";

  const presenceAction =
    presenceState === "listening"
      ? "Finish speaking"
      : presenceState === "speaking" || presenceState === "thinking"
        ? "Interrupt and talk"
        : "Talk to the tutor";

  const handlePresenceActivate = () => {
    if (completed || ending) {
      return;
    }
    if (captureStatus === "listening") {
      void voiceCapture.stopAndSubmit();
      return;
    }
    if (captureStatus === "idle") {
      void startListening();
    }
  };

  const handleSubmit = (event: SyntheticEvent<HTMLFormElement>) => {
    event.preventDefault();
    voiceCapture.cancel();
    void sendLearnerTurn(input);
  };

  const handleEndSession = async () => {
    if (sessionId === null || completed || ending) {
      return;
    }
    streamAbortRef.current?.abort();
    clearSpeechQueue();
    voiceCapture.cancel();
    setEnding(true);
    setTurnError(null);
    try {
      const result = await apiClient.endLiveSession(sessionId);
      setCompleted(result.completed);
      setSummary(result.summary);
      setPhases((prev) => prev.map((p) => ({ ...p, status: "done" })));
    } catch (error) {
      setTurnError(
        error instanceof ApiError ? error.message : "Could not save the session summary.",
      );
    } finally {
      setEnding(false);
    }
  };

  const handlePlayMyAnswer = () => {
    const held = answerRecordingRef.current;
    if (held === null) {
      return;
    }
    clearSpeechQueue();
    void playClip({
      id: held.cacheKey,
      cacheKey: held.cacheKey,
      fetcher: () => Promise.resolve(held.wav),
      toggleIfActive: true,
    });
  };

  const handleHearModelAnswer = (target: string) => {
    clearSpeechQueue();
    void playSpeechMarkup(MODEL_ANSWER_ID, `{de:${target.replace(/[{}]/g, "")}}`);
  };

  const handleToggleSpeak = () => {
    setSpeakReplies((prev) => {
      const next = !prev;
      writeBoolPref(LIVE_SPEAK_STORAGE_KEY, next);
      if (!next) {
        clearSpeechQueue();
      }
      return next;
    });
  };

  const handleToggleHandsFree = () => {
    setHandsFree((prev) => {
      const next = !prev;
      writeBoolPref(LIVE_HANDS_FREE_STORAGE_KEY, next);
      return next;
    });
  };

  const handleToggleTranscript = () => {
    setShowTranscript((prev) => {
      const next = !prev;
      writeBoolPref(LIVE_TRANSCRIPT_STORAGE_KEY, next);
      if (!next) {
        setTranscriptExpanded(false);
      }
      return next;
    });
  };

  if (initializing) {
    return (
      <div className="live-lesson live-lesson--centered">
        <LoadingState label="Starting live lesson…" />
      </div>
    );
  }

  if (initError !== null) {
    return (
      <div className="live-lesson live-lesson--centered">
        <ErrorState
          title="Could not start live lesson"
          message={initError.message}
          details={initError.details}
          onRetry={onRestart}
        />
      </div>
    );
  }

  const transcriptWindow = selectTranscriptWindow(messages, streamingText, transcriptExpanded);

  return (
    <div className="live-lesson" data-testid="live-lesson-view">
      {/* Thin segmented hairline phase progress bar */}
      <nav className="live-phases" aria-label="Live lesson phases" data-testid="live-phase-bar">
        {phases.map((step) => (
          <div
            key={step.phase}
            className={`live-phase live-phase--${step.status}`}
            aria-current={step.status === "active" ? "step" : undefined}
            title={
              step.status === "done"
                ? `${step.label} (completed)`
                : step.status === "active"
                  ? `${step.label} (current)`
                  : step.label
            }
          >
            <span className="live-phase__label">{step.label}</span>
            <span className="live-phase__bar" aria-hidden="true" />
          </div>
        ))}
      </nav>

      {/* Editorial Split Companion: Tutor Rail on the LEFT, Focused Stage on the RIGHT */}
      <div className="live-lesson__split">
        <aside
          className={`live-rail${transcriptExpanded && showTranscript ? " live-rail--history" : ""}`}
          aria-label="Live tutor conversation"
        >
          <div className="live-rail__header">
            <span className="live-rail__lesson-id">{lessonId}</span>
            <p className="live-rail__title" title={lessonGoal}>
              {lessonGoal}
            </p>
          </div>

          {/* Transcript directly ABOVE the orb */}
          <div
            className={`live-transcript${transcriptExpanded && showTranscript ? " live-transcript--expanded" : ""}`}
          >
            <div className="live-transcript__head">
              <span className="live-transcript__label">Recent dialogue</span>
              <div className="live-transcript__actions">
                {showTranscript && (transcriptWindow.hiddenCount > 0 || transcriptExpanded) ? (
                  <button
                    type="button"
                    className="live-transcript__btn"
                    aria-expanded={transcriptExpanded}
                    onClick={() => {
                      setTranscriptExpanded((prev) => !prev);
                    }}
                  >
                    {transcriptExpanded ? "Recent" : `All (${String(transcriptWindow.totalCount)})`}
                  </button>
                ) : null}
                <button
                  type="button"
                  className="live-transcript__btn"
                  aria-pressed={showTranscript}
                  aria-expanded={showTranscript}
                  aria-controls={transcriptFeedId}
                  aria-label="Transcript"
                  title={showTranscript ? "Hide transcript" : "Show transcript"}
                  onClick={handleToggleTranscript}
                >
                  {showTranscript ? "Hide" : "Show"}
                </button>
              </div>
            </div>

            {showTranscript ? (
              <ul
                id={transcriptFeedId}
                className={`live-transcript__feed${transcriptExpanded ? " live-transcript__feed--expanded" : ""}`}
                role="log"
                aria-live="polite"
                aria-label="Live lesson messages"
                data-testid="live-transcript"
                ref={feedRef}
                onScroll={handleFeedScroll}
              >
                {transcriptWindow.entries.length === 0 ? (
                  <li className="live-transcript__empty">Your conversation will appear here.</li>
                ) : (
                  transcriptWindow.entries.map((entry) => {
                    const ownerId =
                      entry.messageIndex !== null
                        ? `live-replay:${sessionId ?? "s"}:${String(entry.messageIndex)}`
                        : null;
                    const isPlaying =
                      ownerId !== null &&
                      (audioPlayback.activeId === ownerId || audioPlayback.loadingId === ownerId);
                    return (
                      <li
                        key={entry.key}
                        className={`live-t-msg live-t-msg--${entry.role} live-t-msg--${entry.fade}${entry.streaming ? " live-t-msg--streaming" : ""}`}
                        data-testid={
                          entry.streaming ? "live-streaming-bubble" : `live-msg-${entry.role}`
                        }
                      >
                        <div className="live-t-msg__head">
                          <span className="live-t-msg__who">
                            {entry.role === "tutor" ? "Tutor" : "You"}
                          </span>
                          {entry.role === "tutor" && !entry.streaming && ownerId !== null ? (
                            <button
                              type="button"
                              className="live-t-msg__replay"
                              aria-label={isPlaying ? "Stop replay" : "Replay tutor message"}
                              onClick={() => {
                                if (isPlaying) {
                                  stopAllAudio();
                                } else {
                                  clearSpeechQueue();
                                  void audioPlayback.playSpeechMarkup(ownerId, entry.text);
                                }
                              }}
                            >
                              {isPlaying ? (
                                <>
                                  <Square size={10} fill="currentColor" aria-hidden="true" />
                                  <span>Stop</span>
                                </>
                              ) : (
                                <>
                                  <Volume2 size={12} aria-hidden="true" />
                                  <span>Replay</span>
                                </>
                              )}
                            </button>
                          ) : null}
                        </div>
                        <p className="live-t-msg__text">
                          {entry.role === "tutor" ? (
                            <SpeechCaption
                              markup={entry.text}
                              showGermanSpeakButtons={!entry.streaming}
                            />
                          ) : (
                            entry.text
                          )}
                        </p>
                      </li>
                    );
                  })
                )}
              </ul>
            ) : null}
          </div>

          <div className="live-rail__orb">
            <TutorPresence
              state={presenceState}
              level={voiceCapture.level}
              statusText={presenceStatus}
              actionLabel={presenceAction}
              disabled={completed || ending || captureStatus === "thinking"}
              compact={showTranscript && transcriptExpanded}
              onActivate={handlePresenceActivate}
            />

            {voiceCapture.error !== null || speechHint !== null ? (
              <p className="tutor-voice-error live-rail__note" role="status">
                {voiceCapture.error ?? speechHint}
              </p>
            ) : null}

            {turnError !== null ? (
              <div className="tutor-error live-rail__note" role="alert">
                <p className="tutor-error__message">{turnError}</p>
              </div>
            ) : null}
          </div>

          <div className="live-rail__foot">
            {!completed && showComposer ? (
              <form className="live-type-form" onSubmit={handleSubmit}>
                <label htmlFor={`live-input-${lessonId}`} className="sr-only">
                  Reply to the live tutor
                </label>
                <input
                  id={`live-input-${lessonId}`}
                  ref={composerInputRef}
                  type="text"
                  className="live-type-form__input"
                  value={input}
                  maxLength={MAX_LIVE_TURN_CHARS}
                  placeholder="Type your reply…"
                  onChange={(event) => {
                    if (voiceCapture.error !== null) {
                      voiceCapture.clearError();
                    }
                    setSpeechHint(null);
                    setInput(event.target.value);
                  }}
                  disabled={ending}
                />
                <button
                  type="submit"
                  className="live-type-form__send"
                  disabled={ending || input.trim().length === 0}
                  aria-label="Send reply"
                >
                  <Send size={13} aria-hidden="true" />
                  <span>Send</span>
                </button>
              </form>
            ) : null}

            <div className="live-controls" role="toolbar" aria-label="Session controls">
              <button
                type="button"
                className="live-ctrl-btn"
                aria-pressed={speakReplies}
                onClick={handleToggleSpeak}
                title="Read tutor replies aloud"
              >
                {speakReplies ? (
                  <Volume2 size={14} aria-hidden="true" />
                ) : (
                  <VolumeX size={14} aria-hidden="true" />
                )}
                <span>Voice</span>
              </button>
              <button
                type="button"
                className="live-ctrl-btn"
                aria-pressed={handsFree}
                onClick={handleToggleHandsFree}
                title="Open the microphone automatically when the tutor finishes speaking"
              >
                <Radio size={14} aria-hidden="true" />
                <span>Hands-free</span>
              </button>
              <button
                type="button"
                className="live-ctrl-btn"
                aria-pressed={showComposer}
                onClick={() => {
                  setShowComposer((prev) => !prev);
                }}
              >
                <Keyboard size={14} aria-hidden="true" />
                <span>Type</span>
              </button>
              {!completed ? (
                <button
                  type="button"
                  className="live-ctrl-btn live-ctrl-btn--end"
                  disabled={ending || sessionId === null}
                  onClick={() => {
                    void handleEndSession();
                  }}
                >
                  <Flag size={13} aria-hidden="true" />
                  <span>{ending ? "Saving…" : "End session"}</span>
                </button>
              ) : null}
            </div>
          </div>
        </aside>

        {/* Right Pane: Vertically Centered Editorial Stage (one focused item at a time) */}
        <section className="live-stage" aria-label="Lesson whiteboard" data-testid="live-board">
          {activePatterns.length > 0 ? (
            <ul
              className="live-stage__memory"
              data-testid="live-memory-banner"
              aria-label="Mistakes to practise today"
            >
              {activePatterns.map((pat) => (
                <li
                  key={pat.pattern_id}
                  className="live-pattern-chip"
                  title="A mistake from earlier sessions we practise today"
                >
                  <Target size={12} aria-hidden="true" />
                  <span>{focusChipLabel(pat)}</span>
                </li>
              ))}
            </ul>
          ) : null}

          <div className="live-stage__center">
            <div className="live-stage__fit" ref={areaRef}>
              <div className="live-stage__fit-box" style={fitBoxStyle}>
                <article
                  ref={cardRef}
                  className={`live-stage__card${natural === null ? "" : " live-stage__card--fit"}`}
                  style={fitCardStyle}
                  data-testid="live-stage-card"
                >
                  {stageView.mode === "summary" ? (
                    <div className="live-summary" data-testid="live-session-summary">
                      <span className="live-stage__kicker">Session complete</span>
                      <h2 className="live-summary__title">Session summary</h2>
                      {summary !== null && summary.wins.length > 0 ? (
                        <ul className="live-summary__wins">
                          {summary.wins.map((win, idx) => (
                            <li key={idx}>{win}</li>
                          ))}
                        </ul>
                      ) : null}
                      {summary !== null && summary.next_time !== null ? (
                        <p className="live-summary__next">
                          <strong>Next time:</strong> {summary.next_time}
                        </p>
                      ) : null}
                      <div className="live-summary__actions">
                        <button
                          type="button"
                          className="btn btn--primary btn--compact"
                          onClick={onRestart}
                        >
                          <RotateCcw size={14} aria-hidden="true" />
                          <span>New live session</span>
                        </button>
                        <button
                          type="button"
                          className="btn btn--secondary btn--compact"
                          onClick={onReviewSlides}
                        >
                          <span>Review slides</span>
                        </button>
                        <button
                          type="button"
                          className="btn btn--ghost btn--compact"
                          onClick={onBackToCatalog}
                        >
                          <span>Back to lessons</span>
                        </button>
                      </div>
                    </div>
                  ) : stageView.mode === "empty" ? (
                    <div className="live-stage__empty" data-testid="live-stage-empty">
                      <Sparkles size={22} className="live-stage__empty-icon" aria-hidden="true" />
                      <p className="live-stage__empty-title">Ready when you are</p>
                      <p className="live-stage__empty-copy">
                        Tables, contrasts and examples will appear here as your tutor teaches.
                      </p>
                    </div>
                  ) : stageView.item.kind === "visual" ? (
                    <LiveVisual key={stageView.item.id} visual={stageView.item.visual} />
                  ) : stageView.item.kind === "block" ? (
                    <div
                      key={stageView.item.id}
                      className="live-stage__block"
                      data-testid={`board-block-${String(stageView.item.boardItem.slide_index)}-${String(stageView.item.boardItem.block_index)}`}
                    >
                      <div className="live-stage__block-head">
                        <span className="live-stage__kicker">From the lesson</span>
                        <h2 className="live-stage__block-title">
                          {stageView.item.boardItem.slide_title}
                        </h2>
                      </div>
                      <div className="live-stage__body">
                        <BlockRenderer
                          block={stageView.item.boardItem.block}
                          active
                          prominentDialoguePlay={stageView.item.status === "current"}
                          onDialogueFinished={() => {
                            handleDialogueFinished(stageView.item.id);
                          }}
                        />
                      </div>
                    </div>
                  ) : (
                    <div
                      key={stageView.item.id}
                      className={`live-check-card${stageView.item.status === "past" ? " live-check-card--past" : ""}`}
                      data-testid={
                        stageView.item.status === "past" ? "live-past-check" : "live-active-check"
                      }
                    >
                      <div className="live-check-card__head">
                        <span className="live-stage__kicker">
                          {checkKindLabel(stageView.item.check.kind)}
                          {stageView.item.status === "past" ? (
                            <span className="live-stage__badge">Earlier</span>
                          ) : null}
                        </span>
                        <h2 className="live-check-card__title">{stageView.item.check.title}</h2>
                      </div>
                      <div className="live-stage__body">
                        <p className="live-check-card__prompt">{stageView.item.check.prompt_en}</p>
                        {stageView.item.check.prompt_de !== null ? (
                          <p className="live-check-card__de" lang="de">
                            {stageView.item.check.prompt_de}
                          </p>
                        ) : null}
                        {stageView.item.check.blocks.length > 0 ? (
                          <div className="live-check-card__blocks">
                            {stageView.item.check.blocks.map((blk, idx) => (
                              <BlockRenderer
                                key={idx}
                                block={blk}
                                active={!stageItemIsPast}
                                prominentDialoguePlay={!stageItemIsPast}
                                onDialogueFinished={() => {
                                  handleDialogueFinished(stageView.item.id);
                                }}
                              />
                            ))}
                          </div>
                        ) : null}
                        {stageView.item.status === "current" &&
                        answerReplay !== null &&
                        answerReplay.checkItemId === stageView.item.check.item_id ? (
                          <div
                            className="live-replay"
                            role="group"
                            aria-label="Compare your answer"
                            data-testid="live-answer-replay"
                          >
                            <p className="live-replay__note">
                              {answerReplay.evaluation.kind === "unsure"
                                ? "Not quite sure what I heard"
                                : "Compare it with the model answer"}
                            </p>
                            <div className="live-replay__actions">
                              {answerReplay.hasRecording ? (
                                <button
                                  type="button"
                                  className="live-replay__btn"
                                  onClick={handlePlayMyAnswer}
                                >
                                  <Mic size={13} aria-hidden="true" />
                                  <span>Play my answer</span>
                                </button>
                              ) : null}
                              {/* Only when unsure: after a confident wrong answer the tutor lets the
                              learner self-correct first, so the model answer stays hidden. */}
                              {answerReplay.evaluation.kind === "unsure" &&
                              answerReplay.evaluation.target !== null ? (
                                <button
                                  type="button"
                                  className="live-replay__btn"
                                  onClick={() => {
                                    handleHearModelAnswer(answerReplay.evaluation.target ?? "");
                                  }}
                                >
                                  <Volume2 size={13} aria-hidden="true" />
                                  <span>Hear it correctly</span>
                                </button>
                              ) : null}
                            </div>
                          </div>
                        ) : null}
                        {stageView.item.status === "current" &&
                        stageView.item.check.choices.length > 0 ? (
                          <div className="live-check-card__choices">
                            {stageView.item.check.choices.map((choice) => (
                              <button
                                key={choice}
                                type="button"
                                className="btn btn--secondary btn--compact"
                                disabled={sending}
                                onClick={() => {
                                  void sendLearnerTurn(choice);
                                }}
                              >
                                {choice}
                              </button>
                            ))}
                          </div>
                        ) : null}
                      </div>
                    </div>
                  )}
                </article>
              </div>
            </div>

            {stageView.mode === "item" && stageView.total > 1 ? (
              <nav
                className="live-stage__nav"
                aria-label="Stage history"
                data-testid="live-stage-nav"
                onKeyDown={(event) => {
                  const step = event.key === "ArrowLeft" ? -1 : event.key === "ArrowRight" ? 1 : 0;
                  if (step !== 0) {
                    event.preventDefault();
                    setStage((prev) => setStageFocusIndex(prev, stageView.index + step));
                  }
                }}
              >
                <button
                  type="button"
                  className="live-stage__nav-btn"
                  aria-label="Previous stage item"
                  disabled={stageView.index === 0}
                  onClick={() => {
                    setStage((prev) => setStageFocusIndex(prev, stageView.index - 1));
                  }}
                >
                  <ChevronLeft size={15} aria-hidden="true" />
                </button>
                <div className="live-stage__dots">
                  {stageDots.map(({ item, idx }) => (
                    <button
                      key={item.id}
                      type="button"
                      className={`live-stage__dot${idx === stageView.index ? " live-stage__dot--active" : ""}`}
                      aria-label={`Show ${String(idx + 1)} of ${String(stageView.total)}: ${stageItemLabel(item)}`}
                      aria-current={idx === stageView.index ? "true" : undefined}
                      onClick={() => {
                        setStage((prev) => setStageFocusIndex(prev, idx));
                      }}
                    />
                  ))}
                </div>
                <span className="live-stage__counter" aria-hidden="true">
                  {stageView.index + 1} / {stageView.total}
                </span>
                <button
                  type="button"
                  className="live-stage__nav-btn"
                  aria-label="Next stage item"
                  disabled={stageView.index === stageView.total - 1}
                  onClick={() => {
                    setStage((prev) => setStageFocusIndex(prev, stageView.index + 1));
                  }}
                >
                  <ChevronRight size={15} aria-hidden="true" />
                </button>
              </nav>
            ) : null}
          </div>
        </section>
      </div>
    </div>
  );
}

export function LiveLessonView(props: LiveLessonViewProps) {
  const [sessionNonce, setSessionNonce] = useState(0);
  return (
    <LiveLessonSession
      key={`${props.lessonId}:${String(sessionNonce)}`}
      {...props}
      onRestart={() => {
        setSessionNonce((n) => n + 1);
      }}
    />
  );
}
