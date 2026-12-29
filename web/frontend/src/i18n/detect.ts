export type Lang = "en" | "vi";

export const LANG_KEY = "narna_lang";

export function detectLang(saved: string | null, browserLang: string | undefined): Lang {
  if (saved === "en" || saved === "vi") return saved;
  if ((browserLang || "").toLowerCase().startsWith("vi")) return "vi";
  return "en";
}
