import { Loader2, X } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { createPortal } from "react-dom";

import { ApiError, type ApiClient } from "../../api/client";
import { useAudioPlayback } from "../../contexts/audioPlayback";
import type { AudioChoicesUpdate, AudioSettings } from "../../domain/schemas";
import { useAudioDevices } from "../../hooks/useAudioDevices";
import { MicrophoneSection } from "./MicrophoneSection";
import { OutputSection } from "./OutputSection";
import { TutorModelSection } from "./TutorModelSection";
import { RecognitionSection } from "./RecognitionSection";
import { VoiceSection } from "./VoiceSection";

export interface AudioSettingsDialogProps {
  readonly apiClient: ApiClient;
  readonly onClose: () => void;
}

function describe(error: unknown): string {
  return error instanceof ApiError ? error.message : "Could not reach the tutor backend.";
}

/**
 * Slide-over with the four audio sections. Voice and recognition choices are saved the moment
 * they change (the backend swaps the model); device choices stay in this browser.
 */
export function AudioSettingsDialog({ apiClient, onClose }: AudioSettingsDialogProps) {
  const audio = useAudioPlayback();
  const { clearAudioCache } = audio;
  const devices = useAudioDevices();
  const [settings, setSettings] = useState<AudioSettings | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [switchingStt, setSwitchingStt] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    apiClient.getAudioSettings(controller.signal).then(
      (loaded) => {
        setSettings(loaded);
      },
      (error: unknown) => {
        if (!controller.signal.aborted) {
          setLoadError(describe(error));
        }
      },
    );
    return () => {
      controller.abort();
    };
  }, [apiClient]);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        onClose();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [onClose]);

  const save = useCallback(
    async (update: AudioChoicesUpdate) => {
      setSaving(true);
      setSaveError(null);
      setSwitchingStt(update.stt ?? null);
      try {
        setSettings(await apiClient.updateAudioSettings(update));
        if (update.stt === undefined) {
          // A different voice: nothing of the old one may be replayed from memory.
          clearAudioCache();
        }
      } catch (error) {
        setSaveError(describe(error));
        // Show what is really in effect (and whatever became unavailable).
        await apiClient.getAudioSettings().then(setSettings, () => undefined);
      } finally {
        setSaving(false);
        setSwitchingStt(null);
      }
    },
    [apiClient, clearAudioCache],
  );

  // Rendered into <body>: a header with backdrop-filter would otherwise become the containing
  // block of this position:fixed overlay and clip it to the header's height.
  return createPortal(
    <div
      className="drawer-backdrop"
      role="presentation"
      onClick={(event) => {
        if (event.target === event.currentTarget) {
          onClose();
        }
      }}
    >
      <aside
        className="drawer-panel audio-settings"
        role="dialog"
        aria-modal="true"
        aria-labelledby="audio-settings-title"
      >
        <div className="drawer-panel__header">
          <h2 id="audio-settings-title">Audio &amp; voice settings</h2>
          <button type="button" className="icon-btn" aria-label="Close" onClick={onClose}>
            <X size={16} aria-hidden="true" />
          </button>
        </div>
        <div className="drawer-panel__body">
          <OutputSection devices={devices} />
          <MicrophoneSection apiClient={apiClient} devices={devices} />
          {settings === null ? (
            loadError !== null ? (
              <p className="audio-section__error" role="alert">
                {loadError}
              </p>
            ) : (
              <p className="audio-section__note" role="status">
                <Loader2 size={13} className="icon-spin" aria-hidden="true" /> Loading voices…
              </p>
            )
          ) : (
            <>
              <VoiceSection
                settings={settings}
                busy={saving}
                locked={settings.public_mode}
                onChange={(update) => {
                  void save(update);
                }}
              />
              <TutorModelSection settings={settings} />
              <RecognitionSection
                settings={settings}
                busy={saving}
                locked={settings.public_mode}
                switching={switchingStt}
                onChange={(update) => {
                  void save(update);
                }}
              />
            </>
          )}
          {saveError !== null ? (
            <p className="audio-section__error" role="alert">
              {saveError}
            </p>
          ) : null}
        </div>
      </aside>
    </div>,
    document.body,
  );
}
