// Builds ostacha-pitch-deck.pptx: a 10-slide investor pitch deck for a fictional startup.
// Demo project: the company, the team and every figure in the deck are invented.
//
//   npm install            (pptxgenjs, react, react-dom, react-icons, sharp)
//   node build_deck.js [out.pptx]

const fs = require("fs");
const path = require("path");
const pptxgen = require("pptxgenjs");
const React = require("react");
const ReactDOMServer = require("react-dom/server");
const sharp = require("sharp");
const Lu = require("react-icons/lu");

const OUT = process.argv[2] || path.join(__dirname, "ostacha-pitch-deck.pptx");

// ---------- Theme ----------
const THEME = {
  name: "Ostacha",
  headFontFace: "Cambria",
  bodyFontFace: "Calibri",
  colors: {
    dk1: "1B2620", // ink
    lt1: "FFFFFF",
    dk2: "17402F", // deep green, the dominant colour
    lt2: "EDF3EE", // sage tint for cards
    accent1: "2F7A55", // green
    accent2: "E5603B", // tomato, the sharp accent (waste)
    accent3: "F0B23E", // mustard
    accent4: "9CC3A8", // sage
    accent5: "5E6E65", // muted text
    accent6: "D3E0D6", // hairlines
    hlink: "2F7A55",
    folHlink: "5E6E65",
  },
};
const H = THEME.colors; // hex values, for options that take hex only (charts, shadows, grid lines)

const pres = new pptxgen();
pres.layout = "LAYOUT_WIDE"; // 13.333 x 7.5 in
pres.title = "Ostacha - pre-seed pitch deck (demo)";
pres.author = "Portfolio demo";
pres.subject = "Demo investor pitch deck for a fictional food-waste startup";
pres.theme = { headFontFace: THEME.headFontFace, bodyFontFace: THEME.bodyFontFace };
const C = pres.SchemeColor;

// ---------- Helpers ----------
async function icon(Comp, hex, size = 256) {
  const svg = ReactDOMServer.renderToStaticMarkup(React.createElement(Comp, { color: "#" + hex, size: String(size) }));
  const buf = await sharp(Buffer.from(svg)).resize(size, size).png().toBuffer();
  return "image/png;base64," + buf.toString("base64");
}
const shadow = () => ({ type: "outer", color: "1B2620", opacity: 0.12, blur: 8, offset: 2, angle: 90 });

// Icon centred in a filled circle.
function iconCircle(slide, data, x, y, d, fill, name) {
  slide.addShape(pres.shapes.OVAL, { x, y, w: d, h: d, fill: { color: fill }, line: { color: fill }, objectName: name + " circle" });
  const p = d * 0.25;
  slide.addImage({ data, x: x + p, y: y + p, w: d - 2 * p, h: d - 2 * p, objectName: name + " icon" });
}

function card(slide, x, y, w, h, fill, name, opts = {}) {
  slide.addShape(pres.shapes.ROUNDED_RECTANGLE, {
    x, y, w, h, rectRadius: 0.12, fill: { color: fill },
    line: opts.line ? { color: opts.line, width: 1 } : { color: fill },
    shadow: opts.shadow ? shadow() : undefined, objectName: name,
  });
}

function text(slide, t, o) {
  slide.addText(t, Object.assign({ isTextBox: true, margin: 0, valign: "top", fontSize: 15, color: C.text1 }, o));
}

// ---------- Layouts ----------
const FOOTER = "Ostacha  \u00B7  Pre-seed deck 2026  \u00B7  demo";

pres.defineSlideMaster({
  title: "TITLE_DARK",
  background: { color: H.dk2 },
  objects: [
    { placeholder: { options: { name: "title", type: "title", x: 0.8, y: 1.55, w: 6.9, h: 1.3, fontSize: 66, bold: true, color: C.background1, valign: "bottom", align: "left", margin: 0 }, text: "" } },
  ],
});

pres.defineSlideMaster({
  title: "CONTENT",
  background: { color: H.lt1 },
  margin: [0.5, 0.6, 0.6, 0.6],
  objects: [
    { placeholder: { options: { name: "title", type: "title", x: 0.6, y: 0.45, w: 12.1, h: 0.85, fontSize: 36, bold: true, color: C.text2, valign: "middle", align: "left", margin: 0 }, text: "" } },
    { text: { text: FOOTER, options: { x: 0.6, y: 6.98, w: 7, h: 0.28, fontSize: 10, color: H.accent5, margin: 0, valign: "middle" } } },
  ],
  slideNumber: { x: 12.2, y: 6.98, w: 0.5, h: 0.28, fontSize: 10, color: H.accent5, align: "right", margin: 0 },
});

pres.defineSlideMaster({
  title: "CLOSING_DARK",
  background: { color: H.dk2 },
  objects: [
    { placeholder: { options: { name: "title", type: "title", x: 0.6, y: 0.45, w: 12.1, h: 0.85, fontSize: 36, bold: true, color: C.background1, valign: "middle", align: "left", margin: 0 }, text: "" } },
  ],
  slideNumber: { x: 12.2, y: 6.98, w: 0.5, h: 0.28, fontSize: 10, color: H.accent4, align: "right", margin: 0 },
});

// pptxgenjs writes Office's default colour scheme into the theme, so scheme colours would come out
// Office blue/orange. Write the deck's own twelve colours (and theme name) into ppt/theme/theme1.xml.
async function applyThemeColors(file, theme) {
  const JSZip = require(require.resolve("jszip", { paths: [require.resolve("pptxgenjs")] }));
  const zip = await JSZip.loadAsync(fs.readFileSync(file));
  const part = "ppt/theme/theme1.xml";
  const slots = ["dk1", "lt1", "dk2", "lt2", "accent1", "accent2", "accent3", "accent4", "accent5", "accent6", "hlink", "folHlink"];
  const scheme = `<a:clrScheme name="${theme.name}">` +
    slots.map((k) => `<a:${k}><a:srgbClr val="${theme.colors[k]}"/></a:${k}>`).join("") + "</a:clrScheme>";
  const xml = (await zip.file(part).async("string"))
    .replace(/<a:clrScheme\b[\s\S]*?<\/a:clrScheme>/, () => scheme)
    .replace(/(<a:(?:theme|fontScheme)\b[^>]*?\bname=")[^"]*"/g, (_, head) => `${head}${theme.name}"`);
  if (!xml.includes(scheme)) throw new Error("No <a:clrScheme> found in " + part);
  zip.file(part, xml);
  // pptxgenjs writes <c:crossesAt val="autoZero"/>, which PowerPoint repairs; the valid form is <c:crosses>.
  for (const name of Object.keys(zip.files).filter((n) => n.startsWith("ppt/charts/") && n.endsWith(".xml"))) {
    const c = await zip.file(name).async("string");
    if (c.includes('<c:crossesAt val="autoZero"/>')) zip.file(name, c.replaceAll('<c:crossesAt val="autoZero"/>', '<c:crosses val="autoZero"/>'));
  }
  // Folder entries ("ppt/slides/") are not package parts; some cloud editors dislike them.
  for (const name of Object.keys(zip.files)) if (zip.files[name].dir) delete zip.files[name];
  fs.writeFileSync(file, await zip.generateAsync({ type: "nodebuffer", compression: "DEFLATE" }));
}

async function build() {
  const I = {
    croissant: await icon(Lu.LuCroissant, H.lt1),
    leafDark: await icon(Lu.LuLeaf, H.accent3),
    guess: await icon(Lu.LuClipboardList, H.lt1),
    trash: await icon(Lu.LuTrash2 || Lu.LuTrash, H.lt1),
    data: await icon(Lu.LuReceipt, H.lt1),
    sun: await icon(Lu.LuSun, H.dk2),
    moon: await icon(Lu.LuMoon, H.lt1),
    plug: await icon(Lu.LuPlug, H.accent1),
    plugW: await icon(Lu.LuPlug, H.dk2),
    chart: await icon(Lu.LuChartLine, H.dk2),
    list: await icon(Lu.LuClipboardList, H.dk2),
    bag: await icon(Lu.LuShoppingBag, H.dk2),
    mail: await icon(Lu.LuMail, H.accent3),
    globe: await icon(Lu.LuGlobe, H.accent3),
    sunSmall: await icon(Lu.LuCloudSun, H.accent5),
  };

  // ===== 1. Title =====
  pres.addSection({ title: "Opening" });
  let s = pres.addSlide({ masterName: "TITLE_DARK", sectionTitle: "Opening" });
  s.addText("Ostacha", { placeholder: "title" });
  text(s, "Bake what sells. Sell what\u2019s left.", { x: 0.8, y: 3.05, w: 6.9, h: 0.7, fontSize: 30, italic: true, color: C.accent3, fontFace: THEME.headFontFace });
  text(s, "Prep forecasting and end-of-day surplus sales for small caf\u00E9s and bakeries.", { x: 0.8, y: 3.95, w: 6.4, h: 0.9, fontSize: 18, color: C.background1 });
  text(s, "Pre-seed pitch  \u00B7  2026", { x: 0.8, y: 6.3, w: 5, h: 0.35, fontSize: 13, color: C.accent4 });

  // product mock-up: tomorrow's prep list
  const px = 8.55, py = 0.85, pw = 3.9, ph = 5.8;
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: px, y: py, w: pw, h: ph, rectRadius: 0.3, fill: { color: H.lt1 }, line: { color: H.lt1 }, shadow: { type: "outer", color: "000000", opacity: 0.35, blur: 18, offset: 6, angle: 90 }, objectName: "Mock-up phone" });
  text(s, "Tomorrow  \u00B7  Tuesday", { x: px + 0.35, y: py + 0.35, w: 3.2, h: 0.3, fontSize: 12, color: C.accent5 });
  text(s, "Prep list", { x: px + 0.35, y: py + 0.65, w: 3.2, h: 0.5, fontSize: 24, bold: true, color: C.text2, fontFace: THEME.headFontFace });
  s.addImage({ data: I.sunSmall, x: px + 0.35, y: py + 1.25, w: 0.28, h: 0.28, objectName: "Weather icon" });
  text(s, "Sunny, 21\u00B0C  \u00B7  +6% vs. a usual Tuesday", { x: px + 0.72, y: py + 1.25, w: 3.0, h: 0.28, fontSize: 11, color: C.accent5, valign: "middle" });
  const items = [["Croissants", 42], ["Cinnamon rolls", 18], ["Ham & cheese sandwiches", 24], ["Carrot cake slices", 12], ["Banana bread", 9]];
  items.forEach(([name, qty], i) => {
    const ry = py + 1.75 + i * 0.62;
    text(s, name, { x: px + 0.35, y: ry, w: 2.6, h: 0.3, fontSize: 13, color: C.text1 });
    text(s, String(qty), { x: px + 2.95, y: ry, w: 0.6, h: 0.3, fontSize: 14, bold: true, color: C.text2, align: "right" });
    s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: px + 0.35, y: ry + 0.36, w: 3.2, h: 0.1, rectRadius: 0.05, fill: { color: H.lt2 }, line: { color: H.lt2 }, objectName: `Bar track ${i + 1}` });
    s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: px + 0.35, y: ry + 0.36, w: 3.2 * qty / 42, h: 0.1, rectRadius: 0.05, fill: { color: H.accent1 }, line: { color: H.accent1 }, objectName: `Bar ${i + 1}` });
  });
  // floating chip: evening surplus
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: 7.2, y: 5.85, w: 3.55, h: 0.75, rectRadius: 0.37, fill: { color: H.accent2 }, line: { color: H.accent2 }, shadow: { type: "outer", color: "000000", opacity: 0.3, blur: 10, offset: 3, angle: 90 }, objectName: "Surplus chip" });
  text(s, "19:00  \u00B7  6 items left \u2192 2 surprise boxes", { x: 7.4, y: 5.85, w: 3.2, h: 0.75, fontSize: 13, bold: true, color: C.background1, valign: "middle", align: "center" });
  s.addNotes("Ostacha helps small cafes bake the right amount in the morning and sell what is left in the evening. Demo deck: the company and all numbers are fictional.");

  // ===== 2. Problem =====
  pres.addSection({ title: "Problem and solution" });
  s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Problem and solution" });
  s.addText("Small caf\u00E9s bin food every evening", { placeholder: "title" });
  card(s, 0.6, 1.75, 4.4, 4.75, H.dk2, "Stat card");
  text(s, "1 in 7", { x: 1.0, y: 2.15, w: 3.7, h: 1.3, fontSize: 80, bold: true, color: C.accent3, fontFace: THEME.headFontFace });
  text(s, "pastries baked in our example caf\u00E9 end the day unsold.", { x: 1.0, y: 3.6, w: 3.6, h: 1.2, fontSize: 20, color: C.background1 });
  text(s, "Illustrative figure for this demo deck", { x: 1.0, y: 5.85, w: 3.6, h: 0.35, fontSize: 11, italic: true, color: C.accent4 });
  const probs = [
    [I.guess, "Prep by guesswork", "Batch sizes come from the owner\u2019s memory, not from last month\u2019s sales."],
    [I.trash, "Leftovers at closing", "Unsold pastries and sandwiches go home with staff or into the bin."],
    [I.data, "Data nobody reads", "The till records every sale, but nobody has time to analyse it."],
  ];
  probs.forEach(([ic, head, body], i) => {
    const y = 1.85 + i * 1.6;
    iconCircle(s, ic, 5.6, y, 0.85, H.accent2, `Problem ${i + 1}`);
    text(s, head, { x: 6.75, y: y - 0.02, w: 5.9, h: 0.45, fontSize: 21, bold: true, color: C.text1 });
    text(s, body, { x: 6.75, y: y + 0.46, w: 5.9, h: 0.75, fontSize: 16, color: C.accent5 });
  });
  s.addNotes("Three causes: prep is guessed, leftovers are thrown away, and the sales data already exists but is unused. The 1-in-7 figure is illustrative.");

  // ===== 3. Solution =====
  s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Problem and solution" });
  s.addText("One app for both ends of the day", { placeholder: "title" });
  const sol = [
    { x: 0.6, fill: H.lt2, circle: H.accent3, ic: I.sun, tag: "MORNING  \u00B7  6:00", tagColor: C.accent1, head: "Prep forecast", headColor: C.text2, bodyColor: C.text1,
      body: "Every evening Ostacha suggests how many of each item to make tomorrow, based on past sales, the weekday and the weather forecast." },
    { x: 6.83, fill: H.dk2, circle: H.accent1, ic: I.moon, tag: "EVENING  \u00B7  19:00", tagColor: C.accent3, head: "Surplus box", headColor: C.background1, bodyColor: C.background1,
      body: "What is still unsold an hour before closing is offered to nearby customers as a discounted surprise box for pickup." },
  ];
  sol.forEach((c, i) => {
    card(s, c.x, 1.75, 5.9, 3.55, c.fill, `Solution card ${i + 1}`);
    iconCircle(s, c.ic, c.x + 0.45, 2.15, 0.95, c.circle, `Solution ${i + 1}`);
    text(s, c.tag, { x: c.x + 1.65, y: 2.2, w: 3.9, h: 0.3, fontSize: 12, bold: true, color: c.tagColor, charSpacing: 2 });
    text(s, c.head, { x: c.x + 1.65, y: 2.5, w: 3.9, h: 0.55, fontSize: 26, bold: true, color: c.headColor, fontFace: THEME.headFontFace });
    text(s, c.body, { x: c.x + 0.45, y: 3.45, w: 5.0, h: 1.6, fontSize: 16, color: c.bodyColor });
  });
  card(s, 0.6, 5.6, 12.13, 0.95, H.lt1, "Integration note", { line: H.accent6 });
  s.addImage({ data: I.plug, x: 0.95, y: 5.83, w: 0.5, h: 0.5, objectName: "Plug icon" });
  text(s, [
    { text: "No new hardware. ", options: { bold: true, color: C.text2 } },
    { text: "Ostacha reads the sales export the caf\u00E9\u2019s till already produces, so setup takes about an hour.", options: { color: C.text1 } },
  ], { x: 1.7, y: 5.6, w: 10.8, h: 0.95, fontSize: 16, valign: "middle" });
  s.addNotes("Morning: forecast. Evening: surplus box. Both use the data the cafe already has.");

  // ===== 4. How it works =====
  s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Problem and solution" });
  s.addText("How Ostacha works", { placeholder: "title" });
  const cols = [0.6, 3.677, 6.753, 9.83], cw = 2.9;
  s.addShape(pres.shapes.LINE, { x: cols[0] + cw / 2, y: 2.25, w: cols[3] - cols[0], h: 0, line: { color: H.accent4, width: 2, dashType: "dash" }, objectName: "Step connector" });
  const steps = [
    [I.plugW, "Connect", "Link the till or upload a sales CSV once. No new devices."],
    [I.chart, "Forecast", "Each night the model estimates tomorrow\u2019s demand for every item."],
    [I.list, "Prep", "At 6:00 staff open the prep list on a phone or tablet."],
    [I.bag, "Rescue", "At 19:00 leftovers become surprise boxes customers can reserve."],
  ];
  steps.forEach(([ic, head, body], i) => {
    const x = cols[i], cx = x + cw / 2;
    s.addShape(pres.shapes.OVAL, { x: cx - 0.4, y: 1.85, w: 0.8, h: 0.8, fill: { color: i === 3 ? H.accent2 : H.dk2 }, line: { color: H.lt1, width: 3 }, objectName: `Step ${i + 1} number` });
    text(s, String(i + 1), { x: cx - 0.4, y: 1.85, w: 0.8, h: 0.8, fontSize: 24, bold: true, color: C.background1, align: "center", valign: "middle", fontFace: THEME.headFontFace });
    card(s, x, 3.0, cw, 3.2, H.lt2, `Step ${i + 1} card`);
    s.addImage({ data: ic, x: x + 0.35, y: 3.35, w: 0.55, h: 0.55, objectName: `Step ${i + 1} icon` });
    text(s, head, { x: x + 0.35, y: 4.05, w: cw - 0.7, h: 0.45, fontSize: 21, bold: true, color: C.text2 });
    text(s, body, { x: x + 0.35, y: 4.55, w: cw - 0.6, h: 1.5, fontSize: 15, color: C.text1 });
  });
  text(s, "Staff can change any number in the prep list; Ostacha learns from their corrections.", { x: 0.6, y: 6.45, w: 12.1, h: 0.35, fontSize: 13, italic: true, color: C.accent5 });
  s.addNotes("Four steps from connection to rescue. Step 4 is where the cafe recovers money from leftovers.");

  // ===== 5. Market =====
  pres.addSection({ title: "Market and model" });
  s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Market and model" });
  s.addText("Market: independent caf\u00E9s first", { placeholder: "title" });
  // nested circles, bottom-aligned
  const base = 6.55, cx0 = 3.3;
  [[4.7, H.lt2, "Big"], [3.25, H.accent4, "Mid"], [1.75, H.dk2, "Small"]].forEach(([d, fill, n]) => {
    s.addShape(pres.shapes.OVAL, { x: cx0 - d / 2, y: base - d, w: d, h: d, fill: { color: fill }, line: { color: H.lt1, width: 2 }, objectName: `Market circle ${n}` });
  });
  text(s, "9,000", { x: cx0 - 1.2, y: base - 4.7 + 0.3, w: 2.4, h: 0.6, fontSize: 30, bold: true, color: C.text2, align: "center", fontFace: THEME.headFontFace });
  text(s, "4,500", { x: cx0 - 1.2, y: base - 3.25 + 0.3, w: 2.4, h: 0.6, fontSize: 30, bold: true, color: C.text2, align: "center", fontFace: THEME.headFontFace });
  text(s, "450", { x: cx0 - 0.8, y: base - 1.75 + 0.5, w: 1.6, h: 0.6, fontSize: 28, bold: true, color: C.background1, align: "center", fontFace: THEME.headFontFace });
  const mk = [
    [H.lt2, "9,000 caf\u00E9s and bakeries", "Independent places in Ukraine\u2019s five largest cities."],
    [H.accent4, "4,500 with a till that exports sales", "Can connect to Ostacha without new hardware."],
    [H.dk2, "450 paying caf\u00E9s in three years", "10% of reachable caf\u00E9s at \u20AC45 a month \u2248 \u20AC243k a year in revenue."],
  ];
  mk.forEach(([fill, head, body], i) => {
    const y = 1.85 + i * 1.4;
    s.addShape(pres.shapes.OVAL, { x: 6.9, y: y + 0.05, w: 0.38, h: 0.38, fill: { color: fill }, line: { color: i === 0 ? H.accent4 : fill, width: 1 }, objectName: `Legend dot ${i + 1}` });
    text(s, head, { x: 7.55, y, w: 5.15, h: 0.45, fontSize: 20, bold: true, color: C.text1 });
    text(s, body, { x: 7.55, y: y + 0.48, w: 5.15, h: 0.7, fontSize: 15, color: C.accent5 });
  });
  card(s, 6.9, 5.95, 5.8, 0.6, H.lt1, "Illustrative note", { line: H.accent2 });
  text(s, "Illustrative figures for a demo deck, not market research.", { x: 7.1, y: 5.95, w: 5.5, h: 0.6, fontSize: 13, italic: true, color: C.accent2, valign: "middle" });
  s.addNotes("All market figures here are illustrative, chosen only to show how a market slide is built.");

  // ===== 6. Business model =====
  s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Market and model" });
  s.addText("Subscription plus a small commission", { placeholder: "title" });
  const plans = [
    { x: 0.6, fill: H.lt2, name: "Forecast", price: "\u20AC19", nameC: C.text2, txt: C.text1, bul: ["Daily prep forecast for every item", "Weekly waste report", "Up to 40 menu items"] },
    { x: 4.6, fill: H.dk2, name: "Forecast + Boxes", price: "\u20AC39", nameC: C.accent3, txt: C.background1, bul: ["Everything in Forecast", "Surplus boxes in the customer app", "10% commission on box sales"] },
  ];
  plans.forEach((p, i) => {
    card(s, p.x, 1.75, 3.75, 4.8, p.fill, `Plan card ${i + 1}`);
    text(s, p.name, { x: p.x + 0.4, y: 2.1, w: 3.0, h: 0.45, fontSize: 21, bold: true, color: p.nameC });
    text(s, [
      { text: p.price, options: { fontSize: 50, bold: true, fontFace: THEME.headFontFace } },
      { text: "  / month", options: { fontSize: 15 } },
    ], { x: p.x + 0.4, y: 2.65, w: 3.1, h: 0.95, color: p.txt, valign: "bottom" });
    text(s, p.bul.map((b, j) => ({ text: b, options: { bullet: { indent: 16 }, breakLine: j < p.bul.length - 1 } })),
      { x: p.x + 0.4, y: 3.95, w: 3.05, h: 2.3, fontSize: 15, color: p.txt, paraSpaceAfter: 8 });
  });
  const stats = [
    ["\u20AC45", "average monthly revenue per caf\u00E9 (subscription + commission)"],
    ["\u20AC160", "food cost a caf\u00E9 could save each month"],
    ["\u2248 4\u00D7", "what the caf\u00E9 saves compared with what it pays"],
  ];
  stats.forEach(([big, small], i) => {
    const y = 1.75 + i * 1.5;
    text(s, big, { x: 8.85, y, w: 3.85, h: 0.75, fontSize: 40, bold: true, color: C.accent2, fontFace: THEME.headFontFace });
    text(s, small, { x: 8.85, y: y + 0.75, w: 3.85, h: 0.6, fontSize: 14, color: C.accent5 });
  });
  text(s, "Illustrative unit economics", { x: 8.85, y: 6.2, w: 3.85, h: 0.35, fontSize: 12, italic: true, color: C.accent2 });
  s.addNotes("Two plans. Most revenue comes from the subscription; the commission grows with surplus box sales. Figures are illustrative.");

  // ===== 7. Pilot test =====
  pres.addSection({ title: "Traction and team" });
  s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Traction and team" });
  s.addText("Pilot test: less waste after week 4", { placeholder: "title" });
  const weeks = ["W1", "W2", "W3", "W4", "W5", "W6", "W7", "W8", "W9", "W10"];
  const unsold = [212, 206, 199, 208, 161, 140, 128, 121, 117, 114];
  card(s, 0.6, 1.65, 8.0, 4.95, H.lt1, "Chart frame", { line: H.accent6 });
  s.addChart(pres.charts.BAR, [
    { name: "Before Ostacha", labels: weeks, values: unsold.map((v, i) => (i < 4 ? v : 0)) },
    { name: "With Ostacha", labels: weeks, values: unsold.map((v, i) => (i >= 4 ? v : 0)) },
  ], {
    x: 0.8, y: 1.8, w: 7.6, h: 4.65, barDir: "col", barGrouping: "stacked", barGapWidthPct: 45,
    chartColors: [H.accent2, H.dk2],
    showTitle: true, title: "Unsold items per week, one pilot caf\u00E9 (illustrative)", titleFontSize: 14, titleColor: H.dk1, titleFontFace: "+mn-lt",
    showLegend: true, legendPos: "b", legendFontSize: 12, legendColor: H.accent5, legendFontFace: "+mn-lt",
    showValue: true, dataLabelPosition: "inEnd", dataLabelColor: H.lt1, dataLabelFontSize: 11, dataLabelFontFace: "+mn-lt", dataLabelFormatCode: "0;;;",
    catAxisLabelColor: H.accent5, catAxisLabelFontSize: 12, catAxisLabelFontFace: "+mn-lt", catAxisLineShow: false,
    valAxisLabelColor: H.accent5, valAxisLabelFontSize: 11, valAxisLabelFontFace: "+mn-lt", valAxisLineShow: false, valAxisMaxVal: 250,
    valGridLine: { color: H.accent6, size: 0.75 }, catGridLine: { style: "none" },
    objectName: "Unsold items chart",
  });
  const pst = [
    ["\u221245%", "unsold items in week 10 compared with the weeks before Ostacha"],
    ["2 a day", "surplus boxes sold on average in weeks 5\u201310"],
    ["3 caf\u00E9s", "planned for the next pilot, from March 2027"],
  ];
  pst.forEach(([big, small], i) => {
    const y = 1.75 + i * 1.5;
    text(s, big, { x: 9.1, y, w: 3.6, h: 0.75, fontSize: 40, bold: true, color: i === 0 ? C.accent2 : C.text2, fontFace: THEME.headFontFace });
    text(s, small, { x: 9.1, y: y + 0.75, w: 3.6, h: 0.6, fontSize: 14, color: C.accent5 });
  });
  text(s, "Illustrative data, simulated for this demo", { x: 9.1, y: 6.2, w: 3.6, h: 0.35, fontSize: 12, italic: true, color: C.accent2 });
  s.addNotes("Simulated pilot data: the drop after week 4 shows the kind of result a pilot would aim for. Not a real measurement.");

  // ===== 8. Team =====
  s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Traction and team" });
  s.addText("A small team covering four roles", { placeholder: "title" });
  const team = [
    ["AK", H.dk2, C.background1, "CEO & Product", "Runs pilots and caf\u00E9 interviews. Owns pricing and the roadmap."],
    ["MD", H.accent1, C.background1, "Data & ML engineer", "Builds the demand forecast from sales, weekday and weather data."],
    ["IP", H.accent3, C.text2, "Mobile developer", "Builds the staff prep app and the customer box app."],
    ["+", H.lt1, C.accent2, "Partnerships (hiring)", "Will onboard caf\u00E9s and support them through their first month."],
  ];
  team.forEach(([ini, fill, inkC, role, body], i) => {
    const x = cols[i];
    card(s, x, 1.75, cw, 4.3, H.lt2, `Team card ${i + 1}`);
    s.addShape(pres.shapes.OVAL, { x: x + 0.4, y: 2.15, w: 1.25, h: 1.25, fill: { color: fill }, line: i === 3 ? { color: H.accent2, width: 2, dashType: "dash" } : { color: fill }, objectName: `Avatar ${i + 1}` });
    text(s, ini, { x: x + 0.4, y: 2.15, w: 1.25, h: 1.25, fontSize: ini === "+" ? 44 : 30, bold: true, color: inkC, align: "center", valign: "middle", fontFace: THEME.headFontFace });
    text(s, role, { x: x + 0.4, y: 3.75, w: cw - 0.7, h: 0.75, fontSize: 20, bold: true, color: C.text2 });
    text(s, body, { x: x + 0.4, y: 4.55, w: cw - 0.65, h: 1.5, fontSize: 15, color: C.text1 });
  });
  text(s, "Roles of a fictional founding team. Initials stand in for photos; no real people are shown.", { x: 0.6, y: 6.45, w: 12.1, h: 0.35, fontSize: 13, italic: true, color: C.accent5 });
  s.addNotes("Three builders and one open role for cafe partnerships. The team is fictional.");

  // ===== 9. Roadmap =====
  pres.addSection({ title: "Plan and ask" });
  s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Plan and ask" });
  s.addText("Roadmap for 2027", { placeholder: "title" });
  s.addShape(pres.shapes.LINE, { x: cols[0] + cw / 2, y: 2.6, w: cols[3] - cols[0], h: 0, line: { color: H.accent4, width: 3 }, objectName: "Timeline" });
  const road = [
    ["Q1 2027", "Pilot", ["3 caf\u00E9s in Kyiv", "Sales imported from CSV"], "Pilot caf\u00E9s use the prep list every day"],
    ["Q2 2027", "Integrate", ["2 common till systems connected", "Prep app v1 for staff"], "A new caf\u00E9 is set up in under an hour"],
    ["Q3 2027", "Launch boxes", ["Surplus boxes for customers", "First 20 paying caf\u00E9s"], "Boxes sell out on most evenings"],
    ["Q4 2027", "Grow", ["40 paying caf\u00E9s", "Second city: Lviv"], "Paying caf\u00E9s in both cities"],
  ];
  road.forEach(([q, head, bul, done], i) => {
    const x = cols[i], cx = x + cw / 2;
    s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: cx - 0.75, y: 1.6, w: 1.5, h: 0.45, rectRadius: 0.22, fill: { color: i === 0 ? H.accent2 : H.dk2 }, line: { color: i === 0 ? H.accent2 : H.dk2 }, objectName: `Quarter pill ${i + 1}` });
    text(s, q, { x: cx - 0.75, y: 1.6, w: 1.5, h: 0.45, fontSize: 13, bold: true, color: C.background1, align: "center", valign: "middle" });
    s.addShape(pres.shapes.OVAL, { x: cx - 0.17, y: 2.43, w: 0.34, h: 0.34, fill: { color: i === 0 ? H.accent2 : H.lt1 }, line: { color: i === 0 ? H.accent2 : H.dk2, width: 3 }, objectName: `Timeline node ${i + 1}` });
    card(s, x, 3.15, cw, 3.1, H.lt2, `Roadmap card ${i + 1}`);
    text(s, head, { x: x + 0.35, y: 3.45, w: cw - 0.7, h: 0.45, fontSize: 21, bold: true, color: C.text2 });
    text(s, bul.map((b, j) => ({ text: b, options: { bullet: { indent: 16 }, breakLine: j < bul.length - 1 } })),
      { x: x + 0.35, y: 4.05, w: cw - 0.6, h: 1.25, fontSize: 15, color: C.text1, paraSpaceAfter: 8 });
    text(s, [
      { text: "Done when: ", options: { bold: true, color: C.accent1 } },
      { text: done, options: { color: C.text1 } },
    ], { x: x + 0.35, y: 5.35, w: cw - 0.6, h: 0.75, fontSize: 13 });
  });
  text(s, "Next milestone in red. Dates are a plan for a fictional company.", { x: 0.6, y: 6.45, w: 12.1, h: 0.35, fontSize: 13, italic: true, color: C.accent5 });
  s.addNotes("One quarter per milestone. The first quarter is the pilot.");

  // ===== 10. Ask & contact =====
  s = pres.addSlide({ masterName: "CLOSING_DARK", sectionTitle: "Plan and ask" });
  s.addText("The ask: \u20AC250k pre-seed", { placeholder: "title" });
  card(s, 0.6, 1.6, 5.9, 4.85, "1E4E3A", "Chart panel");
  s.addChart(pres.charts.DOUGHNUT, [
    { name: "Use of funds", labels: ["Product & ML", "Caf\u00E9 onboarding & sales", "Operations", "Reserve"], values: [45, 30, 15, 10] },
  ], {
    x: 0.75, y: 1.7, w: 5.6, h: 4.65, holeSize: 55,
    chartColors: [H.accent3, H.accent4, H.accent2, H.lt1],
    showTitle: true, title: "Use of funds", titleFontSize: 14, titleColor: H.lt1, titleFontFace: "+mn-lt",
    showLegend: true, legendPos: "r", legendFontSize: 12, legendColor: H.lt1, legendFontFace: "+mn-lt",
    showPercent: true, showValue: false, dataLabelColor: H.dk1, dataLabelFontSize: 12, dataLabelFontFace: "+mn-lt", dataLabelFontBold: true,
    dataBorder: { pt: 1.5, color: "1E4E3A" },
    objectName: "Use of funds chart",
  });
  text(s, "What it pays for", { x: 7.1, y: 1.7, w: 5.6, h: 0.5, fontSize: 22, bold: true, color: C.accent3, fontFace: THEME.headFontFace });
  const ask = ["18 months of work for a team of four", "40 paying caf\u00E9s in two cities by the end of 2027", "Till integrations and the surplus box app"];
  text(s, ask.map((b, j) => ({ text: b, options: { bullet: { indent: 18 }, breakLine: j < ask.length - 1 } })),
    { x: 7.1, y: 2.35, w: 5.6, h: 1.8, fontSize: 17, color: C.background1, paraSpaceAfter: 10 });
  text(s, "Let\u2019s talk", { x: 7.1, y: 4.3, w: 5.6, h: 0.5, fontSize: 22, bold: true, color: C.accent3, fontFace: THEME.headFontFace });
  s.addImage({ data: I.mail, x: 7.1, y: 4.95, w: 0.38, h: 0.38, objectName: "Mail icon" });
  text(s, "hello@ostacha.example", { x: 7.65, y: 4.95, w: 5.0, h: 0.38, fontSize: 17, color: C.background1, valign: "middle" });
  s.addImage({ data: I.globe, x: 7.1, y: 5.5, w: 0.38, h: 0.38, objectName: "Web icon" });
  text(s, "ostacha.example", { x: 7.65, y: 5.5, w: 5.0, h: 0.38, fontSize: 17, color: C.background1, valign: "middle" });
  text(s, "Demo project made for a portfolio. Ostacha, its team, the contacts and all figures in this deck are fictional.", { x: 0.6, y: 6.75, w: 11.3, h: 0.4, fontSize: 12, italic: true, color: C.accent4, valign: "middle" });
  s.addNotes("The ask and how the money is split. Close with contacts. Reminder: this is a demo deck; nothing here is a real company or a real offer.");

  await pres.writeFile({ fileName: OUT });
  await applyThemeColors(OUT, THEME);
  console.log("Wrote", OUT);
}

build().catch((e) => { console.error(e); process.exit(1); });
