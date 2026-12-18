"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { setOrderStatus } from "@/app/admin/actions";
import { ORDER_STATUSES } from "@/lib/validation";
import { STATUS_LABELS } from "./order-labels";
import { Button, StatusText, inputCls, useAction } from "./ui";

export function OrderStatusForm({ id, status: initial }: { id: string; status: string }) {
  const router = useRouter();
  const [status, setStatus] = useState(initial);
  const { status: s, run } = useAction();
  return (
    <form
      className="flex flex-col gap-3 border border-line p-4"
      onSubmit={async (e) => {
        e.preventDefault();
        if (status === "cancelled" && initial !== "cancelled" && !window.confirm("Скасувати замовлення? Залишки повернуться на склад.")) return;
        const r = await run(() => setOrderStatus(id, status));
        if (r?.ok) router.refresh();
      }}
    >
      <label htmlFor="status" className="text-mute">
        Статус
      </label>
      <select id="status" className={inputCls} value={status} onChange={(e) => setStatus(e.target.value)}>
        {ORDER_STATUSES.map((x) => (
          <option key={x} value={x}>
            {STATUS_LABELS[x]}
          </option>
        ))}
      </select>
      <Button type="submit" variant="primary" disabled={status === initial || s.kind === "saving"}>
        Змінити статус
      </Button>
      <StatusText status={s} />
    </form>
  );
}
