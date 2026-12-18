import Link from "next/link";
import { notFound } from "next/navigation";
import { db } from "@/lib/db";
import { formatDate, formatPrice } from "@/lib/format";
import { DELIVERY_LABELS, PAYMENT_LABELS } from "@/components/admin/order-labels";
import { OrderStatusForm } from "@/components/admin/OrderStatusForm";

export const metadata = { title: "Замовлення" };
export const dynamic = "force-dynamic";

export default async function OrderPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const o = await db.order.findUnique({ where: { id }, include: { items: true } });
  if (!o) notFound();
  return (
    <div className="max-w-4xl">
      <Link href="/admin/orders" className="text-mute underline-offset-4 hover:underline">
        ← Замовлення
      </Link>
      <div className="mb-6 mt-2 flex flex-wrap items-baseline justify-between gap-3">
        <h1 className="text-lead">Замовлення №{o.number}</h1>
        <span className="text-mute tabular-nums">{formatDate(o.createdAt)}</span>
      </div>

      <div className="grid gap-8 lg:grid-cols-[1fr_18rem]">
        <div className="flex flex-col gap-8">
          <section>
            <h2 className="mb-2 border-b border-ink pb-2 text-mute">Товари</h2>
            <table className="w-full">
              <tbody>
                {o.items.map((i) => (
                  <tr key={i.id} className="border-b border-line align-top">
                    <td className="py-3 pr-3">
                      {i.productId ? (
                        <Link href={`/admin/products/${i.productId}`} className="underline-offset-4 hover:underline">
                          {i.productName}
                        </Link>
                      ) : (
                        i.productName
                      )}
                      <span className="block text-micro text-mute">
                        {i.colorName} · {i.size}
                      </span>
                    </td>
                    <td className="py-3 pr-3 text-right tabular-nums text-mute">
                      {i.quantity} × {formatPrice(i.price)}
                    </td>
                    <td className="py-3 text-right tabular-nums">{formatPrice(i.price * i.quantity)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <dl className="mt-3 flex flex-col gap-1">
              <div className="flex justify-between text-mute">
                <dt>Товари</dt>
                <dd className="tabular-nums">{formatPrice(o.subtotal)}</dd>
              </div>
              <div className="flex justify-between text-mute">
                <dt>Доставка</dt>
                <dd className="tabular-nums">{o.deliveryCost ? formatPrice(o.deliveryCost) : "Безкоштовно"}</dd>
              </div>
              <div className="flex justify-between text-body">
                <dt>Разом</dt>
                <dd className="tabular-nums">{formatPrice(o.total)}</dd>
              </div>
            </dl>
          </section>

          <section className="grid gap-6 sm:grid-cols-2">
            <div>
              <h2 className="mb-2 border-b border-ink pb-2 text-mute">Клієнт</h2>
              <p>
                {o.firstName} {o.lastName}
              </p>
              <p>
                <a href={`tel:${o.phone}`} className="underline-offset-4 hover:underline">
                  {o.phone}
                </a>
              </p>
              <p>
                <a href={`mailto:${o.email}`} className="underline-offset-4 hover:underline">
                  {o.email}
                </a>
              </p>
              <p className="mt-1 text-micro text-mute">Мова сайту: {o.locale.toUpperCase()}</p>
            </div>
            <div>
              <h2 className="mb-2 border-b border-ink pb-2 text-mute">Доставка</h2>
              <p>{DELIVERY_LABELS[o.deliveryMethod]}</p>
              <p>
                {o.city}, {o.branch ?? o.address}
              </p>
              {o.comment && <p className="mt-2 text-mute">Коментар: {o.comment}</p>}
            </div>
          </section>
        </div>

        <aside className="flex flex-col gap-4 lg:sticky lg:top-28 lg:self-start">
          <div className="border border-line p-4">
            <p className="text-mute">Оплата</p>
            <p className={o.paymentStatus === "failed" ? "text-clay" : ""}>{PAYMENT_LABELS[o.paymentStatus]}</p>
            {o.paymentProvider && <p className="mt-1 text-micro text-mute">Провайдер: {o.paymentProvider}</p>}
          </div>
          <OrderStatusForm id={o.id} status={o.status} />
          {o.stockRestored && <p className="text-micro text-mute">Залишки за цим замовленням повернуто на склад.</p>}
        </aside>
      </div>
    </div>
  );
}
