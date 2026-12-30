import { useCallback } from "react";
import { useLang } from "../../i18n";
import { API_BASE } from "../shop/shopApi";

export const vnd = (value: number) => `${Math.round(value).toLocaleString("vi-VN")}đ`;

/** Calls for the money screens. The reason the server gives is written for the person, so it is shown as it is. */
export function useMoneyApi(apiKey: string) {
  const { lang } = useLang();
  return useCallback(async (path: string, method = "GET", body?: unknown) => {
    const res = await fetch(`${API_BASE}${path}`, {
      method,
      headers: { Authorization: `Bearer ${apiKey}`, "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    const out = await res.json().catch(() => ({}));
    if (!res.ok) {
      const vi = lang === "vi";
      const reason = typeof out.detail === "string" ? out.detail : "";
      throw new Error(res.status === 403
        ? vi ? "Bạn chưa có quyền làm việc này. Hãy nhờ chủ tài khoản." : "You do not have permission for this. Ask the account owner."
        : reason || (vi ? "Chưa làm được, bạn thử lại nhé." : "That did not work. Please try again."));
    }
    return out;
  }, [apiKey, lang]);
}
