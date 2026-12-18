import { db } from "@/lib/db";
import { HomeEditor } from "@/components/admin/HomeEditor";

export const metadata = { title: "Головна сторінка" };
export const dynamic = "force-dynamic";

export default async function HomeAdminPage() {
  const [content, blocks, featured, products] = await Promise.all([
    db.homeContent.findUnique({ where: { id: 1 } }),
    db.editorialBlock.findMany({ orderBy: { position: "asc" } }),
    db.featuredProduct.findMany({ orderBy: { position: "asc" } }),
    db.product.findMany({ orderBy: { position: "asc" }, select: { id: true, nameUk: true, isVisible: true, category: { select: { nameUk: true } } } }),
  ]);
  const s = (x: string | null | undefined) => x ?? "";
  return (
    <div className="max-w-5xl">
      <h1 className="mb-6 text-lead">Головна сторінка</h1>
      <HomeEditor
        initial={{
          heroTitleUk: s(content?.heroTitleUk),
          heroTitleRu: s(content?.heroTitleRu),
          heroTitleEn: s(content?.heroTitleEn),
          heroCaptionUk: s(content?.heroCaptionUk),
          heroCaptionRu: s(content?.heroCaptionRu),
          heroCaptionEn: s(content?.heroCaptionEn),
          featured: featured.map((f) => f.productId),
          blocks: blocks.map((b) => ({
            id: b.id,
            eyebrowUk: b.eyebrowUk,
            eyebrowRu: s(b.eyebrowRu),
            eyebrowEn: s(b.eyebrowEn),
            titleUk: b.titleUk,
            titleRu: s(b.titleRu),
            titleEn: s(b.titleEn),
            textUk: b.textUk,
            textRu: s(b.textRu),
            textEn: s(b.textEn),
            linkHref: s(b.linkHref),
          })),
        }}
        heroImage={content?.heroImageKey ?? null}
        blockImages={Object.fromEntries(blocks.map((b) => [b.id, b.imageKey]))}
        products={products.map((p) => ({ id: p.id, name: p.nameUk, category: p.category.nameUk, visible: p.isVisible }))}
      />
    </div>
  );
}
