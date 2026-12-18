import type { MetadataRoute } from "next";
import { db } from "@/lib/db";
import { locales, lp } from "@/i18n/config";

export const dynamic = "force-dynamic";

export default async function sitemap(): Promise<MetadataRoute.Sitemap> {
  const site = process.env.NEXT_PUBLIC_SITE_URL ?? "http://localhost:3000";
  const products = await db.product.findMany({ where: { isVisible: true }, select: { slug: true, updatedAt: true } });
  const paths = ["/", "/catalog", "/about", ...products.map((p) => `/product/${p.slug}`)];
  return paths.map((path) => ({
    url: site + lp("uk", path),
    alternates: { languages: Object.fromEntries(locales.map((l) => [l, site + lp(l, path)])) },
  }));
}
