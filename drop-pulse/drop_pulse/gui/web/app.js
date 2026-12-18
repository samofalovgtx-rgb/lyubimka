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
const oneIn = (p) => {
  if (!p || p <= 0) return "почти никогда";
  if (p >= 0.95) return "почти всегда";
  if (p >= 0.5) return `${Math.round(p * 10)} раз из 10`;
  return `1 раз из ${Math.round(1 / p)}`;
};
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

function drawDial(svg, id) {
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
      <rect width="6" height="6" fill="#1b2c38"/><line x1="0" y1="0" x2="0" y2="6" stroke="#8fa3b1" stroke-opacity=".45" stroke-width="2"/></pattern></defs>
    <path class="track" d="${arc(0, 1)}"/>
    <path class="hatch" stroke="url(#hatch-${id})" d=""/>
    <path class="band" d=""/>
    ${ticks}
    <text class="maker" x="${CX}" y="${CY - 46}" text-anchor="middle">HEADLESSDROP</text>
    <g class="needle" style="transform: rotate(-90deg)"><line x1="${CX}" y1="${CY}" x2="${CX}" y2="${CY - R + 20}"/></g>
    <circle class="hub" cx="${CX}" cy="${CY}" r="9"/><circle class="hub-in" cx="${CX}" cy="${CY}" r="3.5"/>`;
}

// mode: estimate (стрелка + интервал), upper (до значения, выше — штриховка), unknown (всё заштриховано), off
function setDial(svg, { mode, value = 0, lo = null, hi = null }) {
  const band = $(".band", svg), hatch = $(".hatch", svg), needle = $(".needle", svg);
  const v = Math.max(0, Math.min(1, value || 0));
  svg.classList.toggle("is-off", mode === "unknown" || mode === "off");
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

function renderLicense() {
  const L = session.license || {};
  const until = L.expires ? `до ${new Date(L.expires).toLocaleDateString("ru-RU")}` : "бессрочно";
  const who = L.owner ? "владелец" : L.name;
  $("#rail-license").innerHTML = `<strong>${esc(who)}</strong>${L.owner ? "режим владельца" : `ключ ${esc(until)}`}`;
  $("#licmark").innerHTML = `<b>HeadLessDROP</b><br>лицензия: ${esc(who)}<br>ID ${esc(session.hwid)}`;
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
  if (name === "keys" && !(session && session.owner)) name = "home";
  if (!$(`#view-${name}`)) name = "home";
  view = name;
  $$(".view").forEach((v) => { v.hidden = v.id !== `view-${name}`; });
  $$(".rail-link").forEach((a) => a.setAttribute("aria-current", a.dataset.view === name ? "page" : "false"));
  document.title = `${$(`#view-${name}`).dataset.title} — HeadLessDROP`;
  if (state) renderState();
  if (name === "odds") loadOdds();
  if (name === "home") refreshHome();
}
window.addEventListener("hashchange", () => go(location.hash.slice(1)));

// ---------- состояние сайтов ----------
const STATE_WORD = { stopped: "выключен", starting: "запускается", check: "ждёт проверку", running: "идёт", error: "ошибка" };

// Выбранный сайт: главная и «Шансы по кейсам» считают только по нему.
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
    `<button type="button" role="tab" class="lamp" aria-selected="${s.name === curSite}" data-pick-site="${esc(s.name)}" data-state="${esc(s.state)}" title="${esc(s.message)}"><i></i><b>${esc(s.title)}</b>${esc(STATE_WORD[s.state] || s.state)}</button>`).join("") +
    `</div>` + (cur ? `<button class="btn btn-sm ${on ? "btn-quiet" : "btn-brass"}" data-site-action="${on ? "stop" : "start"}" data-site="${esc(cur.name)}">${on ? "Остановить" : "Запустить"} ${esc(cur.title)}</button>` : "");
  const box = $("#lamps");
  if (box.dataset.html !== html) { box.innerHTML = html; box.dataset.html = html; }
}

function pickSite(name) {
  if (name === curSite) return;
  curSite = name;
  localStorage.setItem("hld-site", curSite);
  homeCase = "*"; oddsCase = "";
  $("#odds-case").hidden = true;
  renderLamps();
  if (view === "home") refreshHome();
  if (view === "odds") loadOdds();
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

async function loadOdds() {
  if (!state) return;
  pickDefaultSite();
  if (!curSite) return;
  const site = curSite;
  $("#odds-title").textContent = `Шансы по кейсам на ${siteTitle(site)}`;
  const d = await getOdds(site);
  if (site !== curSite) return;
  $("#odds-empty").hidden = d.cases.length > 0;
  const warn = $("#odds-warn");
  warn.hidden = !d.bad;
  warn.textContent = d.bad ? `${d.bad} из ${d.checked} проверенных кейсов похожи на витрину: в ленте почти одни выигрыши, поэтому их доли — не шансы.` : "";
  $("#odds-body").innerHTML = d.cases.map((c) => `
    <tr data-case="${esc(c.name)}" aria-selected="${c.name === oddsCase}">
      <td class="item"><b>${esc(c.name)}</b></td><td class="r">${money(c.price, d.currency)}</td><td class="r">${fmtNum(c.n)}</td>
      <td class="r">${c.filtered === false && c.enough ? pct(c.profit, 0) : c.profit != null ? `<span class="tag-dim">${pct(c.profit, 0)} в ленте</span>` : "—"}</td>
      <td class="r">${c.rtp != null ? `${pct(c.rtp, 0)} цены` : money(c.avg, d.currency)}</td><td>${feedTag(c)}</td></tr>`).join("");
  if (oddsCase) renderCaseDetail(d, d.cases.find((c) => c.name === oddsCase));
}

document.addEventListener("click", (e) => {
  const r = e.target.closest("#odds-body tr[data-case]");
  if (r) { oddsCase = r.dataset.case; $$("#odds-body tr").forEach((x) => x.setAttribute("aria-selected", x === r)); getOdds(curSite).then((d) => renderCaseDetail(d, d.cases.find((c) => c.name === oddsCase))); }
});

function renderCaseDetail(d, c) {
  const box = $("#odds-case");
  if (!c) { box.hidden = true; return; }
  const odds = c.filtered === false && c.enough;
  let note = "";
  if (c.filtered) note = `<p class="warn">Это не шансы. ${esc((c.reasons || []).join("; "))}. Ниже — доля предмета в ленте; настоящий шанс дорогих предметов ниже.</p>`;
  else if (!c.enough) note = `<p class="hint">Мало данных: ${c.n} из ${d.min} открытий. Цифры ниже очень неточные.</p>`;
  else if (c.filtered === null) note = `<p class="hint">Цена кейса неизвестна, поэтому нельзя проверить, полная ли лента. Ниже — доля в ленте.</p>`;
  box.innerHTML = `
    <div class="panel-head"><h2>${esc(c.name)}</h2><span class="hint">цена ${money(c.price, d.currency)}, открытий в ленте ${fmtNum(c.n)}</span></div>
    ${note}
    <table class="grid"><thead><tr><th>Предмет</th><th class="r">${odds ? "Выпало" : "В ленте"}</th><th class="r">${odds ? "Шанс" : "Доля в ленте"}</th>
      <th class="r">95% интервал</th><th class="r">Средняя цена</th>${odds ? `<th class="r">Открытий для 50%</th>` : ""}</tr></thead>
    <tbody>${c.items.map((it) => `<tr><td class="item">${esc(it.item)}</td><td class="r">${it.count}</td><td class="r">${pct(it.share, 2)}</td>
      <td class="r">${pct(it.lo, 1)} – ${pct(it.hi, 1)}</td><td class="r">${money(it.avg, d.currency)}</td>${odds ? `<td class="r">${it.n50 ?? "—"}</td>` : ""}</tr>`).join("")}</tbody></table>`;
  box.hidden = false;
}

// ---------- главная: кейс ----------
// «*» — все кейсы выбранного сайта: общий шанс окупить открытие на этом сайте.
let homeCase = localStorage.getItem("hld-home-case") || "*";

async function refreshHome() {
  if (!state) return;
  pickDefaultSite();
  if (!curSite) return;
  const site = curSite;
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

function renderSiteInstrument(d) {
  const dial = $("#dial-case"), num = $("#case-num"), cap = $("#case-cap"), verdict = $("#case-verdict"), facts = $("#case-facts");
  const o = d.overall || {}, cur = d.currency, title = d.title || d.site;
  verdict.classList.remove("is-warn");
  num.classList.remove("is-unknown");
  cap.textContent = `шанс окупить открытие на ${title}`;
  const left = [o.showcase ? `${o.showcase} — витрина` : "", o.little ? `${o.little} — мало данных` : "",
    o.no_price ? `${o.no_price} — без цены` : ""].filter(Boolean).join(", ");
  if (o.profit != null) {
    setDial(dial, { mode: "estimate", value: o.profit, lo: o.profit_lo, hi: o.profit_hi });
    num.textContent = pct(o.profit, 0);
    const diff = o.avg_return - o.avg_price;
    verdict.textContent = `На ${title} открытие окупается примерно ${oneIn(o.profit)}. В среднем кейс возвращает ` +
      `${pct(o.rtp, 0)} цены: ${diff < 0 ? "минус" : "плюс"} ${money(Math.abs(diff), cur)} с открытия.`;
  } else if (!o.cases_total) {
    setDial(dial, { mode: "off" });
    num.textContent = "—"; num.classList.add("is-unknown");
    verdict.textContent = `По ${title} пока нет открытий кейсов. Запустите сайт кнопкой вверху: через 20–30 минут здесь появится оценка.`;
  } else if (o.showcase && !o.little && !o.no_price) {
    setDial(dial, { mode: "unknown" });
    num.textContent = "?"; num.classList.add("is-unknown");
    verdict.classList.add("is-warn");
    verdict.textContent = `Все кейсы ${title} с данными похожи на витрину: в ленте почти одни выигрыши. Настоящий шанс окупить ниже, и по ленте его не узнать.`;
  } else {
    setDial(dial, { mode: "off" });
    num.textContent = "—"; num.classList.add("is-unknown");
    verdict.textContent = o.no_price && !o.little
      ? "Цены кейсов неизвестны. Откройте главную страницу сайта в его окне: программа прочитает цены с карточек кейсов."
      : `Мало данных: ни у одного кейса с полной лентой нет ${d.min} открытий. Оценка появится, когда лента наберёт больше.`;
  }
  facts.innerHTML = !o.cases_total ? "" : `
    <dt>Посчитано по</dt><dd>${o.cases_used} ${caseWord(o.cases_used)} из ${o.cases_total}</dd>
    <dt>Открытий в расчёте</dt><dd>${fmtNum(o.opens_used)} из ${fmtNum(o.opens_total)}</dd>
    <dt>Средняя цена кейса</dt><dd>${money(o.avg_price, cur)}</dd>
    <dt>Средний дроп</dt><dd>${money(o.avg_return, cur)}</dd>
    <dt>95% интервал</dt><dd>${o.profit != null ? `${pct(o.profit_lo, 0)} – ${pct(o.profit_hi, 0)}` : "—"}</dd>
    <dt>Не вошли</dt><dd>${left || "—"}</dd>`;
}

function renderCaseInstrument(d, c) {
  const dial = $("#dial-case"), num = $("#case-num"), cap = $("#case-cap"), verdict = $("#case-verdict"), facts = $("#case-facts");
  verdict.classList.remove("is-warn");
  num.classList.remove("is-unknown");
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
    setDial(dial, { mode: "estimate", value: c.profit, lo: c.profit_lo, hi: c.profit_hi });
    num.textContent = pct(c.profit, 0);
    const diff = c.avg != null && c.price ? c.avg - c.price : null;
    verdict.textContent = `Окупается примерно ${oneIn(c.profit)}. ` +
      (c.rtp != null ? `В среднем кейс возвращает ${pct(c.rtp, 0)} цены: ${diff < 0 ? "минус" : "плюс"} ${money(Math.abs(diff), cur)} с открытия.` : "");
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

// ---------- главная: апгрейд ----------
const num = (s) => { const v = parseFloat(String(s).replace(/\s/g, "").replace(",", ".")); return Number.isFinite(v) ? v : null; };

async function refreshUpgrade() {
  const stake = num($("#up-stake").value), target = num($("#up-target").value), chance = num($("#up-chance").value);
  localStorage.setItem("hld-up", JSON.stringify([$("#up-stake").value, $("#up-target").value, $("#up-chance").value]));
  const dial = $("#dial-up"), n = $("#up-num"), cap = $("#up-cap"), verdict = $("#up-verdict"), facts = $("#up-facts");
  n.classList.remove("is-unknown");
  if (!stake || !target) {
    setDial(dial, { mode: "off" });
    n.textContent = "—"; n.classList.add("is-unknown");
    cap.textContent = "шанс выиграть апгрейд";
    verdict.textContent = "Впишите, сколько ставите и сколько стоит предмет, который хотите получить.";
    facts.innerHTML = "";
    return;
  }
  const q = new URLSearchParams({ stake, target });
  if (chance != null) q.set("chance", chance);
  let r;
  try { r = await api(`/api/upgrade?${q}`); } catch (e) { verdict.textContent = e.message; return; }
  if (r.chance == null) {
    setDial(dial, { mode: "upper", value: r.fair });
    n.textContent = `до ${pct(r.fair, 0)}`;
    cap.textContent = "шанс без комиссии сайта";
    verdict.textContent = `Если бы сайт ничего не брал себе, шанс был бы ${pct(r.fair, 1)}. На сайте он будет ниже: впишите шанс, который показывает сайт.`;
    facts.innerHTML = `<dt>Ставка</dt><dd>${money(r.stake)}</dd><dt>Предмет</dt><dd>${money(r.target)}</dd><dt>Множитель</dt><dd>×${fmtNum(r.target / r.stake, 2)}</dd>`;
    return;
  }
  setDial(dial, { mode: "estimate", value: r.chance });
  n.textContent = pct(r.chance, r.chance < 0.1 ? 1 : 0);
  cap.textContent = "шанс выиграть апгрейд";
  verdict.textContent = `Выигрыш примерно ${oneIn(r.chance)}. ` + (r.ev < 1
    ? `В среднем вы теряете ${money(r.loss)} с каждой попытки, это ${pct(1 - r.ev, 1)} ставки.`
    : `По этим цифрам апгрейд в среднем не в минус: проверьте цены, сайты так обычно не делают.`);
  facts.innerHTML = `
    <dt>Возврат в среднем</dt><dd>${pct(r.ev, 1)} ставки</dd>
    <dt>Без комиссии шанс был бы</dt><dd>${pct(r.fair, 1)}</dd>
    <dt>Сайт оставляет себе</dt><dd>${r.edge != null ? pct(Math.max(0, r.edge), 1) + " шанса" : "—"}</dd>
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
  clearInterval(start._o); start._o = setInterval(() => { if (view === "home") refreshHome(); if (view === "odds") loadOdds(); }, 12000);
}

start().catch((e) => { if (e.message !== "license") { $("#boot").innerHTML = `<p class="error">Не удалось связаться с программой: ${esc(e.message)}. Закройте окно и запустите HeadLessDROP снова.</p>`; } });
