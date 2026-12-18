import Link from "next/link";
import { db } from "@/lib/db";
import { ProductsTable, type Row } from "@/components/admin/ProductsTable";
import { inputClsServer } from "@/components/admin/styles";

export const metadata = { title: "Товари" };
export const dynamic = "force-dynamic";

type SP = { q?: string; category?: string; stock?: string };

export default async function ProductsPage({ searchParams }: { searchParams: Promise<SP> }) {
  const sp = await searchParams;
  const [categories, products] = await Promise.all([
    db.category.findMany({ orderBy: { position: "asc" } }),
    db.product.findMany({
      include: { category: true, variants: true, images: { orderBy: { position: "asc" } } },
      orderBy: [{ position: "asc" }, { createdAt: "desc" }],
    }),
  ]);

  const q = sp.q?.trim().toLowerCase();
  const rows: Row[] = products
    .map((p) => {
      const stock = p.variants.reduce((n, v) => n + v.stock, 0);
      const primary = p.images.find((i) => i.isPrimary) ?? p.images[0];
      return {
        id: p.id,
        slug: p.slug,
        name: p.nameUk,
        category: p.category.nameUk,
        categoryId: p.categoryId,
        price: p.price,
        compareAtPrice: p.compareAtPrice,
        stock,
        sizes: p.variants.map((v) => `${v.size}: ${v.stock}`).join(", "),
        isVisible: p.isVisible,
        isNew: p.isNew,
        image: primary?.key ?? null,
        photos: p.images.length,
      };
    })
    .filter((r) => {
      if (q && !`${r.name} ${r.slug}`.toLowerCase().includes(q)) return false;
      if (sp.category && r.categoryId !== sp.category) return false;
      if (sp.stock === "in" && r.stock <= 0) return false;
      if (sp.stock === "out" && r.stock > 0) return false;
      if (sp.stock === "low" && (r.stock <= 0 || r.stock > 5)) return false;
      return true;
    });

  return (
    <div>
      <div className="flex flex-wrap items-center justify-between gap-4">
        <h1 className="text-lead">
          Товари <span className="text-mute tabular-nums">{rows.length}</span>
        </h1>
        <Link href="/admin/products/new" className="inline-flex h-10 items-center bg-ink px-4 text-paper">
          Новий товар
        </Link>
      </div>

      <form className="mt-5 grid grid-cols-1 gap-3 border-y border-line py-4 sm:grid-cols-[1fr_auto_auto_auto]" role="search">
        <label>
          <span className="sr-only">Пошук</span>
          <input name="q" defaultValue={sp.q} placeholder="Пошук за назвою або slug" className={inputClsServer} />
        </label>
        <label>
          <span className="sr-only">Категорія</span>
          <select name="category" defaultValue={sp.category ?? ""} className={inputClsServer}>
            <option value="">Усі категорії</option>
            {categories.map((c) => (
              <option key={c.id} value={c.id}>
                {c.nameUk}
              </option>
            ))}
          </select>
        </label>
        <label>
          <span className="sr-only">Наявність</span>
          <select name="stock" defaultValue={sp.stock ?? ""} className={inputClsServer}>
            <option value="">Будь-яка наявність</option>
            <option value="in">В наявності</option>
            <option value="low">Мало (1–5)</option>
            <option value="out">Немає</option>
          </select>
        </label>
        <button type="submit" className="h-10 border border-ink px-4">
          Застосувати
        </button>
      </form>

      <ProductsTable rows={rows} />
    </div>
  );
}
