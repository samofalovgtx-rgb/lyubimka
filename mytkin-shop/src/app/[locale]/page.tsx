import Image from "next/image";
import Link from "next/link";
import { lp, pick, type Locale, resolveLocale } from "@/i18n/config";
import { getDictionary } from "@/i18n";
import { getCategories, getHome, getVisibleProducts, toCard } from "@/lib/catalog";
import { imageSrc } from "@/lib/images-shared";
import { ProductCard } from "@/components/shop/ProductCard";
import { Placeholder } from "@/components/shop/Placeholder";
import { HeroTitle } from "@/components/shop/HeroTitle";
import { FadeUp, Reveal } from "@/components/shop/Reveal";
import { Newsletter } from "@/components/shop/Newsletter";

// Раскладка редакционных блоков: асимметрия по 12 колонкам
const editorialLayout = [
  { img: "lg:col-span-7", text: "lg:col-span-4 lg:col-start-9 lg:self-end", ratio: "aspect-[4/5]" },
  { img: "lg:col-span-5 lg:col-start-8 lg:mt-40", text: "lg:col-span-4 lg:col-start-2 lg:row-start-1 lg:self-start lg:mt-10", ratio: "aspect-[3/4]" },
  { img: "lg:col-span-6 lg:col-start-3", text: "lg:col-span-3 lg:col-start-10 lg:self-center", ratio: "aspect-[5/4]" },
];

export default async function HomePage({ params }: { params: Promise<{ locale: Locale }> }) {
  const { locale } = await resolveLocale(params);
  const t = getDictionary(locale);
  const [{ content, blocks, featured }, categories, all] = await Promise.all([getHome(), getCategories(), getVisibleProducts()]);

  const heroTitle = content ? pick(content, "heroTitle", locale) : "MYTKIN";
  const heroCaption = content ? pick(content, "heroCaption", locale) : "";
  const newCards = (featured.length ? featured : all.filter((p) => p.isNew).slice(0, 4)).map((p) => toCard(p, locale));
  const counts = new Map<string, number>();
  for (const p of all) counts.set(p.categoryId, (counts.get(p.categoryId) ?? 0) + 1);

  return (
    <main>
      {/* Hero */}
      <section className="px-page grid-12 min-h-svh gap-y-8 pb-10 pt-[calc(var(--spacing-header)+1rem)] lg:pb-14">
        <div className="col-span-12 flex flex-col justify-end lg:col-span-5 lg:row-start-1">
          <HeroTitle text={heroTitle} className="display text-h1" />
          <div className="mt-8 flex flex-col gap-6 lg:mt-12">
            {heroCaption && <p className="max-w-sm text-small text-mute">{heroCaption}</p>}
            <Link href={lp(locale, "/catalog")} className="caps link-line self-start">
              {t.nav.catalog}
            </Link>
          </div>
        </div>
        <div className="relative col-span-12 row-start-1 h-[62svh] lg:col-span-7 lg:col-start-6 lg:h-auto">
          {content?.heroImageKey ? (
            <Image src={imageSrc(content.heroImageKey)} alt={heroTitle.replace(/\n/g, " ")} fill priority sizes="(min-width: 64rem) 58vw, 100vw" className="object-cover" />
          ) : (
            <Placeholder label="MYTKIN — AW26" ratio="h-full" tone="#b08a61" hidden />
          )}
        </div>
      </section>

      {/* Новая коллекция */}
      {newCards.length > 0 && (
        <section className="px-page mt-section" aria-labelledby="new-title">
          <div className="grid-12 mb-10 items-end gap-y-4 lg:mb-14">
            <p className="caps col-span-12 text-mute lg:col-span-3">{t.home.newCollection}</p>
            <h2 id="new-title" className="display col-span-12 text-h2 lg:col-span-6">
              {heroTitle.split("\n")[0]}
            </h2>
            <Link href={lp(locale, "/catalog?sort=new")} className="caps link-line col-span-12 justify-self-start lg:col-span-3 lg:justify-self-end">
              {t.home.viewAll}
            </Link>
          </div>
          <ul className="grid grid-cols-2 gap-x-gap gap-y-10 lg:grid-cols-4">
            {newCards.map((c, i) => (
              <li key={c.id} className={i % 2 === 1 ? "lg:mt-16" : ""}>
                <Reveal delay={(i % 4) * 0.08}>
                  <ProductCard card={c} locale={locale} />
                </Reveal>
              </li>
            ))}
          </ul>
        </section>
      )}

      {/* Редакционные блоки */}
      <div className="mt-section flex flex-col gap-section">
        {blocks.map((b, i) => {
          const L = editorialLayout[i % editorialLayout.length];
          const title = pick(b, "title", locale);
          return (
            <section key={b.id} className="px-page grid-12 gap-y-8" aria-labelledby={`ed-${b.id}`}>
              <Reveal className={`col-span-12 ${L.img}`}>
                {b.imageKey ? (
                  <div className={`relative ${L.ratio}`}>
                    <Image src={imageSrc(b.imageKey)} alt={title} fill sizes="(min-width: 64rem) 50vw, 100vw" className="object-cover" />
                  </div>
                ) : (
                  <Placeholder ratio={L.ratio} label={pick(b, "eyebrow", locale)} tone={["#4a3428", "#9a9895", "#6b6b4b"][i % 3]} hidden />
                )}
              </Reveal>
              <FadeUp className={`col-span-12 sm:col-span-8 ${L.text}`}>
                <p className="caps text-mute">{pick(b, "eyebrow", locale)}</p>
                <h2 id={`ed-${b.id}`} className="display mt-5 text-h3">
                  {title}
                </h2>
                <p className="mt-5 max-w-md text-body text-mute">{pick(b, "text", locale)}</p>
                {b.linkHref && (
                  <Link href={lp(locale, b.linkHref)} className="caps link-line mt-8 inline-block">
                    {t.home.readMore}
                  </Link>
                )}
              </FadeUp>
            </section>
          );
        })}
      </div>

      {/* Категории */}
      <section className="px-page mt-section grid-12 gap-y-8" aria-labelledby="cat-title">
        <h2 id="cat-title" className="caps col-span-12 text-mute lg:col-span-3">
          {t.home.categories}
        </h2>
        <ul className="col-span-12 border-t border-line lg:col-span-9">
          {categories.map((c) => (
            <li key={c.id} className="border-b border-line">
              <Link href={lp(locale, `/catalog?category=${c.slug}`)} className="group flex items-baseline justify-between gap-6 py-5 lg:py-7">
                <span className="display text-h3 transition-transform duration-700 ease-out group-hover:translate-x-3">{pick(c, "name", locale)}</span>
                <span className="caps tabular-nums text-mute">{String(counts.get(c.id) ?? 0).padStart(2, "0")}</span>
              </Link>
            </li>
          ))}
        </ul>
      </section>

      <div className="mt-section">
        <Newsletter />
      </div>
    </main>
  );
}
