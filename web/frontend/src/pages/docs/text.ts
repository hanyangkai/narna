import { RateLimitError } from "../../api";
import { useLang } from "../../i18n";
import { DocError } from "./docsApi";

const vi = {
  title: "Tài liệu và bảng tính", newDoc: "Tài liệu mới", newSheet: "Bảng tính mới", untitledDoc: "Tài liệu chưa đặt tên", untitledSheet: "Bảng tính chưa đặt tên",
  askNew: "Nhờ NARNA làm giúp", askNewHint: "Ví dụ: hợp đồng chụp ảnh sản phẩm, 5 triệu, trả trước 50%", makeDoc: "Viết tài liệu", makeSheet: "Lập bảng tính",
  ideas: ["Hợp đồng dịch vụ có chỗ trống để điền", "Báo giá gửi khách", "Bảng theo dõi thu chi trong tháng", "Kế hoạch bán hàng tháng tới"],
  empty: "Chưa có tài liệu nào. Tạo tài liệu trống, hoặc nhờ NARNA viết bản đầu.", upload: "Tải file lên", uploadHint: "Có sẵn file Word, Excel hay CSV? Bấm “Tải file lên” hoặc kéo file vào trang này để sửa.", uploading: "Đang đọc {name}…", dropHere: "Thả file vào đây để mở",
  leftPictures: "{n} hình ảnh hoặc biểu đồ chưa đưa vào được", leftRows: "phần vượt quá 20 trang, 2.000 hàng hoặc 52 cột đã bị bỏ", leftValues: "{n} ô được giữ kết quả thay cho công thức", leftOut: "Đã mở file. Lưu ý: {what}. File gốc trên máy không thay đổi.",
  eOldFile: "File đời cũ (.doc, .xls) hoặc có mật khẩu nên chưa đọc được. Hãy mở bằng Word hoặc Excel, bỏ mật khẩu, lưu thành .docx hoặc .xlsx rồi tải lên lại.", eFileKind: "Chỉ nhận file .docx, .xlsx, .csv, .md và .txt.", eFileBad: "File này bị hỏng hoặc không đọc được. Hãy mở ra và lưu lại rồi thử lần nữa.", eFileBig: "File quá lớn. Hãy giảm còn dưới 10 MB, hoặc tách thành nhiều file.",
  emptyTrash: "Thùng rác trống.", trash: "Thùng rác", backToList: "Tất cả tài liệu",
  copy: "Tạo bản sao", copyOf: "Bản sao của {name}", toTrash: "Bỏ vào thùng rác", restore: "Lấy lại", forever: "Xóa hẳn", foreverAsk: "Xóa hẳn “{name}” cùng mọi phiên bản? Không lấy lại được.",
  doc: "Tài liệu", sheet: "Bảng tính", edited: "Sửa {when}", loading: "Đang mở…", retry: "Thử lại", more: "Thêm",
  saved: "Đã lưu", saving: "Đang lưu…", unsaved: "Chưa lưu", offline: "Mất kết nối. Bài viết vẫn giữ trên máy này và sẽ tự lưu lại.", tooLarge: "Tài liệu quá lớn nên chưa lưu được. Hãy bớt nội dung hoặc tách làm hai.",
  gone: "Tài liệu này đã bị xóa hoặc nằm trong thùng rác. Nội dung trên màn hình không được lưu nữa.", clash: "Chỗ này vừa được sửa ở nơi khác. NARNA giữ bản của anh/chị; bản kia nằm trong mục Phiên bản.",
  people: "Mời người", notes: "Góp ý", noteHint: "Viết góp ý về đoạn đang chọn hoặc cả bài", noteSend: "Gửi góp ý", noteAt: "Về", noteDone: "Đánh dấu xong", noteOpen: "Mở lại", noteDrop: "Xóa", notesEmpty: "Chưa có góp ý nào.", from: "Của {name}", readOnly: "Anh/chị được mời xem tài liệu này nên không sửa được.",
  name: "Tên tài liệu", ask: "Nhờ NARNA", versions: "Phiên bản", download: "Tải về", close: "Đóng", undo: "Hoàn tác", redo: "Làm lại",
  text: "Văn bản", h1: "Tiêu đề lớn", h2: "Tiêu đề vừa", h3: "Tiêu đề nhỏ", style: "Kiểu chữ", bold: "Đậm", italic: "Nghiêng", underline: "Gạch chân", strike: "Gạch ngang",
  bullets: "Danh sách", numbers: "Danh sách số", tasks: "Việc cần làm", quote: "Trích dẫn", rule: "Đường kẻ", link: "Liên kết", linkHint: "https://…", linkSet: "Gắn", linkDrop: "Bỏ liên kết",
  table: "Bảng", addRow: "Thêm hàng", addCol: "Thêm cột", dropRow: "Xóa hàng", dropCol: "Xóa cột", dropTable: "Xóa bảng", start: "Bắt đầu viết, hoặc bấm “Nhờ NARNA”…", toolbar: "Định dạng",
  askPart: "Sửa đoạn đang chọn", askInsert: "Viết thêm tại con trỏ", askAll: "Sửa cả tài liệu", askWrite: "Viết cả tài liệu", askHint: "Anh/chị muốn sửa gì?", askSheetHint: "Ví dụ: thêm cột lợi nhuận và dòng tổng",
  selected: "Đang chọn", nothing: "Chọn một đoạn trong tài liệu trước.", send: "Gửi", working: "NARNA đang làm…", proposal: "NARNA đề xuất", apply: "Đưa vào", drop: "Bỏ", again: "Làm lại", check: "Xem lại số và tên trước khi dùng.",
  cells: "{n} ô thay đổi", moreCells: "và {n} ô khác", badCells: "{n} ô sẽ báo lỗi công thức", onSheet: "Trang {name}", cleared: "xóa",
  versionsEmpty: "Chưa có phiên bản nào. NARNA tự giữ bản cũ khi anh/chị sửa.", auto: "Tự lưu", beforeAsk: "Trước khi NARNA sửa", beforeRestore: "Trước khi quay lại bản cũ", conflict: "Bản sửa ở nơi khác", named: "Đã đặt tên",
  nameHint: "Đặt tên cho bản hiện tại", keep: "Lưu bản này", useVersion: "Quay lại bản này", back: "Quay lại",
  fileWord: "Word (.docx)", filePdf: "PDF", fileMd: "Văn bản thuần (.md)", fileExcel: "Excel (.xlsx)", fileCsv: "CSV, trang đang mở",
  formula: "Nội dung ô", cellAt: "Ô", format: "Dạng số", fAuto: "Tự động", fNumber: "Số", fVnd: "Tiền ₫", fUsd: "Tiền $", fPercent: "Phần trăm", fDate: "Ngày", fText: "Chữ",
  left: "Trái", center: "Giữa", right: "Phải", fillColor: "Màu nền", noColor: "Không màu", sortUp: "Sắp xếp tăng", sortDown: "Sắp xếp giảm", rowsCols: "Hàng, cột",
  rowAbove: "Thêm hàng phía trên", rowBelow: "Thêm hàng phía dưới", rowDrop: "Xóa hàng đang chọn", colLeft: "Thêm cột bên trái", colRight: "Thêm cột bên phải", colDrop: "Xóa cột đang chọn", sum: "Tính tổng",
  total: "Tổng", average: "Trung bình", count: "Đếm", addSheet: "Thêm trang", renameSheet: "Đổi tên trang", dropSheet: "Xóa trang", grid: "Bảng tính",
  eQuota: "Đã hết lượt dùng NARNA của gói này.", eLong: "Phần này quá dài để sửa một lần. Hãy chọn một đoạn ngắn hơn.", eCut: "Câu trả lời dài quá nên bị cắt. Hãy yêu cầu từng phần nhỏ hơn.",
  eAnswer: "NARNA chưa làm được yêu cầu này. Anh/chị viết rõ hơn rồi thử lại.", eBusy: "NARNA đang bận. Anh/chị thử lại sau ít phút.", eLimit: "Tài khoản đã có 300 tài liệu. Hãy xóa hẳn bớt trong thùng rác.", eMissing: "Không tìm thấy tài liệu này.", eOther: "Chưa làm được. Anh/chị thử lại nhé.",
};

export type DocText = typeof vi;

const en: DocText = {
  title: "Documents and sheets", newDoc: "New document", newSheet: "New sheet", untitledDoc: "Untitled document", untitledSheet: "Untitled sheet",
  askNew: "Ask NARNA to make one", askNewHint: "For example: a product photo contract, $200, half up front", makeDoc: "Write a document", makeSheet: "Make a sheet",
  ideas: ["A service contract with blanks to fill in", "A quotation for a customer", "A monthly income and expense tracker", "A sales plan for next month"],
  empty: "No documents yet. Start an empty one, or ask NARNA for a first draft.", upload: "Upload a file", uploadHint: "Have a Word, Excel or CSV file? Press “Upload a file” or drop it on this page to edit it.", uploading: "Reading {name}…", dropHere: "Drop the file here to open it",
  leftPictures: "{n} pictures or charts were left out", leftRows: "anything past 20 sheets, 2,000 rows or 52 columns was left out", leftValues: "{n} cells keep their result instead of the formula", leftOut: "The file is open. Note: {what}. The file on your computer has not changed.",
  eOldFile: "This is an old file (.doc, .xls) or it has a password. Open it in Word or Excel, remove the password, save it as .docx or .xlsx, and upload it again.", eFileKind: "Only .docx, .xlsx, .csv, .md and .txt files work.", eFileBad: "This file is damaged or could not be read. Open it, save it again, and retry.", eFileBig: "The file is too large. Make it smaller than 10 MB or split it.",
  emptyTrash: "The trash is empty.", trash: "Trash", backToList: "All documents",
  copy: "Make a copy", copyOf: "Copy of {name}", toTrash: "Move to trash", restore: "Restore", forever: "Delete for good", foreverAsk: "Delete “{name}” and all its versions? This cannot be undone.",
  doc: "Document", sheet: "Sheet", edited: "Edited {when}", loading: "Opening…", retry: "Try again", more: "More",
  saved: "Saved", saving: "Saving…", unsaved: "Not saved", offline: "No connection. Your text is kept on this device and will be saved when it is back.", tooLarge: "The document is too large to save. Shorten it or split it in two.",
  gone: "This document was deleted or is in the trash. What you see is no longer saved.", clash: "This part was just changed somewhere else. Yours is kept; the other one is under Versions.",
  people: "Invite", notes: "Comments", noteHint: "Comment on the selected part or on all of it", noteSend: "Send comment", noteAt: "About", noteDone: "Mark done", noteOpen: "Reopen", noteDrop: "Delete", notesEmpty: "No comments yet.", from: "From {name}", readOnly: "You were invited to see this document, so you cannot change it.",
  name: "Document name", ask: "Ask NARNA", versions: "Versions", download: "Download", close: "Close", undo: "Undo", redo: "Redo",
  text: "Text", h1: "Large heading", h2: "Medium heading", h3: "Small heading", style: "Text style", bold: "Bold", italic: "Italic", underline: "Underline", strike: "Strikethrough",
  bullets: "List", numbers: "Numbered list", tasks: "To-do list", quote: "Quote", rule: "Line", link: "Link", linkHint: "https://…", linkSet: "Set", linkDrop: "Remove link",
  table: "Table", addRow: "Add row", addCol: "Add column", dropRow: "Delete row", dropCol: "Delete column", dropTable: "Delete table", start: "Start writing, or press “Ask NARNA”…", toolbar: "Formatting",
  askPart: "Change the selected part", askInsert: "Add text at the cursor", askAll: "Change the whole document", askWrite: "Write the whole document", askHint: "What should change?", askSheetHint: "For example: add a profit column and a total row",
  selected: "Selected", nothing: "Select a part of the document first.", send: "Send", working: "NARNA is working…", proposal: "NARNA suggests", apply: "Use it", drop: "Discard", again: "Try again", check: "Check names and numbers before you use it.",
  cells: "{n} cells change", moreCells: "and {n} more", badCells: "{n} cells will show a formula error", onSheet: "Sheet {name}", cleared: "cleared",
  versionsEmpty: "No versions yet. NARNA keeps the earlier state as you edit.", auto: "Saved automatically", beforeAsk: "Before a change by NARNA", beforeRestore: "Before going back", conflict: "Changed somewhere else", named: "Named",
  nameHint: "Name the current state", keep: "Keep this version", useVersion: "Go back to this version", back: "Back",
  fileWord: "Word (.docx)", filePdf: "PDF", fileMd: "Plain text (.md)", fileExcel: "Excel (.xlsx)", fileCsv: "CSV, the open sheet",
  formula: "Cell content", cellAt: "Cell", format: "Number format", fAuto: "Automatic", fNumber: "Number", fVnd: "Money ₫", fUsd: "Money $", fPercent: "Percent", fDate: "Date", fText: "Text",
  left: "Left", center: "Center", right: "Right", fillColor: "Fill color", noColor: "No color", sortUp: "Sort up", sortDown: "Sort down", rowsCols: "Rows, columns",
  rowAbove: "Insert row above", rowBelow: "Insert row below", rowDrop: "Delete selected rows", colLeft: "Insert column left", colRight: "Insert column right", colDrop: "Delete selected columns", sum: "Sum",
  total: "Sum", average: "Average", count: "Count", addSheet: "Add sheet", renameSheet: "Rename sheet", dropSheet: "Delete sheet", grid: "Sheet",
  eQuota: "This plan has no NARNA turns left.", eLong: "This is too long to change at once. Select a shorter part.", eCut: "The answer was too long and got cut. Ask for a smaller part.",
  eAnswer: "NARNA could not do this. Say it in more detail and try again.", eBusy: "NARNA is busy. Try again in a few minutes.", eLimit: "The account already has 300 documents. Delete some for good from the trash.", eMissing: "This document was not found.", eOther: "That did not work. Please try again.",
};

export function useDocText(): { x: DocText; lang: "vi" | "en" } {
  const { lang } = useLang();
  return { x: lang === "vi" ? vi : en, lang: lang === "vi" ? "vi" : "en" };
}

export const put = (text: string, name: string | number) => text.replace(/\{\w+\}/, () => String(name));

export function problem(x: DocText, error: unknown): string {
  if (error instanceof RateLimitError) return x.eBusy;
  if (!(error instanceof DocError)) return x.eOther;
  if (error.status === 402) return x.eQuota;
  if (error.status === 404) return x.eMissing;
  if (error.message.includes("file is too large")) return x.eFileBig;
  if (error.message.includes("old or locked")) return x.eOldFile;
  if (error.message.includes("unknown kind of file")) return x.eFileKind;
  if (error.message.includes("file could not be read")) return x.eFileBad;
  if (error.status === 413) return x.tooLarge;
  if (error.message.includes("too long to rewrite")) return x.eLong;
  if (error.message.includes("was cut")) return x.eCut;
  if (error.message.includes("documents for one account")) return x.eLimit;
  if (error.message.includes("select a part")) return x.nothing;
  if (error.status === 422) return x.eAnswer;
  if (error.status === 502 || error.status === 503) return x.eBusy;
  return x.eOther;
}
