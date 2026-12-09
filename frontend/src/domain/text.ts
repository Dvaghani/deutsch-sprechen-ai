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
