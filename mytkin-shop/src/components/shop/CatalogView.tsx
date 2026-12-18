"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import type { CatalogQuery, ProductCard as Card } from "@/lib/catalog";
import { lp } from "@/i18n/config";
import { ProductCard } from "./ProductCard";
import { Drawer, DrawerHeader } from "./Drawer";
import { useDict, useLocale } from "./LocaleProvider";
import { Reveal } from "./Reveal";

type Facets = { sizes: string[]; colors: { name: string; hex: string }[]; priceMin: number; priceMax: number };
type Props = { title: string; cards: Card[]; facets: Facets; categories: { slug: string; name: string }[]; query: CatalogQuery };

const DENSITY_KEY = "mytkin-density";

function buildHref(base: string, q: CatalogQuery) {
  const sp = new URLSearchParams();
  if (q.category) sp.set("category", q.category);
  if (q.sizes?.length) sp.set("size", q.sizes.join(","));
  if (q.colors?.length) sp.set("color", q.colors.join(","));
  if (q.min) sp.set("min", String(q.min));
  if (q.max) sp.set("max", String(q.max));
  if (q.sort && q.sort !== "position") sp.set("sort", q.sort);
  if (q.q) sp.set("q", q.q);
  const s = sp.toString();
  return s ? `${base}?${s}` : base;
}

export function CatalogView({ title, cards, facets, categories, query }: Props) {
  const t = useDict();
  const locale = useLocale();
  const router = useRouter();
  const pathname = usePathname();
  const base = lp(locale, "/catalog");
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState<CatalogQuery>(query);
  const [dense, setDense] = useState(false);

  useEffect(() => setDraft(query), [query]);
  useEffect(() => setDense(localStorage.getItem(DENSITY_KEY) === "small"), []);

  const toggleDensity = (v: boolean) => {
    setDense(v);
    localStorage.setItem(DENSITY_KEY, v ? "small" : "large");
  };

  const go = (q: CatalogQuery) => router.push(buildHref(base, q), { scroll: false });
  const toggle = (arr: string[] | undefined, v: string) => (arr?.includes(v) ? arr.filter((x) => x !== v) : [...(arr ?? []), v]);
  const activeCount = (query.sizes?.length ?? 0) + (query.colors?.length ?? 0) + (query.min ? 1 : 0) + (query.max ? 1 : 0) + (query.category ? 1 : 0);

  return (
    <>
      <div className="grid-12 items-end gap-y-6">
        <h1 className="display col-span-12 text-h2 lg:col-span-8">{title}</h1>
        <p className="caps col-span-12 tabular-nums text-mute lg:col-span-4 lg:justify-self-end">{t.catalog.items(cards.length)}</p>
      </div>

      {/* категории — быстрые ссылки */}
      <nav className="mt-10 overflow-x-auto border-b border-line" aria-label={t.catalog.category} data-lenis-prevent>
        <ul className="flex min-w-max gap-7 pb-4">
          <li>
            <Link href={buildHref(base, { ...query, category: undefined })} className="caps link-line" aria-current={!query.category ? "page" : undefined}>
              {t.catalog.all}
            </Link>
          </li>
          {categories.map((c) => (
            <li key={c.slug}>
              <Link href={buildHref(base, { ...query, category: c.slug })} className={`caps link-line ${query.category === c.slug ? "" : "text-mute"}`} aria-current={query.category === c.slug ? "page" : undefined}>
                {c.name}
              </Link>
            </li>
          ))}
        </ul>
      </nav>

      <div className="flex items-center justify-between gap-4 py-4">
        <button type="button" className="caps link-line" onClick={() => setOpen(true)} aria-expanded={open}>
          {t.catalog.filters}
          {activeCount > 0 && <span className="tabular-nums"> ({activeCount})</span>}
        </button>
        <div className="flex items-center gap-6">
          <div className="hidden items-center gap-4 lg:flex" role="group" aria-label={t.catalog.density}>
            <button type="button" className={`caps link-line ${dense ? "text-mute" : ""}`} aria-pressed={!dense} onClick={() => toggleDensity(false)}>
              {t.catalog.densityLarge}
            </button>
            <button type="button" className={`caps link-line ${dense ? "" : "text-mute"}`} aria-pressed={dense} onClick={() => toggleDensity(true)}>
              {t.catalog.densitySmall}
            </button>
          </div>
          <label className="flex items-center gap-2">
            <span className="caps sr-only sm:not-sr-only text-mute">{t.catalog.sort}</span>
            <select
              className="caps cursor-pointer appearance-none bg-transparent py-1 pr-1 text-right outline-none"
              value={query.sort ?? "position"}
              onChange={(e) => go({ ...query, sort: e.target.value as CatalogQuery["sort"] })}
            >
              {Object.entries(t.catalog.sortOptions).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </select>
          </label>
        </div>
      </div>

      {cards.length === 0 ? (
        <div className="flex flex-col items-start gap-6 border-t border-line py-20">
          <p className="display text-h3">{t.catalog.empty}</p>
          <Link href={base} className="caps link-line">
            {t.catalog.reset}
          </Link>
        </div>
      ) : (
        <ul key={pathname + dense} className={`grid grid-cols-2 gap-x-gap gap-y-12 lg:gap-y-16 ${dense ? "lg:grid-cols-4" : "lg:grid-cols-3"}`}>
          {cards.map((c, i) => (
            <li key={c.id}>
              {i < (dense ? 4 : 3) ? (
                // первый ряд виден сразу — без раскрытия, чтобы не задерживать LCP
                <ProductCard card={c} locale={locale} headingAs="h2" priority sizes={dense ? "(min-width: 64rem) 25vw, 50vw" : "(min-width: 64rem) 33vw, 50vw"} />
              ) : (
                <Reveal delay={(i % (dense ? 4 : 3)) * 0.06}>
                  <ProductCard card={c} locale={locale} headingAs="h2" sizes={dense ? "(min-width: 64rem) 25vw, 50vw" : "(min-width: 64rem) 33vw, 50vw"} />
                </Reveal>
              )}
            </li>
          ))}
        </ul>
      )}

      <Drawer open={open} onClose={() => setOpen(false)} side="left" label={t.catalog.filters}>
        <DrawerHeader title={t.catalog.filters} onClose={() => setOpen(false)} closeLabel={t.nav.close} />
        <form
          className="flex flex-1 flex-col"
          onSubmit={(e) => {
            e.preventDefault();
            setOpen(false);
            go(draft);
          }}
        >
          <div className="flex-1 divide-y divide-line px-5 sm:px-8">
            <fieldset className="py-6">
              <legend className="caps mb-4">{t.catalog.category}</legend>
              <div className="flex flex-col gap-2">
                {[{ slug: "", name: t.catalog.all }, ...categories].map((c) => (
                  <label key={c.slug} className="flex cursor-pointer items-center gap-3">
                    <input
                      type="radio"
                      name="category"
                      className="peer sr-only"
                      checked={(draft.category ?? "") === c.slug}
                      onChange={() => setDraft({ ...draft, category: c.slug || undefined })}
                    />
                    <span className="h-3 w-3 border border-ink peer-checked:bg-ink peer-focus-visible:outline peer-focus-visible:outline-1 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-clay" aria-hidden />
                    <span>{c.name}</span>
                  </label>
                ))}
              </div>
            </fieldset>

            <fieldset className="py-6">
              <legend className="caps mb-4">{t.catalog.size}</legend>
              <div className="flex flex-wrap gap-2">
                {facets.sizes.map((s) => {
                  const on = draft.sizes?.includes(s);
                  return (
                    <button
                      key={s}
                      type="button"
                      aria-pressed={on}
                      onClick={() => setDraft({ ...draft, sizes: toggle(draft.sizes, s) })}
                      className={`caps h-10 min-w-12 border px-3 transition-colors duration-300 ${on ? "border-ink bg-ink text-paper" : "border-line hover:border-ink"}`}
                    >
                      {s}
                    </button>
                  );
                })}
              </div>
            </fieldset>

            <fieldset className="py-6">
              <legend className="caps mb-4">{t.catalog.color}</legend>
              <div className="grid grid-cols-2 gap-x-4 gap-y-3">
                {facets.colors.map((c) => {
                  const on = draft.colors?.includes(c.name);
                  return (
                    <button key={c.name} type="button" aria-pressed={on} onClick={() => setDraft({ ...draft, colors: toggle(draft.colors, c.name) })} className="flex items-center gap-3 text-left">
                      <span className={`h-4 w-4 shrink-0 border ${on ? "border-ink outline outline-1 outline-offset-2 outline-ink" : "border-line"}`} style={{ backgroundColor: c.hex }} aria-hidden />
                      <span className={on ? "" : "text-mute"}>{c.name}</span>
                    </button>
                  );
                })}
              </div>
            </fieldset>

            <fieldset className="py-6">
              <legend className="caps mb-4">{t.catalog.price}, ₴</legend>
              <div className="grid grid-cols-2 gap-4">
                <label>
                  <span className="caps text-mute">{t.catalog.priceFrom}</span>
                  <input
                    type="number"
                    inputMode="numeric"
                    min={0}
                    placeholder={String(facets.priceMin)}
                    value={draft.min ?? ""}
                    onChange={(e) => setDraft({ ...draft, min: e.target.value ? Number(e.target.value) : undefined })}
                    className="mt-2 w-full border-b border-ink bg-transparent py-2 tabular-nums outline-none focus-visible:border-clay"
                  />
                </label>
                <label>
                  <span className="caps text-mute">{t.catalog.priceTo}</span>
                  <input
                    type="number"
                    inputMode="numeric"
                    min={0}
                    placeholder={String(facets.priceMax)}
                    value={draft.max ?? ""}
                    onChange={(e) => setDraft({ ...draft, max: e.target.value ? Number(e.target.value) : undefined })}
                    className="mt-2 w-full border-b border-ink bg-transparent py-2 tabular-nums outline-none focus-visible:border-clay"
                  />
                </label>
              </div>
            </fieldset>
          </div>

          <div className="sticky bottom-0 grid grid-cols-2 gap-3 border-t border-line bg-paper px-5 py-5 sm:px-8">
            <button
              type="button"
              className="caps h-12 border border-ink"
              onClick={() => {
                const cleared = { sort: query.sort, q: query.q };
                setDraft(cleared);
                setOpen(false);
                go(cleared);
              }}
            >
              {t.catalog.reset}
            </button>
            <button type="submit" className="caps h-12 bg-ink text-paper">
              {t.catalog.apply}
            </button>
          </div>
        </form>
      </Drawer>
    </>
  );
}
