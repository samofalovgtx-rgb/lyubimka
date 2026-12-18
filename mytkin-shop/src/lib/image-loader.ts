// Загрузчик для next/image: изображения уже сохранены в нескольких ширинах,
// выбираем ближайшую подходящую: {key}-{width}.webp
const WIDTHS = [480, 960, 1600];

export default function imageLoader({ src, width }: { src: string; width: number; quality?: number }) {
  if (src.endsWith(".webp") || src.endsWith(".svg") || src.endsWith(".png") || src.endsWith(".jpg")) return src;
  const w = WIDTHS.find((x) => x >= width) ?? WIDTHS[WIDTHS.length - 1];
  return `${src}-${w}.webp`;
}
