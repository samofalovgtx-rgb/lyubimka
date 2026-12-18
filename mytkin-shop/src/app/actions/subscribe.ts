"use server";

import { db } from "@/lib/db";
import { subscribeSchema } from "@/lib/validation";
import { isLocale } from "@/i18n/config";

export async function subscribe(_: unknown, formData: FormData): Promise<{ ok: boolean; error?: string }> {
  const parsed = subscribeSchema.safeParse({ email: formData.get("email") });
  if (!parsed.success) return { ok: false, error: "email" };
  const locale = String(formData.get("locale"));
  await db.subscriber.upsert({
    where: { email: parsed.data.email },
    create: { email: parsed.data.email, locale: isLocale(locale) ? locale : "uk" },
    update: {},
  });
  return { ok: true };
}
