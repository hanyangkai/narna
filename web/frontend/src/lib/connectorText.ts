import type { Lang } from "../i18n";

/** The catalog text comes from the server in English. These are the Vietnamese versions. */
const DESCRIPTIONS_VI: Record<string, string> = {
  gmail: "Đọc thư trong tài khoản Google đã kết nối. Gửi thư phải được duyệt.",
  drive: "Tìm tệp, đọc nội dung văn bản và Google Docs. Tạo tệp hoặc Google Docs mới phải được duyệt.",
  calendar: "Xem sự kiện trên lịch chính. Tạo sự kiện phải được duyệt.",
  docs: "Tìm Google Docs và đọc nội dung.",
  sheets: "Tìm bảng tính và đọc giá trị ô. Thêm dòng hoặc sửa ô phải được duyệt.",
  outlook: "Đọc thư Outlook. Gửi thư phải được duyệt. Microsoft có thể cần quản trị viên đồng ý.",
  onedrive: "Tìm trong OneDrive và đọc tệp văn bản.",
  microsoft_calendar: "Xem sự kiện trên lịch. Tạo sự kiện phải được duyệt.",
  teams: "Xem các nhóm đã tham gia. Thường cần quản trị viên đồng ý.",
  excel: "Tìm bảng tính trong OneDrive và đọc dữ liệu.",
  sharepoint: "Tìm trang SharePoint. Thường cần quản trị viên đồng ý.",
  slack: "Xem kênh và lịch sử tin nhắn. Gửi tin phải được duyệt.",
  notion: "Tìm và đọc các trang Notion được cấp quyền. Tạo trang hoặc viết thêm phải được duyệt.",
  linear: "Xem danh sách việc trong Linear.",
  asana: "Xem dự án và việc trong Asana. Tạo việc phải được duyệt.",
  hubspot: "Đọc danh bạ khách hàng. Thêm hoặc sửa phải được duyệt.",
  salesforce: "Xem danh bạ trong Salesforce.",
  trello: "Kết nối bằng mã Trello để xem bảng và thẻ. Tạo thẻ phải được duyệt.",
  shopify: "Kết nối bằng mã Shopify Admin để đọc sản phẩm và đơn hàng.",
  woocommerce: "Kết nối bằng khoá WooCommerce để đọc đơn hàng.",
  telegram: "Kết nối bằng mã bot Telegram để đọc tin mới. Gửi tin phải được duyệt.",
  stripe: "Kết nối bằng khoá Stripe để xem số dư và giao dịch. Không chuyển tiền.",
  clickup: "Kết nối bằng mã cá nhân ClickUp để xem danh sách và việc. Tạo việc phải được duyệt.",
  pipedrive: "Kết nối bằng mã API Pipedrive để xem cơ hội bán hàng và danh bạ. Thêm mới phải được duyệt.",
  airtable: "Kết nối bằng mã truy cập cá nhân Airtable để đọc bảng. Thêm bản ghi phải được duyệt.",
  discord: "Kết nối bằng mã bot Discord để xem máy chủ. Gửi tin phải được duyệt.",
};

const ACTIONS_VI: Record<string, string> = {
  "Search messages": "Tìm thư",
  "Read one message": "Đọc một thư",
  "Send a message after approval": "Gửi thư sau khi duyệt",
  "Search files": "Tìm tệp",
  "Read file text": "Đọc nội dung tệp",
  "List events": "Xem sự kiện",
  "Create an event after approval": "Tạo sự kiện sau khi duyệt",
  "Search documents": "Tìm tài liệu",
  "Read document text": "Đọc tài liệu",
  "Search spreadsheets": "Tìm bảng tính",
  "Read spreadsheet values": "Đọc bảng tính",
  "Search mail": "Tìm thư",
  "Send mail after approval": "Gửi thư sau khi duyệt",
  "Read a text file": "Đọc tệp văn bản",
  "List joined teams": "Xem nhóm đã tham gia",
  "Search workbooks": "Tìm bảng tính",
  "Read workbook values": "Đọc bảng tính",
  "Search sites": "Tìm trang",
  "List channels": "Xem kênh",
  "Read channel history": "Đọc lịch sử kênh",
  "Post a message after approval": "Đăng tin sau khi duyệt",
  "Search pages": "Tìm trang",
  "Read a page": "Đọc một trang",
  "Add rows after approval": "Thêm dòng sau khi duyệt",
  "Change cells after approval": "Sửa ô sau khi duyệt",
  "Create a file or Google Doc after approval": "Tạo tệp hoặc Google Docs sau khi duyệt",
  "Create a page after approval": "Tạo trang sau khi duyệt",
  "Add text to a page after approval": "Viết thêm vào trang sau khi duyệt",
  "List projects": "Xem dự án",
  "Create a task after approval": "Tạo việc sau khi duyệt",
  "Add a contact after approval": "Thêm liên hệ sau khi duyệt",
  "List columns on a board": "Xem các cột trong bảng",
  "Create a card after approval": "Tạo thẻ sau khi duyệt",
  "List task lists": "Xem danh sách việc",
  "List deals": "Xem cơ hội bán hàng",
  "Add a deal after approval": "Thêm cơ hội bán hàng sau khi duyệt",
  "List bases and tables": "Xem các bảng",
  "Read records": "Đọc bản ghi",
  "Add records after approval": "Thêm bản ghi sau khi duyệt",
  "List issues": "Xem việc",
  "List tasks": "Xem việc",
  "List contacts": "Xem danh bạ",
  "Update a contact after approval": "Sửa danh bạ sau khi duyệt",
  "List boards": "Xem bảng",
  "List cards on a board": "Xem thẻ trong bảng",
  "List products": "Xem sản phẩm",
  "List orders": "Xem đơn hàng",
  "Show the connected bot": "Xem bot đã kết nối",
  "List recent bot updates": "Xem tin mới của bot",
  "Send a Telegram message after approval": "Gửi tin Telegram sau khi duyệt",
  "Read the Stripe balance": "Xem số dư Stripe",
  "List recent charges": "Xem giao dịch gần đây",
  "List servers": "Xem máy chủ",
  "Send a Discord message after approval": "Gửi tin Discord sau khi duyệt",
};

export function connectorDescription(row: { id: string; description: string; authType: string; implemented: boolean }, lang: Lang): string {
  if (lang !== "vi") return row.description;
  if (DESCRIPTIONS_VI[row.id]) return DESCRIPTIONS_VI[row.id];
  if (row.authType === "shop") return "Kết nối và quản lý trong mục Bán hàng.";
  return row.implemented ? row.description : "Ứng dụng này chưa dùng được trên NARNA.";
}

export function actionSummary(summary: string, lang: Lang): string {
  return lang === "vi" ? ACTIONS_VI[summary] || summary : summary;
}
