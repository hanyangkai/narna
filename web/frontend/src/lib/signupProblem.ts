export type SignupProblem = "exists" | "email" | "password" | "failed";

/** The signup API answers in English or Vietnamese; the form shows its own words for the cases people can fix. */
export function signupProblem(message: string): SignupProblem {
  if (/đã có tài khoản|already (?:registered|exists)/i.test(message)) return "exists";
  if (/password|mật khẩu/i.test(message)) return "password";
  if (/email/i.test(message)) return "email";
  return "failed";
}
