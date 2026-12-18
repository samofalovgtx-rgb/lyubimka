"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { deleteCategory, moveCategory, saveCategory } from "@/app/admin/actions";
import { categorySchema, fieldErrors } from "@/lib/validation";
import { slugify } from "@/lib/slug";
import { Button, StatusText, inputCls, useAction } from "./ui";

type Cat = { id: string; slug: string; nameUk: string; nameRu: string; nameEn: string; count: number };

function Row({ cat, index, total }: { cat: Cat | null; index: number; total: number }) {
  const router = useRouter();
  const [v, setV] = useState({ nameUk: cat?.nameUk ?? "", nameRu: cat?.nameRu ?? "", nameEn: cat?.nameEn ?? "", slug: cat?.slug ?? "" });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [confirm, setConfirm] = useState(false);
  const { status, setStatus, run } = useAction();

  const save = async () => {
    const parsed = categorySchema.safeParse(v);
    if (!parsed.success) {
      setErrors(fieldErrors(parsed.error));
      setStatus({ kind: "error", text: "Перевірте поля" });
      return;
    }
    setErrors({});
    const r = await run(() => saveCategory(cat?.id ?? null, v));
    if (r && !r.ok && r.fields) setErrors(r.fields);
    if (r?.ok) {
      if (!cat) setV({ nameUk: "", nameRu: "", nameEn: "", slug: "" });
      router.refresh();
    }
  };

  return (
    <li className="border-b border-line py-4">
      <div className="grid gap-2 sm:grid-cols-[1fr_1fr_1fr_10rem]">
        {(["nameUk", "nameRu", "nameEn"] as const).map((k, i) => (
          <label key={k}>
            <span className="mb-1 block text-micro text-mute">{["Назва укр. *", "рос.", "англ."][i]}</span>
            <input
              className={inputCls}
              value={v[k]}
              aria-invalid={Boolean(errors[k])}
              onChange={(e) => {
                const val = e.target.value;
                setV((s) => ({ ...s, [k]: val, ...(k === "nameUk" && !cat ? { slug: slugify(val) } : {}) }));
              }}
            />
            {errors[k] && <span className="mt-1 block text-micro text-clay">{errors[k]}</span>}
          </label>
        ))}
        <label>
          <span className="mb-1 block text-micro text-mute">Slug *</span>
          <input className={`${inputCls} font-mono`} value={v.slug} aria-invalid={Boolean(errors.slug)} onChange={(e) => setV((s) => ({ ...s, slug: e.target.value.toLowerCase() }))} />
          {errors.slug && <span className="mt-1 block text-micro text-clay">{errors.slug}</span>}
        </label>
      </div>
      <div className="mt-3 flex flex-wrap items-center gap-3">
        <Button type="button" variant={cat ? "secondary" : "primary"} onClick={save}>
          {cat ? "Зберегти" : "Додати категорію"}
        </Button>
        {cat && (
          <>
            <span className="text-mute tabular-nums">Товарів: {cat.count}</span>
            <span className="flex gap-1">
              <button type="button" className="h-9 w-9 border border-line disabled:opacity-30" disabled={index === 0} onClick={async () => (await run(() => moveCategory(cat.id, -1))) && router.refresh()} aria-label={`Підняти ${cat.nameUk}`}>
                ↑
              </button>
              <button type="button" className="h-9 w-9 border border-line disabled:opacity-30" disabled={index === total - 1} onClick={async () => (await run(() => moveCategory(cat.id, 1))) && router.refresh()} aria-label={`Опустити ${cat.nameUk}`}>
                ↓
              </button>
            </span>
            {cat.count > 0 ? (
              <span className="text-micro text-mute">Видалити не можна: у категорії є товари</span>
            ) : confirm ? (
              <span className="flex items-center gap-3 border border-clay px-2 py-1" role="alertdialog" aria-label="Підтвердження">
                <span className="text-clay">Видалити категорію?</span>
                <button type="button" autoFocus className="text-clay underline underline-offset-4" onClick={async () => (await run(() => deleteCategory(cat.id)))?.ok && router.refresh()}>
                  Так
                </button>
                <button type="button" className="underline underline-offset-4" onClick={() => setConfirm(false)}>
                  Ні
                </button>
              </span>
            ) : (
              <button type="button" className="text-clay underline-offset-4 hover:underline" onClick={() => setConfirm(true)}>
                Видалити
              </button>
            )}
          </>
        )}
        <StatusText status={status} />
      </div>
    </li>
  );
}

export function CategoriesEditor({ categories }: { categories: Cat[] }) {
  return (
    <>
      <ul className="border-t border-ink">
        {categories.map((c, i) => (
          <Row key={c.id} cat={c} index={i} total={categories.length} />
        ))}
      </ul>
      <h2 className="mb-2 mt-10 text-body">Нова категорія</h2>
      <ul className="border-t border-line">
        <Row cat={null} index={0} total={0} />
      </ul>
    </>
  );
}
