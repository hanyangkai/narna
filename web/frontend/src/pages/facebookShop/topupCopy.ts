import type { Content } from "./content";

/** Soften /facebook-shop pricing when in-app VietQR top-up is paused (`topup.open` false). */
export function pricingForTopupState(content: Content, topupOpen: boolean): Content["pricing"] {
  if (topupOpen) return content.pricing;
  const isVi = content.langName.toLowerCase().includes("việt");
  if (isVi) {
    return {
      ...content.pricing,
      title: "Giá rõ ràng, nạp khi Nana mở",
      lede: "Không có gói tháng. Mỗi tháng tặng 300 tin nhắn AI. Nạp thêm bằng VietQR trong app sẽ mở lại khi cổng thanh toán sẵn sàng — hiện Nana chưa nhận nạp trong app.",
      plans: content.pricing.plans.map((p) =>
        p.id === "topup"
          ? {
              ...p,
              name: "Nạp trước (sắp mở)",
              replies: "VietQR trong app tạm dừng",
              perks: ["Sẽ mở lại khi cổng ngân hàng sẵn sàng", "Vẫn được tặng 300 tin mỗi tháng", "Không ràng buộc, không tự trừ tiền"],
              cta: "Dùng thử miễn phí trước",
            }
          : p,
      ),
      notes: [
        "Mỗi lần Nana tự trả lời tính là 1 tin nhắn AI. Nana dùng hết tin tặng của tháng trước khi trừ tin đã nạp.",
        "Hiện Nana chưa nhận nạp VietQR trong app (cổng ngân hàng tạm tắt). Hết tin tặng, Nana dừng trả lời tự động và chuyển cuộc trò chuyện cho bạn.",
        "Khi nạp mở lại, bạn sẽ nạp từ 50.000đ bằng VietQR theo mã nội dung Nana tạo. Tin đã nạp không hết hạn.",
      ],
    };
  }
  return {
    ...content.pricing,
    title: "Clear pricing — top-up when Nana opens it",
    lede: "No monthly plan. 300 free AI replies each month. In-app VietQR top-up resumes when the bank feed is ready — top-up is not available in the app right now.",
    plans: content.pricing.plans.map((p) =>
      p.id === "topup"
        ? {
            ...p,
            name: "Prepaid (coming back)",
            replies: "In-app VietQR is paused",
            perks: ["Returns when the bank feed is ready", "Still includes 300 free replies each month", "No lock-in, no auto-charges"],
            cta: "Try free first",
          }
        : p,
    ),
    notes: [
      "Each automatic Nana reply counts as 1 AI reply. Free replies are used before prepaid ones.",
      "In-app VietQR top-up is paused while the bank feed is off. When free replies run out, Nana stops auto-replies and hands the chat to you.",
      "When top-up reopens, you can add from 50,000đ by VietQR with Nana's reference code. Prepaid replies never expire.",
    ],
  };
}

export function featuresForTopupState(content: Content, topupOpen: boolean): Content["features"] {
  if (topupOpen) return content.features;
  const isVi = content.langName.toLowerCase().includes("việt");
  return {
    ...content.features,
    items: content.features.items.map((item) => {
      if (isVi && item.title.includes("VietQR")) {
        return {
          ...item,
          tag: "Tạm dừng trong app",
          body: "Nạp thêm tin bằng VietQR sẽ mở lại trong Nana khi cổng ngân hàng sẵn sàng. Hiện bạn dùng tin tặng hàng tháng; hết tin thì Nana chuyển hội thoại cho bạn.",
        };
      }
      if (!isVi && item.title.toLowerCase().includes("vietqr")) {
        return {
          ...item,
          tag: "Paused in-app",
          body: "VietQR top-up returns in Nana when the bank feed is ready. For now use the monthly free replies; when they run out Nana hands the chat to you.",
        };
      }
      return item;
    }),
  };
}
