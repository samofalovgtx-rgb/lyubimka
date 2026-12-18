import { resolveLocale } from "@/i18n/config";
import type { Metadata } from "next";
import type { Locale } from "@/i18n/config";
import { getDictionary } from "@/i18n";
import { Placeholder } from "@/components/shop/Placeholder";
import { FadeUp, Reveal } from "@/components/shop/Reveal";

export async function generateMetadata({ params }: { params: Promise<{ locale: Locale }> }): Promise<Metadata> {
  const { locale } = await resolveLocale(params);
  return { title: getDictionary(locale).about.title };
}

export default async function AboutPage({ params }: { params: Promise<{ locale: Locale }> }) {
  const { locale } = await resolveLocale(params);
  const t = getDictionary(locale);
  return (
    <main className="px-page pt-[calc(var(--spacing-header)+3rem)] lg:pt-[calc(var(--spacing-header)+5rem)]">
      <div className="grid-12 gap-y-10">
        <p className="caps col-span-12 text-mute lg:col-span-3">{t.about.title}</p>
        <FadeUp className="col-span-12 lg:col-span-8">
          <p className="display text-h2">{t.about.lead}</p>
        </FadeUp>
      </div>

      <div className="grid-12 mt-section gap-y-10">
        <Reveal className="col-span-12 lg:col-span-5 lg:col-start-2">
          <Placeholder ratio="aspect-[4/5]" label="Kyiv — atelier" tone="#6b6b4b" hidden />
        </Reveal>
        <dl className="col-span-12 self-end lg:col-span-5 lg:col-start-8">
          {t.about.blocks.map(([title, text], i) => (
            <div key={title} id={i === 3 ? "delivery" : undefined} className="grid grid-cols-12 gap-x-gap border-t border-line py-6">
              <dt className="caps col-span-12 mb-3 sm:col-span-4 sm:mb-0">{title}</dt>
              <dd className="col-span-12 text-small text-mute sm:col-span-8">{text}</dd>
            </div>
          ))}
        </dl>
      </div>

      <section id="contacts" className="grid-12 mt-section gap-y-4 border-t border-line pt-8">
        <h2 className="caps col-span-12 lg:col-span-3">{t.about.contact}</h2>
        <p className="col-span-12 text-small lg:col-span-4">
          <a href="mailto:hello@mytkin.shop" className="link-line">
            hello@mytkin.shop
          </a>
          <br />
          {t.footer.city}
        </p>
        <p className="col-span-12 text-small text-mute lg:col-span-5">{t.product.deliveryText}</p>
      </section>
    </main>
  );
}
