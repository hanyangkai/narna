/** Safe TikTok Shop OAuth failure reasons from `?tiktok=error&reason=`. */

export const TIKTOK_OAUTH_REASONS = [
  "authorization_denied",
  "invalid_state",
  "token_exchange_failed",
  "shops_fetch_failed",
  "tiktok_api_error",
  "tiktok_unreachable",
  "tiktok_not_configured",
  "no_vn_shop",
  "shop_taken",
  "channel_limit",
  "reauth_required",
  "tiktok_error",
] as const;

export type TikTokOAuthReason = (typeof TIKTOK_OAUTH_REASONS)[number];

const VI: Record<TikTokOAuthReason, string> = {
  authorization_denied:
    "Bạn đã hủy hoặc TikTok không trả mã ủy quyền. Bấm «Kết nối» trên thẻ TikTok Shop để thử lại.",
  invalid_state:
    "Phiên kết nối TikTok Shop không hợp lệ hoặc đã dùng rồi. Bấm «Kết nối» để bắt đầu lại.",
  token_exchange_failed:
    "Không đổi được mã ủy quyền TikTok (token). Thường do app key/secret hoặc Redirect URL lệch cấu hình Partner Center — thử lại hoặc báo hỗ trợ Nana.",
  shops_fetch_failed:
    "TikTok đã cấp token nhưng không lấy được danh sách gian hàng (authorized_shops). Kiểm tra chữ ký API / quyền app, rồi bấm «Kết nối» lại.",
  tiktok_api_error:
    "TikTok từ chối yêu cầu API khi kết nối. Thử lại; nếu vẫn lỗi, báo hỗ trợ Nana kèm thời điểm thử.",
  tiktok_unreachable:
    "Không kết nối được tới máy chủ TikTok Shop. Kiểm tra mạng/máy chủ rồi bấm «Kết nối» lại.",
  tiktok_not_configured:
    "TikTok Shop chưa cấu hình đủ trên máy chủ này (app key / secret / service id). Liên hệ hỗ trợ Nana.",
  no_vn_shop:
    "Tài khoản vừa ủy quyền không có gian hàng TikTok Shop khu vực Việt Nam (VN). Dùng tài khoản seller VN rồi thử lại.",
  shop_taken:
    "Gian hàng TikTok này đã được nối với một cửa hàng Nana khác. Ngắt kết nối bên kia trước, hoặc chọn gian khác.",
  channel_limit:
    "Cửa hàng Nana này đã đạt giới hạn số gian TikTok Shop được nối. Ngắt một gian cũ rồi thử lại.",
  reauth_required:
    "TikTok yêu cầu ủy quyền lại. Bấm «Kết nối» trên thẻ TikTok Shop để cấp quyền lại.",
  tiktok_error:
    "Kết nối TikTok Shop chưa xong. Bấm «Kết nối» để thử lại hoặc liên hệ hỗ trợ Nana.",
};

const EN: Record<TikTokOAuthReason, string> = {
  authorization_denied:
    "TikTok authorization was cancelled or returned no code. Click Connect on the TikTok Shop card to try again.",
  invalid_state:
    "This TikTok Shop connection session is invalid or already used. Click Connect to start again.",
  token_exchange_failed:
    "TikTok token exchange failed (often an app key/secret or Redirect URL mismatch). Try again or contact Nana support.",
  shops_fetch_failed:
    "TikTok issued a token but authorized_shops failed. Check API signing / app permissions, then click Connect again.",
  tiktok_api_error:
    "TikTok rejected an API call during connect. Try again; if it persists, contact Nana support with the time you tried.",
  tiktok_unreachable:
    "Could not reach TikTok Shop servers. Check network/server connectivity, then click Connect again.",
  tiktok_not_configured:
    "TikTok Shop is not fully configured on this server (app key / secret / service id). Contact Nana support.",
  no_vn_shop:
    "The authorized account has no Vietnam (VN) TikTok Shop. Use a VN seller account and try again.",
  shop_taken:
    "This TikTok Shop is already connected to another Nana shop. Disconnect it there first, or pick another shop.",
  channel_limit:
    "This Nana shop has reached the TikTok Shop connection limit. Disconnect an old shop, then try again.",
  reauth_required:
    "TikTok requires re-authorization. Click Connect on the TikTok Shop card to grant access again.",
  tiktok_error:
    "TikTok Shop connection did not finish. Click Connect to try again or contact Nana support.",
};

export function normalizeTikTokOAuthReason(raw: string | null | undefined): TikTokOAuthReason {
  const value = (raw || "").trim();
  return (TIKTOK_OAUTH_REASONS as readonly string[]).includes(value)
    ? (value as TikTokOAuthReason)
    : "tiktok_error";
}

export function tiktokOAuthErrorMessage(reason: string | null | undefined, lang: "vi" | "en" = "vi"): string {
  const key = normalizeTikTokOAuthReason(reason);
  return lang === "en" ? EN[key] : VI[key];
}
