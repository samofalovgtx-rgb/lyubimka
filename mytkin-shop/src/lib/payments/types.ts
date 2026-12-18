/**
 * Общий интерфейс платёжного провайдера.
 *
 * Сценарий реального провайдера (LiqPay, WayForPay, Stripe Checkout):
 *   createPayment() → redirectUrl на защищённую страницу провайдера →
 *   провайдер вызывает наш webhook → getStatus() / verifyWebhook() → заказ помечается оплаченным.
 *
 * MockProvider работает так же, но «страница провайдера» — это форма в самом магазине,
 * а решение об успехе принимается в браузере по тестовому номеру карты.
 * Данные карты никогда не попадают на сервер.
 */
export type PaymentStatus = "pending" | "paid" | "failed";

export interface CreatePaymentInput {
  orderId: string;
  orderNumber: number;
  amount: number; // в гривнах
  currency: "UAH";
  description: string;
  returnUrl: string;
}

export interface CreatePaymentResult {
  paymentId: string;
  status: PaymentStatus;
  /** "embedded" — форма в магазине (mock); "redirect" — перейти на redirectUrl провайдера */
  flow: "embedded" | "redirect";
  redirectUrl?: string;
}

export interface PaymentProvider {
  readonly name: string;
  createPayment(input: CreatePaymentInput): Promise<CreatePaymentResult>;
  getStatus(paymentId: string): Promise<PaymentStatus>;
}
