import { describe, expect, it } from "vitest";
import { shopSignupProblem } from "./shopSignup";

describe("shop signup errors", () => {
  it("names the problem an owner can fix", () => {
    expect(shopSignupProblem("Email này đã có tài khoản")).toBe("exists");
    expect(shopSignupProblem("email already registered")).toBe("exists");
    expect(shopSignupProblem("password must be at least 8 characters")).toBe("password");
    expect(shopSignupProblem("invalid email")).toBe("email");
    expect(shopSignupProblem("Failed to fetch")).toBe("failed");
  });
});
