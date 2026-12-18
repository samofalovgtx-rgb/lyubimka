import type { Prisma } from "@prisma/client";
import type { ProductFormValue } from "./ProductForm";

type Full = Prisma.ProductGetPayload<{ include: { colors: true; variants: true } }>;

export function toFormValue(p: Full | null, defaults?: Partial<ProductFormValue>): ProductFormValue {
  if (!p)
    return {
      nameUk: "",
      nameRu: "",
      nameEn: "",
      slug: "",
      categoryId: "",
      price: "",
      compareAtPrice: "",
      descriptionUk: "",
      descriptionRu: "",
      descriptionEn: "",
      compositionUk: "",
      compositionRu: "",
      compositionEn: "",
      careUk: "",
      careRu: "",
      careEn: "",
      isNew: true,
      isVisible: true,
      position: "0",
      colors: [{ nameUk: "", nameRu: "", nameEn: "", hex: "#1B1B1A" }],
      variants: ["XS", "S", "M", "L", "XL"].map((size) => ({ size, stock: "0" })),
      ...defaults,
    };
  const s = (x: string | null) => x ?? "";
  return {
    nameUk: p.nameUk,
    nameRu: s(p.nameRu),
    nameEn: s(p.nameEn),
    slug: p.slug,
    categoryId: p.categoryId,
    price: String(p.price),
    compareAtPrice: p.compareAtPrice ? String(p.compareAtPrice) : "",
    descriptionUk: p.descriptionUk,
    descriptionRu: s(p.descriptionRu),
    descriptionEn: s(p.descriptionEn),
    compositionUk: p.compositionUk,
    compositionRu: s(p.compositionRu),
    compositionEn: s(p.compositionEn),
    careUk: p.careUk,
    careRu: s(p.careRu),
    careEn: s(p.careEn),
    isNew: p.isNew,
    isVisible: p.isVisible,
    position: String(p.position),
    colors: p.colors
      .sort((a, b) => a.position - b.position)
      .map((c) => ({ id: c.id, nameUk: c.nameUk, nameRu: s(c.nameRu), nameEn: s(c.nameEn), hex: c.hex })),
    variants: p.variants.sort((a, b) => a.position - b.position).map((v) => ({ size: v.size, stock: String(v.stock) })),
  };
}
