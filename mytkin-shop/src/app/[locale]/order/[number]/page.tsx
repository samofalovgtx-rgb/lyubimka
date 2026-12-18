import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { lp, type Locale, resolveLocale } from "@/i18n/config";
import { getDictionary } from "@/i18n";
import { db } from "@/lib/db";
import { formatPrice } from "@/lib/format";
import { ClearCart } from "@/components/shop/ClearCart";

export const dynamic = "force-dynamic";
export const metadata: Metadata = { robots: { index: false } };

export default async function OrderPage({ params, searchParams }: { params: Promise<{ locale: Locale; number: string }>; searchParams: Promise<{ t?: string }> }) {
  const { locale, number } = await resolveLocale(params);
  const { t: token } = await searchParams;
  const n = Number(number);
  if (!Number.isInteger(n) || !token) notFound();
  const order = await db.order.findUnique({ where: { number: n }, include: { items: true } });
  if (!order || order.accessToken !== token) notFound();
  const t = getDictionary(locale);

  const message =
    order.paymentStatus === "paid"
      ? t.checkout.confirmPaid
      : order.paymentStatus === "cod"
        ? t.checkout.confirmCod
        : order.paymentStatus === "failed"
          ? t.checkout.confirmFailed
          : t.checkout.confirmPending;
  const success = order.paymentStatus === "paid" || order.paymentStatus === "cod";

  return (
    <main className="px-page pt-[calc(var(--spacing-header)+3rem)] lg:pt-[calc(var(--spacing-header)+5rem)]">
      {success && <ClearCart />}
      <div className="grid-12 gap-y-8">
        <p className="caps col-span-12 text-mute lg:col-span-3">{t.checkout.steps.confirm}</p>
        <div className="col-span-12 lg:col-span-8">
          <h1 className="display text-h2">{t.checkout.confirmTitle(order.number)}</h1>
          <p className="mt-6 max-w-lg text-mute" role="status">
            {message}
          </p>
        </div>
      </div>

      <div className="grid-12 mt-16 gap-y-10 lg:mt-24">
        <section className="col-span-12 lg:col-span-6 lg:col-start-4" aria-labelledby="od">
          <h2 id="od" className="caps border-b border-ink pb-3">
            {t.checkout.orderDetails}
          </h2>
          <ul className="divide-y divide-line">
            {order.items.map((i) => (
              <li key={i.id} className="flex justify-between gap-4 py-4 text-small">
                <span>
                  {i.productName}
                  <span className="block text-mute">
                    {i.colorName} · {i.size} · ×{i.quantity}
                  </span>
                </span>
                <span className="tabular-nums">{formatPrice(i.price * i.quantity, locale)}</span>
              </li>
            ))}
          </ul>
          <dl className="border-t border-line py-4 text-small">
            <div className="flex justify-between py-1">
              <dt className="text-mute">{t.checkout.delivery}</dt>
              <dd className="tabular-nums">{order.deliveryCost === 0 ? t.checkout.free : formatPrice(order.deliveryCost, locale)}</dd>
            </div>
            <div className="flex justify-between py-1 text-body">
              <dt>{t.checkout.total}</dt>
              <dd className="tabular-nums">{formatPrice(order.total, locale)}</dd>
            </div>
          </dl>
          <div className="border-t border-line py-4 text-small">
            <p className="caps mb-2 text-mute">{t.checkout.recipient}</p>
            <p>
              {order.firstName} {order.lastName}, {order.phone}
            </p>
            <p className="text-mute">
              {order.deliveryMethod === "np_branch" ? t.checkout.npBranch : t.checkout.npCourier}: {order.city}, {order.branch ?? order.address}
            </p>
          </div>
          <Link href={lp(locale, "/catalog")} className="caps mt-6 flex h-12 items-center justify-center border border-ink transition-colors duration-300 hover:bg-ink hover:text-paper">
            {t.checkout.toShop}
          </Link>
        </section>
      </div>
    </main>
  );
}
