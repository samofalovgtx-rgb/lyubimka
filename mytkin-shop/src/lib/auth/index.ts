import "server-only";
import { cookies, headers } from "next/headers";
import { redirect } from "next/navigation";
import bcrypt from "bcryptjs";
import { timingSafeEqual } from "node:crypto";
import { db } from "@/lib/db";
import { SESSION_COOKIE, SESSION_TTL_SECONDS, signSession, verifySession } from "./session-token";

export const MAX_ATTEMPTS = 5;
const DUMMY_HASH = bcrypt.hashSync("not-the-password", 10);
export const WINDOW_MINUTES = 15;

function passwordHash(): string {
  const raw = process.env.ADMIN_PASSWORD_HASH ?? "";
  if (raw.startsWith("$2")) return raw;
  try {
    return Buffer.from(raw, "base64").toString("utf8");
  } catch {
    return "";
  }
}

export async function clientIp(): Promise<string> {
  const h = await headers();
  return h.get("x-forwarded-for")?.split(",")[0]?.trim() || h.get("x-real-ip") || "local";
}

/** Сколько неудачных попыток осталось для IP в текущем окне. */
export async function remainingAttempts(ip: string): Promise<number> {
  const since = new Date(Date.now() - WINDOW_MINUTES * 60_000);
  const failed = await db.loginAttempt.count({ where: { ip, success: false, createdAt: { gte: since } } });
  return Math.max(0, MAX_ATTEMPTS - failed);
}

export async function checkCredentials(login: string, password: string): Promise<boolean> {
  const expected = process.env.ADMIN_LOGIN ?? "";
  const hash = passwordHash();
  // bcrypt выполняется всегда, чтобы время ответа не выдавало правильность логина
  const passOk = await bcrypt.compare(password, hash || DUMMY_HASH);
  const a = Buffer.from(login);
  const b = Buffer.from(expected);
  const loginOk = expected !== "" && a.length === b.length && timingSafeEqual(a, b);
  return Boolean(hash) && passOk && loginOk;
}

export async function recordAttempt(ip: string, success: boolean) {
  await db.loginAttempt.create({ data: { ip, success } });
  // чистим старые записи
  await db.loginAttempt.deleteMany({ where: { createdAt: { lt: new Date(Date.now() - 24 * 3600_000) } } });
}

export async function createSession(login: string) {
  const token = await signSession(login);
  (await cookies()).set(SESSION_COOKIE, token, {
    httpOnly: true,
    sameSite: "lax",
    secure: process.env.NODE_ENV === "production",
    path: "/",
    maxAge: SESSION_TTL_SECONDS,
  });
}

export async function destroySession() {
  (await cookies()).delete(SESSION_COOKIE);
}

export async function getAdmin() {
  return verifySession((await cookies()).get(SESSION_COOKIE)?.value);
}

/** Для страниц админки: редирект на вход. */
export async function requireAdminPage() {
  const s = await getAdmin();
  if (!s) redirect("/admin/login");
  return s;
}

/** Для server actions и API: исключение без сессии. */
export async function requireAdmin() {
  const s = await getAdmin();
  if (!s) throw new Error("UNAUTHORIZED");
  return s;
}
