// HeadLessDROP: панель шансов поверх страницы сайта в окне программы.
// Только показывает посчитанное программой: ничего не нажимает, не открывает и не отправляет.
// Данные приходят из Python: window.__dpOverlay(payload). Панель живёт в Shadow DOM
// (стили сайта её не ломают) и добавляется к <html>, а не к <body>, чтобы наблюдатель
// ленты её не видел. До первых данных панели нет (на странице проверки её не будет).
(() => {
  if (window.top !== window || window.__dpOverlayInstalled) return;
  // Панель рисуется только на страницах самого сайта: на входе Steam или оплате её нет.
  const HOSTS = __HOSTS__;
  if (HOSTS && !HOSTS.includes(location.hostname.replace(/^www\./, ""))) return;
  window.__dpOverlayInstalled = true;

  const CASE_HREF = /\/(cases?|box(?:es)?|containers?|open)\/([^/?#]+)/i;
  const norm = (s) => (s || "").toLowerCase().replace(/[^\p{L}\p{N}]+/gu, "");
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const pct = (x, d = 1) => {
    if (x == null) return "—";
    const v = x * 100;
    if (v > 0 && v < 0.1) return "&lt;0.1%";
    return v.toFixed(d) + "%";
  };
  const money = (p, cur) => {
    if (p == null) return "—";
    const s = (Math.round(p * 100) / 100).toLocaleString("ru-RU");
    return esc(s + (cur ? " " + cur : ""));
  };
  // свёрнута/скрыта — помнит программа (в Python), а не сайт: в хранилище сайта ничего не пишется
  let state = { collapsed: false, hidden: false };
  const save = () => { try { window.__dp_emit(JSON.stringify({ event: "dom-overlay", data: state })); } catch (e) { } };

  let data = null, host = null, root = null, lastHref = "";

  const CSS = `
    :host { all: initial; }
    .box { font: 12px/1.35 system-ui, -apple-system, "Segoe UI", Roboto, Arial, sans-serif; color: #ece6d8;
      background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='260' height='150'%3E%3Ctext x='10' y='90' transform='rotate(-20 130 75)' font-family='Segoe UI,Arial,sans-serif' font-size='22' font-weight='700' fill='%23ece6d8' fill-opacity='0.04'%3EHeadLessDROP%3C/text%3E%3C/svg%3E");
      background-color: #13202a; border: 1px solid #2a4150; border-radius: 10px; width: 440px; max-width: calc(100vw - 24px);
      max-height: 70vh; display: flex; flex-direction: column; box-shadow: 0 6px 24px rgba(0,0,0,.45); }
    .hd { display: flex; align-items: center; gap: 6px; padding: 7px 10px; border-bottom: 1px solid #2c303a; cursor: default; }
    .hd b { color: #fff; }
    .hd .sp { flex: 1; }
    button { all: unset; cursor: pointer; color: #aab; padding: 0 5px; font-size: 14px; }
    button:hover { color: #fff; }
    .bd { overflow: auto; padding: 8px 10px; }
    .col .bd { display: none; }
    .dim { color: #9aa0ab; }
    .t { font-weight: 600; color: #fff; font-size: 13px; }
    .warn { background: #3a1517; border: 1px solid #7a2a2f; color: #ffb4b4; border-radius: 6px; padding: 6px 8px; margin: 6px 0; }
    .ok { background: #12301c; border: 1px solid #2c6b3f; color: #b5f0c6; border-radius: 6px; padding: 6px 8px; margin: 6px 0; }
    .mid { background: #33300f; border: 1px solid #6e6420; color: #f3e7a0; border-radius: 6px; padding: 6px 8px; margin: 6px 0; }
    table { border-collapse: collapse; width: 100%; margin-top: 4px; font: inherit; color: inherit; table-layout: auto; }
    tr, th, td { font: inherit; }
    th { text-align: left; font-weight: 500; color: #9aa0ab; border-bottom: 1px solid #2c303a; padding: 3px 4px; }
    td { padding: 3px 4px; border-bottom: 1px solid #22252d; vertical-align: top; color: #e8e8e8; }
    td.dim { color: #9aa0ab; }
    td.nw { white-space: nowrap; }
    td.n, th.n { text-align: right; white-space: nowrap; }
    td.i { max-width: 190px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .ft { color: #7f8591; margin-top: 8px; font-size: 11px; }
    .red { color: #ff8a8a; } .grn { color: #8fe3a8; } .yel { color: #f0d878; } .dim .red, td .red { color: #ff8a8a; }
    .lic { color: #8fa3b1; opacity: .7; margin-top: 4px; font-size: 10px; }
    .gauge { display: flex; align-items: baseline; gap: 8px; margin: 6px 0 2px; }
    .gauge b { font-size: 22px; color: #d9a441; } .gauge b.q { color: #8fa3b1; }
    .vd { display: inline-block; margin: 2px 0 4px; padding: 2px 10px; border-radius: 999px; border: 1px solid; font-size: 12px; font-weight: 600; }
    .vd.no { color: #ef5b4e; } .vd.risk { color: #f59a3e; } .vd.ok { color: #c3d75c; } .vd.high { color: #4fd693; }
    .tab { font: 600 12px system-ui, Arial, sans-serif; background: #13202a; color: #ece6d8; border: 1px solid #2a4150;
      border-radius: 8px; padding: 6px 10px; cursor: pointer; }
  `;

  function label(c) {
    if (!c.enough) return `<span class="dim">мало данных</span>`;
    if (c.filtered === null) return `<span class="yel">нет цены кейса</span>`;
    return c.filtered ? `<span class="red">витрина ⚠</span>` : `<span class="grn">похожа на полную</span>`;
  }

  function currentCase() {
    const m = location.pathname.match(CASE_HREF);
    if (!m) return null;
    const slug = decodeURIComponent(m[2]).toLowerCase().replace(/\.html?$/, "");
    const cards = window.__dpCards || [];
    const card = cards.find((c) => c.slug === slug);
    const keys = new Set([norm(slug)]);
    if (card) { keys.add(norm(card.name)); keys.add(norm(card.alt)); }
    const h1 = document.querySelector("h1");
    const h1t = h1 ? (h1.textContent || "").replace(/\s+/g, " ").trim() : "";
    if (h1t && h1t.length < 80) keys.add(norm(h1t));
    keys.delete("");
    const found = (data.cases || []).find((c) => keys.has(c.key));
    return found || { missing: true, name: (card && card.name) || h1t || slug };
  }

  // подпись под процентом: её считает программа, здесь она только показывается
  const verdictHtml = (v) => !v || !v.level ? "" : `<div><span class="vd ${esc(v.level)}" title="${esc(v.why || "")}">${esc(v.label)}</span></div>`;

  function caseHtml(c) {
    const cur = data.currency || "";
    let h = `<div class="t">${esc(c.name)}</div><div class="dim">`;
    h += c.price != null ? `цена ${money(c.price, cur)} · ` : "цена неизвестна · ";
    h += `открытий в ленте: ${c.n}`;
    if (c.rtp != null) h += ` · ср. дроп ${pct(c.rtp, 0)} цены`;
    h += `</div>`;
    const odds = c.filtered === false;
    if (c.enough && c.filtered === false && c.profit != null) {
      h += `<div class="gauge"><b>${pct(c.profit, 0)}</b><span>шанс окупить открытие (95%: ${pct(c.profit_lo, 0)}–${pct(c.profit_hi, 0)})</span></div>` + verdictHtml(c.verdict);
    } else if (c.enough && c.filtered) {
      h += `<div class="gauge"><b class="q">?</b><span>шанс окупить открытие: по витрине не узнать</span></div>`;
    }
    if (!c.enough) {
      h += `<div class="mid">Мало данных: ${c.n} из ${data.min} открытий. Цифры ниже очень неточные.</div>`;
    } else if (c.filtered) {
      h += `<div class="warn"><b>Это не шансы.</b> Лента похожа на витрину выигрышей: ` +
        (c.reasons || []).map(esc).join("; ") +
        `. Ниже — доля предмета в ленте. Настоящий шанс дорогих предметов <b>ниже</b>.</div>`;
    } else if (c.filtered === null) {
      h += `<div class="mid">Цена кейса неизвестна — нельзя проверить, полная ли лента. Ниже — доля в ленте, не шанс.</div>`;
    } else {
      h += `<div class="ok">Лента похожа на полную (проверка по цене кейса, не гарантия): доля в ленте ≈ шанс. Оценка с 95% интервалом.</div>`;
    }
    if (c.declared_rtp != null) h += `<div class="dim">возврат по заявленным шансам: ${pct(c.declared_rtp, 0)} цены кейса</div>`;
    h += `<table><tr><th>предмет</th><th class="n">${odds ? "шанс" : "в ленте"}</th><th class="n">95%</th>` +
      (odds ? `<th class="n">для 50%</th>` : `<th class="n">ср. цена</th>`) + `</tr>`;
    for (const it of c.items || []) {
      h += `<tr><td class="i" title="${esc(it.item)}">${esc(it.item)}</td><td class="n">${pct(it.share, 2)}</td>` +
        `<td class="n dim">${pct(it.lo, 1)}–${pct(it.hi, 1)}</td>` +
        (odds ? `<td class="n">${it.n50 ? it.n50 + " откр." : "—"}</td>` : `<td class="n">${money(it.avg, cur)}</td>`) + `</tr>`;
      if (it.declared != null) {
        const col = it.verdict === "сходится" ? "grn" : it.verdict === "реже заявленного" ? "red" : "yel";
        h += `<tr><td colspan="4" class="dim">заявлено ${pct(it.declared, 2)} → <span class="${col}">${esc(it.verdict || "—")}</span></td></tr>`;
      }
    }
    h += `</table>`;
    if (odds) h += `<div class="dim">«для 50%» — сколько открытий нужно, чтобы с вероятностью 50% получить предмет хотя бы раз.</div>`;
    return h;
  }

  function summaryHtml() {
    let h = "";
    const o = data.overall;
    if (o && o.profit != null) {
      h += `<div class="gauge"><b>${pct(o.profit, 0)}</b><span>шанс окупить открытие на этом сайте (95%: ${pct(o.profit_lo, 0)}–${pct(o.profit_hi, 0)}),` +
        ` по ${o.cases_used} из ${o.cases_total} кейсов; витрина не считается</span></div>` + verdictHtml(o.verdict);
    } else if (o && o.showcase && !o.little && !o.no_price) {
      h += `<div class="gauge"><b class="q">?</b><span>шанс окупить открытие на этом сайте: все кейсы с данными похожи на витрину</span></div>`;
    }
    h += `<div class="dim">Открытий кейсов в базе: ${data.total}. Откройте страницу кейса — покажу его предметы.</div>`;
    if (data.checked) {
      h += data.bad
        ? `<div class="warn">${data.bad} из ${data.checked} проверенных кейсов похожи на витрину: лента показывает в основном дорогие дропы, поэтому её доли — не шансы.</div>`
        : `<div class="ok">${data.checked} проверенных кейсов похожи на полную ленту.</div>`;
    }
    const top = (data.cases || []).slice(0, 12);
    if (top.length) {
      h += `<table><tr><th>кейс</th><th class="n">открытий</th><th>лента</th></tr>`;
      for (const c of top) h += `<tr><td class="i" title="${esc(c.name)}">${esc(c.name)}</td><td class="n">${c.n}</td><td class="nw">${label(c)}</td></tr>`;
      h += `</table>`;
    } else {
      h += `<div class="dim">Пока ни одного открытия кейса. Подождите несколько минут.</div>`;
    }
    return h;
  }

  function ensure() {
    if (host && host.isConnected) return;
    host = document.createElement("div");
    host.id = "__dp_overlay";
    host.style.cssText = "all:initial;position:fixed;left:12px;bottom:12px;z-index:2147483647;";
    root = host.attachShadow({ mode: "open" });
    (document.documentElement || document.body).appendChild(host);
  }

  function render() {
    if (!data) return;
    ensure();
    lastHref = location.href;
    if (state.hidden) {
      root.innerHTML = `<style>${CSS}</style><div class="tab" data-a="show">HeadLessDROP: шансы</div>`;
      root.querySelector("[data-a=show]").onclick = () => { state.hidden = false; save(); render(); };
      return;
    }
    const c = currentCase();
    let body;
    if (c && c.missing) {
      body = `<div class="t">${esc(c.name)}</div><div class="dim">Этот кейс в ленте пока не встречался. ` +
        `Шансы появятся, когда наберётся хотя бы ${data.min} его открытий.</div>`;
    } else if (c) {
      body = caseHtml(c);
    } else {
      body = summaryHtml();
    }
    const since = data.since ? new Date(data.since * 1000) : null;
    const period = since ? ` · данные с ${since.toLocaleString("ru-RU", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" })}` : "";
    root.innerHTML = `<style>${CSS}</style><div class="box ${state.collapsed ? "col" : ""}">
      <div class="hd"><b>HeadLessDROP</b><span class="dim">${esc(data.site)} · ${esc(data.updated)}${period}</span><span class="sp"></span>
        <button data-a="col" title="свернуть">${state.collapsed ? "▴" : "▾"}</button><button data-a="hide" title="скрыть">×</button></div>
      <div class="bd">${body}
        <div class="ft">Оценка по ленте сайта, не обещание. Каждое открытие независимо: шанс не растёт оттого,
        что предмет давно не выпадал, и не зависит от времени или «активности» ленты.</div>
        ${data.license ? `<div class="lic">HeadLessDROP, лицензия: ${esc(data.license)}</div>` : ""}</div></div>`;
    root.querySelector("[data-a=col]").onclick = () => { state.collapsed = !state.collapsed; save(); render(); };
    root.querySelector("[data-a=hide]").onclick = () => { state.hidden = true; save(); render(); };
  }

  window.__dpOverlay = (payload, st) => {
    data = payload;
    if (st) state = Object.assign(state, st);
    render();
    return !!(host && host.isConnected);
  };
  // переходы внутри одностраничного сайта (без перезагрузки) и пропажа панели
  setInterval(() => {
    if (!data) return;
    if (location.href !== lastHref || !(host && host.isConnected)) render();
  }, 1000);
})();
