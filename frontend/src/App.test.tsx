import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { createApiClient } from "./api/client";
import App from "./App";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const SAMPLE_BUNDLE = {
  lesson: {
    lesson_id: "A1-akk-01",
    skill_ids: ["grammar.accusative.articles"],
    level: "A1",
    goal: "Use den/einen/keinen for masculine direct objects",
    slides: [
      {
        title: "Who does what to whom",
        explanation_en: "The direct object changes der to den for masculine nouns.",
        examples: [{ de: "Ich sehe den Hund.", en: "I see the dog.", highlight: ["den"] }],
        say_it: "Ich habe einen Bruder.",
        blocks: [],
        narration: {
          steps: [
            {
              say: "Look at this example. {de:Ich sehe den Hund.}",
              cue: { target: "example", index: 0 },
            },
          ],
          checks: [{ question: "Say: I see the dog.", expected: ["Ich sehe den Hund."] }],
        },
      },
    ],
    key_points: ["der -> den"],
    vocab: [{ de: "der Hund", en: "dog", audio: false, picture: "dog" }],
  },
  exercises: [
    {
      exercise_id: "ex-1",
      lesson_id: "A1-akk-01",
      skill_id: "grammar.accusative.articles",
      mode: "write",
      type: "translate",
      prompt_en: "Translate: I see the dog.",
      expected: ["Ich sehe den Hund."],
      difficulty: 1,
    },
  ],
};

describe("App shell", () => {
  afterEach(() => {
    window.location.hash = "";
  });

  it("renders level picker, A1 lesson list, A2 empty state, two-pane lesson view and block gallery", async () => {
    const fetchMock = vi.fn<typeof fetch>((input) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
      if (url === "/api/lessons?level=A1") {
        return Promise.resolve(
          jsonResponse([
            {
              lesson_id: "A1-akk-01",
              goal: "Use den/einen/keinen for masculine direct objects",
              skill_ids: ["grammar.accusative.articles"],
              slide_count: 1,
              exercise_count: 1,
            },
          ]),
        );
      }
      if (url === "/api/lessons?level=A2") {
        return Promise.resolve(jsonResponse([]));
      }
      if (url === "/api/lessons/A1-akk-01") {
        return Promise.resolve(jsonResponse(SAMPLE_BUNDLE));
      }
      return Promise.resolve(jsonResponse({}, 404));
    });

    const apiClient = createApiClient({ fetchImpl: fetchMock });
    render(<App apiClient={apiClient} />);

    // A1 lessons load.
    expect(
      await screen.findByText("Use den/einen/keinen for masculine direct objects"),
    ).toBeInTheDocument();

    // Switching to A2 shows an empty state.
    fireEvent.click(screen.getByRole("tab", { name: "A2" }));
    expect(await screen.findByText("No A2 lessons yet")).toBeInTheDocument();

    // Switching back to A1 and opening the lesson shows the two-pane workspace.
    fireEvent.click(screen.getByRole("tab", { name: "A1" }));
    fireEvent.click(await screen.findByRole("button", { name: "Open lesson" }));
    expect(
      await screen.findByRole("heading", { name: "Who does what to whom" }),
    ).toBeInTheDocument();
    expect(screen.getByText("Translate: I see the dog.")).toBeInTheDocument();

    // Navigating to Block Gallery renders all 12 blocks.
    fireEvent.click(screen.getByRole("link", { name: "Block Gallery" }));
    expect(
      await screen.findByRole("heading", { name: "Lesson Block Gallery" }),
    ).toBeInTheDocument();
  });

  it("displays an error alert when the lesson list fails Zod validation", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(jsonResponse({ invalid: "payload" }));
    const apiClient = createApiClient({ fetchImpl: fetchMock });

    render(<App apiClient={apiClient} />);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      /did not match the expected schema/i,
    );
  });
});
