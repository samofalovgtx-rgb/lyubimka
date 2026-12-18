/** Ширины, которые sharp генерирует при загрузке. Совпадают с images.deviceSizes в next.config. */
export const IMAGE_WIDTHS = [480, 960, 1600] as const;

/** Базовый URL изображения (без суффикса ширины) для next/image. */
export function imageSrc(key: string): string {
  const base = process.env.NEXT_PUBLIC_UPLOADS_BASE ?? "/uploads";
  return `${base}/${key}`;
}
