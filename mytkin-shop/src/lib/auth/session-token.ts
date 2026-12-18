// Подпись и проверка токена сессии (HMAC-SHA256, Web Crypto — работает и в proxy, и в Node).
export const SESSION_COOKIE = "mytkin_admin";
export const SESSION_TTL_SECONDS = 60 * 60 * 12;

const enc = new TextEncoder();

function b64url(bytes: ArrayBuffer | Uint8Array): string {
  const arr = bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes);
  let s = "";
  for (const b of arr) s += String.fromCharCode(b);
  return btoa(s).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

function fromB64url(s: string): string {
  return atob(s.replace(/-/g, "+").replace(/_/g, "/"));
}

async function key(): Promise<CryptoKey> {
  const secret = process.env.SESSION_SECRET;
  if (!secret || secret.length < 32) throw new Error("SESSION_SECRET must be at least 32 characters");
  return crypto.subtle.importKey("raw", enc.encode(secret), { name: "HMAC", hash: "SHA-256" }, false, ["sign", "verify"]);
}

export async function signSession(login: string): Promise<string> {
  const payload = b64url(enc.encode(JSON.stringify({ sub: login, exp: Math.floor(Date.now() / 1000) + SESSION_TTL_SECONDS })));
  const sig = await crypto.subtle.sign("HMAC", await key(), enc.encode(payload));
  return `${payload}.${b64url(sig)}`;
}

export async function verifySession(token: string | undefined | null): Promise<{ sub: string } | null> {
  if (!token) return null;
  const [payload, sig] = token.split(".");
  if (!payload || !sig) return null;
  try {
    const sigBytes = Uint8Array.from(fromB64url(sig), (c) => c.charCodeAt(0));
    const ok = await crypto.subtle.verify("HMAC", await key(), sigBytes, enc.encode(payload));
    if (!ok) return null;
    const data = JSON.parse(fromB64url(payload)) as { sub?: string; exp?: number };
    if (!data.sub || !data.exp || data.exp < Date.now() / 1000) return null;
    if (data.sub !== process.env.ADMIN_LOGIN) return null;
    return { sub: data.sub };
  } catch {
    return null;
  }
}
