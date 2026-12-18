"use client";

import Image from "next/image";
import Link from "next/link";
import { useState } from "react";
import type { Locale } from "@/i18n/config";
import { lp } from "@/i18n/config";
import { formatPrice, discountPercent } from "@/lib/format";
import { imageSrc } from "@/lib/images-shared";
import { sizeChart } from "@/lib/config";
import { useCart, useUi } from "@/lib/cart-store";
import { useDict, useLocale } from "./LocaleProvider";
import { Placeholder } from "./Placeholder";
import { AccordionItem } from "./Accordion";
import { Modal } from "./Modal";

export type ProductViewData = {
  id: string;
  slug: string;
  name: string;
  names: Record<Locale, string>;
  category: string;
  description: string;
  composition: string;
  care: string;
  price: number;
  compareAtPrice: number | null;
  isNew: boolean;
  images: { key: string; width: number; height: number }[];
  colors: { id: string; hex: string; name: string; names: Record<Locale, string> }[];
  variants: { size: string; stock: number }[];
};

export function ProductView({ data }: { data: ProductViewData }) {
  const t = useDict();
  const locale = useLocale();
  const add = useCart((s) => s.add);
  const openCart = useUi((s) => s.setCartOpen);

  const [colorId, setColorId] = useState(data.colors[0]?.id);
  const [size, setSize] = useState<string | null>(() => {
    const inStock = data.variants.filter((v) => v.stock > 0);
    return inStock.length === 1 && data.variants.length === 1 ? inStock[0].size : null;
  });
  const [sizeError, setSizeError] = useState(false);
  const [guide, setGuide] = useState(false);
  const [slide, setSlide] = useState(0);

  const color = data.colors.find((c) => c.id === colorId) ?? data.colors[0];
  const off = discountPercent(data.price, data.compareAtPrice);
  const soldOut = data.variants.every((v) => v.stock <= 0);
  const variant = data.variants.find((v) => v.size === size);
  const hasChart = data.variants.some((v) => sizeChart.some((r) => r.size === v.size));
  const tone = color?.hex ?? "#b0a99c";

  const onAdd = () => {
    if (!variant || variant.stock <= 0 || !color) {
      setSizeError(true);
      return;
    }
    add({
      productId: data.id,
      slug: data.slug,
      colorId: color.id,
      size: variant.size,
      price: data.price,
      name: data.names,
      color: color.names,
      tone: color.hex,
      image: data.images[0] ?? null,
      maxQty: variant.stock,
    });
    openCart(true);
  };

  const slides = data.images.length > 0 ? data.images : [null, null];

  return (
    <div className="lg:px-page lg:grid-12">
      {/* Галерея: лента на мобиле, вертикальный столбец на десктопе */}
      <div className="lg:col-span-7">
        <div
          className="flex snap-x snap-mandatory overflow-x-auto lg:flex-col lg:gap-gap lg:overflow-visible"
          data-lenis-prevent-touch
          onScroll={(e) => {
            const el = e.currentTarget;
            setSlide(Math.round(el.scrollLeft / el.clientWidth));
          }}
          aria-label={data.name}
        >
          {slides.map((img, i) => (
            <div key={img?.key ?? i} className="w-full shrink-0 snap-start">
              {img ? (
                <div className="relative aspect-[3/4]" style={{ backgroundColor: "var(--color-stone)" }}>
                  <Image
                    src={imageSrc(img.key)}
                    alt={`${data.name} — ${t.product.photo(i + 1)}`}
                    fill
                    priority={i === 0}
                    sizes="(min-width: 64rem) 58vw, 100vw"
                    className="object-cover"
                  />
                </div>
              ) : (
                <Placeholder tone={tone} label={i === 0 ? data.category : color?.name} hidden />
              )}
            </div>
          ))}
        </div>
        {slides.length > 1 && (
          <p className="caps px-page mt-3 tabular-nums text-mute lg:hidden" aria-hidden>
            {slide + 1} / {slides.length}
          </p>
        )}
      </div>

      {/* Информация */}
      <div className="px-page mt-8 lg:col-span-4 lg:col-start-9 lg:mt-0 lg:px-0">
        <div className="lg:sticky lg:top-[calc(var(--spacing-header)+2.5rem)]">
          <nav aria-label="breadcrumbs" className="caps flex gap-2 text-mute">
            <Link href={lp(locale, "/catalog")} className="link-line">
              {t.nav.catalog}
            </Link>
            <span aria-hidden>/</span>
            <span>{data.category}</span>
          </nav>
          {data.isNew && <p className="caps mt-6 text-clay">{t.catalog.new}</p>}
          <h1 className={`display text-h3 ${data.isNew ? "mt-2" : "mt-6"}`}>{data.name}</h1>
          <p className="mt-4 tabular-nums">
            {off ? (
              <>
                <span className="text-clay">{formatPrice(data.price, locale)}</span>{" "}
                <s className="text-mute" aria-label={t.product.oldPrice}>
                  {formatPrice(data.compareAtPrice!, locale)}
                </s>{" "}
                <span className="caps ml-1 text-clay">{t.product.discount(off)}</span>
              </>
            ) : (
              formatPrice(data.price, locale)
            )}
          </p>

          {/* Цвет */}
          <fieldset className="mt-10">
            <legend className="caps flex gap-2">
              {t.product.color}
              <span className="text-mute normal-case tracking-normal">— {color?.name}</span>
            </legend>
            <div className="mt-4 flex flex-wrap gap-3">
              {data.colors.map((c) => (
                <label key={c.id} className="cursor-pointer">
                  <input type="radio" name="color" value={c.id} checked={c.id === colorId} onChange={() => setColorId(c.id)} className="peer sr-only" />
                  <span
                    className="block h-8 w-8 border border-line outline-1 outline-offset-2 transition-[outline-color] duration-300 peer-checked:outline peer-checked:outline-ink peer-focus-visible:outline peer-focus-visible:outline-clay"
                    style={{ backgroundColor: c.hex }}
                    title={c.name}
                  />
                  <span className="sr-only">{c.name}</span>
                </label>
              ))}
            </div>
          </fieldset>

          {/* Размер */}
          <fieldset className="mt-8" aria-describedby={sizeError ? "size-error" : undefined}>
            <div className="flex items-baseline justify-between">
              <legend className="caps">{t.product.size}</legend>
              {hasChart && (
                <button type="button" className="caps link-line text-mute" onClick={() => setGuide(true)}>
                  {t.product.sizeGuide}
                </button>
              )}
            </div>
            <div className="mt-4 grid grid-cols-5 gap-2">
              {data.variants.map((v) => {
                const out = v.stock <= 0;
                return (
                  <label key={v.size} className={v.size.length > 3 ? "col-span-2" : ""}>
                    <input
                      type="radio"
                      name="size"
                      value={v.size}
                      disabled={out}
                      checked={size === v.size}
                      onChange={() => {
                        setSize(v.size);
                        setSizeError(false);
                      }}
                      className="peer sr-only"
                    />
                    <span
                      className={`caps flex h-11 items-center justify-center border transition-colors duration-300 peer-checked:border-ink peer-checked:bg-ink peer-checked:text-paper peer-focus-visible:outline peer-focus-visible:outline-1 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-clay ${
                        out ? "cursor-not-allowed border-line text-mute line-through" : "cursor-pointer border-line hover:border-ink"
                      }`}
                    >
                      {v.size}
                      {out && <span className="sr-only"> — {t.product.soldOut}</span>}
                    </span>
                  </label>
                );
              })}
            </div>
            {sizeError && (
              <p id="size-error" className="mt-3 text-small text-clay" role="alert">
                {t.product.selectSize}
              </p>
            )}
            {variant && variant.stock > 0 && variant.stock <= 2 && <p className="mt-3 text-small text-mute">{t.product.lowStock(variant.stock)}</p>}
          </fieldset>

          <button
            type="button"
            onClick={onAdd}
            disabled={soldOut}
            className="caps mt-8 h-13 w-full bg-ink text-paper transition-opacity duration-300 hover:opacity-85 disabled:bg-stone-deep disabled:text-mute disabled:hover:opacity-100"
          >
            {soldOut ? t.product.soldOut : t.product.addToCart}
          </button>

          <div className="mt-10 border-t border-line">
            <AccordionItem title={t.product.details} defaultOpen>
              <p>{data.description}</p>
            </AccordionItem>
            <AccordionItem title={t.product.composition}>
              <p>{data.composition}</p>
              <p className="mt-3">{data.care}</p>
            </AccordionItem>
            <AccordionItem title={t.product.delivery}>
              <p>{t.product.deliveryText}</p>
            </AccordionItem>
          </div>
        </div>
      </div>

      <Modal open={guide} onClose={() => setGuide(false)} title={t.product.sizeGuide} closeLabel={t.nav.close}>
        <table className="w-full text-small tabular-nums">
          <thead>
            <tr className="border-b border-ink text-left">
              {(["size", "bust", "waist", "hips"] as const).map((k) => (
                <th key={k} scope="col" className="caps py-3 font-normal">
                  {t.product.sizeTable[k]}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {sizeChart.map((r) => (
              <tr key={r.size} className="border-b border-line">
                <th scope="row" className="py-3 text-left font-normal">
                  {r.size}
                </th>
                <td className="py-3">{r.bust}</td>
                <td className="py-3">{r.waist}</td>
                <td className="py-3">{r.hips}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="mt-5 text-small text-mute">{t.product.sizeGuideNote}</p>
      </Modal>
    </div>
  );
}
