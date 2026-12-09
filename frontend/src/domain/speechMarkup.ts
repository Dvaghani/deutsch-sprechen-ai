/**
 * Spoken-text markup parser mirroring backend/app/domain/speech_markup.py.
 *
 * English is the default; German goes inside `{de:...}`.
 */

export type SpeechLanguage = "de" | "en";

export const SPEECH_LANGUAGES: readonly SpeechLanguage[] = ["de", "en"];
export const DEFAULT_LANGUAGE: SpeechLanguage = "en";

const OPEN_BRACE = "{";
const CLOSE_BRACE = "}";
const TAG_END = ":";
const ALNUM_PATTERN = /[\p{L}\p{N}]/u;

export class SpeechMarkupError extends Error {
  readonly position: number;

  constructor(message: string, position: number) {
    super(`${message} (at character ${String(position)})`);
    this.name = "SpeechMarkupError";
    this.position = position;
  }
}

export interface SpeechSegment {
  readonly language: SpeechLanguage;
  readonly text: string;
}

function asLanguage(tag: string, position: number): SpeechLanguage {
  if (tag === "de" || tag === "en") {
    return tag;
  }
  throw new SpeechMarkupError(`Unknown language tag '${tag}'`, position);
}

function parseTag(markup: string, openIndex: number): [SpeechLanguage, string, number] {
  const tagEnd = markup.indexOf(TAG_END, openIndex + 1);
  const close = markup.indexOf(CLOSE_BRACE, openIndex + 1);
  if (close === -1) {
    throw new SpeechMarkupError("Unclosed '{'", openIndex);
  }
  if (tagEnd === -1 || tagEnd > close) {
    throw new SpeechMarkupError("Expected '{language:text}'", openIndex);
  }
  const tag = markup.slice(openIndex + 1, tagEnd);
  const nestedInTag = tag.indexOf(OPEN_BRACE);
  if (nestedInTag !== -1) {
    throw new SpeechMarkupError("Nested '{' is not allowed", openIndex + 1 + nestedInTag);
  }
  const language = asLanguage(tag, openIndex + 1);
  const body = markup.slice(tagEnd + 1, close);
  const nestedInBody = body.indexOf(OPEN_BRACE);
  if (nestedInBody !== -1) {
    throw new SpeechMarkupError("Nested '{' is not allowed", tagEnd + 1 + nestedInBody);
  }
  return [language, body, close + 1];
}

function splitPieces(markup: string): readonly [SpeechLanguage, string][] {
  const pieces: [SpeechLanguage, string][] = [];
  let index = 0;
  let plainStart = 0;

  while (index < markup.length) {
    const char = markup[index];
    if (char === CLOSE_BRACE) {
      throw new SpeechMarkupError("Unmatched '}'", index);
    }
    if (char !== OPEN_BRACE) {
      index += 1;
      continue;
    }
    pieces.push([DEFAULT_LANGUAGE, markup.slice(plainStart, index)]);
    const [language, body, nextIndex] = parseTag(markup, index);
    pieces.push([language, body]);
    index = nextIndex;
    plainStart = index;
  }

  pieces.push([DEFAULT_LANGUAGE, markup.slice(plainStart)]);
  return pieces;
}

function splitLeadingGlue(text: string): [string, string] {
  const match = ALNUM_PATTERN.exec(text);
  const start = match?.index ?? text.length;
  const glue = text.slice(0, start).replaceAll(" ", "");
  return [glue, text.slice(start)];
}

function collapseWhitespace(text: string): string {
  return text.trim().replace(/\s+/g, " ");
}

/**
 * Parse `{de:...}` speech markup into ordered language segments.
 * Mirrors `backend/app/domain/speech_markup.py::parse_speech_markup`.
 */
export function parseSpeechMarkup(markup: string): readonly SpeechSegment[] {
  const merged: { language: SpeechLanguage; text: string }[] = [];

  for (const [language, raw] of splitPieces(markup)) {
    const [glue, text] = splitLeadingGlue(collapseWhitespace(raw));
    const last = merged[merged.length - 1];
    if (glue.length > 0 && last !== undefined) {
      last.text += glue;
    }
    if (text.length === 0) {
      continue;
    }
    if (last?.language === language) {
      last.text = `${last.text} ${text}`;
    } else {
      merged.push({ language, text });
    }
  }

  return merged;
}
