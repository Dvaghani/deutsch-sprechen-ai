/**
 * Pure text helpers mirroring backend/app/domain/text.py.
 *
 * Keeps quick-check answer matching in the browser aligned with the backend's
 * `tokenize` and `normalize_answer` functions.
 */

// A word: Unicode letters, marks, digits, or underscore (umlauts and ß included),
// optionally joined by hyphens or straight/curly apostrophes.
const TOKEN_PATTERN = /[\p{L}\p{M}\p{N}_]+(?:[-'\u2019][\p{L}\p{M}\p{N}_]+)*/gu;

/**
 * Unicode case-folding for German/Latin text.
 * Python's `str.casefold()` folds ß (U+00DF) and ẞ (U+1E9E) to "ss",
 * whereas JS `toLowerCase()` keeps "ß".
 */
export function caseFold(text: string): string {
  return text.normalize("NFC").toLowerCase().replaceAll("ß", "ss");
}

/**
 * Lower-cased word tokens of `text`, punctuation dropped, Unicode normalised (NFC) and case-folded.
 * Exact mirror of `backend/app/domain/text.py::tokenize`.
 */
export function tokenize(text: string): readonly string[] {
  const normalized = text.normalize("NFC");
  const matches = normalized.match(TOKEN_PATTERN);
  if (matches === null) {
    return [];
  }
  return matches.map((token) => caseFold(token));
}

/**
 * Key for comparing answers: NFC, case-folded, punctuation dropped, whitespace collapsed.
 * Exact mirror of `backend/app/domain/text.py::normalize_answer`.
 */
export function normalizeAnswer(text: string): string {
  return tokenize(text).join(" ");
}

/**
 * Return the first entry of `expected` whose normalised form equals `answer`, or `null`.
 * Empty/punctuation-only answers never match.
 */
export function matchExpectedAnswer(answer: string, expected: readonly string[]): string | null {
  const normalizedInput = normalizeAnswer(answer);
  if (normalizedInput.length === 0) {
    return null;
  }
  for (const candidate of expected) {
    if (normalizeAnswer(candidate) === normalizedInput) {
      return candidate;
    }
  }
  return null;
}

export interface TextSpan {
  readonly text: string;
  readonly highlighted: boolean;
}

export interface TextTokenChunk {
  readonly text: string;
  readonly isWord: boolean;
  readonly key: string | null;
}

const HAS_LETTER_PATTERN = /\p{L}/u;

/**
 * Split German text into alternating plain chunks and clickable word tokens.
 * Each word token's `key` matches `tokenize()` (NFC + caseFold, including ß -> ss).
 * Pure numeric tokens (e.g. "14") are left non-clickable.
 */
export function splitClickableTokens(text: string): readonly TextTokenChunk[] {
  if (text.length === 0) {
    return [];
  }
  const normalized = text.normalize("NFC");
  const chunks: TextTokenChunk[] = [];
  let cursor = 0;

  for (const match of normalized.matchAll(TOKEN_PATTERN)) {
    const start = match.index;
    const raw = match[0];
    if (start > cursor) {
      chunks.push({ text: normalized.slice(cursor, start), isWord: false, key: null });
    }
    const isWord = HAS_LETTER_PATTERN.test(raw);
    chunks.push({
      text: raw,
      isWord,
      key: isWord ? caseFold(raw) : null,
    });
    cursor = start + raw.length;
  }

  if (cursor < normalized.length) {
    chunks.push({ text: normalized.slice(cursor), isWord: false, key: null });
  }
  return chunks;
}

interface TokenMatch {
  readonly start: number;
  readonly end: number;
  readonly folded: string;
}

/**
 * Split `sentence` into plain and highlighted spans matching any whole-word (or multi-word)
 * phrase in `highlights`, ignoring case and surrounding punctuation.
 */
export function splitHighlightedText(
  sentence: string,
  highlights: readonly string[],
): readonly TextSpan[] {
  if (highlights.length === 0 || sentence.length === 0) {
    return [{ text: sentence, highlighted: false }];
  }

  const normalizedSentence = sentence.normalize("NFC");
  const tokens: TokenMatch[] = [];
  for (const match of normalizedSentence.matchAll(TOKEN_PATTERN)) {
    const start = match.index;
    const raw = match[0];
    tokens.push({
      start,
      end: start + raw.length,
      folded: caseFold(raw),
    });
  }

  if (tokens.length === 0) {
    return [{ text: normalizedSentence, highlighted: false }];
  }

  const ranges: [number, number][] = [];
  for (const phrase of highlights) {
    const wanted = tokenize(phrase);
    if (wanted.length === 0) {
      continue;
    }
    const width = wanted.length;
    for (let i = 0; i <= tokens.length - width; i += 1) {
      let allMatch = true;
      for (let offset = 0; offset < width; offset += 1) {
        if (tokens[i + offset]?.folded !== wanted[offset]) {
          allMatch = false;
          break;
        }
      }
      if (allMatch) {
        const first = tokens[i];
        const last = tokens[i + width - 1];
        if (first !== undefined && last !== undefined) {
          ranges.push([first.start, last.end]);
        }
      }
    }
  }

  if (ranges.length === 0) {
    return [{ text: normalizedSentence, highlighted: false }];
  }

  ranges.sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  const merged: [number, number][] = [];
  for (const range of ranges) {
    const previous = merged[merged.length - 1];
    if (previous !== undefined && range[0] <= previous[1]) {
      previous[1] = Math.max(previous[1], range[1]);
    } else {
      merged.push([range[0], range[1]]);
    }
  }

  const spans: TextSpan[] = [];
  let cursor = 0;
  for (const [start, end] of merged) {
    if (start > cursor) {
      spans.push({ text: normalizedSentence.slice(cursor, start), highlighted: false });
    }
    spans.push({ text: normalizedSentence.slice(start, end), highlighted: true });
    cursor = end;
  }
  if (cursor < normalizedSentence.length) {
    spans.push({ text: normalizedSentence.slice(cursor), highlighted: false });
  }
  return spans;
}

export interface SpokenWordSpan {
  readonly text: string;
  readonly differs: boolean;
}

/**
 * Compare a spoken transcript (`heard`) against the closest `expected` sentence word-by-word
 * (using the same caseFold/tokenize normalization as `normalizeAnswer`), returning display
 * chunks of `heard` with differing words marked gently for soft learner feedback.
 */
export function diffSpokenWords(heard: string, expected: string): readonly SpokenWordSpan[] {
  const chunks = splitClickableTokens(heard);
  if (chunks.length === 0) {
    return [];
  }
  const expectedTokens = tokenize(expected);
  const heardWordIndices: number[] = [];
  const heardTokens: string[] = [];

  chunks.forEach((chunk, index) => {
    if (chunk.isWord && chunk.key !== null) {
      heardWordIndices.push(index);
      heardTokens.push(chunk.key);
    }
  });

  // Compute LCS table between heardTokens and expectedTokens to identify matching positions.
  const rows = heardTokens.length;
  const cols = expectedTokens.length;
  const dp: number[][] = Array.from({ length: rows + 1 }, () =>
    new Array<number>(cols + 1).fill(0),
  );
  for (let i = rows - 1; i >= 0; i -= 1) {
    const row = dp[i];
    const nextRow = dp[i + 1];
    if (row === undefined || nextRow === undefined) {
      continue;
    }
    for (let j = cols - 1; j >= 0; j -= 1) {
      if (heardTokens[i] === expectedTokens[j]) {
        row[j] = (nextRow[j + 1] ?? 0) + 1;
      } else {
        row[j] = Math.max(nextRow[j] ?? 0, row[j + 1] ?? 0);
      }
    }
  }

  const matchedHeardPos = new Set<number>();
  let i = 0;
  let j = 0;
  while (i < rows && j < cols) {
    if (heardTokens[i] === expectedTokens[j]) {
      const chunkIndex = heardWordIndices[i];
      if (chunkIndex !== undefined) {
        matchedHeardPos.add(chunkIndex);
      }
      i += 1;
      j += 1;
    } else if ((dp[i + 1]?.[j] ?? 0) >= (dp[i]?.[j + 1] ?? 0)) {
      i += 1;
    } else {
      j += 1;
    }
  }

  return chunks.map((chunk, index) => ({
    text: chunk.text,
    differs: chunk.isWord && !matchedHeardPos.has(index),
  }));
}
