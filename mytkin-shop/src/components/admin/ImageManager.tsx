"use client";

import Image from "next/image";
import { useRouter } from "next/navigation";
import { useRef, useState } from "react";
import { deleteImage, reorderImages, setImageRole } from "@/app/admin/actions";
import { imageSrc } from "@/lib/images-shared";
import { Button, StatusText, useAction } from "./ui";

export type AdminImage = { id: string; key: string; isPrimary: boolean; isHover: boolean };

const ACCEPT = ["image/jpeg", "image/png", "image/webp"];
const MAX = 10 * 1024 * 1024;

/** Загрузка одного файла через /api/admin/upload. Возвращает текст ошибки или null. */
export async function uploadFile(file: File, target: "product" | "hero" | "editorial", id: string): Promise<{ error: string | null; data?: unknown }> {
  if (!ACCEPT.includes(file.type)) return { error: `${file.name}: лише JPG, PNG або WebP` };
  if (file.size > MAX) return { error: `${file.name}: більше 10 МБ` };
  const fd = new FormData();
  fd.set("file", file);
  fd.set("target", target);
  fd.set("id", id);
  try {
    const res = await fetch("/api/admin/upload", { method: "POST", body: fd });
    const json = await res.json().catch(() => ({}));
    if (res.status === 401) return { error: "Сесія завершилась. Увійдіть знову." };
    if (!res.ok) return { error: json.error ?? `${file.name}: не вдалося завантажити` };
    return { error: null, data: json };
  } catch {
    return { error: `${file.name}: помилка мережі` };
  }
}

export function DropZone({ onFiles, multiple = true, label }: { onFiles: (files: File[]) => void; multiple?: boolean; label: string }) {
  const [over, setOver] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  return (
    <div
      onDragOver={(e) => {
        e.preventDefault();
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        e.preventDefault();
        setOver(false);
        onFiles([...e.dataTransfer.files]);
      }}
      className={`flex flex-col items-center justify-center gap-2 border border-dashed px-4 py-8 text-center ${over ? "border-ink bg-stone" : "border-line"}`}
    >
      <p>{label}</p>
      <p className="text-micro text-mute">JPG, PNG або WebP, до 10 МБ. На сервері конвертується у WebP.</p>
      <Button type="button" onClick={() => input.current?.click()}>
        Обрати файли
      </Button>
      <input
        ref={input}
        type="file"
        accept={ACCEPT.join(",")}
        multiple={multiple}
        className="sr-only"
        tabIndex={-1}
        onChange={(e) => {
          onFiles([...(e.target.files ?? [])]);
          e.target.value = "";
        }}
      />
    </div>
  );
}

export function ImageManager({ productId, images: initial }: { productId: string; images: AdminImage[] }) {
  const router = useRouter();
  const [images, setImages] = useState(initial);
  const [uploading, setUploading] = useState<string[]>([]);
  const [uploadErrors, setUploadErrors] = useState<string[]>([]);
  const [drag, setDrag] = useState<number | null>(null);
  const { status, run, setStatus } = useAction();

  const primaryId = images.find((i) => i.isPrimary)?.id ?? images[0]?.id;
  const hoverId = images.length > 1 ? (images.find((i) => i.isHover && i.id !== primaryId)?.id ?? images.find((i) => i.id !== primaryId)?.id) : undefined;

  const onFiles = async (files: File[]) => {
    if (files.length === 0) return;
    setUploadErrors([]);
    setUploading(files.map((f) => f.name));
    const errors: string[] = [];
    // по очереди: порядок фото совпадает с порядком выбора
    for (const f of files) {
      const r = await uploadFile(f, "product", productId);
      if (r.error) errors.push(r.error);
      else if (r.data && typeof r.data === "object" && "image" in r.data) {
        const img = (r.data as { image: AdminImage }).image;
        setImages((s) => [...s, img]);
      }
      setUploading((s) => s.slice(1));
    }
    setUploadErrors(errors);
    setStatus(errors.length ? { kind: "error", text: `Не завантажено: ${errors.length}` } : { kind: "ok", text: `Завантажено: ${files.length}` });
    router.refresh();
  };

  const move = async (from: number, to: number) => {
    if (to < 0 || to >= images.length || from === to) return;
    const next = [...images];
    const [x] = next.splice(from, 1);
    next.splice(to, 0, x);
    setImages(next);
    await run(() => reorderImages(productId, next.map((i) => i.id)));
  };

  return (
    <section className="border border-line p-4 lg:p-6" aria-labelledby="photos-title">
      <div className="mb-4 flex flex-wrap items-baseline justify-between gap-2">
        <h2 id="photos-title" className="text-body">
          Фото <span className="text-mute tabular-nums">{images.length}</span>
        </h2>
        <StatusText status={status} />
      </div>

      {images.length > 0 && (
        <ul className="mb-5 grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-5">
          {images.map((img, i) => (
            <li
              key={img.id}
              draggable
              onDragStart={() => setDrag(i)}
              onDragOver={(e) => e.preventDefault()}
              onDrop={(e) => {
                e.preventDefault();
                if (drag !== null) move(drag, i);
                setDrag(null);
              }}
              className={`flex flex-col gap-2 border p-2 ${drag === i ? "border-ink opacity-60" : "border-line"}`}
            >
              <div className="relative aspect-[3/4] cursor-grab bg-stone active:cursor-grabbing">
                <Image src={imageSrc(img.key)} alt={`Фото ${i + 1}`} fill sizes="200px" className="object-cover" />
                <span className="absolute left-1 top-1 bg-paper px-1.5 text-micro tabular-nums">{i + 1}</span>
              </div>
              <fieldset className="flex flex-col gap-1 text-micro">
                <legend className="sr-only">Роль фото {i + 1}</legend>
                <label className="flex items-center gap-1.5">
                  <input
                    type="radio"
                    name="primary"
                    checked={img.id === primaryId}
                    className="accent-[#141414]"
                    onChange={async () => {
                      setImages((s) => s.map((x) => ({ ...x, isPrimary: x.id === img.id, isHover: x.id === img.id ? false : x.isHover })));
                      await run(() => setImageRole(productId, img.id, "primary"));
                    }}
                  />
                  Головне
                </label>
                <label className={`flex items-center gap-1.5 ${images.length < 2 ? "text-mute" : ""}`}>
                  <input
                    type="radio"
                    name="hover"
                    disabled={images.length < 2 || img.id === primaryId}
                    checked={img.id === hoverId}
                    className="accent-[#141414]"
                    onChange={async () => {
                      setImages((s) => s.map((x) => ({ ...x, isHover: x.id === img.id })));
                      await run(() => setImageRole(productId, img.id, "hover"));
                    }}
                  />
                  При наведенні
                </label>
              </fieldset>
              <div className="flex items-center justify-between text-micro">
                <span className="flex gap-1">
                  <button type="button" className="h-7 w-7 border border-line disabled:opacity-30" disabled={i === 0} onClick={() => move(i, i - 1)} aria-label={`Посунути фото ${i + 1} ліворуч`}>
                    ‹
                  </button>
                  <button type="button" className="h-7 w-7 border border-line disabled:opacity-30" disabled={i === images.length - 1} onClick={() => move(i, i + 1)} aria-label={`Посунути фото ${i + 1} праворуч`}>
                    ›
                  </button>
                </span>
                <button
                  type="button"
                  className="text-clay underline-offset-4 hover:underline"
                  onClick={async () => {
                    if (!window.confirm("Видалити це фото?")) return;
                    const r = await run(() => deleteImage(productId, img.id));
                    if (r?.ok) {
                      setImages((s) => s.filter((x) => x.id !== img.id));
                      router.refresh();
                    }
                  }}
                >
                  Видалити
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}

      <DropZone onFiles={onFiles} label="Перетягніть фото сюди — можна кілька одразу" />
      {uploading.length > 0 && (
        <p className="mt-3 text-mute" role="status">
          Завантажуємо: {uploading[0]} {uploading.length > 1 ? `(ще ${uploading.length - 1})` : ""}
        </p>
      )}
      {uploadErrors.length > 0 && (
        <ul className="mt-3 text-clay" role="alert">
          {uploadErrors.map((e) => (
            <li key={e}>{e}</li>
          ))}
        </ul>
      )}
      <p className="mt-3 text-micro text-mute">Порядок змінюється перетягуванням або стрілками. Фото при наведенні працює, коли фото два або більше.</p>
    </section>
  );
}
