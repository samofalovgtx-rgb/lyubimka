"use client";

import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { LOCALE_COOKIE, locales, localeNames, lp, stripLocale, type Locale } from "@/i18n/config";
import { getDictionary } from "@/i18n";
import { useLocale } from "./LocaleProvider";

const CHOSEN_COOKIE = "mytkin_lang_chosen";

function remember(l: Locale) {
  const year = 60 * 60 * 24 * 365;
  document.cookie = `${LOCALE_COOKIE}=${l}; path=/; max-age=${year}; samesite=lax`;
  document.cookie = `${CHOSEN_COOKIE}=1; path=/; max-age=${year}; samesite=lax`;
}

function useTarget() {
  const pathname = usePathname();
  const sp = useSearchParams();
  const base = stripLocale(pathname);
  const qs = sp.toString();
  return (l: Locale) => lp(l, base) + (qs ? `?${qs}` : "");
}

export function LanguageLinks({ className = "" }: { className?: string }) {
  const current = useLocale();
  const target = useTarget();
  return (
    <ul className={`flex gap-5 ${className}`}>
      {locales.map((l) => (
        <li key={l}>
          <Link
            href={target(l)}
            hrefLang={l}
            lang={l}
            onClick={() => remember(l)}
            className={`caps link-line ${l === current ? "" : "text-mute"}`}
            aria-current={l === current ? "true" : undefined}
          >
            {l.toUpperCase()}
            <span className="sr-only"> — {localeNames[l]}</span>
          </Link>
        </li>
      ))}
    </ul>
  );
}

/**
 * При первом визите предлагает выбрать язык. Украинский — по умолчанию.
 * Плашка есть в HTML сразу (не ждёт JS); если язык уже выбран, её скрывает
 * инлайн-скрипт в layout до первой отрисовки (атрибут data-lang-chosen на <html>).
 */
export function LanguageChooser() {
  const current = useLocale();
  const target = useTarget();
  const [open, setOpen] = useState(true);

  useEffect(() => {
    if (document.cookie.includes(`${CHOSEN_COOKIE}=1`)) setOpen(false);
  }, []);

  const t = getDictionary(current);
  const close = (l: Locale) => {
    remember(l);
    setOpen(false);
  };

  if (!open) return null;
  return (
    <div
      role="dialog"
      aria-label={t.lang.title}
      className="lang-chooser fixed inset-x-0 bottom-0 z-50 border-t border-line bg-paper sm:inset-x-auto sm:bottom-6 sm:right-6 sm:w-[22rem] sm:border"
    >
      <div className="flex flex-col gap-5 p-5 sm:p-6">
        <div>
          <p className="caps">{t.lang.title}</p>
          <p className="mt-2 text-small text-mute">{t.lang.note}</p>
        </div>
        <ul className="flex flex-col border-t border-line">
          {locales.map((l) => (
            <li key={l} className="border-b border-line">
              <Link
                href={target(l)}
                lang={l}
                hrefLang={l}
                onClick={() => close(l)}
                aria-current={l === current ? "true" : undefined}
                className="flex items-center justify-between py-3 transition-colors duration-300 hover:text-mute"
              >
                <span>{localeNames[l]}</span>
                <span className={`caps ${l === current ? "" : "text-mute"}`}>{l.toUpperCase()}</span>
              </Link>
            </li>
          ))}
        </ul>
        <button type="button" className="caps link-line self-start" onClick={() => close(current)}>
          {t.nav.close}
        </button>
      </div>
    </div>
  );
}

export const LANG_CHOSEN_SCRIPT = `if(document.cookie.indexOf("${CHOSEN_COOKIE}=1")>-1)document.documentElement.setAttribute("data-lang-chosen","")`;
