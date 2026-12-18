import uk from "./dictionaries/uk";
import ru from "./dictionaries/ru";
import en from "./dictionaries/en";
import type { Locale } from "./config";

const dictionaries = { uk, ru, en };

export function getDictionary(locale: Locale) {
  return dictionaries[locale];
}
export type { Dictionary } from "./dictionaries/uk";
