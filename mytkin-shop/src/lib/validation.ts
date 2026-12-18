import { z } from "zod";

// Общие схемы: используются и в формах на клиенте, и в server actions.
// Сообщения — ключи словаря (см. i18n/dictionaries), чтобы показывать их на нужном языке.

const trimmed = (max: number) => z.string().trim().max(max);
const optText = (max: number) =>
  z
    .string()
    .trim()
    .max(max)
    .optional()
    .transform((v) => (v ? v : null));

export const phoneRegex = /^\+?380\d{9}$/;

export const checkoutSchema = z
  .object({
    firstName: trimmed(60).min(1, "required"),
    lastName: trimmed(60).min(1, "required"),
    phone: z
      .string()
      .transform((v) => v.replace(/[\s()-]/g, ""))
      .pipe(z.string().regex(phoneRegex, "phone")),
    email: z.string().trim().toLowerCase().email("email").max(120),
    deliveryMethod: z.enum(["np_branch", "np_courier"]),
    city: trimmed(80).min(2, "required"),
    branch: trimmed(120).optional(),
    address: trimmed(200).optional(),
    comment: trimmed(500).optional(),
    paymentMethod: z.enum(["card", "cod"]),
    locale: z.enum(["uk", "ru", "en"]),
    items: z
      .array(
        z.object({
          productId: z.string().min(1),
          colorId: z.string().min(1),
          size: z.string().min(1).max(20),
          quantity: z.number().int().min(1).max(10),
        }),
      )
      .min(1, "cartEmpty")
      .max(30),
  })
  .superRefine((v, ctx) => {
    if (v.deliveryMethod === "np_branch" && !v.branch) ctx.addIssue({ code: "custom", path: ["branch"], message: "required" });
    if (v.deliveryMethod === "np_courier" && !v.address) ctx.addIssue({ code: "custom", path: ["address"], message: "required" });
  });
export type CheckoutInput = z.input<typeof checkoutSchema>;

export const subscribeSchema = z.object({ email: z.string().trim().toLowerCase().email("email").max(120) });

// ── Админка ───────────────────────────────────────────────

export const loginSchema = z.object({
  login: z.string().trim().min(1, "Вкажіть логін").max(100),
  password: z.string().min(1, "Вкажіть пароль").max(200),
});

const slugRule = z
  .string()
  .trim()
  .min(1, "Вкажіть slug")
  .max(80)
  .regex(/^[a-z0-9]+(?:-[a-z0-9]+)*$/, "Лише латиниця в нижньому регістрі, цифри та дефіс");

const price = z.coerce.number({ message: "Вкажіть число" }).int("Ціна має бути цілим числом").min(1, "Ціна має бути більше 0").max(10_000_000);

export const priceSchema = z.object({ id: z.string().min(1), price });

export const productSchema = z
  .object({
    nameUk: trimmed(140).min(1, "Вкажіть назву українською"),
    nameRu: optText(140),
    nameEn: optText(140),
    slug: slugRule,
    categoryId: z.string().min(1, "Оберіть категорію"),
    price,
    compareAtPrice: z
      .union([z.literal(""), z.null(), z.undefined(), z.coerce.number().int("Ціле число").min(1)])
      .transform((v) => (v === "" || v == null ? null : v)),
    descriptionUk: trimmed(3000),
    descriptionRu: optText(3000),
    descriptionEn: optText(3000),
    compositionUk: trimmed(1000),
    compositionRu: optText(1000),
    compositionEn: optText(1000),
    careUk: trimmed(1000),
    careRu: optText(1000),
    careEn: optText(1000),
    isNew: z.boolean(),
    isVisible: z.boolean(),
    position: z.coerce.number().int().min(0).max(100000),
    colors: z
      .array(
        z.object({
          id: z.string().optional(),
          nameUk: trimmed(40).min(1, "Назва кольору"),
          nameRu: optText(40),
          nameEn: optText(40),
          hex: z.string().regex(/^#[0-9a-fA-F]{6}$/, "Формат #RRGGBB"),
        }),
      )
      .min(1, "Додайте хоча б один колір")
      .max(12),
    variants: z
      .array(
        z.object({
          size: trimmed(20).min(1, "Розмір"),
          stock: z.coerce.number({ message: "Число" }).int().min(0, "Не менше 0").max(100000),
        }),
      )
      .min(1, "Додайте хоча б один розмір")
      .max(20),
  })
  .superRefine((v, ctx) => {
    if (v.compareAtPrice != null && v.compareAtPrice <= v.price)
      ctx.addIssue({ code: "custom", path: ["compareAtPrice"], message: "Стара ціна має бути більшою за поточну" });
    const sizes = v.variants.map((x) => x.size.toUpperCase());
    sizes.forEach((s, i) => {
      if (sizes.indexOf(s) !== i) ctx.addIssue({ code: "custom", path: ["variants", i, "size"], message: "Розмір повторюється" });
    });
  });
export type ProductInput = z.input<typeof productSchema>;

export const categorySchema = z.object({
  nameUk: trimmed(60).min(1, "Вкажіть назву"),
  nameRu: optText(60),
  nameEn: optText(60),
  slug: slugRule,
});

export const orderStatusSchema = z.object({
  id: z.string().min(1),
  status: z.enum(["new", "paid", "shipped", "cancelled"]),
});

export const homeSchema = z.object({
  heroTitleUk: trimmed(120).min(1, "Вкажіть заголовок"),
  heroTitleRu: optText(120),
  heroTitleEn: optText(120),
  heroCaptionUk: trimmed(300),
  heroCaptionRu: optText(300),
  heroCaptionEn: optText(300),
  featured: z.array(z.string()).max(8, "Не більше 8 товарів"),
  blocks: z
    .array(
      z.object({
        id: z.string(),
        eyebrowUk: trimmed(60),
        eyebrowRu: optText(60),
        eyebrowEn: optText(60),
        titleUk: trimmed(120).min(1, "Вкажіть заголовок блоку"),
        titleRu: optText(120),
        titleEn: optText(120),
        textUk: trimmed(600).min(1, "Вкажіть текст блоку"),
        textRu: optText(600),
        textEn: optText(600),
        linkHref: z
          .string()
          .trim()
          .max(200)
          .regex(/^(\/[^\s]*)?$/, "Посилання має починатися з /")
          .optional()
          .transform((v) => (v ? v : null)),
      }),
    )
    .max(3),
});

/** Превращает ошибки Zod в { "path.to.field": "message" } */
export function fieldErrors(err: z.ZodError): Record<string, string> {
  const out: Record<string, string> = {};
  for (const i of err.issues) {
    const k = i.path.join(".");
    if (!out[k]) out[k] = i.message;
  }
  return out;
}

export const ORDER_STATUSES = ["new", "paid", "shipped", "cancelled"] as const;
export type OrderStatus = (typeof ORDER_STATUSES)[number];
