import type { Content } from "./content";

export type LivePlan = {
  key: string;
  name?: string;
  price_usd_month: number;
  price_usd_year: number;
  usage_mult?: number;
  session_hours?: number;
  max_pages?: number;
  max_staff?: number;
  perks?: string[];
};

export type LiveCatalogue = {
  plans?: LivePlan[];
  payments_open?: boolean;
  trial_days?: number;
  session_hours?: number;
  yearly_months_charged?: number;
};

const usd = (n: number) => `$${Number.isInteger(n) ? n : n.toFixed(2)}`;

function planLine(plans: LivePlan[] | null | undefined, langVi: boolean): string {
  if (!plans?.length) {
    return langVi ? "Free, Pro hoặc Business" : "Free, Pro, or Business";
  }
  const parts = plans.map((p) => `${p.name || p.key} ${usd(p.price_usd_month)}`);
  if (langVi) {
    const last = parts.pop();
    return parts.length ? `${parts.join(", ")} hoặc ${last}` : last || "";
  }
  if (parts.length <= 1) return parts[0] || "";
  const last = parts.pop();
  return `${parts.join(", ")}, or ${last}`;
}

function usageBlurb(plan: LivePlan, yearly: number, langVi: boolean, sessionHours: number): string {
  const mult = plan.usage_mult ?? 1;
  if (plan.key === "free" || mult <= 1) {
    return langVi
      ? `Hạn mức AI theo phiên ${sessionHours} giờ và theo tuần`
      : `AI usage with a ${sessionHours}-hour session bar and a weekly bar`;
  }
  return langVi
    ? `Khoảng ${mult}× hạn mức Free · năm ${usd(yearly)}`
    : `About ${mult}× Free usage · ${usd(yearly)} / year`;
}

/** Overlay live catalogue fields from GET /v1/shop/plans onto static plan cards / hero copy. */
export function applyLiveCatalogue(content: Content, catalogue: LiveCatalogue | null | undefined): Content {
  const plans = catalogue?.plans;
  if (!plans?.length) return content;
  const langVi = content.langName.toLowerCase().includes("việt");
  const trialDays = catalogue?.trial_days ?? 7;
  const sessionHours = catalogue?.session_hours ?? plans.find((p) => p.session_hours)?.session_hours ?? 5;
  const yearlyMonths = catalogue?.yearly_months_charged ?? 10;
  const byKey = new Map(plans.map((p) => [p.key, p]));
  const line = planLine(plans, langVi);

  const pricingPlans = content.pricing.plans.map((plan) => {
    const live = byKey.get(plan.id);
    if (!live) return plan;
    const yearly = live.price_usd_year;
    const monthly = live.price_usd_month;
    return {
      ...plan,
      name: live.name || plan.name,
      price: usd(monthly),
      replies: usageBlurb(live, yearly, langVi, sessionHours),
      cta: plan.id === "pro"
        ? (langVi ? `Dùng thử Pro ${trialDays} ngày` : `Try Pro for ${trialDays} days`)
        : plan.cta,
    };
  });

  const heroMeta = langVi
    ? `Dùng thử Pro ${trialDays} ngày, không cần thẻ. Sau đó ${line}.`
    : `Try Pro free for ${trialDays} days, no card. Then ${line}.`;

  const pricingLede = langVi
    ? `Dùng thử Pro ${trialDays} ngày, không cần thẻ. Giá niêm yết bằng USD. Gói năm bằng ${yearlyMonths} lần giá tháng. Thanh toán VietQR, Nana khóa số tiền VND lúc tạo hóa đơn.`
    : `Try Pro free for ${trialDays} days, no card. Prices are listed in USD. Yearly billing is ${yearlyMonths}× the monthly price. Pay by VietQR; Nana locks the VND amount when the invoice is created.`;

  const notes = content.pricing.notes.map((n, i) => {
    if (i === 0) {
      return langVi
        ? `Nana hiện hạn mức bằng thanh phiên hiện tại (${sessionHours} giờ) và thanh tuần này, không đếm tin nhắn. Hết hạn mức, Nana tạm dừng trả lời tự động và chuyển cuộc trò chuyện cho bạn.`
        : `Nana shows usage as a current-session bar (${sessionHours} hours) and a weekly bar, without message counts. When a bar is full, Nana pauses auto-replies and hands the conversation to you.`;
    }
    if (i === 1) {
      return langVi
        ? `Shop mới được dùng thử Pro ${trialDays} ngày. Hết dùng thử, bạn chọn Free, Pro hoặc Business.`
        : `New shops get a ${trialDays}-day Pro trial. After the trial, pick Free, Pro, or Business.`;
    }
    return n;
  });

  return {
    ...content,
    hero: { ...content.hero, meta: heroMeta },
    pricing: {
      ...content.pricing,
      lede: pricingLede,
      plans: pricingPlans,
      notes,
    },
  };
}

/** Soften /facebook-shop checkout copy when VietQR payments are paused (`payments_open` false). USD plans stay visible. */
export function pricingForPaymentsState(
  content: Content,
  paymentsOpen: boolean,
  catalogue?: LiveCatalogue | null,
): Content["pricing"] {
  if (paymentsOpen) return content.pricing;
  const isVi = content.langName.toLowerCase().includes("việt");
  const plans = catalogue?.plans ?? [];
  const trialDays = catalogue?.trial_days ?? 7;
  const line = planLine(plans.length ? plans : undefined, isVi);
  if (isVi) {
    return {
      ...content.pricing,
      title: "Giá rõ ràng, thanh toán VietQR khi Nana mở lại",
      lede: `Dùng thử Pro ${trialDays} ngày. Bảng giá USD vẫn hiện: ${line}. Thanh toán VietQR trong app đang tạm dừng — bạn đừng chuyển tiền lúc này.`,
      notes: [
        "Nana hiện hạn mức bằng thanh phiên hiện tại và thanh tuần này. Hết hạn mức, Nana tạm dừng trả lời tự động và chuyển cuộc trò chuyện cho bạn.",
        "Hiện Nana chưa nhận thanh toán VietQR trong app (cổng ngân hàng tạm tắt). Gói Free vẫn dùng được; Pro và Business sẽ thanh toán lại khi cổng sẵn sàng.",
        "Khi thanh toán mở lại, bạn chuyển đúng số VND đã khóa và ghi mã NARNA do Nana tạo. Giá gói vẫn niêm yết bằng USD.",
      ],
    };
  }
  return {
    ...content.pricing,
    title: "Clear USD pricing — VietQR checkout when Nana reopens it",
    lede: `Try Pro free for ${trialDays} days. USD plans stay listed: ${line}. In-app VietQR checkout is paused — please do not send money yet.`,
    notes: [
      "Nana shows usage as a current-session bar and a weekly bar. When a bar is full, Nana pauses auto-replies and hands the chat to you.",
      "In-app VietQR checkout is paused while the bank feed is off. Free stays available; Pro and Business checkout returns when the bank feed is ready.",
      "When checkout reopens, transfer the locked VND amount with Nana's NARNA reference. Plan prices stay listed in USD.",
    ],
  };
}

export function featuresForPaymentsState(content: Content, paymentsOpen: boolean): Content["features"] {
  if (paymentsOpen) return content.features;
  const isVi = content.langName.toLowerCase().includes("việt");
  return {
    ...content.features,
    items: content.features.items.map((item) => {
      if (isVi && item.title.includes("VietQR")) {
        return {
          ...item,
          tag: "Tạm dừng trong app",
          body: "Thanh toán gói bằng VietQR sẽ mở lại trong Nana khi cổng ngân hàng sẵn sàng. Bảng giá USD vẫn xem được; hiện bạn đừng chuyển tiền.",
        };
      }
      if (!isVi && item.title.toLowerCase().includes("vietqr")) {
        return {
          ...item,
          tag: "Paused in-app",
          body: "VietQR plan checkout returns in Nana when the bank feed is ready. USD prices stay visible; please do not send money yet.",
        };
      }
      return item;
    }),
  };
}

/** @deprecated Prefer applyLiveCatalogue. Kept for older call sites / tests. */
export function pricingWithLivePlans(
  pricing: Content["pricing"],
  plans: LivePlan[] | null | undefined,
  langVi: boolean,
): Content["pricing"] {
  if (!plans?.length) return pricing;
  const stub: Content = {
    langName: langVi ? "Tiếng Việt" : "English",
    pricing,
  } as Content;
  return applyLiveCatalogue(stub, { plans }).pricing;
}

/** @deprecated Use pricingForPaymentsState. Kept so older imports still type-check during the subscription switch. */
export const pricingForTopupState = pricingForPaymentsState;
/** @deprecated Use featuresForPaymentsState. */
export const featuresForTopupState = featuresForPaymentsState;
