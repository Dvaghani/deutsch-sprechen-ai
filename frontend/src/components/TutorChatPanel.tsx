import { RotateCcw, Send, Square, Volume2, VolumeX, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState, type SyntheticEvent } from "react";

import { ApiError, type ApiClient } from "../api/client";
import { useAudioPlayback } from "../contexts/audioPlayback";
import { useLexicon } from "../contexts/lexicon";
import {
  MAX_TUTOR_HISTORY_TURNS,
  MAX_TUTOR_QUESTION_CHARS,
  type TtsUsageSummary,
  type TutorTurn,
} from "../domain/schemas";
import { useSpeechCapture } from "../hooks/useSpeechCapture";
import { MicButton } from "./MicButton";
import { SpeechCaption } from "./SpeechCaption";

export interface TutorFocusContext {
  readonly label: string;
  readonly slideIndex: number | null;
  readonly exerciseId: string | null;
}

export interface TutorChatPanelProps {
  readonly lessonId: string;
  readonly focus: TutorFocusContext;
  readonly apiClient: ApiClient;
  readonly onLearnerActivity: () => void;
  readonly onRequestPanelFocus?: () => void;
}

interface ChatMessage {
  readonly id: number;
  readonly role: "learner" | "tutor";
  readonly text: string;
  readonly audioError?: boolean;
}

const SPEAK_REPLIES_STORAGE_KEY = "tutor.speakReplies";
const VOICE_AUTO_SEND_MS = 1_800;

function readSpeakRepliesPreference(): boolean {
  try {
    return window.localStorage.getItem(SPEAK_REPLIES_STORAGE_KEY) === "true";
  } catch {
    return false;
  }
}

function writeSpeakRepliesPreference(enabled: boolean): void {
  try {
    window.localStorage.setItem(SPEAK_REPLIES_STORAGE_KEY, enabled ? "true" : "false");
  } catch {
    // Ignore storage errors (private mode / quota).
  }
}

function replyOwnerId(lessonId: string, messageId: number): string {
  return `tutor-reply:${lessonId}:${String(messageId)}`;
}

export function TutorChatPanel({
  lessonId,
  focus,
  apiClient,
  onLearnerActivity,
  onRequestPanelFocus,
}: TutorChatPanelProps) {
  const audioPlayback = useAudioPlayback();
  const { stopAll: stopAllAudio } = audioPlayback;
  const { registerAskTutor } = useLexicon();

  const [messages, setMessages] = useState<readonly ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [speakReplies, setSpeakReplies] = useState<boolean>(readSpeakRepliesPreference);
  const [ttsUsage, setTtsUsage] = useState<TtsUsageSummary | null>(null);
  const [pendingVoiceSend, setPendingVoiceSend] = useState<string | null>(null);
  const [errorState, setErrorState] = useState<{
    readonly message: string;
    readonly failedQuestion: string;
  } | null>(null);

  const nextIdRef = useRef(1);
  const askAbortRef = useRef<AbortController | null>(null);
  const autoSendTimerRef = useRef<number | null>(null);
  const listEndRef = useRef<HTMLDivElement | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);
  const speakRepliesRef = useRef(speakReplies);
  const focusKeyRef = useRef(`${String(focus.slideIndex)}:${focus.exerciseId ?? ""}`);
  const sendQuestionRef = useRef<((text: string, append: boolean) => Promise<void>) | null>(null);

  useEffect(() => {
    speakRepliesRef.current = speakReplies;
  }, [speakReplies]);

  useEffect(() => {
    focusKeyRef.current = `${String(focus.slideIndex)}:${focus.exerciseId ?? ""}`;
  }, [focus.exerciseId, focus.slideIndex]);

  const cancelPendingVoiceSend = useCallback(() => {
    if (autoSendTimerRef.current !== null) {
      window.clearTimeout(autoSendTimerRef.current);
      autoSendTimerRef.current = null;
    }
    setPendingVoiceSend(null);
  }, []);

  // Register prefill handler so dictionary popup's "Ask the tutor" opens the Tutor tab and prefills input.
  useEffect(() => {
    registerAskTutor((question: string) => {
      cancelPendingVoiceSend();
      onLearnerActivity();
      onRequestPanelFocus?.();
      setInput(question);
      window.setTimeout(() => {
        inputRef.current?.focus();
      }, 0);
    });
    return () => {
      registerAskTutor(null);
    };
  }, [cancelPendingVoiceSend, onLearnerActivity, onRequestPanelFocus, registerAskTutor]);

  // Fetch today's TTS usage on mount and whenever any real audio fetch finishes.
  useEffect(() => {
    const controller = new AbortController();
    apiClient
      .getSpeechUsage(controller.signal)
      .then((summary) => {
        if (!controller.signal.aborted) {
          setTtsUsage(summary);
        }
      })
      .catch(() => {
        // Non-blocking: footer stays hidden if usage endpoint is unavailable.
      });
    return () => {
      controller.abort();
    };
  }, [apiClient, audioPlayback.usageVersion]);

  // Abort pending requests, clear timers, and stop any active audio on unmount.
  useEffect(() => {
    return () => {
      askAbortRef.current?.abort();
      if (autoSendTimerRef.current !== null) {
        window.clearTimeout(autoSendTimerRef.current);
      }
      stopAllAudio();
    };
  }, [stopAllAudio]);

  useEffect(() => {
    if (typeof listEndRef.current?.scrollIntoView === "function") {
      listEndRef.current.scrollIntoView({ block: "end" });
    }
  }, [messages.length, loading]);

  const markMessageAudioError = useCallback((messageId: number, hasError: boolean) => {
    setMessages((prev) =>
      prev.map((msg) => (msg.id === messageId ? { ...msg, audioError: hasError } : msg)),
    );
  }, []);

  const playReplyAudio = useCallback(
    async (messageId: number, markup: string) => {
      markMessageAudioError(messageId, false);
      const ownerId = replyOwnerId(lessonId, messageId);
      const ok = await audioPlayback.playSpeechMarkup(ownerId, markup);
      if (!ok) {
        markMessageAudioError(messageId, true);
      }
    },
    [audioPlayback, lessonId, markMessageAudioError],
  );

  const sendQuestion = useCallback(
    async (questionText: string, appendLearnerMessage: boolean) => {
      const trimmed = questionText.trim();
      if (trimmed.length === 0 || loading) {
        return;
      }

      cancelPendingVoiceSend();
      onLearnerActivity();
      stopAllAudio();
      setErrorState(null);

      const historyBefore: readonly TutorTurn[] = messages
        .slice(-MAX_TUTOR_HISTORY_TURNS)
        .map((msg) => ({ role: msg.role, text: msg.text }));

      if (appendLearnerMessage) {
        const learnerId = nextIdRef.current++;
        setMessages((prev) => [...prev, { id: learnerId, role: "learner", text: trimmed }]);
        setInput("");
      }

      setLoading(true);
      askAbortRef.current?.abort();
      const controller = new AbortController();
      askAbortRef.current = controller;
      const sentFocusKey = focusKeyRef.current;

      try {
        const response = await apiClient.askTutor(
          {
            lesson_id: lessonId,
            slide_index: focus.slideIndex,
            exercise_id: focus.exerciseId,
            question: trimmed,
            history: [...historyBefore],
          },
          controller.signal,
        );
        if (controller.signal.aborted) {
          return;
        }
        const tutorId = nextIdRef.current++;
        setMessages((prev) => [...prev, { id: tutorId, role: "tutor", text: response.reply }]);
        setLoading(false);
        // Only auto-speak if the learner is still on the same slide/exercise they asked from.
        if (speakRepliesRef.current && focusKeyRef.current === sentFocusKey) {
          void playReplyAudio(tutorId, response.reply);
        }
      } catch (error) {
        if (error instanceof Error && error.name === "AbortError") {
          return;
        }
        setLoading(false);
        const friendly =
          error instanceof ApiError
            ? error.message
            : "Could not reach the tutor right now. Please try again.";
        setErrorState({ message: friendly, failedQuestion: trimmed });
      }
    },
    [
      apiClient,
      cancelPendingVoiceSend,
      focus.exerciseId,
      focus.slideIndex,
      lessonId,
      loading,
      messages,
      onLearnerActivity,
      playReplyAudio,
      stopAllAudio,
    ],
  );

  useEffect(() => {
    sendQuestionRef.current = sendQuestion;
  }, [sendQuestion]);

  const voiceCapture = useSpeechCapture({
    apiClient,
    onListeningStart: () => {
      cancelPendingVoiceSend();
      onLearnerActivity();
    },
    onTranscript: (transcript) => {
      const clipped = transcript.slice(0, MAX_TUTOR_QUESTION_CHARS);
      setInput(clipped);
      setPendingVoiceSend(clipped);
      if (autoSendTimerRef.current !== null) {
        window.clearTimeout(autoSendTimerRef.current);
      }
      autoSendTimerRef.current = window.setTimeout(() => {
        autoSendTimerRef.current = null;
        setPendingVoiceSend(null);
        void sendQuestionRef.current?.(clipped, true);
      }, VOICE_AUTO_SEND_MS);
    },
  });

  const handleSubmit = (event: SyntheticEvent<HTMLFormElement>) => {
    event.preventDefault();
    voiceCapture.cancel();
    void sendQuestion(input, true);
  };

  const handleToggleSpeakReplies = () => {
    setSpeakReplies((prev) => {
      const next = !prev;
      writeSpeakRepliesPreference(next);
      return next;
    });
  };

  return (
    <section className="tutor-panel" aria-label="Ask the tutor">
      <div className="tutor-panel__header">
        <p className="tutor-panel__context" data-testid="tutor-context-line" title={focus.label}>
          {focus.label}
        </p>
        <button
          type="button"
          className="btn btn--ghost btn--xs tutor-speak-toggle"
          aria-pressed={speakReplies}
          onClick={handleToggleSpeakReplies}
          title="Automatically read new tutor replies aloud"
        >
          {speakReplies ? (
            <Volume2 size={14} aria-hidden="true" />
          ) : (
            <VolumeX size={14} aria-hidden="true" />
          )}
          <span>Speak replies: {speakReplies ? "On" : "Off"}</span>
        </button>
      </div>

      <div className="tutor-panel__messages" role="log" aria-live="polite" aria-label="Tutor chat">
        {messages.length === 0 && !loading ? (
          <div className="tutor-panel__empty">
            <p>Ask anything in English or German — speak with the mic or type below.</p>
          </div>
        ) : null}

        {messages.map((msg) => {
          const ownerId = replyOwnerId(lessonId, msg.id);
          const isSpeaking = audioPlayback.activeId === ownerId;
          const isLoadingAudio = audioPlayback.loadingId === ownerId;

          return (
            <div
              key={msg.id}
              className={`chat-bubble chat-bubble--${msg.role}`}
              data-testid={`chat-message-${msg.role}`}
            >
              {msg.role === "tutor" ? (
                <>
                  <p className="chat-bubble__text">
                    <SpeechCaption markup={msg.text} showGermanSpeakButtons />
                  </p>
                  <div className="chat-bubble__footer">
                    {isSpeaking || isLoadingAudio ? (
                      <button
                        type="button"
                        className="btn btn--ghost btn--xs"
                        aria-pressed="true"
                        onClick={() => {
                          stopAllAudio();
                        }}
                      >
                        <Square size={12} fill="currentColor" aria-hidden="true" />
                        <span>Stop audio</span>
                      </button>
                    ) : (
                      <button
                        type="button"
                        className="btn btn--ghost btn--xs"
                        aria-pressed="false"
                        onClick={() => {
                          onLearnerActivity();
                          void playReplyAudio(msg.id, msg.text);
                        }}
                      >
                        <Volume2 size={13} aria-hidden="true" />
                        <span>Listen</span>
                      </button>
                    )}
                    {msg.audioError ? (
                      <span className="chat-bubble__audio-note">Audio unavailable</span>
                    ) : null}
                  </div>
                </>
              ) : (
                <p className="chat-bubble__text">{msg.text}</p>
              )}
            </div>
          );
        })}

        {loading ? (
          <div
            className="chat-bubble chat-bubble--tutor chat-bubble--typing"
            role="status"
            aria-label="Tutor is thinking"
            data-testid="tutor-typing"
          >
            <span className="typing-dots" aria-hidden="true">
              <span />
              <span />
              <span />
            </span>
            <span className="sr-only">Tutor is thinking…</span>
          </div>
        ) : null}

        {errorState !== null ? (
          <div className="tutor-error" role="alert">
            <p className="tutor-error__message">{errorState.message}</p>
            <button
              type="button"
              className="btn btn--secondary btn--compact"
              onClick={() => {
                void sendQuestion(errorState.failedQuestion, false);
              }}
            >
              <RotateCcw size={14} aria-hidden="true" />
              <span>Retry</span>
            </button>
          </div>
        ) : null}

        <div ref={listEndRef} />
      </div>

      {pendingVoiceSend !== null ? (
        <div className="voice-autosend-bar" role="status" data-testid="voice-autosend-bar">
          <span>Sending spoken question…</span>
          <div className="voice-autosend-bar__actions">
            <button
              type="button"
              className="btn btn--ghost btn--xs"
              onClick={() => {
                cancelPendingVoiceSend();
                inputRef.current?.focus();
              }}
            >
              <X size={13} aria-hidden="true" />
              <span>Cancel</span>
            </button>
            <button
              type="button"
              className="btn btn--primary btn--xs"
              onClick={() => {
                const textToSend = pendingVoiceSend;
                cancelPendingVoiceSend();
                void sendQuestion(textToSend, true);
              }}
            >
              Send now
            </button>
          </div>
        </div>
      ) : null}

      {voiceCapture.status === "listening" || voiceCapture.status === "thinking" ? (
        <p className="tutor-voice-status" role="status" aria-live="polite">
          {voiceCapture.status === "listening"
            ? "Listening — pause when done, or tap mic to finish."
            : "Thinking…"}
        </p>
      ) : null}

      {voiceCapture.error !== null ? (
        <p className="tutor-voice-error" role="status">
          {voiceCapture.error}
        </p>
      ) : null}

      <form className="tutor-composer" onSubmit={handleSubmit}>
        <MicButton
          capture={voiceCapture}
          disabled={loading}
          size="sm"
          idleLabel="Ask by voice"
          listeningLabel="Stop listening"
        />

        <label htmlFor={`tutor-input-${lessonId}`} className="sr-only">
          Ask the tutor a question
        </label>
        <input
          ref={inputRef}
          id={`tutor-input-${lessonId}`}
          type="text"
          className="tutor-composer__input"
          value={input}
          maxLength={MAX_TUTOR_QUESTION_CHARS}
          placeholder={
            voiceCapture.status === "listening"
              ? "Listening…"
              : voiceCapture.status === "thinking"
                ? "Thinking…"
                : "Ask in English or German…"
          }
          onFocus={onLearnerActivity}
          onChange={(event) => {
            cancelPendingVoiceSend();
            if (voiceCapture.error !== null) {
              voiceCapture.clearError();
            }
            onLearnerActivity();
            setInput(event.target.value);
          }}
          disabled={loading}
        />

        <button
          type="submit"
          className="btn btn--primary btn--compact"
          disabled={loading || input.trim().length === 0}
          aria-label="Ask"
        >
          <Send size={15} aria-hidden="true" />
          <span>Ask</span>
        </button>
      </form>

      {ttsUsage !== null && ttsUsage.today.total_chars > 0 ? (
        <div className="tutor-panel__footer" data-testid="tts-usage-footer">
          TTS today: {ttsUsage.today.total_chars.toLocaleString("en-US")} chars
        </div>
      ) : null}
    </section>
  );
}
