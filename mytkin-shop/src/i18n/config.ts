export const locales = ["uk", "ru", "en"] as const;
export type Locale = (typeof locales)[number];
export const defaultLocale: Locale = "uk";
export const LOCALE_COOKIE = "mytkin_locale";

export const localeNames: Record<Locale, string> = {
  uk: "Українська",
  ru: "Русский",
  en: "English",
};

export function isLocale(v: unknown): v is Locale {
  return typeof v === "string" && (locales as readonly string[]).includes(v);
}

/** Путь с префиксом языка. Украинский — без префикса. */
export function lp(locale: Locale, path = "/"): string {
  const p = path.startsWith("/") ? path : `/${path}`;
  if (locale === defaultLocale) return p;
  return p === "/" ? `/${locale}` : `/${locale}${p}`;
}

/** Убирает языковой префикс из пути. */
export function stripLocale(pathname: string): string {
  const seg = pathname.split("/")[1];
  if (isLocale(seg) && seg !== defaultLocale) {
    const rest = pathname.slice(seg.length + 1);
    return rest === "" ? "/" : rest;
  }
  return pathname;
}

type Localized = Record<string, unknown>;
const suffix: Record<Locale, string> = { uk: "Uk", ru: "Ru", en: "En" };

/** Достаёт локализованное поле, например pick(product, "name", "ru") → product.nameRu ?? product.nameUk */
export function pick(obj: Localized, field: string, locale: Locale): string {
  const v = obj[`${field}${suffix[locale]}`];
  if (typeof v === "string" && v.trim() !== "") return v;
  const fallback = obj[`${field}Uk`];
  return typeof fallback === "string" ? fallback : "";
}

export function pickAll(obj: Localized, field: string): Record<Locale, string> {
  return { uk: pick(obj, field, "uk"), ru: pick(obj, field, "ru"), en: pick(obj, field, "en") };
}

/** Для страниц [locale]: неизвестный язык → 404 (страница рендерится параллельно с layout). */
export async function resolveLocale<T extends { locale: string }>(params: Promise<T>): Promise<T & { locale: Locale }> {
  const p = await params;
  if (!isLocale(p.locale)) {
    const { notFound } = await import("next/navigation");
    notFound();
  }
  return p as T & { locale: Locale };
}
