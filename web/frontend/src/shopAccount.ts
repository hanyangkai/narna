const ENTRY_KEY = "narna_shop_entry";
const ACCOUNT_KEY = "narna_shop_account";
const MENUS_KEY = "narna_shop_menus";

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

export function rememberShopAccount() {
  try {
    localStorage.setItem(ACCOUNT_KEY, "1");
    sessionStorage.setItem(ENTRY_KEY, "1");
  } catch {
    /* ignore */
  }
}

/** Only accounts created as a shop start with the short menu; opening Sales never hides the other menus. */
export function isShopAccount(): boolean {
  try {
    return localStorage.getItem(ACCOUNT_KEY) === "1";
  } catch {
    return false;
  }
}

export function shopMenusEnabled(): boolean {
  try {
    return localStorage.getItem(MENUS_KEY) === "1";
  } catch {
    return false;
  }
}

export function setShopMenusEnabled(on: boolean) {
  try {
    localStorage.setItem(MENUS_KEY, on ? "1" : "0");
  } catch {
    /* ignore */
  }
}

export function shopSignupPath(): string {
  return "/signup?product=shop";
}

export function shopLoginPath(): string {
  return "/social-business?login=1";
}

export function shopHomePath(): string {
  return "/social-business?tab=start";
}
