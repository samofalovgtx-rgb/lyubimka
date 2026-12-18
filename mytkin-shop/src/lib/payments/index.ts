import "server-only";
import { MockProvider } from "./mock";
import type { PaymentProvider } from "./types";

let provider: PaymentProvider | null = null;

/** Подключение реального провайдера: добавьте класс, реализующий PaymentProvider, и выберите его по PAYMENT_PROVIDER. */
export function getPaymentProvider(): PaymentProvider {
  if (provider) return provider;
  switch (process.env.PAYMENT_PROVIDER ?? "mock") {
    case "mock":
    default:
      provider = new MockProvider();
  }
  return provider;
}

export type * from "./types";
