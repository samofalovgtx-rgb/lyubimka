import { resolveLocale } from "@/i18n/config";
import type { Metadata } from "next";
import type { Locale } from "@/i18n/config";
import { getDictionary } from "@/i18n";
import { CheckoutForm } from "@/components/shop/CheckoutForm";

export async function generateMetadata({ params }: { params: Promise<{ locale: Locale }> }): Promise<Metadata> {
  const { locale } = await resolveLocale(params);
  return { title: getDictionary(locale).checkout.title, robots: { index: false } };
}

export default async function CheckoutPage({ params }: { params: Promise<{ locale: Locale }> }) {
  const { locale } = await resolveLocale(params);
  const t = getDictionary(locale);
  return (
    <main className="px-page pt-[calc(var(--spacing-header)+3rem)] lg:pt-[calc(var(--spacing-header)+5rem)]">
      <h1 className="display text-h2">{t.checkout.title}</h1>
      <CheckoutForm />
    </main>
  );
}
