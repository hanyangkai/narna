import { actions, always, eventually, extract, now, weighted } from "@antithesishq/bombadil";
import { registerCustomAction, type State } from "@antithesishq/bombadil/browser";
import * as defaults from "@antithesishq/bombadil/browser/defaults/actions";

// Bombadil clicks and types at random in a new shop, and checks these rules after every step.
// Run: npm run fuzz. The steps of the last run are in .out-fuzz.bin (npx bombadil browser inspect).

const signedIn = extract((state: State) => Boolean(state.window.localStorage.getItem("uap_api_key")));
const text = extract((state: State) => state.document.body?.innerText.slice(0, 20_000) ?? "");

/** fuzz.ts opened the shop and passed its key in a cookie. Signing out is allowed; the next step signs in again. */
const signIn = registerCustomAction("sign in", async (document, window) => {
  const [key, shop] = (/narna_fuzz=([^;]+)/.exec(document.cookie)?.[1] ?? "").split(".");
  if (!key) throw new Error("run this with npm run fuzz");
  window.localStorage.setItem("uap_api_key", key);
  window.localStorage.setItem("nana_shop_id", shop);
  window.localStorage.setItem("narna_lang", "vi");
  document.location.assign("/social-business?tab=start");
});

export const enter = actions(() => (signedIn.current ? [] : [signIn()]));
export const explore = weighted([
  [100, defaults.clicks],
  [40, defaults.inputs],
  [10, defaults.scroll],
  [1, actions(() => ["Wait"])], // a page that is still loading offers nothing else
]).when(signedIn);

export { noUncaughtExceptions, noUnhandledPromiseRejections } from "@antithesishq/bombadil/browser/defaults/properties";

/** A crash in React leaves an empty page. A short gap while the next page loads is fine. */
export const blankPagesRecover = always(
  now(() => text.current.trim().length <= 40).implies(eventually(() => text.current.trim().length > 40).within(8, "seconds")),
);

export const nothingLeaks = always(
  () => !/\bundefined\b|\bNaN\b|\[object Object\]|Traceback|\b(?:NANA|UAP|NARNA)_[A-Z_]{3,}/.test(text.current),
);
