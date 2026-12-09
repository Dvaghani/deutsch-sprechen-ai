import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { parseSpeechMarkup, SpeechMarkupError } from "../domain/speechMarkup";
import { SpeechCaption } from "./SpeechCaption";

describe("parseSpeechMarkup and SpeechCaption", () => {
  it("parses mixed English and German segments and strips markup braces", () => {
    const segments = parseSpeechMarkup(
      "Look at this sentence. {de:Ich sehe den Hund.} The dog is the object.",
    );
    expect(segments).toEqual([
      { language: "en", text: "Look at this sentence." },
      { language: "de", text: "Ich sehe den Hund." },
      { language: "en", text: "The dog is the object." },
    ]);
  });

  it("attaches trailing punctuation to the preceding segment and merges adjacent German", () => {
    expect(parseSpeechMarkup("Say {de:Hallo}.")).toEqual([
      { language: "en", text: "Say" },
      { language: "de", text: "Hallo." },
    ]);
    expect(parseSpeechMarkup("{de:der}, {de:den}")).toEqual([{ language: "de", text: "der, den" }]);
  });

  it("throws SpeechMarkupError with character position on malformed markup", () => {
    expect(() => parseSpeechMarkup("Unclosed {de:Hallo")).toThrow(SpeechMarkupError);
    expect(() => parseSpeechMarkup("Stray } brace")).toThrow(SpeechMarkupError);
    expect(() => parseSpeechMarkup("{de:a {de:b}}")).toThrow(SpeechMarkupError);
    try {
      parseSpeechMarkup("ab {fr:x}");
      expect.unreachable("Expected SpeechMarkupError");
    } catch (error) {
      expect(error).toBeInstanceOf(SpeechMarkupError);
      expect((error as SpeechMarkupError).position).toBe(4);
    }
  });

  it("renders captions with German styled differently and no {de:...} braces", () => {
    const { container } = render(
      <SpeechCaption markup="Listen closely. {de:Der Hund. Den Hund.} Notice the ending." />,
    );

    expect(container.textContent).toBe("Listen closely. Der Hund. Den Hund. Notice the ending.");
    expect(container.textContent).not.toContain("{de:");
    expect(container.textContent).not.toContain("}");

    const germanSegment = container.querySelector(".speech-caption__de");
    expect(germanSegment).not.toBeNull();
    expect(germanSegment).toHaveTextContent("Der Hund. Den Hund.");
    expect(germanSegment).toHaveAttribute("lang", "de");
    expect(germanSegment?.querySelectorAll(".de-word")).toHaveLength(4);
    expect(
      container.querySelector(".speech-caption__en")?.querySelectorAll(".de-word"),
    ).toHaveLength(0);
  });

  it("falls back gracefully without crashing on malformed caption strings", () => {
    render(<SpeechCaption markup="Broken {de:text" />);
    expect(screen.getByText("Broken {de:text")).toBeInTheDocument();
  });
});
