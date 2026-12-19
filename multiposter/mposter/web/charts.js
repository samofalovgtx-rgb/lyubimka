/* Небольшие SVG-графики: линия (подписчики) и столбики (просмотры по дням). */
(function () {
  const NS = "http://www.w3.org/2000/svg";
  const fmt = new Intl.NumberFormat("ru-RU");
  const compact = new Intl.NumberFormat("ru-RU", { notation: "compact", maximumFractionDigits: 1 });
  const dayFmt = new Intl.DateTimeFormat("ru-RU", { day: "numeric", month: "short" });
  const tip = () => document.getElementById("tooltip");

  function svgEl(name, attrs, parent) {
    const node = document.createElementNS(NS, name);
    for (const [k, v] of Object.entries(attrs || {})) node.setAttribute(k, v);
    if (parent) parent.appendChild(node);
    return node;
  }

  function dayLabel(iso) {
    const [y, m, d] = iso.split("-").map(Number);
    return dayFmt.format(new Date(y, m - 1, d));
  }

  function niceTicks(min, max, count) {
    if (min === max) { max = min + 1; min = Math.max(0, min - 1); }
    const span = max - min;
    const raw = span / count;
    const mag = Math.pow(10, Math.floor(Math.log10(raw)));
    const step = [1, 2, 2.5, 5, 10].map(s => s * mag).find(s => span / s <= count) || 10 * mag;
    const lo = Math.floor(min / step) * step;
    const hi = Math.ceil(max / step) * step;
    const ticks = [];
    for (let v = lo; v <= hi + step / 2; v += step) ticks.push(Math.round(v * 1e6) / 1e6);
    return ticks;
  }

  function showTip(lines, x, y) {
    const t = tip();
    t.replaceChildren();
    const strong = document.createElement("strong");
    strong.textContent = lines[0];
    t.appendChild(strong);
    for (const line of lines.slice(1)) {
      const s = document.createElement("span");
      s.textContent = line;
      t.appendChild(s);
    }
    t.hidden = false;
    const w = t.offsetWidth, h = t.offsetHeight;
    let left = x + 14, top = y - h - 12;
    if (left + w > window.innerWidth - 8) left = x - w - 14;
    if (top < 8) top = y + 16;
    t.style.left = left + "px";
    t.style.top = top + "px";
  }

  function hideTip() { tip().hidden = true; }

  function frame(container, title, data, unit) {
    container.replaceChildren();
    const box = document.createElement("div");
    box.className = "chart";
    const head = document.createElement("div");
    head.className = "chart-title";
    head.textContent = title;
    box.appendChild(head);
    container.appendChild(box);
    const toggle = document.createElement("button");
    toggle.type = "button";
    toggle.className = "chart-table-toggle";
    toggle.textContent = "Показать таблицей";
    const table = document.createElement("table");
    table.className = "grid";
    table.hidden = true;
    const thead = table.createTHead().insertRow();
    for (const name of ["День", unit]) {
      const th = document.createElement("th");
      th.scope = "col";
      th.textContent = name;
      thead.appendChild(th);
    }
    const tbody = table.createTBody();
    for (const d of data) {
      const row = tbody.insertRow();
      row.insertCell().textContent = dayLabel(d.day);
      const c = row.insertCell();
      c.className = "num";
      c.textContent = fmt.format(d.value);
    }
    toggle.addEventListener("click", () => {
      table.hidden = !table.hidden;
      toggle.textContent = table.hidden ? "Показать таблицей" : "Скрыть таблицу";
    });
    return { box, toggle, table };
  }

  function axes(svg, ticks, y, W, m) {
    const g = svgEl("g", { class: "axis" }, svg);
    for (const t of ticks) {
      svgEl("line", { class: "gridline", x1: m.l, x2: W - m.r, y1: y(t), y2: y(t) }, g);
      const label = svgEl("text", { x: m.l - 8, y: y(t) + 4, "text-anchor": "end" }, g);
      label.textContent = compact.format(t);
    }
    return g;
  }

  function xLabels(svg, data, x, H, m) {
    const g = svgEl("g", { class: "axis" }, svg);
    const idx = data.length > 2 ? [0, Math.floor((data.length - 1) / 2), data.length - 1] : [0, data.length - 1];
    for (const i of [...new Set(idx)]) {
      const anchor = i === 0 ? "start" : i === data.length - 1 ? "end" : "middle";
      const t = svgEl("text", { x: x(i), y: H - 6, "text-anchor": anchor }, g);
      t.textContent = dayLabel(data[i].day);
    }
  }

  function emptyNote(box, text) {
    const p = document.createElement("p");
    p.className = "empty";
    p.textContent = text;
    box.appendChild(p);
  }

  /* data: [{day: "2026-12-01", value: 10}] */
  function lineChart(container, data, opts) {
    const { box, toggle, table } = frame(container, opts.title, data, opts.unit);
    if (data.length < 2) {
      emptyNote(box, opts.emptyText);
      return;
    }
    const W = Math.max(320, container.clientWidth || 600), H = 220;
    const m = { l: 48, r: 14, t: 12, b: 26 };
    const values = data.map(d => d.value);
    const ticks = niceTicks(Math.min(...values), Math.max(...values), 4);
    const lo = ticks[0], hi = ticks[ticks.length - 1];
    const x = i => m.l + (i * (W - m.l - m.r)) / (data.length - 1);
    const y = v => m.t + (H - m.t - m.b) * (1 - (v - lo) / (hi - lo || 1));
    const svg = svgEl("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", tabindex: "0",
      "aria-label": `${opts.title}: от ${fmt.format(values[0])} до ${fmt.format(values[values.length - 1])}. Стрелки влево и вправо показывают значения по дням.` });
    box.insertBefore(svg, null);
    axes(svg, ticks, y, W, m);
    xLabels(svg, data, x, H, m);
    svgEl("path", { class: "series", d: data.map((d, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(d.value).toFixed(1)}`).join("") }, svg);
    const cross = svgEl("line", { class: "cross", y1: m.t, y2: H - m.b, visibility: "hidden" }, svg);
    const dot = svgEl("circle", { class: "dot", r: 5, visibility: "hidden" }, svg);
    const hit = svgEl("rect", { x: m.l, y: 0, width: W - m.l - m.r, height: H, fill: "transparent" }, svg);
    let current = data.length - 1;

    function show(i, clientX, clientY) {
      current = i;
      const d = data[i];
      cross.setAttribute("x1", x(i)); cross.setAttribute("x2", x(i));
      dot.setAttribute("cx", x(i)); dot.setAttribute("cy", y(d.value));
      cross.setAttribute("visibility", "visible"); dot.setAttribute("visibility", "visible");
      if (clientX === undefined) {
        const r = svg.getBoundingClientRect();
        clientX = r.left + (x(i) / W) * r.width;
        clientY = r.top + (y(d.value) / H) * r.height;
      }
      showTip([fmt.format(d.value), `${opts.unit}, ${dayLabel(d.day)}`], clientX, clientY);
    }
    function hide() {
      cross.setAttribute("visibility", "hidden"); dot.setAttribute("visibility", "hidden");
      hideTip();
    }
    hit.addEventListener("pointermove", e => {
      const r = svg.getBoundingClientRect();
      const px = ((e.clientX - r.left) / r.width) * W;
      const i = Math.max(0, Math.min(data.length - 1, Math.round(((px - m.l) / (W - m.l - m.r)) * (data.length - 1))));
      show(i, e.clientX, e.clientY);
    });
    hit.addEventListener("pointerleave", hide);
    svg.addEventListener("keydown", e => {
      if (e.key === "ArrowLeft") { show(Math.max(0, current - 1)); e.preventDefault(); }
      if (e.key === "ArrowRight") { show(Math.min(data.length - 1, current + 1)); e.preventDefault(); }
    });
    svg.addEventListener("focus", () => show(current));
    svg.addEventListener("blur", hide);
    box.appendChild(toggle);
    box.appendChild(table);
  }

  function barPath(x0, y0, w, h, r) {
    if (h <= 0) return "";
    r = Math.min(r, w / 2, h);
    return `M${x0},${y0 + h}V${y0 + r}Q${x0},${y0} ${x0 + r},${y0}H${x0 + w - r}Q${x0 + w},${y0} ${x0 + w},${y0 + r}V${y0 + h}Z`;
  }

  function barChart(container, data, opts) {
    const { box, toggle, table } = frame(container, opts.title, data, opts.unit);
    if (!data.length) {
      emptyNote(box, opts.emptyText);
      return;
    }
    const W = Math.max(320, container.clientWidth || 600), H = 220;
    const m = { l: 48, r: 8, t: 12, b: 26 };
    const values = data.map(d => d.value);
    const ticks = niceTicks(0, Math.max(1, ...values), 4);
    const hi = ticks[ticks.length - 1];
    const band = (W - m.l - m.r) / data.length;
    const y = v => m.t + (H - m.t - m.b) * (1 - v / hi);
    const svg = svgEl("svg", { viewBox: `0 0 ${W} ${H}`, role: "img",
      "aria-label": `${opts.title}: всего ${fmt.format(values.reduce((a, b) => a + b, 0))} за ${data.length} дн.` });
    box.appendChild(svg);
    axes(svg, ticks, y, W, m);
    xLabels(svg, data, i => m.l + band * i + band / 2, H, m);
    data.forEach((d, i) => {
      const x0 = m.l + band * i + 1;
      const w = Math.max(1, band - 2);
      const top = y(d.value);
      const bar = svgEl("path", { class: "bar-mark", d: barPath(x0, top, w, y(0) - top, 4) }, svg);
      const hit = svgEl("rect", { x: m.l + band * i, y: m.t, width: band, height: H - m.t - m.b, fill: "transparent",
        tabindex: "0", role: "img", "aria-label": `${dayLabel(d.day)}: ${fmt.format(d.value)} ${opts.unit}` }, svg);
      const on = (cx, cy) => { bar.classList.add("hot"); showTip([fmt.format(d.value), `${opts.unit}, ${dayLabel(d.day)}`], cx, cy); };
      const off = () => { bar.classList.remove("hot"); hideTip(); };
      hit.addEventListener("pointermove", e => on(e.clientX, e.clientY));
      hit.addEventListener("pointerleave", off);
      hit.addEventListener("focus", () => { const r = hit.getBoundingClientRect(); on(r.left + r.width / 2, r.top + 30); });
      hit.addEventListener("blur", off);
    });
    svgEl("line", { class: "baseline", x1: m.l, x2: W - m.r, y1: y(0), y2: y(0) }, svg);
    box.appendChild(toggle);
    box.appendChild(table);
  }

  window.Charts = { lineChart, barChart, dayLabel };
})();
