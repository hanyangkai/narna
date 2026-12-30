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
  if (keptInvite()) return "/join";
  return shopEntry() ? "/social-business" : "/";
}

const INVITE_KEY = "narna_invite";

/** An invite that was opened before sign-in. It lasts as long as this tab. */
export function keepInvite(token: string) {
  try {
    sessionStorage.setItem(INVITE_KEY, token);
  } catch {
    /* ignore */
  }
}

export function keptInvite(): string {
  try {
    return sessionStorage.getItem(INVITE_KEY) || "";
  } catch {
    return "";
  }
}

export function dropInvite() {
  try {
    sessionStorage.removeItem(INVITE_KEY);
  } catch {
    /* ignore */
  }
}
