/**
 * Built-in German grammar data and diff utilities used by block components.
 *
 * Keeping grammar tables and sentence diffs in pure domain functions keeps
 * block components small, deterministic, and easy to test.
 */

import type { Article, ArticleRow, Case, Gender } from "./schemas";

export const ARTICLE_TABLE_DATA: Readonly<
  Record<Case, Readonly<Record<ArticleRow, Readonly<Record<Gender, string>>>>>
> = {
  nominative: {
    definite: { masculine: "der", feminine: "die", neuter: "das", plural: "die" },
    indefinite: { masculine: "ein", feminine: "eine", neuter: "ein", plural: "—" },
    negative: { masculine: "kein", feminine: "keine", neuter: "kein", plural: "keine" },
    possessive_mein: { masculine: "mein", feminine: "meine", neuter: "mein", plural: "meine" },
  },
  accusative: {
    definite: { masculine: "den", feminine: "die", neuter: "das", plural: "die" },
    indefinite: { masculine: "einen", feminine: "eine", neuter: "ein", plural: "—" },
    negative: { masculine: "keinen", feminine: "keine", neuter: "kein", plural: "keine" },
    possessive_mein: { masculine: "meinen", feminine: "meine", neuter: "mein", plural: "meine" },
  },
  dative: {
    definite: { masculine: "dem", feminine: "der", neuter: "dem", plural: "den" },
    indefinite: { masculine: "einem", feminine: "einer", neuter: "einem", plural: "—" },
    negative: { masculine: "keinem", feminine: "keiner", neuter: "keinem", plural: "keinen" },
    possessive_mein: {
      masculine: "meinem",
      feminine: "meiner",
      neuter: "meinem",
      plural: "meinen",
    },
  },
};

export const CASE_LABELS: Readonly<Record<Case, string>> = {
  nominative: "Nominative",
  accusative: "Accusative",
  dative: "Dative",
};

export const GENDER_LABELS: Readonly<Record<Gender, string>> = {
  masculine: "Masculine",
  feminine: "Feminine",
  neuter: "Neuter",
  plural: "Plural",
};

export const ARTICLE_ROW_LABELS: Readonly<Record<ArticleRow, string>> = {
  definite: "Definite (the)",
  indefinite: "Indefinite (a)",
  negative: "Negative (no)",
  possessive_mein: "Possessive (my)",
};

/**
 * Infer a noun's leading nominative article (`der`, `die`, `das`) for gender colour coding.
 */
export function detectLeadingArticle(germanText: string): Article | null {
  const firstWord = germanText.trim().split(/\s+/)[0]?.toLowerCase();
  if (firstWord === "der" || firstWord === "die" || firstWord === "das") {
    return firstWord;
  }
  return null;
}

export type DiffPartKind = "same" | "removed" | "added";

export interface DiffPart {
  readonly kind: DiffPartKind;
  readonly text: string;
}

/**
 * Compute a word-level diff between `before` and `after` using LCS.
 * Returns separate token runs for the before view (`same`/`removed`)
 * and after view (`same`/`added`).
 */
export function computeSentenceDiff(
  before: string,
  after: string,
): {
  readonly beforeParts: readonly DiffPart[];
  readonly afterParts: readonly DiffPart[];
} {
  const a = before.trim().split(/\s+/).filter(Boolean);
  const b = after.trim().split(/\s+/).filter(Boolean);
  const rows = a.length + 1;
  const cols = b.length + 1;

  const dp: number[][] = Array.from({ length: rows }, () => Array.from({ length: cols }, () => 0));

  for (let i = a.length - 1; i >= 0; i -= 1) {
    for (let j = b.length - 1; j >= 0; j -= 1) {
      const row = dp[i];
      const nextRow = dp[i + 1];
      if (row === undefined || nextRow === undefined) {
        continue;
      }
      if (a[i] === b[j]) {
        row[j] = (nextRow[j + 1] ?? 0) + 1;
      } else {
        row[j] = Math.max(nextRow[j] ?? 0, row[j + 1] ?? 0);
      }
    }
  }

  const beforeParts: DiffPart[] = [];
  const afterParts: DiffPart[] = [];
  let i = 0;
  let j = 0;

  while (i < a.length && j < b.length) {
    const wordA = a[i];
    const wordB = b[j];
    if (wordA !== undefined && wordA === wordB) {
      beforeParts.push({ kind: "same", text: wordA });
      afterParts.push({ kind: "same", text: wordB });
      i += 1;
      j += 1;
    } else if ((dp[i + 1]?.[j] ?? 0) >= (dp[i]?.[j + 1] ?? 0)) {
      if (wordA !== undefined) {
        beforeParts.push({ kind: "removed", text: wordA });
      }
      i += 1;
    } else {
      if (wordB !== undefined) {
        afterParts.push({ kind: "added", text: wordB });
      }
      j += 1;
    }
  }

  while (i < a.length) {
    const wordA = a[i];
    if (wordA !== undefined) {
      beforeParts.push({ kind: "removed", text: wordA });
    }
    i += 1;
  }

  while (j < b.length) {
    const wordB = b[j];
    if (wordB !== undefined) {
      afterParts.push({ kind: "added", text: wordB });
    }
    j += 1;
  }

  return { beforeParts, afterParts };
}
