import "server-only";
import { createHmac, randomUUID } from "node:crypto";
import { db } from "@/lib/db";
import type { CreatePaymentInput, CreatePaymentResult, PaymentProvider, PaymentStatus } from "./types";

/**
 * Тестовый провайдер. Хранит статус платежа в самом заказе (paymentId/paymentStatus).
 * Подпись callbackToken не даёт отметить чужой платёж: токен выдаётся только тому, кто создал платёж.
 */
export class MockProvider implements PaymentProvider {
  readonly name = "mock";

  async createPayment(input: CreatePaymentInput): Promise<CreatePaymentResult> {
    void input;
    return { paymentId: `mock_${randomUUID()}`, status: "pending", flow: "embedded" };
  }

  async getStatus(paymentId: string): Promise<PaymentStatus> {
    const order = await db.order.findFirst({ where: { paymentId }, select: { paymentStatus: true } });
    if (!order) return "failed";
    return order.paymentStatus === "paid" ? "paid" : order.paymentStatus === "failed" ? "failed" : "pending";
  }

  static callbackToken(paymentId: string): string {
    return createHmac("sha256", process.env.SESSION_SECRET ?? "").update(`mock:${paymentId}`).digest("hex");
  }
}
