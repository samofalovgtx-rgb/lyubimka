import Link from "next/link";
import { requireAdminPage } from "@/lib/auth";
import { logout } from "../actions";
import { AdminNav } from "@/components/admin/AdminNav";

export default async function PanelLayout({ children }: { children: React.ReactNode }) {
  await requireAdminPage();
  return (
    <div className="min-h-dvh">
      <header className="sticky top-0 z-30 border-b border-line bg-paper">
        <div className="flex h-12 items-center justify-between gap-4 px-4 lg:px-8">
          <Link href="/admin/products" className="caps tracking-[0.32em]">
            MYTKIN <span className="text-mute">/ адмінка</span>
          </Link>
          <div className="flex items-center gap-5">
            <a href="/" target="_blank" rel="noreferrer" className="underline-offset-4 hover:underline">
              Відкрити сайт
            </a>
            <form action={logout}>
              <button type="submit" className="underline-offset-4 hover:underline">
                Вийти
              </button>
            </form>
          </div>
        </div>
        <AdminNav />
      </header>
      <main className="px-4 py-6 lg:px-8 lg:py-8">{children}</main>
    </div>
  );
}
