export type ShopSignupProblem = "exists" | "email" | "password" | "failed";

/** The signup API answers in English or Vietnamese; the form shows its own words for the cases an owner can fix. */
export function shopSignupProblem(message: string): ShopSignupProblem {
  if (/đã có tài khoản|already (?:registered|exists)/i.test(message)) return "exists";
  if (/password|mật khẩu/i.test(message)) return "password";
  if (/email/i.test(message)) return "email";
  return "failed";
}
