export type SidePanelTab = "transcript" | "tutor";

export const SIDE_PANEL_MIN_WIDTH = 320;
export const SIDE_PANEL_DEFAULT_WIDTH = 380;
export const SIDE_PANEL_MAX_RATIO = 0.5;

const STORAGE_OPEN_KEY = "tutor.sidePanel.open";
const STORAGE_WIDTH_KEY = "tutor.sidePanel.width";

export function clampSidePanelWidth(width: number, viewportWidth: number): number {
  const maxWidth = Math.max(SIDE_PANEL_MIN_WIDTH, Math.floor(viewportWidth * SIDE_PANEL_MAX_RATIO));
  return Math.min(Math.max(SIDE_PANEL_MIN_WIDTH, Math.round(width)), maxWidth);
}

export function readStoredPanelOpen(): boolean {
  try {
    const raw = window.localStorage.getItem(STORAGE_OPEN_KEY);
    return raw === null ? true : raw === "true";
  } catch {
    return true;
  }
}

export function writeStoredPanelOpen(open: boolean): void {
  try {
    window.localStorage.setItem(STORAGE_OPEN_KEY, open ? "true" : "false");
  } catch {
    // Ignore storage errors.
  }
}

export function readStoredPanelWidth(): number {
  try {
    const raw = window.localStorage.getItem(STORAGE_WIDTH_KEY);
    if (raw === null) {
      return SIDE_PANEL_DEFAULT_WIDTH;
    }
    const parsed = Number.parseInt(raw, 10);
    if (!Number.isFinite(parsed)) {
      return SIDE_PANEL_DEFAULT_WIDTH;
    }
    return clampSidePanelWidth(parsed, window.innerWidth || 1280);
  } catch {
    return SIDE_PANEL_DEFAULT_WIDTH;
  }
}

export function writeStoredPanelWidth(width: number): void {
  try {
    window.localStorage.setItem(STORAGE_WIDTH_KEY, String(Math.round(width)));
  } catch {
    // Ignore storage errors.
  }
}
