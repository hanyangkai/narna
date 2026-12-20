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
  | "tasks"
  | "team"
  | "accounts"
  | "social"
  | "calendar"
  | "inbox"
  | "comments"
  | "ads"
  | "social_stats"
  | "orders"
  | "products"
  | "customers"
  | "shipping"
  | "agents"
  | "skills"
  | "runs"
  | "automations"
  | "business"
  | "sales"
  | "marketing"
  | "knowledge"
  | "faq"
  | "policies"
  | "channels"
  | "health"
  | "addons"
  | "workspace"
  | "members"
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
  workforce: "agents",
  integrations: "health",
  settings: "workspace",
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
    pages: [
      { id: "ops", label: "Việc cần làm", summary: "Nhắc việc CRM, việc nội bộ và lối tắt vận hành." },
      { id: "tasks", label: "Công việc", summary: "Việc nội bộ của shop, người phụ trách và hạn xử lý." },
      { id: "team", label: "Đội ngũ", summary: "Thành viên workspace và vai trò." },
    ],
  },
  {
    id: "social",
    label: "Mạng xã hội",
    pages: [
      { id: "accounts", label: "Tài khoản", summary: "Page và kênh mạng xã hội đã kết nối." },
      { id: "social", label: "Nội dung", summary: "Soạn, lên lịch và đăng bài lên Page đã kết nối." },
      { id: "calendar", label: "Lịch đăng", summary: "Bài đã lên lịch theo ngày." },
      { id: "inbox", label: "Hộp thư", summary: "Hội thoại đa kênh, chuyển người và trả lời thủ công." },
      { id: "comments", label: "Bình luận", summary: "Bình luận công khai và tin nhắn riêng." },
      { id: "ads", label: "Quảng cáo", summary: "Tóm tắt quảng cáo Facebook và bản nháp luôn tạm dừng." },
      { id: "social_stats", label: "Hiệu quả", summary: "Bài đăng, bình luận và hội thoại theo kênh." },
    ],
  },
  {
    id: "commerce",
    label: "Thương mại",
    pages: [
      { id: "orders", label: "Đơn hàng", summary: "Danh sách đơn, trạng thái và xuất CSV." },
      { id: "products", label: "Sản phẩm", summary: "Danh mục, giá, SKU và tồn kho mà bot đang dùng." },
      { id: "customers", label: "Khách hàng", summary: "Hồ sơ CRM, phân khúc và lịch sử." },
      { id: "shipping", label: "Vận chuyển", summary: "Kết nối hãng vận chuyển và vận đơn." },
    ],
  },
  {
    id: "workforce",
    label: "Đội ngũ AI",
    pages: [
      { id: "agents", label: "Agent", summary: "Agent bán hàng và chăm sóc cùng kỹ năng đang gắn." },
      { id: "skills", label: "Kỹ năng", summary: "Bật kỹ năng bán hàng và chăm sóc, chỉnh mẫu câu." },
      { id: "runs", label: "Theo dõi chạy", summary: "Lần chạy kỹ năng và câu trả lời bot gần đây." },
    ],
  },
  {
    id: "automations",
    label: "Tự động hóa",
    pages: [{ id: "automations", label: "Luật & kỹ năng", summary: "Kỹ năng theo tin nhắn và luật tạo việc từ sự kiện shop." }],
  },
  {
    id: "analytics",
    label: "Phân tích",
    pages: [
      { id: "business", label: "Hiệu suất", summary: "Doanh thu, chuyển đổi, kênh và khách hàng." },
      { id: "sales", label: "Bán hàng", summary: "Doanh thu, đơn và sản phẩm bán chạy." },
      { id: "marketing", label: "Marketing", summary: "Nội dung, bình luận, hộp thư và quảng cáo." },
    ],
  },
  {
    id: "knowledge",
    label: "Kiến thức",
    pages: [
      { id: "knowledge", label: "Kiến thức shop", summary: "Sản phẩm, chính sách, FAQ và thử bot." },
      { id: "faq", label: "FAQ", summary: "Câu hỏi thường gặp bot dùng để trả lời." },
      { id: "policies", label: "Chính sách", summary: "Giờ mở cửa, vận chuyển, thanh toán và đổi trả." },
    ],
  },
  {
    id: "integrations",
    label: "Tích hợp",
    pages: [
      { id: "health", label: "Sức khỏe kết nối", summary: "Trạng thái kênh, sàn, vận chuyển và tiện ích." },
      { id: "channels", label: "Kênh", summary: "Kết nối mạng xã hội và sàn thương mại." },
      { id: "addons", label: "Tiện ích", summary: "Tiện ích mở rộng đã đăng ký cho shop." },
    ],
  },
  {
    id: "settings",
    label: "Cài đặt",
    pages: [
      { id: "workspace", label: "Workspace", summary: "Tên shop, gói và chế độ vận hành." },
      { id: "members", label: "Thành viên", summary: "Thành viên, vai trò và quyền." },
      { id: "billing", label: "Gói & thanh toán", summary: "Gói dịch vụ và hóa đơn." },
    ],
  },
];

const PAGE_INDEX: Record<PageId, { module: NavModule; page: NavPage }> = (() => {
  const index = {} as Record<PageId, { module: NavModule; page: NavPage }>;
  for (const mod of MODULES) {
    for (const page of mod.pages) index[page.id] = { module: mod, page };
  }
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
