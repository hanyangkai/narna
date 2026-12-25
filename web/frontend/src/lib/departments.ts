import type { TranslationKey } from "../i18n";

const DEPARTMENT_KEYS: Record<string, TranslationKey> = {
  "Market Research": "company.dept.research",
  Marketing: "company.dept.marketing",
  Content: "company.dept.content",
  Sales: "company.dept.sales",
  Analytics: "company.dept.analytics",
  "AI CEO review": "company.dept.ceoReview",
  Operations: "company.dept.operations",
};

/** Built-in department names in the reader's language; a name the owner typed stays as typed. */
export function displayDepartment(name: string, t: (key: TranslationKey) => string): string {
  const key = DEPARTMENT_KEYS[name];
  return key ? t(key) : name;
}
