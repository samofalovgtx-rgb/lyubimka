"use client";

import Image from "next/image";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { deleteProduct, duplicateProduct, setVisibility, updatePrice } from "@/app/admin/actions";
import { imageSrc } from "@/lib/images-shared";
import { formatPrice } from "@/lib/format";
import { priceSchema } from "@/lib/validation";
import { StatusText, useAction } from "./ui";

export type Row = {
  id: string;
  slug: string;
  name: string;
  category: string;
  categoryId: string;
  price: number;
  compareAtPrice: number | null;
  stock: number;
  sizes: string;
  isVisible: boolean;
  isNew: boolean;
  image: string | null;
  photos: number;
};

function PriceCell({ row }: { row: Row }) {
  const [value, setValue] = useState(String(row.price));
  const [saved, setSaved] = useState(row.price);
  const { status, setStatus, run } = useAction();

  const save = async () => {
    if (Number(value) === saved) return;
    const check = priceSchema.safeParse({ id: row.id, price: value });
    if (!check.success) {
      setStatus({ kind: "error", text: check.error.issues[0]?.message ?? "Невірна ціна" });
      return;
    }
    const r = await run(() => updatePrice(row.id, value));
    if (r?.ok) setSaved(Number(value));
  };

  return (
    <div>
      <label className="flex items-center gap-1">
        <span className="sr-only">Ціна товару {row.name}</span>
        <input
          inputMode="numeric"
          value={value}
          onChange={(e) => {
            setValue(e.target.value.replace(/\D/g, ""));
            setStatus({ kind: "idle" });
          }}
          onBlur={save}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              e.preventDefault();
              (e.target as HTMLInputElement).blur();
            }
            if (e.key === "Escape") setValue(String(saved));
          }}
          aria-invalid={status.kind === "error"}
          className="h-9 w-24 border border-line bg-white px-2 text-right tabular-nums outline-none focus-visible:border-ink aria-[invalid=true]:border-clay"
        />
        <span className="text-mute">₴</span>
      </label>
      {row.compareAtPrice && <p className="mt-0.5 text-micro text-mute line-through">{formatPrice(row.compareAtPrice)}</p>}
      <StatusText status={status} className="mt-0.5 block text-micro" />
    </div>
  );
}

function Actions({ row }: { row: Row }) {
  const router = useRouter();
  const [confirm, setConfirm] = useState(false);
  const [visible, setVisible] = useState(row.isVisible);
  const { status, run } = useAction();

  return (
    <div className="flex flex-col items-start gap-1.5 lg:items-end">
      <div className="flex flex-wrap gap-x-4 gap-y-1 lg:justify-end">
        <Link href={`/admin/products/${row.id}`} className="underline underline-offset-4">
          Редагувати
        </Link>
        <button
          type="button"
          className="underline-offset-4 hover:underline"
          onClick={async () => {
            const r = await run(() => setVisibility(row.id, !visible));
            if (r?.ok) setVisible(!visible);
          }}
        >
          {visible ? "Приховати" : "Показати"}
        </button>
        <button
          type="button"
          className="underline-offset-4 hover:underline"
          onClick={async () => {
            const r = await run(() => duplicateProduct(row.id));
            if (r?.ok) router.refresh();
          }}
        >
          Дублювати
        </button>
        {!confirm && (
          <button type="button" className="text-clay underline-offset-4 hover:underline" onClick={() => setConfirm(true)}>
            Видалити
          </button>
        )}
      </div>
      {confirm && (
        <div className="flex items-center gap-3 border border-clay px-2 py-1" role="alertdialog" aria-label="Підтвердження видалення">
          <span className="text-clay">Видалити назавжди?</span>
          <button
            type="button"
            className="font-medium text-clay underline underline-offset-4"
            autoFocus
            onClick={async () => {
              const r = await run(() => deleteProduct(row.id));
              if (r?.ok) router.refresh();
              setConfirm(false);
            }}
          >
            Так
          </button>
          <button type="button" className="underline underline-offset-4" onClick={() => setConfirm(false)}>
            Ні
          </button>
        </div>
      )}
      <span className="text-micro text-mute">{visible ? "На сайті" : "Приховано"}</span>
      <StatusText status={status} className="text-micro" />
    </div>
  );
}

export function ProductsTable({ rows }: { rows: Row[] }) {
  if (rows.length === 0) return <p className="py-10 text-mute">Нічого не знайдено.</p>;
  return (
    <>
      {/* Десктоп: таблица */}
      <table className="mt-2 hidden w-full border-collapse lg:table">
        <thead>
          <tr className="border-b border-ink text-left text-mute">
            <th scope="col" className="w-12 py-3 font-normal">
              <span className="sr-only">Фото</span>
            </th>
            <th scope="col" className="py-3 font-normal">Назва</th>
            <th scope="col" className="py-3 font-normal">Категорія</th>
            <th scope="col" className="py-3 font-normal">Ціна</th>
            <th scope="col" className="py-3 font-normal">Залишок</th>
            <th scope="col" className="py-3 text-right font-normal">Дії</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.id} className={`border-b border-line align-top ${r.isVisible ? "" : "text-mute"}`}>
              <td className="py-3">
                <Thumb row={r} />
              </td>
              <td className="py-3 pr-4">
                <Link href={`/admin/products/${r.id}`} className="hover:underline">
                  {r.name}
                </Link>
                <p className="text-micro text-mute">
                  {r.slug} · фото: {r.photos}
                  {r.isNew ? " · новинка" : ""}
                </p>
              </td>
              <td className="py-3 pr-4">{r.category}</td>
              <td className="py-3 pr-4">
                <PriceCell row={r} />
              </td>
              <td className="py-3 pr-4">
                <span className={`tabular-nums ${r.stock === 0 ? "text-clay" : ""}`}>{r.stock}</span>
                <p className="text-micro text-mute">{r.sizes}</p>
              </td>
              <td className="py-3">
                <Actions row={r} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>

      {/* Мобильная версия: карточки строк */}
      <ul className="divide-y divide-line lg:hidden">
        {rows.map((r) => (
          <li key={r.id} className="flex gap-3 py-4">
            <Thumb row={r} />
            <div className="flex flex-1 flex-col gap-3">
              <div>
                <Link href={`/admin/products/${r.id}`} className="underline-offset-4 hover:underline">
                  {r.name}
                </Link>
                <p className="text-micro text-mute">
                  {r.category} · залишок <span className={r.stock === 0 ? "text-clay" : ""}>{r.stock}</span> · фото: {r.photos}
                </p>
              </div>
              <PriceCell row={r} />
              <Actions row={r} />
            </div>
          </li>
        ))}
      </ul>
    </>
  );
}

function Thumb({ row }: { row: Row }) {
  return (
    <div className="relative h-12 w-9 shrink-0 bg-stone">
      {row.image && <Image src={imageSrc(row.image)} alt="" fill sizes="40px" className="object-cover" />}
    </div>
  );
}
