import Link from "next/link";
import { notFound } from "next/navigation";
import { db } from "@/lib/db";
import { ProductForm } from "@/components/admin/ProductForm";
import { ImageManager } from "@/components/admin/ImageManager";
import { toFormValue } from "@/components/admin/product-value";

export const metadata = { title: "Товар" };
export const dynamic = "force-dynamic";

export default async function EditProductPage({ params, searchParams }: { params: Promise<{ id: string }>; searchParams: Promise<{ created?: string }> }) {
  const { id } = await params;
  const { created } = await searchParams;
  const [p, categories] = await Promise.all([
    db.product.findUnique({ where: { id }, include: { colors: true, variants: true, images: { orderBy: { position: "asc" } } } }),
    db.category.findMany({ orderBy: { position: "asc" } }),
  ]);
  if (!p) notFound();
  return (
    <div>
      <Link href="/admin/products" className="text-mute underline-offset-4 hover:underline">
        ← Товари
      </Link>
      <div className="mb-6 mt-2 flex flex-wrap items-baseline justify-between gap-3">
        <h1 className="text-lead">{p.nameUk}</h1>
        <a href={`/product/${p.slug}`} target="_blank" rel="noreferrer" className="underline underline-offset-4">
          Відкрити на сайті
        </a>
      </div>
      {created && (
        <p className="mb-6 border border-line px-3 py-2" role="status">
          Товар створено. Тепер можна додати фото.
        </p>
      )}
      <div className="mb-8">
        <ImageManager productId={p.id} images={p.images.map((i) => ({ id: i.id, key: i.key, isPrimary: i.isPrimary, isHover: i.isHover }))} />
      </div>
      <ProductForm id={p.id} initial={toFormValue(p)} categories={categories.map((c) => ({ id: c.id, name: c.nameUk }))} />
    </div>
  );
}
