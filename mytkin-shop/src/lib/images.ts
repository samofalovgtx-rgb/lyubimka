import "server-only";
import sharp from "sharp";
import { randomUUID } from "node:crypto";
import { getStorage } from "./storage";
import { IMAGE_WIDTHS } from "./images-shared";

export const MAX_UPLOAD_BYTES = 10 * 1024 * 1024;
export const ACCEPTED_TYPES = ["image/jpeg", "image/png", "image/webp"];

export type StoredImage = { key: string; width: number; height: number };

/** Конвертирует файл в WebP нескольких ширин и сохраняет через lib/storage. */
export async function processAndStore(file: File, folder: string): Promise<StoredImage> {
  if (!ACCEPTED_TYPES.includes(file.type)) throw new Error("Формат не підтримується. Тільки JPG, PNG або WebP.");
  if (file.size > MAX_UPLOAD_BYTES) throw new Error("Файл більший за 10 МБ.");

  const input = Buffer.from(await file.arrayBuffer());
  const base = sharp(input, { failOn: "error" }).rotate();
  const meta = await base.metadata();
  if (!meta.width || !meta.height) throw new Error("Не вдалося прочитати зображення.");

  // ширина/высота с учётом EXIF-поворота
  const swap = (meta.orientation ?? 1) >= 5;
  const width = swap ? meta.height : meta.width;
  const height = swap ? meta.width : meta.height;

  const key = `${folder}/${randomUUID()}`;
  const storage = getStorage();
  await Promise.all(
    IMAGE_WIDTHS.map(async (w) => {
      const buf = await base.clone().resize({ width: w, withoutEnlargement: true }).webp({ quality: 80 }).toBuffer();
      await storage.put(`${key}-${w}.webp`, buf, "image/webp");
    }),
  );
  return { key, width, height };
}

export async function deleteStoredImage(key: string) {
  await getStorage().deleteMany(IMAGE_WIDTHS.map((w) => `${key}-${w}.webp`));
}
