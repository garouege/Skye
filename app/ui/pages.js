// Ayarlar ve Öğrendiklerim sayfaları (Skye'ın Tk penceresindeki bölümlerin HTML hâli).
(function () {
  const S = window.Skye, $ = id => document.getElementById(id);
  const esc = s => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  let current = null;

  function open(name) {
    current = name;
    $("chatView").hidden = true;
    $("pageView").hidden = false;
    document.querySelectorAll(".nav-btn").forEach(b => b.classList.toggle("active", b.dataset.page === name));
    $("pageTitle").textContent = name === "settings" ? "Ayarlar" : "Öğrendiklerim";
    $("page").innerHTML = `<div class="loading">Yükleniyor…</div>`;
    $("page").scrollTop = 0;
    (name === "settings" ? settings() : knowledge());
  }

  // seçili sayfanın simgesine yeniden tıklamak en son sohbete döndürür
  document.querySelectorAll(".nav-btn").forEach(b => b.onclick = () => {
    if (current === b.dataset.page && !$("pageView").hidden) { current = null; S.showChat(); }
    else open(b.dataset.page);
  });
  $("backBtn").onclick = () => { current = null; S.showChat(); };
  // Skye'ın menüsünden 'Ayarlar' / 'Öğrendiklerim' seçilince (pencere açıkken ya da o sayfayla açılınca)
  window.addEventListener("skye-page", e => open(e.detail));
  const startPage = new URLSearchParams(location.search).get("p");
  if (startPage === "settings" || startPage === "knowledge") setTimeout(() => open(startPage), 300);
  window.addEventListener("skye-theme", () => { if (current === "settings") settings(true); });

  const card = (title, body, hint) =>
    `<section class="card"><h3>${title}</h3>${body}${hint ? `<p class="hint">${hint}</p>` : ""}</section>`;
  const sw = (key, label, on) =>
    `<label class="switch-row"><span>${label}</span><input type="checkbox" data-key="${key}" ${on ? "checked" : ""}><i class="switch"></i></label>`;
  const seg = (name, items, active) =>
    `<div class="seg" data-seg="${name}">` + items.map(([v, t]) =>
      `<button data-v="${v}" title="${t}" class="${String(v) === String(active) ? "on" : ""}">${t}</button>`).join("") + `</div>`;

  // ---------------------------------------------------------------- ayarlar
  async function settings(keepScroll) {
    const top = $("page").scrollTop;
    const s = await S.api("/api/settings");
    if (s.ok === false) { $("page").innerHTML = `<div class="loading">${esc(s.why)}</div>`; return; }
    if (current !== "settings") return;
    const t = s.theme, acc = (s.accent || "").toLowerCase();
    const preset = Object.values(s.accents).map(c => c.toLowerCase());
    const html =
      card("Tema",
        `<div class="set-row"><span class="lbl">Stil</span>${seg("style", Object.entries(s.styles), t.style)}</div>
         <div class="set-row"><span class="lbl">Mod</span>${seg("night", [["false", "Gündüz"], ["true", "Gece"]], String(!!t.night))}</div>
         <div class="set-row"><span class="lbl">Renk</span><div class="swatches">` +
        Object.entries(s.accents).map(([n, c]) =>
          `<button class="swatch ${c.toLowerCase() === acc ? "on" : ""}" style="--c:${c}" data-color="${c}" title="${esc(n)}"></button>`).join("") +
        `<span class="cp-anchor"><button class="swatch custom ${preset.includes(acc) ? "" : "on"}" id="customColor"
           title="Özel renk" style="--c:${esc(s.accent)}" data-value="${esc(s.accent)}"></button></span></div></div>
         <div class="set-row"><span class="lbl">Dil</span><div class="seg" data-seg="lang">` +
        [["tr", "Türkçe"], ["en", "English"]].map(([v, n]) =>
          `<button data-v="${v}" class="${(t.lang || "tr") === v ? "on" : ""}" translate="no">${n}</button>`).join("") +
        `</div></div>`) +
      card("Öğrenme",
        `<div class="stats"><div><b>${s.learned}</b><span>senden öğrendiği</span></div><div><b>${s.total}</b><span>bildiği cevap</span></div></div>` +
        sw("passive_learning", "Sorularına verdiğin cevaplardan kendiliğinden öğrensin", s.toggles.passive_learning) +
        `<div class="btn-row"><button class="btn primary" id="goKnow" title="Öğrendiklerimi aç">Öğrendiklerini gör</button>
           <button class="btn danger-soft" id="forgetAll" title="Öğrendiğim her şeyi sil">Öğrendiklerini unut</button></div>`,
        "Nasıl öğretirsin: <i>'selam dersem merhaba de'</i> ya da <i>'oyun modu dediğimde Discord'u aç'</i>. Yanlış cevapta 'yanlış' de, doğrusunu yaz. " +
        "Öğrendikleri bu bilgisayarda kalır. Bilmediği ya da güncel bir soruda (hava, kur, haber, 'X nedir') yalnızca o soru Vikipedi, Google Haberler, Open-Meteo ve döviz kuru servislerine gönderilir.") +
      card("Davranış",
        sw("chatter", "Ara sıra kendi kendine konuşsun", s.toggles.chatter) +
        `<label class="switch-row"><span>Windows açılınca otomatik başlasın</span><input type="checkbox" id="startup" ${s.startup ? "checked" : ""}><i class="switch"></i></label>`,
        s.hotkey ? `<b>${esc(s.hotkey)}</b>: her yerden sohbeti açar/kapatır.` : "Kısayol tuşları başka uygulamalar tarafından kullanılıyor.") +
      card("Ekran ve fare",
        sw("screen_access", "Ekranıma bakabilsin", s.toggles.screen_access) +
        sw("screen_watch", "Ekranımı sürekli izlesin, ne yaptığımı anlasın", s.toggles.screen_watch) +
        sw("screen_watch_vision", "İzlerken ekran görüntüsüne de baksın (daha ayrıntılı, ekran kartını yorar)", s.toggles.screen_watch_vision) +
        sw("mouse_access", "Faremi ve klavyemi kullanabilsin (tıklama, yazma, kısayollar)", s.toggles.mouse_access) +
        sw("screen_comments", "Hangi uygulamada olduğuma göre yorum yapsın", s.toggles.screen_comments),
        "Söyleyebileceklerin: 'ekranıma bak', 'ekranda Gönder var mı', 'Kaydet'e tıkla', 'aşağı kaydır', 'ekran görüntüsü al'. " +
        "Skye fareyi götürürken fareni oynatırsan hemen durur. Ekran görüntüleri sadece bellekte, yerel modelle anlaşılır; hiçbir yere gönderilmez.") +
      card("Hesaplarım",
        ((s.accounts || []).length
          ? `<ul class="facts accounts">` + s.accounts.map(a =>
              `<li><span><b>${esc(a.label)}</b> · ${esc(a.app)} · <span class="muted">${esc(a.user)}</span></span>` +
              `<button class="x" data-acc="${esc(a.id)}" data-name="${esc(a.label)}" title="Sil">×</button></li>`).join("") + `</ul>`
          : `<p class="muted">Henüz kayıtlı hesap yok.</p>`) +
        `<div class="acc-form">
           <input class="field" id="accLabel" placeholder="Hesabın adı (ör. ikinci)" maxlength="40" autocomplete="off">
           <input class="field" id="accApp" placeholder="Uygulama (ör. Riot Client)" maxlength="60" autocomplete="off">
           <input class="field" id="accUser" placeholder="Kullanıcı adı" maxlength="120" autocomplete="off">
           <input class="field" id="accPass" type="password" placeholder="Şifre" maxlength="200" autocomplete="new-password">
           <button class="btn primary" id="accAdd" title="Hesabı güvenle kaydet">Hesabı kaydet</button>
         </div>`,
        "Sonra sohbette <i>'lol'e ikinci hesapla gir'</i> ya da <i>'riot'ta ikinci hesabıma geç'</i> demen yeterli. " +
        "Şifre Windows'un kendi şifrelemesiyle (DPAPI) saklanır; yalnızca bu bilgisayardaki senin Windows hesabın açabilir. " +
        "Sohbete, dil modeline ve sohbet geçmişine hiç girmez. Skye onu yalnızca Windows'un şifre alanı dediği kutuya yazar; " +
        "doğrulama kodu ya da 'robot değilim' çıkarsa durur ve sana bırakır.") +
      card("Skye'ın senin hakkında bildikleri",
        (s.facts.length
          ? `<ul class="facts">` + s.facts.map((f, i) =>
              `<li><span>${esc(f)}</span><button class="x" data-fact="${i}" title="Unut">×</button></li>`).join("") + `</ul>
             <div class="btn-row"><button class="btn danger-soft" id="factsClear" title="Bildiklerimi sil">Tümünü sil</button></div>`
          : `<p class="muted">Henüz bir şey bilmiyor. Kendinden bahset: 'Antalya'da yaşıyorum', 'yaşım 19', 'bilgisayar mühendisliği okuyorum'…</p>`)) +
      card("Temizlik",
        `<div class="btn-row"><button class="btn danger-soft" id="chatClear" title="Bu sohbetin mesajlarını sil">Bu sohbetin geçmişini sil</button>
           <button class="btn danger-soft" id="remClear" title="Tüm hatırlatmaları sil">Hatırlatmaları sil</button></div>`);
    $("page").innerHTML = `<div class="cards${keepScroll ? " still" : ""}">${html}</div>`;   // yenilemede kayma animasyonu olmasın
    if (keepScroll) $("page").scrollTop = top;
    bindSettings();
  }

  function bindSettings() {
    const page = $("page");
    page.querySelectorAll(".seg").forEach(segEl => segEl.onclick = e => {
      const b = e.target.closest("button");
      if (!b || b.classList.contains("on")) return;
      segEl.querySelectorAll("button").forEach(x => x.classList.toggle("on", x === b));
      if (segEl.dataset.seg === "lang") {
        if (window.SkyeI18n) window.SkyeI18n.setLang(b.dataset.v);     // pencere hemen değişsin
        S.do_("lang", { lang: b.dataset.v });
        return;
      }
      const d = segEl.dataset.seg === "style" ? { style: b.dataset.v } : { night: b.dataset.v === "true" };
      S.do_("theme", d);
    });
    page.querySelectorAll(".swatch[data-color]").forEach(b => b.onclick = () => {
      page.querySelectorAll(".swatch").forEach(x => x.classList.toggle("on", x === b));
      S.do_("theme", { accent: b.dataset.color });
    });
    const cc = $("customColor");
    if (cc) cc.onclick = e => { e.stopPropagation(); colorPicker(cc, cc.dataset.value, hex => S.do_("theme", { accent: hex })); };
    page.querySelectorAll("input[data-key]").forEach(i => i.onchange = () =>
      S.do_("toggle", { key: i.dataset.key, value: i.checked }).then(ok => { if (!ok) i.checked = !i.checked; }));
    const st = $("startup");
    if (st) st.onchange = () => S.do_("startup", { value: st.checked }).then(ok => { if (!ok) st.checked = !st.checked; });
    $("goKnow").onclick = () => open("knowledge");
    $("forgetAll").onclick = async () => {
      if (await S.modal({ title: "Öğrendiklerini unutsun mu?", text: "Skye senden öğrendiği her şeyi unutacak. Temel bilgileri kalır.", ok: "Unut", danger: true }))
        S.do_("forget_learned").then(ok => ok && settings(true));
    };
    page.querySelectorAll(".x[data-acc]").forEach(b => b.onclick = async () => {
      if (await S.modal({ title: "Hesap silinsin mi?", text: `'${b.dataset.name}' hesabı ve kayıtlı şifresi Skye'dan silinecek. Hesabın kendisine bir şey olmaz.`, ok: "Sil", danger: true }))
        S.do_("account_delete", { id: b.dataset.acc }).then(ok => ok && (S.toast("Hesap silindi"), settings(true)));
    });
    const accAdd = $("accAdd");
    if (accAdd) accAdd.onclick = () => {
      const v = id => $(id).value.trim();
      const pass = $("accPass").value;
      if (!v("accApp") || !v("accUser") || !pass) return S.toast("Uygulama, kullanıcı adı ve şifre gerekli");
      accAdd.disabled = true;
      S.do_("account_add", { label: v("accLabel"), app: v("accApp"), user: v("accUser"), password: pass }).then(ok => {
        $("accPass").value = "";                 // şifre sayfada kalmasın
        accAdd.disabled = false;
        if (ok) { S.toast("Hesap kaydedildi"); settings(true); }
      });
    };
    page.querySelectorAll(".x[data-fact]").forEach(b => b.onclick = () =>
      S.do_("fact_delete", { index: +b.dataset.fact }).then(ok => ok && settings(true)));
    const fc = $("factsClear");
    if (fc) fc.onclick = async () => {
      if (await S.modal({ title: "Hepsi silinsin mi?", text: "Skye'ın senin hakkında bildiği her şey silinecek.", ok: "Sil", danger: true }))
        S.do_("facts_clear").then(ok => ok && settings(true));
    };
    $("chatClear").onclick = async () => {
      if (await S.modal({ title: "Sohbet geçmişi silinsin mi?", text: "Açık sohbetteki bütün mesajlar silinecek. Bu geri alınamaz.", ok: "Sil", danger: true }))
        S.do_("chat_clear").then(ok => ok && S.toast("Sohbet geçmişi silindi"));
    };
    $("remClear").onclick = async () => {
      if (await S.modal({ title: "Hatırlatmalar silinsin mi?", text: "Kurduğun bütün hatırlatmalar silinecek.", ok: "Sil", danger: true }))
        S.do_("reminders_clear").then(ok => ok && S.toast("Hatırlatmalar silindi"));
    };
  }

  // ---------------------------------------------------------------- özel renk seçici
  // Windows'un kendi renk penceresine düğme eklenemediği için aynısı burada: renk alanı, ton çubuğu, damlalık,
  // R G B kutuları; ✓ seçili rengi uygular, ✕ (ya da Esc / dışarı tıklama) hiçbir şeyi değiştirmeden kapatır.
  const hexToRgb = h => { const m = /^#?([0-9a-f]{6})$/i.exec(h || ""); const n = parseInt(m ? m[1] : "76de4a", 16);
    return [n >> 16 & 255, n >> 8 & 255, n & 255]; };
  const rgbToHex = c => "#" + c.map(v => Math.round(v).toString(16).padStart(2, "0")).join("");
  function rgbToHsv([r, g, b]) {
    r /= 255; g /= 255; b /= 255;
    const mx = Math.max(r, g, b), mn = Math.min(r, g, b), d = mx - mn;
    let h = 0;
    if (d) h = mx === r ? ((g - b) / d) % 6 : mx === g ? (b - r) / d + 2 : (r - g) / d + 4;
    return [(h * 60 + 360) % 360, mx ? d / mx : 0, mx];
  }
  function hsvToRgb(h, s, v) {
    const f = n => { const k = (n + h / 60) % 6; return v - v * s * Math.max(0, Math.min(k, 4 - k, 1)); };
    return [f(5) * 255, f(3) * 255, f(1) * 255];
  }

  function colorPicker(anchor, value, onApply) {
    document.querySelector(".cpick")?.remove();
    let [h, s, v] = rgbToHsv(hexToRgb(value));
    const box = document.createElement("div");
    box.className = "cpick glass";
    box.innerHTML = `
      <div class="cp-sv"><div class="cp-knob"></div></div>
      <div class="cp-mid">
        ${window.EyeDropper ? `<button class="cp-eye" title="Ekrandan renk al"><svg viewBox="0 0 24 24"><path d="M14 4l6 6-2 2-6-6zM12 6l-8 8v4h4l8-8"/></svg></button>` : ""}
        <div class="cp-prev"></div>
        <input type="range" class="cp-hue" min="0" max="359" title="Renk tonu">
      </div>
      <div class="cp-rgb">${["R", "G", "B"].map(n =>
        `<label><input type="number" min="0" max="255" data-c="${n}"><span>${n}</span></label>`).join("")}</div>
      <div class="cp-acts">
        <button class="cp-btn no" title="Vazgeç (Esc)"><svg viewBox="0 0 24 24"><path d="M6 6l12 12M18 6L6 18"/></svg></button>
        <button class="cp-btn yes" title="Uygula (Enter)"><svg viewBox="0 0 24 24"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg></button>
      </div>`;
    document.body.appendChild(box);        // kartların üstünde dursun (kart içinde kesilmesin / altta kalmasın)
    const place = () => {                  // düğmenin altına; sığmazsa üstüne, yanlardan ekran dışına taşmasın
      const a = anchor.getBoundingClientRect(), w = box.offsetWidth, hgt = box.offsetHeight;
      let top = a.bottom + 10;
      if (top + hgt > innerHeight - 8) top = Math.max(8, a.top - hgt - 10);
      box.style.left = Math.max(8, Math.min(innerWidth - w - 8, a.left + a.width / 2 - w / 2)) + "px";
      box.style.top = top + "px";
    };
    place();
    $("page").addEventListener("scroll", () => box.isConnected && place(), { passive: true });
    window.addEventListener("resize", () => box.isConnected && place());
    const sv = box.querySelector(".cp-sv"), knob = box.querySelector(".cp-knob"), hue = box.querySelector(".cp-hue"),
      prev = box.querySelector(".cp-prev"), nums = [...box.querySelectorAll(".cp-rgb input")];

    function paint(fromNums) {
      const rgb = hsvToRgb(h, s, v);
      sv.style.background = `linear-gradient(transparent, #000), linear-gradient(90deg, #fff, hsl(${h} 100% 50%))`;
      knob.style.left = s * 100 + "%";
      knob.style.top = (1 - v) * 100 + "%";
      knob.style.background = prev.style.background = rgbToHex(rgb);
      hue.value = Math.round(h);
      if (!fromNums) nums.forEach((n, i) => n.value = Math.round(rgb[i]));
    }
    const setRgb = rgb => { [h, s, v] = rgbToHsv(rgb); paint(); };

    function drag(e) {
      const r = sv.getBoundingClientRect();
      s = Math.max(0, Math.min(1, (e.clientX - r.left) / r.width));
      v = 1 - Math.max(0, Math.min(1, (e.clientY - r.top) / r.height));
      paint();
    }
    sv.onpointerdown = e => { sv.setPointerCapture(e.pointerId); drag(e); sv.onpointermove = drag; };
    sv.onpointerup = () => { sv.onpointermove = null; };
    hue.oninput = () => { h = +hue.value; paint(); };
    nums.forEach(n => n.oninput = () => {
      const rgb = nums.map(x => Math.max(0, Math.min(255, +x.value || 0)));
      [h, s, v] = rgbToHsv(rgb);
      paint(true);
    });
    const eye = box.querySelector(".cp-eye");
    if (eye) eye.onclick = async () => {
      try { setRgb(hexToRgb((await new EyeDropper().open()).sRGBHex)); } catch (_) { /* vazgeçildi */ }
    };

    const close = () => { box.remove(); document.removeEventListener("pointerdown", outside, true); document.removeEventListener("keydown", keys, true); };
    const apply = () => { const hex = rgbToHex(hsvToRgb(h, s, v)); close(); anchor.dataset.value = hex; onApply(hex); };
    const outside = e => { if (!box.contains(e.target) && e.target !== anchor) close(); };
    const keys = e => {
      if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); close(); }
      else if (e.key === "Enter") { e.preventDefault(); apply(); }
    };
    box.querySelector(".no").onclick = close;
    box.querySelector(".yes").onclick = apply;
    document.addEventListener("pointerdown", outside, true);
    document.addEventListener("keydown", keys, true);
    paint();
  }

  // ---------------------------------------------------------------- öğrendiklerim
  let kq = "", konly = true, ktimer = null;

  async function knowledge() {
    $("page").innerHTML = `<div class="cards">
      <section class="card">
        <div class="search-row">
          <div class="search"><svg viewBox="0 0 24 24"><circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5"/></svg>
            <input class="field bare" id="kSearch" placeholder="Ara…" value="${esc(kq)}"></div>
          <label class="switch-row compact"><span>Sadece senden öğrendikleri</span><input type="checkbox" id="kOnly" ${konly ? "checked" : ""}><i class="switch"></i></label>
        </div>
        <div class="k-count" id="kCount"></div>
        <div class="k-list" id="kList"></div>
      </section>
      <section class="card">
        <h3>Yeni bir şey öğret</h3>
        <div class="teach">
          <label>Sen<input class="field" id="tQ" placeholder="ör. selam"></label>
          <label>Skye<input class="field" id="tA" placeholder="ör. Merhaba, nasılsın?"></label>
          <button class="btn primary" id="tGo" title="Bu cevabı öğret">Öğret</button>
        </div>
        <p class="hint">Komut öğretmek için sohbette <i>'oyun modu dediğimde Discord'u aç'</i> de.</p>
      </section></div>`;
    $("kSearch").oninput = e => { kq = e.target.value; clearTimeout(ktimer); ktimer = setTimeout(fillK, 180); };
    $("kOnly").onchange = e => { konly = e.target.checked; fillK(); };
    const teach = () => {
      const q = $("tQ").value.trim(), a = $("tA").value.trim();
      if (!q || !a) return S.toast("İki kutuyu da doldur");
      S.do_("teach", { q, a }).then(ok => { if (ok) { $("tQ").value = $("tA").value = ""; S.toast("Öğrendim, teşekkürler!"); fillK(); } });
    };
    $("tGo").onclick = teach;
    $("tA").onkeydown = e => { if (e.key === "Enter") teach(); };
    fillK();
  }

  async function fillK() {
    const r = await S.api(`/api/knowledge?q=${encodeURIComponent(kq)}&only=${konly ? 1 : 0}`);
    if (current !== "knowledge" || !$("kList")) return;
    if (r.ok === false) { $("kList").innerHTML = `<p class="muted">${esc(r.why)}</p>`; return; }
    $("kCount").textContent = `${r.count} kayıt  •  ${r.macros} komut  •  senden öğrendiği: ${r.learned}` + (r.count > r.rows.length ? `  •  ilk ${r.rows.length} gösteriliyor` : "");
    $("kList").innerHTML = r.rows.length ? r.rows.map(x => `
      <div class="k-row ${x.kind}${x.low ? " low" : ""}">
        <div class="k-q">${x.kind === "macro" ? "⚙ " : ""}${esc(x.q)}</div>
        <div class="k-a">${esc(x.a)}</div>
        <span class="tag">${esc(x.tag)}${x.score != null ? ` · ${x.score}` : ""}</span>
        <button class="x" data-kind="${x.kind}" data-key="${esc(x.key)}" title="Unut">×</button>
      </div>`).join("")
      : `<p class="muted">${kq ? "Eşleşen bir şey yok." : "Henüz bir şey yok. Aşağıdan ya da sohbetten öğretebilirsin."}</p>`;
    $("kList").querySelectorAll(".x").forEach(b => b.onclick = () =>
      S.do_("forget", { kind: b.dataset.kind, key: b.dataset.key }).then(ok => ok && fillK()));
  }
})();
