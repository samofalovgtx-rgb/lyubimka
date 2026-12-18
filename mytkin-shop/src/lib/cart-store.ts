"use client";

import { create } from "zustand";
import { persist, createJSONStorage } from "zustand/middleware";
import type { Locale } from "@/i18n/config";

export type CartItem = {
  /** productId:colorId:size */
  id: string;
  productId: string;
  slug: string;
  colorId: string;
  size: string;
  quantity: number;
  price: number;
  name: Record<Locale, string>;
  color: Record<Locale, string>;
  tone: string;
  image: { key: string; width: number; height: number } | null;
  maxQty: number;
};

type CartState = {
  items: CartItem[];
  add: (item: Omit<CartItem, "id" | "quantity">, qty?: number) => void;
  setQty: (id: string, qty: number) => void;
  remove: (id: string) => void;
  clear: () => void;
};

export const useCart = create<CartState>()(
  persist(
    (set) => ({
      items: [],
      add: (item, qty = 1) =>
        set((s) => {
          const id = `${item.productId}:${item.colorId}:${item.size}`;
          const existing = s.items.find((i) => i.id === id);
          if (existing) {
            return {
              items: s.items.map((i) => (i.id === id ? { ...i, ...item, quantity: Math.min(i.quantity + qty, item.maxQty, 10) } : i)),
            };
          }
          return { items: [...s.items, { ...item, id, quantity: Math.min(qty, item.maxQty, 10) }] };
        }),
      setQty: (id, qty) =>
        set((s) => ({
          items: s.items.map((i) => (i.id === id ? { ...i, quantity: Math.max(1, Math.min(qty, i.maxQty, 10)) } : i)),
        })),
      remove: (id) => set((s) => ({ items: s.items.filter((i) => i.id !== id) })),
      clear: () => set({ items: [] }),
    }),
    { name: "mytkin-cart", version: 1, storage: createJSONStorage(() => localStorage) },
  ),
);

export const cartCount = (items: CartItem[]) => items.reduce((n, i) => n + i.quantity, 0);
export const cartTotal = (items: CartItem[]) => items.reduce((n, i) => n + i.quantity * i.price, 0);

type UiState = {
  cartOpen: boolean;
  setCartOpen: (v: boolean) => void;
};

export const useUi = create<UiState>()((set) => ({
  cartOpen: false,
  setCartOpen: (v) => set({ cartOpen: v }),
}));
