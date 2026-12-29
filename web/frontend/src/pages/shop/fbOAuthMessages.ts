/** Safe Facebook OAuth failure reasons from `?fb_oauth=error&reason=`. */

export const FB_OAUTH_REASONS = [
  "denied",
  "missing_code",
  "bad_state",
  "state_expired",
  "not_configured",
  "token_exchange_failed",
  "oauth_failed",
  "no_pages",
  "no_page_tokens",
  "unknown_page",
] as const;

export type FbOAuthReason = (typeof FB_OAUTH_REASONS)[number];

const VI: Record<FbOAuthReason, string> = {
  denied: "Bạn đã hủy đăng nhập Facebook. Bấm Kết nối bằng Facebook khi sẵn sàng thử lại.",
  missing_code: "Facebook không trả mã đăng nhập. Bấm Kết nối bằng Facebook để thử lại.",
  bad_state: "Phiên kết nối Facebook không hợp lệ hoặc đã dùng rồi. Bấm Kết nối bằng Facebook để bắt đầu lại.",
  state_expired: "Phiên kết nối Facebook đã hết hạn. Bấm Kết nối bằng Facebook để thử lại.",
  not_configured: "Đăng nhập Facebook chưa mở trên máy chủ này. Tạm thời dùng mục «Cho nhà phát triển» hoặc liên hệ hỗ trợ Nana.",
  token_exchange_failed: "Không đổi được mã đăng nhập Facebook (token). Thường do Redirect URI lệch cấu hình App — thử lại hoặc báo hỗ trợ Nana.",
  oauth_failed: "Đăng nhập Facebook chưa xong. Bấm Kết nối bằng Facebook để thử lại.",
  no_pages: "Tài khoản Facebook này chưa quản lý Page nào (hoặc Nana chưa thấy Page). Hãy dùng tài khoản có quyền quản lý Page rồi thử lại.",
  no_page_tokens: "Facebook trả danh sách Page nhưng chưa cấp Page token. Hãy chọn đủ quyền Page khi đăng nhập rồi thử lại.",
  unknown_page: "Page vừa chọn không còn trong phiên đăng nhập. Bấm Kết nối bằng Facebook để lấy lại danh sách.",
};

const EN: Record<FbOAuthReason, string> = {
  denied: "Facebook login was cancelled. Click Connect with Facebook to try again.",
  missing_code: "Facebook did not return a login code. Click Connect with Facebook to try again.",
  bad_state: "This Facebook connection session is invalid or already used. Click Connect with Facebook to start again.",
  state_expired: "This Facebook connection session expired. Click Connect with Facebook to try again.",
  not_configured: "Facebook login is not enabled on this server. Use the developer token form or contact Nana support.",
  token_exchange_failed: "Facebook token exchange failed (often a Redirect URI mismatch). Try again or contact Nana support.",
  oauth_failed: "Facebook login did not finish. Click Connect with Facebook to try again.",
  no_pages: "This Facebook account does not manage any Pages Nana can see. Use an account with Page admin access.",
  no_page_tokens: "Facebook listed Pages but did not grant Page tokens. Approve the Page permissions and try again.",
  unknown_page: "That Page is no longer in this login session. Click Connect with Facebook to refresh the list.",
};

export function normalizeFbOAuthReason(raw: string | null | undefined): FbOAuthReason {
  const value = (raw || "").trim();
  return (FB_OAUTH_REASONS as readonly string[]).includes(value) ? (value as FbOAuthReason) : "oauth_failed";
}

export function fbOAuthErrorMessage(reason: string | null | undefined, lang: "vi" | "en" = "vi"): string {
  const key = normalizeFbOAuthReason(reason);
  return lang === "en" ? EN[key] : VI[key];
}
