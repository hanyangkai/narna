/** Agent-first navigation for the Nana Shop workspace.
 *
 * Canonical `tab` values keep every existing deep link working
 * (`/shop?tab=orders`, `/shop?tab=business`, …). An omitted tab opens
 * the chat workspace. Agent Home and shop chat (`assistant`) stay reachable.
 */

export type PageId =
  | "chat"
  | "home"
  | "company"
  | "company_mine"
  | "company_build"
  | "company_inspect"
  | "company_command"
  | "company_org"
  | "company_ceo"
  | "helpers"
  | "overview"
  | "ops"
  | "tasks"
  | "command"
  | "team"
  | "projects"
  | "documents"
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
  | "stores"
  | "inventory"
  | "fulfillment"
  | "agents"
  | "agent"
  | "templates"
  | "skills"
  | "runs"
  | "automations"
  | "business"
  | "sales"
  | "marketing"
  | "finance"
  | "knowledge"
  | "faq"
  | "policies"
  | "memory"
  | "channels"
  | "health"
  | "addons"
  | "workspace"
  | "members"
  | "billing"
  | "security"
  | "approvals"
  | "audit"
  | "jobs"
  | "data"
  | "assistant"
  | "content"
  | "sc-overview"
  | "sc-command"
  | "sc-accounts"
  | "videos"
  | "sc-studio"
  | "sc-calendar"
  | "sc-inbox"
  | "sc-listening"
  | "sc-campaigns"
  | "sc-stores"
  | "sc-products"
  | "sc-orders"
  | "sc-inventory"
  | "sc-customers"
  | "sc-analytics"
  | "sc-agents"
  | "sc-integrations";

export type ModuleId =
  | "home"
  | "company"
  | "helpers"
  | "business"
  | "social"
  | "commerce"
  | "analytics"
  | "knowledge"
  | "integrations"
  | "settings";

export type NavSection = "primary" | "operations" | "intelligence" | "platform";

export type NavPage = {
  id: PageId;
  label: string;
  /** Short description shown in the page header. */
  summary: string;
};

export type NavModule = {
  id: ModuleId;
  label: string;
  section: NavSection;
  pages: NavPage[];
};

export const DEFAULT_PAGE: PageId = "chat";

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
    id: "home",
    label: "Không gian AI",
    section: "primary",
    pages: [
      { id: "chat", label: "Chat mới", summary: "Không gian làm việc với AI. Chat, giao agent, hoặc giao cho AI Company." },
      { id: "home", label: "Trang chủ agent", summary: "Đội ngũ AI, việc đang mở và việc cần người duyệt." },
      { id: "agents", label: "Agent của tôi", summary: "Agent sẵn có và agent shop tự tạo, gắn với kỹ năng đang có." },
      { id: "templates", label: "Mẫu agent", summary: "Kỹ năng Nana đang có, dùng làm mẫu khi tạo agent." },
      { id: "skills", label: "Kỹ năng", summary: "Bật kỹ năng bán hàng và chăm sóc, chỉnh mẫu câu." },
      { id: "tasks", label: "Công việc", summary: "Việc nội bộ, người hoặc agent phụ trách, và hạn xử lý." },
      { id: "command", label: "Điều phối", summary: "Giao một nhiệm vụ cho các agent đã chọn và theo dõi việc đội ngũ." },
      { id: "automations", label: "Luồng việc", summary: "Sự kiện, điều kiện, lịch chạy và hành động của shop." },
      { id: "runs", label: "Nhật ký", summary: "Lần chạy kỹ năng, câu trả lời bot và hoạt động workspace." },
      { id: "sc-agents", label: "Đội AI bán hàng", summary: "Agent thương mại, lần chạy và bằng chứng đã lưu." },
      { id: "sc-command", label: "Giao việc bán hàng", summary: "Ra lệnh cho Nana trên dữ liệu shop, có bước duyệt trước khi làm." },
    ],
  },
  {
    id: "company",
    label: "Công ty AI",
    section: "primary",
    pages: [
      { id: "company", label: "Thuê công ty", summary: "Chọn công ty AI có sẵn hoặc tự dựng tổ chức." },
      { id: "company_mine", label: "Công ty của tôi", summary: "Các công ty đã triển khai trong workspace này." },
      { id: "company_build", label: "Dựng công ty", summary: "Tạo công ty riêng với các phòng ban bạn chọn." },
      { id: "company_command", label: "Trung tâm điều hành", summary: "Phòng ban, việc đang mở, duyệt và chi phí thật của workspace." },
      { id: "company_org", label: "Sơ đồ tổ chức", summary: "AI CEO, phòng ban và vai trò đang chạy." },
      { id: "company_ceo", label: "AI CEO", summary: "Giao mục tiêu cho AI CEO, tạo việc phòng ban và chạy đội ngũ." },
    ],
  },
  {
    id: "helpers",
    label: "Agent phụ",
    section: "primary",
    pages: [
      { id: "helpers", label: "Agent chuyên môn", summary: "Thuê agent phụ theo vai trò, rồi giao việc ngay trong app." },
    ],
  },
  {
    id: "social",
    label: "Mạng xã hội",
    section: "primary",
    pages: [
      { id: "accounts", label: "Tài khoản", summary: "Page và kênh mạng xã hội đã kết nối." },
      { id: "social", label: "Nội dung", summary: "Soạn, lên lịch và đăng bài lên Page đã kết nối." },
      { id: "calendar", label: "Lịch đăng", summary: "Bài đã lên lịch theo ngày." },
      { id: "inbox", label: "Hộp thư", summary: "Hội thoại đa kênh, chuyển người và trả lời thủ công." },
      { id: "comments", label: "Bình luận", summary: "Bình luận công khai và tin nhắn riêng." },
      { id: "ads", label: "Quảng cáo", summary: "Tóm tắt quảng cáo Facebook và bản nháp luôn tạm dừng." },
      { id: "social_stats", label: "Hiệu quả", summary: "Bài đăng, bình luận và hội thoại theo kênh." },
      { id: "videos", label: "Cắt ghép video", summary: "Gửi video, nói muốn cắt thế nào, xem thử rồi đăng." },
      { id: "sc-studio", label: "Xưởng nội dung", summary: "Bản nháp nội dung đa kênh. Chế độ thử không gọi mô hình." },
      { id: "sc-calendar", label: "Lịch nội dung", summary: "Nội dung đã lên lịch trên các kênh." },
      { id: "sc-inbox", label: "Hộp thư chung", summary: "Hội thoại và bình luận đa kênh trong một hộp thư." },
      { id: "sc-accounts", label: "Tài khoản MXH", summary: "Kết nối mạng xã hội chính thức và trạng thái từng kênh." },
      { id: "sc-listening", label: "Lắng nghe MXH", summary: "Tín hiệu lắng nghe đã lưu, không bịa số liệu." },
      { id: "sc-campaigns", label: "Chiến dịch", summary: "Chiến dịch nội dung và quảng cáo của shop." },
    ],
  },
  {
    id: "business",
    label: "Vận hành",
    section: "operations",
    pages: [
      { id: "overview", label: "Không gian kinh doanh", summary: "Hạn mức, đơn hôm nay và việc cần người xử lý." },
      { id: "ops", label: "Việc cần làm", summary: "Nhắc việc CRM, việc nội bộ và lối tắt vận hành." },
      { id: "projects", label: "Dự án", summary: "Dự án nội bộ và việc gắn với từng dự án." },
      { id: "documents", label: "Tài liệu", summary: "Quy trình, ghi chú và quyết định vận hành." },
      { id: "team", label: "Đội ngũ", summary: "Thành viên workspace và vai trò." },
    ],
  },
  {
    id: "commerce",
    label: "Thương mại",
    section: "operations",
    pages: [
      { id: "sc-overview", label: "Tổng quan bán hàng", summary: "Doanh thu, đơn và việc cần xử lý trên các kênh đã kết nối." },
      { id: "stores", label: "Cửa hàng", summary: "Các shop trong workspace và shop đang mở." },
      { id: "sc-stores", label: "Cửa hàng đa kênh", summary: "Cửa hàng và sàn đã nối vào lớp thương mại." },
      { id: "orders", label: "Đơn hàng", summary: "Danh sách đơn, trạng thái và xuất CSV." },
      { id: "products", label: "Sản phẩm", summary: "Danh mục, giá, SKU và tồn kho mà bot đang dùng." },
      { id: "inventory", label: "Tồn kho", summary: "Tồn hiện tại và sổ nhập xuất theo từng lần đổi kho." },
      { id: "customers", label: "Khách hàng", summary: "Hồ sơ CRM, phân khúc và lịch sử." },
      { id: "shipping", label: "Vận chuyển", summary: "Kết nối hãng vận chuyển và vận đơn." },
      { id: "fulfillment", label: "Giao hàng", summary: "Đơn cần giao, trạng thái vận đơn và mã theo dõi." },
      { id: "sc-products", label: "Sản phẩm đa kênh", summary: "Danh mục chuẩn hóa. Giá vốn thiếu thì để trống." },
      { id: "sc-orders", label: "Đơn đa kênh", summary: "Đơn từ các kênh đã đồng bộ, không nhân đôi đơn cũ." },
      { id: "sc-inventory", label: "Tồn kho đa kênh", summary: "Tồn kho theo bản ghi chuẩn, giữ số chủ shop đã sửa." },
      { id: "sc-customers", label: "Khách đa kênh", summary: "Khách hàng gắn với đơn và hội thoại đa kênh." },
    ],
  },
  {
    id: "analytics",
    label: "Phân tích",
    section: "intelligence",
    pages: [
      { id: "business", label: "Hiệu suất", summary: "Doanh thu, chuyển đổi, kênh và khách hàng." },
      { id: "sales", label: "Bán hàng", summary: "Doanh thu, đơn và sản phẩm bán chạy." },
      { id: "marketing", label: "Marketing", summary: "Nội dung, bình luận, hộp thư và quảng cáo." },
      { id: "finance", label: "Tài chính", summary: "Doanh thu, tiền đã thu và khoản còn phải thu." },
      { id: "memory", label: "Quyết định", summary: "Tài liệu, quyết định, lần chạy kỹ năng và lịch sử duyệt." },
      { id: "sc-analytics", label: "Lợi nhuận", summary: "Doanh thu đã ghi. Lợi nhuận để trống khi thiếu giá vốn, phí hoặc quảng cáo." },
    ],
  },
  {
    id: "knowledge",
    label: "Kiến thức",
    section: "intelligence",
    pages: [
      { id: "knowledge", label: "Kiến thức shop", summary: "Sản phẩm, chính sách, FAQ và thử bot." },
      { id: "faq", label: "FAQ", summary: "Câu hỏi thường gặp bot dùng để trả lời." },
      { id: "policies", label: "Chính sách", summary: "Giờ mở cửa, vận chuyển, thanh toán và đổi trả." },
    ],
  },
  {
    id: "integrations",
    label: "Tích hợp",
    section: "platform",
    pages: [
      { id: "health", label: "Sức khỏe kết nối", summary: "Trạng thái kênh, sàn, vận chuyển và tiện ích." },
      { id: "channels", label: "Kênh", summary: "Kết nối mạng xã hội và sàn thương mại." },
      { id: "addons", label: "Tiện ích", summary: "Tiện ích mở rộng đã đăng ký cho shop." },
      { id: "sc-integrations", label: "Tích hợp bán hàng", summary: "Kết nối chính thức, hàng chờ lỗi và nền tảng đang chờ." },
    ],
  },
  {
    id: "settings",
    label: "Cài đặt",
    section: "platform",
    pages: [
      { id: "workspace", label: "Workspace", summary: "Tên shop, gói và chế độ vận hành." },
      { id: "members", label: "Thành viên", summary: "Thành viên, vai trò và quyền." },
      { id: "billing", label: "Thanh toán", summary: "Gói USD, hạn mức phiên và tuần, lịch sử thanh toán." },
      { id: "approvals", label: "Duyệt", summary: "Bài chờ duyệt trước khi đăng hoặc lên lịch." },
      { id: "audit", label: "Nhật ký", summary: "Nhật ký thao tác của workspace." },
      { id: "jobs", label: "Việc máy chủ", summary: "Việc chạy trên máy chủ, vẫn còn khi đóng trình duyệt." },
      { id: "data", label: "Dữ liệu", summary: "Xuất dữ liệu shop. Bản xuất không gồm token kênh." },
      { id: "security", label: "Bảo mật", summary: "Phiên đăng nhập, quyền thành viên và duyệt bài." },
    ],
  },
];

const PAGE_INDEX: Record<PageId, { module: NavModule; page: NavPage }> = (() => {
  const index = {} as Record<PageId, { module: NavModule; page: NavPage }>;
  for (const mod of MODULES) {
    for (const page of mod.pages) index[page.id] = { module: mod, page };
  }
  const ai = MODULES.find((m) => m.id === "home")!;
  index.agent = {
    module: ai,
    page: { id: "agent", label: "Chi tiết agent", summary: "Vai trò, kỹ năng, việc được giao và lịch sử chạy." },
  };
  index.content = {
    module: MODULES.find((m) => m.id === "social")!,
    page: { id: "content", label: "Page & Nội dung", summary: "Kết nối Page, hộp thư, bình luận và bài đăng." },
  };
  index.company_inspect = {
    module: MODULES.find((m) => m.id === "company")!,
    page: { id: "company_inspect", label: "Chi tiết công ty", summary: "Phòng ban, vai trò và điều kiện triển khai của mẫu công ty." },
  };
  index.assistant = {
    module: ai,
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
