import type { Metadata } from "next";
import { pick, type Locale, resolveLocale } from "@/i18n/config";
import { getDictionary } from "@/i18n";
import { getCategories, queryCatalog, type CatalogQuery } from "@/lib/catalog";
import { CatalogView } from "@/components/shop/CatalogView";

type SP = Record<string, string | string[] | undefined>;

export async function generateMetadata({ params }: { params: Promise<{ locale: Locale }> }): Promise<Metadata> {
  const { locale } = await resolveLocale(params);
  return { title: getDictionary(locale).catalog.title };
}

const list = (v: string | string[] | undefined) => (Array.isArray(v) ? v : v ? v.split(",") : []).filter(Boolean);
const num = (v: string | string[] | undefined) => {
  const n = Number(Array.isArray(v) ? v[0] : v);
  return Number.isFinite(n) && n > 0 ? n : undefined;
};

export default async function CatalogPage({ params, searchParams }: { params: Promise<{ locale: Locale }>; searchParams: Promise<SP> }) {
  const { locale } = await resolveLocale(params);
  const sp = await searchParams;
  const sortRaw = typeof sp.sort === "string" ? sp.sort : "position";
  const query: CatalogQuery = {
    category: typeof sp.category === "string" ? sp.category : undefined,
    sizes: list(sp.size),
    colors: list(sp.color),
    min: num(sp.min),
    max: num(sp.max),
    sort: (["position", "new", "priceAsc", "priceDesc"].includes(sortRaw) ? sortRaw : "position") as CatalogQuery["sort"],
    q: typeof sp.q === "string" ? sp.q.slice(0, 80) : undefined,
  };
  const [{ cards, facets }, categories] = await Promise.all([queryCatalog(locale, query), getCategories()]);
  const t = getDictionary(locale);
  const current = categories.find((c) => c.slug === query.category);
  const title = query.q ? t.catalog.searchResults(query.q) : current ? pick(current, "name", locale) : t.catalog.all;

  return (
    <main className="px-page pt-[calc(var(--spacing-header)+3rem)] lg:pt-[calc(var(--spacing-header)+5rem)]">
      <CatalogView
        title={title}
        cards={cards}
        facets={facets}
        categories={categories.map((c) => ({ slug: c.slug, name: pick(c, "name", locale) }))}
        query={query}
      />
    </main>
  );
}
