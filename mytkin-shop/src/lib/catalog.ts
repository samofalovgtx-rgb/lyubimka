import "server-only";
import { cache } from "react";
import type { Prisma } from "@prisma/client";
import { db } from "./db";
import { pick, type Locale } from "@/i18n/config";

const cardInclude = {
  category: true,
  colors: { orderBy: { position: "asc" } },
  variants: { orderBy: { position: "asc" } },
  images: { orderBy: { position: "asc" } },
} satisfies Prisma.ProductInclude;

type ProductWithRelations = Prisma.ProductGetPayload<{ include: typeof cardInclude }>;

export type CardImage = { key: string; width: number; height: number };

export type ProductCard = {
  id: string;
  slug: string;
  name: string;
  category: string;
  categorySlug: string;
  price: number;
  compareAtPrice: number | null;
  isNew: boolean;
  tone: string; // hex основного цвета — для плейсхолдера
  primary: CardImage | null;
  hover: CardImage | null; // только если фото ≥ 2
  soldOut: boolean;
  sizes: string[];
  colorNames: string[];
  createdAt: number;
  position: number;
};

/** Главное фото: отмеченное isPrimary, иначе первое. Фото при наведении: отмеченное isHover, иначе следующее. */
export function orderedImages(images: ProductWithRelations["images"]): CardImage[] {
  if (images.length === 0) return [];
  const primary = images.find((i) => i.isPrimary) ?? images[0];
  const rest = images.filter((i) => i.id !== primary.id);
  return [primary, ...rest].map((i) => ({ key: i.key, width: i.width, height: i.height }));
}

function hoverImage(images: ProductWithRelations["images"]): CardImage | null {
  if (images.length < 2) return null;
  const primary = images.find((i) => i.isPrimary) ?? images[0];
  const hover = images.find((i) => i.isHover && i.id !== primary.id) ?? images.find((i) => i.id !== primary.id)!;
  return { key: hover.key, width: hover.width, height: hover.height };
}

export function toCard(p: ProductWithRelations, locale: Locale): ProductCard {
  const imgs = orderedImages(p.images);
  return {
    id: p.id,
    slug: p.slug,
    name: pick(p, "name", locale),
    category: pick(p.category, "name", locale),
    categorySlug: p.category.slug,
    price: p.price,
    compareAtPrice: p.compareAtPrice,
    isNew: p.isNew,
    tone: p.colors[0]?.hex ?? "#d9d4ca",
    primary: imgs[0] ?? null,
    hover: hoverImage(p.images),
    soldOut: p.variants.every((v) => v.stock <= 0),
    sizes: p.variants.filter((v) => v.stock > 0).map((v) => v.size),
    colorNames: p.colors.map((c) => pick(c, "name", locale)),
    createdAt: p.createdAt.getTime(),
    position: p.position,
  };
}

export const getCategories = cache(async () => db.category.findMany({ orderBy: { position: "asc" } }));

export const getVisibleProducts = cache(async () =>
  db.product.findMany({ where: { isVisible: true }, include: cardInclude, orderBy: [{ position: "asc" }, { createdAt: "desc" }] }),
);

export type CatalogQuery = {
  category?: string;
  sizes?: string[];
  colors?: string[];
  min?: number;
  max?: number;
  sort?: "position" | "new" | "priceAsc" | "priceDesc";
  q?: string;
};

/**
 * Фильтрация в памяти: каталог небольшой, а SQLite не умеет регистронезависимый поиск по кириллице.
 * При росте ассортимента перенести условия в where (PostgreSQL: mode: "insensitive").
 */
export async function queryCatalog(locale: Locale, q: CatalogQuery) {
  const all = (await getVisibleProducts()).map((p) => ({ raw: p, card: toCard(p, locale) }));
  const term = q.q?.trim().toLowerCase();

  const list = all.filter(({ raw, card }) => {
    if (q.category && card.categorySlug !== q.category) return false;
    if (q.sizes?.length && !q.sizes.some((s) => card.sizes.includes(s))) return false;
    if (q.colors?.length && !q.colors.some((c) => card.colorNames.includes(c))) return false;
    if (q.min != null && card.price < q.min) return false;
    if (q.max != null && card.price > q.max) return false;
    if (term) {
      const hay = [raw.nameUk, raw.nameRu, raw.nameEn, card.category, ...card.colorNames].join(" ").toLowerCase();
      if (!hay.includes(term)) return false;
    }
    return true;
  });

  const cards = list.map((x) => x.card);
  switch (q.sort) {
    case "new":
      cards.sort((a, b) => Number(b.isNew) - Number(a.isNew) || a.position - b.position);
      break;
    case "priceAsc":
      cards.sort((a, b) => a.price - b.price);
      break;
    case "priceDesc":
      cards.sort((a, b) => b.price - a.price);
      break;
  }

  // значения для фильтров — по всему видимому ассортименту
  const sizeOrder = ["XS", "S", "M", "L", "XL", "ONE SIZE"];
  const sizes = [...new Set(all.flatMap((x) => x.raw.variants.map((v) => v.size)))].sort(
    (a, b) => (sizeOrder.indexOf(a) + 1 || 99) - (sizeOrder.indexOf(b) + 1 || 99),
  );
  const colorMap = new Map<string, string>();
  for (const { raw } of all) for (const c of raw.colors) colorMap.set(pick(c, "name", locale), c.hex);
  const prices = all.map((x) => x.card.price);

  return {
    cards,
    facets: {
      sizes,
      colors: [...colorMap.entries()].map(([name, hex]) => ({ name, hex })),
      priceMin: prices.length ? Math.min(...prices) : 0,
      priceMax: prices.length ? Math.max(...prices) : 0,
    },
  };
}

export const getProductBySlug = cache(async (slug: string) =>
  db.product.findFirst({ where: { slug, isVisible: true }, include: cardInclude }),
);

/** «С этим носят»: вещи из других категорий, по порядку каталога. */
export async function getPairings(productId: string, categoryId: string, locale: Locale, take = 4) {
  const all = await getVisibleProducts();
  const other = all.filter((p) => p.id !== productId && p.categoryId !== categoryId);
  // по одной вещи из разных категорий, затем остальное
  const seen = new Set<string>();
  const first = other.filter((p) => (seen.has(p.categoryId) ? false : (seen.add(p.categoryId), true)));
  const rest = other.filter((p) => !first.includes(p));
  return [...first, ...rest].slice(0, take).map((p) => toCard(p, locale));
}

export const getHome = cache(async () => {
  const [content, blocks, featured] = await Promise.all([
    db.homeContent.findUnique({ where: { id: 1 } }),
    db.editorialBlock.findMany({ orderBy: { position: "asc" } }),
    db.featuredProduct.findMany({
      orderBy: { position: "asc" },
      include: { product: { include: cardInclude } },
      where: { product: { isVisible: true } },
    }),
  ]);
  return { content, blocks, featured: featured.map((f) => f.product) };
});
