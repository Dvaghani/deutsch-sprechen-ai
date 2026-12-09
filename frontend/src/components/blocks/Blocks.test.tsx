import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { BLOCK_GALLERY_ENTRIES } from "../../fixtures/blockGalleryFixture";
import { BlockGallery } from "../BlockGallery";
import { BlockRenderer } from "./BlockRenderer";

function getFixtureBlock(id: string) {
  const entry = BLOCK_GALLERY_ENTRIES.find((item) => item.id === id);
  if (entry === undefined) {
    throw new Error(`Missing fixture for ${id}`);
  }
  return entry.block;
}

describe("Block component library (all 12 types)", () => {
  it("renders noun_card with article, noun, plural, meaning and gender class", () => {
    const { container } = render(<BlockRenderer block={getFixtureBlock("noun_card")} active />);
    expect(screen.getByText("der")).toBeInTheDocument();
    expect(screen.getByText("Hund")).toBeInTheDocument();
    expect(screen.getByText("dog")).toBeInTheDocument();
    expect(screen.getByText(/Hunde/)).toBeInTheDocument();
    const root = container.querySelector('[data-block-type="noun_card"]');
    expect(root).toHaveClass("gender-der", "block--active");
  });

  it("renders vocab_grid with title and all vocab cards", () => {
    render(<BlockRenderer block={getFixtureBlock("vocab_grid")} />);
    expect(screen.getByText("Everyday nouns")).toBeInTheDocument();
    expect(screen.getByText("der Hund")).toBeInTheDocument();
    expect(screen.getByText("die Katze")).toBeInTheDocument();
    expect(screen.getByText("das Haus")).toBeInTheDocument();
  });

  it("renders picture_scene with images, labels and caption", () => {
    render(<BlockRenderer block={getFixtureBlock("picture_scene")} />);
    expect(screen.getByText("der Hund")).toBeInTheDocument();
    expect(screen.getByText("der Apfel")).toBeInTheDocument();
    expect(screen.getByText("Describe who is at the house and what you see.")).toBeInTheDocument();
  });

  it("renders article_table with computed cells and highlights changes from nominative", () => {
    const { container } = render(<BlockRenderer block={getFixtureBlock("article_table")} active />);
    expect(screen.getByText("Accusative")).toBeInTheDocument();
    expect(screen.getByText("den")).toBeInTheDocument();
    expect(screen.getByText("einen")).toBeInTheDocument();
    expect(screen.getByText("keinen")).toBeInTheDocument();
    expect(screen.getByText("meinen")).toBeInTheDocument();
    const changedCells = container.querySelectorAll('[data-changed="true"]');
    expect(changedCells.length).toBe(4);
  });

  it("renders transform with before/after diff and toggle button", () => {
    render(<BlockRenderer block={getFixtureBlock("transform")} />);
    expect(screen.getByText("Masculine direct object: der becomes den")).toBeInTheDocument();
    expect(screen.getByText("der")).toHaveClass("diff-removed");
    expect(screen.getByText("den")).toHaveClass("diff-added");

    const toggle = screen.getByRole("button", { name: "Compare before" });
    fireEvent.click(toggle);
    expect(screen.getByRole("button", { name: "Show change" })).toBeInTheDocument();
  });

  it("renders word_order slots with highlighted verb position", () => {
    const { container } = render(<BlockRenderer block={getFixtureBlock("word_order")} active />);
    expect(screen.getByText("Morgen")).toBeInTheDocument();
    expect(screen.getByText("fahre")).toBeInTheDocument();
    expect(screen.getByText("nach Berlin")).toBeInTheDocument();
    const highlightedSlots = container.querySelectorAll('[data-highlighted="true"]');
    expect(highlightedSlots).toHaveLength(1);
    expect(highlightedSlots[0]).toHaveTextContent("fahre");
  });

  it("renders separable_verb with infinitive prefix/stem and split sentence", () => {
    render(<BlockRenderer block={getFixtureBlock("separable_verb")} />);
    expect(screen.getByText("stehen")).toBeInTheDocument();
    expect(screen.getByText(/Ich stehe um sieben Uhr/)).toBeInTheDocument();
    const toggle = screen.getByRole("button", { name: "Join verb" });
    fireEvent.click(toggle);
    expect(screen.getByRole("button", { name: "Split verb" })).toBeInTheDocument();
  });

  it("renders conjugation_table with six forms, highlighted persons and note", () => {
    const { container } = render(<BlockRenderer block={getFixtureBlock("conjugation_table")} />);
    expect(screen.getByRole("heading", { name: "sprechen" })).toBeInTheDocument();
    expect(screen.getByText("sprichst")).toBeInTheDocument();
    expect(screen.getByText("spricht")).toBeInTheDocument();
    expect(
      screen.getByText("Stem vowel e changes to i in the du and er/sie/es forms."),
    ).toBeInTheDocument();
    expect(container.querySelectorAll('tr[data-highlighted="true"]')).toHaveLength(2);
  });

  it("renders contrast_pair with wrong sentence, right sentence and note", () => {
    render(<BlockRenderer block={getFixtureBlock("contrast_pair")} />);
    expect(screen.getByText("Ich habe ein Hund.")).toBeInTheDocument();
    expect(screen.getByText("Ich habe einen Hund.")).toBeInTheDocument();
    expect(
      screen.getByText("Hund is masculine, so the accusative object takes einen."),
    ).toBeInTheDocument();
  });

  it("renders dialogue with speakers, German lines, translations and highlights", () => {
    render(<BlockRenderer block={getFixtureBlock("dialogue")} />);
    expect(screen.getByText("At the café")).toBeInTheDocument();
    expect(screen.getByText("Anna")).toBeInTheDocument();
    expect(screen.getByText("Tom")).toBeInTheDocument();
    expect(screen.getByText("einen Kaffee")).toHaveClass("de-highlight");
    expect(screen.getByText("I would like a coffee.")).toBeInTheDocument();
  });

  it("renders clock with 24h digital time, formal and informal readings, and SVG face", () => {
    render(<BlockRenderer block={getFixtureBlock("clock")} />);
    expect(screen.getByText("14:30")).toBeInTheDocument();
    expect(screen.getByText("vierzehn Uhr dreißig")).toBeInTheDocument();
    expect(screen.getByText("halb drei")).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "Analogue clock showing 14:30" })).toBeInTheDocument();
  });

  it("renders callout with tone label and note text", () => {
    render(<BlockRenderer block={getFixtureBlock("callout")} />);
    expect(screen.getByText("Memory trick")).toBeInTheDocument();
    expect(
      screen.getByText("Only masculine changes in the accusative: der, ein and kein gain an -en."),
    ).toBeInTheDocument();
  });

  it("renders all 12 blocks in BlockGallery and toggles active cue states", () => {
    const { container } = render(<BlockGallery />);
    expect(screen.getByRole("heading", { name: "Lesson Block Gallery" })).toBeInTheDocument();
    expect(container.querySelectorAll("[data-block-type]")).toHaveLength(12);

    const toggleAll = screen.getByRole("button", { name: "Highlight all cues" });
    fireEvent.click(toggleAll);
    expect(container.querySelectorAll('[data-active="true"]')).toHaveLength(12);
  });
});
