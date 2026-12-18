import Link from "next/link";
import { db } from "@/lib/db";
import { ProductForm } from "@/components/admin/ProductForm";
import { toFormValue } from "@/components/admin/product-value";

export const metadata = { title: "Новий товар" };
export const dynamic = "force-dynamic";

export default async function NewProductPage() {
  const categories = await db.category.findMany({ orderBy: { position: "asc" } });
  const last = await db.product.findFirst({ orderBy: { position: "desc" } });
  return (
    <div>
      <Link href="/admin/products" className="text-mute underline-offset-4 hover:underline">
        ← Товари
      </Link>
      <h1 className="mb-6 mt-2 text-lead">Новий товар</h1>
      <p className="mb-6 text-mute">Фото можна додати одразу після створення товару.</p>
      <ProductForm id={null} initial={toFormValue(null, { categoryId: categories[0]?.id ?? "", position: String((last?.position ?? -1) + 1) })} categories={categories.map((c) => ({ id: c.id, name: c.nameUk }))} />
    </div>
  );
}
