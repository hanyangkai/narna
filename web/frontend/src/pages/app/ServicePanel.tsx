import { type FormEvent, useEffect, useState } from "react";
import { addService, loadMyServices, removeService, type NewServiceListing, type ServiceListing, type ServiceUnit } from "../../api";
import { useT } from "../../i18n";
import type { TranslationKey } from "../../i18n/en";

const EMPTY: NewServiceListing = {
  name: "", service: "", about: "", area: "", priceFrom: null, priceTo: null, unit: "job", phone: "", link: "", agreePublic: false,
};

export function serviceErrorKey(error: unknown): TranslationKey {
  const raw = error instanceof Error ? error.message : String(error);
  if (raw.includes("phone is not")) return "service.error.phone";
  if (raw.includes("link must start")) return "service.error.link";
  if (raw.includes("phone number or a link")) return "service.error.contact";
  if (raw.includes("priceTo") || raw.includes("priceFrom")) return "service.error.price";
  if (raw.includes("services for one account")) return "service.error.limit";
  return "service.error.other";
}

const amount = (value: string): number | null => {
  const digits = value.replace(/\D/g, "");
  return digits ? Number(digits) : null;
};
const shown = (value: number | null) => (value === null ? "" : value.toLocaleString("vi-VN"));

/** List your own service so that NARNA offers it to people who ask. Hidden while listings are off. */
export function ServicePanel({ apiKey }: { apiKey: string }) {
  const t = useT();
  const [enabled, setEnabled] = useState(false);
  const [units, setUnits] = useState<ServiceUnit[]>([]);
  const [services, setServices] = useState<ServiceListing[]>([]);
  const [form, setForm] = useState<NewServiceListing>(EMPTY);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<TranslationKey | null>(null);

  const load = () => loadMyServices(apiKey).then((data) => {
    setEnabled(data.enabled);
    setUnits(data.units);
    setServices(data.services);
  });

  useEffect(() => {
    void load().catch(() => setEnabled(false));
  }, [apiKey]);

  if (!enabled) return null;

  const act = async (work: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    try {
      await work();
      await load();
    } catch (err) {
      setError(serviceErrorKey(err));
    } finally {
      setBusy(false);
    }
  };
  const set = (patch: Partial<NewServiceListing>) => setForm((prev) => ({ ...prev, ...patch }));

  return (
    <section className="app-services">
      <h3>{t("service.title")}</h3>
      <p className="app-muted">{t("service.lead")}</p>
      {services.map((row) => (
        <div key={row.id} className="app-work-card">
          <div className="app-work-head"><strong>{row.service}</strong><span className="app-work-status">{row.price || t("service.noPrice")}</span></div>
          <p className="app-muted">{[row.name, row.area, row.phone, row.link].filter(Boolean).join(" · ")}</p>
          <div className="app-work-actions">
            <button type="button" disabled={busy} onClick={() => void act(() => removeService(row.id, apiKey))}>{t("service.remove")}</button>
          </div>
        </div>
      ))}
      <form className="app-form" onSubmit={(event: FormEvent) => {
        event.preventDefault();
        void act(async () => { await addService(form, apiKey); setForm(EMPTY); });
      }}>
        <label>{t("service.service")}<input required maxLength={120} placeholder={t("service.serviceHint")} value={form.service} onChange={(event) => set({ service: event.target.value })} /></label>
        <label>{t("service.name")}<input required maxLength={80} value={form.name} onChange={(event) => set({ name: event.target.value })} /></label>
        <label>{t("service.area")}<input required maxLength={120} placeholder={t("service.areaHint")} value={form.area} onChange={(event) => set({ area: event.target.value })} /></label>
        <label>{t("service.priceFrom")}<input inputMode="numeric" value={shown(form.priceFrom)} onChange={(event) => set({ priceFrom: amount(event.target.value) })} /></label>
        <label>{t("service.priceTo")}<input inputMode="numeric" value={shown(form.priceTo)} onChange={(event) => set({ priceTo: amount(event.target.value) })} /></label>
        <label>{t("service.unit")}
          <select value={form.unit} onChange={(event) => set({ unit: event.target.value as ServiceUnit })}>
            {units.map((unit) => <option key={unit} value={unit}>{t(`service.unit.${unit}`)}</option>)}
          </select>
        </label>
        <label>{t("service.phone")}<input type="tel" value={form.phone} onChange={(event) => set({ phone: event.target.value })} /></label>
        <label>{t("service.link")}<input type="url" placeholder="https://" value={form.link} onChange={(event) => set({ link: event.target.value })} /></label>
        <label>{t("service.about")}<textarea rows={3} maxLength={500} value={form.about} onChange={(event) => set({ about: event.target.value })} /></label>
        <fieldset className="app-loan-kinds">
          <label><input type="checkbox" checked={form.agreePublic} onChange={() => set({ agreePublic: !form.agreePublic })} /> {t("service.agree")}</label>
        </fieldset>
        {error && <p className="app-error-inline" role="alert">{t(error)}</p>}
        <button type="submit" className="app-card-action" disabled={busy || !form.agreePublic}>{t("service.add")}</button>
      </form>
    </section>
  );
}
