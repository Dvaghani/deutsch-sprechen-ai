import { Settings } from "lucide-react";
import { useCallback, useState } from "react";

import type { ApiClient } from "../api/client";
import { AudioSettingsDialog } from "./audioSettings/AudioSettingsDialog";

/** Gear icon for the headers; opens the Audio & voice settings dialog. */
export function AudioSettingsButton({ apiClient }: { readonly apiClient: ApiClient }) {
  const [open, setOpen] = useState(false);
  const close = useCallback(() => {
    setOpen(false);
  }, []);
  return (
    <>
      <button
        type="button"
        className="icon-btn"
        aria-label="Audio & voice settings"
        title="Audio & voice settings"
        aria-haspopup="dialog"
        onClick={() => {
          setOpen(true);
        }}
      >
        <Settings size={16} aria-hidden="true" />
      </button>
      {open ? <AudioSettingsDialog apiClient={apiClient} onClose={close} /> : null}
    </>
  );
}
