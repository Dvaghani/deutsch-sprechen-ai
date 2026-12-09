import type { CalloutBlock as CalloutBlockData, CalloutTone } from "../../domain/schemas";

export interface CalloutBlockProps {
  readonly block: CalloutBlockData;
  readonly active?: boolean;
}

const TONE_META: Readonly<Record<CalloutTone, { readonly label: string; readonly icon: string }>> =
  {
    tip: { label: "Tip", icon: "💡" },
    warning: { label: "Watch out", icon: "⚠️" },
    culture: { label: "Culture note", icon: "🧭" },
    memory_trick: { label: "Memory trick", icon: "🧠" },
  };

export function CalloutBlock({ block, active = false }: CalloutBlockProps) {
  const meta = TONE_META[block.tone];

  return (
    <aside
      className={`block block-callout block-callout--${block.tone}${active ? " block--active" : ""}`}
      data-block-type="callout"
      data-active={active ? "true" : "false"}
      aria-label={meta.label}
    >
      <div className="block-callout__title">
        <span aria-hidden="true">{meta.icon}</span> {meta.label}
      </div>
      <p className="block-callout__text">{block.text_en}</p>
    </aside>
  );
}
