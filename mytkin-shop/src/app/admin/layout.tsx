import type { Metadata } from "next";
import "../globals.css";
import { sans, serif } from "../fonts";

export const metadata: Metadata = { title: { default: "Адмінка", template: "%s — MYTKIN Адмінка" }, robots: { index: false, follow: false } };

export default function AdminRoot({ children }: { children: React.ReactNode }) {
  return (
    <html lang="uk" className={`${serif.variable} ${sans.variable}`}>
      <body className="min-h-dvh bg-paper text-small text-ink">{children}</body>
    </html>
  );
}
