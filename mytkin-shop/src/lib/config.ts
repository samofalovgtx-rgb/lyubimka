/** Параметры магазина, которые не хранятся в БД. */
export const shop = {
  name: "MYTKIN SHOP",
  currency: "UAH",
  delivery: {
    np_branch: { cost: 90 },
    np_courier: { cost: 160 },
    freeFrom: 5000,
  },
  sizes: ["XS", "S", "M", "L", "XL", "ONE SIZE"],
} as const;

export type DeliveryMethod = keyof Omit<typeof shop.delivery, "freeFrom">;

export function deliveryCost(method: DeliveryMethod, subtotal: number): number {
  if (subtotal >= shop.delivery.freeFrom) return 0;
  return shop.delivery[method].cost;
}

/** Таблица размеров (мерки тела, см). */
export const sizeChart = [
  { size: "XS", bust: "80–84", waist: "62–66", hips: "88–92" },
  { size: "S", bust: "84–88", waist: "66–70", hips: "92–96" },
  { size: "M", bust: "88–92", waist: "70–74", hips: "96–100" },
  { size: "L", bust: "92–98", waist: "74–80", hips: "100–106" },
  { size: "XL", bust: "98–104", waist: "80–86", hips: "106–112" },
];
