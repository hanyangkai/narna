import { useState } from "react";
import { api, type ShopSummary } from "./shopApi";
import { Badge, Card, errMsg, Field, Notice, useAsync, type Lang } from "./ui";

type Addon = {
  key: string;
  title: string;
  description: string;
  implemented: boolean;
  enabled: boolean;
  configured: boolean;
  plan_allowed: boolean;
  config: Record<string, string>;
  config_fields: { name: string; label: string; secret: boolean; required?: boolean }[];
};

function AddonCard({ shop, addon, reload, lang }: { shop: ShopSummary; addon: Addon; reload: () => void; lang: Lang }) {
  const en = lang === "en";
  const [cfg, setCfg] = useState<Record<string, string>>(addon.config);
  const [msg, setMsg] = useState<{ kind: "ok" | "error"; text: string } | null>(null);
  const [busy, setBusy] = useState(false);

  const save = async (enabled: boolean) => {
    setBusy(true);
    setMsg(null);
    try {
      await api(`/shops/${shop.id}/addons/${addon.key}`, { method: "PUT", json: { enabled, config: cfg } });
      setMsg({ kind: "ok", text: enabled ? (en ? "Add-on enabled" : "Đã bật tiện ích") : en ? "Saved or turned off" : "Đã lưu / tắt tiện ích" });
      reload();
    } catch (e) {
      setMsg({ kind: "error", text: errMsg(e) });
    } finally {
      setBusy(false);
    }
  };

  const test = async () => {
    setBusy(true);
    setMsg(null);
    try {
      await api(`/shops/${shop.id}/addons/${addon.key}/test`, { method: "POST" });
      setMsg({ kind: "ok", text: en ? "Test message sent" : "Đã gửi tin nhắn thử" });
    } catch (e) {
      setMsg({ kind: "error", text: errMsg(e) });
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card
      title={addon.title}
      actions={addon.implemented ? addon.enabled ? <Badge tone="ok">{en ? "On" : "Đang bật"}</Badge> : <Badge tone="muted">{en ? "Off" : "Đang tắt"}</Badge> : <Badge tone="muted">{en ? "Coming soon" : "Sắp ra mắt"}</Badge>}
    >
      <p>{addon.description}</p>
      {msg && <Notice kind={msg.kind} onClose={() => setMsg(null)}>{msg.text}</Notice>}
      <div className="shop-form-grid">
        {addon.config_fields.map((f) => (
          <Field key={f.name} label={f.label}>
            <input
              type={f.secret ? "password" : "text"}
              autoComplete="off"
              value={cfg[f.name] ?? ""}
              disabled={!addon.implemented}
              onChange={(e) => setCfg({ ...cfg, [f.name]: e.target.value })}
            />
          </Field>
        ))}
      </div>
      {addon.implemented ? (
        <div className="shop-post-actions">
          <button type="button" className="btn btn-primary" disabled={busy} onClick={() => save(true)}>
            {addon.enabled ? (en ? "Save settings" : "Lưu cấu hình") : en ? "Save and enable" : "Lưu & bật"}
          </button>
          {addon.enabled && (
            <>
              <button type="button" className="btn btn-secondary" disabled={busy} onClick={test}>
                {en ? "Send test" : "Gửi thử"}
              </button>
              <button type="button" className="btn btn-secondary" disabled={busy} onClick={() => save(false)}>
                {en ? "Turn off" : "Tắt"}
              </button>
            </>
          )}
        </div>
      ) : (
        <p className="shop-muted">{en ? "Settings become available when this add-on is released." : "Cấu hình sẽ khả dụng khi tiện ích được phát hành."}</p>
      )}
    </Card>
  );
}

export default function AddonsTab({ shop, lang = "en" }: { shop: ShopSummary; lang?: Lang }) {
  const en = lang === "en";
  const addons = useAsync(() => api<{ addons: Addon[] }>(`/shops/${shop.id}/addons`), [shop.id]);
  return (
    <div className="shop-stack">
      <Notice kind="info">{en ? "Add-ons are optional. Facebook, Instagram, Zalo OA, and Threads work without Telegram or another app. Connect channels under Channels." : "Các tiện ích là tùy chọn — các kênh (Facebook, Instagram, Zalo OA, Threads) hoạt động độc lập, không cần Telegram hay ứng dụng bên thứ ba. Kết nối kênh ở mục «Kênh bán hàng»."}</Notice>
      {addons.error && <Notice kind="error">{addons.error}</Notice>}
      <div className="shop-grid shop-grid-2">
        {addons.data?.addons.filter((a) => a.key !== "zalo_oa").map((a) => (
          <AddonCard key={`${a.key}-${a.enabled}-${a.configured}`} shop={shop} addon={a} reload={addons.reload} lang={lang} />
        ))}
      </div>
    </div>
  );
}
