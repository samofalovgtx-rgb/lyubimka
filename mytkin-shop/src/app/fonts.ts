import localFont from "next/font/local";

// Noto Serif Display (OFL) — заголовки; Geist (OFL) — текст и интерфейс. Оба с кириллицей.
export const serif = localFont({
  src: [
    { path: "../fonts/NotoSerifDisplay.woff2", weight: "300 500", style: "normal" },
    { path: "../fonts/NotoSerifDisplay-Italic.woff2", weight: "300 500", style: "italic" },
  ],
  variable: "--font-serif-face",
  display: "swap",
  fallback: ["Georgia", "Times New Roman", "serif"],
});

export const sans = localFont({
  src: [{ path: "../fonts/Geist-Variable.woff2", weight: "100 900", style: "normal" }],
  variable: "--font-sans-face",
  display: "swap",
  fallback: ["Helvetica Neue", "Arial", "sans-serif"],
});
