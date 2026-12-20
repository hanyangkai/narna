import { useState, type ReactNode } from "react";

type Props = {
  label: string;
  summary?: string;
  defaultOpen?: boolean;
  children: ReactNode;
};

/** Compact Claude-style expandable disclosure for thinking / tools / sources. */
export default function AskDisclosure({ label, summary, defaultOpen = false, children }: Props) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <div className={`ask-disclosure ${open ? "open" : ""}`}>
      <button type="button" className="ask-disclosure-toggle" onClick={() => setOpen((v) => !v)} aria-expanded={open}>
        <span className="ask-disclosure-chevron" aria-hidden>
          {open ? "▾" : "▸"}
        </span>
        <span className="ask-disclosure-label">{label}</span>
        {summary && !open && <span className="ask-disclosure-summary">{summary}</span>}
      </button>
      {open && <div className="ask-disclosure-body">{children}</div>}
    </div>
  );
}
