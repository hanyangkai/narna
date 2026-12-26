import { useState, type FormEvent } from "react";
import { useLang } from "../../i18n";
import { api, type ShopSummary } from "./shopApi";
import { errMsg, Notice } from "./ui";

/** Which shop is open, plus adding and renaming shops. Only the account's owner can add or rename. */
export default function ShopSwitcher({
  shops,
  current,
  canManage,
  onOpen,
  onChanged,
}: {
  shops: ShopSummary[];
  current: ShopSummary;
  canManage: boolean;
  onOpen: (id: number, isNew?: boolean) => void;
  onChanged: () => void;
}) {
  const { t } = useLang();
  const [form, setForm] = useState<"add" | "rename" | null>(null);
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const open = (next: "add" | "rename") => {
    setForm(form === next ? null : next);
    setName(next === "rename" ? current.name : "");
    setError(null);
  };

  const save = async (e: FormEvent) => {
    e.preventDefault();
    const value = name.trim();
    if (!value || busy) return;
    setBusy(true);
    setError(null);
    try {
      if (form === "add") {
        const out = await api<{ shop: ShopSummary }>("/shops", { method: "POST", json: { name: value } });
        onOpen(out.shop.id, true);
      } else {
        await api(`/shops/${current.id}`, { method: "PATCH", json: { name: value } });
        onChanged();
      }
      setForm(null);
    } catch (err) {
      setError(errMsg(err));
    } finally {
      setBusy(false);
    }
  };

  if (!canManage && shops.length < 2) return null;
  return (
    <div className="shop-switcher">
      <div className="shop-switcher-row">
        {shops.length > 1 ? (
          <select aria-label={t("social.shopOpen")} value={current.id} onChange={(e) => { setForm(null); onOpen(Number(e.target.value)); }}>
            {shops.map((s) => (
              <option key={s.id} value={s.id}>{s.name}</option>
            ))}
          </select>
        ) : (
          <strong>{current.name}</strong>
        )}
        {canManage && (
          <>
            <button type="button" className="shop-link" aria-expanded={form === "rename"} onClick={() => open("rename")}>{t("social.shopRename")}</button>
            <button type="button" className="shop-link" aria-expanded={form === "add"} onClick={() => open("add")}>{t("social.shopAdd")}</button>
          </>
        )}
      </div>
      {form && (
        <form className="shop-switcher-row" onSubmit={save}>
          <input autoFocus aria-label={t("social.shopName")} placeholder={t("social.shopName")} maxLength={120} value={name} onChange={(e) => setName(e.target.value)} />
          <button type="submit" className="btn btn-primary" disabled={busy || !name.trim()}>{form === "add" ? t("social.shopCreate") : t("social.shopSave")}</button>
          <button type="button" className="btn btn-ghost" onClick={() => setForm(null)}>{t("social.shopCancel")}</button>
        </form>
      )}
      {form === "add" && <p className="shop-muted">{t("social.shopAddNote")}</p>}
      {error && <Notice kind="error" onClose={() => setError(null)}>{error}</Notice>}
    </div>
  );
}
