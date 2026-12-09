import { AlertTriangle, Compass, Lightbulb, Sparkles, type LucideIcon } from "lucide-react";

import type { CalloutBlock as CalloutBlockData, CalloutTone } from "../../domain/schemas";

export interface CalloutBlockProps {
  readonly block: CalloutBlockData;
  readonly active?: boolean;
}

const TONE_META: Readonly<
  Record<CalloutTone, { readonly label: string; readonly Icon: LucideIcon }>
> = {
  tip: { label: "Tip", Icon: Lightbulb },
  warning: { label: "Watch out", Icon: AlertTriangle },
  culture: { label: "Culture note", Icon: Compass },
  memory_trick: { label: "Memory trick", Icon: Sparkles },
};

export function CalloutBlock({ block, active = false }: CalloutBlockProps) {
  const { label, Icon } = TONE_META[block.tone];

  return (
    <aside
      className={`block block-callout block-callout--${block.tone}${active ? " block--active" : ""}`}
      data-block-type="callout"
      data-active={active ? "true" : "false"}
      aria-label={label}
    >
      <div className="block-callout__title">
        <Icon size={15} aria-hidden="true" />
        <span>{label}</span>
      </div>
      <p className="block-callout__text">{block.text_en}</p>
    </aside>
  );
}
