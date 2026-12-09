import { createContext, useContext } from "react";

import type { Lexicon, LexiconEntry } from "../domain/schemas";
import { tokenize } from "../domain/text";

export interface LexiconMatch {
  readonly entry: LexiconEntry;
  readonly formNote: string | null;
}

export interface LexiconLookupResult {
  readonly surface: string;
  readonly key: string;
  readonly matches: readonly LexiconMatch[];
}

export interface ActiveWordPopup {
  readonly word: string;
  readonly anchorEl: HTMLElement;
}

export interface LexiconContextValue {
  readonly lexicon: Lexicon | null;
  readonly activePopup: ActiveWordPopup | null;
  readonly canAskTutor: boolean;
  readonly lookupWord: (rawWord: string) => LexiconLookupResult;
  readonly openWord: (rawWord: string, anchorEl: HTMLElement) => void;
  readonly closePopup: () => void;
  readonly registerAskTutor: (handler: ((question: string) => void) | null) => void;
  readonly askTutorAboutWord: (rawWord: string) => void;
}

export function lookupLexiconWord(lexicon: Lexicon | null, rawWord: string): LexiconLookupResult {
  const tokens = tokenize(rawWord);
  const key = tokens[0] ?? "";
  if (lexicon === null || key.length === 0) {
    return { surface: rawWord, key, matches: [] };
  }
  const links = lexicon.forms[key];
  if (links === undefined || links.length === 0) {
    return { surface: rawWord, key, matches: [] };
  }
  const matches: LexiconMatch[] = [];
  for (const link of links) {
    const entry = lexicon.entries[link.lemma_id];
    if (entry !== undefined) {
      matches.push({ entry, formNote: link.note_en });
    }
  }
  return { surface: rawWord, key, matches };
}

export function speakableLemmaText(entry: LexiconEntry): string {
  if ((entry.pos === "noun" || entry.pos === "proper_noun") && entry.gender !== null) {
    const article = entry.gender === "m" ? "der" : entry.gender === "n" ? "das" : "die";
    return `${article} ${entry.lemma}`;
  }
  return entry.lemma;
}

const NOOP_CONTEXT: LexiconContextValue = {
  lexicon: null,
  activePopup: null,
  canAskTutor: false,
  lookupWord: (rawWord) => lookupLexiconWord(null, rawWord),
  openWord: () => undefined,
  closePopup: () => undefined,
  registerAskTutor: () => undefined,
  askTutorAboutWord: () => undefined,
};

export const LexiconContext = createContext<LexiconContextValue>(NOOP_CONTEXT);

export function useLexicon(): LexiconContextValue {
  return useContext(LexiconContext);
}
