"use server";

import { revalidatePath } from "next/cache";
import { db } from "@/lib/db";
import { checkoutSchema, fieldErrors, type CheckoutInput } from "@/lib/validation";
import { placeOrder, StockError } from "@/lib/orders";
import { getPaymentProvider } from "@/lib/payments";
import { MockProvider } from "@/lib/payments/mock";
import { lp } from "@/i18n/config";

type PaymentHandle = { flow: "embedded" | "redirect"; paymentId: string; callbackToken?: string; redirectUrl?: string };

export type CheckoutResult =
  | { ok: true; number: number; token: string; payment: PaymentHandle | null }
  | { ok: false; error: "validation" | "stock" | "generic"; fields?: Record<string, string> };

async function startPayment(order: { id: string; number: number; total: number; accessToken: string; locale: string }): Promise<PaymentHandle> {
  const provider = getPaymentProvider();
  const site = process.env.NEXT_PUBLIC_SITE_URL ?? "http://localhost:3000";
  const res = await provider.createPayment({
    orderId: order.id,
    orderNumber: order.number,
    amount: order.total,
    currency: "UAH",
    description: `MYTKIN SHOP — замовлення №${order.number}`,
    returnUrl: `${site}${lp(order.locale as "uk", `/order/${order.number}`)}?t=${order.accessToken}`,
  });
  await db.order.update({ where: { id: order.id }, data: { paymentId: res.paymentId, paymentProvider: provider.name, paymentStatus: "pending" } });
  return {
    flow: res.flow,
    paymentId: res.paymentId,
    redirectUrl: res.redirectUrl,
    callbackToken: provider.name === "mock" ? MockProvider.callbackToken(res.paymentId) : undefined,
  };
}

/**
 * Создаёт заказ. Данные карты сюда не передаются — только контакты, доставка и состав заказа.
 */
export async function createOrder(input: CheckoutInput): Promise<CheckoutResult> {
  const parsed = checkoutSchema.safeParse(input);
  if (!parsed.success) return { ok: false, error: "validation", fields: fieldErrors(parsed.error) };
  try {
    const order = await placeOrder(parsed.data);
    revalidatePath("/", "layout");
    const payment = order.paymentMethod === "card" ? await startPayment(order) : null;
    return { ok: true, number: order.number, token: order.accessToken, payment };
  } catch (e) {
    if (e instanceof StockError) return { ok: false, error: "stock" };
    console.error(e);
    return { ok: false, error: "generic" };
  }
}

/** Повторная попытка оплаты для уже созданного заказа. */
export async function retryPayment(number: number, token: string): Promise<PaymentHandle | null> {
  const order = await db.order.findUnique({ where: { number } });
  if (!order || order.accessToken !== token || order.paymentMethod !== "card" || order.paymentStatus === "paid" || order.status === "cancelled") return null;
  return startPayment(order);
}

/**
 * Ответ тестового «банка». У реального провайдера вместо этого будет webhook с проверкой подписи.
 */
export async function completeMockPayment(paymentId: string, callbackToken: string, outcome: "success" | "declined"): Promise<boolean> {
  if (getPaymentProvider().name !== "mock") return false;
  if (typeof paymentId !== "string" || callbackToken !== MockProvider.callbackToken(paymentId)) return false;
  const order = await db.order.findFirst({ where: { paymentId } });
  if (!order || order.paymentStatus === "paid") return false;
  await db.order.update({
    where: { id: order.id },
    data: outcome === "success" ? { paymentStatus: "paid", status: order.status === "new" ? "paid" : order.status } : { paymentStatus: "failed" },
  });
  revalidatePath("/admin", "layout");
  return true;
}
