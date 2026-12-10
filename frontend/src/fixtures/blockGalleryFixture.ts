/**
 * Typed realistic fixture data for every block type in content/BLOCKS.md,
 * used by the #/gallery preview page and block tests.
 */

import type { Block } from "../domain/schemas";

export interface BlockGalleryEntry {
  readonly id: string;
  readonly title: string;
  readonly description: string;
  readonly block: Block;
}

export const BLOCK_GALLERY_ENTRIES: readonly BlockGalleryEntry[] = [
  {
    id: "noun_card",
    title: "noun_card",
    description: "Gender-coloured single noun card with article, plural and picture.",
    block: {
      type: "noun_card",
      noun: "Hund",
      article: "der",
      plural: "Hunde",
      en: "dog",
      picture: "dog",
    },
  },
  {
    id: "vocab_grid",
    title: "vocab_grid",
    description: "Themed grid of picture cards with consistent gender colour accents.",
    block: {
      type: "vocab_grid",
      title_en: "Everyday nouns",
      items: [
        { de: "der Hund", en: "dog", picture: "dog" },
        { de: "die Katze", en: "cat", picture: "cat" },
        { de: "das Haus", en: "house", picture: "house" },
        { de: "das Brot", en: "bread", picture: "bread" },
      ],
    },
  },
  {
    id: "picture_scene",
    title: "picture_scene",
    description: "Scene of 1–8 pictures for storytelling or describe-picture drills.",
    block: {
      type: "picture_scene",
      pictures: [
        { picture: "dog", label_de: "der Hund" },
        { picture: "house", label_de: null },
        { picture: "red_apple", label_de: "der Apfel" },
      ],
      caption_en: "Describe who is at the house and what you see.",
    },
  },
  {
    id: "article_table",
    title: "article_table",
    description: "Computed German article table with cells changed from nominative highlighted.",
    block: {
      type: "article_table",
      case: "accusative",
      columns: ["masculine", "feminine", "neuter", "plural"],
      rows: ["definite", "indefinite", "negative", "possessive_mein"],
      highlight_changes_from: "nominative",
    },
  },
  {
    id: "transform",
    title: "transform",
    description: "Word-level diff highlighting how a sentence changes from before to after.",
    block: {
      type: "transform",
      before: "Ich sehe der Hund.",
      after: "Ich sehe den Hund.",
      label_en: "Masculine direct object: der becomes den",
    },
  },
  {
    id: "word_order",
    title: "word_order",
    description: "Colour-coded sentence slots highlighting the verb in position 2.",
    block: {
      type: "word_order",
      tokens: [
        { text: "Morgen", role: "time" },
        { text: "fahre", role: "verb" },
        { text: "ich", role: "subject" },
        { text: "nach Berlin", role: "place" },
      ],
      highlight_position: 2,
      caption_en: "The conjugated verb always stays in slot 2, even when time comes first.",
    },
  },
  {
    id: "separable_verb",
    title: "separable_verb",
    description: "Shows a separable verb splitting so its prefix lands at the end.",
    block: {
      type: "separable_verb",
      infinitive: "aufstehen",
      prefix: "auf",
      sentence: "Ich stehe um sieben Uhr auf.",
    },
  },
  {
    id: "conjugation_table",
    title: "conjugation_table",
    description: "Six verb forms with stem-changing persons highlighted.",
    block: {
      type: "conjugation_table",
      verb: "sprechen",
      en: "to speak",
      tense: "present",
      forms: {
        ich: "spreche",
        du: "sprichst",
        er_sie_es: "spricht",
        wir: "sprechen",
        ihr: "sprecht",
        sie_Sie: "sprechen",
      },
      highlight: ["du", "er_sie_es"],
      irregular_note_en: "Stem vowel e changes to i in the du and er/sie/es forms.",
    },
  },
  {
    id: "contrast_pair",
    title: "contrast_pair",
    description: "Common mistake next to its natural correction with a brief rule.",
    block: {
      type: "contrast_pair",
      wrong: { de: "Ich habe ein Hund.", en: null },
      right: { de: "Ich habe einen Hund.", en: "I have a dog." },
      note_en: "Hund is masculine, so the accusative object takes einen.",
    },
  },
  {
    id: "dialogue",
    title: "dialogue",
    description: "Chat-bubble dialogue with speaker avatars and highlighted phrases.",
    block: {
      type: "dialogue",
      title_en: "At the café",
      lines: [
        {
          speaker: "Anna",
          voice: "female",
          avatar: "woman",
          de: "Ich hätte gern einen Kaffee.",
          en: "I would like a coffee.",
          highlight: ["einen Kaffee"],
        },
        {
          speaker: "Tom",
          voice: "male",
          avatar: "man",
          de: "Und ich nehme ein Brot und einen Apfel.",
          en: "And I'll take a bread roll and an apple.",
          highlight: ["einen Apfel"],
        },
      ],
    },
  },
  {
    id: "clock",
    title: "clock",
    description: "Analogue SVG clock face paired with formal and everyday German time.",
    block: {
      type: "clock",
      time: "14:30",
      formal_de: "vierzehn Uhr dreißig",
      informal_de: "halb drei",
    },
  },
  {
    id: "callout",
    title: "callout",
    description: "Toned callout box for a tip, warning, culture note or memory trick.",
    block: {
      type: "callout",
      tone: "memory_trick",
      text_en: "Only masculine changes in the accusative: der, ein and kein gain an -en.",
    },
  },
];
