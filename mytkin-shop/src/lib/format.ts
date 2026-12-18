import type { Locale } from "@/i18n/config";

const tag: Record<Locale, string> = { uk: "uk-UA", ru: "ru-UA", en: "en-GB" };

export function formatPrice(value: number, locale: Locale = "uk"): string {
  const n = new Intl.NumberFormat(tag[locale], { maximumFractionDigits: 0 }).format(value);
  return `${n.replace(/\u00a0|\u202f/g, "\u00a0")}\u00a0₴`;
}

export function discountPercent(price: number, compareAt?: number | null): number | null {
  if (!compareAt || compareAt <= price) return null;
  return Math.round((1 - price / compareAt) * 100);
}

export function formatDate(d: Date, locale: Locale = "uk"): string {
  return new Intl.DateTimeFormat(tag[locale], { day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" }).format(d);
}
