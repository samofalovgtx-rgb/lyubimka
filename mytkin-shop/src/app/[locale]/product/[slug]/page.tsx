import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { pick, pickAll, type Locale, resolveLocale } from "@/i18n/config";
import { getDictionary } from "@/i18n";
import { getPairings, getProductBySlug, orderedImages } from "@/lib/catalog";
import { ProductView, type ProductViewData } from "@/components/shop/ProductView";
import { ProductCard } from "@/components/shop/ProductCard";
import { Reveal } from "@/components/shop/Reveal";

type P = { params: Promise<{ locale: Locale; slug: string }> };

export function generateStaticParams() {
  return [];
}

export async function generateMetadata({ params }: P): Promise<Metadata> {
  const { locale, slug } = await resolveLocale(params);
  const p = await getProductBySlug(slug);
  if (!p) return {};
  return { title: pick(p, "name", locale), description: pick(p, "description", locale).slice(0, 160) };
}

export default async function ProductPage({ params }: P) {
  const { locale, slug } = await resolveLocale(params);
  const p = await getProductBySlug(slug);
  if (!p) notFound();
  const t = getDictionary(locale);
  const pairings = await getPairings(p.id, p.categoryId, locale);

  const data: ProductViewData = {
    id: p.id,
    slug: p.slug,
    names: pickAll(p, "name"),
    name: pick(p, "name", locale),
    category: pick(p.category, "name", locale),
    description: pick(p, "description", locale),
    composition: pick(p, "composition", locale),
    care: pick(p, "care", locale),
    price: p.price,
    compareAtPrice: p.compareAtPrice,
    isNew: p.isNew,
    images: orderedImages(p.images),
    colors: p.colors.map((c) => ({ id: c.id, hex: c.hex, name: pick(c, "name", locale), names: pickAll(c, "name") })),
    variants: p.variants.map((v) => ({ size: v.size, stock: v.stock })),
  };

  return (
    <main className="pt-header">
      <ProductView data={data} />
      {pairings.length > 0 && (
        <section className="px-page mt-section" aria-labelledby="wear-with">
          <h2 id="wear-with" className="caps mb-8 text-mute">
            {t.product.wearWith}
          </h2>
          <ul className="grid grid-cols-2 gap-x-gap gap-y-10 lg:grid-cols-4">
            {pairings.map((c, i) => (
              <li key={c.id}>
                <Reveal delay={i * 0.06}>
                  <ProductCard card={c} locale={locale} />
                </Reveal>
              </li>
            ))}
          </ul>
        </section>
      )}
    </main>
  );
}
