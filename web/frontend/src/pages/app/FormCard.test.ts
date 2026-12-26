import { describe, expect, it } from "vitest";
import { RateLimitError, type FormField } from "../../api";
import { emptyFields, formProblem, siteOf } from "./FormCard";

const field = (id: string, required: boolean): FormField => ({ id, required, label: `f${id}`, type: "text", options: [], max: 0, consent: false });

describe("site form", () => {
  it("names the required fields that are empty", () => {
    expect(emptyFields([field("0", true), field("1", true), field("2", false)], { "0": "Lan" })).toEqual(["f1"]);
  });

  it("says why a form was not sent", () => {
    expect(formProblem(new Error('{"detail":{"code":"missing","message":"Họ tên"}}'))).toEqual({ key: "form.errorMissing", detail: "Họ tên" });
    expect(formProblem(new RateLimitError(1000)).key).toBe("form.errorLimit");
    expect(formProblem(new Error("<html>")).key).toBe("form.error");
    expect(formProblem(new Error('{"detail":"form not found"}')).key).toBe("form.error");
  });

  it("shows who receives the form", () => {
    expect(siteOf("https://www.salon.vn/dat-lich?a=1")).toBe("salon.vn");
  });
});
