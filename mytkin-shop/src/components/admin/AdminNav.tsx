"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

const items = [
  { href: "/admin/products", label: "Товари" },
  { href: "/admin/categories", label: "Категорії" },
  { href: "/admin/orders", label: "Замовлення" },
  { href: "/admin/home", label: "Головна сторінка" },
];

export function AdminNav() {
  const path = usePathname();
  return (
    <nav className="overflow-x-auto border-t border-line px-4 lg:px-8" aria-label="Розділи">
      <ul className="flex min-w-max gap-6">
        {items.map((i) => {
          const active = path.startsWith(i.href);
          return (
            <li key={i.href}>
              <Link href={i.href} aria-current={active ? "page" : undefined} className={`block border-b py-2.5 ${active ? "border-ink" : "border-transparent text-mute hover:text-ink"}`}>
                {i.label}
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
