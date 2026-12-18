"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { lp, stripLocale } from "@/i18n/config";
import { cartCount, useCart, useUi } from "@/lib/cart-store";
import { useDict, useLocale } from "./LocaleProvider";
import { Drawer, DrawerHeader } from "./Drawer";
import { LanguageLinks } from "./LanguageSwitch";

type Cat = { slug: string; name: string };

function useHydrated() {
  return useSyncExternalStore(
    () => () => {},
    () => true,
    () => false,
  );
}

export function Header({ categories }: { categories: Cat[] }) {
  const t = useDict();
  const locale = useLocale();
  const pathname = usePathname();
  const router = useRouter();
  const path = stripLocale(pathname);
  const items = useCart((s) => s.items);
  const hydrated = useHydrated();
  const count = hydrated ? cartCount(items) : 0;
  const setCartOpen = useUi((s) => s.setCartOpen);

  const [hidden, setHidden] = useState(false);
  const [atTop, setAtTop] = useState(true);
  const [menuOpen, setMenuOpen] = useState(false);
  const [searchOpen, setSearchOpen] = useState(false);
  const [q, setQ] = useState("");

  // прячем при скролле вниз, показываем при скролле вверх
  useEffect(() => {
    let last = window.scrollY;
    let ticking = false;
    const onScroll = () => {
      if (ticking) return;
      ticking = true;
      requestAnimationFrame(() => {
        const y = window.scrollY;
        setAtTop(y < 8);
        if (Math.abs(y - last) > 6) {
          setHidden(y > last && y > 120);
          last = y;
        }
        ticking = false;
      });
    };
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  // после первой клиентской навигации включаем fade между страницами
  const firstPath = useRef(pathname);
  useEffect(() => {
    if (pathname !== firstPath.current) document.documentElement.setAttribute("data-navigated", "");
    setMenuOpen(false);
    setSearchOpen(false);
    setHidden(false);
  }, [pathname]);

  const nav = [
    { href: "/catalog", label: t.nav.catalog },
    { href: "/catalog?sort=new", label: t.nav.newIn },
    { href: "/about", label: t.nav.about },
  ];

  const submitSearch = (e: React.FormEvent) => {
    e.preventDefault();
    const v = q.trim();
    setSearchOpen(false);
    router.push(lp(locale, v ? `/catalog?q=${encodeURIComponent(v)}` : "/catalog"));
  };

  return (
    <>
      <a href="#main" className="caps sr-only z-[60] bg-ink px-4 py-3 text-paper focus:not-sr-only focus:fixed focus:left-4 focus:top-4">
        {t.nav.skip}
      </a>
      <header
        className={`fixed inset-x-0 top-0 z-40 transition-[transform,background-color,border-color] duration-500 ease-out ${
          hidden && !menuOpen ? "-translate-y-full" : "translate-y-0"
        } ${atTop ? "border-b border-transparent bg-paper/0" : "border-b border-line bg-paper"}`}
      >
        <div className="px-page grid-12 h-header items-center">
          <nav className="col-span-4 hidden items-center gap-8 lg:flex" aria-label={t.nav.menu}>
            {nav.map((n) => (
              <Link
                key={n.href}
                href={lp(locale, n.href)}
                className="caps link-line"
                aria-current={path === n.href.split("?")[0] && !n.href.includes("?") ? "page" : undefined}
              >
                {n.label}
              </Link>
            ))}
          </nav>
          <button type="button" className="caps col-span-3 justify-self-start lg:hidden" onClick={() => setMenuOpen(true)} aria-expanded={menuOpen}>
            {t.nav.menu}
          </button>

          <Link
            href={lp(locale, "/")}
            className="col-span-6 justify-self-center text-[0.8125rem] font-medium tracking-[0.32em] lg:col-span-4 lg:text-[0.875rem]"
            aria-label={`MYTKIN SHOP — ${t.nav.home}`}
          >
            MYTKIN<span className="hidden sm:inline">&nbsp;SHOP</span>
          </Link>

          <div className="col-span-3 flex items-center justify-end gap-5 sm:gap-8 lg:col-span-4">
            <button type="button" className="caps link-line hidden sm:inline" onClick={() => setSearchOpen(true)} aria-expanded={searchOpen}>
              {t.nav.search}
            </button>
            <button type="button" className="caps link-line tabular-nums" onClick={() => setCartOpen(true)} aria-label={`${t.nav.cart}: ${count}`}>
              {t.nav.cart}&nbsp;({count})
            </button>
          </div>
        </div>
      </header>

      <Drawer open={searchOpen} onClose={() => setSearchOpen(false)} side="top" label={t.nav.search}>
        <form onSubmit={submitSearch} className="px-page grid-12 items-end gap-y-6 pb-10 pt-6" role="search">
          <div className="col-span-12 flex justify-between">
            <span className="caps">{t.nav.search}</span>
            <button type="button" className="caps link-line" onClick={() => setSearchOpen(false)}>
              {t.nav.close}
            </button>
          </div>
          <label className="col-span-12 lg:col-span-8">
            <span className="sr-only">{t.nav.search}</span>
            <input
              type="search"
              value={q}
              onChange={(e) => setQ(e.target.value)}
              className="display w-full border-b border-ink bg-transparent pb-3 text-h3 outline-none focus-visible:border-clay"
              placeholder={t.nav.search}
              autoComplete="off"
            />
          </label>
          <button type="submit" className="caps col-span-12 h-12 border border-ink px-8 transition-colors duration-300 hover:bg-ink hover:text-paper lg:col-span-2 lg:col-start-11">
            {t.catalog.apply}
          </button>
        </form>
      </Drawer>

      <Drawer open={menuOpen} onClose={() => setMenuOpen(false)} side="left" label={t.nav.menu}>
        <DrawerHeader title={t.nav.menu} onClose={() => setMenuOpen(false)} closeLabel={t.nav.close} />
        <nav className="flex flex-1 flex-col gap-10 px-5 py-8 sm:px-8" aria-label={t.nav.menu}>
          <ul className="flex flex-col gap-3">
            {nav.map((n) => (
              <li key={n.href}>
                <Link href={lp(locale, n.href)} className="display text-h3">
                  {n.label}
                </Link>
              </li>
            ))}
          </ul>
          <div>
            <p className="caps mb-4 text-mute">{t.home.categories}</p>
            <ul className="flex flex-col gap-2">
              {categories.map((c) => (
                <li key={c.slug}>
                  <Link href={lp(locale, `/catalog?category=${c.slug}`)} className="link-line">
                    {c.name}
                  </Link>
                </li>
              ))}
            </ul>
          </div>
          <form onSubmit={submitSearch} role="search" className="border-b border-ink">
            <label className="flex items-center gap-3">
              <span className="caps shrink-0">{t.nav.search}</span>
              <input type="search" value={q} onChange={(e) => setQ(e.target.value)} className="w-full bg-transparent py-3 outline-none" />
            </label>
          </form>
          <div className="mt-auto">
            <p className="caps mb-3 text-mute">{t.footer.language}</p>
            <LanguageLinks />
          </div>
        </nav>
      </Drawer>
    </>
  );
}
