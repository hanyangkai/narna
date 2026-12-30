import { expect, it } from "vitest";
import { changeRequest } from "./AppEditor";

it("puts the spot under the wish, and a page cannot close the code mark", () => {
  const text = changeRequest(" đổi màu ", { tag: "button", text: "Đặt bánh", code: "<button>`x`</button>" }, "Chỗ này");
  expect(text).toBe("đổi màu\n\nChỗ này: Đặt bánh\n`<button>'x'</button>`");
  expect(changeRequest("đổi màu", null, "Chỗ này")).toBe("đổi màu");
});
