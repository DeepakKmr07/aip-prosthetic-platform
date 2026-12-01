import React, { createContext, useContext, useEffect, useState } from 'react';
import { TRANSLATIONS } from './translations';

const I18nContext = createContext({
  lang: 'en',
  setLang: () => {},
  t: (key) => key,
});

export function I18nProvider({ children }) {
  const [lang, setLangState] = useState(() => {
    try {
      const saved = localStorage.getItem('aip_lang');
      return saved === 'it' ? 'it' : 'en';
    } catch {
      return 'en';
    }
  });

  useEffect(() => {
    document.documentElement.lang = lang;
    document.title =
      lang === 'it'
        ? 'AiP — Studio Clinico Invaso Protesico IA & CAD Parametrico'
        : 'AiP — Clinical Prosthetic Socket AI & Parametric CAD Studio';
  }, [lang]);

  const setLang = (nextLang) => {
    const clean = nextLang === 'it' ? 'it' : 'en';
    setLangState(clean);
    try {
      localStorage.setItem('aip_lang', clean);
    } catch {
      // ignore storage failure
    }
  };

  const t = (path, vars = {}) => {
    const parts = path.split('.');
    let node = TRANSLATIONS[lang] || TRANSLATIONS.en;
    for (const p of parts) {
      node = node?.[p];
    }
    if (node === undefined) {
      node = TRANSLATIONS.en;
      for (const p of parts) {
        node = node?.[p];
      }
    }
    if (typeof node !== 'string') return node ?? path;
    return node.replace(/\{(\w+)\}/g, (_, k) => (vars[k] !== undefined ? String(vars[k]) : `{${k}}`));
  };

  return (
    <I18nContext.Provider value={{ lang, setLang, t }}>
      {children}
    </I18nContext.Provider>
  );
}

export function useI18n() {
  return useContext(I18nContext);
}
