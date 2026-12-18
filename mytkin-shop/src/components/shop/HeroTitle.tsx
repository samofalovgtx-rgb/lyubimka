/**
 * Заголовок hero: строки появляются по очереди из-под маски.
 * Анимация на CSS, чтобы заголовок не ждал загрузки JS (важно для LCP).
 */
export function HeroTitle({ text, className = "" }: { text: string; className?: string }) {
  const lines = text.split("\n").filter(Boolean);
  return (
    <h1 className={className} aria-label={lines.join(" ")}>
      {lines.map((line, i) => (
        <span key={i} className="block overflow-hidden pb-[0.08em]" aria-hidden>
          <span className="hero-line block" style={{ animationDelay: `${0.15 + i * 0.12}s` }}>
            {line}
          </span>
        </span>
      ))}
    </h1>
  );
}
