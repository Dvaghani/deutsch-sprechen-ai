/**
 * Pure browser-side 16 kHz mono 16-bit PCM WAV encoder and RMS audio level helper.
 * Silero VAD produces Float32Array samples at 16,000 Hz in [-1, 1].
 */

export const STT_SAMPLE_RATE = 16_000;
const WAV_HEADER_BYTES = 44;
const BYTES_PER_SAMPLE = 2;
const PCM16_MAX = 0x7fff;

function writeAscii(view: DataView, offset: number, text: string): void {
  for (let i = 0; i < text.length; i += 1) {
    view.setUint8(offset + i, text.charCodeAt(i));
  }
}

/**
 * Encode mono Float32 PCM samples in [-1, 1] into a standard 16-bit PCM WAV Blob.
 */
export function encodeWav16kMono(samples: Float32Array, sampleRate = STT_SAMPLE_RATE): Blob {
  const dataLength = samples.length * BYTES_PER_SAMPLE;
  const buffer = new ArrayBuffer(WAV_HEADER_BYTES + dataLength);
  const view = new DataView(buffer);

  // RIFF chunk descriptor
  writeAscii(view, 0, "RIFF");
  view.setUint32(4, 36 + dataLength, true);
  writeAscii(view, 8, "WAVE");

  // fmt sub-chunk
  writeAscii(view, 12, "fmt ");
  view.setUint32(16, 16, true); // PCM header size
  view.setUint16(20, 1, true); // PCM format
  view.setUint16(22, 1, true); // Mono
  view.setUint32(24, sampleRate, true);
  view.setUint32(28, sampleRate * BYTES_PER_SAMPLE, true); // Byte rate
  view.setUint16(32, BYTES_PER_SAMPLE, true); // Block align
  view.setUint16(34, 16, true); // Bits per sample

  // data sub-chunk
  writeAscii(view, 36, "data");
  view.setUint32(40, dataLength, true);

  let offset = WAV_HEADER_BYTES;
  for (const rawSample of samples) {
    const clamped = Math.max(-1, Math.min(1, rawSample));
    const intSample = clamped < 0 ? Math.round(clamped * 0x8000) : Math.round(clamped * PCM16_MAX);
    view.setInt16(offset, intSample, true);
    offset += BYTES_PER_SAMPLE;
  }

  return new Blob([buffer], { type: "audio/wav" });
}

/** Concatenate multiple Float32Array chunks, capped at `maxSamples`. */
export function concatAudioChunks(
  chunks: readonly Float32Array[],
  maxSamples: number,
): Float32Array {
  let total = 0;
  for (const chunk of chunks) {
    total += chunk.length;
    if (total >= maxSamples) {
      total = maxSamples;
      break;
    }
  }
  const out = new Float32Array(total);
  let cursor = 0;
  for (const chunk of chunks) {
    if (cursor >= total) {
      break;
    }
    const remaining = total - cursor;
    const slice = chunk.length > remaining ? chunk.subarray(0, remaining) : chunk;
    out.set(slice, cursor);
    cursor += slice.length;
  }
  return out;
}

/** Normalized RMS audio level in [0, 1] tuned for human speech level meters. */
export function computeRmsLevel(frame: Float32Array): number {
  if (frame.length === 0) {
    return 0;
  }
  let sumSq = 0;
  for (const sample of frame) {
    sumSq += sample * sample;
  }
  const rms = Math.sqrt(sumSq / frame.length);
  // Speech RMS typically sits between 0.01 and 0.25; scale gently into [0, 1].
  return Math.min(1, Math.pow(rms * 5.5, 0.75));
}
