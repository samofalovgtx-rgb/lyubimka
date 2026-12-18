import Link from "next/link";
import { Suspense } from "react";
import { lp, pick, type Locale } from "@/i18n/config";
import { getDictionary } from "@/i18n";
import { getCategories } from "@/lib/catalog";
import { LanguageLinks } from "./LanguageSwitch";

export async function Footer({ locale }: { locale: Locale }) {
  const t = getDictionary(locale);
  const categories = await getCategories();
  return (
    <footer className="mt-section border-t border-line">
      <div className="px-page grid-12 gap-y-10 py-14 lg:py-20">
        <div className="col-span-12 lg:col-span-5">
          <p className="text-[0.875rem] font-medium tracking-[0.32em]">MYTKIN SHOP</p>
          <p className="mt-4 max-w-xs text-small text-mute">{t.meta.description}</p>
        </div>
        <div className="col-span-6 lg:col-span-2">
          <p className="caps mb-4 text-mute">{t.footer.shop}</p>
          <ul className="flex flex-col gap-2 text-small">
            {categories.map((c) => (
              <li key={c.id}>
                <Link href={lp(locale, `/catalog?category=${c.slug}`)} className="link-line">
                  {pick(c, "name", locale)}
                </Link>
              </li>
            ))}
          </ul>
        </div>
        <div className="col-span-6 lg:col-span-2">
          <p className="caps mb-4 text-mute">{t.footer.help}</p>
          <ul className="flex flex-col gap-2 text-small">
            <li>
              <Link href={lp(locale, "/about#delivery")} className="link-line">
                {t.footer.delivery}
              </Link>
            </li>
            <li>
              <Link href={lp(locale, "/about#delivery")} className="link-line">
                {t.footer.returns}
              </Link>
            </li>
            <li>
              <Link href={lp(locale, "/about")} className="link-line">
                {t.nav.about}
              </Link>
            </li>
          </ul>
        </div>
        <div className="col-span-12 lg:col-span-3">
          <p className="caps mb-4 text-mute">{t.footer.contacts}</p>
          <ul className="flex flex-col gap-2 text-small">
            <li>
              <a href="mailto:hello@mytkin.shop" className="link-line">
                hello@mytkin.shop
              </a>
            </li>
            <li>{t.footer.city}</li>
          </ul>
        </div>
      </div>
      <div className="px-page flex flex-col gap-4 border-t border-line py-6 sm:flex-row sm:items-center sm:justify-between">
        <p className="caps text-mute">
          © {new Date().getFullYear()} MYTKIN SHOP. {t.footer.rights}
        </p>
        <Suspense>
          <LanguageLinks />
        </Suspense>
      </div>
    </footer>
  );
}
