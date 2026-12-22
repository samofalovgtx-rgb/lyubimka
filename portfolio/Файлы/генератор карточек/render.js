// Рендерить обкладинки карток портфоліо (UA і EN) і тексти до них.
// Запуск із цієї папки: node render.js        — усі картки
//                       node render.js 3 5    — тільки картки з id 3 і 5
// Потрібен Node.js і Playwright: npm i playwright && npx playwright install chromium
//
// Картинки для рамок беруться з  ../../Скрины/Скриншоты проектов/<src з cards.json>
// Готові обкладинки пишуться в   ../../Скрины/Карточки UA  і  ../../Скрины/Карточки EN
// Тексти до карток пишуться в    ../../Тексты/Карточки UA.md  і  Карточки EN.md
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");
const { pathToFileURL } = require("url");

const dir = __dirname;
const root = path.join(dir, "..", "..");
const shots = process.env.CARDS_SHOTS || path.join(root, "Скрины", "Скриншоты проектов");
const outBase = process.env.CARDS_OUT || path.join(root, "Скрины");
const textsDir = process.env.CARDS_TEXTS || path.join(root, "Тексты");
const cardsFile = process.env.CARDS_JSON || path.join(dir, "cards.json");
const cards = JSON.parse(fs.readFileSync(cardsFile, "utf8"));
const only = process.argv.slice(2).map(Number);
const langs = {
  uk: { heading: "Українською (Freelancehunt)", folder: "Карточки UA", texts: "Карточки UA.md" },
  en: { heading: "English (Freelancer.com)", folder: "Карточки EN", texts: "Карточки EN.md" },
};
const fileName = card => `${String(card.id).padStart(2, "0")}-${card.slug}.png`;

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1600, height: 1200 }, deviceScaleFactor: 1.25 });
  const errors = [];
  page.on("pageerror", e => errors.push(e.message));
  page.on("requestfailed", r => errors.push("failed: " + r.url()));
  await page.goto(pathToFileURL(path.join(dir, "template.html")).href, { waitUntil: "networkidle" });
  await page.evaluate(() => document.fonts.ready);

  for (const card of cards) {
    if (only.length && !only.includes(card.id)) continue;
    // src у cards.json — шлях відносно папки зі скриншотами
    const resolved = { ...card, frames: card.frames.map(f => {
      if (!f.src) return f;
      const file = path.join(shots, f.src);
      if (!fs.existsSync(file)) errors.push(`card ${card.id}: no screenshot ${f.src}`);
      return { ...f, src: pathToFileURL(file).href };
    }) };
    for (const [lang, info] of Object.entries(langs)) {
      const size = await page.evaluate(([c, l]) => window.render(c, l), [resolved, lang]);
      await page.waitForFunction(() => [...document.images].every(i => i.complete && i.naturalWidth > 0));
      const out = path.join(outBase, info.folder, fileName(card));
      fs.mkdirSync(path.dirname(out), { recursive: true });
      await page.screenshot({ path: out });
      console.log(`${info.folder}/${fileName(card)}`, "title", size + "px");
    }
  }
  await browser.close();

  // Тексти для вставки під картинку
  fs.mkdirSync(textsDir, { recursive: true });
  for (const [lang, info] of Object.entries(langs)) {
    const lines = [`# Тексти карток: ${info.heading}`, ""];
    for (const card of cards) {
      const t = card[lang];
      lines.push(`## ${String(card.id).padStart(2, "0")}. ${t.title}`, "",
        `${lang === "uk" ? "Категорія" : "Category"}: ${t.category}`, "",
        `${lang === "uk" ? "Обкладинка" : "Cover"}: Скрины/${info.folder}/${fileName(card)}`, "",
        ...t.body.flatMap(p => [p, ""]), t.tags.map(x => "#" + x).join(" "), "");
    }
    fs.writeFileSync(path.join(textsDir, info.texts), lines.join("\n"));
  }
  if (errors.length) { console.error("ERRORS:", errors); process.exit(1); }
})();
