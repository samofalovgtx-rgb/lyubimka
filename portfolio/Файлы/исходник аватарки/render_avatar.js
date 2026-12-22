// Рендер аватарок: node render_avatar.js  → ../../Скрины/Аватарка/avatar-*.png (1024×1024)
// Потрібен Node.js і Playwright: npm i playwright && npx playwright install chromium
const { chromium } = require("playwright");
const path = require("path");
const fs = require("fs");
const { pathToFileURL } = require("url");
const outDir = path.join(__dirname, "..", "..", "Скрины", "Аватарка");
const variants = { cyan: "#38E1C8", green: "#4BE37A", violet: "#8B7CFF", red: "#FF4D5E" };
(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1024, height: 1024 }, deviceScaleFactor: 1 });
  const errors = [];
  page.on("pageerror", e => errors.push(e.message));
  page.on("requestfailed", r => errors.push("failed: " + r.url()));
  await page.goto(pathToFileURL(path.join(__dirname, "avatar.html")).href, { waitUntil: "networkidle" });
  fs.mkdirSync(outDir, { recursive: true });
  await page.evaluate(() => document.fonts.ready);
  for (const [name, c] of Object.entries(variants)) {
    await page.evaluate(c => window.setAccent(c), c);
    await page.screenshot({ path: path.join(outDir, `avatar-${name}.png`) });
    console.log("avatar-" + name + ".png");
  }
  await browser.close();
  if (errors.length) { console.error(errors); process.exit(1); }
})();
