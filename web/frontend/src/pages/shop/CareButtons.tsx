import { blankButton, MAX_BUTTONS, targetsFor, type ButtonStyle, type CareButton, type RuleRef } from "./care";
import { vnd } from "./shopApi";
import { Field, Notice } from "./ui";

type Say = (vi: string, en: string) => string;

/** Rows of buttons: a title and what happens when the customer taps it. */
export function ButtonRows({ s, items, set, max, maxTitle, urls, rules, pagePk, addLabel }: {
  s: Say; items: CareButton[]; set: (items: CareButton[]) => void; max: number; maxTitle: number; urls: boolean;
  rules: RuleRef[]; pagePk: number | null; addLabel: string;
}) {
  const targets = targetsFor(rules, pagePk);
  const patch = (i: number, p: Partial<CareButton>) => set(items.map((b, j) => (j === i ? { ...b, ...p } : b)));
  return (
    <div className="care-buttons">
      {items.map((b, i) => {
        const rule = targets.find((r) => r.id === b.rule_id);
        return (
          <div key={i} className="care-button-row">
            <input aria-label={s("Tên nút", "Button title")} value={b.title} maxLength={maxTitle} placeholder={s("Tên nút", "Button title")} onChange={(e) => patch(i, { title: e.target.value })} />
            <select aria-label={s("Khi khách bấm", "When tapped")} value={b.type} onChange={(e) => patch(i, { type: e.target.value as CareButton["type"] })}>
              <option value="rule">{s("Trả lời bằng câu có sẵn", "Send a saved answer")}</option>
              {(urls || b.type === "url") && <option value="url">{s("Mở trang web", "Open a website")}</option>}
              <option value="human">{s("Gặp nhân viên", "Talk to staff")}</option>
            </select>
            {b.type === "rule" && (
              <select aria-label={s("Câu trả lời", "Answer")} value={rule ? rule.id : ""} onChange={(e) => patch(i, { rule_id: e.target.value ? Number(e.target.value) : null })}>
                <option value="">{targets.length ? s("Chọn câu trả lời", "Choose an answer") : s("Chưa có từ khóa cho tin nhắn", "No message keywords yet")}</option>
                {targets.map((r) => <option key={r.id} value={r.id}>{r.name}{r.enabled ? "" : s(" (đang tắt)", " (off)")}</option>)}
              </select>
            )}
            {b.type === "url" && <input aria-label={s("Liên kết", "Link")} type="url" value={b.url ?? ""} placeholder="https://" onChange={(e) => patch(i, { url: e.target.value })} />}
            <button type="button" className="shop-link" onClick={() => set(items.filter((_, j) => j !== i))}>{s("Bỏ", "Remove")}</button>
            {b.type === "rule" && rule && !rule.enabled && <span className="shop-field-hint">{s("Câu này đang tắt nên khách chưa thấy nút.", "This answer is off, so customers do not see the button.")}</span>}
          </div>
        );
      })}
      {items.length < max && <button type="button" className="btn btn-secondary btn-sm" onClick={() => set([...items, blankButton()])}>{addLabel}</button>}
    </div>
  );
}

/** Style and rows of the buttons under one reply. */
export function ReplyButtons({ s, items, style, set, rules, pagePk }: {
  s: Say; items: CareButton[]; style: ButtonStyle; set: (items: CareButton[], style: ButtonStyle) => void; rules: RuleRef[]; pagePk: number | null;
}) {
  const max = MAX_BUTTONS[style];
  return (
    <>
      {items.length > 0 && (
        <Field label={s("Kiểu nút", "Button style")} hint={style === "quick" ? s("Tối đa 13 nút, hiện phía trên ô nhập và biến mất sau khi khách bấm.", "Up to 13, shown above the text box, gone after a tap.") : s("Tối đa 3 nút, nằm cố định dưới tin nhắn, mở được trang web.", "Up to 3, stay under the message, can open a website.")}>
          <select value={style} onChange={(e) => set(items, e.target.value as ButtonStyle)}>
            <option value="quick">{s("Trả lời nhanh", "Quick replies")}</option>
            <option value="template">{s("Nút dưới tin nhắn", "Buttons under the message")}</option>
          </select>
        </Field>
      )}
      {items.length > max && <Notice kind="error">{s(`Kiểu này chỉ có tối đa ${max} nút.`, `This style has at most ${max} buttons.`)}</Notice>}
      <ButtonRows s={s} items={items} set={(next) => set(next, style)} max={max} maxTitle={20} urls={style === "template"} rules={rules} pagePk={pagePk} addLabel={s("Thêm nút", "Add a button")} />
    </>
  );
}

export function PriceWarning({ s, amounts }: { s: Say; amounts: number[] | undefined }) {
  if (!amounts?.length) return null;
  return <p className="care-warn" role="status">{s(`Số tiền ${amounts.map(vnd).join(", ")} không có trong danh sách sản phẩm. Khách vẫn nhận đúng câu này, anh/chị kiểm tra lại giá nhé.`, `${amounts.map(vnd).join(", ")} is not in your product list. Customers still get this text as written, so please check the price.`)}</p>;
}
