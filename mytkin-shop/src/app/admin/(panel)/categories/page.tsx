import { db } from "@/lib/db";
import { CategoriesEditor } from "@/components/admin/CategoriesEditor";

export const metadata = { title: "Категорії" };
export const dynamic = "force-dynamic";

export default async function CategoriesPage() {
  const cats = await db.category.findMany({ orderBy: { position: "asc" }, include: { _count: { select: { products: true } } } });
  return (
    <div className="max-w-4xl">
      <h1 className="mb-6 text-lead">Категорії</h1>
      <CategoriesEditor
        categories={cats.map((c) => ({ id: c.id, slug: c.slug, nameUk: c.nameUk, nameRu: c.nameRu ?? "", nameEn: c.nameEn ?? "", count: c._count.products }))}
      />
    </div>
  );
}
