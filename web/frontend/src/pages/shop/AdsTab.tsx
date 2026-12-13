import { useState } from "react";
import { api, fmtTime, vnd, type Overview, type ShopSummary } from "./shopApi";
import { Badge, Card, errMsg, Field, Notice, useAsync } from "./ui";

type Summary = {
  currency: string;
  summary_vi: string;
  rows: { name: string; spend: number; impressions: number; clicks: number; messages: number; cost_per_message: number | null }[];
  totals: { spend: number; impressions: number; clicks: number; messages: number; orders: number; cost_per_message: number | null; cost_per_order: number | null };
};
type Proposal = {
  name: string;
  objective: string;
  daily_budget: number;
  targeting: Record<string, unknown>;
  copy: { headline: string; primary_text: string; description: string; link: string };
  status: string;
};
type Draft = { id: number; name: string; status: string; daily_budget: number; objective: string; fb_campaign_id: string; created_at: string };

const RANGES: [string, string][] = [
  ["today", "Hôm nay"],
  ["yesterday", "Hôm qua"],
  ["last_7d", "7 ngày qua"],
  ["last_30d", "30 ngày qua"],
];

export default function AdsTab({ shop, overview, reloadOverview, goto }: { shop: ShopSummary; overview: Overview; reloadOverview: () => void; goto: (t: string) => void }) {
  const allowed = overview.plan.features.ads;
  const connected = !!overview.ad_account;
  const [range, setRange] = useState("last_7d");
  const [acct, setAcct] = useState("");
  const [tok, setTok] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);
  const [proposals, setProposals] = useState<Proposal[]>([]);
  const [busy, setBusy] = useState(false);

  const summary = useAsync(
    () => (allowed && connected ? api<Summary>(`/shops/${shop.id}/ads/summary?date_preset=${range}`) : Promise.resolve(null)),
    [shop.id, range, allowed, connected],
  );
  const drafts = useAsync(() => (allowed ? api<{ drafts: Draft[] }>(`/shops/${shop.id}/ads/drafts`) : Promise.resolve(null)), [shop.id, allowed]);

  if (!allowed) {
    return (
      <Card title="Trợ lý Quảng cáo Facebook">
        <p>Tóm tắt hiệu quả quảng cáo bằng tiếng Việt, gợi ý nội dung và đối tượng, tạo bản nháp chiến dịch — có trong gói <strong>Pro</strong> trở lên.</p>
        <button type="button" className="btn btn-primary" onClick={() => goto("billing")}>
          Xem gói dịch vụ
        </button>
      </Card>
    );
  }

  const guard = async (fn: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    setInfo(null);
    try {
      await fn();
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="shop-stack">
      <Notice kind="info">
        🛡️ NaNa <strong>không bao giờ tự bật quảng cáo hoặc tiêu ngân sách</strong>. Mọi chiến dịch tạo ở đây đều ở trạng thái <strong>TẠM DỪNG</strong>; bạn tự xem lại và bật trong Meta Ads Manager.
      </Notice>
      {error && <Notice kind="error" onClose={() => setError(null)}>{error}</Notice>}
      {info && <Notice kind="ok" onClose={() => setInfo(null)}>{info}</Notice>}

      <Card title="Tài khoản quảng cáo">
        {overview.ad_account && (
          <p>
            <strong>{overview.ad_account.name || overview.ad_account.ad_account_id}</strong> <span className="shop-muted">({overview.ad_account.ad_account_id} · {overview.ad_account.currency})</span>{" "}
            <Badge tone="ok">Đã kết nối</Badge>
          </p>
        )}
        <div className="shop-form-row">
          <Field label="Ad Account ID" hint="Chỉ gồm số, không cần «act_»">
            <input value={acct} onChange={(e) => setAcct(e.target.value)} inputMode="numeric" placeholder="1234567890" />
          </Field>
          <Field label="Marketing API token" hint="Cần quyền ads_read + ads_management. Được mã hóa khi lưu.">
            <input type="password" autoComplete="off" value={tok} onChange={(e) => setTok(e.target.value)} />
          </Field>
          <button
            type="button"
            className="btn btn-primary"
            disabled={busy || !acct || !tok}
            onClick={() =>
              guard(async () => {
                await api(`/shops/${shop.id}/ads/account`, { method: "POST", json: { ad_account_id: acct, access_token: tok } });
                setTok("");
                reloadOverview();
              })
            }
          >
            {connected ? "Cập nhật" : "Kết nối"}
          </button>
        </div>
      </Card>

      {connected && (
        <Card
          title="Hiệu quả quảng cáo"
          actions={
            <select aria-label="Khoảng thời gian" value={range} onChange={(e) => setRange(e.target.value)}>
              {RANGES.map(([k, l]) => (
                <option key={k} value={k}>
                  {l}
                </option>
              ))}
            </select>
          }
        >
          {summary.error && <Notice kind="error">{summary.error}</Notice>}
          {summary.data && (
            <>
              <p className="shop-summary">{summary.data.summary_vi}</p>
              <div className="shop-kpis">
                <div><span>Chi tiêu</span><strong>{vnd(summary.data.totals.spend)}</strong></div>
                <div><span>Hiển thị</span><strong>{summary.data.totals.impressions.toLocaleString("vi-VN")}</strong></div>
                <div><span>Lượt nhấp</span><strong>{summary.data.totals.clicks.toLocaleString("vi-VN")}</strong></div>
                <div><span>Tin nhắn</span><strong>{summary.data.totals.messages}</strong></div>
                <div><span>Chi phí/tin nhắn</span><strong>{vnd(summary.data.totals.cost_per_message)}</strong></div>
                <div><span>Chi phí/đơn</span><strong>{vnd(summary.data.totals.cost_per_order)}</strong></div>
              </div>
              {summary.data.rows.length > 0 && (
                <div className="shop-table-wrap">
                  <table className="shop-table">
                    <thead>
                      <tr><th>Chiến dịch</th><th>Chi tiêu</th><th>Hiển thị</th><th>Nhấp</th><th>Tin nhắn</th><th>Chi phí/tin</th></tr>
                    </thead>
                    <tbody>
                      {summary.data.rows.map((r) => (
                        <tr key={r.name}>
                          <td>{r.name}</td><td>{vnd(r.spend)}</td><td>{r.impressions.toLocaleString("vi-VN")}</td><td>{r.clicks}</td><td>{r.messages}</td><td>{vnd(r.cost_per_message)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </>
          )}
        </Card>
      )}

      <Card
        title="Gợi ý quảng cáo bằng AI"
        actions={
          <button type="button" className="btn btn-primary" disabled={busy} onClick={() => guard(async () => setProposals((await api<{ proposals: Proposal[] }>(`/shops/${shop.id}/ads/proposals`, { method: "POST", json: {} })).proposals))}>
            Tạo gợi ý từ danh mục sản phẩm
          </button>
        }
      >
        {proposals.length === 0 && <p className="shop-muted">NaNa viết nội dung quảng cáo và đề xuất đối tượng từ danh mục sản phẩm/giá trong «Kiến thức Shop». Chưa gửi gì lên Facebook.</p>}
        <div className="shop-proposals">
          {proposals.map((p, i) => (
            <article key={i} className="shop-proposal">
              <h4>{p.copy.headline || p.name}</h4>
              <p className="shop-pre">{p.copy.primary_text}</p>
              <p className="shop-muted">
                Mục tiêu: {p.objective} · Ngân sách ngày: {vnd(p.daily_budget)} · VN, 18–55 tuổi
              </p>
              <button
                type="button"
                className="btn btn-secondary"
                disabled={busy || !connected}
                title={connected ? "" : "Kết nối tài khoản quảng cáo trước"}
                onClick={() =>
                  guard(async () => {
                    await api(`/shops/${shop.id}/ads/drafts`, { method: "POST", json: p });
                    setInfo("Đã tạo bản nháp ở trạng thái TẠM DỪNG. Hãy xem lại trong Meta Ads Manager trước khi bật.");
                    drafts.reload();
                  })
                }
              >
                Tạo bản nháp (TẠM DỪNG)
              </button>
            </article>
          ))}
        </div>
      </Card>

      <Card title="Bản nháp chiến dịch">
        {drafts.data?.drafts.length === 0 && <p className="shop-muted">Chưa có bản nháp.</p>}
        <ul className="shop-list">
          {drafts.data?.drafts.map((d) => (
            <li key={d.id}>
              <span>
                <strong>{d.name}</strong>
                <div className="shop-muted">{vnd(d.daily_budget)}/ngày · {fmtTime(d.created_at)} · ID {d.fb_campaign_id}</div>
              </span>
              <Badge tone="warn">{d.status === "PAUSED" ? "TẠM DỪNG" : d.status}</Badge>
            </li>
          ))}
        </ul>
      </Card>
    </div>
  );
}
