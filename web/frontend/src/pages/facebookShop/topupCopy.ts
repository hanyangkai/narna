import type { Content } from "./content";

export type LivePlan = {
  key: string;
  price_usd_month: number;
  price_usd_year: number;
};

const usd = (n: number) => `$${Number.isInteger(n) ? n : n.toFixed(2)}`;

/** Overlay live USD prices from GET /v1/shop/plans onto the static plan cards. */
export function pricingWithLivePlans(pricing: Content["pricing"], plans: LivePlan[] | null | undefined, langVi: boolean): Content["pricing"] {
  if (!plans?.length) return pricing;
  const byKey = new Map(plans.map((p) => [p.key, p]));
  return {
    ...pricing,
    plans: pricing.plans.map((plan) => {
      const live = byKey.get(plan.id);
      if (!live) return plan;
      const yearly = live.price_usd_year;
      const monthly = live.price_usd_month;
      if (plan.id === "free") {
        return { ...plan, price: usd(monthly) };
      }
      return {
        ...plan,
        price: usd(monthly),
        replies: langVi
          ? `${plan.id === "pro" ? "Khoảng 10× hạn mức Free" : "Khoảng 35× hạn mức Free"} · năm ${usd(yearly)}`
          : `${plan.id === "pro" ? "About 10× Free usage" : "About 35× Free usage"} · ${usd(yearly)} / year`,
      };
    }),
  };
}

/** Soften /facebook-shop checkout copy when VietQR payments are paused (`payments_open` false). USD plans stay visible. */
export function pricingForPaymentsState(content: Content, paymentsOpen: boolean): Content["pricing"] {
  if (paymentsOpen) return content.pricing;
  const isVi = content.langName.toLowerCase().includes("việt");
  if (isVi) {
    return {
      ...content.pricing,
      title: "Giá rõ ràng, thanh toán VietQR khi Nana mở lại",
      lede: "Dùng thử Pro 7 ngày. Bảng giá USD vẫn hiện: Free $0, Pro $20, Business $40. Thanh toán VietQR trong app đang tạm dừng — bạn đừng chuyển tiền lúc này.",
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
    lede: "Try Pro free for 7 days. USD plans stay listed: Free $0, Pro $20, Business $40. In-app VietQR checkout is paused — please do not send money yet.",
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

/** @deprecated Use pricingForPaymentsState. Kept so older imports still type-check during the subscription switch. */
export const pricingForTopupState = pricingForPaymentsState;
/** @deprecated Use featuresForPaymentsState. */
export const featuresForTopupState = featuresForPaymentsState;
