// HeadLessDROP: наблюдатель ленты в странице (только чтение DOM).
// Ставится через add_init_script, переживает перезагрузки. Шлёт в Python:
//   {"event":"dom","data":{item, price, case, rarity, kind, uid}}  — новый дроп
//   {"event":"dom-status","data":{...}}                             — служебное
//   {"event":"dom-cases","data":{cards:[{name, slug, alt, price}]}}  — цены кейсов с карточек на странице
//   {"event":"dom-contents","data":{title, slug, path, price, items:[{name, price, rarity, chance}]}} — состав открытого кейса
// Ники, аватарки и ссылки на профили не читаются: такие элементы пропускаются.
(() => {
  const CFG = __CFG__;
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
    return !/avatar|steamstatic|\/users?\//i.test(s) && !isUserish(i, root);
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
  }

  const finder = new MutationObserver((muts) => {
    if (locked) return;
    for (const m of muts) {
      if (m.type !== "childList" || !(m.target instanceof Element)) continue;
      for (const n of m.addedNodes) {
        if (n.nodeType !== 1 || isUserish(n, n)) continue;
        let s = stats.get(m.target);
        if (!s) { s = { adds: 0, good: 0 }; stats.set(m.target, s); }
        s.adds++;
        const d = extract(n);
        if (d.item && d.price) s.good++;
      }
    }
    let best = null, bestGood = 0;
    for (const [el, s] of stats) {
      if (!document.contains(el)) { stats.delete(el); continue; }
      if (s.good >= (CFG.min_adds || 3) && s.good / s.adds >= 0.5 && s.good > bestGood) { best = el; bestGood = s.good; }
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

  function tryLock() {
    const c = document.querySelector(CFG.container);
    if (c) lock(c, "selector"); else setTimeout(tryLock, 1000);
  }

  function start() {
    if (!document.body) return setTimeout(start, 200);
    if (CFG.container) tryLock();
    else finder.observe(document.body, { childList: true, subtree: true });
    setTimeout(emitCases, 3000);
    setInterval(emitContents, 4000);
    setInterval(() => {
      emitCases();
      if (locked && !document.contains(locked)) {  // компонент ленты перерисован целиком — ищем заново
        locked = null; feedObserver.disconnect(); stats = new Map();
        emit("dom-status", { state: "lost" });
        if (CFG.container) tryLock();
      }
      emit("dom-status", { state: locked ? "watching" : "searching", idle_s: Math.round((Date.now() - lastAdd) / 1000),
        visible: locked ? cardsOf(locked).length : 0, path: location.pathname });
    }, CFG.status_ms || 30000);
  }
  start();
})();
