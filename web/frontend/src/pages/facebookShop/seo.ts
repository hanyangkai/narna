export type Lang = "vi" | "en";

export const SITE_ORIGIN = "https://narna.org";

export const DEFAULT_SEO = {
  title: "Nana AI — Open-source AI agent bot",
  description:
    "Nana AI — open-source AI agent bot. Desktop runs Claude/Codex CLI or BYOK. Phone remotes it. ADQA scores actions before they run.",
} as const;

export const DEFAULT_META: ["name" | "property", string, string][] = [
  ["name", "description", DEFAULT_SEO.description],
  ["property", "og:title", DEFAULT_SEO.title],
  [
    "property",
    "og:description",
    "Desktop brain · phone remote · ADQA before it acts. Claude CLI / Codex CLI / BYOK. MIT open source.",
  ],
  ["property", "og:url", `${SITE_ORIGIN}/`],
  ["name", "twitter:card", "summary_large_image"],
  ["name", "twitter:title", DEFAULT_SEO.title],
  [
    "name",
    "twitter:description",
    "Run Claude or Codex on Desktop. Pair your phone. ADQA gates risky actions. MIT.",
  ],
];

export const FB_SHOP_PATH: Record<Lang, string> = {
  vi: "/facebook-shop",
  en: "/en/facebook-shop",
};

export const FB_SHOP_SEO: Record<
  Lang,
  { htmlLang: string; ogLocale: string; title: string; description: string; ogTitle: string; ogDescription: string }
> = {
  vi: {
    htmlLang: "vi",
    ogLocale: "vi_VN",
    title: "Nana — Trợ lý trả lời Messenger, bình luận và chốt đơn cho shop Facebook",
    description:
      "Nana trực Page Facebook giúp bạn: tự trả lời Messenger và bình luận theo thông tin shop, gom đơn chờ bạn duyệt, đăng bài hẹn giờ, xem số liệu quảng cáo. Dùng thử Pro 7 ngày, rồi chọn Free, Pro $20 hoặc Business $40.",
    ogTitle: "Nana — Trợ lý online chạy Facebook shop giúp bạn",
    ogDescription:
      "Tự trả lời Messenger và bình luận, gom đơn chờ bạn duyệt, đăng bài hẹn giờ. Quảng cáo luôn tạo ở trạng thái tạm dừng. Dùng thử miễn phí.",
  },
  en: {
    htmlLang: "en",
    ogLocale: "en_US",
    title: "Nana — Messenger and comment auto-reply plus order capture for Facebook shops",
    description:
      "Nana watches your Facebook Page for you: auto-replies to Messenger and comments from your shop info, drafts orders for your approval, schedules posts, and summarises ad performance. Try Pro free for 7 days, then Free, Pro $20, or Business $40.",
    ogTitle: "Nana — an online assistant that runs your Facebook shop",
    ogDescription:
      "Auto-reply to Messenger and comments, collect orders for your approval, schedule Page posts. Ads are always created paused. Try it free.",
  },
};

export const FB_SHOP_OG_IMAGE = `${SITE_ORIGIN}/brand/narna-app-icon-512.png`;

export function fbShopUrl(lang: Lang): string {
  return `${SITE_ORIGIN}${FB_SHOP_PATH[lang]}`;
}
