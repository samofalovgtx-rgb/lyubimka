import { promises as fs } from "node:fs";
import path from "node:path";
import type { FileStorage } from "./types";

const ROOT = path.join(process.cwd(), "public", "uploads");

function resolveKey(key: string): string {
  const full = path.join(ROOT, key);
  if (!full.startsWith(ROOT + path.sep)) throw new Error("Invalid storage key");
  return full;
}

export class LocalStorage implements FileStorage {
  async put(key: string, data: Buffer) {
    const full = resolveKey(key);
    await fs.mkdir(path.dirname(full), { recursive: true });
    await fs.writeFile(full, data);
  }

  async read(key: string) {
    try {
      return await fs.readFile(resolveKey(key));
    } catch {
      return null;
    }
  }

  async deleteMany(keys: string[]) {
    await Promise.all(keys.map((k) => fs.rm(resolveKey(k), { force: true })));
  }

  url(key: string) {
    return `/uploads/${key}`;
  }
}
