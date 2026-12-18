// HeadLessDROP — окно приложения. Данные берёт только с локального сервера программы.
"use strict";

const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = (v) => String(v == null ? "" : v).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmtNum = (v, d = 0) => v == null ? "—" : Number(v).toLocaleString("ru-RU", { minimumFractionDigits: d, maximumFractionDigits: d });
const money = (v, cur = "₽") => v == null ? "—" : `${fmtNum(v, Math.abs(v) < 100 && v % 1 ? 2 : 0)}\u00a0${cur || ""}`.trim();
const pct = (x, d = 1) => {
  if (x == null) return "—";
  const v = x * 100;
  if (v > 0 && v < 0.1) return "<0,1%";
  return `${fmtNum(v, d)}%`;
};
const timesWord = (n) => (n >= 2 && n <= 4 ? "раза" : "раз");
const oneIn = (p) => {
  if (!p || p <= 0) return "почти никогда";
  if (p >= 0.95) return "почти всегда";
  if (p >= 0.3) { const n = Math.floor(p * 10 + 0.5); return `${n} ${timesWord(n)} из 10`; }
  return `1 раз из ${Math.floor(1 / p + 0.5)}`;
};
// крупное число на шкале: от 1 до 100
const bigPct = (x) => x == null ? "—" : x > 0 && x < 0.01 ? "<1%" : `${fmtNum(x * 100, 0)}%`;

// ---------- подпись под процентом ----------
// Оценку считает программа (verdict.py): здесь она только показывается.
function setChip(el, v) {
  if (!v || !v.label) { el.hidden = true; return; }
  el.hidden = false;
  el.textContent = v.label;
  el.title = v.why || "";
  if (v.level) el.dataset.level = v.level; else delete el.dataset.level;
}
const chipHtml = (v) => !v || !v.label ? "" :
  `<span class="chip chip-sm"${v.level ? ` data-level="${esc(v.level)}"` : ""} title="${esc(v.why || "")}">${esc(v.label)}</span>`;
const KIND = { case: "кейс", upgrade: "апгрейд", contract: "контракт", battle: "батл", other: "другое" };
const RAR = {
  consumer: "--r-consumer", industrial: "--r-industrial", "mil-spec": "--r-milspec", milspec: "--r-milspec",
  restricted: "--r-restricted", classified: "--r-classified", covert: "--r-covert", extraordinary: "--r-gold",
  contraband: "--r-gold", gold: "--r-gold", rare: "--r-gold",
};

// ---------- сеанс ----------
const token = (() => {
  const fromHash = new URLSearchParams(location.hash.slice(1)).get("t");
  if (fromHash) { sessionStorage.setItem("hld-t", fromHash); history.replaceState(null, "", "/#home"); }
  return fromHash || sessionStorage.getItem("hld-t") || "";
})();

async function api(path, opts = {}) {
  const res = await fetch(path, {
    method: opts.method || "GET",
    headers: { "X-HLD-Token": token, "Content-Type": "application/json" },
    body: opts.body ? JSON.stringify(opts.body) : undefined,
  });
  let data = {};
  try { data = await res.json(); } catch (e) { /* пусто */ }
  if (res.status === 403 && data.error === "license") { showLogin(data.message); throw new Error("license"); }
  if (!res.ok && !opts.soft) throw Object.assign(new Error(data.error || res.statusText), { data, status: res.status });
  return data;
}

let session = null, state = null, view = "home";
const oddsCache = new Map();

function toast(text) {
  const t = $("#toast");
  t.textContent = text; t.hidden = false;
  clearTimeout(toast._t); toast._t = setTimeout(() => { t.hidden = true; }, 2200);
}

document.addEventListener("click", async (e) => {
  const b = e.target.closest("[data-copy]");
  if (!b) return;
  const text = $(b.dataset.copy).textContent.trim();
  try { await navigator.clipboard.writeText(text); toast("Скопировано"); }
  catch (err) { const r = document.createRange(); r.selectNodeContents($(b.dataset.copy)); getSelection().removeAllRanges(); getSelection().addRange(r); toast("Выделено: нажмите Ctrl+C"); }
});

// ---------- циферблат ----------
const CX = 160, CY = 170, R = 138;
const pt = (v, r = R) => { const a = Math.PI * (1 - v); return [CX + r * Math.cos(a), CY - r * Math.sin(a)]; };
const arc = (a, b, r = R) => {
  const [x1, y1] = pt(a, r), [x2, y2] = pt(b, r);
  return `M${x1.toFixed(2)} ${y1.toFixed(2)} A${r} ${r} 0 0 1 ${x2.toFixed(2)} ${y2.toFixed(2)}`;
};

// ступени оценки на шкале: границы те же, что в verdict.py
const ZONES = [["no", 0, 0.25], ["risk", 0.25, 0.45], ["ok", 0.45, 0.65], ["high", 0.65, 1]];

function drawDial(svg, id) {
  const zones = ZONES.map(([lv, a, b]) =>
    `<path class="zone zone-${lv}" data-zone="${lv}" d="${arc(a + (a ? 0.005 : 0), b - (b < 1 ? 0.005 : 0), R + 12)}"/>`).join("");
  let ticks = "";
  for (let i = 0; i <= 50; i++) {
    const v = i / 50, major = i % 5 === 0;
    const [x1, y1] = pt(v, R - 10), [x2, y2] = pt(v, R - (major ? 24 : 17));
    ticks += `<line class="tick${major ? " major" : ""}" x1="${x1.toFixed(1)}" y1="${y1.toFixed(1)}" x2="${x2.toFixed(1)}" y2="${y2.toFixed(1)}"/>`;
    if (major && i % 10 === 0) {
      const [lx, ly] = pt(v, R - 38);
      ticks += `<text class="lbl" x="${lx.toFixed(1)}" y="${(ly + 4).toFixed(1)}" text-anchor="middle">${i * 2}</text>`;
    }
  }
  svg.innerHTML = `
    <defs><pattern id="hatch-${id}" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
      <rect width="6" height="6" fill="#182733"/><line x1="0" y1="0" x2="0" y2="6" stroke="#8fa3b1" stroke-opacity=".45" stroke-width="2"/></pattern></defs>
    ${zones}
    <path class="track" d="${arc(0, 1)}"/>
    <path class="fill" d=""/>
    <path class="hatch" stroke="url(#hatch-${id})" d=""/>
    <path class="band" d=""/>
    ${ticks}
    <text class="maker" x="${CX}" y="${CY - 46}" text-anchor="middle">HEADLESSDROP</text>
    <g class="needle" style="transform: rotate(-90deg)"><line x1="${CX}" y1="${CY}" x2="${CX}" y2="${CY - R + 20}"/></g>
    <circle class="hub" cx="${CX}" cy="${CY}" r="9"/><circle class="hub-in" cx="${CX}" cy="${CY}" r="3.5"/>`;
}

// mode: estimate (стрелка + интервал), upper (до значения, выше — штриховка), unknown (всё заштриховано), off
// level — ступень оценки (no / risk / ok / high): красит шкалу и подсвечивает её зону
function setDial(svg, { mode, value = 0, lo = null, hi = null, level = null }) {
  const band = $(".band", svg), hatch = $(".hatch", svg), needle = $(".needle", svg), fill = $(".fill", svg);
  const v = Math.max(0, Math.min(1, value || 0));
  const live = mode === "estimate" || mode === "upper";
  svg.classList.toggle("is-off", !live);
  if (live && level) svg.dataset.level = level; else delete svg.dataset.level;
  $$(".zone", svg).forEach((z) => z.classList.toggle("is-on", live && z.dataset.zone === level));
  fill.setAttribute("d", live && v > 0.004 ? arc(0, v) : "");
  band.setAttribute("d", mode === "estimate" && lo != null && hi != null && hi - lo > 0.004 ? arc(Math.max(0, lo), Math.min(1, hi)) : "");
  hatch.setAttribute("d", mode === "unknown" ? arc(0, 1) : mode === "upper" && v < 1 ? arc(v, 1) : "");
  needle.style.transform = `rotate(${(mode === "estimate" || mode === "upper" ? v : 0) * 180 - 90}deg)`;
}

// ---------- лицензия и вход ----------
function showLogin(message) {
  $("#app").hidden = true; $("#boot").hidden = true; $("#login").hidden = false;
  $("#login-hwid").textContent = session ? session.hwid : "…";
  const err = $("#login-error");
  if (message && !/не активирована/.test(message)) { err.textContent = message; err.hidden = false; } else err.hidden = true;
  const d = $(".login-dial");
  if (!d.dataset.ready) { drawDial(d, "login"); d.dataset.ready = "1"; setTimeout(() => setDial(d, { mode: "estimate", value: 0.33, lo: 0.27, hi: 0.39 }), 300); }
  $("#key").focus();
}

$("#login-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const err = $("#login-error"), btn = $("#login-form button[type=submit]");
  btn.disabled = true; err.hidden = true;
  try {
    const r = await api("/api/activate", { method: "POST", body: { key: $("#key").value }, soft: true });
    if (!r.ok) { err.textContent = r.error || "Ключ не подошёл"; err.hidden = false; return; }
    await start();
  } catch (ex) { err.textContent = ex.message; err.hidden = false; }
  finally { btn.disabled = false; }
});

// Водяной знак с именем владельца ключа: еле заметная сетка поверх всего окна, клики проходят сквозь неё.
function watermark(lines) {
  const text = lines.map((l, i) => `<text x="40" y="${170 + i * 24}">${esc(l)}</text>`).join("");
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="540" height="330"><g transform="rotate(-22 270 165)" ` +
    `font-family="Segoe UI,Arial,sans-serif" font-size="16" font-weight="600" fill="#ece6d8" fill-opacity="0.04">${text}</g></svg>`;
  return `url("data:image/svg+xml,${encodeURIComponent(svg)}")`;
}

function renderLicense() {
  const L = session.license || {};
  const until = L.expires ? `до ${new Date(L.expires).toLocaleDateString("ru-RU")}` : "бессрочно";
  const who = L.owner ? "владелец" : L.name;
  $("#rail-license").innerHTML = `<strong>${esc(who)}</strong>${L.owner ? "режим владельца" : `ключ ${esc(until)}`}`;
  $("#wm").style.backgroundImage = watermark([`лицензия: ${who}`, `ID ${session.hwid}`]);
  $("#rail-keys").hidden = !session.owner;
  $("#logout").hidden = !!session.owner;
  const left = L.days_left;
  $("#about-license").innerHTML = `
    <dt>Кому</dt><dd>${esc(who)}</dd>
    <dt>Срок</dt><dd>${esc(until)}${left != null ? `, осталось дней: ${left}` : ""}</dd>
    <dt>Привязка</dt><dd>${L.owner ? "owner.key рядом с программой" : L.bound ? "к этому компьютеру" : "без привязки"}</dd>
    <dt>ID компьютера</dt><dd>${esc(session.hwid)}</dd>
    <dt>Версия</dt><dd>${esc(session.version)}</dd>`;
  $("#about-folder").textContent = `Папка программы: ${session.folder}`;
}

$("#logout").addEventListener("click", async () => {
  if (!confirm("Выйти из ключа? Чтобы вернуться, понадобится ввести его снова.")) return;
  await api("/api/logout", { method: "POST", soft: true });
  session = await api("/api/session");
  showLogin();
});

// ---------- навигация ----------
function go(name) {
  if (name === "odds") name = "chance";   // «Шансы по кейсам» теперь внутри вкладки «Шанс»
  if (name === "keys" && !(session && session.owner)) name = "home";
  if (!$(`#view-${name}`)) name = "home";
  view = name;
  $$(".view").forEach((v) => { v.hidden = v.id !== `view-${name}`; });
  $$(".rail-link").forEach((a) => a.setAttribute("aria-current", a.dataset.view === name ? "page" : "false"));
  document.title = `${$(`#view-${name}`).dataset.title} — HeadLessDROP`;
  if (state) renderState();
  if (name === "chance") { refreshChance(); refreshLive(); }
  if (name === "home") refreshHome();
  if (name === "pick") refreshPick();
  if (name === "value") refreshValue();
}
window.addEventListener("hashchange", () => go(location.hash.slice(1)));

// ---------- состояние сайтов ----------
const STATE_WORD = { stopped: "выключен", starting: "запускается", check: "ждёт проверку", running: "идёт", error: "ошибка" };

// Выбранный сайт: все вкладки считают только по нему, сайты не смешиваются.
let curSite = localStorage.getItem("hld-site") || localStorage.getItem("hld-home-site") || "";

function pickDefaultSite() {
  if (state.sites.some((s) => s.name === curSite)) return;
  curSite = (state.sites.slice().sort((a, b) => b.case_openings - a.case_openings)[0] || {}).name || "";
}

const siteTitle = (name) => ((state && state.sites.find((s) => s.name === name)) || { title: name }).title;

function renderLamps() {
  pickDefaultSite();
  const cur = state.sites.find((s) => s.name === curSite);
  const on = cur && cur.state !== "stopped" && cur.state !== "error";
  const html = `<div class="sitebar" role="tablist" aria-label="Сайт для подсчёта">` + state.sites.map((s) =>
    `<button type="button" role="tab" class="lamp" aria-selected="${s.name === curSite}" data-pick-site="${esc(s.name)}" data-state="${esc(s.state)}" title="${esc(s.message)}"><i></i><b>${esc(s.title)}</b><span>${esc(STATE_WORD[s.state] || s.state)}</span></button>`).join("") +
    `</div>` + (cur ? `<button class="btn btn-sm ${on ? "btn-quiet" : "btn-brass"}" data-site-action="${on ? "stop" : "start"}" data-site="${esc(cur.name)}">${on ? "Остановить" : "Запустить"} ${esc(cur.title)}</button>` : "");
  const box = $("#lamps");
  if (box.dataset.html !== html) { box.innerHTML = html; box.dataset.html = html; }
}

function pickSite(name) {
  if (name === curSite) return;
  curSite = name;
  localStorage.setItem("hld-site", curSite);
  homeCase = "*"; oddsCase = ""; valCase = ""; chShowAll = false;
  $("#odds-case").hidden = true;
  renderLamps();
  if (view === "home") { refreshHome(); refreshUpgrade(); }
  if (view === "chance") { $("#ch-live-num").textContent = "—"; $("#ch-live-chip").hidden = true; refreshChance(); refreshLive(); }
  if (view === "pick") refreshPick();
  if (view === "value") refreshValue();
}

document.addEventListener("click", (e) => {
  const t = e.target.closest("[data-pick-site]");
  if (t) pickSite(t.dataset.pickSite);
});

function renderSites() {
  $("#sites-body").innerHTML = state.sites.map((s) => {
    const on = s.state !== "stopped" && s.state !== "error";
    return `<tr><td><b>${esc(s.title)}</b></td><td>${esc(s.mode)}</td>
      <td><span class="lamp" data-state="${esc(s.state)}"><i></i>${esc(s.message)}</span></td>
      <td class="r">${fmtNum(s.case_openings)}</td>
      <td class="r"><button class="btn btn-sm ${on ? "btn-quiet" : "btn-brass"}" data-site-action="${on ? "stop" : "start"}" data-site="${esc(s.name)}">${on ? "Остановить" : "Запустить"}</button></td></tr>`;
  }).join("");
}

function renderFeed() {
  const rows = state.feed.slice().reverse().slice(0, 80);
  $("#feed-empty").hidden = rows.length > 0;
  $("#feed-count").textContent = rows.length ? `показаны последние ${rows.length}` : "";
  $("#feed-body").innerHTML = rows.map((d) => {
    const c = RAR[(d.rarity || "").toLowerCase()];
    return `<tr><td>${new Date(d.t * 1000).toLocaleTimeString("ru-RU")}</td><td>${esc(d.site)}</td><td>${esc(KIND[d.kind] || d.kind)}</td>
      <td class="r">${money(d.price, d.currency)}</td>
      <td class="item"><span class="rar" ${c ? `style="background: var(${c})"` : ""}></span>${esc(d.item)}</td><td class="item">${esc(d.case || "—")}</td></tr>`;
  }).join("");
}

document.addEventListener("click", async (e) => {
  const b = e.target.closest("[data-site-action]");
  if (!b) return;
  b.disabled = true;
  try {
    const action = b.dataset.siteAction;
    state = await api("/api/sites", { method: "POST", body: { name: b.dataset.site, action } });
    renderState();
    if (action === "start") toast(b.dataset.site === "*" ? "Запускаю. Сайты с проверкой откроются в отдельных окнах"
      : `Запускаю ${siteTitle(b.dataset.site)}. Если сайт откроется в отдельном окне с проверкой, пройдите её там`);
  } catch (ex) { toast(ex.message); }
  finally { b.disabled = false; }
});

function renderState() {
  renderLamps();
  if (view === "feed") { renderSites(); renderFeed(); }
}

async function poll() {
  try { state = await api("/api/state"); renderState(); } catch (e) { /* окно закрывается или нет ключа */ }
}

// ---------- шансы ----------
async function getOdds(site, fresh = false) {
  const hit = oddsCache.get(site);
  if (hit && !fresh && Date.now() - hit.t < 10000) return hit.d;
  const d = await api(`/api/odds?site=${encodeURIComponent(site)}`);
  oddsCache.set(site, { t: Date.now(), d });
  return d;
}

function feedTag(c) {
  if (!c.enough) return `<span class="tag tag-dim">мало данных</span>`;
  if (c.filtered === null) return `<span class="tag tag-mid">нет цены кейса</span>`;
  return c.filtered ? `<span class="tag tag-bad">витрина</span>` : `<span class="tag tag-ok">похожа на полную</span>`;
}

let oddsCase = "";

function renderCaseDetail(d, c) {
  const box = $("#odds-case");
  if (!c) { box.hidden = true; return; }
  const odds = c.filtered === false && c.enough;
  let note = "";
  if (c.filtered) note = `<p class="warn">Это не шансы. ${esc((c.reasons || []).join("; "))}. Ниже — доля предмета в ленте; настоящий шанс дорогих предметов ниже.</p>`;
  else if (!c.enough) note = `<p class="hint">Мало данных: ${c.n} из ${d.min} открытий. Цифры ниже очень неточные.</p>`;
  else if (c.filtered === null) note = `<p class="hint">Цена кейса неизвестна, поэтому нельзя проверить, полная ли лента. Ниже — доля в ленте.</p>`;
  box.innerHTML = `
    <div class="panel-head"><h2>${esc(c.name)}</h2>${chipHtml(c.verdict)}<span class="hint">цена ${money(c.price, d.currency)}, открытий в ленте ${fmtNum(c.n)}</span></div>
    ${note}
    <table class="grid"><thead><tr><th>Предмет</th><th class="r">${odds ? "Выпало" : "В ленте"}</th><th class="r">${odds ? "Шанс" : "Доля в ленте"}</th>
      <th class="r">95% интервал</th><th class="r">Средняя цена</th>${odds ? `<th class="r">Открытий для 50%</th>` : ""}</tr></thead>
    <tbody>${c.items.map((it) => `<tr><td class="item">${esc(it.item)}</td><td class="r">${it.count}</td><td class="r">${pct(it.share, 2)}</td>
      <td class="r">${pct(it.lo, 1)} – ${pct(it.hi, 1)}</td><td class="r">${money(it.avg, d.currency)}</td>${odds ? `<td class="r">${it.n50 ?? "—"}</td>` : ""}</tr>`).join("")}</tbody></table>`;
  box.hidden = false;
}

// ---------- шанс: вся аналитика выбранного сайта ----------
let chance = null, chShowAll = false;
let chMult = Number(localStorage.getItem("hld-ch-mult")) || 2;
const CH_TOP = 12;
const ZONE_WORD = { no: "не стоит", risk: "рискованно", ok: "можно", high: "высокий шанс" };
const ZONE_NOTE = {
  no: "Проигрыш намного вероятнее выигрыша.",
  risk: "Проигрыш чаще выигрыша.",
  ok: "Выигрыш и проигрыш примерно поровну или выигрыш чуть чаще.",
  high: "Выигрыш заметно чаще проигрыша. Проиграть всё равно можно.",
};
const timesTxt = (m) => `×${fmtNum(m, Number.isInteger(m) ? 0 : 1)}`;
const rangePct = (lo, hi) => `≈ ${fmtNum(lo * 100, 0)}–${fmtNum(hi * 100, 0)}%`;
const dayTxt = (t) => new Date(t * 1000).toLocaleDateString("ru-RU", { day: "numeric", month: "long" });
const eventWord = (n) => (n % 10 === 1 && n % 100 !== 11 ? "событие" : n % 10 >= 2 && n % 10 <= 4 && (n % 100 < 12 || n % 100 > 14) ? "события" : "событий");

// Линейная шкала 0–100% из четырёх ступеней. Строится один раз, дальше двигается только отметка.
function setMeter(box, { value = null, lo = null, hi = null, level = null }) {
  if (!box.dataset.ready) {
    box.innerHTML = `<div class="meter-track">` +
      ZONES.map(([lv, a, b]) => `<span class="z z-${lv}" data-zone="${lv}" style="flex:${Math.round((b - a) * 100)}"></span>`).join("") +
      `<span class="meter-band"></span><span class="meter-pin"></span></div><div class="meter-scale">` +
      ZONES.map(([lv, a, b]) => `<span data-zone="${lv}" style="flex:${Math.round((b - a) * 100)}">${ZONE_WORD[lv]}<small>${a ? `от ${Math.round(a * 100)}%` : `до ${Math.round(b * 100)}%`}</small></span>`).join("") + `</div>`;
    box.dataset.ready = "1";
  }
  const on = value != null;
  box.classList.toggle("is-off", !on);
  $$("[data-zone]", box).forEach((z) => z.classList.toggle("is-on", on && z.dataset.zone === level));
  if (!on) return;
  const clamp = (x) => Math.max(0, Math.min(1, x)) * 100;
  $(".meter-pin", box).style.left = `${clamp(value)}%`;
  const band = $(".meter-band", box);
  band.hidden = !(lo != null && hi != null && hi - lo > 0.004);
  if (!band.hidden) { band.style.left = `${clamp(lo)}%`; band.style.width = `${clamp(hi) - clamp(lo)}%`; }
}

const barHtml = (share, level) => `<span class="bar"${level ? ` data-level="${esc(level)}"` : ""}>` +
  (share > 0 ? `<i style="width:${Math.min(100, share * 100).toFixed(1)}%"></i>` : "") + `</span>`;
const smallPct = (x) => x == null ? "—" : x === 0 ? "0%" : pct(x, x < 0.1 ? 1 : 0);
const STATUS_TAG = {
  showcase: `<span class="tag tag-bad" title="в ленте почти одни выигрыши: шанс по ней не посчитать">витрина</span>`,
  little: `<span class="tag tag-dim">мало данных</span>`,
  noprice: `<span class="tag tag-mid">нет цены кейса</span>`,
};

// ---------- шанс сейчас: только лента, раз в секунду ----------
let liveBusy = false;
async function refreshLive() {
  if (view !== "chance" || !curSite || liveBusy || document.hidden) return;
  liveBusy = true;
  const site = curSite;
  try {
    const d = await api(`/api/live?site=${encodeURIComponent(site)}`, { soft: true });
    if (site !== curSite || !d.live) return;
    const L = d.live, num = $("#ch-live-num"), why = (L.verdict && L.verdict.why) || "оценки пока нет";
    num.textContent = L.chance != null ? `${fmtNum(L.chance * 100, 1)}%` : L.reason === "витрина" ? "?" : "—";
    num.classList.toggle("is-unknown", L.chance == null);
    setChip($("#ch-live-chip"), L.verdict);
    $("#ch-live-text").textContent = L.chance != null
      ? `Окупилось ${L.wins} из ${L.opens} открытий в ленте ${d.title} за последние минуты; свежие дропы весят больше. Пересчитывается каждую секунду.`
      : `${why[0].toUpperCase()}${why.slice(1)}. Число появится, когда лента наберётся.`;
  } catch (e) { /* через секунду спросим снова */ } finally { liveBusy = false; }
}

$("#ch-pop").addEventListener("click", () => {
  const url = `/live#t=${encodeURIComponent(token)}&site=${encodeURIComponent(curSite)}`;
  const w = window.open(url, "hld-live", "popup=yes,width=470,height=860,left=60,top=40");
  if (w) w.focus(); else toast("Окно не открылось: браузер запретил новые окна");
});

async function refreshChance() {
  if (!state) return;
  pickDefaultSite();
  if (!curSite) return;
  const site = curSite;
  let d;
  try { d = await api(`/api/chance?site=${encodeURIComponent(site)}`); } catch (e) { if (e.message !== "license") toast(e.message); return; }
  if (site !== curSite) return;
  chance = d;
  renderChance();
}

function renderChance() {
  const d = chance, t = d.title, k = d.data;
  $("#ch-title").textContent = `Шанс на ${t}`;
  $("#ch-sub").textContent = !k.total
    ? `По ${t} пока нет данных. Запустите сайт кнопкой вверху: программа начнёт копить ленту, и через 20–30 минут здесь появится оценка.`
    : `Вся аналитика ${t} в одном месте. В базе ${fmtNum(k.total)} ${eventWord(k.total)} ленты${k.first ? ` с ${dayTxt(k.first)}` : ""}: ` +
      `открытий кейсов — ${fmtNum(k.cases)}, апгрейдов — ${fmtNum(k.upgrades)}.`;
  renderChanceCase(d);
  renderChanceUpgrade(d);
  renderChanceTiers(d);
  renderChanceCases(d);
  renderChanceUpTable(d);
  $("#ch-legend").innerHTML = d.scale.map((z) => `<span class="chip" data-level="${esc(z.level)}">${esc(z.case)}</span>
    <span class="rng">${z.from ? `от ${fmtNum(z.from * 100)}%` : ""}${z.from && z.to < 1 ? " " : ""}${z.to < 1 ? `до ${fmtNum(z.to * 100)}%` : ""}</span>
    <span>${esc(ZONE_NOTE[z.level] || "")} Для апгрейда подпись — «${esc(z.upgrade)}».</span>`).join("");
}

function renderChanceCase(d) {
  const o = d.cases.overall, cur = d.currency, t = d.title, v = o.verdict || null;
  const st = overallState(o, t, cur, d.min), num = $("#ch-case-num"), text = $("#ch-case-text");
  num.textContent = st.kind === "ok" ? bigPct(o.profit) : st.kind === "showcase" ? "?" : "—";
  num.classList.toggle("is-unknown", st.kind !== "ok");
  setChip($("#ch-case-chip"), v);
  $("#ch-case-cap").textContent = `дроп не дешевле кейса, в среднем по ${t}`;
  setMeter($("#ch-case-meter"), st.kind === "ok" ? { value: o.profit, lo: o.profit_lo, hi: o.profit_hi, level: v && v.level } : {});
  const best = d.cases.rows.find((r) => r.name === d.cases.best);
  text.textContent = st.text + (st.kind === "ok" && best && d.cases.rated > 1 ? ` Чаще всего окупается ${best.name}: ${pct(best.profit, 0)} открытий.` : "");
  text.classList.toggle("is-warn", st.kind === "showcase");
  $("#ch-case-facts").innerHTML = overallFacts(o, cur);
}

function chanceRow(d) {
  const rows = d.upgrade.rows;
  return rows.find((r) => r.mult === chMult) || rows.find((r) => r.mult === 2) || rows[0];
}

function renderChanceUpgrade(d) {
  const up = d.upgrade, t = d.title, r = chanceRow(d), approx = r.lo != null;
  $("#ch-mults").innerHTML = up.rows.map((x) =>
    `<button type="button" role="tab" data-ch-mult="${x.mult}" aria-selected="${x.mult === r.mult}">${timesTxt(x.mult)}</button>`).join("");
  const num = $("#ch-up-num"), text = $("#ch-up-text"), m = timesTxt(r.mult);
  num.classList.remove("is-unknown");
  num.textContent = approx ? rangePct(r.lo, r.hi) : `${bigPct(r.chance)}`;
  setChip($("#ch-up-chip"), r.verdict);
  const lv = r.verdict && r.verdict.level;
  setMeter($("#ch-up-meter"), { value: r.chance, lo: r.lo, hi: r.hi, level: lv });
  let src;
  if (approx) {
    $("#ch-up-cap").textContent = `приблизительно, предмет в ${m} дороже ставки`;
    src = "приблизительно, без проверок";
    text.textContent = `Точный шанс по ленте не узнать: в ней видны только выигрыши. Без комиссии апгрейд ${m} заходил бы в ${pct(r.fair, 0)} случаев. ` +
      `Если ${t} оставляет себе до ${fmtNum((1 - up.keep_lo) * 100, 0)}%, шанс — ${fmtNum(r.lo * 100, 0)}–${pct(r.hi, 0)}; подпись стоит по нижней границе. ` +
      "Впишите шанс с сайта один раз в «Подборе», и он станет точным.";
  } else {
    const site = up.source === "site";
    $("#ch-up-cap").textContent = `${site ? "по формуле сайта" : "по вашим проверкам"}, предмет в ${m} дороже ставки`;
    src = site ? "формула сайта" : `ваши проверки: ${up.checks}`;
    text.textContent = `Апгрейд ${m} заходит примерно ${oneIn(r.chance)}. В среднем возвращается ${pct(r.ev, 0)} ставки${site ? " по ценам сайта" : ""}` +
      (r.ev < 1 ? `: ${t} забирает ${pct(r.edge, 1)}.` : ".") +
      (r.verdict && r.verdict.lowered ? " Это мало, поэтому оценка на ступень ниже." : "") +
      (site ? ` Так шанс считает сам ${t}: ставка ÷ цена предмета × ${fmtNum(up.coef, 2)}, но не больше ${pct(up.cap, 0)}.` : "") +
      " Чем дороже предмет относительно ставки, тем реже заходит.";
  }
  $("#ch-up-facts").innerHTML = `
    <dt>Множитель</dt><dd>${m}</dd>
    <dt>Без комиссии шанс был бы</dt><dd>${pct(r.fair, 0)}</dd>
    <dt>Возврат в среднем</dt><dd>${approx ? `${fmtNum(up.keep_lo * 100, 0)}–100% ставки` : `${pct(r.ev, 0)} ставки`}</dd>
    <dt>Попыток на один заход</dt><dd>${r.tries ? `≈ ${fmtNum(r.tries, 1)}` : "—"}</dd>
    <dt>Откуда шанс</dt><dd>${src}</dd>
    <dt>Апгрейдов в ленте</dt><dd>${fmtNum(d.data.upgrades)}</dd>`;
}

function renderChanceTiers(d) {
  const o = d.cases.overall, box = $("#ch-tiers"), note = $("#ch-tiers-note");
  if (o.profit == null || !o.tiers) {
    note.textContent = "";
    box.innerHTML = `<p class="empty">Появится вместе с общим шансом: нужен хотя бы один кейс с полной лентой и ${d.min} открытиями.</p>`;
    return;
  }
  note.textContent = `по ${fmtNum(o.n_priced)} открытиям кейсов с полной лентой`;
  const never = `ни разу за ${fmtNum(o.n_priced)} открытий`;
  const row = (label, share, level) => `<span class="lbl">${label}</span>${barHtml(share, level)}
    <span class="pc">${smallPct(share)}</span><span class="one">${share ? oneIn(share) : never}</span>`;
  box.innerHTML = row("Дроп не дешевле кейса", o.profit, o.verdict && o.verdict.level) +
    d.tiers.map((m) => row(`Дроп в ${m} ${m === "2" ? "раза" : "раз"} дороже кейса`, o.tiers[m])).join("");
}

function renderChanceCases(d) {
  const c = d.cases, cur = d.currency, rows = c.rows, o = c.overall;
  $("#ch-cases-title").textContent = `Кейсы ${d.title} по шансу`;
  $("#ch-cases-note").textContent = rows.length ? `оценено ${c.rated} из ${rows.length}; нажмите на кейс, чтобы увидеть предметы` : "";
  const warn = $("#ch-warn");
  warn.hidden = !o.showcase;
  warn.textContent = o.showcase ? `${o.showcase} ${caseWord(o.showcase)} из ${o.cases_total} — витрина: в ленте почти одни выигрыши, поэтому шанс по ним не посчитать и подписи у них нет.` : "";
  $("#ch-cases-table").hidden = !rows.length;
  const empty = $("#ch-cases-empty");
  empty.hidden = rows.length > 0;
  empty.textContent = `По ${d.title} пока нет открытий кейсов. Запустите сайт кнопкой вверху: кейсы появятся здесь сами.`;
  const shown = chShowAll ? rows : rows.slice(0, CH_TOP);
  if (oddsCase && !shown.some((r) => r.name === oddsCase) && rows.some((r) => r.name === oddsCase)) shown.push(rows.find((r) => r.name === oddsCase));
  $("#ch-cases-body").innerHTML = shown.map((r) => {
    const rated = r.status === "rated", lv = r.verdict && r.verdict.level;
    const tier = (m) => `<td class="r">${rated && r.tiers ? smallPct(r.tiers[m]) : "—"}</td>`;
    return `<tr data-case="${esc(r.name)}" aria-selected="${r.name === oddsCase}">
      <td class="item" title="${esc(r.name)}"><b>${esc(r.name)}</b><span class="sub">${r.price ? money(r.price, cur) : "цена неизвестна"}, открытий ${fmtNum(r.n)}</span></td>
      <td>${rated ? `<span class="barcell">${barHtml(r.profit, lv)}<b>${pct(r.profit, 0)}</b></span>`
        : `<span class="barcell is-unknown">${barHtml(0)}<b>${r.status === "showcase" ? "?" : "—"}</b></span>`}</td>
      ${d.tiers.map(tier).join("")}
      <td class="r">${rated && r.rtp != null ? `${pct(r.rtp, 0)} цены` : "—"}</td>
      <td>${rated ? chipHtml(r.verdict) : (STATUS_TAG[r.status] || "")}</td></tr>`;
  }).join("");
  const more = $("#ch-more");
  more.hidden = rows.length <= CH_TOP;
  more.textContent = chShowAll ? `Показать первые ${CH_TOP}` : `Показать все ${rows.length}`;
  if (oddsCase) showChanceCase();
}

async function showChanceCase() {
  const site = curSite, name = oddsCase;
  let d;
  try { d = await getOdds(site); } catch (e) { return; }
  if (site !== curSite || name !== oddsCase) return;
  renderCaseDetail(d, d.cases.find((c) => c.name === name));
}

function renderChanceUpTable(d) {
  const up = d.upgrade, sel = chanceRow(d);
  $("#ch-up-title").textContent = `Апгрейд на ${d.title} по множителям`;
  $("#ch-up-note").textContent = up.source === "site" ? `по формуле сайта: ставка ÷ цена предмета × ${fmtNum(up.coef, 2)}, не больше ${pct(up.cap, 0)}`
    : up.source === "checks" ? `по вашим проверкам из «Подбора»: ${up.checks}`
    : "приблизительно: одна проверка в «Подборе» сделает шанс точным";
  $("#ch-up-body").innerHTML = up.rows.map((r) => {
    const approx = r.lo != null, lv = r.verdict && r.verdict.level;
    return `<tr data-ch-mult="${r.mult}" aria-selected="${r.mult === sel.mult}">
      <td><b>${timesTxt(r.mult)}</b><span class="sub">ставка 100 ₽, предмет ${fmtNum(100 * r.mult)} ₽</span></td>
      <td><span class="barcell">${barHtml(approx ? r.lo : r.chance, lv)}<b>${approx ? rangePct(r.lo, r.hi) : pct(r.chance, r.chance < 0.1 ? 1 : 0)}</b></span></td>
      <td class="r">${pct(r.fair, r.fair < 0.1 ? 1 : 0)}</td>
      <td class="r">${approx ? `${fmtNum(up.keep_lo * 100, 0)}–100% ставки` : `${pct(r.ev, 0)} ставки`}</td>
      <td class="r">${r.tries ? `≈ ${fmtNum(r.tries, 1)}` : "—"}</td>
      <td>${chipHtml(r.verdict)}</td></tr>`;
  }).join("");
}

document.addEventListener("click", (e) => {
  const m = e.target.closest("[data-ch-mult]");
  if (m && chance) {
    chMult = Number(m.dataset.chMult); localStorage.setItem("hld-ch-mult", chMult);
    renderChanceUpgrade(chance); renderChanceUpTable(chance);
    return;
  }
  const r = e.target.closest("#ch-cases-body tr[data-case]");
  if (r) {
    oddsCase = r.dataset.case;
    $$("#ch-cases-body tr").forEach((x) => x.setAttribute("aria-selected", x === r));
    showChanceCase();
    return;
  }
  if (e.target.closest("#ch-more") && chance) { chShowAll = !chShowAll; renderChanceCases(chance); }
});

// ---------- главная: кейс ----------
// «*» — все кейсы выбранного сайта: общий шанс окупить открытие на этом сайте.
let homeCase = localStorage.getItem("hld-home-case") || "*";

async function refreshHome() {
  if (!state) return;
  pickDefaultSite();
  if (!curSite) return;
  const site = curSite;
  loadFeedItems(site);
  let d;
  try { d = await getOdds(site); } catch (e) { return; }
  if (site !== curSite) return;
  const sel = $("#case-name");
  const cases = d.cases;
  if (homeCase !== "*" && !cases.some((c) => c.name === homeCase)) homeCase = "*";
  const html = `<option value="*"${homeCase === "*" ? " selected" : ""}>Все кейсы ${esc(d.title || site)}</option>` +
    cases.map((c) => `<option value="${esc(c.name)}"${c.name === homeCase ? " selected" : ""}>${esc(c.name)} (${c.n})</option>`).join("");
  if (sel.dataset.html !== html) { sel.innerHTML = html; sel.dataset.html = html; }
  if (homeCase === "*") renderSiteInstrument(d);
  else renderCaseInstrument(d, cases.find((c) => c.name === homeCase));
}

$("#case-name").addEventListener("change", (e) => { homeCase = e.target.value; localStorage.setItem("hld-home-case", homeCase); refreshHome(); });

const caseWord = (n) => (n % 10 === 1 && n % 100 !== 11 ? "кейс" : n % 10 >= 2 && n % 10 <= 4 && (n % 100 < 12 || n % 100 > 14) ? "кейса" : "кейсов");

// Что сказать про общий шанс сайта: число есть, данных нет, витрина, мало данных или нет цен.
function overallState(o, title, cur, min) {
  if (o.profit != null) {
    const diff = o.avg_return - o.avg_price;
    return { kind: "ok", text: `На ${title} открытие окупается примерно ${oneIn(o.profit)}. В среднем кейс возвращает ` +
      `${pct(o.rtp, 0)} цены: ${diff < 0 ? "минус" : "плюс"} ${money(Math.abs(diff), cur)} с открытия.` +
      (o.verdict && o.verdict.lowered ? " Это мало, поэтому оценка на ступень ниже." : "") };
  }
  if (!o.cases_total) return { kind: "none", text: `По ${title} пока нет открытий кейсов. Запустите сайт кнопкой вверху: через 20–30 минут здесь появится оценка.` };
  if (o.showcase && !o.little && !o.no_price) return { kind: "showcase",
    text: `Все кейсы ${title} с данными похожи на витрину: в ленте почти одни выигрыши. Настоящий шанс окупить ниже, и по ленте его не узнать.` };
  if (o.no_price && !o.little) return { kind: "noprice",
    text: "Цены кейсов неизвестны. Откройте главную страницу сайта в его окне: программа прочитает цены с карточек кейсов." };
  return { kind: "little", text: `Мало данных: ни у одного кейса с полной лентой нет ${min} открытий. Оценка появится, когда лента наберёт больше.` };
}

const leftOut = (o) => [o.showcase ? `${o.showcase} — витрина` : "", o.little ? `${o.little} — мало данных` : "",
  o.no_price ? `${o.no_price} — без цены` : ""].filter(Boolean).join(", ");

const overallFacts = (o, cur) => !o.cases_total ? "" : `
    <dt>Посчитано по</dt><dd>${o.cases_used} ${caseWord(o.cases_used)} из ${o.cases_total}</dd>
    <dt>Открытий в расчёте</dt><dd>${fmtNum(o.opens_used)} из ${fmtNum(o.opens_total)}</dd>
    <dt>Средняя цена кейса</dt><dd>${money(o.avg_price, cur)}</dd>
    <dt>Средний дроп</dt><dd>${money(o.avg_return, cur)}</dd>
    <dt>95% интервал</dt><dd>${o.profit != null ? `${pct(o.profit_lo, 0)} – ${pct(o.profit_hi, 0)}` : "—"}</dd>
    <dt>Не вошли</dt><dd>${leftOut(o) || "—"}</dd>`;

function renderSiteInstrument(d) {
  const dial = $("#dial-case"), num = $("#case-num"), cap = $("#case-cap"), verdict = $("#case-verdict"), facts = $("#case-facts");
  const o = d.overall || {}, cur = d.currency, title = d.title || d.site;
  const st = overallState(o, title, cur, d.min), v = o.verdict || null;
  cap.textContent = `шанс окупить открытие на ${title}`;
  verdict.textContent = st.text;
  verdict.classList.toggle("is-warn", st.kind === "showcase");
  num.classList.toggle("is-unknown", st.kind !== "ok");
  num.textContent = st.kind === "ok" ? bigPct(o.profit) : st.kind === "showcase" ? "?" : "—";
  setChip($("#case-chip"), v);
  if (st.kind === "ok") setDial(dial, { mode: "estimate", value: o.profit, lo: o.profit_lo, hi: o.profit_hi, level: v && v.level });
  else setDial(dial, { mode: st.kind === "showcase" ? "unknown" : "off" });
  facts.innerHTML = overallFacts(o, cur);
}

function renderCaseInstrument(d, c) {
  const dial = $("#dial-case"), num = $("#case-num"), cap = $("#case-cap"), verdict = $("#case-verdict"), facts = $("#case-facts");
  verdict.classList.remove("is-warn");
  num.classList.remove("is-unknown");
  setChip($("#case-chip"), c ? c.verdict : null);
  if (!c) {
    setDial(dial, { mode: "off" });
    num.textContent = "—"; num.classList.add("is-unknown");
    cap.textContent = "шанс окупить открытие";
    verdict.textContent = "Пока нет открытий кейсов. Запустите сайты: через 20–30 минут здесь появится оценка.";
    facts.innerHTML = "";
    return;
  }
  const cur = d.currency;
  cap.textContent = "шанс окупить открытие";
  if (c.filtered === false && c.enough) {
    setDial(dial, { mode: "estimate", value: c.profit, lo: c.profit_lo, hi: c.profit_hi, level: c.verdict && c.verdict.level });
    num.textContent = bigPct(c.profit);
    const diff = c.avg != null && c.price ? c.avg - c.price : null;
    verdict.textContent = `Окупается примерно ${oneIn(c.profit)}. ` +
      (c.rtp != null ? `В среднем кейс возвращает ${pct(c.rtp, 0)} цены: ${diff < 0 ? "минус" : "плюс"} ${money(Math.abs(diff), cur)} с открытия.` : "") +
      (c.verdict && c.verdict.lowered ? " Это мало, поэтому оценка на ступень ниже." : "");
  } else if (c.filtered) {
    setDial(dial, { mode: "unknown" });
    num.textContent = "?"; num.classList.add("is-unknown");
    verdict.classList.add("is-warn");
    verdict.textContent = "Лента этого кейса — витрина: в ней почти одни выигрыши. Настоящий шанс окупить ниже, чем в ленте, и по ней его не узнать.";
  } else if (!c.enough) {
    setDial(dial, { mode: "off" });
    num.textContent = "—"; num.classList.add("is-unknown");
    verdict.textContent = `Мало данных: ${c.n} из ${d.min} открытий. Оценка появится, когда лента наберёт больше.`;
  } else {
    setDial(dial, { mode: "off" });
    num.textContent = "—"; num.classList.add("is-unknown");
    verdict.textContent = "Цена кейса неизвестна. Откройте главную страницу сайта в его окне: программа прочитает цены с карточек кейсов.";
  }
  facts.innerHTML = `
    <dt>Цена кейса</dt><dd>${money(c.price, cur)}</dd>
    <dt>Открытий в ленте</dt><dd>${fmtNum(c.n)}</dd>
    <dt>Средний дроп по ленте</dt><dd>${money(c.avg, cur)}${c.rtp != null ? `, ${pct(c.rtp, 0)} цены` : ""}</dd>
    <dt>Дороже цены кейса в ленте</dt><dd>${pct(c.profit, 0)}${c.filtered === false && c.enough ? `, 95%: ${pct(c.profit_lo, 0)} – ${pct(c.profit_hi, 0)}` : ""}</dd>
    <dt>Лента</dt><dd>${feedTag(c)}</dd>`;
}

// ---------- подбор: что открыть и что кинуть в апгрейд (только выбранный сайт) ----------
let pick = null;
let pickItemsSite = "";
const feedPrice = new Map();   // название в нижнем регистре → цена по ленте сайта
const multTxt = (m) => `x${fmtNum(m, Number.isInteger(m) ? 0 : 1)}`;
const signedMoney = (v, cur) => v == null ? "—" : `${v < 0 ? "минус" : "плюс"} ${money(Math.abs(v), cur)}`;
const skippedText = (c) => [c.showcase ? `витрина — ${c.showcase}` : "", c.little ? `мало данных — ${c.little}` : "",
  c.no_price ? `без цены — ${c.no_price}` : ""].filter(Boolean).join(", ");

function pickParams() {
  return { site: curSite, target: $("#pick-target").value.trim(), budget: $("#pick-budget").value.trim() };
}

async function refreshPick() {
  if (!state) return;
  pickDefaultSite();
  if (!curSite) return;
  const site = curSite, p = pickParams(), q = new URLSearchParams({ site });
  if (p.target) q.set("target", p.target);
  if (p.budget) q.set("budget", p.budget);
  let d;
  try { d = await api(`/api/plan?${q}`); } catch (e) { if (e.message !== "license") toast(e.message); return; }
  if (site !== curSite) return;
  pick = d;
  renderPick();
  loadFeedItems(site);
}

async function savePick(change) {
  if (!pick) return false;
  try {
    const d = await api("/api/plan", { method: "POST", body: { ...pickParams(), inventory: pick.inventory, checks: pick.checks, ...change } });
    if (d.site !== curSite) return false;
    pick = d; renderPick();
    return true;
  } catch (e) { toast(e.message); return false; }
}

async function loadFeedItems(site) {
  if (pickItemsSite === site) return;
  pickItemsSite = site;
  try {
    const d = await api(`/api/items?site=${encodeURIComponent(site)}`);
    feedPrice.clear();
    d.items.forEach((x) => feedPrice.set(x.name.toLowerCase(), x.price));
    $("#feed-items").innerHTML = d.items.map((x) => `<option value="${esc(x.name)}"></option>`).join("");
    if (view === "home" && site === curSite) refreshUpgrade();   // названия скинов в апгрейде теперь с ценой
  } catch (e) { pickItemsSite = ""; }
}

function answer(box, label, name, text, kind = "") {
  box.className = `answer${kind ? ` is-${kind}` : ""}`;
  box.innerHTML = (label ? `<span class="answer-label">${esc(label)}</span>` : "") +
    (name ? `<strong class="answer-name">${esc(name)}</strong>` : "") + `<p class="answer-text">${esc(text)}</p>`;
}

function renderPick() {
  const t = pick.title;
  $("#pick-cases-title").textContent = `Какой кейс открыть на ${t}`;
  $("#pick-up-title").textContent = `Апгрейд на ${t}: какой скин кинуть`;
  $("#inv-title").textContent = `Инвентарь на ${t}`;
  $("#chk-title").textContent = `Шанс апгрейда на ${t}`;
  renderPickCases(pick);
  renderPickUpgrade(pick);
}

function renderPickCases(d) {
  const c = d.cases, cur = d.currency, rows = c.rows, box = $("#pick-case-answer");
  $("#pick-cases-table").hidden = !rows.length;
  if (!rows.length) {
    if (!c.total) answer(box, "", "", `По ${d.title} пока нет открытий кейсов. Запустите сайт кнопкой вверху: через 20–30 минут здесь появится рейтинг.`, "dim");
    else if (c.over_budget) answer(box, "", "", "В бюджет не помещается ни один кейс, который можно оценить. Увеличьте бюджет или очистите поле.", "dim");
    else answer(box, "", "", `Ни один кейс ${d.title} пока не оценить (${skippedText(c)}). Лучший кейс по ленте не выбрать.`, c.showcase ? "warn" : "dim");
  } else {
    const b = rows[0];
    let text = `Окупается ${pct(b.profit, 0)} открытий (95%: ${pct(b.lo, 0)} – ${pct(b.hi, 0)}), примерно ${oneIn(b.profit)}. ` +
      `В среднем кейс возвращает ${pct(b.rtp, 0)} цены: ${signedMoney(b.per_open, cur)} с открытия.`;
    if (c.best_rtp && c.best_rtp !== b.name) text += ` Больше всего в среднем возвращает ${c.best_rtp}.`;
    if (rows.length > 1) text += c.sure ? ` Отрыв от ${rows[1].name} надёжный.` : ` Отрыв от ${rows[1].name} в пределах погрешности: по данным они почти равны.`;
    if (rows.every((r) => r.rtp != null && r.rtp < 1)) text += " Все кейсы в минусе: лучший — тот, что теряет меньше.";
    answer(box, "Лучше всего окупается", b.name, text);
  }
  $("#pick-cases-body").innerHTML = rows.map((r, i) => `<tr aria-selected="${i === 0}"><td class="r place">${i + 1}</td>
    <td class="item"><b>${esc(r.name)}</b></td><td class="r">${money(r.price, cur)}</td><td class="r">${pct(r.profit, 0)}</td>
    <td class="r">${pct(r.lo, 0)} – ${pct(r.hi, 0)}</td><td class="r">${pct(r.rtp, 0)}</td><td class="r">${signedMoney(r.per_open, cur)}</td></tr>`).join("");
  const skipped = skippedText(c);
  $("#pick-cases-note").textContent = !c.total ? "" : `Оценено ${rows.length} ${caseWord(rows.length)} из ${c.total}` +
    (skipped ? `; не оцениваются: ${skipped}` : "") + (c.over_budget ? `; дороже бюджета: ${c.over_budget}` : "") +
    ". Рейтинг — по всей накопленной ленте сайта, а не по последним минутам.";
}

function renderPickUpgrade(d) {
  const up = d.upgrade, e = up.edge, cur = d.currency, title = d.title, target = up.target, skins = up.skins;
  const box = $("#pick-up-answer");
  const cand = skins.filter((s) => s.goal);
  const byName = (n) => skins.find((s) => s.name === n);
  if (!skins.length) {
    answer(box, "", "", "Добавьте скины из инвентаря ниже: покажу, какой кинуть и на какой шанс.", "dim");
  } else if (!skins.some((s) => s.price)) {
    answer(box, "", "", "У скинов нет цены: этих предметов нет в ленте сайта. Впишите цену вручную.", "dim");
  } else if (target && !cand.length) {
    answer(box, "", "", `Все скины с ценой стоят не меньше ${money(target, cur)}: апгрейд до этой цены не нужен.`, "dim");
  } else if (target && !e.known) {
    const safe = byName(up.pick_safe);
    answer(box, "Выше всего шанс у", safe.name, `Примерно ${pct(safe.goal.lo, 0)}–${pct(safe.goal.fair, 0)}: без комиссии было бы ${pct(safe.goal.fair, 0)}, ` +
      `а сколько оставляет себе ${title}, по ленте не узнать — в ней видны только выигрыши. Впишите одну проверку ниже, и шанс станет точным.`);
  } else if (e.source === "site") {
    const formula = `Так шанс считает сам ${title}: ставка ÷ цена предмета × ${fmtNum(e.coef, 2)}, но не больше ${pct(e.cap, 0)}.`;
    if (target) {
      const best = byName(up.pick), safe = byName(up.pick_safe);
      let text = `Шанс ${pct(best.goal.chance, 0)} (${multTxt(best.goal.mult)}), примерно ${oneIn(best.goal.chance)}; проиграете — минус ${money(best.price, cur)}. ${formula}`;
      if (safe && safe.name !== best.name && safe.goal.chance > best.goal.chance)
        text += ` Выше всего шанс у ${safe.name} — ${pct(safe.goal.chance, 0)}, но там он упирается в предел ${pct(e.cap, 0)} и часть шанса теряется.`;
      answer(box, `Чтобы получить предмет за ${money(target, cur)}, лучше кинуть`, best.name, text);
    } else {
      answer(box, `На какой шанс кидать на ${title}`, `до ${pct(e.cap, 0)}, от ${multTxt(e.cap_mult)} к ставке`,
        `${formula} При множителе меньше ${multTxt(e.cap_mult)} шанс упирается в предел, и часть его теряется. ` +
        "Любой множитель выше одинаково выгоден: выше шанс — реже проигрыш, но меньше выигрыш. Впишите вверху цену нужного предмета, чтобы выбрать скин под него.");
    }
    box.insertAdjacentHTML("beforeend", `<p class="hint">Цены — по ленте ${esc(title)}. Если на сайте они те же, он покажет этот же шанс. Покажет другой — впишите его в «Шанс апгрейда на сайте», и программа будет считать по вашей проверке.</p>`);
  } else if (target && up.equal) {
    const safe = byName(up.pick_safe), cheap = byName(up.pick_cheap);
    let text = `Шанс ${pct(safe.goal.chance, 0)}, примерно ${oneIn(safe.goal.chance)}; проиграете — минус ${money(safe.price, cur)}. ` +
      `В среднем все скины одинаково невыгодны: сайт забирает ${pct(1 - safe.goal.ev, 0)} ставки при любом шансе.`;
    if (cheap && cheap.name !== safe.name) text += ` Дешевле всего попытка с ${cheap.name}: шанс ${pct(cheap.goal.chance, 0)}, риск ${money(cheap.price, cur)}.`;
    answer(box, `Чтобы получить предмет за ${money(target, cur)}, выше всего шанс у`, safe.name, text);
  } else if (target) {
    const best = byName(up.pick);
    answer(box, `Чтобы получить предмет за ${money(target, cur)}, лучше кинуть`, best.name,
      `Шанс ${pct(best.goal.chance, 0)} (${multTxt(best.goal.mult)}), примерно ${oneIn(best.goal.chance)}. На этом множителе сайт забирает меньше всего: ` +
      `${pct(1 - best.goal.ev, 1)} ставки, в среднем минус ${money(best.goal.loss, cur)} с попытки.`);
  } else if (!e.known) {
    answer(box, "", "", `Точный шанс апгрейда на ${title} по ленте не посчитать: в ней видны только выигрыши. В таблице — приблизительный шанс: от честного (без комиссии) до него же минус 15%. Одна проверка ниже сделает его точным.`, "dim");
  } else if (e.flat) {
    answer(box, "На какой шанс кидать", `На любой: ${title} забирает ${pct(e.min_edge, 0)} при каждом`,
      `Апгрейд в среднем возвращает ${pct(1 - e.min_edge, 0)} стоимости скина, какой шанс ни выбери. Выше шанс — реже проигрыш, но меньше выигрыш. ` +
      "Меньше всего в рублях рискует самый дешёвый скин. Впишите вверху цену нужного предмета, чтобы выбрать скин под него.");
  } else {
    const bm = e.rows.find((r) => r.mult === e.best_mult);
    answer(box, "Кидать на шанс около", `${pct(bm.chance, 0)} (${multTxt(bm.mult)})`,
      `При таком множителе ${title} забирает меньше всего: ${pct(e.min_edge, 1)} ставки, при самом невыгодном — ${pct(e.max_edge, 1)}. ` +
      "В таблице — лучший вариант для каждого скина. Впишите вверху цену нужного предмета, чтобы выбрать скин под него.");
  }
  const bestCase = d.cases.rows[0];
  if (e.known && bestCase && bestCase.rtp != null) {
    box.insertAdjacentHTML("beforeend", `<p class="hint">Для сравнения: лучший кейс на ${esc(title)} возвращает ${pct(bestCase.rtp, 0)} цены, апгрейд — ${pct(1 - e.min_edge, 0)} ставки${e.flat ? "" : " при лучшем шансе"}${e.source === "site" ? " по формуле и ценам сайта" : ""}.</p>`);
  }

  const chosen = target ? (up.pick || up.pick_safe) : null;
  $("#pick-up-table").hidden = !skins.length;
  $("#pick-up-body").innerHTML = skins.map((s) => {
    const name = `<td class="item" title="${esc(s.name)}"><b>${esc(s.name)}</b></td>`;
    if (!s.price) return `<tr>${name}<td class="r">—</td><td colspan="5" class="tag-bad">нет цены: этого предмета нет в ленте, впишите цену в инвентаре</td></tr>`;
    let o = target ? s.goal : s.best, fairOnly = false;
    if (!o && target) return `<tr>${name}<td class="r">${money(s.price, cur)}</td><td colspan="5" class="tag-dim">дороже цели</td></tr>`;
    if (!o) { o = { mult: 2, target: s.price * 2, chance: 0.5, lo: 0.5 * KEEP_LO, loss: null, tries: 2 }; fairOnly = true; }
    if (o.ev == null) fairOnly = true;
    return `<tr aria-selected="${s.name === chosen}">${name}<td class="r">${money(s.price, cur)}${s.own_price ? "" : ` <span class="tag-dim">по ленте</span>`}</td>
      <td class="r">${multTxt(o.mult)}</td><td class="r">${money(o.target, cur)}</td>
      <td class="r">${fairOnly && o.lo != null ? `≈ ${fmtNum(o.lo * 100, 0)}–${pct(o.chance, 0)}` : pct(o.chance, 1)}</td><td class="r">${o.loss != null ? signedMoney(-o.loss, cur) : "—"}</td>
      <td class="r">${o.tries ? `≈ ${fmtNum(o.tries, 1)}` : "—"}</td></tr>`;
  }).join("");

  $("#inv-list").innerHTML = d.inventory.map((it, i) => {
    const s = skins[i] || {};
    const src = it.price != null ? "ваша цена" : s.price ? "по ленте сайта" : "нет в ленте, впишите цену";
    return `<li><span class="nm" title="${esc(it.name)}">${esc(it.name)}</span><span class="pr">${money(s.price, cur)}</span>
      <span class="src${s.price ? "" : " is-warn"}">${src}</span><button class="del" type="button" data-inv-del="${i}">Убрать</button></li>`;
  }).join("") || `<li class="hint">Пока пусто.</li>`;

  $("#chk-list").innerHTML = d.checks.map((c, i) => {
    const r = (c.chance / 100) / Math.min(1, c.stake / c.target);
    return `<li><span class="nm">${money(c.stake, cur)} на ${money(c.target, cur)} (${multTxt(c.target / c.stake)}): шанс ${fmtNum(c.chance, c.chance % 1 ? 1 : 0)}%</span>
      <span class="src">сайт забирает ${pct(1 - r, 1)}</span><button class="del" type="button" data-chk-del="${i}">Убрать</button></li>`;
  }).join("") || `<li class="hint">Проверок пока нет.</li>`;
  $("#edge-facts").innerHTML = e.known ? e.rows.map((r) =>
    `<dt>${multTxt(r.mult)}</dt><dd>шанс ${pct(r.chance, 1)}, ${r.edge < 0 ? `выше честного на ${pct(-r.edge, 1)}` : `сайт забирает ${pct(r.edge, 1)}`}</dd>`).join("") : "";
  $("#chk-hint").textContent = e.source === "site" && !d.checks.length
    ? `Шанс на ${title} программа считает по формуле из кода страницы апгрейда сайта. Если сайт покажет другой шанс, впишите его здесь: дальше программа будет считать по вашим проверкам.`
    : "Лента апгрейдов показывает только выигрыши, поэтому точный шанс по ней не посчитать. Откройте апгрейд на сайте, выберите скин и предмет и впишите, какой шанс показывает сайт. Двух-трёх проверок с разными множителями хватит, чтобы увидеть, при каком шансе сайт забирает меньше.";
  $("#edge-facts").hidden = !e.known;
}

function parseSkinLine(l) {
  let m = l.match(/^(.+?)\s*(?:\t|;|\s[—–-]\s)\s*(\d[\d\s]*(?:[.,]\d+)?)\s*(?:₽|руб\.?|р\.?)?$/i);
  if (!m) m = l.match(/^(.+?)\s+(\d[\d\s]*(?:[.,]\d+)?)\s*(?:₽|руб\.?|р\.?)$/i);
  return m ? { name: m[1].trim(), price: num(m[2]) } : { name: l, price: null };
}

$("#inv-name").addEventListener("input", (e) => {
  const fp = feedPrice.get(e.target.value.trim().toLowerCase());
  $("#inv-price").placeholder = fp != null ? `по ленте ${money(fp)}` : "Цена, ₽";
});

$("#inv-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const name = $("#inv-name").value.trim(), raw = $("#inv-price").value.trim();
  const price = raw ? num(raw) : null;
  if (!name) return;
  if (raw && !price) { toast("Цена — число больше нуля"); return; }
  if (await savePick({ inventory: [...pick.inventory, { name, price }] })) {
    $("#inv-name").value = ""; $("#inv-price").value = ""; $("#inv-price").placeholder = "Цена, ₽"; $("#inv-name").focus();
  }
});

$("#inv-paste-add").addEventListener("click", async () => {
  const lines = $("#inv-paste").value.split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
  if (!lines.length) return;
  if (await savePick({ inventory: [...pick.inventory, ...lines.map(parseSkinLine)] })) {
    $("#inv-paste").value = "";
    toast(`Добавлено скинов: ${lines.length}`);
  }
});

$("#chk-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const stake = num($("#chk-stake").value), target = num($("#chk-target").value), chance = num($("#chk-chance").value);
  if (!stake || !target || !chance) { toast("Впишите ставку, цену предмета и шанс числами"); return; }
  if (await savePick({ checks: [...pick.checks, { stake, target, chance }] })) {
    ["#chk-stake", "#chk-target", "#chk-chance"].forEach((s) => { $(s).value = ""; });
    $("#chk-stake").focus();
  }
});

document.addEventListener("click", (e) => {
  const inv = e.target.closest("[data-inv-del]");
  if (inv && pick) { savePick({ inventory: pick.inventory.filter((_, i) => i !== +inv.dataset.invDel) }); return; }
  const chk = e.target.closest("[data-chk-del]");
  if (chk && pick) savePick({ checks: pick.checks.filter((_, i) => i !== +chk.dataset.chkDel) });
});

["#pick-target", "#pick-budget"].forEach((sel) => $(sel).addEventListener("input", () => {
  clearTimeout(refreshPick._t); refreshPick._t = setTimeout(refreshPick, 450);
}));

// ---------- выгода: какой кейс лучше по ценам предметов внутри (только выбранный сайт) ----------
let val = null, valCase = "", valShowAll = false;
const VAL_TOP = 30;
let valSort = localStorage.getItem("hld-val-sort") || "floor";
const valCrawlAsked = new Set();
const xTxt = (x) => x == null ? "—" : `x${fmtNum(x, x >= 10 ? 0 : 1)}`;
const toCase = (x) => x == null ? "—" : x >= 1 ? xTxt(x) : `${pct(x, 0)} цены`;
const ago = (t) => {
  if (!t) return "";
  const m = Math.round((Date.now() / 1000 - t) / 60);
  if (m < 1) return "только что";
  if (m < 60) return `${m} мин назад`;
  if (m < 1440) return `${Math.round(m / 60)} ч назад`;
  return `${Math.round(m / 1440)} дн назад`;
};
const itemWord = (n) => (n % 10 === 1 && n % 100 !== 11 ? "предмет" : n % 10 >= 2 && n % 10 <= 4 && (n % 100 < 12 || n % 100 > 14) ? "предмета" : "предметов");
// лента — только для сравнения: сколько открытий этого кейса на самом деле окупилось
const feedNote = (r) => r.feed && r.feed.profit != null && r.feed.n >= 30 && r.feed.filtered === false
  ? `По ленте окупилось ${pct(r.feed.profit, 0)} открытий этого кейса (${fmtNum(r.feed.n)} с ценой): дорогие предметы выпадают реже, чем их доля в составе.` : "";

async function refreshValue() {
  if (!state) return;
  pickDefaultSite();
  if (!curSite) return;
  const site = curSite, q = new URLSearchParams({ site, sort: valSort });
  const budget = $("#val-budget").value.trim();
  if (budget) q.set("budget", budget);
  let d;
  try { d = await api(`/api/value?${q}`); } catch (e) { if (e.message !== "license") toast(e.message); return; }
  if (site !== curSite) return;
  val = d;
  // Первый заход на вкладку: составы сайта читаются сами (свежие, моложе 12 часов, не перечитываются).
  if (d.crawl.available && !d.crawl.running && !valCrawlAsked.has(site)) {
    valCrawlAsked.add(site);
    crawlValue(false);
  }
  renderValue();
  clearTimeout(refreshValue._t);
  if (d.crawl.running && view === "value") refreshValue._t = setTimeout(refreshValue, 4000);
}

async function crawlValue(force) {
  const site = curSite;
  try {
    const r = await api("/api/value/crawl", { method: "POST", body: { site, force } });
    if (val && val.site === site) { val.crawl = r.crawl; renderValueStatus(val); }
    clearTimeout(refreshValue._t); refreshValue._t = setTimeout(refreshValue, 1500);
  } catch (e) { toast(e.message); }
}

function renderValueStatus(d) {
  const c = d.crawl, box = $("#val-status");
  let html;
  if (c.available && c.running) {
    const left = Math.max(0, c.total - c.done), mins = Math.ceil(left * 3 / 60);
    html = `<p>Читаю составы кейсов ${esc(d.title)}: ${fmtNum(c.done)} из ${fmtNum(c.total || 0)}. ` +
      `Одна страница раз в 3 секунды${left ? `, осталось около ${mins} мин` : ""}.</p>` +
      `<div class="val-progress" role="progressbar" aria-valuemin="0" aria-valuemax="${c.total || 1}" aria-valuenow="${c.done}"><i style="width:${c.total ? Math.round(c.done / c.total * 100) : 0}%"></i></div>`;
  } else if (c.available) {
    const err = c.message && !/прочитаны/.test(c.message) ? ` ${esc(c.message)}.` : "";
    html = `<p>${d.total ? `Составы ${fmtNum(d.total)} ${caseWord(d.total)} ${esc(d.title)}, обновлены ${ago(d.updated)}.` : `Составы ${esc(d.title)} ещё не прочитаны.`}${err}</p>` +
      `<button class="btn btn-quiet btn-sm" type="button" data-val-crawl>Обновить составы</button>`;
  } else {
    html = `<p>Составы ${esc(d.title)} читаются из окна сайта. ${d.running ? "Откройте" : "Запустите сайт кнопкой вверху и откройте"} в его окне страницы кейсов, которые хотите сравнить: каждый открытый кейс появится здесь сам.` +
      `${d.total ? ` Прочитано: ${fmtNum(d.total)} ${caseWord(d.total)}.` : ""}</p>`;
  }
  if (box.dataset.html !== html) { box.innerHTML = html; box.dataset.html = html; }
}

function renderValue() {
  const d = val, cur = d.currency, rows = d.rows, box = $("#val-answer");
  $("#val-title").textContent = `Выгода по составу на ${d.title}`;
  renderValueStatus(d);
  valSort = d.sort;
  $("#val-sort-ev").hidden = !d.with_odds;
  $$("#val-sort button").forEach((b) => b.setAttribute("aria-selected", b.dataset.sort === d.sort));
  $("#val-sort-wrap").hidden = rows.length < 2;
  $("#val-ev-head").hidden = !d.with_odds;

  if (!rows.length) {
    if (!d.total) answer(box, "", "", d.crawl.running ? "Рейтинг появится, когда прочитаются первые кейсы." :
      d.crawl.available ? "Составы ещё не прочитаны: нажмите «Обновить составы»." : "Пока не прочитан ни один состав. Откройте страницу кейса в окне сайта.", "dim");
    else if (d.over_budget) answer(box, "", "", "В бюджет не помещается ни один кейс. Увеличьте бюджет или очистите поле.", "dim");
    else answer(box, "", "", `У прочитанных кейсов нет цены, поэтому их не с чем сравнить. Цены кейсов программа берёт с карточек на главной странице ${d.title}: откройте её в окне сайта.`, "dim");
  } else {
    const b = rows[0];
    const floorTxt = `Самый дешёвый предмет — ${b.min_item}, ${money(b.min, cur)}: это ${pct(b.floor, 0)} цены кейса ${money(b.price, cur)}.`;
    const aboveTxt = `Дороже кейса ${b.above} из ${b.n} ${itemWord(b.n)}.`;
    let label, text;
    if (d.sort === "ev") {
      label = "Больше всего возвращает по шансам сайта";
      text = `По шансам, которые показывает ${d.title}, кейс в среднем возвращает ${pct(b.ev, 0)} цены, окупается ${pct(b.profit, 0)} открытий, примерно ${oneIn(b.profit)}.` +
        (b.ev < 1 ? " В среднем всё равно минус: лучший — тот, что теряет меньше." : "");
    } else if (d.sort === "above") {
      label = "Больше всего предметов дороже кейса";
      text = `${aboveTxt} Это число предметов, а не шанс: как часто выпадает каждый, сайт не показывает. ${floorTxt}`;
    } else if (d.sort === "top") {
      label = "Самый дорогой предмет внутри";
      text = `${b.top_item} за ${money(b.max, cur)} — ${xTxt(b.top_x)} к цене кейса. Шанс такого предмета сайт не показывает, обычно он очень мал. ${floorTxt}`;
    } else {
      label = "Надёжнее всего по составу";
      text = `${floorTxt} Меньше этого с открытия не потерять. ${aboveTxt} Самый дорогой — ${b.top_item}, ${xTxt(b.top_x)} к цене.` +
        (b.floor < 1 ? " Гарантированного плюса нет: худший дроп дешевле кейса." : "");
    }
    const fn = feedNote(b);
    answer(box, label, b.name, fn ? `${text} ${fn}` : text);
  }

  if (!rows.some((r) => r.name === valCase)) valCase = rows.length ? rows[0].name : "";
  $("#val-table").hidden = !rows.length;
  const shown = valShowAll ? rows : rows.slice(0, VAL_TOP);
  if (!shown.some((r) => r.name === valCase) && rows.some((r) => r.name === valCase)) shown.push(rows.find((r) => r.name === valCase));
  $("#val-body").innerHTML = shown.map((r) => [r, rows.indexOf(r)]).map(([r, i]) => `<tr data-val-case="${esc(r.name)}" aria-selected="${r.name === valCase}">
    <td class="r place">${i + 1}</td><td class="item" title="${esc(r.name)}"><b>${esc(r.name)}</b></td><td class="r">${money(r.price, cur)}</td>
    <td class="r">${pct(r.floor, 0)} цены</td><td class="r">${r.above} из ${r.n}</td><td class="r">${xTxt(r.top_x)}</td>
    ${d.with_odds ? `<td class="r">${r.chances ? `${pct(r.ev, 0)} цены` : "—"}</td>` : ""}</tr>`).join("");
  $("#val-note").textContent = !d.total ? "" : `Сравнено ${rows.length} ${caseWord(rows.length)} из ${d.total}` +
    (d.no_price.length ? `; без цены кейса: ${d.no_price.length}` : "") + (d.over_budget ? `; дороже бюджета: ${d.over_budget}` : "") +
    ". Нажмите на кейс, чтобы увидеть все предметы.";
  const more = $("#val-more");
  more.hidden = rows.length <= VAL_TOP;
  more.textContent = valShowAll ? `Показать первые ${VAL_TOP}` : `Показать все ${rows.length}`;
  loadValueCase();
}

async function loadValueCase() {
  const box = $("#val-case");
  if (!valCase) { box.hidden = true; return; }
  const site = curSite, name = valCase;
  let c;
  try { c = await api(`/api/value/case?${new URLSearchParams({ site, name })}`); } catch (e) { box.hidden = true; return; }
  if (site !== curSite || name !== valCase) return;
  renderValueCase(c);
}

function renderValueCase(c) {
  const box = $("#val-case"), cur = val ? val.currency : "₽", row = val && val.rows.find((r) => r.name === c.name);
  const items = c.items;
  let body = "", marked = false;
  const cols = c.chances ? 4 : 3;
  for (const it of items) {
    if (!marked && c.price && it.price < c.price) {
      marked = true;
      body += `<tr class="val-line"><td colspan="${cols}">цена кейса ${money(c.price, cur)}: выше — дороже кейса, ниже — дешевле</td></tr>`;
    }
    const col = RAR[(it.rarity || "").toLowerCase()];
    body += `<tr class="${c.price && it.price >= c.price ? "is-up" : ""}"><td class="item" title="${esc(it.name)}"><span class="rar" ${col ? `style="background: var(${col})"` : ""}></span>${esc(it.name)}</td>
      <td class="r">${money(it.price, cur)}</td><td class="r">${toCase(it.x)}</td>${c.chances ? `<td class="r">${pct(it.chance, 2)}</td>` : ""}</tr>`;
  }
  const fn = row ? feedNote(row) : "";
  box.innerHTML = `
    <div class="panel-head"><h2>${esc(c.name)}</h2><span class="hint">цена ${money(c.price, cur)}, ${c.n} ${itemWord(c.n)}, состав прочитан ${ago(c.fetched)}${c.source === "window" ? " из окна сайта" : ""}</span></div>
    <dl class="facts val-facts">
      <dt>Худший дроп</dt><dd>${money(c.min, cur)}, ${pct(c.floor, 0)} цены</dd>
      <dt>Лучший дроп</dt><dd>${money(c.max, cur)}, ${xTxt(c.top_x)}</dd>
      <dt>Дороже кейса</dt><dd>${c.above ?? "—"} из ${c.n} ${itemWord(c.n)}</dd>
      ${c.chances ? `<dt>По шансам сайта</dt><dd>возврат ${pct(c.ev, 0)} цены, окупается ${pct(c.profit, 0)}</dd>` : `<dt>Шансы предметов</dt><dd>сайт не показывает</dd>`}
    </dl>
    ${fn ? `<p class="hint val-feed">${esc(fn)}</p>` : ""}
    <table class="grid val-items"><thead><tr><th>Предмет</th><th class="r">Цена</th><th class="r">К цене кейса</th>${c.chances ? `<th class="r">Шанс на сайте</th>` : ""}</tr></thead>
    <tbody>${body}</tbody></table>`;
  box.hidden = false;
}

document.addEventListener("click", (e) => {
  const r = e.target.closest("#val-body tr[data-val-case]");
  if (r) { valCase = r.dataset.valCase; $$("#val-body tr").forEach((x) => x.setAttribute("aria-selected", x === r)); loadValueCase(); return; }
  const s = e.target.closest("#val-sort button[data-sort]");
  if (s) { valSort = s.dataset.sort; localStorage.setItem("hld-val-sort", valSort); valCase = ""; refreshValue(); return; }
  if (e.target.closest("[data-val-crawl]")) crawlValue(true);
  if (e.target.closest("#val-more")) { valShowAll = !valShowAll; renderValue(); }
});

$("#val-budget").addEventListener("input", () => { clearTimeout(refreshValue._t); refreshValue._t = setTimeout(refreshValue, 450); });

// ---------- главная: апгрейд ----------
const num = (s) => { const v = parseFloat(String(s).replace(/\s/g, "").replace(",", ".")); return Number.isFinite(v) ? v : null; };

// Поле апгрейда: число — цена в ₽; название скина — цена по ленте выбранного сайта.
function priceOf(raw) {
  const t = raw.trim();
  if (!t) return { price: null };
  if (/^[\d\s\u00a0.,]+$/.test(t)) return { price: num(t) };
  const fp = feedPrice.get(t.toLowerCase());
  return fp != null ? { price: fp, name: t } : { price: null, name: t, missing: true };
}

const KEEP_LO = 0.85;   // как в программе: без проверок считаем, что сайт оставляет себе до 15%

async function refreshUpgrade() {
  const s = priceOf($("#up-stake").value), t = priceOf($("#up-target").value), chance = num($("#up-chance").value);
  const stake = s.price, target = t.price;
  localStorage.setItem("hld-up", JSON.stringify([$("#up-stake").value, $("#up-target").value, $("#up-chance").value]));
  const dial = $("#dial-up"), n = $("#up-num"), cap = $("#up-cap"), verdict = $("#up-verdict"), facts = $("#up-facts");
  const title = curSite ? siteTitle(curSite) : "сайте";
  n.classList.remove("is-unknown");
  const chip = $("#up-chip");
  const off = (text) => {
    setDial(dial, { mode: "off" });
    setChip(chip, null);
    n.textContent = "—"; n.classList.add("is-unknown");
    cap.textContent = "шанс выиграть апгрейд";
    verdict.textContent = text;
    facts.innerHTML = "";
  };
  if (s.missing || t.missing) return off(`«${(s.missing ? s : t).name}» нет в ленте ${title}: впишите цену числом.`);
  if (!stake || !target) return off("Впишите, что ставите и что хотите получить: цену или название скина. Цену скина программа возьмёт из ленты сайта.");
  if (target <= stake) return off("Предмет должен стоить дороже ставки, иначе апгрейд не нужен.");
  const q = new URLSearchParams({ stake, target });
  if (chance != null) q.set("chance", chance);
  if (curSite) q.set("site", curSite);
  let r;
  try { r = await api(`/api/upgrade?${q}`); } catch (e) { verdict.textContent = e.message; return; }
  const est = r.estimate, mult = `×${fmtNum(r.target / r.stake, 2)}`, lv = r.verdict && r.verdict.level;
  setChip(chip, r.verdict);
  const priced = (x, v) => x.name ? `${esc(x.name)}, ${money(v)} по ленте` : money(v);
  const base = `<dt>Ставка</dt><dd>${priced(s, r.stake)}</dd><dt>Предмет</dt><dd>${priced(t, r.target)}</dd><dt>Множитель</dt><dd>${mult}</dd>`;

  if (est && est.kind === "approx") {
    setDial(dial, { mode: "estimate", value: est.chance, lo: est.lo, hi: est.hi, level: lv });
    n.textContent = `≈ ${fmtNum(est.lo * 100, 0)}–${pct(est.hi, 0)}`;
    cap.textContent = `приблизительный шанс на ${est.title}`;
    verdict.textContent = `Без комиссии шанс был бы ${pct(est.fair, 1)}. Сколько оставляет себе ${est.title}, по ленте не узнать: в ней видны только выигрыши. ` +
      `Если до ${fmtNum((1 - KEEP_LO) * 100, 0)}%, шанс будет ${pct(est.lo, 0)}–${pct(est.hi, 0)}. Подпись поставлена по нижней границе. Впишите шанс с сайта один раз (здесь или в «Подборе»), и программа будет считать точнее.`;
    facts.innerHTML = base + `<dt>Попыток на один выигрыш</dt><dd>≈ ${fmtNum(1 / est.hi, 1)}–${fmtNum(1 / est.lo, 1)}</dd>`;
    return;
  }
  setDial(dial, { mode: "estimate", value: r.chance, level: lv });
  n.textContent = `${est ? "≈ " : ""}${pct(r.chance, r.chance < 0.1 ? 1 : 0)}`;
  const lossTxt = r.ev < 1 ? `В среднем вы теряете ${money(r.loss)} с каждой попытки, это ${pct(1 - r.ev, 1)} ставки.`
    : "По этим ценам апгрейд в среднем не в минус.";
  if (est && est.kind === "site") {
    cap.textContent = `шанс на ${est.title} по формуле сайта`;
    verdict.textContent = `Выигрыш примерно ${oneIn(r.chance)}. Так шанс считает сам ${est.title}: ставка ÷ цена предмета × ${fmtNum(est.coef, 2)}, но не больше ${pct(est.cap, 0)}. ` +
      (est.capped ? `Здесь шанс упирается в предел ${pct(est.cap, 0)}: по формуле было бы ${pct(est.coef * est.fair, 1)}. Выгоднее брать предмет от ×${fmtNum(est.coef / est.cap, 2)} к ставке. ` : "") +
      "Если цены на сайте те же, что в ленте, сайт покажет этот же шанс.";
  } else if (est && est.kind === "checks") {
    cap.textContent = `шанс на ${est.title} по вашим проверкам`;
    verdict.textContent = `Выигрыш примерно ${oneIn(r.chance)}. Шанс посчитан по проверкам, которые вы вписали в «Подборе». ${lossTxt}`;
  } else {
    cap.textContent = "шанс выиграть апгрейд";
    verdict.textContent = `Выигрыш примерно ${oneIn(r.chance)}. ` + (r.ev < 1 ? lossTxt : "По этим цифрам апгрейд в среднем не в минус: проверьте цены, сайты так обычно не делают.");
  }
  facts.innerHTML = base + `
    <dt>Возврат в среднем</dt><dd>${pct(r.ev, 1)} ставки${est && est.kind === "site" ? " по ценам сайта" : ""}</dd>
    <dt>Без комиссии шанс был бы</dt><dd>${pct(r.fair, 1)}</dd>
    <dt>Попыток на один выигрыш</dt><dd>${r.tries_per_win ? `≈ ${fmtNum(r.tries_per_win, 1)}, это ${money(r.tries_per_win * r.stake)} ставок` : "—"}</dd>`;
}

let upTimer = null;
$("#up-form").addEventListener("input", () => { clearTimeout(upTimer); upTimer = setTimeout(refreshUpgrade, 250); });
$("#up-form").addEventListener("submit", (e) => e.preventDefault());

// ---------- ключи ----------
$("#kg-any").addEventListener("change", (e) => { $("#kg-hwid").disabled = e.target.checked; });
$("#keygen-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const err = $("#kg-error");
  err.hidden = true; $("#kg-out").hidden = true;
  const r = await api("/api/keygen", { method: "POST", soft: true, body: {
    name: $("#kg-name").value, hwid: $("#kg-hwid").value, any: $("#kg-any").checked, days: $("#kg-days").value } });
  if (!r.ok) { err.textContent = r.error; err.hidden = false; return; }
  $("#kg-key").textContent = r.key; $("#kg-out").hidden = false;
});

// ---------- проверка ----------
$("#selftest").addEventListener("click", async (e) => {
  const b = e.target, out = $("#selftest-out");
  b.disabled = true; b.textContent = "Проверяю…"; out.hidden = true;
  try { const r = await api("/api/selftest", { method: "POST", soft: true }); out.textContent = r.text || r.error; out.hidden = false; }
  finally { b.disabled = false; b.textContent = "Проверить"; }
});

// ---------- старт ----------
async function start() {
  session = await api("/api/session");
  if (!session.licensed) { showLogin(session.error); return; }
  $("#login").hidden = true; $("#boot").hidden = true; $("#app").hidden = false;
  renderLicense();
  drawDial($("#dial-case"), "case");
  drawDial($("#dial-up"), "up");
  try { const [a, b, c] = JSON.parse(localStorage.getItem("hld-up") || "[]"); $("#up-stake").value = a || ""; $("#up-target").value = b || ""; $("#up-chance").value = c || ""; } catch (e) { /* */ }
  await poll();
  go((location.hash || "#home").slice(1));
  refreshUpgrade();
  clearInterval(start._p); start._p = setInterval(poll, 2000);
  clearInterval(start._l); start._l = setInterval(refreshLive, 1000);
  clearInterval(start._o); start._o = setInterval(() => { if (view === "home") refreshHome(); if (view === "chance") refreshChance(); if (view === "pick") refreshPick(); if (view === "value") refreshValue(); }, 12000);
}

start().catch((e) => { if (e.message !== "license") { $("#boot").innerHTML = `<p class="error">Не удалось связаться с программой: ${esc(e.message)}. Закройте окно и запустите HeadLessDROP снова.</p>`; } });
