import Link from "next/link";
import { db } from "@/lib/db";
import { formatDate, formatPrice } from "@/lib/format";
import { ORDER_STATUSES } from "@/lib/validation";
import { PAYMENT_LABELS, STATUS_LABELS } from "@/components/admin/order-labels";

export const metadata = { title: "Замовлення" };
export const dynamic = "force-dynamic";

export default async function OrdersPage({ searchParams }: { searchParams: Promise<{ status?: string }> }) {
  const { status } = await searchParams;
  const filter = ORDER_STATUSES.includes(status as never) ? status : undefined;
  const [orders, counts] = await Promise.all([
    db.order.findMany({ where: filter ? { status: filter } : undefined, orderBy: { createdAt: "desc" }, include: { _count: { select: { items: true } } }, take: 200 }),
    db.order.groupBy({ by: ["status"], _count: true }),
  ]);
  const count = (s?: string) => (s ? (counts.find((c) => c.status === s)?._count ?? 0) : counts.reduce((n, c) => n + c._count, 0));

  return (
    <div>
      <h1 className="text-lead">Замовлення</h1>
      <nav className="mt-5 overflow-x-auto border-y border-line" aria-label="Фільтр за статусом">
        <ul className="flex min-w-max gap-5 py-3">
          {[undefined, ...ORDER_STATUSES].map((s) => (
            <li key={s ?? "all"}>
              <Link href={s ? `/admin/orders?status=${s}` : "/admin/orders"} aria-current={filter === s ? "page" : undefined} className={filter === s ? "underline underline-offset-4" : "text-mute hover:text-ink"}>
                {s ? STATUS_LABELS[s] : "Усі"} <span className="tabular-nums">({count(s)})</span>
              </Link>
            </li>
          ))}
        </ul>
      </nav>

      {orders.length === 0 ? (
        <p className="py-10 text-mute">Замовлень немає.</p>
      ) : (
        <table className="mt-2 w-full border-collapse">
          <thead className="hidden lg:table-header-group">
            <tr className="border-b border-ink text-left text-mute">
              <th scope="col" className="py-3 font-normal">№</th>
              <th scope="col" className="py-3 font-normal">Дата</th>
              <th scope="col" className="py-3 font-normal">Клієнт</th>
              <th scope="col" className="py-3 font-normal">Оплата</th>
              <th scope="col" className="py-3 font-normal">Статус</th>
              <th scope="col" className="py-3 text-right font-normal">Сума</th>
            </tr>
          </thead>
          <tbody>
            {orders.map((o) => (
              <tr key={o.id} className="grid grid-cols-2 gap-1 border-b border-line py-3 lg:table-row lg:py-0">
                <td className="lg:py-3">
                  <Link href={`/admin/orders/${o.id}`} className="underline underline-offset-4">
                    №{o.number}
                  </Link>
                </td>
                <td className="text-right text-mute tabular-nums lg:py-3 lg:text-left">{formatDate(o.createdAt)}</td>
                <td className="col-span-2 lg:py-3">
                  {o.firstName} {o.lastName}
                  <span className="block text-micro text-mute">
                    {o.phone} · {o._count.items} поз.
                  </span>
                </td>
                <td className={`lg:py-3 ${o.paymentStatus === "failed" ? "text-clay" : ""}`}>{PAYMENT_LABELS[o.paymentStatus]}</td>
                <td className="text-right lg:py-3 lg:text-left">{STATUS_LABELS[o.status]}</td>
                <td className="col-span-2 text-right tabular-nums lg:py-3">{formatPrice(o.total)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
