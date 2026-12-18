"use client";

import Image from "next/image";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { clearHomeImage, saveHome } from "@/app/admin/actions";
import { imageSrc } from "@/lib/images-shared";
import { fieldErrors, homeSchema } from "@/lib/validation";
import { DropZone, uploadFile } from "./ImageManager";
import { Button, Field, StatusText, inputCls, textareaCls, useAction } from "./ui";

type Block = {
  id: string;
  eyebrowUk: string;
  eyebrowRu: string;
  eyebrowEn: string;
  titleUk: string;
  titleRu: string;
  titleEn: string;
  textUk: string;
  textRu: string;
  textEn: string;
  linkHref: string;
};
type Value = {
  heroTitleUk: string;
  heroTitleRu: string;
  heroTitleEn: string;
  heroCaptionUk: string;
  heroCaptionRu: string;
  heroCaptionEn: string;
  featured: string[];
  blocks: Block[];
};
type Lang = "Uk" | "Ru" | "En";

function ImageSlot({ imageKey, target, id, label }: { imageKey: string | null; target: "hero" | "editorial"; id?: string; label: string }) {
  const router = useRouter();
  const { status, setStatus, run } = useAction();
  return (
    <div className="flex flex-col gap-3">
      <div className="relative aspect-[4/3] w-full max-w-xs bg-stone">
        {imageKey ? <Image src={imageSrc(imageKey)} alt={label} fill sizes="320px" className="object-cover" /> : <span className="absolute bottom-2 left-2 text-micro text-mute">Плейсхолдер</span>}
      </div>
      <DropZone
        multiple={false}
        label={imageKey ? "Замінити зображення" : "Перетягніть зображення"}
        onFiles={async (files) => {
          if (!files[0]) return;
          setStatus({ kind: "saving" });
          const r = await uploadFile(files[0], target, id ?? "");
          setStatus(r.error ? { kind: "error", text: r.error } : { kind: "ok", text: "Зображення оновлено" });
          router.refresh();
        }}
      />
      {imageKey && (
        <Button type="button" variant="ghost" className="self-start px-0" onClick={async () => (await run(() => clearHomeImage(target, id)))?.ok && router.refresh()}>
          Прибрати зображення
        </Button>
      )}
      <StatusText status={status} />
    </div>
  );
}

export function HomeEditor({
  initial,
  heroImage,
  blockImages,
  products,
}: {
  initial: Value;
  heroImage: string | null;
  blockImages: Record<string, string | null>;
  products: { id: string; name: string; category: string; visible: boolean }[];
}) {
  const router = useRouter();
  const [v, setV] = useState(initial);
  const [lang, setLang] = useState<Lang>("Uk");
  const [errors, setErrors] = useState<Record<string, string>>({});
  const { status, setStatus, run } = useAction();

  const setBlock = (i: number, k: keyof Block, val: string) => setV((s) => ({ ...s, blocks: s.blocks.map((b, j) => (j === i ? { ...b, [k]: val } : b)) }));

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    const parsed = homeSchema.safeParse(v);
    if (!parsed.success) {
      setErrors(fieldErrors(parsed.error));
      setStatus({ kind: "error", text: "Перевірте виділені поля" });
      return;
    }
    setErrors({});
    const r = await run(() => saveHome(v));
    if (r && !r.ok && r.fields) setErrors(r.fields);
    if (r?.ok) router.refresh();
  };

  const L = (base: string) => `${base}${lang}` as keyof Value;

  return (
    <form onSubmit={save} noValidate className="flex flex-col gap-8">
      <div className="sticky top-[5.6rem] z-20 flex flex-wrap items-center justify-between gap-3 border-b border-line bg-paper py-3">
        <div className="flex border border-line" role="tablist" aria-label="Мова текстів">
          {(["Uk", "Ru", "En"] as Lang[]).map((l) => (
            <button key={l} type="button" role="tab" aria-selected={lang === l} onClick={() => setLang(l)} className={`h-9 px-3 ${lang === l ? "bg-ink text-paper" : ""}`}>
              {{ Uk: "Українська", Ru: "Русский", En: "English" }[l]}
            </button>
          ))}
        </div>
        <div className="flex items-center gap-3">
          <StatusText status={status} />
          <Button type="submit" variant="primary" disabled={status.kind === "saving"}>
            Зберегти тексти й підбірку
          </Button>
        </div>
      </div>

      <section className="grid gap-6 border border-line p-4 lg:grid-cols-[1fr_20rem] lg:p-6">
        <div className="flex flex-col gap-4">
          <h2 className="text-body">Hero</h2>
          <Field label={`Заголовок${lang === "Uk" ? " *" : ""}`} htmlFor="ht" hint="Новий рядок — Enter. Рядки з'являються по черзі." error={errors[`heroTitle${lang}`]}>
            <textarea id="ht" rows={2} className={textareaCls} value={v[L("heroTitle")] as string} aria-invalid={Boolean(errors[`heroTitle${lang}`])} onChange={(e) => setV({ ...v, [L("heroTitle")]: e.target.value })} />
          </Field>
          <Field label="Підпис" htmlFor="hc" error={errors[`heroCaption${lang}`]}>
            <textarea id="hc" rows={2} className={textareaCls} value={v[L("heroCaption")] as string} onChange={(e) => setV({ ...v, [L("heroCaption")]: e.target.value })} />
          </Field>
        </div>
        <ImageSlot imageKey={heroImage} target="hero" label="Зображення hero" />
      </section>

      <section className="border border-line p-4 lg:p-6">
        <h2 className="text-body">Нова колекція</h2>
        <p className="mb-4 mt-1 text-micro text-mute">
          Оберіть до 8 товарів. Обрано: {v.featured.length}. Якщо нічого не обрано, показуються товари з позначкою «Новинка».
        </p>
        {errors.featured && <p className="mb-3 text-micro text-clay">{errors.featured}</p>}
        <ul className="grid gap-x-6 gap-y-2 sm:grid-cols-2">
          {products.map((p) => {
            const on = v.featured.includes(p.id);
            return (
              <li key={p.id}>
                <label className="flex items-center gap-2">
                  <input
                    type="checkbox"
                    className="h-4 w-4 accent-[#141414]"
                    checked={on}
                    onChange={() => setV({ ...v, featured: on ? v.featured.filter((x) => x !== p.id) : [...v.featured, p.id] })}
                  />
                  <span className={p.visible ? "" : "text-mute"}>
                    {p.name} <span className="text-micro text-mute">· {p.category}{p.visible ? "" : " · приховано"}</span>
                  </span>
                </label>
              </li>
            );
          })}
        </ul>
      </section>

      {v.blocks.map((b, i) => (
        <section key={b.id} className="grid gap-6 border border-line p-4 lg:grid-cols-[1fr_20rem] lg:p-6">
          <div className="flex flex-col gap-4">
            <h2 className="text-body">Редакційний блок {i + 1}</h2>
            <Field label="Надпис над заголовком" htmlFor={`be${i}`}>
              <input id={`be${i}`} className={inputCls} value={b[`eyebrow${lang}`]} onChange={(e) => setBlock(i, `eyebrow${lang}`, e.target.value)} />
            </Field>
            <Field label={`Заголовок${lang === "Uk" ? " *" : ""}`} htmlFor={`bt${i}`} error={errors[`blocks.${i}.title${lang}`]}>
              <input id={`bt${i}`} className={inputCls} value={b[`title${lang}`]} aria-invalid={Boolean(errors[`blocks.${i}.title${lang}`])} onChange={(e) => setBlock(i, `title${lang}`, e.target.value)} />
            </Field>
            <Field label={`Текст${lang === "Uk" ? " *" : ""}`} htmlFor={`bx${i}`} error={errors[`blocks.${i}.text${lang}`]}>
              <textarea id={`bx${i}`} rows={3} className={textareaCls} value={b[`text${lang}`]} aria-invalid={Boolean(errors[`blocks.${i}.text${lang}`])} onChange={(e) => setBlock(i, `text${lang}`, e.target.value)} />
            </Field>
            <Field label="Посилання" htmlFor={`bl${i}`} hint="Наприклад: /catalog?category=coats" error={errors[`blocks.${i}.linkHref`]}>
              <input id={`bl${i}`} className={`${inputCls} font-mono`} value={b.linkHref} aria-invalid={Boolean(errors[`blocks.${i}.linkHref`])} onChange={(e) => setBlock(i, "linkHref", e.target.value)} />
            </Field>
          </div>
          <ImageSlot imageKey={blockImages[b.id] ?? null} target="editorial" id={b.id} label={`Зображення блоку ${i + 1}`} />
        </section>
      ))}
    </form>
  );
}
