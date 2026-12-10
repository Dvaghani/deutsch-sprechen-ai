import { describe, expect, it } from "vitest";

import {
  ActiveCheckViewSchema,
  type ActiveCheckView,
  type LiveMessage,
  type ResolvedBoardItem,
  type ShowVisualAction,
} from "./schemas";
import {
  applyTurnActionsToStage,
  checkKindLabel,
  createEmptyStageState,
  focusChipLabel,
  resolveStageView,
  isPastStageItem,
  MAX_STAGE_HISTORY,
  selectTranscriptWindow,
  setStageFocusIndex,
  stageDotWindow,
  stageItemLabel,
  stageStateFromSnapshot,
} from "./liveStage";

const BLOCK_0: ResolvedBoardItem = {
  slide_index: 0,
  block_index: 0,
  slide_title: "Who does what to whom",
  block: {
    type: "callout",
    tone: "tip",
    text_en: "Masculine der becomes den as a direct object.",
  },
};

const BLOCK_1: ResolvedBoardItem = {
  slide_index: 1,
  block_index: 0,
  slide_title: "Indefinite articles",
  block: {
    type: "callout",
    tone: "tip",
    text_en: "Masculine ein becomes einen as a direct object.",
  },
};

const VISUAL_TABLE: ShowVisualAction = {
  type: "show_visual",
  kind: "table",
  title: "Masculine articles",
  columns: ["Nominative", "Accusative"],
  rows: [{ label: "the", cells: ["der Hund", "den Hund"] }],
  examples: [],
};

const VISUAL_EXAMPLES: ShowVisualAction = {
  type: "show_visual",
  kind: "examples",
  title: "In context",
  columns: [],
  rows: [],
  examples: [{ de: "Ich sehe den Hund.", en: "I see the dog.", highlight: "den Hund" }],
};

const ACTIVE_CHECK: ActiveCheckView = {
  item_id: "chk-1",
  kind: "quick_check",
  title: "Quick check",
  prompt_en: "Say: I see the dog.",
  prompt_de: null,
  choices: ["Ich sehe der Hund.", "Ich sehe den Hund."],
  blocks: [],
};

describe("liveStage newest-wins focus rules", () => {
  it("resolves empty state when no items exist and summary when completed", () => {
    const empty = createEmptyStageState();
    expect(resolveStageView(empty, false)).toEqual({ mode: "empty" });
    expect(resolveStageView(empty, true)).toEqual({ mode: "summary" });
  });

  it("focuses the newest item across turns (block -> visual -> check) while keeping history navigable", () => {
    let state = createEmptyStageState();

    // Turn 1: tutor puts up a lesson block.
    state = applyTurnActionsToStage(state, {
      actions: [{ type: "show_block", slide_index: 0, block_index: 0 }],
      board: [BLOCK_0],
      activeCheck: null,
    });
    expect(state.items).toHaveLength(1);
    expect(resolveStageView(state, false)).toMatchObject({
      mode: "item",
      index: 0,
      total: 1,
      item: { kind: "block", boardItem: BLOCK_0 },
    });

    // Turn 2: tutor puts up a visual -> newest wins!
    state = applyTurnActionsToStage(state, {
      actions: [VISUAL_TABLE],
      board: [BLOCK_0],
      activeCheck: null,
    });
    expect(state.items).toHaveLength(2);
    expect(resolveStageView(state, false)).toMatchObject({
      mode: "item",
      index: 1,
      total: 2,
      item: { kind: "visual", visual: VISUAL_TABLE },
    });

    // Learner navigates back to the earlier block; a plain conversational turn preserves it.
    state = setStageFocusIndex(state, 0);
    state = applyTurnActionsToStage(state, {
      actions: [],
      board: [BLOCK_0],
      activeCheck: null,
    });
    expect(resolveStageView(state, false)).toMatchObject({
      mode: "item",
      index: 0,
      item: { kind: "block", boardItem: BLOCK_0 },
    });

    // Turn 3: tutor asks a check -> check jumps to focus as newest.
    state = applyTurnActionsToStage(state, {
      actions: [{ type: "ask_check", item_id: "chk-1" }],
      board: [BLOCK_0],
      activeCheck: ACTIVE_CHECK,
    });
    expect(state.items).toHaveLength(3);
    expect(resolveStageView(state, false)).toMatchObject({
      mode: "item",
      index: 2,
      total: 3,
      item: { kind: "check", check: ACTIVE_CHECK },
    });

    // Turn 4: check finishes (activeCheck becomes null) -> the check stays as a past item.
    state = applyTurnActionsToStage(state, {
      actions: [{ type: "record_attempt", item_id: "chk-1", correct: true }],
      board: [BLOCK_0],
      activeCheck: null,
    });
    expect(state.items).toHaveLength(3);
    expect(state.items[2]).toMatchObject({ kind: "check", status: "past", check: ACTIVE_CHECK });
    expect(resolveStageView(state, false)).toMatchObject({
      mode: "item",
      index: 2,
      total: 3,
      item: { kind: "check", status: "past" },
    });
  });

  it("picks the last action when multiple stage actions occur in a single turn", () => {
    const state = applyTurnActionsToStage(createEmptyStageState(), {
      actions: [{ type: "show_block", slide_index: 0, block_index: 0 }, VISUAL_EXAMPLES],
      board: [BLOCK_0],
      activeCheck: null,
    });
    expect(state.items).toHaveLength(2);
    const view = resolveStageView(state, false);
    expect(view.mode).toBe("item");
    if (view.mode === "item") {
      expect(view.index).toBe(1);
      expect(view.item.kind).toBe("visual");
      expect(stageItemLabel(view.item)).toBe("In context");
    }
  });

  it("promotes an earlier block to newest when the tutor shows it again", () => {
    let state = applyTurnActionsToStage(createEmptyStageState(), {
      actions: [{ type: "show_block", slide_index: 0, block_index: 0 }, VISUAL_TABLE],
      board: [BLOCK_0],
      activeCheck: null,
    });
    state = applyTurnActionsToStage(state, {
      actions: [{ type: "show_block", slide_index: 0, block_index: 0 }],
      board: [BLOCK_0],
      activeCheck: null,
    });
    expect(state.items).toHaveLength(2);
    expect(resolveStageView(state, false)).toMatchObject({
      mode: "item",
      index: 1,
      item: { kind: "block", boardItem: BLOCK_0 },
    });
  });

  it("reconstructs chronological stage order from a resumed session snapshot", () => {
    const messages: readonly LiveMessage[] = [
      {
        role: "tutor",
        text: "First look at this block.",
        phase: "present",
        actions: [{ type: "show_block", slide_index: 0, block_index: 0 }],
      },
      {
        role: "tutor",
        text: "Here is a table.",
        phase: "present",
        actions: [VISUAL_TABLE],
      },
    ];
    const state = stageStateFromSnapshot({
      messages,
      board: [BLOCK_0, BLOCK_1],
      activeCheck: ACTIVE_CHECK,
    });
    expect(state.items.map(stageItemLabel)).toEqual([
      "Who does what to whom",
      "Masculine articles",
      "Indefinite articles",
      "Quick check",
    ]);
    expect(resolveStageView(state, false)).toMatchObject({
      mode: "item",
      index: 3,
      item: { kind: "check", check: ACTIVE_CHECK },
    });
  });

  it("always shows summary on the stage once completed", () => {
    const state = applyTurnActionsToStage(createEmptyStageState(), {
      actions: [VISUAL_TABLE],
      board: [],
      activeCheck: null,
    });
    expect(resolveStageView(state, true)).toEqual({ mode: "summary" });
  });
});

describe("stage history", () => {
  function boardItem(index: number): ResolvedBoardItem {
    return {
      slide_index: index,
      block_index: 0,
      slide_title: `Slide ${String(index)}`,
      block: { type: "callout", tone: "tip", text_en: `Tip ${String(index)}` },
    };
  }

  function showBlock(state: ReturnType<typeof createEmptyStageState>, index: number) {
    return applyTurnActionsToStage(state, {
      actions: [{ type: "show_block", slide_index: index, block_index: 0 }],
      board: [boardItem(index)],
      activeCheck: null,
    });
  }

  it("keeps blocks that left the board as past items with their last content", () => {
    let state = createEmptyStageState();
    for (let idx = 0; idx < 6; idx += 1) {
      state = showBlock(state, idx);
    }
    expect(state.items).toHaveLength(6);
    expect(state.items.map(stageItemLabel)[0]).toBe("Slide 0");
    expect(state.items[0]).toMatchObject({ kind: "block", status: "past" });
    expect(state.items[5]).toMatchObject({ kind: "block", status: "current" });
    expect(state.items.map(isPastStageItem)).toEqual([true, true, true, true, true, false]);
  });

  it("makes a past block current again when it is re-shown, moving it to the end", () => {
    let state = createEmptyStageState();
    state = showBlock(state, 0);
    state = showBlock(state, 1);
    state = showBlock(state, 0);
    expect(state.items.map(stageItemLabel)).toEqual(["Slide 1", "Slide 0"]);
    expect(state.items[1]).toMatchObject({ status: "current" });
    expect(state.focusIndex).toBe(1);
  });

  it("marks a finished check as past and keeps its last content", () => {
    let state = applyTurnActionsToStage(createEmptyStageState(), {
      actions: [{ type: "ask_check", item_id: "chk-1" }],
      board: [],
      activeCheck: ACTIVE_CHECK,
    });
    expect(state.items[0]).toMatchObject({ kind: "check", status: "current" });
    state = applyTurnActionsToStage(state, { actions: [], board: [], activeCheck: null });
    expect(state.items[0]).toMatchObject({ kind: "check", status: "past", check: ACTIVE_CHECK });
  });

  it("caps history and focuses the newest item when something new arrives", () => {
    let state = createEmptyStageState();
    for (let idx = 0; idx < MAX_STAGE_HISTORY; idx += 1) {
      state = showBlock(state, idx);
    }
    state = applyTurnActionsToStage(state, {
      actions: [VISUAL_TABLE],
      board: [boardItem(MAX_STAGE_HISTORY - 1)],
      activeCheck: null,
    });
    expect(state.items).toHaveLength(MAX_STAGE_HISTORY);
    expect(state.items[0]?.id).toBe("block:1:0");
    expect(state.focusIndex).toBe(MAX_STAGE_HISTORY - 1);
  });

  it("keeps the selected item when the oldest are dropped by the cap", () => {
    let state = createEmptyStageState();
    for (let idx = 0; idx < MAX_STAGE_HISTORY; idx += 1) {
      state = showBlock(state, idx);
    }
    state = setStageFocusIndex(state, 10);
    const selectedId = state.items[10]?.id;
    const overflowing: ReturnType<typeof createEmptyStageState> = {
      ...state,
      items: [
        ...state.items,
        ...state.items.slice(0, 2).map((it) => ({ ...it, id: `x:${it.id}` })),
      ],
    };
    const capped = applyTurnActionsToStage(overflowing, {
      actions: [],
      board: [],
      activeCheck: null,
    });
    expect(capped.items).toHaveLength(MAX_STAGE_HISTORY);
    expect(capped.items[capped.focusIndex]?.id).toBe(selectedId);
  });

  it("windows the navigation dots around the focused item", () => {
    expect(stageDotWindow(4, 2)).toEqual({ start: 0, end: 4 });
    expect(stageDotWindow(30, 0)).toEqual({ start: 0, end: 9 });
    expect(stageDotWindow(30, 15)).toEqual({ start: 11, end: 20 });
    expect(stageDotWindow(30, 29)).toEqual({ start: 21, end: 30 });
  });
});

describe("selectTranscriptWindow", () => {
  const sampleMessages: readonly LiveMessage[] = [
    { role: "tutor", text: "Line one", phase: "warmup", actions: [] },
    { role: "learner", text: "Line two", phase: "warmup", actions: [] },
    { role: "tutor", text: "Line three", phase: "present", actions: [] },
    { role: "learner", text: "Line four", phase: "present", actions: [] },
  ];

  it("returns only the last 3 lines with oldest/prev/latest fade tiers when collapsed", () => {
    const win = selectTranscriptWindow(sampleMessages, null, false);
    expect(win.totalCount).toBe(4);
    expect(win.hiddenCount).toBe(1);
    expect(win.entries.map((e) => [e.text, e.fade])).toEqual([
      ["Line two", "oldest"],
      ["Line three", "prev"],
      ["Line four", "latest"],
    ]);
  });

  it("includes live streaming text as the latest line and pushes older lines out of the 3-line window", () => {
    const win = selectTranscriptWindow(sampleMessages, "{de:Ich sehe den Hund.}", false);
    expect(win.totalCount).toBe(5);
    expect(win.hiddenCount).toBe(2);
    expect(win.entries.map((e) => [e.text, e.fade, e.streaming])).toEqual([
      ["Line three", "oldest", false],
      ["Line four", "prev", false],
      ["{de:Ich sehe den Hund.}", "latest", true],
    ]);
  });

  it("assigns prev/latest when only 2 lines exist and latest when 1 line exists", () => {
    const two = selectTranscriptWindow(sampleMessages.slice(0, 2), null, false);
    expect(two.entries.map((e) => e.fade)).toEqual(["prev", "latest"]);
    expect(two.hiddenCount).toBe(0);

    const one = selectTranscriptWindow(sampleMessages.slice(0, 1), null, false);
    expect(one.entries.map((e) => e.fade)).toEqual(["latest"]);
  });

  it("returns all entries at full legibility when expanded", () => {
    const win = selectTranscriptWindow(sampleMessages, "Streaming now…", true);
    expect(win.totalCount).toBe(5);
    expect(win.hiddenCount).toBe(0);
    expect(win.entries).toHaveLength(5);
    expect(win.entries.every((e) => e.fade === "latest")).toBe(true);
  });
});

describe("focusChipLabel", () => {
  it.each([
    ["question.formal-w-question", "Formal W-question"],
    ["verb.incomplete-sentence", "Incomplete sentence"],
    ["greeting.wellbeing", "Greeting wellbeing"],
    ["accusative.articles", "Accusative articles"],
    ["word_order", "Word order"],
  ])("turns subtype %s into plain words", (subtype, expected) => {
    expect(focusChipLabel({ description: "Recurring grammar error: x", subtype })).toBe(expected);
  });

  it("uses the description when there is no subtype", () => {
    expect(focusChipLabel({ description: "Uses der instead of den", subtype: null })).toBe(
      "Uses der instead of den",
    );
    expect(focusChipLabel({ description: "Uses der instead of den" })).toBe(
      "Uses der instead of den",
    );
  });
});

describe("check card kicker", () => {
  it("labels each check kind in plain words", () => {
    expect(checkKindLabel("warmup")).toBe("Warm-up");
    expect(checkKindLabel("quick_check")).toBe("Quick check");
    expect(checkKindLabel("say_it")).toBe("Say it aloud");
    expect(checkKindLabel("drill")).toBe("Practice");
  });

  it("defaults a check without a kind to a quick check", () => {
    const { kind, ...withoutKind } = ACTIVE_CHECK;
    expect(kind).toBe("quick_check");
    expect(ActiveCheckViewSchema.parse({ ...withoutKind }).kind).toBe("quick_check");
    expect(ActiveCheckViewSchema.parse({ ...ACTIVE_CHECK, kind: "warmup" }).kind).toBe("warmup");
    expect(() => ActiveCheckViewSchema.parse({ ...ACTIVE_CHECK, kind: "lecture" })).toThrow();
  });
});
