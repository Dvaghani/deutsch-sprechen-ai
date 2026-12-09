import { describe, expect, it } from "vitest";

import { matchExpectedAnswer, normalizeAnswer, tokenize } from "./text";

describe("normalizeAnswer and tokenize (mirror of backend/app/domain/text.py)", () => {
  it("normalises case, punctuation, and whitespace", () => {
    expect(normalizeAnswer("  Ich   sehe den Hund!  ")).toBe("ich sehe den hund");
    expect(normalizeAnswer("Guten Morgen, Anna?")).toBe("guten morgen anna");
  });

  it("handles German umlauts and NFC/NFD Unicode equivalence", () => {
    const nfc = "Müßige Bären öffnen Türen.";
    const nfd = "Mu\u0308ßige Ba\u0308ren o\u0308ffnen Tu\u0308ren.";
    expect(normalizeAnswer(nfc)).toBe("müssige bären öffnen türen");
    expect(normalizeAnswer(nfd)).toBe(normalizeAnswer(nfc));
  });

  it("case-folds ß and ẞ to ss to match Python str.casefold()", () => {
    expect(normalizeAnswer("Straße")).toBe("strasse");
    expect(normalizeAnswer("STRAẞE")).toBe("strasse");
    expect(normalizeAnswer("Ich heiße Anna.")).toBe(normalizeAnswer("ich heisse anna"));
  });

  it("keeps hyphenated words and apostrophes as single tokens", () => {
    expect(tokenize("Wie geht's in der U-Bahn?")).toEqual(["wie", "geht's", "in", "der", "u-bahn"]);
    expect(tokenize("Wie geht\u2019s?")).toEqual(["wie", "geht\u2019s"]);
  });

  it("returns empty string for empty or punctuation-only input", () => {
    expect(normalizeAnswer("")).toBe("");
    expect(normalizeAnswer("   ... !? ")).toBe("");
    expect(matchExpectedAnswer("!!!", ["Ja."])).toBeNull();
  });

  it("matches any accepted expected variant regardless of case, punctuation or ß", () => {
    const expected = ["Ich heiße Tom.", "Mein Name ist Tom."];
    expect(matchExpectedAnswer("ich heisse tom", expected)).toBe("Ich heiße Tom.");
    expect(matchExpectedAnswer("  MEIN NAME IST TOM! ", expected)).toBe("Mein Name ist Tom.");
    expect(matchExpectedAnswer("Ich bin Tom.", expected)).toBeNull();
  });
});
