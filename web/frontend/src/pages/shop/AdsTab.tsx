import { useState } from "react";
import { api, fmtTime, formatMoney, type Overview, type ShopSummary } from "./shopApi";
import { Badge, Card, errMsg, Field, Notice, useAsync, type Lang } from "./ui";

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

export default function AdsTab({ shop, overview, reloadOverview, goto, lang = "en" }: { shop: ShopSummary; overview: Overview; reloadOverview: () => void; goto: (t: string) => void; lang?: Lang }) {
  const en = lang === "en";
  const allowed = overview.plan.features.ads;
  const connected = !!overview.ad_account;
  const [range, setRange] = useState("last_7d");
  const [acct, setAcct] = useState("");
  const [tok, setTok] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);
  const [proposals, setProposals] = useState<Proposal[]>([]);
  const [busy, setBusy] = useState(false);
  const currency = overview.ad_account?.currency || shop.currency || "VND";
  const money = (n: number | null | undefined) => formatMoney(n, currency, lang);
  const ranges: [string, string][] = [
    ["today", en ? "Today" : "Hôm nay"],
    ["yesterday", en ? "Yesterday" : "Hôm qua"],
    ["last_7d", en ? "Last 7 days" : "7 ngày qua"],
    ["last_30d", en ? "Last 30 days" : "30 ngày qua"],
  ];

  const summary = useAsync(
    () => (allowed && connected ? api<Summary>(`/shops/${shop.id}/ads/summary?date_preset=${range}`) : Promise.resolve(null)),
    [shop.id, range, allowed, connected],
  );
  const drafts = useAsync(() => (allowed ? api<{ drafts: Draft[] }>(`/shops/${shop.id}/ads/drafts`) : Promise.resolve(null)), [shop.id, allowed]);

  if (!allowed) {
    return (
      <Card title={en ? "Facebook ads assistant" : "Trợ lý Quảng cáo Facebook"}>
        <p>{en ? "Summarize ad results, suggest copy and audience, and create a campaign draft. Included with Pro and Business." : <>Tóm tắt hiệu quả quảng cáo bằng tiếng Việt, gợi ý nội dung và đối tượng, tạo bản nháp chiến dịch — mở với gói <strong>Pro</strong> hoặc <strong>Business</strong>.</>}</p>
        <button type="button" className="btn btn-primary" onClick={() => goto("billing")}>
          {en ? "Upgrade" : "Nâng cấp"}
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
        {en ? "Nana never turns ads on or spends budget. Every campaign created here stays PAUSED. You review and enable it in Meta Ads Manager." : <>🛡️ Nana <strong>không bao giờ tự bật quảng cáo hoặc tiêu ngân sách</strong>. Mọi chiến dịch tạo ở đây đều ở trạng thái <strong>TẠM DỪNG</strong>; bạn tự xem lại và bật trong Meta Ads Manager.</>}
      </Notice>
      {error && <Notice kind="error" onClose={() => setError(null)}>{error}</Notice>}
      {info && <Notice kind="ok" onClose={() => setInfo(null)}>{info}</Notice>}

      <Card title={en ? "Ad account" : "Tài khoản quảng cáo"}>
        {overview.ad_account && (
          <p>
            <strong>{overview.ad_account.name || overview.ad_account.ad_account_id}</strong> <span className="shop-muted">({overview.ad_account.ad_account_id} · {overview.ad_account.currency})</span>{" "}
            <Badge tone="ok">{en ? "Connected" : "Đã kết nối"}</Badge>
          </p>
        )}
        <div className="shop-form-row">
          <Field label="Ad Account ID" hint={en ? "Numbers only. The act_ prefix is not needed." : "Chỉ gồm số, không cần «act_»"}>
            <input value={acct} onChange={(e) => setAcct(e.target.value)} inputMode="numeric" placeholder="1234567890" />
          </Field>
          <Field label="Marketing API token" hint={en ? "Needs ads_read and ads_management. Encrypted when stored." : "Cần quyền ads_read + ads_management. Được mã hóa khi lưu."}>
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
            {connected ? (en ? "Update" : "Cập nhật") : en ? "Connect" : "Kết nối"}
          </button>
        </div>
      </Card>

      {connected && (
        <Card
          title={en ? "Ad performance" : "Hiệu quả quảng cáo"}
          actions={
            <select aria-label={en ? "Date range" : "Khoảng thời gian"} value={range} onChange={(e) => setRange(e.target.value)}>
              {ranges.map(([k, l]) => (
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
                <div><span>{en ? "Spend" : "Chi tiêu"}</span><strong>{money(summary.data.totals.spend)}</strong></div>
                <div><span>{en ? "Impressions" : "Hiển thị"}</span><strong>{summary.data.totals.impressions.toLocaleString(en ? "en-US" : "vi-VN")}</strong></div>
                <div><span>{en ? "Clicks" : "Lượt nhấp"}</span><strong>{summary.data.totals.clicks.toLocaleString(en ? "en-US" : "vi-VN")}</strong></div>
                <div><span>{en ? "Messages" : "Tin nhắn"}</span><strong>{summary.data.totals.messages}</strong></div>
                <div><span>{en ? "Cost per message" : "Chi phí/tin nhắn"}</span><strong>{money(summary.data.totals.cost_per_message)}</strong></div>
                <div><span>{en ? "Cost per order" : "Chi phí/đơn"}</span><strong>{money(summary.data.totals.cost_per_order)}</strong></div>
              </div>
              {summary.data.rows.length > 0 && (
                <div className="shop-table-wrap">
                  <table className="shop-table">
                    <thead>
                      <tr><th>{en ? "Campaign" : "Chiến dịch"}</th><th>{en ? "Spend" : "Chi tiêu"}</th><th>{en ? "Impressions" : "Hiển thị"}</th><th>{en ? "Clicks" : "Nhấp"}</th><th>{en ? "Messages" : "Tin nhắn"}</th><th>{en ? "Cost / message" : "Chi phí/tin"}</th></tr>
                    </thead>
                    <tbody>
                      {summary.data.rows.map((r) => (
                        <tr key={r.name}>
                          <td>{r.name}</td><td>{money(r.spend)}</td><td>{r.impressions.toLocaleString(en ? "en-US" : "vi-VN")}</td><td>{r.clicks}</td><td>{r.messages}</td><td>{money(r.cost_per_message)}</td>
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
        title={en ? "Ad suggestions" : "Gợi ý quảng cáo bằng AI"}
        actions={
          <button type="button" className="btn btn-primary" disabled={busy} onClick={() => guard(async () => setProposals((await api<{ proposals: Proposal[] }>(`/shops/${shop.id}/ads/proposals`, { method: "POST", json: {} })).proposals))}>
            {en ? "Suggest from the product catalog" : "Tạo gợi ý từ danh mục sản phẩm"}
          </button>
        }
      >
        {proposals.length === 0 && <p className="shop-muted">{en ? "Nana drafts ad copy and an audience from the product catalog in Knowledge. Nothing is sent to Facebook yet." : "Nana viết nội dung quảng cáo và đề xuất đối tượng từ danh mục sản phẩm/giá trong «Kiến thức Shop». Chưa gửi gì lên Facebook."}</p>}
        <div className="shop-proposals">
          {proposals.map((p, i) => (
            <article key={i} className="shop-proposal">
              <h4>{p.copy.headline || p.name}</h4>
              <p className="shop-pre">{p.copy.primary_text}</p>
              <p className="shop-muted">
                {en ? "Objective" : "Mục tiêu"}: {p.objective} · {en ? "Daily budget" : "Ngân sách ngày"}: {money(p.daily_budget)} · {en ? "Audience as proposed" : "VN, 18–55 tuổi"}
              </p>
              <button
                type="button"
                className="btn btn-secondary"
                disabled={busy || !connected}
                title={connected ? "" : en ? "Connect an ad account first" : "Kết nối tài khoản quảng cáo trước"}
                onClick={() =>
                  guard(async () => {
                    await api(`/shops/${shop.id}/ads/drafts`, { method: "POST", json: p });
                    setInfo(en ? "Draft created and left PAUSED. Review it in Meta Ads Manager before enabling." : "Đã tạo bản nháp ở trạng thái TẠM DỪNG. Hãy xem lại trong Meta Ads Manager trước khi bật.");
                    drafts.reload();
                  })
                }
              >
                {en ? "Create paused draft" : "Tạo bản nháp (TẠM DỪNG)"}
              </button>
            </article>
          ))}
        </div>
      </Card>

      <Card title={en ? "Campaign drafts" : "Bản nháp chiến dịch"}>
        {drafts.data?.drafts.length === 0 && <p className="shop-muted">{en ? "No drafts yet." : "Chưa có bản nháp."}</p>}
        <ul className="shop-list">
          {drafts.data?.drafts.map((d) => (
            <li key={d.id}>
              <span>
                <strong>{d.name}</strong>
                <div className="shop-muted">{money(d.daily_budget)}/{en ? "day" : "ngày"} · {fmtTime(d.created_at, lang)} · ID {d.fb_campaign_id}</div>
              </span>
              <Badge tone="warn">{d.status === "PAUSED" ? (en ? "PAUSED" : "TẠM DỪNG") : d.status}</Badge>
            </li>
          ))}
        </ul>
      </Card>
    </div>
  );
}
