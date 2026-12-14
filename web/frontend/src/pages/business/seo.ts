import { SITE_ORIGIN, type Lang } from "../facebookShop/seo";

export type { Lang };

export const BIZ_PATH: Record<Lang, string> = {
  vi: "/business",
  en: "/en/business",
};

export const BIZ_SEO: Record<
  Lang,
  { htmlLang: string; ogLocale: string; title: string; description: string; ogTitle: string; ogDescription: string }
> = {
  vi: {
    htmlLang: "vi",
    ogLocale: "vi_VN",
    title: "Nana — Trợ lý AI cho shop bán hàng đa kênh: Facebook, Zalo, TikTok Shop, Shopee, Lazada",
    description:
      "Nana gom tin nhắn, bình luận và đơn hàng từ mọi kênh bạn bán về một chỗ. Trả lời khách theo thông tin shop, lên đơn chờ bạn duyệt, đồng bộ sản phẩm, tạo vận đơn GHN/GHTK và theo dõi khách quen. Dùng thử miễn phí.",
    ogTitle: "Nana — Một trợ lý AI cho mọi nơi bạn bán hàng",
    ogDescription:
      "Một hộp thư, một danh sách đơn, một bộ dữ liệu khách cho Facebook, Instagram, Zalo OA, TikTok Shop, Shopee và Lazada. Bạn duyệt, Nana làm phần lặp lại.",
  },
  en: {
    htmlLang: "en",
    ogLocale: "en_US",
    title: "Nana — AI agent for online shops selling on Facebook, Zalo, TikTok Shop, Shopee and Lazada",
    description:
      "Nana pulls messages, comments and orders from every channel you sell on into one place. It answers from your shop info, drafts orders for your approval, syncs products, books GHN/GHTK shipping and keeps a customer record. Free to start.",
    ogTitle: "Nana — one AI agent for every place you sell",
    ogDescription:
      "One inbox, one order list and one customer record across Facebook, Instagram, Zalo OA, TikTok Shop, Shopee and Lazada. You approve, Nana does the repetitive part.",
  },
};

export const BIZ_OG_IMAGE = `${SITE_ORIGIN}/brand/narna-app-icon-512.png`;

export function bizUrl(lang: Lang): string {
  return `${SITE_ORIGIN}${BIZ_PATH[lang]}`;
}
