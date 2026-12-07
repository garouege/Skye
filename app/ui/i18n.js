// Arayüz dili: Türkçe (asıl metinler) ya da İngilizce. Sayfadaki yazılar Türkçe yazılır; dil İngilizceyse bu dosya
// görünen yazıları ve title/placeholder/aria-label'ları sözlükten çevirir. Sohbet mesajları (kullanıcının yazdıkları,
// Skye'ın cevapları) burada çevrilmez: Skye'ın kendi mesajları Python tarafında (skye_i18n.py) çevrilip gelir.
(function () {
  const norm = s => s.replace(/\s+/g, " ").trim();

  const D = {
    // pencere ve kenar çubuğu
    "Dosyayı buraya bırak": "Drop the file here",
    "Skye içine bakıp anlatsın (yazı, Word, Excel, PDF, resim…)": "Skye will look inside and explain it (text, Word, Excel, PDF, image…)",
    "Simge durumuna küçült": "Minimize", "Büyüt / eski boyut": "Maximize / restore", "Kapat": "Close",
    "Kenar çubuğunu daralt": "Collapse sidebar", "Kenar çubuğunu genişlet": "Expand sidebar",
    "Hazır": "Ready", "Düşünüyor": "Thinking", "Düşünüyor…": "Thinking…", "Bağlantı bekleniyor…": "Waiting for connection…",
    "Yeni sohbet başlat": "Start a new chat", "Yeni sohbet": "New chat", "Sohbetler": "Chats", "Sohbet": "Chat",
    "Fotoğraf": "Photo",
    "Öğrendiklerimi gör": "See what I've learned", "Öğrendiklerim": "What I've learned", "Ayarlar": "Settings",
    "İsteklerin ve görevlerin burada toplanır (kalıcı, silinemez)": "Your requests and tasks are collected here (permanent, can't be deleted)",
    "İstekler": "Requests", "Görevler": "Tasks", "İstekler ve görevler": "Requests and tasks", "İstekler ve Görevler": "Requests and Tasks",
    "Adını değiştir": "Rename", "Sil": "Delete", "Sohbetin adı": "Chat name", "Ad değişti": "Renamed",
    "Sohbet silinsin mi?": "Delete this chat?", "Sohbet silindi": "Chat deleted",
    "Olmadı": "That didn't work", "Skye'a ulaşılamadı": "Couldn't reach Skye", "Skye şu an meşgul": "Skye is busy right now",
    "şimdi": "now", "dün": "yesterday",
    // görünüm menüsü
    "Görünüm seçenekleri": "Appearance options", "Temanın arka planı": "Theme background",
    "Seçili resim temanın rengine boyansın. Skye tek tonlu resimleri kendisi boyar, fotoğrafları boyamaz; yanlış tahmin ettiyse buradan değiştir.":
      "Tint the selected image with the theme color. Skye tints single-tone images by itself and leaves photos alone; change it here if it guessed wrong.",
    "Bu resmi temanın rengine boya": "Tint this image with the theme color",
    "Özel arka plan": "Custom background", "Bilgisayarından bir resim seç": "Pick an image from your computer",
    "Resim seç": "Choose image", "Temanın kendi arka planına dön": "Back to the theme's own background",
    "Varsayılan": "Default", "Sohbet kutusu saydamlığı": "Chat box transparency",
    "Bu bir resim değil": "That's not an image", "Resim çok büyük (en çok 40 MB)": "Image is too big (max 40 MB)",
    "Arka plan değişti": "Background changed", "Temanın arka planına döndü": "Back to the theme background",
    // yazma alanı ve mesajlar
    "Ekleri kaldır": "Remove attachments", "Dosya ya da fotoğraf ekle": "Attach a file or photo",
    "Skye'a bir şey yaz… (Enter: gönder, Shift+Enter: yeni satır)": "Write something to Skye… (Enter: send, Shift+Enter: new line)",
    "Gönder": "Send", "Durdur (Esc)": "Stop (Esc)", "Kaldır": "Remove", "dosya": "file",
    "Kopyala": "Copy", "Kopyalandı ✓": "Copied ✓", "Kopyalanamadı": "Couldn't copy", "Düzenle": "Edit",
    "Vazgeç": "Cancel", "Tamam": "OK", "Onayla": "Confirm", "Sohbete dön": "Back to chat",
    "Merhaba!": "Hello!",
    "Bir şey sor, bir uygulama aç, bir dosyayı okut ya da fotoğraf ekle.": "Ask something, open an app, have a file read or add a photo.",
    "Bugün hava nasıl?": "How's the weather today?", "Belgelerimde ne var?": "What's in my documents?",
    "Ekranıma bak": "Look at my screen", "Python örneği yaz": "Write a Python example",
    "Bana bir Python örneği yaz": "Write me a Python example", "Sor": "Ask",
    // ayarlar
    "Yükleniyor…": "Loading…", "Tema": "Theme", "Stil": "Style", "Mod": "Mode", "Gündüz": "Day", "Gece": "Night",
    "Renk": "Color", "Özel renk": "Custom color", "Dil": "Language",
    "Yeşil": "Green", "Mavi": "Blue", "Mor": "Purple", "Pembe": "Pink", "Kırmızı": "Red", "Turuncu": "Orange", "Altın": "Gold",
    "Öğrenme": "Learning", "senden öğrendiği": "learned from you", "bildiği cevap": "answers known",
    "Sorularına verdiğin cevaplardan kendiliğinden öğrensin": "Learn on its own from your answers to its questions",
    "Öğrendiklerimi aç": "Open what I've learned", "Öğrendiklerini gör": "See what it learned",
    "Öğrendiğim her şeyi sil": "Delete everything I've learned", "Öğrendiklerini unut": "Forget what it learned",
    "Nasıl öğretirsin:": "How to teach:", "'selam dersem merhaba de'": "'when I say hi, say hello'", "ya da": "or",
    "'oyun modu dediğimde Discord'u aç'": "'when I say game mode, open Discord'",
    ". Yanlış cevapta 'yanlış' de, doğrusunu yaz. Öğrendikleri bu bilgisayarda kalır. Bilmediği ya da güncel bir soruda (hava, kur, haber, 'X nedir') yalnızca o soru Vikipedi, Google Haberler, Open-Meteo ve döviz kuru servislerine gönderilir.":
      ". For a wrong answer say 'wrong' and write the right one. What it learns stays on this computer. For something it doesn't know or a current question (weather, exchange rate, news, 'what is X'), only that question is sent to Wikipedia, Google News, Open-Meteo and currency services.",
    "Davranış": "Behavior", "Ara sıra kendi kendine konuşsun": "Talk to itself now and then",
    "Windows açılınca otomatik başlasın": "Start automatically with Windows",
    ": her yerden sohbeti açar/kapatır.": ": opens/closes the chat from anywhere.",
    "Kısayol tuşları başka uygulamalar tarafından kullanılıyor.": "The shortcut keys are used by other apps.",
    "Ekran ve fare": "Screen and mouse", "Ekranıma bakabilsin": "Can look at my screen",
    "Ekranımı sürekli izlesin, ne yaptığımı anlasın": "Keep watching my screen to understand what I'm doing",
    "İzlerken ekran görüntüsüne de baksın (daha ayrıntılı, ekran kartını yorar)": "Look at screenshots while watching (more detail, heavier on the GPU)",
    "Faremi ve klavyemi kullanabilsin (tıklama, yazma, kısayollar)": "Can use my mouse and keyboard (clicks, typing, shortcuts)",
    "Hangi uygulamada olduğuma göre yorum yapsın": "Comment on the app I'm using",
    "Söyleyebileceklerin: 'ekranıma bak', 'ekranda Gönder var mı', 'Kaydet'e tıkla', 'aşağı kaydır', 'ekran görüntüsü al'. Skye fareyi götürürken fareni oynatırsan hemen durur. Ekran görüntüleri sadece bellekte, yerel modelle anlaşılır; hiçbir yere gönderilmez.":
      "Things you can say: 'look at my screen', 'is there a Send button on screen', 'click Save', 'scroll down', 'take a screenshot'. If you move your mouse while Skye is moving it, Skye stops right away. Screenshots stay in memory and are read by the local model; they're never sent anywhere.",
    "Hesaplarım": "My accounts", "Henüz kayıtlı hesap yok.": "No saved accounts yet.",
    "Hesabın adı (ör. ikinci)": "Account name (e.g. second)", "Uygulama (ör. Riot Client)": "App (e.g. Riot Client)",
    "Kullanıcı adı": "Username", "Şifre": "Password", "Hesabı güvenle kaydet": "Save the account securely", "Hesabı kaydet": "Save account",
    "Sonra sohbette": "Then in the chat just say", "'lol'e ikinci hesapla gir'": "'log into lol with the second account'",
    "'riot'ta ikinci hesabıma geç'": "'switch to my second account in riot'",
    "demen yeterli. Şifre Windows'un kendi şifrelemesiyle (DPAPI) saklanır; yalnızca bu bilgisayardaki senin Windows hesabın açabilir. Sohbete, dil modeline ve sohbet geçmişine hiç girmez. Skye onu yalnızca Windows'un şifre alanı dediği kutuya yazar; doğrulama kodu ya da 'robot değilim' çıkarsa durur ve sana bırakır.":
      ". The password is stored with Windows' own encryption (DPAPI); only your Windows account on this computer can open it. It never enters the chat, the language model or the chat history. Skye only types it into a box Windows calls a password field; if a verification code or 'I'm not a robot' shows up, it stops and leaves it to you.",
    "Skye'ın senin hakkında bildikleri": "What Skye knows about you", "Unut": "Forget",
    "Bildiklerimi sil": "Delete what I know", "Tümünü sil": "Delete all",
    "Henüz bir şey bilmiyor. Kendinden bahset: 'Antalya'da yaşıyorum', 'yaşım 19', 'bilgisayar mühendisliği okuyorum'…":
      "It doesn't know anything yet. Tell it about yourself: 'I live in Antalya', 'I'm 19', 'I study computer engineering'…",
    "Temizlik": "Cleanup", "Bu sohbetin mesajlarını sil": "Delete this chat's messages",
    "Bu sohbetin geçmişini sil": "Clear this chat's history", "Tüm hatırlatmaları sil": "Delete all reminders",
    "Hatırlatmaları sil": "Delete reminders",
    "Öğrendiklerini unutsun mu?": "Forget what it learned?",
    "Skye senden öğrendiği her şeyi unutacak. Temel bilgileri kalır.": "Skye will forget everything it learned from you. Its basic knowledge stays.",
    "Hesap silinsin mi?": "Delete this account?", "Hesap silindi": "Account deleted",
    "Uygulama, kullanıcı adı ve şifre gerekli": "App, username and password are required", "Hesap kaydedildi": "Account saved",
    "Hepsi silinsin mi?": "Delete all of it?", "Skye'ın senin hakkında bildiği her şey silinecek.": "Everything Skye knows about you will be deleted.",
    "Sohbet geçmişi silinsin mi?": "Clear the chat history?",
    "Açık sohbetteki bütün mesajlar silinecek. Bu geri alınamaz.": "All messages in the open chat will be deleted. This can't be undone.",
    "Sohbet geçmişi silindi": "Chat history cleared", "Hatırlatmalar silinsin mi?": "Delete reminders?",
    "Kurduğun bütün hatırlatmalar silinecek.": "All reminders you set will be deleted.", "Hatırlatmalar silindi": "Reminders deleted",
    "Ekrandan renk al": "Pick a color from the screen", "Renk tonu": "Hue", "Vazgeç (Esc)": "Cancel (Esc)", "Uygula (Enter)": "Apply (Enter)",
    "Skye meşgul, birazdan tekrar dene.": "Skye is busy, try again in a moment.", "Bilinmeyen ayar": "Unknown setting",
    // öğrendiklerim
    "Ara…": "Search…", "Sadece senden öğrendikleri": "Only what it learned from you", "Yeni bir şey öğret": "Teach something new",
    "Sen": "You", "ör. selam": "e.g. hi", "ör. Merhaba, nasılsın?": "e.g. Hello, how are you?", "Bu cevabı öğret": "Teach this answer",
    "Öğret": "Teach", "Komut öğretmek için sohbette": "To teach a command, say", "de.": "in the chat.",
    "İki kutuyu da doldur": "Fill in both boxes", "Öğrendim, teşekkürler!": "Got it, thanks!",
    "Eşleşen bir şey yok.": "Nothing matches.", "Henüz bir şey yok. Aşağıdan ya da sohbetten öğretebilirsin.": "Nothing yet. You can teach it below or in the chat.",
    "komut": "command", "öğretti": "taught", "sohbetten": "from chat", "temel": "basic",
  };
  const AYLAR = { Oca: "Jan", "Şub": "Feb", Mar: "Mar", Nis: "Apr", May: "May", Haz: "Jun", Tem: "Jul", "Ağu": "Aug", Eyl: "Sep", Eki: "Oct", Kas: "Nov", Ara: "Dec" };
  // yazının içine değer giren (dinamik) yazılar
  const P = [
    [/^(\d+) (Oca|Şub|Mar|Nis|May|Haz|Tem|Ağu|Eyl|Eki|Kas|Ara)$/, (m, d, a) => `${AYLAR[a]} ${d}`],
    [/^(\d+) kayıt • (\d+) komut • senden öğrendiği: (\d+)( • ilk (\d+) gösteriliyor)?$/,
      (m, a, b, c, d, e) => `${a} entries • ${b} commands • learned from you: ${c}` + (d ? ` • showing first ${e}` : "")],
    [/^(\d+) dosya eklendi( \((\d+) fotoğraf\))?\. İstersen bir soru yaz\.$/,
      (m, n, x, i) => `${n} files added${x ? ` (${i} photos)` : ""}. Ask a question if you like.`],
    [/^(.+) eklendi\. İstersen bir soru yaz\.$/, (m, a) => `${a} added. Ask a question if you like.`],
    [/^'(.+)' sohbeti ve içindeki fotoğraflar silinecek\. Bu geri alınamaz\.$/, (m, a) => `The chat '${a}' and its photos will be deleted. This can't be undone.`],
    [/^'(.+)' hesabı ve kayıtlı şifresi Skye'dan silinecek\. Hesabın kendisine bir şey olmaz\.$/,
      (m, a) => `The account '${a}' and its saved password will be removed from Skye. The account itself is not affected.`],
    [/^'(.+)' okunamadı\.$/, (m, a) => `Couldn't read '${a}'.`],
    [/^(.+) \(temanın rengine boyanır\)$/, (m, a) => `${tr1(a)} (tinted with the theme color)`],
    [/^Ölçek %(\d+)$/, (m, a) => `Zoom ${a}%`],
    [/^(Ctrl|Alt|Shift|Win)(.*)Boşluk$/, (m, a, b) => `${a}${b}Space`],          // kısayol tuşunun adı
    [/^(.+) \(klasör ya da boş dosya\)$/, (m, a) => `${a} (folder or empty file)`],
    [/^(.+) \(en çok (\d+) dosya\)$/, (m, a, b) => `${a} (at most ${b} files)`],
    [/^(.+) \(toplam 40 MB'ı geçiyor\)$/, (m, a) => `${a} (over 40 MB in total)`],
    [/^(.+) · (\d+(?:\.\d+)?)$/, (m, a, b) => D[a] ? `${D[a]} · ${b}` : null],      // öğrendiklerim etiketi
  ];
  function tr1(s) {
    const k = norm(s);
    if (!k) return null;
    if (D[k]) return D[k];
    for (const [re, f] of P) { const m = k.match(re); if (m) { const r = f(...m); if (r) return r; } }
    return null;
  }

  // kullanıcının ya da Skye'ın yazdıkları çevrilmez (sohbet balonları, öğrendiklerim satırları, bildikleri, hesaplar)
  const SKIP = ".bubble, .msg, .k-q, .k-a, .facts, .accounts, textarea, script, style, .sk-mark";
  const ATTRS = ["title", "placeholder", "aria-label"];
  const orig = new WeakMap();          // metin düğümü -> {o: Türkçe asıl, s: gösterilen}
  const origA = new WeakMap();         // öğe -> {attr: {o, s}}
  let lang = "tr", busy = false;

  function doText(n) {
    const p = n.parentElement;
    if (!p || p.closest(SKIP)) return;
    let rec = orig.get(n);
    if (!rec || n.data !== rec.s) rec = { o: n.data };        // yazı uygulama tarafından değişti: yeni asıl
    let shown = rec.o;
    if (lang === "en") {
      const t = tr1(rec.o);
      if (t) { const lead = rec.o.match(/^\s*/)[0], tail = rec.o.match(/\s*$/)[0]; shown = lead + t + tail; }
    }
    rec.s = shown;
    orig.set(n, rec);
    if (n.data !== shown) n.data = shown;
  }
  function doAttrs(el) {
    if (el.closest(SKIP) && !el.matches("textarea")) return;
    let recs = origA.get(el) || {};
    for (const a of ATTRS) {
      if (!el.hasAttribute(a)) continue;
      const v = el.getAttribute(a);
      let r = recs[a];
      if (!r || v !== r.s) r = { o: v };
      const t = lang === "en" ? tr1(r.o) : null;
      r.s = t || r.o;
      recs[a] = r;
      if (v !== r.s) el.setAttribute(a, r.s);
    }
    origA.set(el, recs);
  }
  function walk(root) {
    if (root.nodeType === 3) { doText(root); return; }
    if (root.nodeType !== 1) return;
    doAttrs(root);
    const tw = document.createTreeWalker(root, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT);
    let n;
    while ((n = tw.nextNode())) n.nodeType === 3 ? doText(n) : doAttrs(n);
  }

  const mo = new MutationObserver(list => {
    if (busy) return;
    busy = true;
    try {
      for (const m of list) {
        if (m.type === "childList") m.addedNodes.forEach(walk);
        else if (m.type === "characterData") doText(m.target);
        else if (m.type === "attributes") doAttrs(m.target);
      }
    } finally { mo.takeRecords(); busy = false; }
  });

  function setLang(l) {
    l = l === "en" ? "en" : "tr";
    if (l === lang && document.documentElement.lang === l) return;
    lang = l;
    document.documentElement.lang = l;
    try { localStorage.setItem("skyeLang", l); } catch (_) {}
    busy = true;
    try { walk(document.body); } finally { mo.takeRecords(); busy = false; }
  }

  // açılışta son bilinen dil (tema gelene kadar yazılar Türkçe görünüp sonra değişmesin)
  try { lang = localStorage.getItem("skyeLang") === "en" ? "en" : "tr"; } catch (_) {}
  document.documentElement.lang = lang;
  function start() {
    walk(document.body);
    mo.observe(document.body, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ATTRS });
  }
  if (document.body) start(); else document.addEventListener("DOMContentLoaded", start);
  // tema bilgisi gelince (app.js her tema olayında yayar) dil ondan alınır
  window.addEventListener("skye-look", e => e.detail && e.detail.lang && setLang(e.detail.lang));
  window.SkyeI18n = { setLang, t: s => (lang === "en" && tr1(s)) || s, get lang() { return lang; } };
})();
