/** The words of the pages inside NARNA, in one place, so that the shared dictionaries stay small. */
import { useLang } from "../../i18n";

const vi = {
  title: "Trang của tôi", nav: "Mở menu", lead: "Trang và app của riêng anh/chị, nằm ngay trong NARNA. Nói cần gì, NARNA dựng xong là dùng và quản lý được luôn.",
  need: "Anh/chị cần một trang để làm gì?", hint: "Ví dụ: quản lý khách spa, ghi lịch hẹn và số tiền còn nợ", make: "Tạo trang", ask: "Tạo trang quản lý trong NARNA: ",
  ideas: "Hoặc bắt đầu từ một ý có sẵn", mine: "Trang đang có", none: "Chưa có trang nào.", loading: "Đang tải…", failed: "Chưa mở được. Hãy thử lại.", retry: "Thử lại",
  gone: "Không tìm thấy trang này. Có thể nó đã bị xóa, hoặc người tạo để riêng.", back: "Về danh sách",
  all: "Xem tất cả", add: "Tạo trang mới", private: "Chỉ mình tôi", team: "Cả nhóm dùng", outside: "Đang chia sẻ ra ngoài", byTeam: "Của nhóm",
  chatShow: "Mở khung chat", chatHide: "Ẩn khung chat", chatEmpty: "Nói với NARNA về trang này", chatLead: "Nhờ thêm việc, tra số liệu, hoặc đổi cách trang hiển thị.",
  menu: "Quản lý trang", close: "Đóng", save: "Lưu", cancel: "Hủy", reload: "Tải lại trang",
  rename: "Đổi tên và biểu tượng", name: "Tên trang", icon: "Biểu tượng (một emoji)", pin: "Ghim ở thanh bên", unpin: "Bỏ ghim", point: "Chỉ vào chỗ cần sửa",
  pointing: "Bấm vào chỗ muốn sửa trong trang.", at: "Phần cần sửa", data: "Dữ liệu", share: "Chia sẻ", links: "Kết nối", versions: "Bản cũ", copy: "Nhân bản", full: "Toàn màn hình", small: "Thu nhỏ",
  forTeam: "Cho cả nhóm dùng", forMe: "Để riêng cho tôi", teamAsk: "Mọi người trong không gian làm việc sẽ mở được trang này và sửa dữ liệu trong đó. Đoạn chat của anh/chị vẫn riêng.", teamOk: "Cho cả nhóm dùng",
  remove: "Xóa trang", removeAsk: "Xóa trang này cùng toàn bộ dữ liệu, ảnh và bản cũ? Người đang có link cũng không mở được nữa. Việc này không hoàn tác được.",
  linkOff: "Trang này chưa có link. Bật link thì ai có link cũng mở được, không cần tài khoản.", linkSafe: "Các danh sách chỉ dành cho trong NARNA sẽ không hiện ở link. Trong lúc chia sẻ, trang cũng ngừng đọc công việc và đơn hàng thật.",
  linkOn: "Bật link", linkStop: "Tắt link", copyLink: "Sao chép link", copied: "Đã sao chép", openLink: "Mở link", invitedOnly: "Chỉ người được mời mở được link", paused: "Link đang tạm dừng để kiểm tra.",
  leave: "Trang muốn mở liên kết này", go: "Mở", saveFile: "Trang muốn lưu file này", failedAction: "Chưa làm được. Hãy thử lại.", full50: "Đã đủ 50 trang. Hãy xóa bớt trang không dùng.",
  openHere: "Mở trang", openHereLead: "Trang nằm trong NARNA", keepHere: "Mở trong NARNA", keepHereLead: "Dùng và quản lý ngay tại đây, không cần link", writing: "Đang dựng trang…",
  problem_large: "Trang này quá lớn để giữ trong NARNA. Hãy nhờ làm bản gọn hơn.", problem_password: "Trang có ô nhập mật khẩu nên NARNA không giữ. Hãy nhờ bỏ ô đó.", problem_full: "Đã đủ 50 trang nên trang này chưa được giữ. Hãy xóa bớt rồi nhờ tạo lại.", problem_other: "Chưa đưa được trang vào NARNA. File vẫn còn bên dưới, bấm Mở trong NARNA để thử lại.",
  idea1: "🗄️ Văn phòng", idea1Ask: "Tạo cho mình một văn phòng: việc cần làm có hạn, lịch hẹn sắp tới, việc đang chờ duyệt và ghi chú, mở lên là thấy hôm nay cần làm gì",
  idea2: "👥 Sổ khách", idea2Ask: "Tạo trang quản lý khách hàng: tên, số điện thoại, nhu cầu, lần liên hệ gần nhất và ngày cần gọi lại",
  idea3: "📦 Kho hàng", idea3Ask: "Tạo trang quản lý kho: hàng nhập, hàng xuất, số còn lại và báo khi sắp hết",
  idea4: "🧵 Đơn đang làm", idea4Ask: "Tạo trang quản lý đơn đang làm: khách, món cần làm, hạn giao, công đoạn hiện tại và tiền cọc đã nhận",
  idea5: "🗓️ Lịch hẹn", idea5Ask: "Tạo trang quản lý lịch hẹn: khách, dịch vụ, giờ hẹn, trạng thái, xem theo ngày và theo tuần",
};
type Words = Record<keyof typeof vi, string>;
const en: Words = {
  title: "My pages", nav: "Open menu", lead: "Your own pages and apps, right inside NARNA. Say what you need. NARNA builds it, and you use and manage it here.",
  need: "What do you need a page for?", hint: "For example: manage spa customers, their appointments and what they still owe", make: "Create page", ask: "Create a page in NARNA to manage: ",
  ideas: "Or start from an idea", mine: "Your pages", none: "No pages yet.", loading: "Loading…", failed: "It did not open. Please try again.", retry: "Try again",
  gone: "This page was not found. It may have been deleted, or its maker keeps it private.", back: "Back to the list",
  all: "See all", add: "Create a new page", private: "Only me", team: "Whole team", outside: "Shared outside", byTeam: "From the team",
  chatShow: "Show the chat", chatHide: "Hide the chat", chatEmpty: "Talk to NARNA about this page", chatLead: "Ask it to add something, look up a figure, or change how the page looks.",
  menu: "Manage page", close: "Close", save: "Save", cancel: "Cancel", reload: "Reload page",
  rename: "Name and icon", name: "Page name", icon: "Icon (one emoji)", pin: "Pin to the sidebar", unpin: "Unpin", point: "Point at a part to change",
  pointing: "Click the part of the page that you want to change.", at: "The part to change", data: "Data", share: "Share", links: "Connections", versions: "Earlier versions", copy: "Duplicate", full: "Full screen", small: "Exit full screen",
  forTeam: "Let the whole team use it", forMe: "Keep it for me only", teamAsk: "Everyone in the workspace will be able to open this page and change its data. Your chat stays private.", teamOk: "Let the team use it",
  remove: "Delete page", removeAsk: "Delete this page with all its data, pictures and earlier versions? People who have a link can no longer open it. This cannot be undone.",
  linkOff: "This page has no link yet. With a link, anyone who has it can open the page without an account.", linkSafe: "Lists that are only for inside NARNA do not show in the link. While it is shared, the page also stops reading your real work and orders.",
  linkOn: "Turn the link on", linkStop: "Turn the link off", copyLink: "Copy link", copied: "Copied", openLink: "Open link", invitedOnly: "Only invited people can open the link", paused: "The link is paused for a check.",
  leave: "The page wants to open this link", go: "Open", saveFile: "The page wants to save this file", failedAction: "That did not work. Please try again.", full50: "You have 50 pages already. Please delete one you do not use.",
  openHere: "Open page", openHereLead: "The page is inside NARNA", keepHere: "Open inside NARNA", keepHereLead: "Use and manage it right here, no link needed", writing: "Building the page…",
  problem_large: "This page is too large to keep in NARNA. Please ask for a shorter one.", problem_password: "The page asks for a password, so NARNA does not keep it. Please ask to remove that field.", problem_full: "You have 50 pages already, so this one was not kept. Delete one, then ask again.", problem_other: "The page could not be put into NARNA. The file is still below: press Open inside NARNA to try again.",
  idea1: "🗄️ Office", idea1Ask: "Create an office for me: tasks with due dates, upcoming appointments, what waits for my approval, and notes, so I see what today needs when I open it",
  idea2: "👥 Customers", idea2Ask: "Create a page to manage customers: name, phone, what they need, last contact and when to call again",
  idea3: "📦 Stock", idea3Ask: "Create a page to manage stock: goods in, goods out, what is left, and a warning when something runs low",
  idea4: "🧵 Jobs in progress", idea4Ask: "Create a page to manage jobs in progress: customer, what to make, due date, current stage and deposit received",
  idea5: "🗓️ Appointments", idea5Ask: "Create a page to manage appointments: customer, service, time and status, by day and by week",
};

export function useSpaceWords(): Words {
  const { lang } = useLang();
  return lang === "vi" ? vi : en;
}
