import type {
  ActiveCheckView,
  CheckKind,
  LiveMessage,
  ResolvedBoardItem,
  ShowVisualAction,
  TutorAction,
} from "./schemas";

/** "current": still on the tutor's board / the active check. "past": kept for review only. */
export type StageItemStatus = "current" | "past";

export type StageItem =
  | {
      readonly id: string;
      readonly kind: "visual";
      readonly visual: ShowVisualAction;
    }
  | {
      readonly id: string;
      readonly kind: "block";
      readonly status: StageItemStatus;
      readonly boardItem: ResolvedBoardItem;
    }
  | {
      readonly id: string;
      readonly kind: "check";
      readonly status: StageItemStatus;
      readonly check: ActiveCheckView;
    };

/** Most stage items kept per session; the oldest are dropped beyond this to bound memory. */
export const MAX_STAGE_HISTORY = 40;
/** Most navigation dots shown at once (a window around the focused item). */
export const MAX_STAGE_DOTS = 9;

export interface StageState {
  readonly items: readonly StageItem[];
  readonly focusIndex: number;
  readonly nextVisualSeq: number;
}

export interface StageTurnUpdate {
  readonly actions: readonly TutorAction[];
  readonly board: readonly ResolvedBoardItem[];
  readonly activeCheck: ActiveCheckView | null;
}

export type ResolvedStageView =
  | { readonly mode: "summary" }
  | { readonly mode: "empty" }
  | {
      readonly mode: "item";
      readonly item: StageItem;
      readonly index: number;
      readonly total: number;
    };

export type TranscriptFade = "oldest" | "prev" | "latest";

export interface TranscriptEntry {
  readonly key: string;
  readonly role: "tutor" | "learner";
  readonly text: string;
  readonly messageIndex: number | null;
  readonly streaming: boolean;
  readonly fade: TranscriptFade;
}

export interface TranscriptWindow {
  readonly entries: readonly TranscriptEntry[];
  readonly totalCount: number;
  readonly hiddenCount: number;
}

export const DEFAULT_RECENT_TRANSCRIPT_LIMIT = 3;

export function createEmptyStageState(): StageState {
  return { items: [], focusIndex: -1, nextVisualSeq: 1 };
}

function blockItemId(slideIndex: number, blockIndex: number): string {
  return `block:${String(slideIndex)}:${String(blockIndex)}`;
}

function checkItemId(itemId: string): string {
  return `check:${itemId}`;
}

function findBoardItem(
  board: readonly ResolvedBoardItem[],
  slideIndex: number,
  blockIndex: number,
): ResolvedBoardItem | undefined {
  return board.find(
    (entry) => entry.slide_index === slideIndex && entry.block_index === blockIndex,
  );
}

function upsertAtEnd(items: StageItem[], nextItem: StageItem): void {
  const existingIndex = items.findIndex((entry) => entry.id === nextItem.id);
  if (existingIndex !== -1) {
    items.splice(existingIndex, 1);
  }
  items.push(nextItem);
}

/**
 * Reconstructs the stage item timeline from an initial session snapshot.
 * Ordering is oldest -> newest, and focus starts on the newest item.
 */
export function stageStateFromSnapshot(snapshot: {
  readonly messages: readonly LiveMessage[];
  readonly board: readonly ResolvedBoardItem[];
  readonly activeCheck: ActiveCheckView | null;
}): StageState {
  const items: StageItem[] = [];
  let nextVisualSeq = 1;

  for (const msg of snapshot.messages) {
    for (const action of msg.actions) {
      if (action.type === "show_visual") {
        items.push({
          id: `visual:${String(nextVisualSeq++)}`,
          kind: "visual",
          visual: action,
        });
      } else if (action.type === "show_block") {
        const boardItem = findBoardItem(snapshot.board, action.slide_index, action.block_index);
        if (boardItem !== undefined) {
          upsertAtEnd(items, {
            id: blockItemId(boardItem.slide_index, boardItem.block_index),
            kind: "block",
            status: "current",
            boardItem,
          });
        }
      } else if (action.type === "ask_check") {
        if (snapshot.activeCheck !== null && snapshot.activeCheck.item_id === action.item_id) {
          upsertAtEnd(items, {
            id: checkItemId(snapshot.activeCheck.item_id),
            kind: "check",
            status: "current",
            check: snapshot.activeCheck,
          });
        }
      }
    }
  }

  for (const boardItem of snapshot.board) {
    const id = blockItemId(boardItem.slide_index, boardItem.block_index);
    if (!items.some((entry) => entry.id === id)) {
      items.push({ id, kind: "block", status: "current", boardItem });
    }
  }

  if (snapshot.activeCheck !== null) {
    const id = checkItemId(snapshot.activeCheck.item_id);
    if (!items.some((entry) => entry.id === id)) {
      items.push({ id, kind: "check", status: "current", check: snapshot.activeCheck });
    }
  }

  return {
    items,
    focusIndex: items.length - 1,
    nextVisualSeq,
  };
}

/**
 * Applies a turn's actions, board, and active check to the stage using the "newest wins" rule:
 * - Each new visual, lesson block, or active check put up this turn is placed at the end and
 *   automatically becomes the focused item.
 * - The whole session stays navigable: a block that left the board and a check that is no longer
 *   active are kept as "past" items with their last-known content (capped at MAX_STAGE_HISTORY,
 *   oldest dropped first).
 * - Conversational turns that put up nothing new preserve the learner's current stage selection.
 */
export function applyTurnActionsToStage(prev: StageState, update: StageTurnUpdate): StageState {
  const activeCheckId =
    update.activeCheck !== null ? checkItemId(update.activeCheck.item_id) : null;
  const boardById = new Map<string, ResolvedBoardItem>();
  for (const entry of update.board) {
    boardById.set(blockItemId(entry.slide_index, entry.block_index), entry);
  }

  const items: StageItem[] = prev.items.map((existing): StageItem => {
    if (existing.kind === "check") {
      return existing.id === activeCheckId && update.activeCheck !== null
        ? { id: existing.id, kind: "check", status: "current", check: update.activeCheck }
        : { ...existing, status: "past" };
    }
    if (existing.kind === "block") {
      const updatedBlock = boardById.get(existing.id);
      return updatedBlock !== undefined
        ? { id: existing.id, kind: "block", status: "current", boardItem: updatedBlock }
        : { ...existing, status: "past" };
    }
    return existing;
  });

  let nextVisualSeq = prev.nextVisualSeq;
  let hasNewFocus = false;

  for (const action of update.actions) {
    if (action.type === "show_visual") {
      items.push({
        id: `visual:${String(nextVisualSeq++)}`,
        kind: "visual",
        visual: action,
      });
      hasNewFocus = true;
    } else if (action.type === "show_block") {
      const boardItem = findBoardItem(update.board, action.slide_index, action.block_index);
      if (boardItem !== undefined) {
        upsertAtEnd(items, {
          id: blockItemId(boardItem.slide_index, boardItem.block_index),
          kind: "block",
          status: "current",
          boardItem,
        });
        hasNewFocus = true;
      }
    } else if (action.type === "ask_check") {
      if (update.activeCheck !== null && update.activeCheck.item_id === action.item_id) {
        upsertAtEnd(items, {
          id: checkItemId(update.activeCheck.item_id),
          kind: "check",
          status: "current",
          check: update.activeCheck,
        });
        hasNewFocus = true;
      }
    }
  }

  for (const boardItem of update.board) {
    const id = blockItemId(boardItem.slide_index, boardItem.block_index);
    if (!items.some((entry) => entry.id === id)) {
      items.push({ id, kind: "block", status: "current", boardItem });
      hasNewFocus = true;
    }
  }

  if (update.activeCheck !== null && activeCheckId !== null) {
    if (!items.some((entry) => entry.id === activeCheckId)) {
      items.push({
        id: activeCheckId,
        kind: "check",
        status: "current",
        check: update.activeCheck,
      });
      hasNewFocus = true;
    }
  }

  const dropped = Math.max(0, items.length - MAX_STAGE_HISTORY);
  const kept = dropped > 0 ? items.slice(dropped) : items;

  let focusIndex: number;
  if (kept.length === 0) {
    focusIndex = -1;
  } else if (hasNewFocus || prev.focusIndex < 0) {
    focusIndex = kept.length - 1;
  } else {
    focusIndex = Math.max(0, Math.min(prev.focusIndex - dropped, kept.length - 1));
  }

  return { items: kept, focusIndex, nextVisualSeq };
}

/** The window of item indexes (start inclusive, end exclusive) the navigation dots show. */
export function stageDotWindow(
  total: number,
  focusIndex: number,
  maxDots = MAX_STAGE_DOTS,
): { readonly start: number; readonly end: number } {
  if (total <= maxDots) {
    return { start: 0, end: Math.max(0, total) };
  }
  const focus = Math.max(0, Math.min(total - 1, focusIndex));
  const start = Math.max(0, Math.min(total - maxDots, focus - Math.floor(maxDots / 2)));
  return { start, end: start + maxDots };
}

/** True when the item is a block or check that is no longer on the tutor's board. */
export function isPastStageItem(item: StageItem): boolean {
  return item.kind !== "visual" && item.status === "past";
}

export function setStageFocusIndex(state: StageState, nextIndex: number): StageState {
  if (state.items.length === 0) {
    return { ...state, focusIndex: -1 };
  }
  const clamped = Math.max(0, Math.min(state.items.length - 1, nextIndex));
  return { ...state, focusIndex: clamped };
}

export function resolveStageView(state: StageState, completed: boolean): ResolvedStageView {
  if (completed) {
    return { mode: "summary" };
  }
  if (state.items.length === 0) {
    return { mode: "empty" };
  }
  const index =
    state.focusIndex < 0
      ? state.items.length - 1
      : Math.max(0, Math.min(state.items.length - 1, state.focusIndex));
  const item = state.items[index];
  if (item === undefined) {
    return { mode: "empty" };
  }
  return {
    mode: "item",
    item,
    index,
    total: state.items.length,
  };
}

export function stageItemLabel(item: StageItem): string {
  if (item.kind === "visual") {
    return item.visual.title;
  }
  if (item.kind === "block") {
    return item.boardItem.slide_title;
  }
  return item.check.title;
}

/**
 * Selects the transcript lines to render above the orb:
 * - Compact mode (`expanded = false`): only the last `recentLimit` (default 3) lines, fading older
 *   entries (`oldest` -> `prev` -> `latest`).
 * - Expanded mode (`expanded = true`): full conversation history at full legibility.
 */
export function selectTranscriptWindow(
  messages: readonly LiveMessage[],
  streamingText: string | null,
  expanded: boolean,
  recentLimit = DEFAULT_RECENT_TRANSCRIPT_LIMIT,
): TranscriptWindow {
  const all: Omit<TranscriptEntry, "fade">[] = messages.map((msg, idx) => ({
    key: `msg-${String(idx)}`,
    role: msg.role,
    text: msg.text,
    messageIndex: idx,
    streaming: false,
  }));

  if (streamingText !== null && streamingText.length > 0) {
    all.push({
      key: "streaming",
      role: "tutor",
      text: streamingText,
      messageIndex: null,
      streaming: true,
    });
  }

  const totalCount = all.length;
  if (expanded) {
    return {
      entries: all.map((entry) => ({ ...entry, fade: "latest" })),
      totalCount,
      hiddenCount: 0,
    };
  }

  const limit = Math.max(1, recentLimit);
  const sliced = all.slice(-limit);
  const entries: TranscriptEntry[] = sliced.map((entry, idx) => {
    const distanceFromEnd = sliced.length - 1 - idx;
    const fade: TranscriptFade =
      distanceFromEnd === 0 ? "latest" : distanceFromEnd === 1 ? "prev" : "oldest";
    return { ...entry, fade };
  });

  return {
    entries,
    totalCount,
    hiddenCount: Math.max(0, totalCount - sliced.length),
  };
}

/**
 * Short plain-words label for a recurring-mistake chip, e.g. subtype "question.formal-w-question"
 * becomes "Formal W-question". Falls back to the pattern's description when it has no subtype.
 */
export function focusChipLabel(pattern: {
  readonly description: string;
  readonly subtype?: string | null;
}): string {
  const subtype = pattern.subtype?.trim() ?? "";
  if (subtype === "") {
    return pattern.description;
  }
  const segments = subtype.split(".").filter((segment) => segment !== "");
  const last = segments[segments.length - 1] ?? subtype;
  const lastWords = splitWords(last);
  const previous = segments[segments.length - 2];
  const words =
    lastWords.length === 1 && previous !== undefined
      ? [...splitWords(previous), ...lastWords]
      : lastWords;
  const label = joinSingleLetters(words).join(" ");
  return label.charAt(0).toUpperCase() + label.slice(1);
}

function splitWords(text: string): string[] {
  return text.split(/[-_\s]+/).filter((word) => word !== "");
}

/** "w", "question" -> "W-question", so a lone letter never stands as its own word. */
function joinSingleLetters(words: readonly string[]): string[] {
  const out: string[] = [];
  for (let idx = 0; idx < words.length; idx += 1) {
    const word = words[idx] ?? "";
    const next = words[idx + 1];
    if (word.length === 1 && next !== undefined) {
      out.push(`${word.toUpperCase()}-${next}`);
      idx += 1;
    } else {
      out.push(word);
    }
  }
  return out;
}

const CHECK_KIND_LABELS: Readonly<Record<CheckKind, string>> = {
  warmup: "Warm-up",
  quick_check: "Quick check",
  say_it: "Say it aloud",
  drill: "Practice",
};

/** The small label above a check card on the stage. */
export function checkKindLabel(kind: CheckKind): string {
  return CHECK_KIND_LABELS[kind];
}
