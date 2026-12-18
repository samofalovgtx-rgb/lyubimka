import { revalidatePath } from "next/cache";
import { NextResponse } from "next/server";
import { db } from "@/lib/db";
import { getAdmin } from "@/lib/auth";
import { ACCEPTED_TYPES, MAX_UPLOAD_BYTES, deleteStoredImage, processAndStore } from "@/lib/images";

/**
 * Загрузка изображений: товар, hero, редакционный блок.
 * multipart/form-data: file, target = product | hero | editorial, id
 */
export async function POST(req: Request) {
  if (!(await getAdmin())) return NextResponse.json({ error: "Unauthorized" }, { status: 401 });

  const form = await req.formData().catch(() => null);
  const file = form?.get("file");
  const target = String(form?.get("target") ?? "");
  const id = String(form?.get("id") ?? "");
  if (!(file instanceof File)) return NextResponse.json({ error: "Файл не передано" }, { status: 400 });
  if (!ACCEPTED_TYPES.includes(file.type)) return NextResponse.json({ error: `${file.name}: лише JPG, PNG або WebP` }, { status: 400 });
  if (file.size > MAX_UPLOAD_BYTES) return NextResponse.json({ error: `${file.name}: більше 10 МБ` }, { status: 400 });

  try {
    if (target === "product") {
      const product = await db.product.findUnique({ where: { id }, include: { images: true } });
      if (!product) return NextResponse.json({ error: "Товар не знайдено" }, { status: 404 });
      const img = await processAndStore(file, `products/${product.id}`);
      const position = product.images.reduce((m, i) => Math.max(m, i.position + 1), 0);
      const row = await db.productImage.create({
        data: { productId: product.id, ...img, position, isPrimary: product.images.length === 0 },
      });
      revalidatePath("/", "layout");
      return NextResponse.json({ image: row });
    }
    if (target === "hero") {
      const img = await processAndStore(file, "home");
      const prev = await db.homeContent.findUnique({ where: { id: 1 } });
      await db.homeContent.update({ where: { id: 1 }, data: { heroImageKey: img.key, heroImageW: img.width, heroImageH: img.height } });
      if (prev?.heroImageKey) await deleteStoredImage(prev.heroImageKey);
      revalidatePath("/", "layout");
      return NextResponse.json({ image: img });
    }
    if (target === "editorial") {
      const block = await db.editorialBlock.findUnique({ where: { id } });
      if (!block) return NextResponse.json({ error: "Блок не знайдено" }, { status: 404 });
      const img = await processAndStore(file, "home");
      await db.editorialBlock.update({ where: { id }, data: { imageKey: img.key, imageW: img.width, imageH: img.height } });
      if (block.imageKey) await deleteStoredImage(block.imageKey);
      revalidatePath("/", "layout");
      return NextResponse.json({ image: img });
    }
    return NextResponse.json({ error: "Невідома ціль" }, { status: 400 });
  } catch (e) {
    return NextResponse.json({ error: e instanceof Error ? e.message : "Не вдалося обробити файл" }, { status: 400 });
  }
}
