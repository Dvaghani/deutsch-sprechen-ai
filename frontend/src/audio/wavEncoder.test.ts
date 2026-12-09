import { describe, expect, it } from "vitest";

import { diffSpokenWords } from "../domain/text";
import {
  computeRmsLevel,
  concatAudioChunks,
  encodeWav16kMono,
  STT_SAMPLE_RATE,
} from "./wavEncoder";

describe("encodeWav16kMono", () => {
  it("writes a valid 16 kHz mono 16-bit PCM WAV header and clipped samples", async () => {
    const samples = new Float32Array([0, 0.5, -0.5, 1.5, -1.5]);
    const blob = encodeWav16kMono(samples);

    expect(blob.type).toBe("audio/wav");
    expect(blob.size).toBe(44 + samples.length * 2);

    const bytes = new Uint8Array(await blob.arrayBuffer());
    const view = new DataView(bytes.buffer);
    const ascii = (start: number, len: number) =>
      String.fromCharCode(...bytes.slice(start, start + len));

    expect(ascii(0, 4)).toBe("RIFF");
    expect(ascii(8, 4)).toBe("WAVE");
    expect(ascii(12, 4)).toBe("fmt ");
    expect(ascii(36, 4)).toBe("data");
    expect(view.getUint16(20, true)).toBe(1); // PCM
    expect(view.getUint16(22, true)).toBe(1); // Mono
    expect(view.getUint32(24, true)).toBe(STT_SAMPLE_RATE);
    expect(view.getUint16(34, true)).toBe(16); // 16-bit
    expect(view.getUint32(40, true)).toBe(samples.length * 2);

    // Clamped extremes: +1.5 -> +32767, -1.5 -> -32768
    expect(view.getInt16(44, true)).toBe(0);
    expect(view.getInt16(50, true)).toBe(32767);
    expect(view.getInt16(52, true)).toBe(-32768);
  });

  it("concatenates audio chunks up to maxSamples and computes RMS level", () => {
    const combined = concatAudioChunks(
      [new Float32Array([0.1, 0.2]), new Float32Array([0.3, 0.4, 0.5])],
      4,
    );
    expect(Array.from(combined).map((n) => Number(n.toFixed(1)))).toEqual([0.1, 0.2, 0.3, 0.4]);
    expect(computeRmsLevel(new Float32Array([0, 0, 0]))).toBe(0);
    expect(computeRmsLevel(new Float32Array([0.15, -0.15, 0.15, -0.15]))).toBeGreaterThan(0.5);
  });
});

describe("diffSpokenWords", () => {
  it("highlights only differing words using case-folded matching", () => {
    const spans = diffSpokenWords("Ich habe ein Hund.", "Ich habe einen Hund.");
    const differing = spans.filter((s) => s.differs).map((s) => s.text);
    expect(differing).toEqual(["ein"]);
  });

  it("marks nothing as differing when normalized tokens match", () => {
    const spans = diffSpokenWords("ich sehe den hund", "Ich sehe den Hund.");
    expect(spans.every((s) => !s.differs)).toBe(true);
  });
});
