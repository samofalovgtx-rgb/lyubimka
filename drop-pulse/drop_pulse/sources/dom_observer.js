// HeadLessDROP: наблюдатель ленты в странице (только чтение DOM).
// Ставится через add_init_script, переживает перезагрузки. Шлёт в Python:
//   {"event":"dom","data":{item, price, case, rarity, kind, uid}}  — новый дроп
//   {"event":"dom-status","data":{...}}                             — служебное
//   {"event":"dom-cases","data":{cards:[{name, slug, alt, price}]}}  — цены кейсов с карточек на странице
//   {"event":"dom-contents","data":{title, slug, path, price, items:[{name, price, rarity, chance}]}} — состав открытого кейса
//   {"event":"dom-debug","data":{...}}                              — строение страницы для настройки поиска ленты
// Ники, аватарки и ссылки на профили не читаются: такие элементы пропускаются.
(() => {
  let CFG = __CFG__;
  if (window.top !== window || window.__dpInstalled) return;
  // Только страницы самого сайта. На чужих адресах (вход через Steam, оплата) программа ничего не читает.
  if (CFG.hosts && !CFG.hosts.includes(location.hostname.replace(/^www\./, ""))) return;
  window.__dpInstalled = true;

  const emit = (event, data) => { try { window.__dp_emit(JSON.stringify({ event, data })); } catch (e) { } };
  const USERISH = /(user|nick|avatar|player|profile|owner|winner|login|account|member|chat)/i;
  const USER_HREF = /(\/users?\/|\/profile|\/u\/|steamcommunity|\/player)/i;
  const CUR_RE = /[$€₽₸₴]|руб|rub\b|usd\b/i;
  const PRICE_CLS = /(price|cost|sum|amount|value)/i;
  const NAME_CLS = /(name|title|item|skin|weapon|market)/i;
  const CASE_HREF = /\/(cases?|box(?:es)?|containers?|open)\/([^/?#]+)/i;
  const CASE_CLS = /(case|box|container)/i;
  const RARITY_WORDS = ["contraband", "extraordinary", "exceedingly", "covert", "classified", "restricted",
    "milspec", "mil-spec", "industrial", "consumer", "ancient", "legendary", "mythical", "rare", "uncommon", "common", "gold"];
  const RARITY_COLORS = {
    "235,75,75": "covert", "211,44,230": "classified", "136,71,255": "restricted", "75,105,255": "mil-spec",
    "94,152,217": "industrial", "176,195,217": "consumer", "228,174,57": "extraordinary", "255,215,0": "extraordinary",
  };
  const KIND_WORDS = [["upgrade", "upgrade"], ["апгрейд", "upgrade"], ["battle", "battle"], ["батл", "battle"],
    ["contract", "contract"], ["контракт", "contract"]];

  const cls = (e) => {
    if (!e || !e.getAttribute) return "";
    return (e.getAttribute("class") || "") + " " + (e.id || "");
  };
  const isUserish = (el, root) => {
    for (let e = el; e; e = e.parentElement) {
      if (USERISH.test(cls(e))) return true;
      const href = e.getAttribute && e.getAttribute("href");
      if (href && USER_HREF.test(href)) return true;
      if (e === root) break;
    }
    return false;
  };
  const visible = (el) => {
    const cs = getComputedStyle(el);
    return cs.display !== "none" && cs.visibility !== "hidden";
  };
  const textsOf = (root) => {
    const out = [];
    const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    let n;
    while ((n = w.nextNode()) && out.length < 40) {
      const t = n.textContent.replace(/\s+/g, " ").trim();
      if (!t || t.length > 120) continue;
      const el = n.parentElement;
      if (!el || isUserish(el, root) || !visible(el)) continue;
      out.push({ t, el });
    }
    return out;
  };
  const imgsOf = (root) => [...root.querySelectorAll("img")].filter((i) => {
    const s = (i.getAttribute("src") || "") + " " + cls(i);
    return !/avatar|\/users?\//i.test(s) && !isUserish(i, root);
  });
  const isNumText = (t) => /^\D{0,4}\d[\d\s\u00a0.,]*\s*[kк]?\D{0,5}$/i.test(t) && /\d/.test(t);
  const pricey = (x) => isNumText(x.t) && (CUR_RE.test(x.t) || PRICE_CLS.test(cls(x.el)) || PRICE_CLS.test(cls(x.el.parentElement))
    || [...(x.el.parentElement ? x.el.parentElement.children : [])].some((c) => c !== x.el && CUR_RE.test((c.textContent || "").trim()) && (c.textContent || "").trim().length <= 4));

  const sel = (root, spec) => {
    if (!spec) return null;
    const [s, attr] = spec.split("@");
    const t = s ? root.querySelector(s) : root;
    if (!t) return null;
    return attr ? t.getAttribute(attr) : (t.textContent || "").replace(/\s+/g, " ").trim();
  };

  function extract(card) {
    if (CFG.fields && Object.keys(CFG.fields).length) {
      const d = {};
      for (const [k, spec] of Object.entries(CFG.fields)) d[k] = sel(card, spec);
      return d;
    }
    const texts = textsOf(card);
    const imgs = imgsOf(card);
    // цена
    let price = (texts.find(pricey) || {}).t || null;
    if (!price) {
      const bare = texts.find((x) => /^[\d\s\u00a0.,]+$/.test(x.t) && /\d/.test(x.t));
      price = bare ? bare.t : null;
    }
    const nonPrice = texts.filter((x) => x.t !== price && !isNumText(x.t));
    // кейс
    let kase = null, caseEl = null;
    for (const a of card.querySelectorAll("a[href]")) {
      const m = (a.getAttribute("href") || "").match(CASE_HREF);
      if (m && !isUserish(a, card)) {
        caseEl = a;
        const img = a.querySelector("img");
        const txt = (a.textContent || "").replace(/\s+/g, " ").trim();
        kase = (img && (img.alt || img.title)) || (txt && !isNumText(txt) ? txt : null) || decodeURIComponent(m[2]);
        break;
      }
    }
    if (!kase) {
      const el = [...card.querySelectorAll("*")].find((e) => CASE_CLS.test(cls(e)) && !isUserish(e, card));
      if (el) {
        caseEl = el;
        const img = el.tagName === "IMG" ? el : el.querySelector("img");
        const txt = (el.textContent || "").replace(/\s+/g, " ").trim();
        kase = (img && (img.alt || img.title)) || (txt && txt.length < 60 && !isNumText(txt) ? txt : null);
      }
    }
    // предмет
    const inCase = (el) => caseEl && caseEl.contains(el);
    let item = null;
    const pipe = nonPrice.find((x) => (/ \| /.test(x.t) || x.t.startsWith("★")) && !inCase(x.el));
    if (pipe) item = pipe.t;
    if (!item) {
      const im = imgs.find((i) => / \| /.test(i.alt || i.title || "") && !inCase(i));
      if (im) item = im.alt || im.title;
    }
    if (!item) {
      const named = nonPrice.filter((x) => NAME_CLS.test(cls(x.el)) && !inCase(x.el) && !CASE_CLS.test(cls(x.el)));
      if (named.length >= 2 && named[0].el !== named[1].el) item = named[0].t + " | " + named[1].t;
      else if (named.length) item = named[0].t;
    }
    if (!item) {
      const im = imgs.filter((i) => !inCase(i) && (i.alt || i.title || "").length > 2)
        .sort((a, b) => b.width * b.height - a.width * a.height)[0];
      if (im) item = im.alt || im.title;
    }
    // редкость
    let rarity = null;
    const all = [card, ...card.querySelectorAll("*")].slice(0, 60);
    for (const e of all) {
      const r = e.getAttribute && (e.getAttribute("data-rarity") || e.getAttribute("data-quality"));
      if (r) { rarity = r; break; }
    }
    if (!rarity) {
      outer: for (const e of all) {
        for (const c of (e.getAttribute("class") || "").toLowerCase().split(/\s+/)) {
          const toks = c.split(/[-_]+/);
          for (const w of RARITY_WORDS) {
            if (toks.includes(w) || c === w || c.endsWith("-" + w) || c.endsWith("_" + w) || (w === "mil-spec" && c.includes("mil-spec"))) { rarity = w; break outer; }
          }
        }
      }
    }
    if (!rarity) {
      outer2: for (const e of all) {
        const cs = getComputedStyle(e);
        for (const v of [cs.color, cs.backgroundColor, cs.borderTopColor, cs.borderBottomColor, cs.borderLeftColor]) {
          const m = (v || "").match(/rgba?\((\d+),\s*(\d+),\s*(\d+)/);
          if (m && RARITY_COLORS[`${m[1]},${m[2]},${m[3]}`]) { rarity = RARITY_COLORS[`${m[1]},${m[2]},${m[3]}`]; break outer2; }
        }
      }
    }
    // тип события
    let kind = null;
    const hay = (cls(card) + " " + [...card.querySelectorAll("[class],[href],[alt]")].slice(0, 60)
      .map((e) => cls(e) + " " + (e.getAttribute("href") || "") + " " + (e.getAttribute("alt") || "")).join(" ")).toLowerCase();
    for (const [w, k] of KIND_WORDS) if (hay.includes(w)) { kind = k; break; }
    if (!kind) kind = kase ? "case" : (CFG.default_kind || "other");
    const uid = card.getAttribute("data-id") || card.getAttribute("data-key") || card.getAttribute("data-drop-id") || null;
    return { item, price, case: kase, rarity, kind, uid };
  }

  const cardsOf = (container) => {
    if (CFG.item) return [...container.querySelectorAll(CFG.item)];
    return [...container.children];
  };
  const fp = (d) => JSON.stringify([d.uid, d.item, d.price, d.case, d.rarity, d.kind]);
  const snapshot = (container) => cardsOf(container).map((c) => extract(c)).filter((d) => d.item);

  const cssPath = (el) => {
    const parts = [];
    for (let e = el; e && e.nodeType === 1 && e !== document.body && parts.length < 6; e = e.parentElement) {
      let p = e.tagName.toLowerCase();
      if (e.id && !/\d{3,}/.test(e.id)) { parts.unshift(p + "#" + e.id); break; }
      const cl = [...e.classList].filter((c) => !/\d{3,}|^(is|has)-|active|hover/.test(c)).slice(0, 2);
      if (cl.length) p += "." + cl.join(".");
      parts.unshift(p);
    }
    return parts.join(" > ");
  };

  let locked = null, prev = [], lastAdd = Date.now(), timer = null, stats = new Map(), lockedAt = 0;

  // Какие карточки новые: сначала по порядку (вставка сверху или снизу), иначе — как мультимножество.
  function newItems(prev, cur) {
    const P = prev.map(fp), C = cur.map(fp);
    if (!P.length) return cur;
    for (let s = 0; s < C.length; s++) {
      const n = Math.min(C.length - s, P.length);
      let ok = true;
      for (let i = 0; ok && i < n; i++) if (C[s + i] !== P[i]) ok = false;
      if (ok) return cur.slice(0, s).concat(C.length - s > P.length ? cur.slice(s + P.length) : []);
    }
    for (let k = 1; k < P.length; k++) {
      const n = Math.min(P.length - k, C.length);
      let ok = true;
      for (let i = 0; ok && i < n; i++) if (C[i] !== P[k + i]) ok = false;
      if (ok) return cur.slice(n);
    }
    const counts = new Map();
    for (const k of P) counts.set(k, (counts.get(k) || 0) + 1);
    return cur.filter((d) => { const k = fp(d); if (counts.get(k)) { counts.set(k, counts.get(k) - 1); return false; } return true; });
  }

  function diffEmit() {
    timer = null;
    if (!locked || !document.contains(locked)) return;
    const cur = snapshot(locked);
    const fresh = newItems(prev, cur);
    for (let i = fresh.length - 1; i >= 0; i--) emit("dom", fresh[i]);  // старые раньше новых
    if (fresh.length) lastAdd = Date.now();
    prev = cur;
  }
  const feedObserver = new MutationObserver(() => { if (!timer) timer = setTimeout(diffEmit, CFG.debounce_ms || 300); });

  function lock(container, why) {
    locked = container;
    lockedAt = Date.now();
    prev = snapshot(container);  // то, что уже было на странице, — история без времени: не шлём
    feedObserver.disconnect();
    feedObserver.observe(container, { childList: true, subtree: true, characterData: true });
    const sample = prev[0] || {};
    emit("dom-status", { state: "locked", why, selector: cssPath(container), visible: prev.length,
      sample_fields: Object.keys(sample).filter((k) => sample[k] != null) });
    setTimeout(() => { if (locked === container) debugDump("лента найдена"); }, 3000);
  }

  // Счётчики для диагностики: куда на странице добавляются элементы (включая пропущенные).
  let dbg = new Map(), perf = { calls: 0, ms: 0, adds: 0, capped: 0 };
  const FINDER_CAP = 80;   // столько новых элементов разбираем за одну пачку изменений: страница не должна тормозить
  const finder = new MutationObserver((muts) => {
    if (locked) return;
    const t0 = performance.now();
    let work = 0;
    perf.calls++;
    for (const m of muts) {
      if (m.type !== "childList" || !(m.target instanceof Element)) continue;
      if (m.target.closest && m.target.closest("#__dp_overlay")) continue;   // собственная панель программы
      for (const n of m.addedNodes) {
        if (n.nodeType !== 1) continue;
        perf.adds++;
        let g = dbg.get(m.target);
        if (!g) { if (dbg.size > 400) continue; g = { adds: 0, good: 0, skipped: 0, ticks: 0, tick: 0, last: null }; dbg.set(m.target, g); }
        g.adds++;
        if (t0 - g.tick > 250) { g.ticks++; g.tick = t0; }
        g.last = n;
        if (isUserish(n, n)) { g.skipped++; continue; }
        if (++work > FINDER_CAP) { perf.capped++; continue; }
        let s = stats.get(m.target);
        if (!s) { s = { adds: 0, good: 0, ticks: 0, tick: -1e9 }; stats.set(m.target, s); }
        if (t0 - s.tick > 250) { s.ticks++; s.tick = t0; }
        s.adds++;
        const d = extract(n);
        if (d.item && d.price) { s.good++; g.good++; }
      }
    }
    perf.ms += performance.now() - t0;
    let best = null, bestGood = 0;
    for (const [el, s] of stats) {
      if (!document.contains(el)) { stats.delete(el); continue; }
      // лента пополняется раз за разом; блок, нарисованный один раз целиком (окно с предметами, сетка кейсов), — не лента
      if (s.good >= (CFG.min_adds || 3) && s.ticks >= 2 && s.good / s.adds >= 0.5 && s.good > bestGood) { best = el; bestGood = s.good; }
    }
    if (best) lock(best, "auto");
  });

  // Карточки кейсов на странице: ссылка /case/<slug> (или её родитель с одной ссылкой) с ценой.
  // Нужны, чтобы знать цену кейса и проверить, полная ли лента.
  const userishNear = (el, depth) => {
    for (let e = el, i = 0; e && i < depth; e = e.parentElement, i++) {
      if (USERISH.test(cls(e))) return true;
      const href = e.getAttribute && e.getAttribute("href");
      if (href && USER_HREF.test(href)) return true;
    }
    return false;
  };
  function scanCases() {
    const seen = new Map();
    for (const a of document.querySelectorAll("a[href]")) {
      if (seen.size >= 400) break;
      const m = (a.getAttribute("href") || "").match(CASE_HREF);
      if (!m || (locked && locked.contains(a)) || userishNear(a, 4)) continue;
      const slug = decodeURIComponent(m[2]).toLowerCase().replace(/\.html?$/, "");
      if (seen.has(slug)) continue;
      let card = a, texts = textsOf(a), pr = texts.filter(pricey);
      const parent = a.parentElement;
      if (!pr.length && parent && parent.querySelectorAll("a[href]").length === 1) {
        card = parent; texts = textsOf(card); pr = texts.filter(pricey);
      }
      if (!pr.length) continue;
      const img = card.querySelector("img");
      const named = texts.find((x) => !isNumText(x.t) && NAME_CLS.test(cls(x.el)) && x.t.length >= 2)
        || texts.find((x) => !isNumText(x.t) && x.t.length >= 2);
      const alt = img ? (img.getAttribute("alt") || img.getAttribute("title") || null) : null;
      const name = a.getAttribute("data-title") || a.getAttribute("title") || (named && named.t) || alt || slug;
      seen.set(slug, { slug, name, alt, price: pr[pr.length - 1].t });  // последняя цена — текущая
    }
    return [...seen.values()];
  }
  let lastCards = "";
  function emitCases() {
    try {
      const cards = scanCases();
      window.__dpCards = (window.__dpCards || []).filter((c) => !cards.some((n) => n.slug === c.slug)).concat(cards);
      const key = JSON.stringify(cards);
      if (cards.length && key !== lastCards) { lastCards = key; emit("dom-cases", { cards }); }
    } catch (e) { }
  }

  // Состав кейса: на странице /case/<slug> ищем родителя с повторяющимися карточками «картинка + цена».
  // Карточки со ссылкой на другой кейс (карусель «другие кейсы») и сама лента дропов не считаются.
  const CHANCE_RE = /^(\d{1,2}(?:[.,]\d+)?|100)\s*%$/;
  function scanContents() {
    const m = location.pathname.match(CASE_HREF);
    if (!m) return null;
    const groups = new Map();
    for (const img of document.querySelectorAll("img")) {
      const alt = (img.getAttribute("alt") || img.getAttribute("title") || "").trim();
      if (alt.length < 3 || (locked && locked.contains(img)) || userishNear(img, 5)) continue;
      // поднимаемся до карточки: первый предок, где есть цена
      let unit = img.parentElement, hit = null;
      for (let i = 0; unit && i < 5; i++, unit = unit.parentElement) {
        if (unit.querySelectorAll("img").length > 2) break;
        const texts = textsOf(unit);
        const price = unit.getAttribute("data-price") || ((texts.find(pricey) || {}).t);
        if (price) { hit = { unit, texts, price, alt }; break; }
      }
      if (!hit || !hit.unit.parentElement) continue;
      if ([hit.unit, ...hit.unit.querySelectorAll("a[href]")].some((a) => CASE_HREF.test((a.getAttribute && a.getAttribute("href")) || ""))) continue;
      const g = groups.get(hit.unit.parentElement) || [];
      if (!g.some((x) => x.unit === hit.unit)) g.push(hit);
      groups.set(hit.unit.parentElement, g);
    }
    let best = null;
    for (const g of groups.values()) if (g.length >= 4 && (!best || g.length > best.length)) best = g;
    if (!best) return null;
    const items = best.slice(0, 300).map((x) => {
      const d = extract(x.unit);
      const pipe = x.texts.find((t) => / \| /.test(t.t));
      const ch = x.texts.find((t) => CHANCE_RE.test(t.t));
      return { name: (/ \| /.test(x.alt) || !pipe ? x.alt : pipe.t), price: x.price, rarity: d.rarity,
        chance: ch ? ch.t : null };
    });
    const h1 = document.querySelector("h1");
    const title = ((h1 && h1.textContent) || "").replace(/[«»"]/g, " ").replace(/\s+/g, " ").trim()
      || decodeURIComponent(m[2]).replace(/\.html?$/, "");
    const slug = decodeURIComponent(m[2]).toLowerCase().replace(/\.html?$/, "");
    // цена кейса с кнопки «Открыть за …» (только одиночное открытие, без x2/x5)
    let price = null;
    for (const b of document.querySelectorAll("button, a, [class*=open], [class*=btn]")) {
      const t = (b.textContent || "").replace(/\s+/g, " ").trim();
      if (t.length > 40 || !/(открыть|open)/i.test(t) || /(x|х|×)\s*\d|\d\s*(x|х|×)\b|раз/i.test(t)) continue;
      const pm = t.match(/(\d[\d\s\u00a0.,]*)\s*(₽|руб|\$|€|₸|₴)/i) || t.match(/(₽|\$|€)\s*(\d[\d\s\u00a0.,]*)/);
      if (pm) { price = pm[0]; break; }
    }
    return { title: title.slice(0, 120), slug, path: location.pathname, price, items };
  }
  let lastContents = "";
  function emitContents() {
    try {
      const c = scanContents();
      if (!c) return;
      const key = JSON.stringify(c);
      if (key !== lastContents) { lastContents = key; emit("dom-contents", c); }
    } catch (e) { }
  }

  // ---------- диагностика: что программа видит на странице ----------
  // Пишется только строение: теги, классы, адреса картинок без хвостов. Текст не сохраняется: вместо него длина
  // и признаки (есть ли « | », цифры). Целиком остаются только числа с ценой. Ники в снимок не попадают.
  const shape = (t) => {
    t = (t || "").replace(/\s+/g, " ").trim();
    if (!t) return null;
    if (isNumText(t) && t.length <= 24) return JSON.stringify(t);
    return "‹" + t.length + (/ \| /.test(t) ? ", «|»" : "") + (t.startsWith("★") ? ", ★" : "") + (/\d/.test(t) ? ", цифры" : "")
      + (CUR_RE.test(t) ? ", валюта" : "") + "›";
  };
  const maskUrl = (u) => {
    if (!u) return null;
    if (/^data:/i.test(u)) return "data:…";
    try {
      const x = new URL(u, location.href);
      const segs = x.pathname.split("/").filter(Boolean);
      const head = segs.slice(0, 2).map((p) => p.replace(/\d{4,}/g, "#").slice(0, 24)).join("/");
      const ext = (segs.length > 2 && /\.[a-z0-9]{2,5}$/i.test(x.pathname)) ? x.pathname.match(/\.[a-z0-9]{2,5}$/i)[0] : "";
      return (x.host === location.host ? "" : x.host) + "/" + head + (segs.length > 2 ? "/…" + ext : "");
    } catch (e) { return "‹адрес›"; }
  };
  const maskHref = (h) => {
    if (!h) return null;
    const m = h.match(CASE_HREF);
    if (m) return h.split(/[?#]/)[0].slice(0, 60);          // адрес кейса — не личные данные
    try {
      const x = new URL(h, location.href);
      const seg = x.pathname.split("/").filter(Boolean)[0] || "";
      return (x.host === location.host ? "" : x.host) + "/" + seg.replace(/\d{4,}/g, "#").slice(0, 24) + (x.pathname.split("/").filter(Boolean).length > 1 ? "/…" : "");
    } catch (e) { return "‹ссылка›"; }
  };
  const SAFE_VAL = /^[a-zа-я_-]{1,24}$/i;
  function outline(el, depth, budget, out) {
    if (!el || el.nodeType !== 1 || budget.n <= 0 || depth > 6) return out;
    budget.n--;
    let line = "  ".repeat(depth) + el.tagName.toLowerCase();
    if (el.id) line += "#" + el.id.replace(/\d{3,}/g, "#").slice(0, 30);
    const c = (el.getAttribute("class") || "").trim().replace(/\s+/g, ".");
    if (c) line += "." + c.slice(0, 90);
    for (const a of el.attributes) {
      const k = a.name, v = a.value || "";
      if (k === "class" || k === "id" || k === "style") continue;
      if (k === "src" || k === "data-src" || k === "srcset") line += " " + k + "=" + maskUrl(v.split(/[ ,]/)[0]);
      else if (k === "href") line += " href=" + maskHref(v);
      else if (k === "alt" || k === "title" || k === "aria-label") { const sh = shape(v); if (sh) line += " " + k + "=" + sh; }
      else if (k.startsWith("data-")) line += " " + k + "=" + (SAFE_VAL.test(v) || (/(price|cost|sum|rarity|quality|type|kind|color)/i.test(k) && v.length <= 24) ? v : "‹" + v.length + "›");
    }
    let cs = null;
    try { cs = getComputedStyle(el); } catch (e) { }
    if (cs) {
      if (cs.display === "none" || cs.visibility === "hidden") line += " [скрыт]";
      if (cs.backgroundImage && cs.backgroundImage !== "none") {
        const m = cs.backgroundImage.match(/url\(["']?([^"')]+)/);
        line += " bg=" + (m ? maskUrl(m[1]) : "градиент");
      }
      for (const v of [cs.color, cs.backgroundColor, cs.borderTopColor, cs.borderBottomColor, cs.borderLeftColor]) {
        const m = (v || "").match(/rgba?\((\d+),\s*(\d+),\s*(\d+)/);
        if (m && RARITY_COLORS[`${m[1]},${m[2]},${m[3]}`]) { line += " [цвет:" + RARITY_COLORS[`${m[1]},${m[2]},${m[3]}`] + "]"; break; }
      }
    }
    if (USERISH.test(cls(el)) || USER_HREF.test(el.getAttribute("href") || "")) { out.push(line + " [игрок: внутрь не смотрю]"); return out; }
    const own = [...el.childNodes].filter((n) => n.nodeType === 3).map((n) => n.textContent).join(" ");
    const sh = shape(own);
    if (sh) line += " " + sh;
    out.push(line.slice(0, 260));
    for (const k of el.children) outline(k, depth + 1, budget, out);
    return out;
  }
  const parsedShape = (el) => {
    try {
      const d = extract(el);
      return { item: shape(d.item), price: d.price, case: shape(d.case), rarity: d.rarity, kind: d.kind, uid: d.uid ? "есть" : null };
    } catch (e) { return { error: String(e).slice(0, 80) }; }
  };
  const rectOf = (el) => { const r = el.getBoundingClientRect(); return [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)].join(","); };
  const startedAt = Date.now();
  function debugDump(why) {
    const parents = [...dbg].filter(([el]) => document.contains(el) && !(el.closest && el.closest("#__dp_overlay")))
      .sort((a, b) => b[1].ticks - a[1].ticks || b[1].adds - a[1].adds).slice(0, 5)
      .map(([el, g]) => {
        const smp = g.last && document.contains(g.last) ? g.last : el.firstElementChild;
        return { path: cssPath(el), adds: g.adds, ticks: g.ticks, good: g.good, skipped: g.skipped, kids: el.children.length,
          rect: rectOf(el), parsed: smp ? parsedShape(smp) : null, sample: smp ? outline(smp, 0, { n: 24 }, []) : [] };
      });
    // Ряды одинаковых карточек с картинками: лента может стоять, если прямо сейчас никто ничего не открывает.
    const rows = [];
    let seen = 0;
    for (const el of document.querySelectorAll("div, ul, ol, section")) {
      if (++seen > 6000) break;
      const n = el.childElementCount;
      if (n < 6 || n > 150 || (el.closest && el.closest("#__dp_overlay"))) continue;
      const sig = new Map();
      for (const k of el.children) { const key = k.tagName + "." + (k.classList[0] || ""); sig.set(key, (sig.get(key) || 0) + 1); }
      const top = Math.max(...sig.values());
      if (top / n < 0.8) continue;
      let pics = 0;
      for (const k of [...el.children].slice(0, 12)) if (k.querySelector("img, picture, [style*=background]")) pics++;
      if (pics < Math.min(n, 12) * 0.6) continue;
      rows.push({ el, n });
    }
    rows.sort((a, b) => b.n - a.n);
    const repeats = rows.slice(0, 6).map(({ el, n }) => ({ path: cssPath(el), kids: n, rect: rectOf(el),
      locked: el === locked, parsed: parsedShape(el.firstElementChild), sample: outline(el.firstElementChild, 0, { n: 22 }, []) }));
    let shadow = 0, all = 0;
    for (const e of document.querySelectorAll("*")) { if (++all > 8000) break; if (e.shadowRoot) shadow++; }
    emit("dom-debug", {
      why, at_s: Math.round((Date.now() - startedAt) / 1000), page: location.host + location.pathname.replace(/\d{4,}/g, "#"),
      state: locked ? "locked" : "searching", locked: locked ? cssPath(locked) : null,
      locked_cards: locked ? cardsOf(locked).length : 0, config: { container: CFG.container || null, item: CFG.item || null, fields: CFG.fields || {} },
      elements: all, iframes: [...document.querySelectorAll("iframe")].slice(0, 6).map((f) => maskUrl(f.getAttribute("src") || "")),
      canvases: document.querySelectorAll("canvas").length, shadow_roots: shadow,
      finder: { calls: perf.calls, ms: Math.round(perf.ms), adds: perf.adds, capped: perf.capped, parents: dbg.size },
      window: innerWidth + "x" + innerHeight, parents, repeats,
    });
  }

  // Пользуется ли человек окном: по этому программа решает, можно ли перезагрузить страницу.
  let lastInput = Date.now();
  for (const ev of ["pointerdown", "keydown", "wheel", "mousemove", "touchstart"]) {
    window.addEventListener(ev, () => { lastInput = Date.now(); }, { capture: true, passive: true });
  }

  let gen = 0;
  function tryLock(g) {
    if (g !== gen || locked) return;
    let c = null;
    try { c = document.querySelector(CFG.container); } catch (e) { emit("dom-status", { state: "bad-selector", selector: CFG.container }); return; }
    if (c) lock(c, "selector"); else setTimeout(() => tryLock(g), 1000);
  }
  function search() {
    gen++;
    locked = null; prev = []; stats = new Map();
    feedObserver.disconnect(); finder.disconnect();
    if (CFG.container) tryLock(gen);
    else finder.observe(document.body, { childList: true, subtree: true });
  }
  // Новые настройки из файла сайта (container / item / fields) применяются без перезагрузки страницы.
  window.__dpReconfigure = (json) => {
    try { CFG = Object.assign({}, CFG, JSON.parse(json)); } catch (e) { return false; }
    if (document.body) { search(); setTimeout(() => debugDump("настройки"), 4000); }
    return true;
  };

  let lastDump = 0;
  function start() {
    if (!document.body) return setTimeout(start, 200);
    search();
    setTimeout(emitCases, 3000);
    setInterval(emitContents, 4000);
    setTimeout(() => { lastDump = Date.now(); debugDump("старт"); }, CFG.debug_first_ms || 20000);
    setInterval(() => {
      emitCases();
      if (locked && !document.contains(locked)) {  // компонент ленты перерисован целиком — ищем заново
        emit("dom-status", { state: "lost" });
        search();
      }
      emit("dom-status", { state: locked ? "watching" : "searching", idle_s: Math.round((Date.now() - lastAdd) / 1000),
        visible: locked ? cardsOf(locked).length : 0, path: location.pathname,
        input_s: Math.round((Date.now() - lastInput) / 1000), focused: document.hasFocus(),
        shown: document.visibilityState === "visible" });
      // снимок строения: чаще, пока лента не найдена
      const every = (locked ? 600000 : 60000);
      if (lastDump && Date.now() - lastDump >= (CFG.debug_every_ms || every)) { lastDump = Date.now(); debugDump(locked ? "лента читается" : "лента не найдена"); }
    }, CFG.status_ms || 30000);
  }
  // Свежие настройки берутся у программы при каждой загрузке страницы (файл сайта могли поправить).
  let booted = false;
  const boot = () => { if (!booted) { booted = true; start(); } };
  try {
    Promise.resolve(window.__dp_cfg ? window.__dp_cfg() : null)
      .then((json) => { if (json) CFG = Object.assign({}, CFG, JSON.parse(json)); })
      .catch(() => { }).then(boot);
  } catch (e) { boot(); }
  setTimeout(boot, 1500);
})();
