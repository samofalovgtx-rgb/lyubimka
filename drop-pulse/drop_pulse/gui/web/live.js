// HeadLessDROP — отдельное окно «Шанс сейчас». Раз в секунду спрашивает у программы расчёт по ленте.
"use strict";

const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = (v) => String(v == null ? "" : v).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmtNum = (v, d = 0) => v == null ? "—" : Number(v).toLocaleString("ru-RU", { minimumFractionDigits: d, maximumFractionDigits: d });
const pct = (x, d = 0) => x == null ? "—" : x > 0 && x < 0.001 ? "<0,1%" : `${fmtNum(x * 100, d)}%`;
const money = (v, cur) => v == null ? "—" : `${fmtNum(v, Math.abs(v) < 100 && v % 1 ? 2 : 0)}\u00a0${cur || ""}`.trim();
const timesTxt = (m) => `×${fmtNum(m, Number.isInteger(m) ? 0 : 1)}`;
const plural = (n, one, few, many) => (n % 10 === 1 && n % 100 !== 11 ? one : n % 10 >= 2 && n % 10 <= 4 && (n % 100 < 12 || n % 100 > 14) ? few : many);
const openWord = (n) => plural(n, "открытие", "открытия", "открытий");

const ZONES = [["no", 0, 0.25], ["risk", 0.25, 0.45], ["ok", 0.45, 0.65], ["high", 0.65, 1]];
const ZONE_WORD = { no: "не стоит", risk: "рискованно", ok: "можно", high: "высокий шанс" };
const STATE_WORD = { stopped: "выключен", starting: "запускается", check: "ждёт проверку", running: "идёт", error: "ошибка" };

// ---------- сеанс: ключ запуска приходит в адресе от главного окна ----------
const params = new URLSearchParams(location.hash.slice(1));
const token = (() => {
  const t = params.get("t");
  if (t) sessionStorage.setItem("hld-t", t);
  return t || sessionStorage.getItem("hld-t") || "";
})();
let site = params.get("site") || localStorage.getItem("hld-site") || "";
history.replaceState(null, "", "/live");
let mult = Number(localStorage.getItem("hld-live-mult")) || 2;
let sites = [], last = null, busy = false, lastSeen = 0;

async function api(path) {
  const res = await fetch(path, { headers: { "X-HLD-Token": token } });
  let data = {};
  try { data = await res.json(); } catch (e) { /* пусто */ }
  if (!res.ok) throw Object.assign(new Error(data.error || res.statusText), { status: res.status, data });
  return data;
}

function showError(text) {
  const box = $("#lv-error");
  box.hidden = !text;
  box.textContent = text || "";
}

function setChip(el, v) {
  if (!v || !v.label) { el.hidden = true; return; }
  el.hidden = false;
  el.textContent = v.label;
  el.title = v.why || "";
  if (v.level) el.dataset.level = v.level; else delete el.dataset.level;
}

function setMeter(box, value, level) {
  if (!box.dataset.ready) {
    box.innerHTML = `<div class="meter-track">` +
      ZONES.map(([lv, a, b]) => `<span class="z z-${lv}" data-zone="${lv}" style="flex:${Math.round((b - a) * 100)}"></span>`).join("") +
      `<span class="meter-pin"></span></div><div class="meter-scale">` +
      ZONES.map(([lv, a, b]) => `<span data-zone="${lv}" style="flex:${Math.round((b - a) * 100)}">${ZONE_WORD[lv]}<small>${a ? `от ${Math.round(a * 100)}%` : `до ${Math.round(b * 100)}%`}</small></span>`).join("") + `</div>`;
    box.dataset.ready = "1";
  }
  const on = value != null;
  box.classList.toggle("is-off", !on);
  $$("[data-zone]", box).forEach((z) => z.classList.toggle("is-on", on && z.dataset.zone === level));
  if (on) $(".meter-pin", box).style.left = `${Math.max(0, Math.min(1, value)) * 100}%`;
}

// ---------- сайты ----------
function renderSites() {
  if (!sites.some((s) => s.name === site)) site = (sites.slice().sort((a, b) => b.session_drops - a.session_drops)[0] || {}).name || "";
  const html = sites.map((s) =>
    `<button type="button" role="tab" class="lamp" aria-selected="${s.name === site}" data-site="${esc(s.name)}" data-state="${esc(s.state)}" title="${esc(s.message)}"><i></i><b>${esc(s.title)}</b></button>`).join("");
  const box = $("#lv-sites");
  if (box.dataset.html !== html) { box.innerHTML = html; box.dataset.html = html; }
}

document.addEventListener("click", (e) => {
  const s = e.target.closest("[data-site]");
  if (s && s.dataset.site !== site) {
    site = s.dataset.site;
    localStorage.setItem("hld-site", site);
    last = null; lastSeen = 0;
    renderSites();
    tick();
  }
  const m = e.target.closest("[data-mult]");
  if (m) {
    mult = Number(m.dataset.mult);
    localStorage.setItem("hld-live-mult", String(mult));
    if (last) renderUpgrade(last);
  }
});

// ---------- кейсы: живой шанс по ленте ----------
const NO_NUMBER = {
  "нет открытий": (d) => d.running
    ? `В ленте ${d.title} пока нет открытий кейсов. Число появится, как только они пойдут.`
    : `${d.title} не запущен. Запустите сайт в главном окне HeadLessDROP — программа начнёт читать ленту.`,
  "мало": (d) => `В ленте ${d.title} за последние минуты только ${d.live.opens} ${openWord(d.live.opens)} с известной ценой кейса. Этого мало, чтобы назвать число: подождите, пока лента наберётся.`,
  "нет цен": (d) => `Программа видит открытия на ${d.title}, но ещё не знает цен кейсов, поэтому не может сказать, окупились ли они. Цены читаются с карточек кейсов в окне сайта: откройте там главную страницу с кейсами.`,
  "витрина": (d) => `Лента ${d.title} сейчас похожа на витрину: в ней почти одни удачные дропы. Шанс по такой ленте был бы завышен, поэтому число не показывается.`,
};

function renderCase(d) {
  const L = d.live, num = $("#lv-num"), text = $("#lv-text"), v = L.verdict || null, cur = d.currency;
  document.title = `${L.chance != null ? `${fmtNum(L.chance * 100, 0)}% ` : ""}${d.title} — шанс сейчас`;
  const ok = L.chance != null;
  num.classList.toggle("is-unknown", !ok);
  if (ok) {
    const [whole, frac] = fmtNum(L.chance * 100, 1).split(",");
    num.innerHTML = `${whole}<small>,${frac || "0"}%</small>`;
    num.dataset.level = v && v.level ? v.level : "";
  } else {
    num.textContent = L.reason === "витрина" ? "?" : "—";
    delete num.dataset.level;
  }
  setChip($("#lv-chip"), v);
  setMeter($("#lv-meter"), ok ? L.chance : null, v && v.level);

  const tr = $("#lv-trend");
  tr.hidden = !(ok && L.trend != null);
  if (!tr.hidden) {
    const pp = L.trend * 100, flat = Math.abs(pp) < 0.5;
    tr.dataset.dir = flat ? "flat" : pp > 0 ? "up" : "down";
    tr.textContent = flat ? "как полминуты назад" : `${pp > 0 ? "растёт" : "падает"}: ${pp > 0 ? "+" : "−"}${fmtNum(Math.abs(pp), 1)} п.п. за полминуты`;
  }

  const usual = d.usual && d.usual.profit != null ? d.usual.profit : null;
  if (ok) {
    let cmp = "";
    if (usual != null) {
      const diff = (L.chance - usual) * 100;
      cmp = Math.abs(diff) < 2 ? ` Это как обычно на ${d.title} (${pct(usual)}).`
        : ` Обычно на ${d.title} — ${pct(usual)}: сейчас ${diff > 0 ? "выше" : "ниже"} на ${fmtNum(Math.abs(diff), 0)} п.п.`;
    }
    text.textContent = `Из ${L.opens} ${plural(L.opens, "открытия", "открытий", "открытий")} в ленте за последние минуты окупилось ${L.wins}. Свежие дропы весят больше старых.${cmp}`;
  } else {
    text.textContent = (NO_NUMBER[L.reason] || (() => "Оценки пока нет."))(d);
  }
  text.classList.toggle("is-warn", L.reason === "витрина");

  const mins = Math.round(L.window_s / 60);
  $("#lv-facts").innerHTML = `
    <dt>Открытий за минуту</dt><dd>${fmtNum(L.tempo)}</dd>
    <dt>В расчёте за ${mins} мин</dt><dd>${fmtNum(L.opens)}</dd>
    ${L.showcase ? `<dt>Не в счёт: кейсы-витрины</dt><dd>${fmtNum(L.showcase)}</dd>` : ""}
    ${L.unpriced ? `<dt>Не в счёт: цена кейса неизвестна</dt><dd>${fmtNum(L.unpriced)}</dd>` : ""}
    ${ok && L.rtp != null ? `<dt>Средний дроп к цене кейса</dt><dd>${pct(L.rtp)}</dd>` : ""}
    <dt>Обычно на сайте</dt><dd>${usual != null ? `${pct(usual)} по ${fmtNum(d.usual.n)} ${openWord(d.usual.n)}` : "данных пока мало"}</dd>`;

  const tiers = $("#lv-tiers");
  tiers.hidden = !(ok && L.tiers);
  if (!tiers.hidden) {
    tiers.innerHTML = Object.entries(L.tiers).map(([m, share]) =>
      `<span class="lbl">Дроп в ${esc(m)} раз${Number(m) < 5 ? "а" : ""} дороже кейса</span>` +
      `<span class="bar">${share > 0 ? `<i style="width:${Math.min(100, share * 100).toFixed(1)}%"></i>` : ""}</span><b>${pct(share, share > 0 && share < 0.1 ? 1 : 0)}</b>`).join("");
  }
  const best = $("#lv-best");
  best.hidden = !(L.best && L.best.length);
  if (!best.hidden) {
    best.innerHTML = `<p>Лучшее в ленте за три минуты</p><ul>` + L.best.map((b) =>
      `<li><span title="${esc(b.case || "")}">${esc(b.item)}</span><b>${timesTxt(Math.round(b.mult * 10) / 10)}</b><em>${esc(money(b.price, cur))}</em></li>`).join("") + `</ul>`;
  }
}

// ---------- апгрейд ----------
function renderUpgrade(d) {
  const up = d.upgrade, rows = up.rows || [], L = d.live;
  const r = rows.find((x) => x.mult === mult) || rows.find((x) => x.mult === 2) || rows[0];
  if (!r) return;
  $("#lv-mults").innerHTML = rows.map((x) =>
    `<button type="button" role="tab" data-mult="${x.mult}" aria-selected="${x.mult === r.mult}">${timesTxt(x.mult)}</button>`).join("");
  const approx = r.lo != null, num = $("#lv-up-num"), v = r.verdict || null;
  num.classList.remove("is-unknown");
  num.textContent = approx ? `≈ ${fmtNum(r.lo * 100, 0)}–${fmtNum(r.hi * 100, 0)}%` : `${fmtNum(r.chance * 100, 0)}%`;
  num.dataset.level = v && v.level ? v.level : "";
  setChip($("#lv-up-chip"), v);
  const how = up.source === "site" ? `Так шанс считает сам ${d.title}.` : up.source === "checks" ? "Посчитано по вашим проверкам из «Подбора»." : "Это приблизительная оценка.";
  $("#lv-up-text").textContent = `Шанс захода апгрейда ${timesTxt(r.mult)}. ${how} По ленте его не измерить: в неё попадают только удачные апгрейды, а неудачные — нет.`;
  $("#lv-up-facts").innerHTML = `
    <dt>Удачных апгрейдов в ленте за минуту</dt><dd>${fmtNum(L.ups_1m)}</dd>
    <dt>За пять минут</dt><dd>${fmtNum(L.ups_5m)}</dd>`;
}

// ---------- раз в секунду ----------
function beat(d) {
  const L = d.live, box = $("#lv-beat");
  const fresh = L.last_age != null && L.last_age < 20;
  box.dataset.on = d.running && fresh ? "1" : "0";
  $("#lv-beat-text").textContent = !d.running ? (STATE_WORD[d.state] || d.state)
    : L.last_age == null ? "жду ленту"
      : L.last_age < 2 ? "лента идёт" : `событие ${fmtNum(L.last_age, 0)} с назад`;
  if (d.session_drops !== lastSeen) {
    if (lastSeen) { box.classList.remove("is-hit"); void box.offsetWidth; box.classList.add("is-hit"); }
    lastSeen = d.session_drops;
  }
}

async function tick() {
  if (busy || !site) return;
  busy = true;
  const asked = site;
  try {
    const d = await api(`/api/live?site=${encodeURIComponent(asked)}`);
    if (asked !== site) return;
    last = d;
    showError("");
    renderCase(d);
    renderUpgrade(d);
    beat(d);
    $("#lv-clock").textContent = `пересчитано в ${new Date(d.now * 1000).toLocaleTimeString("ru-RU")}`;
  } catch (e) { explain(e); } finally { busy = false; }
}

function explain(e) {
  showError(e.status === 401 ? "Окно открыто не из программы. Закройте его и нажмите «Отдельное окно» на вкладке «Шанс»."
    : e.status === 403 ? "Нужен ключ: войдите в главном окне HeadLessDROP."
      : e.status === 404 ? "Такого сайта в программе нет."
        : e.status ? e.message
          : "Программа не отвечает. Если вы её закрыли, запустите HeadLessDROP снова и откройте это окно заново.");
}

async function loadSites() {
  try {
    const st = await api("/api/state");
    sites = st.sites || [];
    renderSites();
  } catch (e) { if (!site) explain(e); }
}

function watermark(lines) {
  const text = lines.map((l, i) => `<text x="30" y="${150 + i * 22}">${esc(l)}</text>`).join("");
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="440" height="280"><g transform="rotate(-22 220 140)" ` +
    `font-family="Segoe UI,Arial,sans-serif" font-size="15" font-weight="600" fill="#ece6d8" fill-opacity="0.04">${text}</g></svg>`;
  return `url("data:image/svg+xml,${encodeURIComponent(svg)}")`;
}

async function start() {
  try {
    const s = await api("/api/session");
    const L = s.license || {};
    const who = L.owner ? "владелец" : (L.name || "");
    if (who) {
      $("#wm").style.backgroundImage = watermark([`лицензия: ${who}`, `ID ${s.hwid}`]);
      $("#lv-license").textContent = `HeadLessDROP, лицензия: ${who}`;
    }
  } catch (e) { /* без ключа запросы ниже объяснят, что делать */ }
  await loadSites();
  await tick();
  setInterval(tick, 1000);
  setInterval(loadSites, 5000);
}
start();
