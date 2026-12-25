import type { Lang } from "../i18n";

/** The built-in agents come from the server in English: name, Vietnamese name, Vietnamese summary. */
const BUILT_IN: Record<string, [string, string]> = {
  "CEO Assistant": ["Trợ lý giám đốc", "Chuẩn bị tóm tắt, theo dõi việc cần quyết và ghi chú hằng tuần."],
  "Executive Assistant": ["Trợ lý điều hành", "Soạn lịch họp, việc cần nhắc và báo cáo tình hình."],
  "Business Strategist": ["Chuyên viên chiến lược", "Phân tích thị trường, đối thủ và các phương án, nói rõ giả định."],
  "Research Analyst": ["Chuyên viên nghiên cứu", "Tìm nguồn, so sánh thông tin và viết tóm tắt có dẫn nguồn."],
  "Marketing Manager": ["Quản lý marketing", "Lên chiến dịch, soạn nội dung và làm báo cáo tuần."],
  "Content Strategist": ["Chuyên viên nội dung", "Biến một chủ đề thành dàn ý, bản nháp và danh sách nơi đăng."],
  "Sales Development": ["Tìm khách hàng mới", "Tìm hiểu khách tiềm năng và soạn tin tiếp cận để anh/chị duyệt."],
  "Financial Analyst": ["Chuyên viên tài chính", "Kiểm tra ngân sách, lãi trên từng đơn và khả năng chi từ số liệu của anh/chị."],
  "Operations Manager": ["Quản lý vận hành", "Chia mục tiêu thành việc, người làm và chỗ đang vướng."],
  "Customer Support": ["Chăm sóc khách hàng", "Soạn câu trả lời khách dựa trên thông tin shop và sản phẩm."],
  "Data Analyst": ["Chuyên viên số liệu", "Đọc bảng số liệu và giải thích con số nói lên điều gì."],
  "Software Engineering Agent": ["Kỹ sư phần mềm", "Đọc mã, đề xuất thay đổi và chạy các bước kiểm tra đã duyệt."],
  "Project Manager": ["Quản lý dự án", "Theo dõi việc đang mở, hạn chót và chỗ đang vướng."],
  "CMO Agent": ["Giám đốc marketing", "Định mục tiêu chiến dịch, khách hàng và việc ưu tiên mỗi tuần."],
  "SEO Specialist": ["Chuyên viên SEO", "Xem trang web và đề xuất cách lên top tìm kiếm."],
  "Lead Research Agent": ["Nghiên cứu khách tiềm năng", "Tìm hiểu khách và viết tóm tắt ngắn."],
  "Budget Analyst": ["Chuyên viên ngân sách", "So đề xuất với giới hạn ngân sách."],
  "HR Assistant": ["Trợ lý nhân sự", "Soạn mô tả công việc và câu hỏi phỏng vấn."],
  "Legal Research Assistant": ["Trợ lý tra cứu pháp lý", "Tìm nguồn và câu hỏi để người có chuyên môn xem lại."],
  "Procurement Agent": ["Chuyên viên mua hàng", "So sánh nhà cung cấp và viết tóm tắt trước khi mua."],
  "Business Analyst": ["Chuyên viên phân tích", "Biến câu hỏi vận hành thành dữ kiện, chỗ còn thiếu và đề xuất ngắn."],
  "Social Media Manager": ["Quản lý mạng xã hội", "Soạn bài và lịch đăng để anh/chị duyệt."],
  "Performance Marketing Analyst": ["Phân tích quảng cáo", "Xem lại số liệu chiến dịch đã có."],
  "Competitor Intelligence Agent": ["Theo dõi đối thủ", "Theo dõi thay đổi của đối thủ và tóm tắt có dẫn nguồn."],
  "Brand Strategist": ["Chuyên viên thương hiệu", "Làm rõ định vị và soạn hướng dẫn thương hiệu."],
  "CRM Assistant": ["Trợ lý khách hàng thân thiết", "Tóm tắt ghi chú về khách và chuẩn bị lần liên hệ tiếp theo."],
  "Sales Analyst": ["Phân tích bán hàng", "Xem lại các cơ hội bán hàng và chỉ ra đơn đang chững."],
  "Customer Success Agent": ["Giữ chân khách hàng", "Ghi nhận tình hình khách và đề xuất cách giữ khách."],
  "Financial Planning Assistant": ["Trợ lý kế hoạch tài chính", "Biến giả định của anh/chị thành dàn ý kế hoạch."],
  "Invoice Processing Agent": ["Xử lý hoá đơn", "Lấy thông tin từ hoá đơn tải lên để anh/chị kiểm tra."],
  "Business Performance Analyst": ["Phân tích kết quả kinh doanh", "Tóm tắt kết quả từ các báo cáo đã lưu."],
};

export function agentName(name: string, lang: Lang): string {
  return (lang === "vi" && BUILT_IN[name]?.[0]) || name;
}

export function agentSummary(name: string, summary: string, lang: Lang): string {
  return (lang === "vi" && BUILT_IN[name]?.[1]) || summary;
}
