import type { Metadata } from "next";
import "./globals.css";
import { sans, serif } from "./fonts";

export const metadata: Metadata = { title: "404 — MYTKIN SHOP" };

// Для адресов, которые не попали ни в витрину, ни в админку.
export default function GlobalNotFound() {
  return (
    <html lang="uk" className={`${serif.variable} ${sans.variable}`}>
      <body className="min-h-dvh bg-paper text-ink">
        <main className="px-page grid-12 min-h-svh content-end gap-y-8 pb-10">
          <p className="caps col-span-12 text-mute lg:col-span-3">404</p>
          <div className="col-span-12 lg:col-span-9">
            <h1 className="display text-h1">Сторінку не знайдено</h1>
            <a href="/" className="caps link-line mt-10 inline-block">
              На головну
            </a>
          </div>
        </main>
      </body>
    </html>
  );
}
