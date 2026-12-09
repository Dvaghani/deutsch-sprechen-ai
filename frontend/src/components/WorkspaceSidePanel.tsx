import { FileText, MessageCircle, PanelRightClose, PanelRightOpen } from "lucide-react";
import {
  useCallback,
  useEffect,
  useRef,
  type KeyboardEvent as ReactKeyboardEvent,
  type ReactNode,
} from "react";

import {
  clampSidePanelWidth,
  SIDE_PANEL_MAX_RATIO,
  SIDE_PANEL_MIN_WIDTH,
  type SidePanelTab,
} from "./sidePanelStorage";

export interface WorkspaceSidePanelProps {
  readonly open: boolean;
  readonly width: number;
  readonly activeTab: SidePanelTab;
  readonly showTranscriptTab: boolean;
  readonly onOpenChange: (open: boolean) => void;
  readonly onWidthChange: (width: number) => void;
  readonly onTabChange: (tab: SidePanelTab) => void;
  readonly transcriptContent: ReactNode;
  readonly tutorContent: ReactNode;
}

/**
 * Collapsible, pointer- and keyboard-resizable right-hand workspace panel hosting the
 * Transcript and Tutor tabs. Remembers open/closed state and width in localStorage.
 */
export function WorkspaceSidePanel({
  open,
  width,
  activeTab,
  showTranscriptTab,
  onOpenChange,
  onWidthChange,
  onTabChange,
  transcriptContent,
  tutorContent,
}: WorkspaceSidePanelProps) {
  const draggingRef = useRef(false);
  const effectiveTab: SidePanelTab = showTranscriptTab ? activeTab : "tutor";

  // Keep width clamped if the window shrinks.
  useEffect(() => {
    const onResize = () => {
      const clamped = clampSidePanelWidth(width, window.innerWidth);
      if (clamped !== width) {
        onWidthChange(clamped);
      }
    };
    window.addEventListener("resize", onResize);
    return () => {
      window.removeEventListener("resize", onResize);
    };
  }, [onWidthChange, width]);

  const handleDragStart = useCallback(
    (startX: number) => {
      draggingRef.current = true;
      const startWidth = width;
      document.body.classList.add("is-resizing-panel");

      const onPointerMove = (moveEvent: PointerEvent) => {
        if (!draggingRef.current) {
          return;
        }
        const delta = startX - moveEvent.clientX;
        const nextWidth = clampSidePanelWidth(startWidth + delta, window.innerWidth);
        onWidthChange(nextWidth);
      };

      const onPointerUp = () => {
        draggingRef.current = false;
        document.body.classList.remove("is-resizing-panel");
        window.removeEventListener("pointermove", onPointerMove);
        window.removeEventListener("pointerup", onPointerUp);
        window.removeEventListener("pointercancel", onPointerUp);
      };

      window.addEventListener("pointermove", onPointerMove);
      window.addEventListener("pointerup", onPointerUp);
      window.addEventListener("pointercancel", onPointerUp);
    },
    [onWidthChange, width],
  );

  const handleSeparatorKeyDown = (event: ReactKeyboardEvent<HTMLDivElement>) => {
    const step = event.shiftKey ? 64 : 24;
    const maxWidth = Math.max(
      SIDE_PANEL_MIN_WIDTH,
      Math.floor((window.innerWidth || 1280) * SIDE_PANEL_MAX_RATIO),
    );
    if (event.key === "ArrowLeft") {
      event.preventDefault();
      onWidthChange(clampSidePanelWidth(width + step, window.innerWidth || 1280));
    } else if (event.key === "ArrowRight") {
      event.preventDefault();
      onWidthChange(clampSidePanelWidth(width - step, window.innerWidth || 1280));
    } else if (event.key === "Home") {
      event.preventDefault();
      onWidthChange(SIDE_PANEL_MIN_WIDTH);
    } else if (event.key === "End") {
      event.preventDefault();
      onWidthChange(maxWidth);
    }
  };

  if (!open) {
    return (
      <div className="side-panel-rail" data-testid="side-panel-collapsed">
        <button
          type="button"
          className="side-panel-rail__btn"
          aria-label="Open transcript and tutor panel"
          aria-expanded="false"
          title="Open Transcript & Tutor"
          onClick={() => {
            onOpenChange(true);
          }}
        >
          <PanelRightOpen size={18} aria-hidden="true" />
          <span className="side-panel-rail__label">
            {showTranscriptTab ? "Transcript & Tutor" : "Tutor"}
          </span>
        </button>
      </div>
    );
  }

  const maxWidth = Math.max(
    SIDE_PANEL_MIN_WIDTH,
    Math.floor((window.innerWidth || 1280) * SIDE_PANEL_MAX_RATIO),
  );

  return (
    <div
      className="side-panel-shell"
      style={{ width: `${String(width)}px` }}
      data-testid="side-panel-open"
    >
      <div
        className="side-panel-resizer"
        role="separator"
        aria-orientation="vertical"
        aria-label="Resize side panel"
        aria-valuemin={SIDE_PANEL_MIN_WIDTH}
        aria-valuemax={maxWidth}
        aria-valuenow={width}
        tabIndex={0}
        title="Drag or use Left/Right arrows to resize"
        onPointerDown={(event) => {
          event.preventDefault();
          handleDragStart(event.clientX);
        }}
        onKeyDown={handleSeparatorKeyDown}
      >
        <span className="side-panel-resizer__grip" aria-hidden="true" />
      </div>

      <aside className="side-panel" aria-label="Transcript and Tutor">
        <div className="side-panel__bar">
          <div className="side-panel__tabs" role="tablist" aria-label="Side panel view">
            {showTranscriptTab ? (
              <button
                type="button"
                role="tab"
                id="side-tab-transcript"
                aria-selected={effectiveTab === "transcript"}
                className={`side-panel__tab${effectiveTab === "transcript" ? " side-panel__tab--active" : ""}`}
                onClick={() => {
                  onTabChange("transcript");
                }}
              >
                <FileText size={15} aria-hidden="true" />
                <span>Transcript</span>
              </button>
            ) : null}

            <button
              type="button"
              role="tab"
              id="side-tab-tutor"
              aria-selected={effectiveTab === "tutor"}
              className={`side-panel__tab${effectiveTab === "tutor" ? " side-panel__tab--active" : ""}`}
              onClick={() => {
                onTabChange("tutor");
              }}
            >
              <MessageCircle size={15} aria-hidden="true" />
              <span>Tutor</span>
            </button>
          </div>

          <button
            type="button"
            className="icon-btn"
            aria-label="Collapse side panel"
            aria-expanded="true"
            title="Collapse panel"
            onClick={() => {
              onOpenChange(false);
            }}
          >
            <PanelRightClose size={17} aria-hidden="true" />
          </button>
        </div>

        <div className="side-panel__body">
          {/* Keep TutorChatPanel mounted (hidden when Transcript tab is active) so conversation history persists across tab switches. */}
          {showTranscriptTab ? (
            <div
              role="tabpanel"
              aria-labelledby="side-tab-transcript"
              className="side-panel__pane"
              hidden={effectiveTab !== "transcript"}
            >
              {transcriptContent}
            </div>
          ) : null}

          <div
            role="tabpanel"
            aria-labelledby="side-tab-tutor"
            className="side-panel__pane"
            hidden={effectiveTab !== "tutor"}
          >
            {tutorContent}
          </div>
        </div>
      </aside>
    </div>
  );
}
