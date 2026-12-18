"use client";

import Image from "next/image";
import Link from "next/link";
import { useSyncExternalStore } from "react";
import { cartTotal, useCart, useUi } from "@/lib/cart-store";
import { formatPrice } from "@/lib/format";
import { imageSrc } from "@/lib/images-shared";
import { lp } from "@/i18n/config";
import { Drawer, DrawerHeader } from "./Drawer";
import { useDict, useLocale } from "./LocaleProvider";
import { toneColor } from "./Placeholder";

const noop = () => () => {};

export function CartDrawer() {
  const t = useDict();
  const locale = useLocale();
  const open = useUi((s) => s.cartOpen);
  const setOpen = useUi((s) => s.setCartOpen);
  const { items, setQty, remove } = useCart();
  const hydrated = useSyncExternalStore(noop, () => true, () => false);
  const list = hydrated ? items : [];

  return (
    <Drawer open={open} onClose={() => setOpen(false)} label={t.cart.title}>
      <DrawerHeader title={`${t.cart.title} (${list.reduce((n, i) => n + i.quantity, 0)})`} onClose={() => setOpen(false)} closeLabel={t.nav.close} />
      {list.length === 0 ? (
        <div className="flex flex-1 flex-col items-start justify-between gap-8 px-5 py-8 sm:px-8">
          <p className="display text-h3">{t.cart.empty}</p>
          <Link href={lp(locale, "/catalog")} onClick={() => setOpen(false)} className="caps flex h-12 w-full items-center justify-center bg-ink text-paper">
            {t.cart.continue}
          </Link>
        </div>
      ) : (
        <>
          <ul className="flex-1 divide-y divide-line px-5 sm:px-8">
            {list.map((i) => (
              <li key={i.id} className="flex gap-4 py-5">
                <Link href={lp(locale, `/product/${i.slug}`)} onClick={() => setOpen(false)} className="relative block aspect-[3/4] w-20 shrink-0 overflow-hidden" style={{ backgroundColor: toneColor(i.tone) }}>
                  {i.image && <Image src={imageSrc(i.image.key)} alt={i.name[locale]} fill sizes="80px" className="object-cover" />}
                </Link>
                <div className="flex flex-1 flex-col justify-between gap-3">
                  <div className="flex justify-between gap-3">
                    <div>
                      <p className="text-small">{i.name[locale]}</p>
                      <p className="mt-1 text-small text-mute">
                        {i.color[locale]} · {i.size}
                      </p>
                    </div>
                    <p className="text-small tabular-nums">{formatPrice(i.price * i.quantity, locale)}</p>
                  </div>
                  <div className="flex items-center justify-between">
                    <div className="flex items-center border border-line" role="group" aria-label={t.cart.qty}>
                      <button type="button" className="h-8 w-8" onClick={() => setQty(i.id, i.quantity - 1)} disabled={i.quantity <= 1} aria-label={t.cart.decrease}>
                        −
                      </button>
                      <span className="w-6 text-center text-small tabular-nums" aria-live="polite">
                        {i.quantity}
                      </span>
                      <button type="button" className="h-8 w-8 disabled:text-mute" onClick={() => setQty(i.id, i.quantity + 1)} disabled={i.quantity >= Math.min(i.maxQty, 10)} aria-label={t.cart.increase}>
                        +
                      </button>
                    </div>
                    <button type="button" className="caps link-line text-mute" onClick={() => remove(i.id)}>
                      {t.cart.remove}
                    </button>
                  </div>
                </div>
              </li>
            ))}
          </ul>
          <div className="sticky bottom-0 border-t border-line bg-paper px-5 py-6 sm:px-8">
            <div className="flex justify-between">
              <span className="caps">{t.cart.subtotal}</span>
              <span className="tabular-nums">{formatPrice(cartTotal(list), locale)}</span>
            </div>
            <p className="mt-2 text-small text-mute">{t.cart.deliveryNote}</p>
            <Link href={lp(locale, "/checkout")} onClick={() => setOpen(false)} className="caps mt-5 flex h-12 items-center justify-center bg-ink text-paper transition-opacity duration-300 hover:opacity-85">
              {t.cart.checkout}
            </Link>
          </div>
        </>
      )}
    </Drawer>
  );
}
