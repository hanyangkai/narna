import { FormEvent, useEffect, useState } from "react";
import { useT } from "../../i18n";
import { api, API_BASE, notifySocialChannels, type ChannelInfo, type ShopSummary } from "../shop/shopApi";

const SOCIAL_KEYS = new Set(["facebook", "instagram", "zalo", "threads"]);

export function CompanySocialConnect({ onError }: { onError: (value: string | null) => void }) {
  const t = useT();
  const [shop, setShop] = useState<ShopSummary | null>(null);
  const [channels, setChannels] = useState<ChannelInfo[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState("");
  const [note, setNote] = useState("");
  const [pageId, setPageId] = useState("");
  const [pageToken, setPageToken] = useState("");
  const [igId, setIgId] = useState("");

  const reload = async () => {
    setLoading(true);
    onError(null);
    try {
      const listed = await api<{ shops: ShopSummary[] }>("/shops");
      let current = listed.shops[0] || null;
      if (!current) {
        const created = await api<{ shop: ShopSummary }>("/shops", { method: "POST", json: { reuse_if_any: true } });
        current = created.shop;
      }
      const payload = await api<{ channels: ChannelInfo[] }>(`/shops/${current.id}/channels`);
      setShop(current);
      setChannels((payload.channels || []).filter((row) => SOCIAL_KEYS.has(row.key)));
    } catch (err) {
      onError(err instanceof Error ? err.message : String(err));
      setChannels([]);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { void reload(); }, []);

  const run = async (key: string, work: () => Promise<string | void>) => {
    setBusy(key);
    setNote("");
    onError(null);
    try {
      const text = await work();
      if (text) setNote(text);
      notifySocialChannels();
      await reload();
    } catch (err) {
      onError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy("");
    }
  };

  const connectFacebook = (event: FormEvent) => {
    event.preventDefault();
    if (!shop) return;
    void run("facebook", async () => {
      await api(`/shops/${shop.id}/pages`, { method: "POST", json: { page_id: pageId.trim(), access_token: pageToken.trim() } });
      setPageToken("");
      return t("company.socialConnected");
    });
  };

  const connectChannel = (channel: ChannelInfo) => {
    if (!shop) return;
    void run(channel.key, async () => {
      if (channel.key === "instagram") {
        await api(`/shops/${shop.id}/channels/instagram/connect`, { method: "POST", json: igId.trim() ? { ig_user_id: igId.trim() } : {} });
        return t("company.socialConnected");
      }
      const out = await api<{ authorize_url: string; state: string }>(`/shops/${shop.id}/channels/${channel.key}/oauth/connect-url`, { method: "POST" });
      if (channel.mode === "mock") {
        const query = new URLSearchParams({
          code: `mock-${shop.id}`,
          state: out.state,
          ...(channel.key === "zalo" ? { oa_id: `mock-oa-${shop.id}` } : {}),
        });
        await fetch(`${API_BASE}/v1/shop/channels/${channel.key}/oauth/callback?${query}`, { redirect: "manual" });
        return t("company.socialConnected");
      }
      window.location.href = out.authorize_url;
    });
  };

  return (
    <section className="app-company-social">
      <h3>{t("company.socialTitle")}</h3>
      <p className="app-muted">{t("company.socialLead")}</p>
      {loading ? <p className="app-muted">{t("company.socialLoading")}</p> : null}
      {!loading && !shop ? <p className="app-muted">{t("company.noShop")}</p> : null}
      {note ? <p className="app-connect-note">{note}</p> : null}
      <ul className="app-company-social-list">
        {channels.map((channel) => {
          const connected = channel.status === "connected";
          const serverBlocked = channel.mode === "live" && !channel.live_ready;
          return (
            <li key={channel.key} className="app-company-social-card">
              <div>
                <strong>{channel.title}</strong>
                <span>{connected ? t("company.socialConnected") : channel.status === "needs_reauth" ? t("company.socialReconnect") : t("company.socialDisconnected")}</span>
                {channel.accounts[0]?.name ? <span className="app-muted">{channel.accounts[0].name}</span> : null}
                {serverBlocked ? <span className="app-muted">{t("company.socialServerMissing")} {channel.missing_env.join(", ")}</span> : null}
              </div>
              {channel.key === "facebook" ? (
                <form className="app-form" onSubmit={connectFacebook}>
                  <label>{t("company.pageId")}<input value={pageId} onChange={(event) => setPageId(event.target.value)} inputMode="numeric" required disabled={serverBlocked} /></label>
                  <label>{t("company.pageToken")}<input type="password" autoComplete="off" value={pageToken} onChange={(event) => setPageToken(event.target.value)} required disabled={serverBlocked} /></label>
                  <p className="app-muted">{t("company.pageTokenHint")}</p>
                  <button type="submit" className="app-card-action app-card-action-primary" disabled={serverBlocked || busy === "facebook" || !pageId.trim() || !pageToken.trim()}>
                    {connected ? t("company.socialReconnect") : t("company.connectPage")}
                  </button>
                </form>
              ) : (
                <div className="app-company-social-actions">
                  {channel.key === "instagram" ? (
                    <label>{t("company.instagramId")}<input value={igId} onChange={(event) => setIgId(event.target.value)} disabled={serverBlocked} /></label>
                  ) : null}
                  <button type="button" className="app-card-action app-card-action-primary" disabled={Boolean(busy) || serverBlocked} onClick={() => connectChannel(channel)}>
                    {connected ? t("company.socialReconnect") : t("company.connect")}
                  </button>
                </div>
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
}
