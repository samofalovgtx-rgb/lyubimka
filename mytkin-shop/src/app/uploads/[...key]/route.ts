import { getStorage } from "@/lib/storage";

// Отдаёт файлы, загруженные после сборки (в production Next отдаёт из public только то, что было при сборке).
export async function GET(_: Request, { params }: { params: Promise<{ key: string[] }> }) {
  const { key } = await params;
  const k = key.join("/");
  if (!/^[a-z0-9/_-]+-\d+\.webp$/i.test(k)) return new Response("Not found", { status: 404 });
  const data = await getStorage().read(k);
  if (!data) return new Response("Not found", { status: 404 });
  return new Response(new Uint8Array(data), {
    headers: { "Content-Type": "image/webp", "Cache-Control": "public, max-age=31536000, immutable" },
  });
}
