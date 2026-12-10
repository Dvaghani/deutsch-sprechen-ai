import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ComponentProps } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { createApiClient } from "../../api/client";
import { AudioPlaybackProvider } from "../../contexts/AudioPlaybackProvider";
import { DialogueBlockSchema, type DialogueBlock as DialogueBlockData } from "../../domain/schemas";
import { COMPACT_DIALOGUE_MIN_LINES, DialogueBlock } from "./DialogueBlock";

class FakeAudio {
  static instances: FakeAudio[] = [];
  readonly src: string;
  paused = true;
  private readonly listeners = new Map<string, Set<() => void>>();

  constructor(src: string) {
    this.src = src;
    FakeAudio.instances.push(this);
  }

  addEventListener(event: string, listener: () => void) {
    const set = this.listeners.get(event) ?? new Set<() => void>();
    set.add(listener);
    this.listeners.set(event, set);
  }

  removeEventListener(event: string, listener: () => void) {
    this.listeners.get(event)?.delete(listener);
  }

  play(): Promise<void> {
    this.paused = false;
    return Promise.resolve();
  }

  pause(): void {
    this.paused = true;
  }

  emitEnded(): void {
    this.paused = true;
    for (const listener of [...(this.listeners.get("ended") ?? [])]) {
      listener();
    }
  }
}

const BLOCK: DialogueBlockData = DialogueBlockSchema.parse({
  type: "dialogue",
  title_en: "At the café",
  lines: [
    { speaker: "Anna", voice: "female", avatar: "woman", de: "Hallo Ben!", en: "Hi Ben!" },
    { speaker: "Ben", voice: "male", avatar: "man", de: "Hallo Anna!", en: "Hi Anna!" },
    { speaker: "Lea", voice: "female", avatar: "woman", de: "Hallo zusammen!", en: "Hi all!" },
  ],
});

function setup(props: Partial<ComponentProps<typeof DialogueBlock>> = {}) {
  const requested: string[] = [];
  const fetchMock = vi.fn<typeof fetch>((input) => {
    requested.push(
      typeof input === "string" ? input : input instanceof URL ? input.href : input.url,
    );
    return Promise.resolve(
      new Response(new Uint8Array([82, 73, 70, 70]), {
        status: 200,
        headers: { "Content-Type": "audio/wav" },
      }),
    );
  });
  const apiClient = createApiClient({ fetchImpl: fetchMock });
  const view = render(
    <AudioPlaybackProvider apiClient={apiClient}>
      <DialogueBlock block={BLOCK} {...props} />
    </AudioPlaybackProvider>,
  );
  return { requested, ...view };
}

describe("DialogueBlock voices", () => {
  beforeEach(() => {
    FakeAudio.instances = [];
    vi.stubGlobal("Audio", FakeAudio);
    let counter = 0;
    vi.spyOn(URL, "createObjectURL").mockImplementation(() => `blob:audio-${String(++counter)}`);
    vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => undefined);
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("plays a line in its speaker's gender voice, the second woman as the second variant", async () => {
    const { requested } = setup();

    fireEvent.click(screen.getByRole("button", { name: "Play: Hallo Ben!" }));
    await waitFor(() => {
      expect(requested).toHaveLength(1);
    });
    fireEvent.click(screen.getByRole("button", { name: "Play: Hallo Anna!" }));
    await waitFor(() => {
      expect(requested).toHaveLength(2);
    });
    fireEvent.click(screen.getByRole("button", { name: "Play: Hallo zusammen!" }));
    await waitFor(() => {
      expect(requested).toHaveLength(3);
    });

    expect(requested).toEqual([
      "/api/say?lang=de&text=Hallo+Ben%21&voice=female&variant=0",
      "/api/say?lang=de&text=Hallo+Anna%21&voice=male&variant=0",
      "/api/say?lang=de&text=Hallo+zusammen%21&voice=female&variant=1",
    ]);
  });

  it("plays the whole conversation in order, highlights the current line and fetches only on play", async () => {
    const { requested, container } = setup();
    expect(requested).toHaveLength(0);

    fireEvent.click(screen.getByRole("button", { name: "Play conversation" }));
    await waitFor(() => {
      expect(FakeAudio.instances).toHaveLength(1);
    });
    const lines = container.querySelectorAll("li.dialogue-line");
    expect(lines[0]).toHaveAttribute("data-playing", "true");
    expect(lines[1]).toHaveAttribute("data-playing", "false");
    expect(screen.getByRole("button", { name: "Stop conversation" })).toBeInTheDocument();

    act(() => {
      FakeAudio.instances[0]?.emitEnded();
    });
    await waitFor(() => {
      expect(FakeAudio.instances).toHaveLength(2);
    });
    expect(lines[1]).toHaveAttribute("data-playing", "true");
    expect(lines[0]).toHaveAttribute("data-playing", "false");

    act(() => {
      FakeAudio.instances[1]?.emitEnded();
    });
    await waitFor(() => {
      expect(FakeAudio.instances).toHaveLength(3);
    });
    act(() => {
      FakeAudio.instances[2]?.emitEnded();
    });

    expect(requested).toEqual([
      "/api/say?lang=de&text=Hallo+Ben%21&voice=female&variant=0",
      "/api/say?lang=de&text=Hallo+Anna%21&voice=male&variant=0",
      "/api/say?lang=de&text=Hallo+zusammen%21&voice=female&variant=1",
    ]);
    expect(screen.getByRole("button", { name: "Play conversation" })).toBeInTheDocument();
    expect(container.querySelectorAll('[data-playing="true"]')).toHaveLength(0);
  });

  it("stops the conversation with its button, and with Escape", async () => {
    setup();
    fireEvent.click(screen.getByRole("button", { name: "Play conversation" }));
    await waitFor(() => {
      expect(FakeAudio.instances).toHaveLength(1);
    });

    fireEvent.click(screen.getByRole("button", { name: "Stop conversation" }));
    expect(FakeAudio.instances[0]?.paused).toBe(true);
    expect(screen.getByRole("button", { name: "Play conversation" })).toBeInTheDocument();
    act(() => {
      FakeAudio.instances[0]?.emitEnded();
    });
    expect(FakeAudio.instances).toHaveLength(1); // a stopped conversation never continues

    fireEvent.click(screen.getByRole("button", { name: "Play conversation" }));
    await waitFor(() => {
      expect(FakeAudio.instances).toHaveLength(2);
    });
    fireEvent.keyDown(window, { key: "Escape" });
    expect(FakeAudio.instances[1]?.paused).toBe(true);
    expect(screen.getByRole("button", { name: "Play conversation" })).toBeInTheDocument();
  });

  it("stops the conversation when the block leaves the screen", async () => {
    const { unmount } = setup();
    fireEvent.click(screen.getByRole("button", { name: "Play conversation" }));
    await waitFor(() => {
      expect(FakeAudio.instances).toHaveLength(1);
    });

    unmount();

    expect(FakeAudio.instances[0]?.paused).toBe(true);
  });

  it("calls onConversationFinished once after the last line ends, never after Stop", async () => {
    const onFinished = vi.fn();
    setup({ onConversationFinished: onFinished });

    fireEvent.click(screen.getByRole("button", { name: "Play conversation" }));
    for (let index = 0; index < 3; index += 1) {
      await waitFor(() => {
        expect(FakeAudio.instances).toHaveLength(index + 1);
      });
      expect(onFinished).not.toHaveBeenCalled();
      act(() => {
        FakeAudio.instances[index]?.emitEnded();
      });
    }
    expect(onFinished).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByRole("button", { name: "Play conversation" }));
    await waitFor(() => {
      expect(FakeAudio.instances).toHaveLength(4);
    });
    fireEvent.click(screen.getByRole("button", { name: "Stop conversation" }));
    act(() => {
      FakeAudio.instances[3]?.emitEnded();
    });
    expect(FakeAudio.instances).toHaveLength(4);
    expect(onFinished).toHaveBeenCalledTimes(1);
  });

  it("uses the compact layout only for long dialogues in the live stage", () => {
    const longBlock = DialogueBlockSchema.parse({
      ...BLOCK,
      lines: Array.from({ length: COMPACT_DIALOGUE_MIN_LINES }, (_, idx) => ({
        speaker: idx % 2 === 0 ? "Anna" : "Ben",
        voice: idx % 2 === 0 ? "female" : "male",
        avatar: null,
        de: `Satz ${String(idx)}`,
        en: `Line ${String(idx)}`,
      })),
    });
    const { container, unmount } = setup({ block: longBlock, prominentPlay: true });
    expect(container.querySelector(".block-dialogue--compact")).not.toBeNull();
    unmount();

    const slides = setup({ block: longBlock });
    expect(slides.container.querySelector(".block-dialogue--compact")).toBeNull();
    slides.unmount();

    const shortLive = setup({ prominentPlay: true });
    expect(shortLive.container.querySelector(".block-dialogue--compact")).toBeNull();
  });

  it("with prominentPlay shows one labelled button instead of the icon-only one", async () => {
    setup({ prominentPlay: true });
    expect(screen.queryByRole("button", { name: "Play conversation" })).not.toBeInTheDocument();
    const listen = screen.getByRole("button", { name: "Listen to the conversation" });
    expect(listen).toHaveTextContent("Listen to the conversation");

    fireEvent.click(listen);
    await waitFor(() => {
      expect(FakeAudio.instances).toHaveLength(1);
    });
    const stop = screen.getByRole("button", { name: "Stop conversation" });
    expect(stop).toHaveTextContent("Stop");
    expect(stop).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(stop);
    expect(FakeAudio.instances[0]?.paused).toBe(true);
    expect(screen.getByRole("button", { name: "Listen to the conversation" })).toBeInTheDocument();
  });
});
