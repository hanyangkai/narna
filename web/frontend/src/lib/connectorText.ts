import type { Lang } from "../i18n";

/** True when the person connects by pasting a token instead of signing in on the app's own page. */
export function pastesToken(row: { authType: string; ownToken?: boolean; signIn?: boolean }): boolean {
  return row.authType === "api_key" || (Boolean(row.ownToken) && !row.signIn);
}

/** Where the person makes the token, and what it must be allowed to do. */
const TOKEN_HELP: Record<string, { url: string; vi: string; en: string }> = {
  slack: {
    url: "https://api.slack.com/apps",
    vi: "Tạo ứng dụng Slack, thêm quyền channels:read, channels:history, chat:write rồi cài vào không gian làm việc. Dán mã Bot User OAuth Token vào đây, và mời bot vào kênh cần dùng.",
    en: "Create a Slack app, add channels:read, channels:history and chat:write, and install it. Paste its Bot User OAuth Token here, and invite the bot to the channels it should use.",
  },
  notion: {
    url: "https://www.notion.so/profile/integrations",
    vi: "Tạo một kết nối nội bộ (internal integration) và chép mã bí mật. Sau đó mở từng trang Notion cần dùng, vào menu ba chấm, mục Connections, chọn kết nối vừa tạo.",
    en: "Create an internal integration and copy its secret. Then open each Notion page NARNA may use and add the integration under Connections in the page menu.",
  },
  linear: {
    url: "https://linear.app/settings/account/security",
    vi: "Tạo một API key cá nhân trong phần bảo mật của tài khoản Linear.",
    en: "Create a personal API key in the security settings of your Linear account.",
  },
  asana: {
    url: "https://app.asana.com/0/my-apps",
    vi: "Tạo một mã truy cập cá nhân (personal access token). NARNA sẽ thấy đúng những gì tài khoản Asana của anh/chị thấy.",
    en: "Create a personal access token. NARNA sees what your Asana account sees.",
  },
  hubspot: {
    url: "https://app.hubspot.com",
    vi: "Trong phần cài đặt HubSpot, tạo service key (hoặc dùng private app có sẵn) với quyền đọc và ghi contacts.",
    en: "In the HubSpot settings, create a service key, or use a private app you have, with permission to read and write contacts.",
  },
  clickup: {
    url: "https://app.clickup.com/settings/apps",
    vi: "Mở phần Apps trong cài đặt ClickUp và tạo API token cá nhân.",
    en: "Open Apps in the ClickUp settings and generate a personal API token.",
  },
  pipedrive: {
    url: "https://app.pipedrive.com/settings/api",
    vi: "Mở phần API trong tuỳ chọn cá nhân của Pipedrive và chép API token.",
    en: "Open API in your personal preferences in Pipedrive and copy the API token.",
  },
  airtable: {
    url: "https://airtable.com/create/tokens",
    vi: "Tạo mã truy cập cá nhân với quyền data.records:read, data.records:write, schema.bases:read và chọn bảng được dùng.",
    en: "Create a personal access token with data.records:read, data.records:write and schema.bases:read, and choose the bases it may use.",
  },
  whatsapp: {
    url: "https://business.facebook.com/settings/system-users",
    vi: "Tạo mã truy cập cho người dùng hệ thống với quyền whatsapp_business_messaging và whatsapp_business_management. Mã số điện thoại và mã tài khoản nằm trong phần API Setup của ứng dụng Meta.",
    en: "Create a system user token with whatsapp_business_messaging and whatsapp_business_management. The phone number ID and account ID are under API Setup in your Meta app.",
  },
};

export function tokenHelp(id: string, lang: Lang): { url: string; text: string } | null {
  const help = TOKEN_HELP[id];
  return help ? { url: help.url, text: lang === "vi" ? help.vi : help.en } : null;
}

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
  ga4: "Xem lượng khách, nguồn khách, trang được xem và doanh thu của trang web.",
  search_console: "Xem từ khoá và trang nào đưa khách từ Google tới.",
  google_forms: "Đọc câu trả lời khách gửi qua biểu mẫu.",
  google_contacts: "Tìm trong danh bạ. Thêm liên hệ phải được duyệt.",
  whatsapp: "Kết nối bằng mã WhatsApp Cloud API để xem mẫu tin. Gửi tin phải được duyệt.",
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
  "List websites and apps": "Xem các trang web và ứng dụng",
  "Read the traffic report": "Đọc báo cáo lượng khách",
  "List websites": "Xem các trang web",
  "Read the Google search report": "Đọc báo cáo tìm kiếm Google",
  "Read the answers of a form": "Đọc câu trả lời của biểu mẫu",
  "Find contacts": "Tìm trong danh bạ",
  "List approved message templates": "Xem mẫu tin đã duyệt",
  "Send a WhatsApp message after approval": "Gửi tin WhatsApp sau khi duyệt",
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
