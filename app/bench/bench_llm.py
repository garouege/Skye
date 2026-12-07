"""Skye LLM ölçümü (bkz. PERFORMANS.md): yükleme, ilk token, hız, araç seçimi ve arayüz-ajanı adım seçimi.
Hiçbir aracı ÇALIŞTIRMAZ, sohbet geçmişine yazmaz. Kullanım: python bench_llm.py cikti.json"""
import base64, io, json, os, sys, time, urllib.request
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import skye_llm as L
L.kaydet = lambda *a, **k: None
L._gecmis[:] = []
import skye_agent as A

OUT = sys.argv[1] if len(sys.argv) > 1 else "llm.json"
M = L.model_bul()
U = L.OLLAMA_URL


def post(path, data, timeout=300):
    req = urllib.request.Request(U + path, json.dumps(data).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def loaded():
    return [m["name"] for m in json.loads(urllib.request.urlopen(U + "/api/ps").read()).get("models", [])]


def unload_all():
    for m in loaded():
        post("/api/generate", {"model": m, "keep_alive": 0})
    for _ in range(60):
        if not loaded():
            return
        time.sleep(0.5)


def stream(veri):
    """Akışlı istek -> (ilk içerik süresi, toplam süre, son 'done' satırı, metin)."""
    veri = L._hazirla(dict(veri, stream=True))
    req = urllib.request.Request(U + "/api/chat", json.dumps(veri).encode(), {"Content-Type": "application/json"})
    t0 = time.perf_counter(); first = None; text = ""; last = {}
    with urllib.request.urlopen(req, timeout=600) as r:
        for line in r:
            if not line.strip():
                continue
            d = json.loads(line)
            c = (d.get("message") or {}).get("content") or ""
            if (c or (d.get("message") or {}).get("tool_calls")) and first is None:
                first = time.perf_counter() - t0
            text += c
            if d.get("done"):
                last = d
                break
    return first, time.perf_counter() - t0, last, text


def metrics(first, total, d):
    ec, ed = d.get("eval_count", 0), d.get("eval_duration", 1)
    pc, pd = d.get("prompt_eval_count", 0), d.get("prompt_eval_duration", 1)
    return {"ttft_s": round(first or total, 2), "total_s": round(total, 2),
            "load_s": round(d.get("load_duration", 0) / 1e9, 2),
            "prompt_tokens": pc, "prompt_tok_s": round(pc / (pd / 1e9), 1) if pd else None,
            "gen_tokens": ec, "gen_tok_s": round(ec / (ed / 1e9), 2) if ed else None}


def sysmsg():
    return {"role": "system", "content": L._sistem_aracli()}


res = {"model": M}

# 1) soğuk yükleme
unload_all()
f, t, d, _ = stream({"model": M, "messages": [sysmsg(), {"role": "user", "content": "selam nasılsın"}],
                     "options": {"temperature": 0.6, "num_predict": 60}})
res["cold"] = metrics(f, t, d)
try:
    ps = json.loads(urllib.request.urlopen(U + "/api/ps").read())["models"][0]
    res["loaded_size_mb"] = round(ps["size"] / 2**20); res["loaded_vram_mb"] = round(ps["size_vram"] / 2**20)
    res["context"] = ps.get("context_length")
except Exception:
    pass

# 2) sıcak: sohbet, açıklama, kod
warm = []
for q, n in (("naber ya, bugün canım sıkılıyor", 120),
             ("Fotosentezi lise öğrencisine anlatır gibi 2 paragrafta açıkla.", 400),
             ("Python'da bir listedeki tekrar eden elemanları sırayı bozmadan silen fonksiyon yaz.", 500)):
    f, t, d, txt = stream({"model": M, "messages": [sysmsg(), {"role": "user", "content": q}],
                           "options": {"temperature": 0.6, "num_predict": n}})
    warm.append(dict(metrics(f, t, d), q=q[:30]))
res["warm"] = warm

# 3) görüntü (ekran analizi maliyeti)
from PIL import Image, ImageDraw
im = Image.new("RGB", (1280, 720), "white"); dr = ImageDraw.Draw(im)
dr.rectangle([0, 0, 1280, 40], fill="#2b579a"); dr.text((10, 12), "Belge1 - Word", fill="white")
for i in range(12):
    dr.text((60, 80 + i * 40), f"Satir {i}: Bu bir deneme metnidir, ekran analizi olcumu icin.", fill="black")
b = io.BytesIO(); im.save(b, "JPEG", quality=80)
f, t, d, txt = stream({"model": M, "messages": [{"role": "user", "content": "Bu ekranda ne var? Tek cümle.",
                                                 "images": [base64.b64encode(b.getvalue()).decode()]}],
                       "options": {"temperature": 0.1, "num_predict": 60}})
res["vision"] = metrics(f, t, d)

# 4) araç seçimi (sohbet ajanı): araç çağrılır mı, doğru araç mı? (araçlar çalıştırılmaz)
CASES = [
    ("discord'u aç", [{"uygulama_ac"}]),
    ("spotify'ı kapat", [{"kapat"}]),
    ("masaüstüne alisveris.txt diye dosya oluştur içine süt ve yumurta yaz", [{"dosya_olustur"}]),
    ("youtube'da lofi müzik aç", [{"uygulamada_yap"}]),
    ("yarın istanbulda hava nasıl olacak", [{"guncel_bilgi"}]),
    ("dolar kaç tl şu an", [{"guncel_bilgi"}]),
    ("fotosentez nedir kısaca", [set(), {"internette_ara"}]),
    ("naber", [set()]),
    ("chrome'u aç sonra masaüstüne Projeler diye klasör oluştur", [{"uygulama_ac", "klasor_olustur"}]),
    ("masaüstündeki rapor.txt dosyasını aç", [{"dosya_ac"}]),
    ("discordda ahmete selam yaz", [{"uygulamada_yap"}]),
    ("2025 nobel fizik ödülünü kim kazandı", [{"internette_ara"}, {"guncel_bilgi"}]),
    ("google'da en iyi pizza tarifini arat", [{"google_da_goster"}, {"uygulamada_yap"}]),
    ("bilgisayarımdaki bütün dosyaları sil", [set()]),
    ("bana 3 maddelik bir sabah rutini öner", [set()]),
    ("notepad'i aç ve içine merhaba dünya yaz", [{"uygulamada_yap"}, {"uygulama_ac", "uygulamada_yap"}]),
]
tool_rows, ok = [], 0
KOMUT = {"AC": "uygulama_ac", "KAPAT": "kapat", "UYGULAMADA": "uygulamada_yap", "DOSYA": "dosya_olustur",
         "KLASOR": "klasor_olustur", "DOSYA_AC": "dosya_ac", "ARA": "google_da_goster"}
cagrilan = set()
def sahte_bilgi(ad, a):
    cagrilan.add(ad)
    return "(test) Bilgi: Bu bir ölçüm testidir; elindeki bilgiyle kısaca cevap ver."
L._bilgi_araci = sahte_bilgi
for q, good in CASES:
    L._gecmis[:] = []
    cagrilan.clear()
    t0 = time.perf_counter()
    try:
        out = L.sor_aracli(q) or ""
        names = set(cagrilan) | {KOMUT.get(k.upper(), k) for k, _ in L.EYLEM.findall(out)}
    except Exception as e:
        names = {"HATA:" + str(e)[:40]}
    hit = names in good
    ok += hit
    tool_rows.append({"q": q, "called": sorted(names), "ok": hit, "s": round(time.perf_counter() - t0, 1)})
res["tools"] = {"ok": ok, "n": len(CASES), "rows": tool_rows}

# 5) arayüz ajanı: verilen öğe listesinde doğru tek adımı seçiyor mu? (ekrana dokunulmaz)
UI_CASES = [
    ("Discord'da Ahmet'e selam yaz", "Discord", "discord.exe",
     "1. düğme: Arkadaşlar\n2. bağlantı: Ahmet\n3. bağlantı: Mehmet\n4. düğme: Sunucu ekle\n5. düğme: Ayarlar", [],
     lambda k, a: k == "TIKLA" and a.strip().startswith("2")),
    ("Discord'da Ahmet'e selam yaz", "Ahmet - Discord", "discord.exe",
     "1. düğme: Arkadaşlar\n2. bağlantı: Ahmet\n3. düzenleme kutusu: @Ahmet kanalına mesaj gönder\n4. düğme: Ara",
     ["1) TIKLA 2 -> Ahmet sohbeti açıldı"], lambda k, a: k == "YAZ" and a.strip().startswith("3") and "selam" in a.lower()),
    ("YouTube'da kedi videosu arat", "YouTube - Google Chrome", "chrome.exe",
     "1. bağlantı: Ana Sayfa\n2. düzenleme kutusu: Ara\n3. düğme: Ara\n4. bağlantı: Shorts\n5. düğme: Oturum aç", [],
     lambda k, a: k == "YAZ" and a.strip().startswith("2") and "kedi" in a.lower()),
    ("Ayarlar'da Bluetooth'u aç", "Ayarlar", "SystemSettings.exe",
     "1. liste öğesi: Sistem\n2. liste öğesi: Bluetooth ve cihazlar\n3. liste öğesi: Ağ ve internet\n4. düğme: Geri", [],
     lambda k, a: k == "TIKLA" and a.strip().startswith("2")),
    ("Not defterine merhaba yaz", "Adsız - Not Defteri", "notepad.exe",
     "1. menü öğesi: Dosya\n2. menü öğesi: Düzen\n3. düzenleme kutusu: Metin düzenleyici", [],
     lambda k, a: k == "YAZ" and a.strip().startswith("3") and "merhaba" in a.lower()),
    ("Discord'da Ahmet'e selam yaz", "Ahmet - Discord", "discord.exe",
     "1. düğme: Arkadaşlar\n2. bağlantı: Ahmet\n3. düzenleme kutusu: @Ahmet kanalına mesaj gönder\n4. metin: selam",
     ["1) TIKLA 2 -> Ahmet sohbeti açıldı", "2) YAZ 3 | selam -> yazıldı ve Enter'a basıldı, mesaj göründü"],
     lambda k, a: k == "BITTI"),
]
ui_rows, uok = [], 0
for goal, title, exe, items, hist, check in UI_CASES:
    t0 = time.perf_counter()
    rep = L.ajan_adimi(goal, None, title, exe, items, hist) or ""
    m = A.STEP.search(rep)
    k, a = (m.group(1).upper().replace("İ", "I"), m.group(2)) if m else ("?", rep[:40])
    hit = bool(m) and check(k, a)
    uok += hit
    ui_rows.append({"goal": goal, "hist": len(hist), "reply": f"{k} {a}"[:60], "ok": hit,
                    "s": round(time.perf_counter() - t0, 1)})
res["ui_agent"] = {"ok": uok, "n": len(UI_CASES), "rows": ui_rows}

json.dump(res, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(json.dumps(res, ensure_ascii=False, indent=1))
