import type { DialogueLine, DialogueVoice } from "./schemas";

/** Which dialogue voice speaks: a gender and which of the two voices of that gender (0 or 1). */
export interface SayVoice {
  readonly role: DialogueVoice;
  readonly variant: 0 | 1;
}

/**
 * The voice of every speaker of one dialogue. The first distinct speaker of a gender gets variant
 * 0, the second variant 1, and any later one alternates, so two speakers of the same gender
 * always sound different from each other. The server turns a voice into a persona.
 */
export function assignSpeakerVoices(
  lines: readonly Pick<DialogueLine, "speaker" | "voice">[],
): ReadonlyMap<string, SayVoice> {
  const voices = new Map<string, SayVoice>();
  const seen: Record<DialogueVoice, number> = { female: 0, male: 0 };
  for (const { speaker, voice: role } of lines) {
    if (!voices.has(speaker)) {
      voices.set(speaker, { role, variant: seen[role] % 2 === 0 ? 0 : 1 });
      seen[role] += 1;
    }
  }
  return voices;
}

/** Identifies one clip: the narrator's (no voice) or a dialogue voice's. */
export function sayVoiceKey(voice: SayVoice | undefined): string {
  return voice === undefined ? "" : `${voice.role}${String(voice.variant)}:`;
}
