import type { ReactNode } from "react";
import { motion } from "motion/react";
import { EASE } from "../../components/fx/easing";
import { useT } from "../../i18n";
import { statusWord } from "../../lib/steps";

export type WorkStep = { name: string; status: string };

const MARKS: Record<string, string> = { done: "✓", completed: "✓", blocked: "!", failed: "!" };

/** One piece of work inside the conversation: what it is, who does it, where it stands. */
export function WorkCard({ title, who, status, steps = [], detail, children }: {
  title: string;
  who?: string;
  status?: string;
  steps?: WorkStep[];
  detail?: string;
  children?: ReactNode;
}) {
  const t = useT();
  const word = (value: string) => (["open", "active", "done", "blocked"].includes(value) ? t(`task.${value}` as "task.open") : statusWord(t, value));
  return (
    <motion.section className="app-work-card" aria-label={title} initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.36, ease: [...EASE] }}>
      <div className="app-work-head">
        <strong>{title}</strong>
        {status ? <span className={`app-work-status is-${status}`}>{statusWord(t, status)}</span> : null}
      </div>
      {who ? <p className="app-muted">{who}</p> : null}
      {detail ? <p className="app-approval-detail">{detail}</p> : null}
      {steps.length > 0 ? (
        <ul>
          {steps.map((step) => (
            <li key={step.name}><span aria-hidden="true">{MARKS[step.status] || "·"}</span>{step.name}<em>{word(step.status)}</em></li>
          ))}
        </ul>
      ) : null}
      {children ? <div className="app-work-actions">{children}</div> : null}
    </motion.section>
  );
}
