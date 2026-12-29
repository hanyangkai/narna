import type { TranslationKey } from "../i18n";

const DEPARTMENT_KEYS: Record<string, TranslationKey> = {
  "Market Research": "company.dept.research",
  Marketing: "company.dept.marketing",
  Content: "company.dept.content",
  Sales: "company.dept.sales",
  Analytics: "company.dept.analytics",
  "AI CEO review": "company.dept.ceoReview",
  Operations: "company.dept.operations",
  "Số liệu bán hàng": "company.dept.salesFigures",
  "Chiến dịch": "company.dept.campaign",
  "Nội dung": "company.dept.content",
  "Quảng cáo": "company.dept.ads",
  "Chốt đơn": "company.dept.closing",
  "Khách cũ": "company.dept.repeat",
  "Hoa hồng": "company.dept.commission",
  "Chọn sản phẩm": "company.dept.products",
  "Lịch đăng": "company.dept.schedule",
};

/** Built-in department names in the reader's language; a name the owner typed stays as typed. */
export function displayDepartment(name: string, t: (key: TranslationKey) => string): string {
  const key = DEPARTMENT_KEYS[name];
  return key ? t(key) : name;
}
