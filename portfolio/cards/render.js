// Рендерить обкладинки карток портфоліо (UA і EN) і тексти до них.
// Запуск: node render.js            — усі картки
//         node render.js 3 5        — тільки картки з id 3 і 5
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");

const dir = __dirname;
const cards = JSON.parse(fs.readFileSync(path.join(dir, "cards.json"), "utf8"));
const only = process.argv.slice(2).map(Number);
const langs = { uk: "Українською (Freelancehunt)", en: "English (Freelancer.com)" };

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1600, height: 1200 }, deviceScaleFactor: 1.25 });
  const errors = [];
  page.on("pageerror", e => errors.push(e.message));
  page.on("requestfailed", r => errors.push("failed: " + r.url()));
  await page.goto("file://" + path.join(dir, "template.html"), { waitUntil: "networkidle" });
  await page.evaluate(() => document.fonts.ready);

  for (const card of cards) {
    if (only.length && !only.includes(card.id)) continue;
    for (const lang of Object.keys(langs)) {
      const size = await page.evaluate(([c, l]) => window.render(c, l), [card, lang]);
      await page.waitForFunction(() => [...document.images].every(i => i.complete && i.naturalWidth > 0));
      const out = path.join(dir, "out", lang, `${String(card.id).padStart(2, "0")}-${card.slug}.png`);
      fs.mkdirSync(path.dirname(out), { recursive: true });
      await page.screenshot({ path: out });
      console.log(out.replace(dir + "/", ""), "title", size + "px");
    }
  }
  await browser.close();

  // Тексти для вставки під картинку
  for (const [lang, heading] of Object.entries(langs)) {
    const lines = [`# Тексти карток: ${heading}`, ""];
    for (const card of cards) {
      const t = card[lang];
      lines.push(`## ${String(card.id).padStart(2, "0")}. ${t.title}`, "",
        `${lang === "uk" ? "Категорія" : "Category"}: ${t.category}`, "",
        `${lang === "uk" ? "Обкладинка" : "Cover"}: out/${lang}/${String(card.id).padStart(2, "0")}-${card.slug}.png`, "",
        ...t.body.flatMap(p => [p, ""]), t.tags.map(x => "#" + x).join(" "), "");
    }
    fs.writeFileSync(path.join(dir, `texts-${lang}.md`), lines.join("\n"));
  }
  if (errors.length) { console.error("ERRORS:", errors); process.exit(1); }
})();
