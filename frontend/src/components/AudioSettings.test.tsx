import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { createApiClient } from "../api/client";
import { AudioController, supportsOutputDeviceSelection } from "../audio/audioController";
import {
  setSpeechCaptureStarterForTests,
  type SpeechCaptureCallbacks,
} from "../audio/speechCapture";
import { AudioPlaybackProvider } from "../contexts/AudioPlaybackProvider";
import type { AudioSettings } from "../domain/schemas";
import { clearStoredTutorModel, readStoredTutorModel } from "../domain/tutorModel";
import { AudioSettingsButton } from "./AudioSettingsButton";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const option = (value: string, label: string, available = true, billed = false) => ({
  value,
  label,
  available,
  reason: available ? null : `${label} is not set up`,
  billed,
});

function settingsBody(
  overrides: Partial<AudioSettings["current"]> = {},
  ttsAvailable = true,
): AudioSettings {
  return {
    current: {
      stt: "whisper",
      google_persona: "Charon",
      female_persona: "Kore",
      male_persona: "Orus",
      ...overrides,
    },
    options: {
      stt: [option("whisper", "Whisper small"), option("google", "Google Chirp 3", false, true)],
      tts: option("google", "Google Chirp 3 HD", ttsAvailable, true),
      google_personas: [
        { value: "Charon", label: "Charon (male)" },
        { value: "Kore", label: "Kore (female)" },
      ],
      female_personas: [
        { value: "Kore", label: "Kore" },
        { value: "Aoede", label: "Aoede" },
      ],
      male_personas: [
        { value: "Orus", label: "Orus" },
        { value: "Puck", label: "Puck" },
      ],
    },
    stt_switching: null,
    public_mode: false,
    llm: {
      default: "qwen",
      options: [
        { value: "qwen", label: "Qwen 3.8 27B" },
        { value: "gpt", label: "GPT-OSS 120B" },
      ],
    },
  };
}

class FakeAudio {
  static instances: FakeAudio[] = [];
  static failSink = false;
  src: string;
  sinkIds: string[] = [];
  constructor(src: string) {
    this.src = src;
    FakeAudio.instances.push(this);
  }
  addEventListener(): void {
    // events are not needed by these tests
  }
  removeEventListener(): void {
    // events are not needed by these tests
  }
  removeAttribute(): void {
    // the source is not needed by these tests
  }
  play(): Promise<void> {
    return Promise.resolve();
  }
  pause(): void {
    // nothing to stop
  }
  setSinkId(id: string): Promise<void> {
    if (FakeAudio.failSink) {
      return Promise.reject(new Error("NotFoundError"));
    }
    this.sinkIds.push(id);
    return Promise.resolve();
  }
}

function instanceAt(index: number): FakeAudio {
  const instance = FakeAudio.instances[index];
  if (instance === undefined) {
    throw new Error(`No audio element #${String(index)} was created`);
  }
  return instance;
}

const DEVICES: MediaDeviceInfo[] = [
  { kind: "audiooutput", deviceId: "spk1", label: "Laptop speakers", groupId: "g" },
  { kind: "audiooutput", deviceId: "hp1", label: "USB headset", groupId: "g" },
  { kind: "audioinput", deviceId: "mic1", label: "Headset mic", groupId: "g" },
].map((device) => ({ ...device, toJSON: () => device }) as MediaDeviceInfo);

let revokeObjectUrl = vi.fn();

function installMediaDevices(devices: MediaDeviceInfo[]): {
  getUserMedia: ReturnType<typeof vi.fn>;
} {
  const getUserMedia = vi.fn(() =>
    Promise.resolve({ getTracks: () => [{ stop: vi.fn() }] } as unknown as MediaStream),
  );
  Object.defineProperty(navigator, "mediaDevices", {
    configurable: true,
    value: {
      enumerateDevices: vi.fn(() => Promise.resolve(devices)),
      getUserMedia,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    },
  });
  return { getUserMedia };
}

function renderButton(fetchImpl: typeof fetch) {
  const apiClient = createApiClient({ fetchImpl });
  return render(
    <AudioPlaybackProvider apiClient={apiClient}>
      <AudioSettingsButton apiClient={apiClient} />
    </AudioPlaybackProvider>,
  );
}

function openDialog() {
  fireEvent.click(screen.getByRole("button", { name: "Audio & voice settings" }));
}

beforeEach(() => {
  FakeAudio.instances = [];
  FakeAudio.failSink = false;
  vi.stubGlobal("Audio", FakeAudio);
  URL.createObjectURL = vi.fn(() => "blob:x");
  revokeObjectUrl = vi.fn();
  URL.revokeObjectURL = revokeObjectUrl;
  window.localStorage.clear();
  clearStoredTutorModel();
  installMediaDevices(DEVICES);
});

afterEach(() => {
  vi.unstubAllGlobals();
  Reflect.deleteProperty(HTMLMediaElement.prototype, "setSinkId");
  setSpeechCaptureStarterForTests(null);
});

describe("Audio & voice settings dialog", () => {
  it("is read-only for server-saved choices on the public site, with the reason", async () => {
    renderButton(
      vi.fn(() => Promise.resolve(jsonResponse({ ...settingsBody(), public_mode: true }))),
    );
    openDialog();

    expect(await screen.findByRole("radio", { name: /Whisper/ })).toBeDisabled();
    expect(screen.getByLabelText("Female speaker voice")).toBeDisabled();
    expect(screen.getByLabelText("Male speaker voice")).toBeDisabled();
    expect(
      screen.getAllByText("Voice and speech settings are fixed on the public site."),
    ).toHaveLength(2);
    // Choices that stay in this browser remain usable.
    expect(screen.getByLabelText("Test sentence")).toBeEnabled();
  });

  it("shows the options, disables unavailable ones with the reason, and tags Google as billed", async () => {
    renderButton(vi.fn(() => Promise.resolve(jsonResponse(settingsBody()))));
    openDialog();

    const whisper = await screen.findByRole("radio", { name: /Whisper/ });
    expect(whisper).toBeEnabled();
    const google = screen.getByRole("radio", { name: /Google Chirp 3/ });
    expect(google).toBeDisabled();
    expect(screen.getByText("Google Chirp 3 is not set up")).toBeInTheDocument();
    expect(screen.getAllByText("Google · billed").length).toBeGreaterThanOrEqual(2);
    expect(screen.getByLabelText("Test sentence")).toHaveValue(
      "Hund is masculine. {de:Der Hund ist groß.}",
    );
  });

  it("saves a changed engine at once, shows loading, and keeps the server's answer", async () => {
    let finish: (response: Response) => void = () => undefined;
    const fetchImpl = vi.fn((_url: RequestInfo | URL, init?: RequestInit) => {
      if (init?.method === "PUT") {
        return new Promise<Response>((resolve) => {
          finish = resolve;
        });
      }
      return Promise.resolve(jsonResponse(settingsBody()));
    });
    renderButton(fetchImpl);
    openDialog();

    fireEvent.click(await screen.findByRole("radio", { name: /Google Chirp 3/ }));

    expect(await screen.findByText("Loading model…")).toBeInTheDocument();
    const put = fetchImpl.mock.calls.find(([, init]) => init?.method === "PUT");
    expect(put?.[1]?.body).toBe(JSON.stringify({ stt: "google" }));
    finish(jsonResponse(settingsBody({ stt: "google" })));
    await waitFor(() => {
      expect(screen.getByRole("radio", { name: /Google Chirp 3/ })).toBeChecked();
    });
    expect(screen.queryByText("Loading model…")).not.toBeInTheDocument();
  });

  it("shows the server's reason when a change is refused and reloads the settings", async () => {
    const fetchImpl = vi.fn((_url: RequestInfo | URL, init?: RequestInit) =>
      Promise.resolve(
        init?.method === "PUT"
          ? jsonResponse({ detail: "Google credentials file not found" }, 409)
          : jsonResponse(settingsBody()),
      ),
    );
    renderButton(fetchImpl);
    openDialog();

    fireEvent.click(await screen.findByRole("radio", { name: /Google Chirp 3/ }));

    expect(await screen.findByRole("alert")).toHaveTextContent("credentials file not found");
    expect(screen.getByRole("radio", { name: /Whisper/ })).toBeChecked();
  });

  it("offers the Google voices and saves the chosen one", async () => {
    const fetchImpl = vi.fn((_url: RequestInfo | URL, init?: RequestInit) =>
      Promise.resolve(
        jsonResponse(settingsBody(init?.method === "PUT" ? { google_persona: "Kore" } : {})),
      ),
    );
    renderButton(fetchImpl);
    openDialog();

    const persona = await screen.findByLabelText("Voice (English and German)");
    expect(within(persona).getByRole("option", { name: "Kore (female)" })).toBeInTheDocument();
    fireEvent.change(persona, { target: { value: "Kore" } });

    await waitFor(() => {
      const put = fetchImpl.mock.calls.find(([, init]) => init?.method === "PUT");
      expect(put?.[1]?.body).toBe(JSON.stringify({ google_persona: "Kore" }));
    });
  });

  it("saves the dialogue voices of each gender", async () => {
    const fetchImpl = vi.fn((_url: RequestInfo | URL, init?: RequestInit) =>
      Promise.resolve(
        jsonResponse(settingsBody(init?.method === "PUT" ? { male_persona: "Puck" } : {})),
      ),
    );
    renderButton(fetchImpl);
    openDialog();

    const female = await screen.findByLabelText("Female speaker voice");
    expect(female).toHaveValue("Kore");
    expect(within(female).getByRole("option", { name: "Aoede (female)" })).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Male speaker voice"), { target: { value: "Puck" } });

    await waitFor(() => {
      const put = fetchImpl.mock.calls.find(([, init]) => init?.method === "PUT");
      expect(put?.[1]?.body).toBe(JSON.stringify({ male_persona: "Puck" }));
    });
  });

  it("says why spoken lessons are off and disables the voice test when Google is not set up", async () => {
    renderButton(vi.fn(() => Promise.resolve(jsonResponse(settingsBody({}, false)))));
    openDialog();

    expect(
      await screen.findByText(/Spoken lessons are off: Google Chirp 3 HD is not set up/),
    ).toBeInTheDocument();
    expect(screen.getByLabelText("Voice (English and German)")).toBeDisabled();
    const tests = screen.getAllByRole("button", { name: "Test" });
    expect(tests.some((button) => button.hasAttribute("disabled"))).toBe(true);
  });

  it("asks for microphone permission when device names are hidden", async () => {
    const hidden = DEVICES.map(
      (d) => ({ kind: d.kind, deviceId: d.deviceId, label: "" }) as MediaDeviceInfo,
    );
    const { getUserMedia } = installMediaDevices(hidden);
    renderButton(vi.fn(() => Promise.resolve(jsonResponse(settingsBody()))));
    openDialog();

    const buttons = await screen.findAllByRole("button", {
      name: "Allow microphone to see device names",
    });
    fireEvent.click(buttons.at(0) ?? document.body);

    await waitFor(() => {
      expect(getUserMedia).toHaveBeenCalledWith({ audio: true });
    });
  });

  it("hides the output picker when the browser cannot choose an output device", async () => {
    expect(supportsOutputDeviceSelection()).toBe(false);
    renderButton(vi.fn(() => Promise.resolve(jsonResponse(settingsBody()))));
    openDialog();

    expect(
      await screen.findByText("Your browser uses the system output device."),
    ).toBeInTheDocument();
    expect(screen.queryByLabelText("Speakers or headphones")).not.toBeInTheDocument();
  });

  it("plays the test tone on the chosen output device when the browser supports it", async () => {
    Object.defineProperty(HTMLMediaElement.prototype, "setSinkId", {
      configurable: true,
      value: () => Promise.resolve(),
    });
    renderButton(vi.fn(() => Promise.resolve(jsonResponse(settingsBody()))));
    openDialog();

    fireEvent.change(await screen.findByLabelText("Speakers or headphones"), {
      target: { value: "hp1" },
    });
    fireEvent.click(screen.getAllByRole("button", { name: "Test" })[0] ?? document.body);

    await waitFor(() => {
      expect(instanceAt(0).sinkIds).toEqual(["hp1"]);
    });
    expect(window.localStorage.getItem("german-tutor.audio.output-device")).toBe("hp1");
  });

  it("remembers the chosen microphone in this browser only", async () => {
    const fetchImpl = vi.fn(() => Promise.resolve(jsonResponse(settingsBody())));
    renderButton(fetchImpl);
    openDialog();

    fireEvent.change(await screen.findByLabelText("Input device"), { target: { value: "mic1" } });

    expect(window.localStorage.getItem("german-tutor.audio.input-device")).toBe("mic1");
    expect(fetchImpl).toHaveBeenCalledTimes(1); // only the GET; device ids never go to the backend
  });

  it("shows the transcript, backend and latency of the transcribe test", async () => {
    setSpeechCaptureStarterForTests((callbacks: SpeechCaptureCallbacks) => {
      queueMicrotask(() => {
        callbacks.onAutoEnd(new Float32Array(16_000));
      });
      return Promise.resolve({
        stopAndSubmit: () => Promise.resolve(null),
        cancel: () => Promise.resolve(),
      });
    });
    const fetchImpl = vi.fn((url: RequestInfo | URL) =>
      Promise.resolve(
        (typeof url === "string" ? url : "").endsWith("/api/stt")
          ? jsonResponse({
              text: "Ich sehe den Hund.",
              backend: "faster-whisper",
              language: "de",
              duration_s: 1,
              latency_s: 0.8,
            })
          : jsonResponse(settingsBody()),
      ),
    );
    renderButton(fetchImpl);
    openDialog();

    fireEvent.click(await screen.findByRole("button", { name: "Transcribe test" }));

    const result = await screen.findByTestId("stt-test-result");
    expect(result).toHaveTextContent("Ich sehe den Hund.");
    expect(result).toHaveTextContent("faster-whisper · 0.8 s");
  });
});

describe("Output device on the global audio controller", () => {
  let controller: AudioController;

  beforeEach(() => {
    controller = new AudioController();
  });

  afterEach(() => {
    controller.dispose();
  });

  const clip = (id: string) => ({
    id,
    cacheKey: id,
    fetcher: () => Promise.resolve(new Blob(["RIFF"], { type: "audio/wav" })),
  });

  it("sends the playing clip and every later clip to the chosen device", async () => {
    await controller.play(clip("one"));
    const first = instanceAt(0);
    expect(first.sinkIds).toEqual([]); // system default: setSinkId is not touched

    await controller.setOutputDevice("hp1");
    expect(first.sinkIds).toEqual(["hp1"]);

    await controller.play(clip("two"));
    const second = instanceAt(1);
    expect(second.sinkIds).toEqual(["hp1"]);
  });

  it("keeps playing when the device cannot be applied", async () => {
    await controller.setOutputDevice("gone");
    FakeAudio.failSink = true;
    expect(await controller.play(clip("one"))).toBe("playing");
  });

  it("forgets fetched clips when the voice changes", async () => {
    await controller.play(clip("one"));
    controller.clearCache();
    expect(revokeObjectUrl).toHaveBeenCalledWith("blob:x");

    const fetcher = vi.fn(() => Promise.resolve(new Blob(["RIFF"])));
    await controller.play({ id: "one", cacheKey: "one", fetcher });
    expect(fetcher).toHaveBeenCalledTimes(1);
  });

  it("detects setSinkId support on the media element", () => {
    Object.defineProperty(HTMLMediaElement.prototype, "setSinkId", {
      configurable: true,
      value: () => Promise.resolve(),
    });
    expect(supportsOutputDeviceSelection()).toBe(true);
  });
});

describe("Audio & voice settings dialog placement", () => {
  it("is mounted under document.body, not inside the header that contains the button", async () => {
    const apiClient = createApiClient({
      fetchImpl: vi.fn(() => Promise.resolve(jsonResponse(settingsBody()))),
    });
    render(
      <AudioPlaybackProvider apiClient={apiClient}>
        <header className="app-header">
          <nav>
            <AudioSettingsButton apiClient={apiClient} />
          </nav>
        </header>
      </AudioPlaybackProvider>,
    );
    openDialog();

    const dialog = await screen.findByRole("dialog", { name: "Audio & voice settings" });
    expect(dialog.closest("header")).toBeNull();
    expect(dialog.closest("nav")).toBeNull();
    expect(dialog.parentElement?.parentElement).toBe(document.body);
    fireEvent.keyDown(window, { key: "Escape" });
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});

describe("Tutor model picker", () => {
  it("lists the server's models with the default selected and a next-lesson hint", async () => {
    renderButton(vi.fn(() => Promise.resolve(jsonResponse(settingsBody()))));
    openDialog();

    const qwen = await screen.findByRole("radio", { name: /Qwen 3.8 27B/ });
    expect(qwen).toBeChecked();
    expect(screen.getByRole("radio", { name: /GPT-OSS 120B/ })).not.toBeChecked();
    expect(screen.getByText("Applies to the next live lesson you start.")).toBeInTheDocument();
  });

  it("stays usable on the public site and saves the choice in this browser only", async () => {
    const fetchImpl = vi.fn(() =>
      Promise.resolve(jsonResponse({ ...settingsBody(), public_mode: true })),
    );
    renderButton(fetchImpl);
    openDialog();

    const gpt = await screen.findByRole("radio", { name: /GPT-OSS 120B/ });
    expect(gpt).toBeEnabled();
    fireEvent.click(gpt);

    expect(gpt).toBeChecked();
    expect(readStoredTutorModel()).toBe("gpt");
    expect(window.localStorage.getItem("tutor.llmModel")).toBe("gpt");
    expect(fetchImpl).toHaveBeenCalledTimes(1); // nothing is sent to the server
  });

  it("shows the server default when the stored model is no longer offered", async () => {
    window.localStorage.setItem("tutor.llmModel", "retired-model");
    renderButton(vi.fn(() => Promise.resolve(jsonResponse(settingsBody()))));
    openDialog();

    expect(await screen.findByRole("radio", { name: /Qwen 3.8 27B/ })).toBeChecked();
  });

  it("hides the section when the server offers no models", async () => {
    const body = { ...settingsBody(), llm: { default: "", options: [] } };
    renderButton(vi.fn(() => Promise.resolve(jsonResponse(body))));
    openDialog();

    await screen.findByRole("radio", { name: /Whisper/ });
    expect(screen.queryByText("Tutor model")).toBeNull();
  });
});
