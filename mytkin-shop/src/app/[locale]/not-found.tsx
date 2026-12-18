"use client";

import Link from "next/link";
import { lp } from "@/i18n/config";
import { useDict, useLocale } from "@/components/shop/LocaleProvider";

export default function NotFound() {
  const t = useDict();
  const locale = useLocale();
  return (
    <main className="px-page grid-12 min-h-[80svh] content-end gap-y-8 pb-10 pt-[calc(var(--spacing-header)+3rem)]">
      <p className="caps col-span-12 text-mute lg:col-span-3">404</p>
      <div className="col-span-12 lg:col-span-9">
        <h1 className="display text-h1">{t.notFound.title}</h1>
        <p className="mt-8 max-w-md text-mute">{t.notFound.text}</p>
        <div className="mt-10 flex gap-8">
          <Link href={lp(locale, "/")} className="caps link-line">
            {t.notFound.back}
          </Link>
          <Link href={lp(locale, "/catalog")} className="caps link-line">
            {t.notFound.catalog}
          </Link>
        </div>
      </div>
    </main>
  );
}
