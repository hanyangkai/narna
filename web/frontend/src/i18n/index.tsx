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

function readInitialLang(): Lang {
  if (typeof window === "undefined") return "en";
  return detectLang(localStorage.getItem(LANG_KEY), navigator.language);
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
