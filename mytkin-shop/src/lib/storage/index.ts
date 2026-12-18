import { LocalStorage } from "./local";
import type { FileStorage } from "./types";

let instance: FileStorage | null = null;

export function getStorage(): FileStorage {
  if (!instance) instance = new LocalStorage();
  return instance;
}

export type { FileStorage };
