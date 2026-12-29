import { describe, expect, it } from "vitest";
import { pagesToTick, type PickPage } from "./facebookPages";

const page = (page_id: string, state: PickPage["state"]): PickPage => ({ page_id, name: page_id, state });

describe("pagesToTick", () => {
  it("selects every new or expired Page and skips connected, taken and finished ones", () => {
    const pages = [page("1", "new"), page("2", "connected"), page("3", "reconnect"), page("4", "taken"), page("5", "new")];
    expect(pagesToTick(pages)).toEqual(["1", "3", "5"]);
    expect(pagesToTick(pages, ["1"])).toEqual(["3", "5"]);
  });
});
