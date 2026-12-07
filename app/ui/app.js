// Skye sohbet penceresi: Skye'ın yerel sunucusuyla konuşur (mesaj yollar, cevapları canlı alır).
(function () {
  const KEY = new URLSearchParams(location.search).get("k") || "";
  const $ = id => document.getElementById(id);
  const msgs = $("messages"), input = $("input"), sendBtn = $("sendBtn");
  let busy = false, live = null, pending = [], lastKind = null, curId = null;

  // ------------------------------------------------------------ sunucu ---
  const api = (path, body) => fetch(path, {
    method: body ? "POST" : "GET",
    headers: { "X-Skye-Key": KEY, "Content-Type": "application/json" },
    body: body ? JSON.stringify(body) : undefined,
  }).then(r => r.json());

  // ------------------------------------------------ onay kutusu ve bildirim ---
  // modal({title, text, input, ok, danger}) -> Promise: input varsa yazılan metin, yoksa true; vazgeçilirse null
  function modal(o) {
    return new Promise(resolve => {
      const box = $("modal"), inp = $("modalInput"), yes = $("modalYes"), no = $("modalNo");
      $("modalTitle").textContent = o.title || "";
      $("modalText").textContent = o.text || "";
      inp.hidden = o.input == null;
      inp.value = o.input || "";
      yes.textContent = o.ok || "Tamam";
      yes.classList.toggle("danger", !!o.danger);
      box.hidden = false;
      (o.input != null ? inp : yes).focus();
      if (o.input != null) inp.select();
      const done = v => {
        box.hidden = true;
        yes.onclick = no.onclick = inp.onkeydown = box.onclick = null;
        document.removeEventListener("keydown", esc);
        resolve(v);
      };
      const esc = e => { if (e.key === "Escape") done(null); };
      document.addEventListener("keydown", esc);
      yes.onclick = () => done(o.input != null ? inp.value.trim() || null : true);
      no.onclick = () => done(null);
      box.onclick = e => { if (e.target === box) done(null); };
      inp.onkeydown = e => { if (e.key === "Enter") yes.click(); };
    });
  }

  let toastTimer = null;
  function toast(text) {
    const t = $("toast");
    t.textContent = text;
    t.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => t.classList.remove("show"), 2200);
  }

  // ------------------------------------------------------------ tema ---
  // Beyaz yazının üstüne geldiği dolgular (senin mesajın, düğmeler) için tema renginin okunur tonu:
  // renk açıksa (açık yeşil, sarı...) beyaz yazı rahat okunana kadar koyulaştırılır; koyu renkler aynen kalır.
  function readableFill(hex) {
    const m = /^#?([0-9a-f]{6})$/i.exec(hex || "");
    if (!m) return hex;
    const c = [0, 2, 4].map(i => parseInt(m[1].slice(i, i + 2), 16));
    const lin = v => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
    const contrast = p => 1.05 / (0.2126 * lin(p[0]) + 0.7152 * lin(p[1]) + 0.0722 * lin(p[2]) + 0.05);
    let p = c, k = 0;
    while (contrast(p) < 5.2 && k < 0.8) { k += 0.03; p = c.map(v => Math.round(v * (1 - k))); }
    return "#" + p.map(v => v.toString(16).padStart(2, "0")).join("");
  }

  // gece/gündüz ya da stil değişince bütün renkler tek karede değişip pencere takılıyordu: tarayıcının
  // görünüm geçişiyle eski görünüm yenisine yumuşakça karışır (desteklenmiyorsa doğrudan değişir)
  let lookKey = null;
  function applyTheme(t) {
    if (!t) return;
    const key = `${!!t.night}|${t.style}|${t.accent}`;
    const changed = lookKey !== null && key !== lookKey;
    lookKey = key;
    if (changed && document.startViewTransition && !document.hidden) {
      // yeni arka plan önce yüklensin; geçiş zaten karıştırdığı için zemin ayrıca solarak değişmez
      const img = new Image();
      img.onload = img.onerror = () => { if (lookKey === key) document.startViewTransition(() => applyThemeNow(t, true)); };
      img.src = skyFor(t);
      return;
    }
    applyThemeNow(t);
  }

  // özel resim > temanın seçilen (gerekirse renge boyanmış) resmi > stilin varsayılan resmi
  const STYLES = ["aero", "xp", "vista", "chrome", "gloss", "darkaero", "glacier"];   // skye_render.STYLES ile aynı
  const skyFor = t => t.bg ? `/bg?k=${encodeURIComponent(KEY)}&v=${t.bg}`
    : t.sky || `/textures/${STYLES.includes(t.style) ? t.style : "aero"}/${t.night ? "gece" : "gunduz"}/varsayilan.jpg`;

  function applyThemeNow(t, instantSky) {
    document.documentElement.style.setProperty("--fill", readableFill(t.accent || "#2f6fd0"));
    // Dark Aero gündüz de koyu zeminli bir tema: koyu (gece) kuralları hep geçerli, gündüz/gece sadece resmi değiştirir
    const dark = !!t.night || t.style === "darkaero";
    document.body.classList.toggle("night", dark);
    document.body.dataset.style = t.style || "aero";
    // gündüz açık zeminde tema rengiyle yazılan yazılar (bağlantı, başlık, "düşünüyor") da okunur tonda olsun
    document.documentElement.style.setProperty("--accent", dark ? (t.accent || "#2f6fd0") : readableFill(t.accent || "#2f6fd0"));
    document.documentElement.style.setProperty("--bright", t.bright || t.accent || "#4a90ff");
    // her stilin gündüz ve gece için kendi arka plan resmi (textures/aero/gunduz/varsayilan.jpg...)
    const style = STYLES.includes(t.style) ? t.style : "aero";
    // üç nokta menüsünden seçilen özel arka plan varsa o (t.bg: resmin sürümü, değişince yeniden yüklenir)
    setSky(skyFor(t), instantSky);
    document.body.classList.toggle("custom-bg", !!t.bg);
    setChatAlpha(t.chat_alpha || 0);
    window.dispatchEvent(new CustomEvent("skye-look", { detail: t }));
  }

  // arka plan değişince birden değil, yavaşça geçsin: yeni resim önce yüklenir, eskisinin üstünde belirir,
  // sonra asıl zemine konur. İlk açılışta hemen konur (geçiş yok).
  let skyUrl = null, skyFade = null;
  function setSky(url, instant) {
    if (url === skyUrl) return;
    const first = skyUrl === null;
    skyUrl = url;
    const sky = $("sky"), css = `url("${url}")`;
    if (first || instant) { skyFade?.remove(); skyFade = null; sky.style.backgroundImage = css; return; }
    const img = new Image();
    img.onload = img.onerror = () => {
      if (skyUrl !== url) return;                       // bu arada başka bir resim seçildi
      skyFade?.remove();
      const top = el("div", "sky sky-fade");
      top.style.backgroundImage = css;
      sky.after(top);
      skyFade = top;
      requestAnimationFrame(() => requestAnimationFrame(() => top.classList.add("in")));
      const done = () => {
        if (skyFade !== top) return;
        sky.style.backgroundImage = css;
        top.remove();
        skyFade = null;
      };
      top.addEventListener("transitionend", done, { once: true });
      setTimeout(done, 1600);                           // pencere arkadayken geçiş olayı gelmeyebilir
    };
    img.src = url;
  }

  // sohbet kutusu saydamlığı: %0 temanın kendi zemini; arttıkça mesaj alanının zemini saydamlaşır
  function setChatAlpha(pct) {
    pct = Math.max(0, Math.min(90, +pct || 0));
    document.body.classList.toggle("chat-alpha", pct > 0);
    document.documentElement.style.setProperty("--chat-a", String(0.8 * (1 - pct / 100)));
    document.documentElement.style.setProperty("--chat-blur", (12 * (1 - pct / 100)).toFixed(1) + "px");   // arkası da netleşsin
  }
  window.SkyeLook = { setChatAlpha, setSky };

  // ------------------------------------------------------------ mesajlar ---
  const nearBottom = () => msgs.scrollHeight - msgs.scrollTop - msgs.clientHeight < 140;
  const toBottom = (force) => { if (force || nearBottom()) msgs.scrollTop = msgs.scrollHeight; };

  function el(tag, cls, html) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (html != null) e.innerHTML = html;
    return e;
  }

  function addLine(line, animate) {
    const { kind, text, title, image } = line;
    let node;
    // işlem süresi ("⏱ 4,2 sn sürdü"): ayrı satır değil, son Skye balonunun sağ altına
    if (kind === "sys" && /^⏱/.test(text || "")) {
      const bubbles = msgs.querySelectorAll(".msg.bot:not(.typing-row) .bubble");
      const b = bubbles[bubbles.length - 1];
      if (b) {
        b.querySelector(".dur")?.remove();
        b.appendChild(el("div", "dur")).textContent = text;
        return b;
      }
    }
    if (kind === "user") {
      node = el("div", "msg user");
      const bubble = el("div", "bubble");
      if (image) { const im = el("img", "shot"); im.src = image; im.onload = () => toBottom(true); bubble.appendChild(im); }
      if (text) bubble.appendChild(el("div", "utext")).textContent = text;
      node.appendChild(bubble);
      if (text) { node.dataset.raw = text; bubble.appendChild(msgActs(true)); }
    } else if (kind === "bot") {
      node = el("div", "msg bot" + (lastKind === "bot" ? " cont" : ""));
      node.innerHTML = `<div class="avatar">${skyeMascot()}</div><div class="bubble md">${renderMarkdown(text)}</div>`;
      node.dataset.raw = text || "";
      node.querySelector(".bubble").appendChild(msgActs(false));
    } else {
      node = el("div", "note");
      if (title) node.appendChild(el("div", "note-title")).textContent = title;
      node.appendChild(el("div", "note-text")).textContent = text;
    }
    if (animate) node.classList.add("in");
    msgs.insertBefore(node, $("typingRow"));
    lastKind = kind;
    markLatest();
    return node;
  }

  // Skye'ın karakteri sadece en son mesajının başında durur; öncekilerden kaybolur (hizaları bozulmaz).
  // Skye yazıyorken karakter "yazıyor" satırındadır.
  function markLatest() {
    const rows = [...msgs.querySelectorAll(".msg.bot")].filter(r => !r.classList.contains("typing-row") || r.classList.contains("show"));
    const last = rows[rows.length - 1];
    msgs.querySelectorAll(".msg.bot.latest").forEach(r => { if (r !== last) r.classList.remove("latest"); });
    if (last) last.classList.add("latest");
  }

  // ------------------------------------------- mesajın üstüne gelince: kopyala / düzenle ---
  const COPY_SVG = '<svg viewBox="0 0 24 24"><rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15V6a2 2 0 0 1 2-2h9"/></svg>';
  const OK_SVG = '<svg viewBox="0 0 24 24"><path d="M5 12.5l4.5 4.5L19 7"/></svg>';
  const EDIT_SVG = '<svg viewBox="0 0 24 24"><path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z"/></svg>';

  // düzenle düğmesi sadece senin mesajlarında
  function msgActs(mine) {
    return el("div", "msg-acts",
      `<button class="ma-btn" data-act="copy" title="Kopyala">${COPY_SVG}</button>` +
      (mine ? `<button class="ma-btn" data-act="edit" title="Düzenle">${EDIT_SVG}</button>` : ""));
  }

  async function copyText(text) {
    try { await navigator.clipboard.writeText(text); return true; } catch (e) {}
    const t = el("textarea");                // pano izni yoksa eski yol
    t.value = text; t.style.cssText = "position:fixed;left:-9999px";
    document.body.appendChild(t); t.select();
    const ok = document.execCommand("copy"); t.remove();
    return ok;
  }

  function startEdit(node) {
    if (busy) return toast("Skye şu an meşgul");
    if (node.classList.contains("editing")) return;
    msgs.querySelectorAll(".msg.editing").forEach(cancelEdit);
    node.classList.add("editing");
    const box = el("div", "edit-box");
    const ta = el("textarea", "edit-input");
    ta.value = node.dataset.raw || "";
    const bar = el("div", "edit-bar",
      `<button class="btn edit-cancel" type="button">Vazgeç</button><button class="btn primary edit-send" type="button">Gönder</button>`);
    box.append(ta, bar);
    node.querySelector(".bubble").appendChild(box);
    const fit = () => { ta.style.height = "auto"; ta.style.height = Math.min(ta.scrollHeight, 260) + "px"; };
    ta.oninput = fit; fit();
    ta.focus(); ta.setSelectionRange(ta.value.length, ta.value.length);
    const submit = () => {
      const text = ta.value.trim();
      if (!text) return;
      if (text === (node.dataset.raw || "").trim()) return cancelEdit(node);
      const users = [...msgs.querySelectorAll(".msg.user")];
      const fromEnd = users.length - 1 - users.indexOf(node);
      do_("edit", { from_end: fromEnd, text, chat: curId }).then(ok => { if (!ok) cancelEdit(node); });
    };
    bar.querySelector(".edit-send").onclick = submit;
    bar.querySelector(".edit-cancel").onclick = () => cancelEdit(node);
    ta.onkeydown = e => {
      if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); submit(); }
      else if (e.key === "Escape") { e.preventDefault(); cancelEdit(node); }
    };
  }

  function cancelEdit(node) {
    node.classList.remove("editing");
    node.querySelector(".edit-box")?.remove();
  }

  msgs.addEventListener("click", async e => {
    const btn = e.target.closest(".ma-btn");
    if (!btn) return;
    const node = btn.closest(".msg");
    if (btn.dataset.act === "edit") return startEdit(node);
    if (await copyText(node.dataset.raw || node.querySelector(".bubble").innerText)) {
      btn.innerHTML = OK_SVG; btn.classList.add("done");
      setTimeout(() => { btn.innerHTML = COPY_SVG; btn.classList.remove("done"); }, 1400);
    } else toast("Kopyalanamadı");
  });

  function typingRow() {
    let t = $("typingRow");
    if (!t) {
      t = el("div", "msg bot typing-row", `<div class="avatar">${skyeMascot()}</div><div class="bubble typing"><i></i><i></i><i></i></div>`);
      t.id = "typingRow";
      msgs.appendChild(t);
    }
    return t;
  }

  function setBusy(b) {
    busy = b;
    document.body.classList.toggle("busy", b);
    $("status").textContent = b ? "Düşünüyor…" : "Hazır";
    typingRow().classList.toggle("show", b && !live);
    markLatest();
    // Skye çalışırken gönder düğmesi durdur düğmesine döner
    sendBtn.classList.toggle("stop", b);
    sendBtn.title = b ? "Durdur (Esc)" : "Gönder";
    sendBtn.disabled = !b && pending.some(a => !a.data);
    if (b) msgs.querySelectorAll(".msg.editing").forEach(cancelEdit);
    toBottom();
  }

  function stream(text, final) {
    if (!live) {
      live = addLine({ kind: "bot", text: "" }, true);
      live.classList.add("live");
    }
    const lb = live.querySelector(".bubble"), acts = lb.querySelector(".msg-acts");
    lb.innerHTML = renderMarkdown(text);
    if (acts) lb.appendChild(acts);          // kopyala düğmesi canlı yazılan cevapta da kalsın
    live.dataset.raw = text;
    typingRow().classList.remove("show");
    markLatest();
    if (final) { live.classList.remove("live"); live = null; }
    toBottom();
  }

  function renderAll(state) {
    applyTheme(state.theme);
    curId = state.chat.id;
    msgs.innerHTML = "";
    lastKind = null;
    live = null;
    typingRow();
    if (!state.chat.lines.length) {
      msgs.insertBefore(el("div", "empty", `<div class="empty-orb">${skyeMascot(true)}</div><h2>Merhaba!</h2>
        <p>Bir şey sor, bir uygulama aç, bir dosyayı okut ya da fotoğraf ekle.</p>
        <div class="chips">
          <button data-q="Bugün hava nasıl?" title="Sor">Bugün hava nasıl?</button>
          <button data-q="Belgelerimde ne var?" title="Sor">Belgelerimde ne var?</button>
          <button data-q="Ekranıma bak" title="Sor">Ekranıma bak</button>
          <button data-q="Bana bir Python örneği yaz" title="Sor">Python örneği yaz</button>
        </div>`), $("typingRow"));
    }
    state.chat.lines.forEach(l => addLine(l, false));
    renderChats(state.chats, state.chat.title);
    setBusy(state.busy);
    toBottom(true);
  }

  function renderChats(list, title) {
    $("chatTitle").textContent = title || "Sohbet";
    const nav = $("chatList"), pins = $("pinnedList");
    nav.innerHTML = "";
    pins.innerHTML = "";
    list.forEach(c => {
      const a = el("div", "chat-item" + (c.id === curId ? " active" : "") + (c.pinned ? " pinned" : ""));
      a.tabIndex = 0;
      if (c.pinned) {      // İstekler ve Görevler: kalıcı, silinemez, adı değişmez
        a.title = "İsteklerin ve görevlerin burada toplanır (kalıcı, silinemez)";
        a.appendChild(el("span", "ci-pin", `<svg viewBox="0 0 24 24"><path d="M9 11l3 3L22 4"/><path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11"/></svg>`));
        a.appendChild(el("span", "ci-title")).textContent = c.title;
        a.onclick = () => { showChat(); if (c.id !== curId && !busy) api("/api/chat/open", { id: c.id }); };
        pins.appendChild(a);
        return;
      }
      a.title = c.title;                   // uzun ad kısalınca tamamı görünsün
      a.appendChild(el("span", "ci-title")).textContent = c.title;
      a.appendChild(el("span", "ci-when")).textContent = c.when;
      const acts = el("span", "ci-acts",
        `<button class="ci-btn" data-act="rename" title="Adını değiştir"><svg viewBox="0 0 24 24"><path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z"/></svg></button>` +
        `<button class="ci-btn" data-act="delete" title="Sil"><svg viewBox="0 0 24 24"><path d="M3 6h18M8 6V4h8v2M6 6l1 14h10l1-14"/></svg></button>`);
      a.appendChild(acts);
      a.onclick = e => {
        const act = e.target.closest(".ci-btn")?.dataset.act;
        if (act === "rename") return renameChat(c);
        if (act === "delete") return deleteChat(c);
        showChat();
        if (c.id !== curId && !busy) api("/api/chat/open", { id: c.id });
      };
      nav.appendChild(a);
    });
  }

  async function renameChat(c) {
    const name = await modal({ title: "Sohbetin adı", input: c.title, ok: "Kaydet" });
    if (name) do_("chat_rename", { id: c.id, title: name }).then(ok => ok && toast("Ad değişti"));
  }

  async function deleteChat(c) {
    if (busy) return toast("Skye şu an meşgul");
    const ok = await modal({ title: "Sohbet silinsin mi?", text: `'${c.title}' sohbeti ve içindeki fotoğraflar silinecek. Bu geri alınamaz.`, ok: "Sil", danger: true });
    if (ok) do_("chat_delete", { id: c.id }).then(r => r && toast("Sohbet silindi"));
  }

  // ayar/düğme işlemi: başarılıysa true, hata varsa bildirim gösterir
  function do_(op, data) {
    return api("/api/do", Object.assign({ op }, data || {})).then(r => {
      if (!r.ok) { toast(r.why || "Olmadı"); return false; }
      return true;
    }).catch(() => { toast("Skye'a ulaşılamadı"); return false; });
  }

  function showChat() {
    $("chatView").hidden = false;
    $("pageView").hidden = true;
    document.querySelectorAll(".nav-btn").forEach(b => b.classList.remove("active"));
    toBottom(true);
  }

  // tema değişince görev çubuğundaki simge de yeni renge geçsin (Skye simge dosyasını birazdan yeniden yazar)
  function refreshIcon() {
    const api_ = window.pywebview && window.pywebview.api;
    if (!api_ || !api_.set_icon) return;
    [400, 1200, 3000].forEach(ms => setTimeout(() => api_.set_icon().catch(() => {}), ms));
  }

  // ------------------------------------------------------------ olaylar ---
  function connect() {
    const es = new EventSource(`/api/events?k=${encodeURIComponent(KEY)}`);
    es.onmessage = e => {
      const ev = JSON.parse(e.data);
      if (ev.t === "line") {
        const empty = msgs.querySelector(".empty");
        if (empty) empty.remove();
        if (ev.kind === "bot" && live) { stream(ev.text, true); return; }
        addLine(ev, true);
        toBottom(ev.kind === "user");
      } else if (ev.t === "stream") stream(ev.text, ev.final);
      else if (ev.t === "busy") setBusy(ev.busy);
      else if (ev.t === "reset") renderAll(ev.state);
      else if (ev.t === "chats") renderChats(ev.chats, ev.title);
      else if (ev.t === "page") window.dispatchEvent(new CustomEvent("skye-page", { detail: ev.page }));
      else if (ev.t === "ui") uiCommand(ev.act, ev.value);
      else if (ev.t === "theme") { applyTheme(ev.theme); refreshIcon(); window.dispatchEvent(new CustomEvent("skye-theme")); }
    };
    es.onerror = () => { $("status").textContent = "Bağlantı bekleniyor…"; };
    es.onopen = () => api("/api/state").then(renderAll);
  }

  // ------------------------------------------------------------ gönderme ---
  function send() {
    const text = input.value.trim();
    if (busy || (!text && !pending.length) || pending.some(a => !a.data)) return;
    const images = pending.filter(a => a.image).map(a => a.data);
    const files = pending.filter(a => !a.image).map(a => ({ name: a.name, data: a.data }));
    api("/api/send", { text, images, files }).then(r => {
      if (!r.ok && r.why && r.why !== "busy") alert(r.why);
    });
    input.value = "";
    autosize();
    clearAttach();
  }

  function autosize() {
    input.style.height = "auto";
    input.style.height = Math.min(input.scrollHeight, 180) + "px";
  }

  const MAX_TOTAL = 40 * 1024 * 1024;   // eklerin toplamı (sunucu sınırı: base64 ile ~53 MB)
  const MAX_COUNT = 10;
  const IMAGE_RE = /^image\/(png|jpe?g|gif|webp|bmp)$/i;
  const X_SVG = '<svg viewBox="0 0 24 24"><path d="M6 6l12 12M18 6L6 18"/></svg>';
  const FILE_SVG = '<svg viewBox="0 0 24 24"><path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5"/></svg>';

  function sizeText(n) {
    return n < 1024 ? `${n} B` : n < 1048576 ? `${(n / 1024).toFixed(0)} KB` : `${(n / 1048576).toFixed(1)} MB`;
  }

  // Ekler: fotoğraflar modele resim olarak gider; diğer her dosyayı Skye kaydedip içine bakar (yazı, Word, PDF...).
  function attachFiles(list) {
    let room = MAX_COUNT - pending.length, used = pending.reduce((s, a) => s + a.size, 0);
    const skipped = [];
    for (const file of list) {
      if (!file.size && !file.type) { skipped.push(`${file.name} (klasör ya da boş dosya)`); continue; }
      if (room <= 0) { skipped.push(`${file.name} (en çok ${MAX_COUNT} dosya)`); continue; }
      if (used + file.size > MAX_TOTAL) { skipped.push(`${file.name} (toplam 40 MB'ı geçiyor)`); continue; }
      room--; used += file.size;
      const item = { id: Math.random().toString(36).slice(2), name: file.name, size: file.size,
                     image: IMAGE_RE.test(file.type), data: null };
      pending.push(item);
      const r = new FileReader();
      r.onload = () => { item.data = r.result; renderAttach(); };
      r.onerror = () => { removeAttach(item.id); alert(`'${file.name}' okunamadı.`); };
      r.readAsDataURL(file);
    }
    if (skipped.length) alert("Şunları ekleyemedim:\n" + skipped.join("\n"));
    renderAttach();
    input.focus();
  }

  function removeAttach(id) {
    pending = pending.filter(a => a.id !== id);
    renderAttach();
  }

  function renderAttach() {
    const box = $("attachList");
    box.textContent = "";
    for (const a of pending) {
      const tile = el("div", "att");
      tile.title = `${a.name} (${sizeText(a.size)})`;
      if (a.image && a.data) {
        const im = document.createElement("img");
        im.src = a.data; im.alt = a.name;
        tile.appendChild(im);
      } else if (!a.image) {
        const f = el("div", "att-file");
        f.innerHTML = FILE_SVG;
        const b = document.createElement("b");
        b.textContent = (a.name.includes(".") ? a.name.split(".").pop() : "dosya").toUpperCase().slice(0, 5);
        f.appendChild(b);
        tile.appendChild(f);
      }
      const x = el("button", "att-x");
      x.type = "button";
      x.title = "Kaldır";
      x.innerHTML = X_SVG;
      x.onclick = () => removeAttach(a.id);
      tile.appendChild(x);
      box.appendChild(tile);
    }
    const n = pending.length, imgs = pending.filter(a => a.image).length;
    $("attachPreview").hidden = !n;
    $("attachText").textContent = !n ? "" :
      n === 1 ? `${pending[0].name} (${sizeText(pending[0].size)}) eklendi. İstersen bir soru yaz.` :
      `${n} dosya eklendi${imgs && imgs < n ? ` (${imgs} fotoğraf)` : ""}. İstersen bir soru yaz.`;
    $("attachRemove").hidden = n < 2;
    sendBtn.disabled = !busy && pending.some(a => !a.data);     // okunmayı bekleyen varsa henüz gönderme
  }

  function clearAttach() {
    pending = [];
    renderAttach();
    $("fileInput").value = "";
  }

  input.addEventListener("keydown", e => {
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); }
  });
  const stopWork = () => do_("stop");
  document.addEventListener("keydown", e => {        // Esc: Skye çalışıyorsa durdur
    if (e.key === "Escape" && busy && $("modal").hidden && !msgs.querySelector(".msg.editing")) stopWork();
  });
  input.addEventListener("input", autosize);
  input.addEventListener("paste", e => {
    const fs = [...(e.clipboardData?.files || [])];     // kopyalanan dosyalar ya da ekran görüntüsü
    if (fs.length) { e.preventDefault(); attachFiles(fs); }
  });
  sendBtn.onclick = () => (busy ? stopWork() : send());
  $("attachBtn").onclick = () => $("fileInput").click();
  $("fileInput").onchange = e => { attachFiles([...e.target.files]); e.target.value = ""; };
  $("attachRemove").onclick = clearAttach;
  // kenar çubuğunu daralt / genişlet (tercih hatırlanır)
  const sideMin = on => {
    document.body.classList.toggle("side-min", on);
    $("sideToggle").title = on ? "Kenar çubuğunu genişlet" : "Kenar çubuğunu daralt";
    try { localStorage.setItem("skyeSideMin", on ? "1" : "0"); } catch (e) {}
  };
  $("sideToggle").onclick = () => sideMin(!document.body.classList.contains("side-min"));
  try { if (localStorage.getItem("skyeSideMin") === "1") sideMin(true); } catch (e) {}
  // ölçek: Ctrl + tekerlek (ya da Ctrl +/-), Ctrl+0 sıfırlar; tercih hatırlanır
  let zoomLv = 1;
  const setZoom = (z, say) => {
    zoomLv = Math.min(1.8, Math.max(0.6, Math.round(z * 10) / 10));
    document.documentElement.style.zoom = zoomLv;
    try { localStorage.setItem("skyeZoom", String(zoomLv)); } catch (e) {}
    if (say) toast("Ölçek %" + Math.round(zoomLv * 100));
  };
  try { const z = parseFloat(localStorage.getItem("skyeZoom")); if (z) setZoom(z, false); } catch (e) {}
  window.addEventListener("wheel", e => {
    if (!e.ctrlKey) return;
    e.preventDefault();
    setZoom(zoomLv + (e.deltaY < 0 ? 0.1 : -0.1), true);
  }, { passive: false });
  document.addEventListener("keydown", e => {
    if (!e.ctrlKey || e.altKey) return;
    if (e.key === "+" || e.key === "=") { e.preventDefault(); setZoom(zoomLv + 0.1, true); }
    else if (e.key === "-") { e.preventDefault(); setZoom(zoomLv - 0.1, true); }
    else if (e.key === "0") { e.preventDefault(); setZoom(1, true); }
  });
  // Skye'a yazılan arayüz komutları ("kenar çubuğunu daralt", "yazıları büyüt", "ayarları aç")
  window.uiCommand = (act, v) => {
    if (act === "side") sideMin(!!v);
    else if (act === "zoom") setZoom(v === "+" ? zoomLv + 0.1 : v === "-" ? zoomLv - 0.1 : Number(v) || 1, true);
    else if (act === "page") { if (v === "chat") showChat(); else window.dispatchEvent(new CustomEvent("skye-page", { detail: v })); }
  };
  $("newChat").onclick = () => { showChat(); if (!busy) api("/api/chat/new", {}); };

  // ------------------------------------------------ üç nokta: görünüm menüsü ---
  // özel arka plan resmi ve sohbet kutusu saydamlığı (Skye'ın ayarlarına kaydedilir, her açılışta kalır)
  const menu = $("moreMenu"), range = $("alphaRange"), alphaVal = $("alphaVal");
  let lastLook = {};
  function syncMenu() {
    const t = lastLook;
    range.value = t.chat_alpha || 0;
    alphaVal.textContent = "%" + range.value;
    $("bgThumb").style.backgroundImage = t.bg ? $("sky").style.backgroundImage : "";
    $("bgReset").disabled = !t.bg;
    loadTex();
  }
  // temanın arka plan resimleri: stilin ve modun (gündüz/gece) resimleri + aurora; tıklayınca o gelir
  let texKey = "";
  function loadTex() {
    const t = lastLook, key = [t.style, t.night, t.bright, t.bg, t.sky].join("|");
    if (key === texKey && $("texGrid").childElementCount) return;
    texKey = key;
    api("/api/tex").then(r => {
      if (!r || !r.items) return;
      $("texTint").checked = !!r.tint;
      $("texTint").disabled = !r.sel;                 // özel resim seçiliyken boyama yok
      const grid = $("texGrid");
      grid.replaceChildren(...r.items.map(it => {
        const b = document.createElement("button");
        b.className = "tex-item" + (it.id === r.sel ? " on" : "");
        b.title = it.name + (it.tint ? " (temanın rengine boyanır)" : "");
        b.style.backgroundImage = `url("${it.thumb}")`;
        b.innerHTML = `<span>${it.name.replace(/[<>&]/g, "")}</span>`;
        b.onclick = () => {
          grid.querySelectorAll(".tex-item.on").forEach(x => x.classList.remove("on"));
          b.classList.add("on");
          $("texTint").checked = !!it.tint;
          $("texTint").disabled = false;
          do_("tex_set", { id: it.id });
        };
        return b;
      }));
    }).catch(() => {});
  }
  $("texTint").onchange = () => do_("tex_tint", { value: $("texTint").checked }).then(() => { texKey = ""; });
  window.addEventListener("skye-look", e => { lastLook = e.detail || {}; if (!menu.hidden) syncMenu(); });
  const closeMenu = () => { menu.hidden = true; $("moreBtn").classList.remove("on"); };
  $("moreBtn").onclick = e => {
    e.stopPropagation();
    if (!menu.hidden) return closeMenu();
    syncMenu();
    menu.hidden = false;
    $("moreBtn").classList.add("on");
  };
  menu.onclick = e => e.stopPropagation();
  document.addEventListener("click", () => { if (!menu.hidden) closeMenu(); });
  document.addEventListener("keydown", e => { if (e.key === "Escape" && !menu.hidden) closeMenu(); });
  // kaydırırken hemen görünsün, bırakınca kaydedilsin
  range.oninput = () => { alphaVal.textContent = "%" + range.value; window.SkyeLook.setChatAlpha(range.value); };
  range.onchange = () => do_("chat_alpha", { value: +range.value });
  $("bgPick").onclick = () => $("bgFile").click();
  $("bgFile").onchange = () => {
    const f = $("bgFile").files[0];
    $("bgFile").value = "";
    if (!f) return;
    if (!/^image\//.test(f.type)) return toast("Bu bir resim değil");
    if (f.size > 40e6) return toast("Resim çok büyük (en çok 40 MB)");
    const r = new FileReader();
    r.onload = () => do_("bg_set", { data: r.result }).then(ok => ok && toast("Arka plan değişti"));
    r.readAsDataURL(f);
  };
  $("bgReset").onclick = () => do_("bg_clear").then(ok => ok && toast("Temanın arka planına döndü"));
  // sürükle-bırak: dosya pencerenin üstüne gelince bırakma alanı görünür
  let dragDepth = 0;
  const hasFiles = e => [...(e.dataTransfer?.types || [])].includes("Files");
  const showDrop = on => { $("dropZone").hidden = !on; if (!on) dragDepth = 0; };
  document.addEventListener("dragenter", e => { if (hasFiles(e)) { e.preventDefault(); dragDepth++; showDrop(true); } });
  document.addEventListener("dragleave", e => { if (hasFiles(e) && --dragDepth <= 0) showDrop(false); });
  document.addEventListener("dragover", e => { e.preventDefault(); if (hasFiles(e)) e.dataTransfer.dropEffect = "copy"; });
  document.addEventListener("drop", e => {
    e.preventDefault();
    showDrop(false);
    const list = [...(e.dataTransfer?.files || [])];
    if (!list.length) return;
    showChat();
    attachFiles(list);       // Skye meşgulse de eklenir; gönderme cevap bitince
  });
  window.addEventListener("blur", () => showDrop(false));

  msgs.addEventListener("click", e => {
    const b = e.target.closest(".copy");
    if (b) {
      navigator.clipboard.writeText(b.closest(".code").querySelector("code").innerText);
      b.textContent = "Kopyalandı ✓";
      setTimeout(() => (b.textContent = "Kopyala"), 1500);
      return;
    }
    const chip = e.target.closest(".chips button");
    if (chip && !busy) { input.value = chip.dataset.q; send(); }
  });

  $("brandIcon").innerHTML = skyeMascot();
  window.Skye = { api, do_, el, modal, toast, showChat, isBusy: () => busy };
  connect();
  input.focus();
})();
