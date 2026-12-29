import { describe, expect, it } from "vitest";
import { signupProblem } from "./signupProblem";

describe("signup errors", () => {
  it("names the problem people can fix", () => {
    expect(signupProblem("Email này đã có tài khoản")).toBe("exists");
    expect(signupProblem("email already registered")).toBe("exists");
    expect(signupProblem("password must be at least 8 characters")).toBe("password");
    expect(signupProblem("invalid email")).toBe("email");
    expect(signupProblem("Failed to fetch")).toBe("failed");
  });
});
