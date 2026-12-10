import { describe, expect, it } from "vitest";

import { assignSpeakerVoices, sayVoiceKey } from "./dialogueVoices";

describe("assignSpeakerVoices", () => {
  it("gives the first and second speaker of a gender variants 0 and 1, then alternates", () => {
    const voices = assignSpeakerVoices([
      { speaker: "Anna", voice: "female" },
      { speaker: "Ben", voice: "male" },
      { speaker: "Lea", voice: "female" },
      { speaker: "Anna", voice: "female" },
      { speaker: "Mia", voice: "female" },
      { speaker: "Tom", voice: "male" },
      { speaker: "Max", voice: "male" },
    ]);
    expect(voices.get("Anna")).toEqual({ role: "female", variant: 0 });
    expect(voices.get("Lea")).toEqual({ role: "female", variant: 1 });
    expect(voices.get("Mia")).toEqual({ role: "female", variant: 0 });
    expect(voices.get("Ben")).toEqual({ role: "male", variant: 0 });
    expect(voices.get("Tom")).toEqual({ role: "male", variant: 1 });
    expect(voices.get("Max")).toEqual({ role: "male", variant: 0 });
  });

  it("keeps a speaker's voice across all of their lines", () => {
    const voices = assignSpeakerVoices([
      { speaker: "A", voice: "male" },
      { speaker: "B", voice: "male" },
      { speaker: "A", voice: "male" },
    ]);
    expect(voices.size).toBe(2);
    expect(voices.get("A")?.variant).toBe(0);
  });
});

describe("sayVoiceKey", () => {
  it("is empty for the narrator and distinct per dialogue voice", () => {
    expect(sayVoiceKey(undefined)).toBe("");
    expect(sayVoiceKey({ role: "female", variant: 1 })).not.toBe(
      sayVoiceKey({ role: "female", variant: 0 }),
    );
  });
});
