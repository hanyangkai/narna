import { useEffect, useState } from "react";
import { PriceWarning, ButtonRows, ReplyButtons } from "./CareButtons";
import type { ButtonStyle, CareButton, RuleRef } from "./care";
import { Remove, useAct, type Props } from "./CareTab";
import { api, fmtTime, type PageInfo } from "./shopApi";
import { Badge, Card, Field, Notice, useAsync } from "./ui";

type Settings = { greeting: string; start_text: string; start_style: ButtonStyle; start_buttons: CareButton[]; menu: CareButton[] };
type Profile = {
  draft: Settings; applied: Settings | null; applied_at: string | null; pending: boolean;
  error: { code: number | null; subcode: number | null; message: string; at: string } | null;
  unlisted_amounts: number[]; limits: { greeting: number; menu: number; menu_title: number };
};

/** Greeting, Get Started and menu of one Page. Saving stays in NARNA; Facebook changes only on "Apply to Page". */
export default function MessengerMenuTab({ shop, lang }: Props) {
  const s = (vi: string, en: string) => (lang === "en" ? en : vi);
  const list = useAsync(async () => {
    const [pages, rules] = await Promise.all([
      api<{ pages: PageInfo[] }>(`/shops/${shop.id}/pages`), api<{ rules: RuleRef[] }>(`/shops/${shop.id}/care/rules`)]);
    return { pages: pages.pages.filter((p) => p.status === "connected" || p.status === "needs_reauth"), rules: rules.rules };
  }, [shop.id]);
  const [picked, setPicked] = useState<number | null>(null);
  const pages = list.data?.pages ?? [];
  const page = pages.find((p) => p.id === picked) ?? pages[0];

  return (
    <div className="shop-stack">
      {list.error && <Notice kind="error">{list.error}</Notice>}
      {list.data && !page && <Notice kind="info">{s("Kết nối một Page Facebook ở mục Kênh rồi quay lại đây.", "Connect a Facebook Page under Channels first.")}</Notice>}
      {pages.length > 1 && (
        <Field label="Page">
          <select value={page?.id} onChange={(e) => setPicked(Number(e.target.value))}>
            {pages.map((p) => <option key={p.id} value={p.id}>{p.name || p.page_id}</option>)}
          </select>
        </Field>
      )}
      {page && <Editor key={page.id} base={`/shops/${shop.id}/pages/${page.id}/messenger-profile`} page={page} rules={list.data?.rules ?? []} s={s} lang={lang} />}
    </div>
  );
}

function Editor({ base, page, rules, s, lang }: { base: string; page: PageInfo; rules: RuleRef[]; s: (vi: string, en: string) => string; lang: Props["lang"] }) {
  const loaded = useAsync(() => api<Profile>(base), [base]);
  const [profile, setProfile] = useState<Profile | null>(null);
  const [form, setForm] = useState<Settings | null>(null);
  const { act, busy, notice } = useAct();
  const take = (p: Profile) => { setProfile(p); setForm(p.draft); };
  useEffect(() => { if (loaded.data) take(loaded.data); }, [loaded.data]);

  if (loaded.error) return <Notice kind="error">{loaded.error}</Notice>;
  if (!form || !profile) return null;
  const set = (patch: Partial<Settings>) => setForm({ ...form, ...patch });
  const dirty = JSON.stringify(form) !== JSON.stringify(profile.draft);
  const save = async () => take(await api<Profile>(base, { method: "PUT", json: form }));
  // After a refusal the screen still has to show what Facebook answered.
  const push = async (path: string) => {
    try {
      take(await api<Profile>(`${base}/${path}`, { method: "POST" }));
    } catch (e) {
      await api<Profile>(base).then(setProfile, () => undefined);
      throw e;
    }
  };
  const live = profile.applied_at;

  return (
    <>
      {notice}
      <Card
        title={s("Lời chào và nút Bắt đầu", "Greeting and Get Started")}
        actions={<Badge tone={!live ? "muted" : profile.pending || dirty ? "warn" : "ok"}>{!live ? s("Chưa áp dụng", "Not applied") : profile.pending || dirty ? s("Có thay đổi chưa áp dụng", "Changes not applied") : s("Đã áp dụng", "Applied")}</Badge>}
      >
        <div className="care-form">
          <Field label={s("Lời chào", "Greeting")} hint={s(`Hiện trước khi khách nhắn tin lần đầu. Tối đa ${profile.limits.greeting} ký tự. Dùng {ten} cho tên khách, {shop} cho tên shop.`, `Shown before the first message. Up to ${profile.limits.greeting} characters. Use {ten} for the customer's name, {shop} for the shop.`)}>
            <textarea rows={2} value={form.greeting} onChange={(e) => set({ greeting: e.target.value })} placeholder={s("Chào {ten}, {shop} có thể giúp gì cho bạn?", "Hi {ten}, how can {shop} help?")} />
          </Field>
          <Field label={s("Trả lời khi khách bấm Bắt đầu", "Reply to Get Started")} hint={s("Để trống thì Nana tự chào như hiện nay.", "Leave empty and Nana greets as it does today.")}>
            <textarea rows={3} value={form.start_text} onChange={(e) => set({ start_text: e.target.value })} />
          </Field>
          <PriceWarning s={s} amounts={profile.unlisted_amounts} />
          {(form.start_text.trim() || form.start_buttons.length > 0) && <ReplyButtons s={s} items={form.start_buttons} style={form.start_style} set={(start_buttons, start_style) => set({ start_buttons, start_style })} rules={rules} pagePk={page.id} />}
        </div>
      </Card>
      <Card title={s("Menu trong Messenger", "Messenger menu")}>
        <p className="shop-muted">{s(`Menu luôn nằm trong khung chat của Page. Tối đa ${profile.limits.menu} mục, mỗi tên tối đa ${profile.limits.menu_title} ký tự.`, `Always available in the Page's chat. Up to ${profile.limits.menu} items, ${profile.limits.menu_title} characters each.`)}</p>
        <div className="care-form">
          <ButtonRows s={s} items={form.menu} set={(menu) => set({ menu })} max={profile.limits.menu} maxTitle={profile.limits.menu_title} urls rules={rules} pagePk={page.id} addLabel={s("Thêm mục", "Add an item")} />
        </div>
      </Card>
      <Card title={s("Đưa lên Page", "Put it on the Page")}>
        <p className="shop-muted">{s("Bấm Lưu chỉ lưu trong NARNA. Page chỉ đổi khi anh/chị bấm Áp dụng lên Page, và phần đã nhập sẽ thay cho lời chào hoặc menu đang có trên Page, kể cả do công cụ khác tạo.", "Save only stores this in NARNA. The Page changes only when you press Apply to Page. What you filled in replaces the greeting or menu already on the Page, including one made by another tool.")}</p>
        {profile.error && (
          <Notice kind="error">{s("Facebook từ chối lần gần nhất", "Facebook refused the last attempt")}{profile.error.code !== null && ` (${s("mã", "code")} ${profile.error.code}${profile.error.subcode !== null ? `/${profile.error.subcode}` : ""})`}: {profile.error.message}</Notice>
        )}
        {live && <p className="shop-muted">{s("Áp dụng gần nhất", "Last applied")}: {fmtTime(live, lang)}{profile.applied?.menu.length ? ` · Menu: ${profile.applied.menu.map((b) => b.title).join(", ")}` : ""}</p>}
        <div className="crm-row">
          <button type="button" className="btn btn-secondary" disabled={busy || !dirty} onClick={() => act(save, s("Đã lưu trong NARNA. Page chưa đổi.", "Saved in NARNA. The Page has not changed."))}>{s("Lưu", "Save")}</button>
          <button type="button" className="btn btn-primary" disabled={busy} onClick={() => act(async () => { if (dirty) await save(); await push("apply"); }, s("Đã áp dụng lên Page. Messenger có thể mất một lúc mới hiện.", "Applied. Messenger may take a while to show it."))}>{s("Áp dụng lên Page", "Apply to Page")}</button>
          {live && <Remove s={s} busy={busy} label={s("Gỡ khỏi Page", "Take off the Page")} onYes={() => void act(() => push("remove"), s("Đã gỡ khỏi Page. Nội dung vẫn còn trong NARNA.", "Taken off the Page. The settings stay in NARNA."))} />}
        </div>
      </Card>
    </>
  );
}
