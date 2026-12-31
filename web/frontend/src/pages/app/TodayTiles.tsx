import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useLang } from "../../i18n";
import { useMoneyApi, vnd } from "./moneyApi";

type Today = { money: { in: number; out: number; monthLeft: number; monthCount: number } | null; owed: number; overdue: number };

/** The numbers an owner looks for first. A new account has none yet, so nothing is shown instead of a row of zeros. */
export function TodayTiles({ apiKey, waiting }: { apiKey: string; waiting: number }) {
  const { t } = useLang();
  const call = useMoneyApi(apiKey);
  const [today, setToday] = useState<Today | null>(null);
  useEffect(() => {
    let gone = false;
    // The chat works without these numbers, so a failure only leaves them out.
    call("/v1/business-today").then((out: Today) => { if (!gone) setToday(out); }, () => undefined);
    return () => { gone = true; };
  }, [call]);
  const tiles: Array<{ label: string; value: string; to: string; note?: string }> = [];
  if (today?.money?.monthCount) {
    tiles.push({ label: t("today.in"), value: vnd(today.money.in), to: "/money?tab=book" });
    tiles.push({ label: t("today.out"), value: vnd(today.money.out), to: "/money?tab=book" });
    tiles.push({ label: t("today.month"), value: vnd(today.money.monthLeft), to: "/money?tab=book" });
  }
  if (today?.owed) tiles.push({ label: t("today.owed"), value: vnd(today.owed), to: "/money", note: today.overdue ? `${t("today.overdue")} ${vnd(today.overdue)}` : undefined });
  if (waiting) tiles.push({ label: t("today.waiting"), value: String(waiting), to: "/runs" });
  if (!tiles.length) return null;
  return (
    <nav className="app-today" aria-label={t("today.label")}>
      {tiles.map((tile) => (
        <Link key={tile.label} to={tile.to}><span>{tile.label}</span><strong>{tile.value}</strong>{tile.note ? <em>{tile.note}</em> : null}</Link>
      ))}
    </nav>
  );
}
