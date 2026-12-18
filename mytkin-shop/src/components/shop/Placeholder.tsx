/**
 * Плейсхолдер вместо фото: приглушённый блок с лёгким оттенком цвета товара и подписью капсом.
 * Подпись — декоративная, но не дублирует alt, поэтому не скрываем её от скринридеров только если нужно.
 */
export function toneColor(hex: string, amount = 0.09): string {
  return `color-mix(in oklab, var(--color-stone) ${Math.round((1 - amount) * 100)}%, ${hex})`;
}

export function Placeholder({
  label,
  tone,
  className = "",
  ratio = "aspect-[3/4]",
  hidden = false,
}: {
  label?: string;
  tone?: string;
  className?: string;
  ratio?: string;
  hidden?: boolean;
}) {
  return (
    <div
      className={`relative flex items-end overflow-hidden ${ratio} ${className}`}
      style={{ backgroundColor: tone ? toneColor(tone) : "var(--color-stone)" }}
      aria-hidden={hidden || undefined}
    >
      {label && <span className="caps p-4 text-ink/75 sm:p-5">{label}</span>}
    </div>
  );
}
