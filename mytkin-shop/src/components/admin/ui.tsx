"use client";

import { useCallback, useState } from "react";

export const inputCls =
  "h-10 w-full border border-line bg-white px-3 outline-none focus-visible:border-ink aria-[invalid=true]:border-clay disabled:bg-stone";
export const textareaCls = "w-full border border-line bg-white px-3 py-2 outline-none focus-visible:border-ink aria-[invalid=true]:border-clay";

export function Field({ label, htmlFor, error, hint, children, className = "" }: { label: string; htmlFor?: string; error?: string; hint?: string; children: React.ReactNode; className?: string }) {
  return (
    <div className={className}>
      <label htmlFor={htmlFor} className="mb-1.5 block text-mute">
        {label}
      </label>
      {children}
      {hint && !error && <p className="mt-1 text-micro text-mute">{hint}</p>}
      {error && (
        <p className="mt-1 text-micro text-clay" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}

type BtnProps = React.ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "secondary" | "ghost" | "danger" };

export function Button({ variant = "secondary", className = "", ...props }: BtnProps) {
  const v = {
    primary: "bg-ink text-paper border border-ink",
    secondary: "border border-ink bg-transparent",
    ghost: "border border-transparent underline-offset-4 hover:underline",
    danger: "border border-clay text-clay",
  }[variant];
  return <button {...props} className={`inline-flex h-10 items-center justify-center gap-2 px-4 disabled:opacity-50 ${v} ${className}`} />;
}

export type Status = { kind: "idle" } | { kind: "saving" } | { kind: "ok"; text: string } | { kind: "error"; text: string };

export function StatusText({ status, className = "" }: { status: Status; className?: string }) {
  if (status.kind === "idle") return <span className={className} aria-live="polite" />;
  return (
    <span aria-live="polite" role={status.kind === "error" ? "alert" : "status"} className={`${status.kind === "error" ? "text-clay" : "text-mute"} ${className}`}>
      {status.kind === "saving" ? "Зберігаємо…" : status.text}
    </span>
  );
}

/** Обёртка для вызова server action с понятным статусом. */
export function useAction() {
  const [status, setStatus] = useState<Status>({ kind: "idle" });
  const run = useCallback(async <T extends { ok: boolean; message?: string; error?: string }>(fn: () => Promise<T>): Promise<T | null> => {
    setStatus({ kind: "saving" });
    try {
      const r = await fn();
      setStatus(r.ok ? { kind: "ok", text: r.message ?? "Збережено" } : { kind: "error", text: r.error ?? "Помилка" });
      return r;
    } catch (e) {
      const text = e instanceof Error && e.message.includes("UNAUTHORIZED") ? "Сесія завершилась. Увійдіть знову." : "Не вдалося зберегти. Спробуйте ще раз.";
      setStatus({ kind: "error", text });
      return null;
    }
  }, []);
  return { status, setStatus, run };
}

export function Toggle({ checked, onChange, label, id }: { checked: boolean; onChange: (v: boolean) => void; label: string; id?: string }) {
  return (
    <label className="inline-flex cursor-pointer items-center gap-2" htmlFor={id}>
      <input id={id} type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} className="h-4 w-4 accent-[#141414]" />
      <span>{label}</span>
    </label>
  );
}
