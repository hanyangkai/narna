/** Application-first navigation for the Nana Shop workspace.
 *
 * Canonical `tab` values keep every existing deep link working
 * (`/shop?tab=orders`, `/shop?tab=business`, …). New module pages use
 * additional tab ids. Chat (`assistant`) stays reachable and is no longer
 * the default landing page.
 */

export type PageId =
  | "overview"
  | "ops"
  | "social"
  | "inbox"
  | "comments"
  | "ads"
  | "orders"
  | "products"
  | "customers"
  | "shipping"
  | "skills"
  | "automations"
  | "business"
  | "knowledge"
  | "channels"
  | "addons"
  | "billing"
  | "assistant"
  | "content";

export type ModuleId =
  | "overview"
  | "business"
  | "social"
  | "commerce"
  | "workforce"
  | "automations"
  | "analytics"
  | "knowledge"
  | "integrations"
  | "settings";

export type NavPage = {
  id: PageId;
  label: string;
  /** Short description shown in the page header. */
  summary: string;
};

export type NavModule = {
  id: ModuleId;
  label: string;
  pages: NavPage[];
};

export const DEFAULT_PAGE: PageId = "overview";

/** Older or marketing aliases that must keep resolving. */
export const TAB_ALIASES: Record<string, PageId> = {
  analytics: "business",
  workforce: "skills",
  integrations: "channels",
  settings: "billing",
  commerce: "orders",
};

export const MODULES: NavModule[] = [
  {
    id: "overview",
    label: "Tổng quan",
    pages: [{ id: "overview", label: "Bảng điều khiển", summary: "Hoạt động workspace, hạn mức và việc cần xử lý." }],
  },
  {
    id: "business",
    label: "Kinh doanh",
    pages: [{ id: "ops", label: "Việc cần làm", summary: "Nhắc việc CRM và lối tắt tới khách hàng, đơn hàng." }],
  },
  {
    id: "social",
    label: "Mạng xã hội",
    pages: [
      { id: "social", label: "Nội dung", summary: "Soạn, lên lịch và đăng bài lên Page đã kết nối." },
      { id: "inbox", label: "Hộp thư", summary: "Hội thoại đa kênh, chuyển người và trả lời thủ công." },
      { id: "comments", label: "Bình luận", summary: "Bình luận công khai và tin nhắn riêng." },
      { id: "ads", label: "Quảng cáo", summary: "Tóm tắt quảng cáo Facebook và bản nháp luôn tạm dừng." },
    ],
  },
  {
    id: "commerce",
    label: "Thương mại",
    pages: [
      { id: "orders", label: "Đơn hàng", summary: "Danh sách đơn, trạng thái và xuất CSV." },
      { id: "products", label: "Sản phẩm", summary: "Sản phẩm, giá và tồn kho lấy từ kiến thức shop." },
      { id: "customers", label: "Khách hàng", summary: "Hồ sơ CRM, phân khúc và lịch sử." },
      { id: "shipping", label: "Vận chuyển", summary: "Kết nối hãng vận chuyển và vận đơn." },
    ],
  },
  {
    id: "workforce",
    label: "Đội ngũ AI",
    pages: [{ id: "skills", label: "Kỹ năng", summary: "Bật kỹ năng bán hàng và chăm sóc, chỉnh mẫu câu." }],
  },
  {
    id: "automations",
    label: "Tự động hóa",
    pages: [{ id: "automations", label: "Kích hoạt", summary: "Kỹ năng đang chạy theo tin nhắn khách — hệ thống tự động hiện có." }],
  },
  {
    id: "analytics",
    label: "Phân tích",
    pages: [{ id: "business", label: "Hiệu suất", summary: "Doanh thu, chuyển đổi, kênh và khách hàng." }],
  },
  {
    id: "knowledge",
    label: "Kiến thức",
    pages: [{ id: "knowledge", label: "Kiến thức shop", summary: "Sản phẩm, chính sách, FAQ và thử bot." }],
  },
  {
    id: "integrations",
    label: "Tích hợp",
    pages: [
      { id: "channels", label: "Kênh", summary: "Kết nối mạng xã hội và sàn thương mại." },
      { id: "addons", label: "Tiện ích", summary: "Tiện ích mở rộng đã đăng ký cho shop." },
    ],
  },
  {
    id: "settings",
    label: "Cài đặt",
    pages: [{ id: "billing", label: "Gói & thanh toán", summary: "Gói dịch vụ, hóa đơn và thông tin workspace." }],
  },
];

const PAGE_INDEX: Record<PageId, { module: NavModule; page: NavPage }> = (() => {
  const index = {} as Record<PageId, { module: NavModule; page: NavPage }>;
  for (const mod of MODULES) {
    for (const page of mod.pages) index[page.id] = { module: mod, page };
  }
  // Legacy combined Page & Nội dung screen is not a primary nav item.
  index.content = {
    module: MODULES.find((m) => m.id === "social")!,
    page: { id: "content", label: "Page & Nội dung", summary: "Kết nối Page, hộp thư, bình luận và bài đăng." },
  };
  index.assistant = {
    module: MODULES.find((m) => m.id === "overview")!,
    page: { id: "assistant", label: "Trợ lý Nana", summary: "Hỏi Nana về shop. Đây là cách tương tác hỗ trợ, không phải trang chính." },
  };
  return index;
})();

export function resolvePage(raw: string | null | undefined): PageId {
  const key = (raw || "").trim();
  if (!key) return DEFAULT_PAGE;
  if (key in TAB_ALIASES) return TAB_ALIASES[key];
  if (key in PAGE_INDEX) return key as PageId;
  return DEFAULT_PAGE;
}

export function pageMeta(id: PageId): { module: NavModule; page: NavPage } {
  return PAGE_INDEX[id];
}

export function moduleFor(id: PageId): ModuleId {
  return PAGE_INDEX[id].module.id;
}

export function isKnownTab(raw: string | null | undefined): boolean {
  const key = (raw || "").trim();
  if (!key) return true;
  return key in TAB_ALIASES || key in PAGE_INDEX;
}

/** Content screens that still live in the existing ContentTab component. */
export function contentSection(id: PageId): "posts" | "inbox" | "comments" | "all" | null {
  if (id === "social") return "posts";
  if (id === "inbox") return "inbox";
  if (id === "comments") return "comments";
  if (id === "content") return "all";
  return null;
}
