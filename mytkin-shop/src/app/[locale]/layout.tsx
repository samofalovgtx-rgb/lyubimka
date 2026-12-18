import type { Metadata, Viewport } from "next";
import { notFound } from "next/navigation";
import { Suspense } from "react";
import "../globals.css";
import { sans, serif } from "../fonts";
import { isLocale, locales, lp, pick, type Locale } from "@/i18n/config";
import { getDictionary } from "@/i18n";
import { getCategories } from "@/lib/catalog";
import { LocaleProvider } from "@/components/shop/LocaleProvider";
import { SmoothScroll } from "@/components/shop/SmoothScroll";
import { Header } from "@/components/shop/Header";
import { Footer } from "@/components/shop/Footer";
import { CartDrawer } from "@/components/shop/CartDrawer";
import { LANG_CHOSEN_SCRIPT, LanguageChooser } from "@/components/shop/LanguageSwitch";

export function generateStaticParams() {
  return locales.map((locale) => ({ locale }));
}

export async function generateMetadata({ params }: { params: Promise<{ locale: string }> }): Promise<Metadata> {
  const { locale } = await params;
  const l = (isLocale(locale) ? locale : "uk") as Locale;
  const t = getDictionary(l);
  return {
    metadataBase: new URL(process.env.NEXT_PUBLIC_SITE_URL ?? "http://localhost:3000"),
    title: { default: "MYTKIN SHOP", template: "%s — MYTKIN SHOP" },
    description: t.meta.description,
    alternates: { languages: Object.fromEntries(locales.map((x) => [x, lp(x, "/")])) },
  };
}

export const viewport: Viewport = { themeColor: "#f4f2ee", width: "device-width", initialScale: 1 };

export default async function ShopLayout({ children, params }: { children: React.ReactNode; params: Promise<{ locale: string }> }) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  const categories = (await getCategories()).map((c) => ({ slug: c.slug, name: pick(c, "name", locale) }));

  return (
    <html lang={locale} className={`${serif.variable} ${sans.variable}`} suppressHydrationWarning>
      <body className="min-h-dvh bg-paper text-ink">
        <script dangerouslySetInnerHTML={{ __html: LANG_CHOSEN_SCRIPT }} />
        <LocaleProvider locale={locale}>
          <SmoothScroll>
            <Header categories={categories} />
            <div id="main" tabIndex={-1} className="outline-none">
              {children}
            </div>
            <Footer locale={locale} />
            <CartDrawer />
            <Suspense>
              <LanguageChooser />
            </Suspense>
          </SmoothScroll>
        </LocaleProvider>
      </body>
    </html>
  );
}
