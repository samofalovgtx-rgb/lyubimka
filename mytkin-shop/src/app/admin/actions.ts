"use server";

import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { db } from "@/lib/db";
import {
  categorySchema,
  fieldErrors,
  homeSchema,
  loginSchema,
  orderStatusSchema,
  priceSchema,
  productSchema,
  type ProductInput,
} from "@/lib/validation";
import { checkCredentials, clientIp, createSession, destroySession, recordAttempt, remainingAttempts, requireAdmin, WINDOW_MINUTES } from "@/lib/auth";
import { deleteStoredImage } from "@/lib/images";
import { restoreStock } from "@/lib/orders";
import { slugify } from "@/lib/slug";

export type ActionResult = { ok: true; message?: string; id?: string } | { ok: false; error: string; fields?: Record<string, string> };

/** Изменения сразу видны на сайте: сбрасываем кеш всех страниц магазина и админки. */
function refresh() {
  revalidatePath("/", "layout");
}

const fail = (error: string, fields?: Record<string, string>): ActionResult => ({ ok: false, error, fields });

// ── Вход ──────────────────────────────────────────────────

export async function login(_: unknown, formData: FormData): Promise<{ error?: string; fields?: Record<string, string> }> {
  const parsed = loginSchema.safeParse({ login: formData.get("login"), password: formData.get("password") });
  if (!parsed.success) return { fields: fieldErrors(parsed.error) };
  const ip = await clientIp();
  if ((await remainingAttempts(ip)) <= 0) return { error: `Забагато спроб. Спробуйте через ${WINDOW_MINUTES} хвилин.` };
  const ok = await checkCredentials(parsed.data.login, parsed.data.password);
  await recordAttempt(ip, ok);
  if (!ok) {
    const left = await remainingAttempts(ip);
    return { error: left > 0 ? `Невірний логін або пароль. Залишилось спроб: ${left}.` : `Забагато спроб. Спробуйте через ${WINDOW_MINUTES} хвилин.` };
  }
  await createSession(parsed.data.login);
  redirect("/admin/products");
}

export async function logout() {
  await destroySession();
  redirect("/admin/login");
}

// ── Товары ────────────────────────────────────────────────

async function uniqueSlug(base: string, exceptId?: string) {
  let slug = base || "product";
  let i = 2;
  while (await db.product.findFirst({ where: { slug, NOT: exceptId ? { id: exceptId } : undefined }, select: { id: true } })) {
    slug = `${base}-${i++}`;
  }
  return slug;
}

export async function saveProduct(id: string | null, input: ProductInput): Promise<ActionResult> {
  await requireAdmin();
  const parsed = productSchema.safeParse(input);
  if (!parsed.success) return fail("Перевірте поля форми", fieldErrors(parsed.error));
  const d = parsed.data;

  const clash = await db.product.findFirst({ where: { slug: d.slug, NOT: id ? { id } : undefined }, select: { id: true } });
  if (clash) return fail("Такий slug уже зайнятий", { slug: "Такий slug уже зайнятий" });
  if (!(await db.category.findUnique({ where: { id: d.categoryId } }))) return fail("Категорію не знайдено", { categoryId: "Категорію не знайдено" });

  const base = {
    slug: d.slug,
    categoryId: d.categoryId,
    price: d.price,
    compareAtPrice: d.compareAtPrice,
    nameUk: d.nameUk,
    nameRu: d.nameRu,
    nameEn: d.nameEn,
    descriptionUk: d.descriptionUk,
    descriptionRu: d.descriptionRu,
    descriptionEn: d.descriptionEn,
    compositionUk: d.compositionUk,
    compositionRu: d.compositionRu,
    compositionEn: d.compositionEn,
    careUk: d.careUk,
    careRu: d.careRu,
    careEn: d.careEn,
    isNew: d.isNew,
    isVisible: d.isVisible,
    position: d.position,
  };

  const saved = await db.$transaction(async (tx) => {
    const product = id ? await tx.product.update({ where: { id }, data: base }) : await tx.product.create({ data: base });

    // Цвета: обновляем существующие (id сохраняется — на него ссылаются корзины), лишние удаляем
    const keep = d.colors.map((c) => c.id).filter(Boolean) as string[];
    await tx.productColor.deleteMany({ where: { productId: product.id, id: { notIn: keep } } });
    for (const [i, c] of d.colors.entries()) {
      const data = { nameUk: c.nameUk, nameRu: c.nameRu, nameEn: c.nameEn, hex: c.hex.toUpperCase(), position: i };
      if (c.id && keep.includes(c.id)) await tx.productColor.updateMany({ where: { id: c.id, productId: product.id }, data });
      else await tx.productColor.create({ data: { ...data, productId: product.id } });
    }

    // Размеры: upsert по (productId, size)
    const sizes = d.variants.map((v) => v.size.toUpperCase());
    await tx.productVariant.deleteMany({ where: { productId: product.id, size: { notIn: sizes } } });
    for (const [i, v] of d.variants.entries()) {
      const size = v.size.toUpperCase();
      await tx.productVariant.upsert({
        where: { productId_size: { productId: product.id, size } },
        create: { productId: product.id, size, stock: v.stock, position: i },
        update: { stock: v.stock, position: i },
      });
    }
    return product;
  });

  refresh();
  return { ok: true, id: saved.id, message: "Збережено" };
}

export async function updatePrice(id: string, price: string | number): Promise<ActionResult> {
  await requireAdmin();
  const parsed = priceSchema.safeParse({ id, price });
  if (!parsed.success) return fail(parsed.error.issues[0]?.message ?? "Невірна ціна");
  const p = await db.product.findUnique({ where: { id }, select: { compareAtPrice: true } });
  if (!p) return fail("Товар не знайдено");
  if (p.compareAtPrice != null && p.compareAtPrice <= parsed.data.price) return fail("Ціна має бути меншою за стару ціну");
  await db.product.update({ where: { id }, data: { price: parsed.data.price } });
  refresh();
  return { ok: true, message: "Збережено" };
}

export async function setVisibility(id: string, isVisible: boolean): Promise<ActionResult> {
  await requireAdmin();
  await db.product.update({ where: { id }, data: { isVisible: Boolean(isVisible) } });
  refresh();
  return { ok: true, message: isVisible ? "Показано на сайті" : "Приховано" };
}

export async function duplicateProduct(id: string): Promise<ActionResult> {
  await requireAdmin();
  const p = await db.product.findUnique({ where: { id } });
  if (!p) return fail("Товар не знайдено");
  const [colors, variants] = await Promise.all([
    db.productColor.findMany({ where: { productId: id } }),
    db.productVariant.findMany({ where: { productId: id } }),
  ]);
  const { id: _id, createdAt: _c, updatedAt: _u, ...fields } = p;
  void [_id, _c, _u];
  const copy = await db.product.create({
    data: {
      ...fields,
      slug: await uniqueSlug(`${p.slug}-copy`),
      nameUk: `${p.nameUk} (копія)`,
      isVisible: false,
      position: p.position + 1,
      colors: { create: colors.map((c) => ({ nameUk: c.nameUk, nameRu: c.nameRu, nameEn: c.nameEn, hex: c.hex, position: c.position })) },
      variants: { create: variants.map((v) => ({ size: v.size, stock: v.stock, position: v.position })) },
    },
  });
  refresh();
  return { ok: true, id: copy.id, message: "Копію створено. Вона прихована, поки ви її не покажете." };
}

export async function deleteProduct(id: string): Promise<ActionResult> {
  await requireAdmin();
  const p = await db.product.findUnique({ where: { id }, include: { images: true } });
  if (!p) return fail("Товар не знайдено");
  await db.product.delete({ where: { id } });
  await Promise.all(p.images.map((i) => deleteStoredImage(i.key)));
  refresh();
  return { ok: true, message: "Видалено" };
}

export async function suggestSlug(name: string, exceptId?: string): Promise<string> {
  await requireAdmin();
  return uniqueSlug(slugify(String(name)), exceptId);
}

// ── Фото товара ───────────────────────────────────────────

export async function reorderImages(productId: string, ids: string[]): Promise<ActionResult> {
  await requireAdmin();
  const imgs = await db.productImage.findMany({ where: { productId } });
  if (ids.length !== imgs.length || !ids.every((x) => imgs.some((i) => i.id === x))) return fail("Список фото застарів, оновіть сторінку");
  await db.$transaction(ids.map((id, i) => db.productImage.update({ where: { id }, data: { position: i } })));
  refresh();
  return { ok: true, message: "Порядок збережено" };
}

export async function setImageRole(productId: string, imageId: string, role: "primary" | "hover"): Promise<ActionResult> {
  await requireAdmin();
  const img = await db.productImage.findFirst({ where: { id: imageId, productId } });
  if (!img) return fail("Фото не знайдено");
  const field = role === "primary" ? "isPrimary" : "isHover";
  await db.$transaction([
    db.productImage.updateMany({ where: { productId }, data: { [field]: false } }),
    db.productImage.update({ where: { id: imageId }, data: role === "primary" ? { isPrimary: true, isHover: false } : { isHover: true, isPrimary: false } }),
  ]);
  refresh();
  return { ok: true, message: role === "primary" ? "Головне фото змінено" : "Фото при наведенні змінено" };
}

export async function deleteImage(productId: string, imageId: string): Promise<ActionResult> {
  await requireAdmin();
  const img = await db.productImage.findFirst({ where: { id: imageId, productId } });
  if (!img) return fail("Фото не знайдено");
  await db.productImage.delete({ where: { id: imageId } });
  await deleteStoredImage(img.key);
  refresh();
  return { ok: true, message: "Фото видалено" };
}

// ── Категории ─────────────────────────────────────────────

export async function saveCategory(id: string | null, input: unknown): Promise<ActionResult> {
  await requireAdmin();
  const parsed = categorySchema.safeParse(input);
  if (!parsed.success) return fail("Перевірте поля", fieldErrors(parsed.error));
  const clash = await db.category.findFirst({ where: { slug: parsed.data.slug, NOT: id ? { id } : undefined } });
  if (clash) return fail("Такий slug уже зайнятий", { slug: "Такий slug уже зайнятий" });
  if (id) await db.category.update({ where: { id }, data: parsed.data });
  else {
    const last = await db.category.findFirst({ orderBy: { position: "desc" } });
    await db.category.create({ data: { ...parsed.data, position: (last?.position ?? -1) + 1 } });
  }
  refresh();
  return { ok: true, message: "Збережено" };
}

export async function moveCategory(id: string, dir: -1 | 1): Promise<ActionResult> {
  await requireAdmin();
  const all = await db.category.findMany({ orderBy: { position: "asc" } });
  const i = all.findIndex((c) => c.id === id);
  const j = i + (dir === -1 ? -1 : 1);
  if (i < 0 || j < 0 || j >= all.length) return { ok: true };
  [all[i], all[j]] = [all[j], all[i]];
  await db.$transaction(all.map((c, k) => db.category.update({ where: { id: c.id }, data: { position: k } })));
  refresh();
  return { ok: true, message: "Порядок збережено" };
}

export async function deleteCategory(id: string): Promise<ActionResult> {
  await requireAdmin();
  const count = await db.product.count({ where: { categoryId: id } });
  if (count > 0) return fail(`У категорії ${count} товар(ів). Спочатку перенесіть або видаліть їх.`);
  await db.category.delete({ where: { id } });
  refresh();
  return { ok: true, message: "Категорію видалено" };
}

// ── Заказы ────────────────────────────────────────────────

export async function setOrderStatus(id: string, status: string): Promise<ActionResult> {
  await requireAdmin();
  const parsed = orderStatusSchema.safeParse({ id, status });
  if (!parsed.success) return fail("Невідомий статус");
  const order = await db.order.findUnique({ where: { id } });
  if (!order) return fail("Замовлення не знайдено");
  await db.order.update({ where: { id }, data: { status: parsed.data.status } });
  if (parsed.data.status === "cancelled") await restoreStock(id);
  refresh();
  return { ok: true, message: parsed.data.status === "cancelled" ? "Скасовано, залишки повернуто на склад" : "Статус змінено" };
}

// ── Главная ───────────────────────────────────────────────

export async function saveHome(input: unknown): Promise<ActionResult> {
  await requireAdmin();
  const parsed = homeSchema.safeParse(input);
  if (!parsed.success) return fail("Перевірте поля", fieldErrors(parsed.error));
  const { featured, blocks, ...hero } = parsed.data;
  await db.$transaction([
    db.homeContent.upsert({ where: { id: 1 }, create: { id: 1, ...hero }, update: hero }),
    db.featuredProduct.deleteMany(),
    ...featured.map((productId, i) => db.featuredProduct.create({ data: { productId, position: i } })),
    ...blocks.map(({ id, ...b }) => db.editorialBlock.update({ where: { id }, data: b })),
  ]);
  refresh();
  return { ok: true, message: "Збережено" };
}

export async function clearHomeImage(target: "hero" | "editorial", id?: string): Promise<ActionResult> {
  await requireAdmin();
  if (target === "hero") {
    const h = await db.homeContent.findUnique({ where: { id: 1 } });
    if (h?.heroImageKey) await deleteStoredImage(h.heroImageKey);
    await db.homeContent.update({ where: { id: 1 }, data: { heroImageKey: null, heroImageW: null, heroImageH: null } });
  } else if (id) {
    const b = await db.editorialBlock.findUnique({ where: { id } });
    if (b?.imageKey) await deleteStoredImage(b.imageKey);
    await db.editorialBlock.update({ where: { id }, data: { imageKey: null, imageW: null, imageH: null } });
  }
  refresh();
  return { ok: true, message: "Зображення прибрано" };
}
