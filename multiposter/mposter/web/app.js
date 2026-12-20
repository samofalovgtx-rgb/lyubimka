/* МультиПостер — интерфейс. */
(function () {
  "use strict";
  const TOKEN = document.querySelector('meta[name="mp-token"]').content;
  const $ = sel => document.querySelector(sel);
  const fmt = new Intl.NumberFormat("ru-RU");
  const PLATFORM = { tiktok: "TikTok", youtube: "YouTube" };
  const PRIVACY = { PUBLIC_TO_EVERYONE: "Все", MUTUAL_FOLLOW_FRIENDS: "Взаимные подписчики",
    FOLLOWER_OF_CREATOR: "Подписчики", SELF_ONLY: "Только я" };
  const STATUS = { queued: "В очереди", uploading: "Загружается", processing: "TikTok обрабатывает",
    published: "Опубликовано", inbox: "В черновиках TikTok", failed: "Не получилось", check: "Проверь в TikTok" };

  const S = { state: null, armed: new Set(), media: null, mediaInfo: null, creator: {},
    tab: "publish", posts: [], detailId: null, uploading: false, connectWatch: null };

  // ---------- помощники ----------
  function el(tag, attrs, ...children) {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v === null || v === undefined || v === false) continue;
      if (k === "class") node.className = v;
      else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
      else if (v === true) node.setAttribute(k, "");
      else node.setAttribute(k, v);
    }
    for (const c of children.flat()) {
      if (c === null || c === undefined || c === false) continue;
      node.appendChild(typeof c === "string" || typeof c === "number" ? document.createTextNode(String(c)) : c);
    }
    return node;
  }

  function plural(n, forms) {
    const a = Math.abs(n) % 100, b = a % 10;
    if (a > 10 && a < 20) return forms[2];
    if (b > 1 && b < 5) return forms[1];
    if (b === 1) return forms[0];
    return forms[2];
  }

  function num(v) { return v === null || v === undefined ? "—" : fmt.format(v); }
  function signed(v) { return v === null || v === undefined ? "—" : (v > 0 ? "+" : v < 0 ? "−" : "") + fmt.format(Math.abs(v)); }
  function utf16(s) { let n = 0; for (const ch of s) n += ch.codePointAt(0) > 0xffff ? 2 : 1; return n; }
  function when(ts) {
    if (!ts) return "";
    const d = new Date(ts * 1000);
    return d.toLocaleString("ru-RU", { day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" });
  }
  function duration(sec) {
    sec = Math.round(sec);
    return `${Math.floor(sec / 60)}:${String(sec % 60).padStart(2, "0")}`;
  }
  function size(bytes) {
    if (bytes > 1024 ** 3) return `${(bytes / 1024 ** 3).toFixed(1).replace(".", ",")} ГБ`;
    return `${Math.max(1, Math.round(bytes / 1024 ** 2))} МБ`;
  }

  async function api(method, path, body) {
    const opts = { method, headers: { "X-MP-Token": TOKEN } };
    if (body !== undefined) {
      opts.headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(body);
    }
    let resp;
    try {
      resp = await fetch(path, opts);
    } catch (e) {
      throw new Error("Программа не отвечает. Перезапусти МультиПостер.");
    }
    let data = {};
    try { data = await resp.json(); } catch (e) { /* пустой ответ */ }
    if (!resp.ok) {
      const err = new Error(data.error || (data.errors || []).join(" ") || `Ошибка ${resp.status}`);
      err.data = data;
      throw err;
    }
    return data;
  }

  function toast(text, opts = {}) {
    const node = el("div", { class: "toast" + (opts.bad ? " bad" : "") }, el("span", {}, text));
    if (opts.action) node.appendChild(el("button", { type: "button", onclick: () => { opts.action.run(); node.remove(); } }, opts.action.label));
    $("#toasts").appendChild(node);
    setTimeout(() => node.remove(), opts.ms || (opts.bad ? 9000 : 5000));
  }

  function avatar(acc, cls) {
    const box = el("span", { class: cls || "avatar", "aria-hidden": "true" });
    const initial = (acc.display_name || "?").trim().charAt(0).toUpperCase();
    if (acc.avatar_url) {
      const img = el("img", { src: acc.avatar_url, alt: "", referrerpolicy: "no-referrer" });
      img.addEventListener("error", () => { img.remove(); box.textContent = initial; });
      box.appendChild(img);
    } else {
      box.textContent = initial;
    }
    return box;
  }

  function accounts() {
    if (!S.state) return [];
    return ["tiktok", "youtube"].flatMap(p => S.state.slots[p].map(s => s.account).filter(Boolean));
  }
  function armedAccounts() { return accounts().filter(a => S.armed.has(a.id)); }

  // ---------- вкладки ----------
  const TABS = ["publish", "analytics", "history", "settings"];
  function setTab(name) {
    S.tab = name;
    for (const t of TABS) {
      const tab = $(`#tab-${t}`), view = $(`#view-${t}`);
      const on = t === name;
      tab.setAttribute("aria-selected", on ? "true" : "false");
      tab.tabIndex = on ? 0 : -1;
      view.hidden = !on;
    }
    if (name === "analytics") loadAnalytics();
    if (name === "history") loadPosts();
  }
  for (const t of TABS) $(`#tab-${t}`).addEventListener("click", () => setTab(t));
  $(".tabs").addEventListener("keydown", e => {
    const i = TABS.indexOf(S.tab);
    if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
      const next = TABS[(i + (e.key === "ArrowRight" ? 1 : TABS.length - 1)) % TABS.length];
      setTab(next);
      $(`#tab-${next}`).focus();
    }
  });
  document.addEventListener("click", e => {
    const go = e.target.closest("[data-goto]");
    if (go) setTab(go.dataset.goto);
  });

  // ---------- стойка аккаунтов ----------
  function renderRack() {
    const rack = $("#rack");
    rack.replaceChildren();
    for (const platform of ["tiktok", "youtube"]) {
      const slots = S.state.slots[platform];
      const connected = slots.filter(s => s.account).length;
      const bank = el("section", { class: "bank", "aria-label": PLATFORM[platform] },
        el("div", { class: "bank-head" }, el("h2", {}, PLATFORM[platform]),
          el("span", {}, `${connected} из ${slots.length}`)));
      for (const { slot, account } of slots) bank.appendChild(strip(platform, slot, account));
      rack.appendChild(bank);
    }
    const n = S.armed.size;
    const foot = $("#rack-foot");
    foot.replaceChildren(el("span", {}, n ? `Выбрано: ${n}` : "Ничего не выбрано"));
    if (n) foot.appendChild(el("button", { type: "button", onclick: () => { S.armed.clear(); renderAll(); } }, "Снять выбор"));
  }

  function strip(platform, slot, acc) {
    if (!acc) {
      return el("div", { class: "strip empty" },
        el("span", { class: "strip-num" }, slot),
        el("span", { class: "avatar" }),
        el("div", { class: "strip-text" }, el("div", { class: "strip-sub" }, "Свободно")),
        el("div", { class: "strip-actions" },
          el("button", { class: "plug", type: "button", onclick: () => connect(platform, slot) }, "Подключить")));
    }
    const need = acc.status === "needs_reconnect";
    const on = S.armed.has(acc.id);
    const sub = need ? "Доступ истёк — переподключи" : (acc.username ? (acc.username.startsWith("@") ? acc.username : "@" + acc.username) : PLATFORM[platform]);
    const node = el("div", { class: "strip" + (on ? " on" : "") + (need ? " need" : "") },
      el("span", { class: "strip-num" }, slot),
      avatar(acc),
      el("div", { class: "strip-text" },
        el("div", { class: "strip-name" }, acc.display_name),
        el("div", { class: "strip-sub" + (need ? " alert" : "") }, sub)),
      el("div", { class: "strip-actions" },
        need ? el("button", { class: "plug", type: "button", onclick: () => connect(platform, slot) }, "Переподключить") : null,
        el("button", { class: "unplug", type: "button", onclick: () => disconnect(acc) }, "Отключить"),
        el("span", { class: "lamp", "aria-hidden": "true" })));
    if (!need) {
      node.prepend(el("button", { class: "arm", type: "button", "aria-pressed": on ? "true" : "false",
        "aria-label": `${on ? "Убрать" : "Выбрать"} ${PLATFORM[platform]}: ${acc.display_name}`,
        onclick: () => toggleArm(acc) }));
    }
    return node;
  }

  function toggleArm(acc) {
    if (S.armed.has(acc.id)) S.armed.delete(acc.id);
    else S.armed.add(acc.id);
    if (acc.platform === "tiktok" && S.armed.has(acc.id)) loadCreator(acc.id);
    renderAll();
  }

  async function connect(platform, slot) {
    try {
      await api("POST", "/api/connect", { platform, slot });
      toast(`Открылось окно входа ${PLATFORM[platform]}. Войди в нужный аккаунт — потом он появится здесь сам.`, { ms: 9000 });
      watchConnect(platform, slot);
    } catch (e) {
      const toSettings = e.data && e.data.code === "no_keys";
      toast(e.message, { bad: true, action: toSettings ? { label: "Открыть настройки", run: () => setTab("settings") } : null });
    }
  }

  function watchConnect(platform, slot) {
    clearInterval(S.connectWatch);
    const before = JSON.stringify(S.state.slots[platform][slot - 1].account);
    const until = Date.now() + 5 * 60 * 1000;
    S.connectWatch = setInterval(async () => {
      await loadState();
      const now = S.state.slots[platform][slot - 1].account;
      if (JSON.stringify(now) !== before && now) {
        clearInterval(S.connectWatch);
        toast(`Подключено: ${now.display_name}`);
      } else if (Date.now() > until) {
        clearInterval(S.connectWatch);
      }
    }, 3000);
  }

  async function disconnect(acc) {
    if (!confirm(`Отключить «${acc.display_name}» от МультиПостера? История публикаций останется.`)) return;
    try {
      await api("POST", `/api/accounts/${acc.id}/disconnect`, {});
      S.armed.delete(acc.id);
      await loadState();
      toast(`Отключено: ${acc.display_name}`);
    } catch (e) { toast(e.message, { bad: true }); }
  }

  // ---------- состояние ----------
  async function loadState() {
    S.state = await api("GET", "/api/state");
    const ids = new Set(accounts().filter(a => a.status !== "needs_reconnect").map(a => a.id));
    for (const id of [...S.armed]) if (!ids.has(id)) S.armed.delete(id);
    renderAll();
  }

  function renderAll() {
    if (!S.state) return;
    renderRack();
    renderForm();
    renderSettings();
    const badge = $("#active-badge");
    badge.hidden = !S.state.active_posts;
    badge.textContent = S.state.active_posts || "";
  }

  // ---------- видео ----------
  const drop = $("#drop"), input = $("#file-input");
  ["dragenter", "dragover"].forEach(ev => drop.addEventListener(ev, e => { e.preventDefault(); drop.classList.add("over"); }));
  ["dragleave", "drop"].forEach(ev => drop.addEventListener(ev, e => { e.preventDefault(); drop.classList.remove("over"); }));
  drop.addEventListener("drop", e => { if (e.dataTransfer.files[0]) pickFile(e.dataTransfer.files[0]); });
  // Бросили видео мимо зоны: окно не должно открыть файл вместо программы.
  const hasFiles = e => e.dataTransfer && Array.from(e.dataTransfer.types || []).includes("Files");
  window.addEventListener("dragover", e => { if (hasFiles(e)) e.preventDefault(); });
  window.addEventListener("drop", e => {
    if (!hasFiles(e)) return;
    e.preventDefault();
    if (drop.contains(e.target)) return;
    if (S.tab === "publish" && e.dataTransfer.files[0]) pickFile(e.dataTransfer.files[0]);
  });
  input.addEventListener("change", () => { if (input.files[0]) pickFile(input.files[0]); input.value = ""; });
  $("#replace-video").addEventListener("click", () => input.click());

  function pickFile(file) {
    if (S.uploading) { toast("Подожди, предыдущее видео ещё копируется.", { bad: true }); return; }
    const preview = $("#preview");
    if (preview.src) URL.revokeObjectURL(preview.src);
    S.media = null;
    S.mediaInfo = { name: file.name, size: file.size, duration: null, width: null, height: null };
    preview.src = URL.createObjectURL(file);
    preview.hidden = false;
    $("#drop-empty").hidden = true;
    $("#clip-meta").hidden = false;
    preview.onloadedmetadata = () => {
      S.mediaInfo.duration = preview.duration;
      S.mediaInfo.width = preview.videoWidth;
      S.mediaInfo.height = preview.videoHeight;
      renderFacts();
      renderForm();
    };
    preview.onerror = () => { renderFacts(); };
    renderFacts();
    uploadFile(file);
  }

  function renderFacts() {
    const info = S.mediaInfo;
    const facts = $("#clip-facts");
    facts.replaceChildren();
    if (!info) return;
    facts.appendChild(el("span", { title: info.name }, info.name.length > 28 ? info.name.slice(0, 26) + "…" : info.name));
    if (info.duration) facts.appendChild(el("span", {}, duration(info.duration)));
    if (info.width) facts.appendChild(el("span", {}, `${info.width} × ${info.height}`));
    facts.appendChild(el("span", {}, size(info.size)));
  }

  function uploadFile(file) {
    S.uploading = true;
    const bar = $("#copy-bar"), fill = $("#copy-fill"), status = $("#clip-status");
    bar.hidden = false;
    fill.style.width = "0";
    status.className = "clip-status";
    status.textContent = "Готовлю видео к публикации…";
    const xhr = new XMLHttpRequest();
    xhr.open("PUT", "/api/media");
    xhr.setRequestHeader("X-MP-Token", TOKEN);
    xhr.setRequestHeader("X-Filename", encodeURIComponent(file.name));
    xhr.upload.onprogress = e => { if (e.lengthComputable) fill.style.width = `${(e.loaded / e.total) * 100}%`; };
    xhr.onload = () => {
      S.uploading = false;
      let data = {};
      try { data = JSON.parse(xhr.responseText); } catch (e) { /* ignore */ }
      if (xhr.status === 200) {
        S.media = data.media_id;
        bar.hidden = true;
        status.textContent = "Видео готово к публикации.";
      } else {
        status.className = "clip-status bad";
        status.textContent = data.error || "Не удалось подготовить видео.";
      }
      renderForm();
    };
    xhr.onerror = () => {
      S.uploading = false;
      status.className = "clip-status bad";
      status.textContent = "Не удалось подготовить видео: программа не отвечает.";
      renderForm();
    };
    xhr.send(file);
  }

  // ---------- форма ----------
  async function loadCreator(accId) {
    try {
      S.creator[accId] = await api("GET", `/api/creator_info/${accId}`);
    } catch (e) {
      S.creator[accId] = { error: e.message };
      if (e.data && e.data.reconnect) loadState();
    }
    renderForm();
  }

  function radio(name) { const r = document.querySelector(`input[name="${name}"]:checked`); return r ? r.value : null; }

  function renderForm() {
    const armed = armedAccounts();
    const tts = armed.filter(a => a.platform === "tiktok");
    const yts = armed.filter(a => a.platform === "youtube");
    const targets = $("#targets");
    targets.replaceChildren();
    if (!armed.length) targets.appendChild(el("span", { class: "muted" }, "Отметь аккаунты слева."));
    for (const a of armed) targets.appendChild(el("span", { class: "chip" }, a.display_name, el("small", {}, PLATFORM[a.platform])));

    $("#yt-group").hidden = !yts.length;
    $("#tt-group").hidden = !tts.length;

    // счётчики
    const tags = $("#hashtags").value.split(/[\s,;]+/).map(t => t.replace(/^#+/, "")).filter(Boolean);
    const ttCaption = [$("#caption").value.trim(), ...tags.map(t => "#" + t)].filter(Boolean).join(" ");
    const capCount = $("#caption-count");
    const capLen = utf16(ttCaption);
    capCount.textContent = tts.length ? `TikTok: ${capLen} / 2200` : "";
    capCount.classList.toggle("over", capLen > 2200);
    const ytTitle = $("#yt-title").value;
    $("#yt-title-count").textContent = `${[...ytTitle].length} / 100`;

    // TikTok
    let durationBlock = null;
    if (tts.length) {
      const infos = tts.map(a => S.creator[a.id]).filter(Boolean);
      const creators = $("#tt-creators");
      creators.replaceChildren(el("span", { class: "muted" }, "Публикуется как: "));
      tts.forEach((a, i) => {
        const info = S.creator[a.id];
        const name = info && info.creator_nickname ? `${info.creator_nickname} (@${info.creator_username})` : a.display_name;
        if (i) creators.appendChild(document.createTextNode(", "));
        creators.appendChild(el("strong", {}, name));
        if (info && info.error) creators.appendChild(el("span", { class: "muted" }, ` — ${info.error}`));
      });
      const mode = radio("tt-mode");
      $("#tt-direct").hidden = mode !== "direct";
      $("#tt-mode-hint").textContent = mode === "direct"
        ? "Пока TikTok не проверил твоё приложение, сразу публиковать можно только в приватный аккаунт."
        : "Видео придёт уведомлением в приложение TikTok. Подпись и хэштеги TikTok в черновик не передаёт: в «Истории» будет кнопка «Скопировать подпись», вставишь её в приложении перед публикацией.";
      // приватность: только варианты, доступные всем выбранным аккаунтам
      const okInfos = infos.filter(i => !i.error);
      let options = Object.keys(PRIVACY);
      for (const i of okInfos) options = options.filter(o => (i.privacy_level_options || []).includes(o));
      const branded = $("#tt-commercial").checked && $("#tt-brand-content").checked;
      const sel = $("#tt-privacy");
      const prev = sel.value;
      sel.replaceChildren(el("option", { value: "", disabled: true }, okInfos.length ? "Выбери" : "Загружаю варианты…"));
      for (const o of options) {
        const disabled = branded && o === "SELF_ONLY";
        sel.appendChild(el("option", { value: o, disabled }, PRIVACY[o] + (disabled ? " — нельзя для брендированного контента" : "")));
      }
      sel.value = options.includes(prev) && !(branded && prev === "SELF_ONLY") ? prev : "";
      // взаимодействия
      const blocked = { comment: okInfos.some(i => i.comment_disabled), duet: okInfos.some(i => i.duet_disabled), stitch: okInfos.some(i => i.stitch_disabled) };
      const names = { comment: "комментарии", duet: "дуэты", stitch: "стежки" };
      const off = [];
      for (const k of ["comment", "duet", "stitch"]) {
        const box = $(`#tt-${k}`);
        box.disabled = blocked[k];
        if (blocked[k]) { box.checked = false; off.push(names[k]); }
      }
      $("#tt-interact-hint").textContent = off.length ? `В настройках TikTok отключены: ${off.join(", ")}.` : "";
      // коммерческий контент
      const commercial = $("#tt-commercial").checked;
      $("#tt-commercial-box").hidden = !commercial;
      const organic = $("#tt-brand-organic").checked;
      $("#tt-commercial-hint").textContent = !commercial ? "" : branded
        ? "Видео будет помечено как «Платное партнёрство»."
        : organic ? "Видео будет помечено как «Рекламный контент»." : "Отметь хотя бы один вариант.";
      // согласие
      const consent = $("#tt-consent");
      consent.replaceChildren("Публикуя, ты соглашаешься с ",
        el("a", { href: "https://www.tiktok.com/legal/page/global/music-usage-confirmation/en", target: "_blank", rel: "noreferrer" }, "Music Usage Confirmation"));
      if (commercial && branded) {
        consent.append(" и ", el("a", { href: "https://www.tiktok.com/legal/page/global/bc-policy/en", target: "_blank", rel: "noreferrer" }, "Branded Content Policy"));
      }
      consent.append(" TikTok. После загрузки TikTok обрабатывает видео несколько минут.");
      // длительность
      const limits = okInfos.map(i => i.max_video_post_duration_sec).filter(Boolean);
      const warn = $("#tt-duration-warn");
      const max = limits.length ? Math.min(...limits) : null;
      if (max && S.mediaInfo && S.mediaInfo.duration && S.mediaInfo.duration > max) {
        warn.hidden = false;
        warn.textContent = `Видео длится ${duration(S.mediaInfo.duration)}, а одному из выбранных аккаунтов TikTok разрешено не больше ${duration(max)}.`;
        durationBlock = warn.textContent;
      } else {
        warn.hidden = true;
      }
    }

    // кнопка
    const btn = $("#publish-btn");
    const n = armed.length;
    btn.textContent = n ? `Опубликовать в ${n} ${plural(n, ["аккаунт", "аккаунта", "аккаунтов"])}` : "Опубликовать";
    btn.disabled = !n || !S.media || S.uploading || !!durationBlock;
    const s = S.state && S.state.settings;
    $("#keys-banner").hidden = !s || (s.tiktok_client_key && s.has_tiktok_secret) || (s.google_client_id && s.has_google_secret);
  }

  for (const id of ["#caption", "#hashtags", "#yt-title"]) $(id).addEventListener("input", renderForm);
  $("#publish-form").addEventListener("change", renderForm);

  $("#publish-form").addEventListener("submit", async e => {
    e.preventDefault();
    const errors = $("#form-errors");
    errors.hidden = true;
    const kids = radio("yt-kids");
    const body = {
      media_id: S.media, media_name: S.mediaInfo ? S.mediaInfo.name : "",
      duration: S.mediaInfo ? S.mediaInfo.duration : null,
      account_ids: [...S.armed], caption: $("#caption").value, hashtags: $("#hashtags").value,
      yt_title: $("#yt-title").value,
      tiktok: { mode: radio("tt-mode"), privacy_level: $("#tt-privacy").value,
        allow_comment: $("#tt-comment").checked, allow_duet: $("#tt-duet").checked, allow_stitch: $("#tt-stitch").checked,
        commercial: $("#tt-commercial").checked, brand_organic: $("#tt-brand-organic").checked,
        brand_content: $("#tt-brand-content").checked },
      youtube: { privacy: radio("yt-privacy"), made_for_kids: kids === null ? null : kids === "yes",
        category: $("#yt-category").value },
    };
    const btn = $("#publish-btn");
    btn.disabled = true;
    try {
      const res = await api("POST", "/api/publish", body);
      const n = res.post_ids.length;
      toast(`Отправлено в очередь: ${n} ${plural(n, ["публикация", "публикации", "публикаций"])}. Ход загрузки — во вкладке «История».`);
      resetForm();
      await loadState();
      setTab("history");
    } catch (err) {
      const list = (err.data && err.data.errors) || [err.message];
      errors.replaceChildren(...list.map(t => el("li", {}, t)));
      errors.hidden = false;
      renderForm();
    }
  });

  function resetForm() {
    const preview = $("#preview");
    if (preview.src) URL.revokeObjectURL(preview.src);
    preview.removeAttribute("src");
    preview.hidden = true;
    $("#drop-empty").hidden = false;
    $("#clip-meta").hidden = true;
    S.media = null; S.mediaInfo = null; S.armed.clear();
    for (const id of ["#caption", "#hashtags", "#yt-title"]) $(id).value = "";
    for (const id of ["#tt-comment", "#tt-duet", "#tt-stitch", "#tt-commercial", "#tt-brand-organic", "#tt-brand-content"]) $(id).checked = false;
    const kids = document.querySelector('input[name="yt-kids"]:checked');
    if (kids) kids.checked = false;
    $("#tt-privacy").value = "";
  }

  // ---------- история ----------
  let postsTimer = null;
  async function loadPosts() {
    clearTimeout(postsTimer);
    try {
      const data = await api("GET", "/api/posts");
      S.posts = data.posts;
      renderPosts();
      if (S.state && S.state.active_posts !== data.active) { S.state.active_posts = data.active; renderAll(); }
      if (S.tab === "history") postsTimer = setTimeout(loadPosts, data.active ? 2000 : 10000);
    } catch (e) {
      if (S.tab === "history") postsTimer = setTimeout(loadPosts, 5000);
    }
  }

  function renderPosts() {
    const list = $("#history");
    list.replaceChildren();
    if (!S.posts.length) {
      list.appendChild(el("li", { class: "empty-state" }, "Здесь появятся публикации. Выбери аккаунты, добавь видео во вкладке «Публикация» и нажми «Опубликовать»."));
      return;
    }
    for (const p of S.posts) {
      let state = STATUS[p.status] || p.status;
      if (p.status === "uploading") state += ` ${p.progress || 0}%`;
      const main = el("div", { class: "job-main" },
        el("div", { class: "job-title" }, p.title || p.media_name || "Видео"),
        el("div", { class: "job-sub" }, `${PLATFORM[p.platform]}: ${p.account_label || "аккаунт"}, ${when(p.created_at)}`));
      if (p.status === "uploading") main.appendChild(el("div", { class: "bar" }, el("span", { style: `width:${p.progress || 0}%` })));
      if (p.status === "inbox") main.appendChild(el("div", { class: "job-sub" }, "Открой уведомление в приложении TikTok, вставь подпись и нажми «Опубликовать»."));
      if (p.error) main.appendChild(el("div", { class: "job-err" }, p.error));
      const actions = el("div", { class: "job-actions" });
      if (p.url) actions.appendChild(el("a", { class: "btn ghost", href: p.url, target: "_blank", rel: "noreferrer" }, p.status === "published" ? "Открыть" : "Профиль"));
      if (p.status === "inbox" && p.description) actions.appendChild(el("button", { class: "btn ghost", type: "button", onclick: () => copyText(p.description, "Подпись скопирована. Вставь её в TikTok.") }, "Скопировать подпись"));
      if (p.status === "failed") actions.appendChild(el("button", { class: "btn", type: "button", onclick: () => retry(p.id) }, "Повторить"));
      list.appendChild(el("li", { class: `job ${p.status}` }, el("div", { class: "job-state" }, el("i", { "aria-hidden": "true" }), state), main, actions));
    }
  }

  async function retry(id) {
    try { await api("POST", `/api/posts/${id}/retry`, {}); loadPosts(); }
    catch (e) { toast(e.message, { bad: true }); }
  }

  // ---------- аналитика ----------
  let anTimer = null;
  async function loadAnalytics() {
    clearTimeout(anTimer);
    try {
      const data = await api("GET", "/api/analytics");
      renderAnalytics(data);
      if (data.refreshing && S.tab === "analytics") anTimer = setTimeout(loadAnalytics, 2000);
      if (S.detailId) loadDetail(S.detailId);
    } catch (e) { toast(e.message, { bad: true }); }
  }

  function renderAnalytics(data) {
    $("#an-updated").textContent = data.refreshing ? "Обновляю цифры…" : data.updated_at ? `Обновлено ${when(data.updated_at)}` : "Цифры ещё не загружались";
    $("#an-refresh").disabled = data.refreshing;
    const t = data.totals;
    const meter = (name, value, delta) => el("div", { class: "meter" },
      el("div", { class: "meter-name" }, name),
      el("div", { class: "meter-value" }, num(value)),
      delta === undefined ? null : el("div", { class: "meter-delta " + (delta > 0 ? "up" : delta < 0 ? "down" : "") }, `${signed(delta)} за 7 дней`));
    $("#an-totals").replaceChildren(
      meter("Подписчики", t.followers, t.followers_delta7),
      meter("Просмотры", t.views, t.views_delta7),
      meter("Лайки", t.likes),
      meter("Видео", t.videos));
    const body = $("#an-table tbody");
    body.replaceChildren();
    if (!data.accounts.length) {
      body.appendChild(el("tr", {}, el("td", { colspan: 6, class: "muted" }, "Подключи аккаунты слева — здесь появятся их цифры.")));
      return;
    }
    for (const a of data.accounts) {
      const d = a.followers_delta7;
      const deltaNote = a.delta_days && a.delta_days !== 7 && a.platform === "tiktok" ? ` (за ${a.delta_days} ${plural(a.delta_days, ["день", "дня", "дней"])})` : "";
      const row = el("tr", { class: "pick" + (S.detailId === a.id ? " current" : "") },
        el("td", {}, el("div", { class: "acc-cell" }, avatar(a),
          el("div", {}, el("button", { type: "button", "aria-expanded": S.detailId === a.id ? "true" : "false" }, a.display_name),
            el("div", { class: "pf" }, PLATFORM[a.platform] + (a.status === "needs_reconnect" ? ", нужно переподключить" : ""))))),
        el("td", { class: "num" }, num(a.followers)),
        el("td", { class: "num " + (d > 0 ? "up" : d < 0 ? "down" : "") }, signed(d) + deltaNote),
        el("td", { class: "num" }, num(a.views)),
        el("td", { class: "num" }, num(a.likes)),
        el("td", { class: "num" }, num(a.videos)));
      row.addEventListener("click", () => { S.detailId = a.id; loadDetail(a.id); renderAnalytics(data); });
      body.appendChild(row);
    }
  }

  async function loadDetail(id) {
    try { renderDetail(await api("GET", `/api/analytics/${id}`)); }
    catch (e) { toast(e.message, { bad: true }); }
  }

  function renderDetail(d) {
    const box = $("#an-detail");
    box.hidden = false;
    const a = d.account;
    box.replaceChildren(
      el("h2", {}, a.display_name),
      el("p", { class: "muted" }, PLATFORM[a.platform], a.profile_url ? [" — ", el("a", { href: a.profile_url, target: "_blank", rel: "noreferrer" }, "открыть профиль")] : null));
    const charts = el("div", { class: "charts" });
    box.appendChild(charts);
    // Оба контейнера ставим в сетку до рисования: график меряет ширину своего места.
    const followers = el("div");
    const views = a.platform === "youtube" ? el("div") : null;
    charts.append(...[followers, views].filter(Boolean));
    Charts.lineChart(followers, d.series.map(s => ({ day: s.day, value: s.followers })), {
      title: "Подписчики", unit: "подписчиков",
      emptyText: "График появится через пару дней: программа сохраняет цифры при каждом обновлении." });
    if (views) {
      Charts.barChart(views, d.daily.map(r => ({ day: r.day, value: r.views || 0 })), {
        title: "Просмотры по дням, 28 дней", unit: "просмотров",
        emptyText: "YouTube ещё не отдал статистику по дням. Она появляется с задержкой в 1–2 дня." });
    }
    box.appendChild(el("h3", {}, "Лучшие видео"));
    if (!d.top.length) {
      box.appendChild(el("p", { class: "muted" }, "Видео пока нет."));
      return;
    }
    const list = el("ol", { class: "top-list" });
    d.top.forEach((v, i) => list.appendChild(el("li", {},
      el("span", { class: "rank" }, i + 1),
      el("span", { class: "title" }, v.url ? el("a", { href: v.url, target: "_blank", rel: "noreferrer" }, v.title || "Без названия") : (v.title || "Без названия")),
      el("span", { class: "stat" }, el("b", {}, num(v.views)), " просм."),
      el("span", { class: "stat" }, el("b", {}, num(v.likes)), " лайк."),
      el("span", { class: "stat" }, el("b", {}, num(v.comments)), " комм."))));
    box.appendChild(list);
  }

  $("#an-refresh").addEventListener("click", async () => {
    try { await api("POST", "/api/analytics/refresh", {}); loadAnalytics(); }
    catch (e) { toast(e.message, { bad: true }); }
  });

  let resizeTimer = null;
  window.addEventListener("resize", () => {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(() => { if (S.tab === "analytics" && S.detailId) loadDetail(S.detailId); }, 250);
  });

  // ---------- настройки ----------
  function renderSettings() {
    const s = S.state.settings;
    $("#redirect-uri").textContent = s.redirect_uri;
    // Поле, которое человек начал править, не перезаписываем — иначе опрос раз в 30 с стёр бы ввод.
    for (const [sel, value] of [["#tt-key", s.tiktok_client_key], ["#g-id", s.google_client_id]]) {
      const field = $(sel);
      if (!field.dataset.dirty && document.activeElement !== field) field.value = value || "";
    }
    $("#tt-secret").placeholder = s.has_tiktok_secret ? "Сохранён. Введи новый, чтобы заменить" : "";
    $("#g-secret").placeholder = s.has_google_secret ? "Сохранён. Введи новый, чтобы заменить" : "";
    $("#version-line").textContent = `МультиПостер ${S.state.version}. Данные и копии видео хранятся в папке data рядом с программой.`;
  }

  async function saveKeys(body, label) {
    try {
      await api("POST", "/api/settings", body);
      $("#tt-secret").value = ""; $("#g-secret").value = "";
      delete $("#tt-key").dataset.dirty; delete $("#g-id").dataset.dirty;
      await loadState();
      toast(`Ключи ${label} сохранены.`);
    } catch (e) { toast(e.message, { bad: true }); }
  }
  $("#tt-keys").addEventListener("submit", e => { e.preventDefault(); saveKeys({ tiktok_client_key: $("#tt-key").value, tiktok_client_secret: $("#tt-secret").value }, "TikTok"); });
  $("#yt-keys").addEventListener("submit", e => { e.preventDefault(); saveKeys({ google_client_id: $("#g-id").value, google_client_secret: $("#g-secret").value }, "Google"); });
  ["#tt-key", "#g-id"].forEach(sel => $(sel).addEventListener("input", e => { e.target.dataset.dirty = "1"; }));
  async function copyText(text, done) {
    try { await navigator.clipboard.writeText(text); toast(done); }
    catch (e) { toast("Не удалось скопировать — выдели текст и скопируй вручную.", { bad: true }); }
  }
  $("#copy-redirect").addEventListener("click", () => copyText(S.state.settings.redirect_uri, "Адрес скопирован."));

  // ---------- запуск ----------
  function beat() { api("POST", "/api/heartbeat", {}).catch(() => {}); }
  beat();
  setInterval(beat, 15000);
  setInterval(() => { loadState().catch(() => {}); }, 30000);
  loadState().catch(e => toast(e.message, { bad: true }));
})();
