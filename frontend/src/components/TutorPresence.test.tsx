import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { TutorPresence } from "./TutorPresence";

function stubReducedMotion(matches: boolean) {
  const listeners = new Set<(event: MediaQueryListEvent) => void>();
  const mql = {
    matches,
    media: "(prefers-reduced-motion: reduce)",
    onchange: null,
    addEventListener: vi.fn((_type: string, fn: (event: MediaQueryListEvent) => void) => {
      listeners.add(fn);
    }),
    removeEventListener: vi.fn((_type: string, fn: (event: MediaQueryListEvent) => void) => {
      listeners.delete(fn);
    }),
    addListener: vi.fn(),
    removeListener: vi.fn(),
    dispatchEvent: vi.fn(() => true),
  } as unknown as MediaQueryList;

  Object.defineProperty(window, "matchMedia", {
    configurable: true,
    writable: true,
    value: vi.fn().mockReturnValue(mql),
  });
  return { mql, listeners };
}

describe("TutorPresence SVG wave-ribbon orb", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    Object.defineProperty(document, "hidden", { configurable: true, value: false });
    Object.defineProperty(window, "matchMedia", {
      configurable: true,
      writable: true,
      value: undefined,
    });
  });

  it("renders the SVG wave-ribbon orb without blur filters, keeps button semantics, and updates paths from real mic level", () => {
    const callbacks = new Map<number, FrameRequestCallback>();
    let nextId = 1;
    const rafSpy = vi.spyOn(window, "requestAnimationFrame").mockImplementation((cb) => {
      const id = nextId++;
      callbacks.set(id, cb);
      return id;
    });
    const cancelSpy = vi.spyOn(window, "cancelAnimationFrame").mockImplementation((id) => {
      callbacks.delete(id);
    });

    const onActivate = vi.fn();
    const { container, rerender, unmount } = render(
      <TutorPresence
        state="listening"
        level={0}
        statusText="Listening… take your time."
        actionLabel="Finish speaking"
        onActivate={onActivate}
      />,
    );

    expect(screen.getByTestId("tutor-presence")).toHaveAttribute("data-state", "listening");
    expect(screen.getByRole("status")).toHaveTextContent("Listening… take your time.");
    const button = screen.getByRole("button", { name: "Finish speaking" });
    fireEvent.click(button);
    expect(onActivate).toHaveBeenCalledTimes(1);

    // No blur filters anywhere in the SVG.
    expect(container.querySelector("filter")).toBeNull();
    const paths = container.querySelectorAll("svg path");
    expect(paths).toHaveLength(3);

    // Run one quiet listening frame.
    const firstCb = [...callbacks.values()][0];
    callbacks.clear();
    firstCb?.(100);
    const halo = container.querySelector("svg circle");
    const quietHaloR = Number(halo?.getAttribute("r") ?? "0");

    // Raise the real mic level to 1.0 and advance > 33ms (30fps gate).
    rerender(
      <TutorPresence
        state="listening"
        level={1}
        statusText="Listening… take your time."
        actionLabel="Finish speaking"
        onActivate={onActivate}
      />,
    );
    const loudCb = [...callbacks.values()][0];
    callbacks.clear();
    loudCb?.(150);
    const loudHaloR = Number(halo?.getAttribute("r") ?? "0");
    expect(loudHaloR).toBeGreaterThan(quietHaloR);

    // Unmount cancels any pending animation frame cleanly.
    unmount();
    expect(rafSpy).toHaveBeenCalled();
    expect(cancelSpy).toHaveBeenCalled();
  });

  it("pauses animation frames when the tab becomes hidden and resumes when visible", () => {
    const callbacks = new Map<number, FrameRequestCallback>();
    let nextId = 1;
    vi.spyOn(window, "requestAnimationFrame").mockImplementation((cb) => {
      const id = nextId++;
      callbacks.set(id, cb);
      return id;
    });
    const cancelSpy = vi.spyOn(window, "cancelAnimationFrame").mockImplementation((id) => {
      callbacks.delete(id);
    });

    const { unmount } = render(
      <TutorPresence
        state="idle"
        level={0}
        statusText="Your turn: tap to talk"
        actionLabel="Talk to the tutor"
        onActivate={() => undefined}
      />,
    );
    expect(callbacks.size).toBe(1);

    Object.defineProperty(document, "hidden", { configurable: true, value: true });
    document.dispatchEvent(new Event("visibilitychange"));
    expect(cancelSpy).toHaveBeenCalled();
    expect(callbacks.size).toBe(0);

    Object.defineProperty(document, "hidden", { configurable: true, value: false });
    document.dispatchEvent(new Event("visibilitychange"));
    expect(callbacks.size).toBe(1);

    unmount();
  });

  it("skips the animation loop when prefers-reduced-motion is enabled", () => {
    stubReducedMotion(true);
    const rafSpy = vi.spyOn(window, "requestAnimationFrame");

    const { container } = render(
      <TutorPresence
        state="speaking"
        level={0}
        statusText="Speaking… tap to interrupt"
        actionLabel="Interrupt and talk"
        onActivate={() => undefined}
      />,
    );

    expect(rafSpy).not.toHaveBeenCalled();
    expect(container.querySelectorAll("svg path")).toHaveLength(3);
  });
});
