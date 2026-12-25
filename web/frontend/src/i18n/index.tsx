import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { detectLang, LANG_KEY, type Lang } from "./detect";
import { en, type TranslationKey } from "./en";
import { vi } from "./vi";

export type { Lang, TranslationKey };
export { detectLang, LANG_KEY };

const DICTS = { en, vi } as const;

type LangContextValue = {
  lang: Lang;
  setLang: (lang: Lang) => void;
  t: (key: TranslationKey) => string;
};

const LangContext = createContext<LangContextValue | null>(null);

function shopPath(pathname: string): boolean {
  return pathname === "/shop" || pathname.startsWith("/shop/") || pathname.startsWith("/social-business")
    || pathname === "/business" || pathname === "/facebook-shop"
    || (pathname === "/signup" && new URLSearchParams(window.location.search).get("product") === "shop");
}

function readInitialLang(): Lang {
  if (typeof window === "undefined") return "en";
  const saved = localStorage.getItem(LANG_KEY);
  if (saved === "en" || saved === "vi") return saved;
  if (shopPath(window.location.pathname)) {
    localStorage.setItem(LANG_KEY, "vi");
    return "vi";
  }
  return detectLang(saved, navigator.language);
}

export function LangProvider({ children }: { children: ReactNode }) {
  const [lang, setLangState] = useState<Lang>(readInitialLang);

  const setLang = useCallback((next: Lang) => {
    localStorage.setItem(LANG_KEY, next);
    setLangState(next);
  }, []);

  useEffect(() => {
    document.documentElement.lang = lang;
  }, [lang]);

  const value = useMemo<LangContextValue>(() => ({
    lang,
    setLang,
    t: (key) => DICTS[lang][key] || en[key] || key,
  }), [lang, setLang]);

  return <LangContext.Provider value={value}>{children}</LangContext.Provider>;
}

export function useLang(): LangContextValue {
  const ctx = useContext(LangContext);
  if (!ctx) {
    return {
      lang: "en",
      setLang: () => undefined,
      t: (key) => en[key] || key,
    };
  }
  return ctx;
}

export function useT() {
  return useLang().t;
}
