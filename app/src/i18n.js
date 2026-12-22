import {
  createContext,
  createElement,
  useContext,
  useEffect,
  useMemo,
  useState,
} from "react";
import en from "./locales/en.json";
import pl from "./locales/pl.json";

const dictionaries = { en, pl };
const Language = createContext(null);

export function LanguageProvider({ children }) {
  const [lang, setLang] = useState("en");
  useEffect(() => {
    document.documentElement.lang = lang;
  }, [lang]);
  const value = useMemo(() => {
    const locale = lang === "pl" ? "pl-PL" : "en-US";
    const plural = new Intl.PluralRules(locale);
    function t(key, vars = {}) {
      let message = dictionaries[lang]?.[key] ?? en[key] ?? key;
      if (typeof message === "object") {
        const form = plural.select(vars.count);
        message = message[form] ?? message.other ?? en[key]?.other ?? key;
      }
      return message.replace(
        /\{(\w+)\}/g,
        (token, name) => vars[name] ?? token,
      );
    }
    return { lang, setLang, locale, t };
  }, [lang]);
  return createElement(Language.Provider, { value }, children);
}

export function useLanguage() {
  return useContext(Language);
}

export function useT() {
  return useLanguage().t;
}
