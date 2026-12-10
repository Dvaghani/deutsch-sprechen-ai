/**
 * Single global audio controller — the ONLY module in the app that creates or plays HTMLAudioElement.
 *
 * Guarantees:
 * - At most one active audio clip (or in-flight audio fetch) at any time.
 * - Every play request receives a monotonic generation token and an AbortController.
 * - `stop()` aborts in-flight fetches, pauses and releases the active audio element, and increments
 *   the generation token so a fetch or play() promise that resolves late can NEVER start playing.
 * - Session-scoped object-URL cache so replaying any clip never hits the server twice.
 */

export type AudioPlayOutcome = "playing" | "stopped" | "aborted" | "error";

export interface AudioPlayRequest {
  /** Logical identifier of this clip (e.g. "narration:A1-akk-01:0:1", "say:de:der Hund", "tutor-reply:..."). */
  readonly id: string;
  /** Session cache key for the fetched audio Blob. */
  readonly cacheKey: string;
  /** Fetches the audio Blob; must respect `signal`. */
  readonly fetcher: (signal: AbortSignal) => Promise<Blob>;
  /** Optional direct URL fallback when `URL.createObjectURL` is unavailable (e.g. minimal jsdom tests). */
  readonly fallbackDirectUrl?: string;
  /** If true and `id` is already playing or loading, stop playback instead of restarting. */
  readonly toggleIfActive?: boolean;
  /** Called if playback finishes naturally (never called when stopped or superseded). */
  readonly onEnded?: () => void;
  /** Called if fetching or playback fails while this request is still current. */
  readonly onError?: () => void;
}

export interface AudioControllerSnapshot {
  readonly activeId: string | null;
  readonly loadingId: string | null;
  readonly isAnyActive: boolean;
  readonly usageVersion: number;
}

/** `setSinkId` is not in every browser (nor in every TypeScript DOM lib), so it is optional here. */
type SinkAudio = HTMLAudioElement & { setSinkId?: (sinkId: string) => Promise<void> };

/** True when the browser can send audio to a chosen output device (Chromium; not Firefox/Safari). */
export function supportsOutputDeviceSelection(): boolean {
  return typeof HTMLMediaElement !== "undefined" && "setSinkId" in HTMLMediaElement.prototype;
}

async function applySinkId(audio: HTMLAudioElement, deviceId: string): Promise<void> {
  const sinkAudio = audio as SinkAudio;
  if (typeof sinkAudio.setSinkId !== "function") {
    return;
  }
  try {
    await sinkAudio.setSinkId(deviceId);
  } catch {
    // The device vanished or is not allowed: keep playing on whatever the element uses.
  }
}

function releaseAudioElement(audio: HTMLAudioElement): void {
  try {
    audio.pause();
  } catch {
    // Ignore pause errors on partially initialized elements.
  }
  try {
    if (typeof audio.removeAttribute === "function") {
      audio.removeAttribute("src");
    }
  } catch {
    // Minimal test stubs may not implement removeAttribute.
  }
  try {
    if (typeof audio.load === "function") {
      audio.load();
    }
  } catch {
    // jsdom does not implement HTMLMediaElement.prototype.load.
  }
}

export class AudioController {
  private generation = 0;
  private activeAudio: HTMLAudioElement | null = null;
  private activeAbort: AbortController | null = null;
  private activeCleanup: (() => void) | null = null;
  private activeId: string | null = null;
  private loadingId: string | null = null;
  private usageVersion = 0;
  private disposed = false;
  private outputDeviceId = "";

  private readonly objectUrls = new Map<string, string>();
  private readonly listeners = new Set<() => void>();
  private cachedSnapshot: AudioControllerSnapshot = {
    activeId: null,
    loadingId: null,
    isAnyActive: false,
    usageVersion: 0,
  };

  subscribe = (listener: () => void): (() => void) => {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  };

  getSnapshot = (): AudioControllerSnapshot => {
    return this.cachedSnapshot;
  };

  private emit(): void {
    const next: AudioControllerSnapshot = {
      activeId: this.activeId,
      loadingId: this.loadingId,
      isAnyActive: this.activeId !== null || this.loadingId !== null,
      usageVersion: this.usageVersion,
    };
    if (
      next.activeId === this.cachedSnapshot.activeId &&
      next.loadingId === this.cachedSnapshot.loadingId &&
      next.usageVersion === this.cachedSnapshot.usageVersion
    ) {
      return;
    }
    this.cachedSnapshot = next;
    for (const listener of [...this.listeners]) {
      listener();
    }
  }

  /**
   * Immediately stop any active audio, abort any in-flight fetch, release the HTMLAudioElement,
   * and invalidate the generation token so nothing pending can start playing.
   */
  stop = (): void => {
    this.generation += 1;

    const abort = this.activeAbort;
    this.activeAbort = null;
    abort?.abort();

    const cleanup = this.activeCleanup;
    this.activeCleanup = null;
    cleanup?.();

    const audio = this.activeAudio;
    this.activeAudio = null;
    if (audio !== null) {
      releaseAudioElement(audio);
    }

    this.activeId = null;
    this.loadingId = null;
    this.emit();
  };

  /**
   * Choose the output device ("" = system default). Applies to the clip playing right now and
   * to every clip played afterwards.
   */
  setOutputDevice = async (deviceId: string): Promise<void> => {
    this.outputDeviceId = deviceId;
    const audio = this.activeAudio;
    if (audio !== null) {
      await applySinkId(audio, deviceId);
    }
  };

  /**
   * Forget every fetched clip (e.g. after the voice changed, so nothing of the old voice is
   * replayed). Stops playback first because the active clip may be one of them.
   */
  clearCache = (): void => {
    this.stop();
    if (typeof URL.revokeObjectURL === "function") {
      for (const url of this.objectUrls.values()) {
        URL.revokeObjectURL(url);
      }
    }
    this.objectUrls.clear();
  };

  /** Drop one fetched clip and revoke its object URL (e.g. a replaced recording of the learner). */
  forget = (cacheKey: string): void => {
    const url = this.objectUrls.get(cacheKey);
    if (url === undefined) {
      return;
    }
    this.objectUrls.delete(cacheKey);
    if (typeof URL.revokeObjectURL === "function") {
      URL.revokeObjectURL(url);
    }
  };

  private isStale(token: number, signal?: AbortSignal): boolean {
    return this.disposed || token !== this.generation || signal?.aborted === true;
  }

  /**
   * Play an audio clip exclusively. Always stops any previous audio or in-flight fetch first.
   */
  play = async (request: AudioPlayRequest): Promise<AudioPlayOutcome> => {
    if (this.disposed) {
      return "aborted";
    }

    if (
      request.toggleIfActive === true &&
      (this.activeId === request.id || this.loadingId === request.id)
    ) {
      this.stop();
      return "stopped";
    }

    this.stop();
    const token = this.generation;
    const abort = new AbortController();
    this.activeAbort = abort;
    this.loadingId = request.id;
    this.emit();

    let audioSrc: string;
    try {
      if (typeof URL.createObjectURL === "function") {
        const cached = this.objectUrls.get(request.cacheKey);
        if (cached !== undefined) {
          audioSrc = cached;
        } else {
          const blob = await request.fetcher(abort.signal);
          if (this.isStale(token, abort.signal)) {
            return "aborted";
          }
          const existing = this.objectUrls.get(request.cacheKey);
          if (existing !== undefined) {
            audioSrc = existing;
          } else {
            audioSrc = URL.createObjectURL(blob);
            this.objectUrls.set(request.cacheKey, audioSrc);
            this.usageVersion += 1;
          }
        }
      } else if (request.fallbackDirectUrl !== undefined) {
        audioSrc = request.fallbackDirectUrl;
      } else {
        throw new Error("Audio playback URL unavailable");
      }
    } catch (error) {
      if (
        this.isStale(token, abort.signal) ||
        (error instanceof Error && error.name === "AbortError")
      ) {
        return "aborted";
      }
      this.activeAbort = null;
      this.loadingId = null;
      this.emit();
      request.onError?.();
      return "error";
    }

    if (this.isStale(token, abort.signal)) {
      return "aborted";
    }

    this.activeAbort = null;

    let audio: HTMLAudioElement;
    try {
      audio = new Audio(audioSrc);
    } catch {
      if (!this.isStale(token)) {
        this.loadingId = null;
        this.emit();
        request.onError?.();
      }
      return "error";
    }

    let settled = false;
    const detach = () => {
      if (settled) {
        return;
      }
      settled = true;
      audio.removeEventListener("ended", onEnded);
      audio.removeEventListener("error", onError);
    };

    const finishCurrent = (callback?: () => void) => {
      if (this.isStale(token) || settled) {
        return;
      }
      detach();
      this.activeCleanup = null;
      if (this.activeAudio === audio) {
        this.activeAudio = null;
      }
      releaseAudioElement(audio);
      this.activeId = null;
      this.loadingId = null;
      this.emit();
      callback?.();
    };

    const onEnded = () => {
      finishCurrent(request.onEnded);
    };

    const onError = () => {
      finishCurrent(request.onError);
    };

    audio.addEventListener("ended", onEnded);
    audio.addEventListener("error", onError);

    this.activeAudio = audio;
    this.activeCleanup = detach;
    this.loadingId = null;
    this.activeId = request.id;
    this.emit();

    try {
      if (this.outputDeviceId !== "") {
        await applySinkId(audio, this.outputDeviceId);
        if (this.isStale(token)) {
          detach();
          releaseAudioElement(audio);
          return "aborted";
        }
      }
      const playResult: unknown = audio.play();
      if (
        playResult !== null &&
        typeof playResult === "object" &&
        "then" in playResult &&
        typeof playResult.then === "function"
      ) {
        await (playResult as Promise<void>);
      }
      // If stop() or a newer play() ran while audio.play() was resolving, immediately silence it.
      if (this.isStale(token)) {
        detach();
        releaseAudioElement(audio);
        return "aborted";
      }
      return "playing";
    } catch {
      if (this.isStale(token)) {
        detach();
        releaseAudioElement(audio);
        return "aborted";
      }
      finishCurrent(request.onError);
      return "error";
    }
  };

  /** Stop playback, revoke all cached object URLs, and mark disposed. */
  dispose = (): void => {
    this.disposed = true;
    this.stop();
    if (typeof URL.revokeObjectURL === "function") {
      for (const url of this.objectUrls.values()) {
        URL.revokeObjectURL(url);
      }
    }
    this.objectUrls.clear();
    this.listeners.clear();
  };
}
