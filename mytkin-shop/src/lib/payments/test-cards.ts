// Клиентская часть макета оплаты: проверка карты и эмуляция авторизации.
// Работает только в браузере, номер карты никуда не передаётся.

export const TEST_CARDS = {
  success: "4242424242424242",
  declined: "4000000000000002",
} as const;

export function digits(v: string): string {
  return v.replace(/\D/g, "");
}

export function luhn(num: string): boolean {
  const d = digits(num);
  if (d.length < 13 || d.length > 19) return false;
  let sum = 0;
  let dbl = false;
  for (let i = d.length - 1; i >= 0; i--) {
    let n = d.charCodeAt(i) - 48;
    if (dbl) {
      n *= 2;
      if (n > 9) n -= 9;
    }
    sum += n;
    dbl = !dbl;
  }
  return sum % 10 === 0;
}

export function cardBrand(num: string): "Visa" | "Mastercard" | null {
  const d = digits(num);
  if (/^4/.test(d)) return "Visa";
  if (/^(5[1-5]|2(2[2-9]|[3-6]\d|7[01]|720))/.test(d)) return "Mastercard";
  return null;
}

export function formatCardNumber(v: string): string {
  return digits(v).slice(0, 16).replace(/(\d{4})(?=\d)/g, "$1 ");
}

export function formatExpiry(v: string): string {
  const d = digits(v).slice(0, 4);
  return d.length > 2 ? `${d.slice(0, 2)} / ${d.slice(2)}` : d;
}

export function expiryValid(v: string, now = new Date()): "ok" | "format" | "past" {
  const d = digits(v);
  if (d.length !== 4) return "format";
  const m = Number(d.slice(0, 2));
  const y = 2000 + Number(d.slice(2));
  if (m < 1 || m > 12) return "format";
  const end = new Date(y, m, 1);
  return end > now ? "ok" : "past";
}

/** Эмуляция ответа банка: 1–2 секунды, затем результат по номеру карты. */
export async function mockAuthorize(cardNumber: string): Promise<"success" | "declined" | "unsupported"> {
  await new Promise((r) => setTimeout(r, 1200 + Math.random() * 600));
  const d = digits(cardNumber);
  if (d === TEST_CARDS.success) return "success";
  if (d === TEST_CARDS.declined) return "declined";
  return "unsupported";
}
