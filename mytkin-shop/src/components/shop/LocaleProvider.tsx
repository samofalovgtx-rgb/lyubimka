"use client";

import { createContext, useContext } from "react";
import type { Locale } from "@/i18n/config";
import { getDictionary } from "@/i18n";

const Ctx = createContext<Locale>("uk");

export function LocaleProvider({ locale, children }: { locale: Locale; children: React.ReactNode }) {
  return <Ctx.Provider value={locale}>{children}</Ctx.Provider>;
}

export function useLocale() {
  return useContext(Ctx);
}

export function useDict() {
  return getDictionary(useContext(Ctx));
}
