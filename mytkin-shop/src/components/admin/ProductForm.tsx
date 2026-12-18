"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { saveProduct } from "@/app/admin/actions";
import { slugify } from "@/lib/slug";
import { fieldErrors, productSchema, type ProductInput } from "@/lib/validation";
import { Button, Field, StatusText, Toggle, inputCls, textareaCls, useAction } from "./ui";

type Lang = "Uk" | "Ru" | "En";
const LANGS: { key: Lang; label: string }[] = [
  { key: "Uk", label: "Українська" },
  { key: "Ru", label: "Русский" },
  { key: "En", label: "English" },
];

export type ProductFormValue = {
  nameUk: string;
  nameRu: string;
  nameEn: string;
  slug: string;
  categoryId: string;
  price: string;
  compareAtPrice: string;
  descriptionUk: string;
  descriptionRu: string;
  descriptionEn: string;
  compositionUk: string;
  compositionRu: string;
  compositionEn: string;
  careUk: string;
  careRu: string;
  careEn: string;
  isNew: boolean;
  isVisible: boolean;
  position: string;
  colors: { id?: string; nameUk: string; nameRu: string; nameEn: string; hex: string }[];
  variants: { size: string; stock: string }[];
};

export function ProductForm({ id, initial, categories }: { id: string | null; initial: ProductFormValue; categories: { id: string; name: string }[] }) {
  const router = useRouter();
  const [v, setV] = useState(initial);
  const [lang, setLang] = useState<Lang>("Uk");
  const [slugTouched, setSlugTouched] = useState(Boolean(id));
  const [errors, setErrors] = useState<Record<string, string>>({});
  const { status, setStatus, run } = useAction();

  const set = <K extends keyof ProductFormValue>(k: K, val: ProductFormValue[K]) => {
    setV((s) => ({ ...s, [k]: val }));
    setStatus({ kind: "idle" });
  };

  const toInput = (): ProductInput => ({
    ...v,
    price: v.price,
    compareAtPrice: v.compareAtPrice,
    position: v.position,
    colors: v.colors,
    variants: v.variants,
  });

  const onSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const parsed = productSchema.safeParse(toInput());
    if (!parsed.success) {
      setErrors(fieldErrors(parsed.error));
      setStatus({ kind: "error", text: "Перевірте виділені поля" });
      return;
    }
    setErrors({});
    const r = await run(() => saveProduct(id, toInput()));
    if (r && !r.ok && r.fields) setErrors(r.fields);
    if (r?.ok && !id && r.id) router.replace(`/admin/products/${r.id}?created=1`);
    else if (r?.ok) router.refresh();
  };

  const e = (k: string) => errors[k];
  const t = (field: "name" | "description" | "composition" | "care") => `${field}${lang}` as keyof ProductFormValue;

  return (
    <form onSubmit={onSubmit} noValidate className="grid gap-8 lg:grid-cols-[1fr_20rem]">
      <div className="flex flex-col gap-8">
        {/* Тексты на трёх языках */}
        <section className="border border-line bg-white/40 p-4 lg:p-6">
          <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
            <h2 className="text-body">Тексти</h2>
            <div className="flex border border-line" role="tablist" aria-label="Мова">
              {LANGS.map((l) => {
                const hasErr = Object.keys(errors).some((k) => k.endsWith(l.key));
                return (
                  <button
                    key={l.key}
                    type="button"
                    role="tab"
                    aria-selected={lang === l.key}
                    onClick={() => setLang(l.key)}
                    className={`h-9 px-3 ${lang === l.key ? "bg-ink text-paper" : ""} ${hasErr ? "text-clay" : ""}`}
                  >
                    {l.label}
                    {l.key !== "Uk" && <span className="sr-only"> (необов&apos;язково)</span>}
                  </button>
                );
              })}
            </div>
          </div>
          {lang !== "Uk" && <p className="mb-4 text-micro text-mute">Порожні поля на сайті показуються українською.</p>}
          <div className="flex flex-col gap-4" role="tabpanel">
            <Field label={`Назва${lang === "Uk" ? " *" : ""}`} htmlFor="name" error={e(t("name"))}>
              <input
                id="name"
                className={inputCls}
                value={v[t("name")] as string}
                aria-invalid={Boolean(e(t("name")))}
                onChange={(ev) => {
                  set(t("name"), ev.target.value as never);
                  if (lang === "Uk" && !slugTouched) set("slug", slugify(ev.target.value));
                }}
              />
            </Field>
            <Field label="Опис" htmlFor="desc" error={e(t("description"))}>
              <textarea id="desc" rows={4} className={textareaCls} value={v[t("description")] as string} onChange={(ev) => set(t("description"), ev.target.value as never)} />
            </Field>
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Склад" htmlFor="comp" hint="Наприклад: 80% вовна, 20% кашемір." error={e(t("composition"))}>
                <textarea id="comp" rows={3} className={textareaCls} value={v[t("composition")] as string} onChange={(ev) => set(t("composition"), ev.target.value as never)} />
              </Field>
              <Field label="Догляд" htmlFor="care" error={e(t("care"))}>
                <textarea id="care" rows={3} className={textareaCls} value={v[t("care")] as string} onChange={(ev) => set(t("care"), ev.target.value as never)} />
              </Field>
            </div>
          </div>
        </section>

        {/* Цвета */}
        <section className="border border-line p-4 lg:p-6">
          <div className="mb-4 flex items-center justify-between">
            <h2 className="text-body">Кольори</h2>
            <Button type="button" onClick={() => set("colors", [...v.colors, { nameUk: "", nameRu: "", nameEn: "", hex: "#C8BFB0" }])}>
              Додати колір
            </Button>
          </div>
          {e("colors") && <p className="mb-3 text-micro text-clay">{e("colors")}</p>}
          <ul className="flex flex-col gap-3">
            {v.colors.map((c, i) => (
              <li key={c.id ?? `new-${i}`} className="grid grid-cols-[2.5rem_1fr_auto] items-start gap-2 border-b border-line pb-3 sm:grid-cols-[2.5rem_1fr_1fr_1fr_7rem_auto]">
                <label className="block h-10 w-10 cursor-pointer border border-line" style={{ backgroundColor: c.hex }}>
                  <span className="sr-only">Колір {i + 1}</span>
                  <input
                    type="color"
                    value={/^#[0-9a-f]{6}$/i.test(c.hex) ? c.hex : "#000000"}
                    onChange={(ev) => set("colors", v.colors.map((x, j) => (j === i ? { ...x, hex: ev.target.value.toUpperCase() } : x)))}
                    className="h-full w-full cursor-pointer opacity-0"
                  />
                </label>
                {(["nameUk", "nameRu", "nameEn"] as const).map((k, ki) => (
                  <div key={k} className={ki > 0 ? "col-span-3 sm:col-span-1" : ""}>
                    <input
                      aria-label={`Назва кольору (${["укр", "рос", "англ"][ki]})`}
                      placeholder={["Назва укр. *", "рос.", "англ."][ki]}
                      className={inputCls}
                      value={c[k]}
                      aria-invalid={Boolean(e(`colors.${i}.${k}`))}
                      onChange={(ev) => set("colors", v.colors.map((x, j) => (j === i ? { ...x, [k]: ev.target.value } : x)))}
                    />
                    {e(`colors.${i}.${k}`) && <p className="mt-1 text-micro text-clay">{e(`colors.${i}.${k}`)}</p>}
                  </div>
                ))}
                <div className="col-span-3 sm:col-span-1">
                  <input
                    aria-label="HEX"
                    className={`${inputCls} font-mono uppercase`}
                    value={c.hex}
                    aria-invalid={Boolean(e(`colors.${i}.hex`))}
                    onChange={(ev) => set("colors", v.colors.map((x, j) => (j === i ? { ...x, hex: ev.target.value } : x)))}
                  />
                  {e(`colors.${i}.hex`) && <p className="mt-1 text-micro text-clay">{e(`colors.${i}.hex`)}</p>}
                </div>
                <button type="button" className="row-start-1 h-10 px-2 text-clay underline-offset-4 hover:underline sm:row-auto" onClick={() => set("colors", v.colors.filter((_, j) => j !== i))} aria-label={`Видалити колір ${c.nameUk}`}>
                  Прибрати
                </button>
              </li>
            ))}
          </ul>
        </section>

        {/* Размеры */}
        <section className="border border-line p-4 lg:p-6">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-body">Розміри та залишки</h2>
            <div className="flex flex-wrap gap-2">
              <Button
                type="button"
                variant="ghost"
                onClick={() =>
                  set("variants", ["XS", "S", "M", "L", "XL"].map((s) => v.variants.find((x) => x.size === s) ?? { size: s, stock: "0" }))
                }
              >
                XS–XL
              </Button>
              <Button type="button" variant="ghost" onClick={() => set("variants", [{ size: "ONE SIZE", stock: v.variants[0]?.stock ?? "0" }])}>
                One size
              </Button>
              <Button type="button" onClick={() => set("variants", [...v.variants, { size: "", stock: "0" }])}>
                Додати розмір
              </Button>
            </div>
          </div>
          {e("variants") && <p className="mb-3 text-micro text-clay">{e("variants")}</p>}
          <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-5">
            {v.variants.map((s, i) => (
              <li key={i} className="border border-line p-2">
                <div className="flex gap-2">
                  <input
                    aria-label="Розмір"
                    className={`${inputCls} uppercase`}
                    value={s.size}
                    aria-invalid={Boolean(e(`variants.${i}.size`))}
                    onChange={(ev) => set("variants", v.variants.map((x, j) => (j === i ? { ...x, size: ev.target.value } : x)))}
                  />
                  <button type="button" className="px-1 text-clay" onClick={() => set("variants", v.variants.filter((_, j) => j !== i))} aria-label={`Видалити розмір ${s.size}`}>
                    ×
                  </button>
                </div>
                <label className="mt-2 flex items-center gap-2 text-mute">
                  Залишок
                  <input
                    inputMode="numeric"
                    className={`${inputCls} h-9 text-right tabular-nums text-ink`}
                    value={s.stock}
                    aria-invalid={Boolean(e(`variants.${i}.stock`))}
                    onChange={(ev) => set("variants", v.variants.map((x, j) => (j === i ? { ...x, stock: ev.target.value.replace(/\D/g, "") } : x)))}
                  />
                </label>
                {(e(`variants.${i}.size`) || e(`variants.${i}.stock`)) && <p className="mt-1 text-micro text-clay">{e(`variants.${i}.size`) ?? e(`variants.${i}.stock`)}</p>}
              </li>
            ))}
          </ul>
        </section>
      </div>

      {/* Боковая панель: цена, категория, публикация */}
      <aside className="flex flex-col gap-5 lg:sticky lg:top-28 lg:self-start">
        <section className="flex flex-col gap-4 border border-line p-4">
          <Field label="Категорія *" htmlFor="cat" error={e("categoryId")}>
            <select id="cat" className={inputCls} value={v.categoryId} aria-invalid={Boolean(e("categoryId"))} onChange={(ev) => set("categoryId", ev.target.value)}>
              <option value="">Оберіть…</option>
              {categories.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Ціна, ₴ *" htmlFor="price" error={e("price")}>
              <input id="price" inputMode="numeric" className={`${inputCls} tabular-nums`} value={v.price} aria-invalid={Boolean(e("price"))} onChange={(ev) => set("price", ev.target.value.replace(/\D/g, ""))} />
            </Field>
            <Field label="Стара ціна" htmlFor="cap" error={e("compareAtPrice")}>
              <input id="cap" inputMode="numeric" className={`${inputCls} tabular-nums`} value={v.compareAtPrice} aria-invalid={Boolean(e("compareAtPrice"))} onChange={(ev) => set("compareAtPrice", ev.target.value.replace(/\D/g, ""))} />
            </Field>
          </div>
          <Field label="Slug (адреса сторінки) *" htmlFor="slug" error={e("slug")} hint={slugTouched ? undefined : "Генерується з назви"}>
            <input
              id="slug"
              className={`${inputCls} font-mono`}
              value={v.slug}
              aria-invalid={Boolean(e("slug"))}
              onChange={(ev) => {
                setSlugTouched(true);
                set("slug", ev.target.value.toLowerCase());
              }}
            />
          </Field>
          <Field label="Порядок у каталозі" htmlFor="pos" hint="Менше число — вище в списку" error={e("position")}>
            <input id="pos" inputMode="numeric" className={`${inputCls} tabular-nums`} value={v.position} onChange={(ev) => set("position", ev.target.value.replace(/\D/g, ""))} />
          </Field>
          <Toggle id="isNew" checked={v.isNew} onChange={(x) => set("isNew", x)} label="Новинка" />
          <Toggle id="isVisible" checked={v.isVisible} onChange={(x) => set("isVisible", x)} label="Показувати на сайті" />
        </section>
        <div className="flex flex-col gap-2">
          <Button type="submit" variant="primary" disabled={status.kind === "saving"}>
            {id ? "Зберегти" : "Створити товар"}
          </Button>
          <StatusText status={status} />
        </div>
      </aside>
    </form>
  );
}
