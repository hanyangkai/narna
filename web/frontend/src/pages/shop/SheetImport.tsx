import { useRef, useState } from "react";
import { api, type ShopSummary } from "./shopApi";
import { errMsg, Notice, t, type Lang } from "./ui";

type Kind = "customers" | "products";
type Preview = {
  columns: string[]; mapping: Record<string, number>; sample: string[][]; need: string; new: number; updated: number; unchanged: number; skipped: number;
  problems: { row: number; name: string; reason: string }[];
};

const FIELDS: Record<Kind, [string, string, string][]> = {
  customers: [["name", "Tên khách", "Name"], ["phone", "Số điện thoại", "Phone"], ["email", "Email", "Email"], ["address", "Địa chỉ", "Address"], ["tags", "Nhóm, thẻ", "Tags"], ["note", "Ghi chú", "Note"]],
  products: [["name", "Tên hàng", "Name"], ["price", "Giá bán", "Price"], ["old_price", "Giá cũ", "Old price"], ["cost", "Giá vốn", "Cost"], ["stock", "Tồn kho", "Stock"], ["unit", "Đơn vị", "Unit"], ["note", "Ghi chú", "Note"]],
};

const base64 = (file: File) => new Promise<string>((resolve, reject) => {
  const reader = new FileReader();
  reader.onload = () => resolve(String(reader.result).split(",")[1] || "");
  reader.onerror = () => reject(reader.error);
  reader.readAsDataURL(file);
});

/** Pick a file, check the columns and the counts, then import. Nothing is saved before the last step. */
export default function SheetImport({ shop, lang, kind, onDone }: { shop: ShopSummary; lang: Lang; kind: Kind; onDone: () => void }) {
  const picker = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<{ filename: string; content: string } | null>(null);
  const [seen, setSeen] = useState<Preview | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [done, setDone] = useState("");

  const send = async (step: "preview" | "run", source: { filename: string; content: string }, mapping?: Record<string, number>) => {
    setBusy(true);
    setError("");
    setDone("");
    try {
      const out = await api<Preview>(`/shops/${shop.id}/import/${step}`, { method: "POST", json: { kind, ...source, mapping } });
      if (step === "preview") {
        setFile(source);
        setSeen(out);
      } else {
        setFile(null);
        setSeen(null);
        setDone(t(lang, `Đã nhập: ${out.new} mới, ${out.updated} cập nhật, ${out.unchanged} giữ nguyên, ${out.skipped} dòng bỏ qua.`, `Imported: ${out.new} new, ${out.updated} updated, ${out.unchanged} unchanged, ${out.skipped} rows skipped.`));
        onDone();
      }
    } catch (err) {
      setError(errMsg(err));
    } finally {
      setBusy(false);
    }
  };
  const pick = async (chosen?: File) => {
    if (!chosen) return;
    if (chosen.size > 5 * 1024 * 1024) {
      setError(t(lang, "File lớn hơn 5 MB. Hãy tách thành nhiều file.", "The file is larger than 5 MB. Split it."));
      return;
    }
    try {
      await send("preview", { filename: chosen.name, content: await base64(chosen) });
    } catch (err) {
      setError(errMsg(err));
    }
  };

  return (
    <div className="shop-stack">
      <input ref={picker} type="file" hidden accept=".xlsx,.csv" onChange={(e) => { void pick(e.target.files?.[0]); e.target.value = ""; }} />
      <div>
        <button type="button" className="btn btn-secondary btn-sm" disabled={busy} onClick={() => picker.current?.click()}>
          {busy && !seen ? t(lang, "Đang đọc file…", "Reading…") : t(lang, "Nhập từ Excel", "Import from Excel")}
        </button>
      </div>
      {error && <Notice kind="error" onClose={() => setError("")}>{error}</Notice>}
      {done && <Notice kind="ok" onClose={() => setDone("")}>{done}</Notice>}
      {seen && file && (
        <section aria-label={t(lang, "Kiểm tra trước khi nhập", "Check before import")}>
          <p><strong>{file.filename}</strong>. {t(lang, "Kiểm tra cột nào là thông tin gì, rồi bấm Nhập.", "Check which column is which, then press Import.")}</p>
          <div className="sheet-map">
            {FIELDS[kind].map(([field, vi, en]) => (
              <label key={field}>
                {t(lang, vi, en)}
                <select value={seen.mapping[field] ?? ""} disabled={busy} onChange={(e) => {
                  const mapping = { ...seen.mapping };
                  if (e.target.value === "") delete mapping[field];
                  else mapping[field] = Number(e.target.value);
                  void send("preview", file, mapping);
                }}>
                  <option value="">{t(lang, "Không có", "None")}</option>
                  {seen.columns.map((column, index) => <option key={index} value={index}>{column}</option>)}
                </select>
              </label>
            ))}
          </div>
          <div className="shop-table-wrap">
            <table className="shop-table">
              <thead><tr>{seen.columns.map((column, index) => <th key={index}>{column}</th>)}</tr></thead>
              <tbody>{seen.sample.map((row, index) => <tr key={index}>{row.map((cell, at) => <td key={at}>{cell}</td>)}</tr>)}</tbody>
            </table>
          </div>
          {seen.need ? <p role="alert">{seen.need}</p> : (
            <p>{t(lang, `Sẽ thêm ${seen.new} mới, cập nhật ${seen.updated}, giữ nguyên ${seen.unchanged}, bỏ qua ${seen.skipped} dòng.`, `${seen.new} new, ${seen.updated} updated, ${seen.unchanged} unchanged, ${seen.skipped} rows skipped.`)}</p>
          )}
          {seen.problems.length > 0 && (
            <details>
              <summary>{t(lang, "Dòng cần xem lại", "Rows to check")}</summary>
              <ul>{seen.problems.map((row, index) => <li key={index}>{t(lang, `Dòng ${row.row}`, `Row ${row.row}`)}{row.name ? ` (${row.name})` : ""}: {row.reason}</li>)}</ul>
            </details>
          )}
          <div className="sheet-actions">
            <button type="button" className="btn btn-primary" disabled={busy || Boolean(seen.need) || seen.new + seen.updated === 0} onClick={() => void send("run", file, seen.mapping)}>{t(lang, "Nhập", "Import")}</button>
            <button type="button" className="btn btn-secondary" disabled={busy} onClick={() => { setSeen(null); setFile(null); }}>{t(lang, "Đóng", "Close")}</button>
          </div>
        </section>
      )}
    </div>
  );
}
