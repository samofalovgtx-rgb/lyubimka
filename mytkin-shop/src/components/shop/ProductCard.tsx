import Image from "next/image";
import Link from "next/link";
import type { ProductCard as Card } from "@/lib/catalog";
import { imageSrc } from "@/lib/images-shared";
import { formatPrice, discountPercent } from "@/lib/format";
import { lp, type Locale } from "@/i18n/config";
import { getDictionary } from "@/i18n";
import { toneColor } from "./Placeholder";

type Props = { card: Card; locale: Locale; sizes?: string; priority?: boolean; headingAs?: "h2" | "h3" };

export function ProductCard({ card, locale, sizes = "(min-width: 64rem) 25vw, 50vw", priority, headingAs: H = "h3" }: Props) {
  const t = getDictionary(locale);
  const off = discountPercent(card.price, card.compareAtPrice);

  return (
    <Link href={lp(locale, `/product/${card.slug}`)} className="group block focus-visible:outline-offset-4">
      <div className="relative aspect-[3/4] overflow-hidden" style={{ backgroundColor: toneColor(card.tone) }}>
        {card.primary ? (
          <div className="absolute inset-0 transition-transform duration-[900ms] ease-out group-hover:scale-[1.03]">
            <Image
              src={imageSrc(card.primary.key)}
              alt={card.name}
              fill
              sizes={sizes}
              priority={priority}
              className={`object-cover transition-opacity duration-700 ease-out ${card.hover ? "group-hover:opacity-0" : ""}`}
            />
            {card.hover && (
              <Image
                src={imageSrc(card.hover.key)}
                alt=""
                fill
                sizes={sizes}
                className="object-cover opacity-0 transition-opacity duration-700 ease-out group-hover:opacity-100"
              />
            )}
          </div>
        ) : (
          <>
            <span className="caps absolute bottom-0 left-0 p-4 text-ink/75 sm:p-5">{card.category}</span>
            {/* затемнение при наведении, если фото нет */}
            <span className="absolute inset-0 bg-ink opacity-0 transition-opacity duration-500 ease-out group-hover:opacity-[0.06]" aria-hidden />
          </>
        )}
        {(card.isNew || card.soldOut) && (
          <span className={`caps absolute left-0 top-0 p-4 sm:p-5 ${card.soldOut ? "text-mute" : "text-clay"}`}>
            {card.soldOut ? t.catalog.soldOut : t.catalog.new}
          </span>
        )}
      </div>
      <div className="mt-3 flex flex-col gap-1 sm:mt-4 sm:flex-row sm:items-baseline sm:justify-between sm:gap-4">
        <H className="text-small sm:text-body">{card.name}</H>
        <p className="shrink-0 text-small tabular-nums sm:text-body">
          {off ? (
            <>
              <span className="text-clay">{formatPrice(card.price, locale)}</span>{" "}
              <s className="text-mute" aria-label={t.product.oldPrice}>
                {formatPrice(card.compareAtPrice!, locale)}
              </s>
            </>
          ) : (
            formatPrice(card.price, locale)
          )}
        </p>
      </div>
    </Link>
  );
}
