const ENTRY_KEY = "narna_shop_entry";

/** The visitor came from a page about selling. Accounts are all the same; this only picks the first page after sign-in. */
export function markShopEntry() {
  try {
    sessionStorage.setItem(ENTRY_KEY, "1");
  } catch {
    /* ignore */
  }
}

export function shopEntry(): boolean {
  try {
    return sessionStorage.getItem(ENTRY_KEY) === "1";
  } catch {
    return false;
  }
}

export function homeAfterSignIn(): string {
  return shopEntry() ? "/social-business" : "/";
}
