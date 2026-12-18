import "server-only";
import { randomBytes } from "node:crypto";
import type { Prisma } from "@prisma/client";
import { db } from "./db";
import { deliveryCost } from "./config";
import { pick } from "@/i18n/config";
import type { checkoutSchema } from "./validation";
import type { z } from "zod";

export class StockError extends Error {
  constructor() {
    super("STOCK");
  }
}

type Checkout = z.output<typeof checkoutSchema>;

/** Создаёт заказ: цены берутся из БД, остатки уменьшаются атомарно. */
export async function placeOrder(input: Checkout) {
  return db.$transaction(async (tx) => {
    const ids = [...new Set(input.items.map((i) => i.productId))];
    const products = await tx.product.findMany({
      where: { id: { in: ids }, isVisible: true },
      include: { colors: true, variants: true },
    });

    const lines: Prisma.OrderItemCreateWithoutOrderInput[] = [];
    let subtotal = 0;
    for (const item of input.items) {
      const p = products.find((x) => x.id === item.productId);
      const color = p?.colors.find((c) => c.id === item.colorId);
      const variant = p?.variants.find((v) => v.size === item.size);
      if (!p || !color || !variant) throw new StockError();

      const res = await tx.productVariant.updateMany({
        where: { id: variant.id, stock: { gte: item.quantity } },
        data: { stock: { decrement: item.quantity } },
      });
      if (res.count === 0) throw new StockError();

      subtotal += p.price * item.quantity;
      lines.push({
        productId: p.id,
        productName: pick(p, "name", input.locale),
        colorName: pick(color, "name", input.locale),
        size: item.size,
        price: p.price,
        quantity: item.quantity,
      });
    }

    const delivery = deliveryCost(input.deliveryMethod, subtotal);
    const last = await tx.order.findFirst({ orderBy: { number: "desc" }, select: { number: true } });
    const number = (last?.number ?? 1000) + 1;

    return tx.order.create({
      data: {
        number,
        status: "new",
        paymentMethod: input.paymentMethod,
        paymentStatus: input.paymentMethod === "cod" ? "cod" : "pending",
        firstName: input.firstName,
        lastName: input.lastName,
        phone: input.phone,
        email: input.email,
        deliveryMethod: input.deliveryMethod,
        city: input.city,
        branch: input.deliveryMethod === "np_branch" ? input.branch : null,
        address: input.deliveryMethod === "np_courier" ? input.address : null,
        comment: input.comment || null,
        subtotal,
        deliveryCost: delivery,
        total: subtotal + delivery,
        locale: input.locale,
        accessToken: randomBytes(16).toString("hex"),
        items: { create: lines },
      },
    });
  });
}

/** Возвращает остатки при отмене заказа (один раз). */
export async function restoreStock(orderId: string) {
  await db.$transaction(async (tx) => {
    const order = await tx.order.findUnique({ where: { id: orderId }, include: { items: true } });
    if (!order || order.stockRestored) return;
    for (const i of order.items) {
      if (!i.productId) continue;
      await tx.productVariant.updateMany({ where: { productId: i.productId, size: i.size }, data: { stock: { increment: i.quantity } } });
    }
    await tx.order.update({ where: { id: orderId }, data: { stockRestored: true } });
  });
}
