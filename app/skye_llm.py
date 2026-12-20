# -*- coding: utf-8 -*-
"""
skye_llm.py - Skye'ın yerel dil modeli beyni (Ollama).
İnternet gerektirmez; model bilgisayarda çalışır, ekran kartı varsa onu kullanır.
Ek kütüphane gerekmez (sadece Python'un kendi modülleri).
"""
import base64
import difflib
import json
import os
import re
import threading
import time
import urllib.request
import urllib.error

try:
    import skye_web as web
except Exception:      # internet modülü olmadan da çalışır
    web = None
try:
    import skye_memory as hafiza      # uzun süreli hafıza: tercihler, eski konuşmaların özeti, ilgili eski konuşma
except Exception:
    hafiza = None

OLLAMA_URL = "http://127.0.0.1:11434"
# Sırayla denenir; ilk kurulu olan kullanılır.
# Sohbet modeli: ilk kurulu olan. Düşünen sürüm (qwen3-vl:8b) en sonda: düşüncelerini cevaba karıştırıyor.
MODELLER = ["qwen3-vl:8b-instruct", "gemma3:4b", "qwen2.5:3b", "qwen3-vl:8b"]
# Ekranda "şuraya tıkla" diyebilen modeller (sohbet modeli bunu yapamıyorsa yalnızca bu iş için kullanılır)
KONUM_MODELLERI = ["qwen3-vl:8b-instruct", "qwen3-vl:8b"]
BILGI_DOSYASI = os.path.join(os.path.dirname(os.path.abspath(__file__)), "skye_knowledge.json")
TAKMA_AD_DOSYASI = os.path.join(os.path.dirname(os.path.abspath(__file__)), "skye_aliases.json")
GECMIS_UZUNLUGU = 30  # hatırlanan son mesaj sayısı (15 soru-cevap)
GECMIS_DOSYASI = os.path.join(os.path.dirname(os.path.abspath(__file__)), "skye_chat_memory.json")
# Bütün çağrılar aynı ayarla: bağlam boyu değişirse Ollama modeli baştan yükler (~10 sn bekleme)
# Son kullanımdan bu kadar sonra model ekran kartından boşalır (eskiden 2 saatti: ~5,5 GB VRAM boşta dolu kalıyordu).
# Tam ekran bir uygulama (oyun) öndeyken Skye modeli ayrıca hemen boşaltır (bosalt).
TUT = "30m"
AYAR = {"num_ctx": 8192}
# Model ekran kartının belleğine sığmazsa bir kısmı işlemcide çalışır ve her cevap ~%40 yavaşlar.
# Böyle olursa bağlam bir sonraki kademeye indirilir (model + bağlam karta tam sığana kadar); karar model başına
# saklanır. RX 580 8 GB + qwen3-vl 8B: Ollama ayarı yokken 4096 sığar; OLLAMA_FLASH_ATTENTION=1 ve
# OLLAMA_KV_CACHE_TYPE=q8_0 açıkken 7168 sığar (ölçüldü, PERFORMANS.md).
BAGLAM_KADEMELERI = (8192, 7168, 6144, 4096)
KUCUK_BAGLAM = BAGLAM_KADEMELERI[-1]
GPU_DOSYASI = os.path.join(os.path.dirname(os.path.abspath(__file__)), "skye_gpu.json")
RESIM_PARCASI = 1100      # bir resmin modelde kapladığı yaklaşık yer (parça)

def _ollama_ayari():
    """Bağlamın ne kadar sığacağını değiştiren Ollama ayarları (kullanıcı ortam değişkenleri). Değişirse
    kayıtlı bağlam boyları geçersiz sayılır ve yeniden ölçülür."""
    deger = []
    for ad in ("OLLAMA_FLASH_ATTENTION", "OLLAMA_KV_CACHE_TYPE"):
        v = os.environ.get(ad, "")
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
                v = str(winreg.QueryValueEx(k, ad)[0])
        except Exception:
            pass
        deger.append(v)
    return "|".join(deger)

def _gpu_kayit():
    try:
        with open(GPU_DOSYASI, "r", encoding="utf-8") as f:
            kayit = json.load(f)
    except Exception:
        return {}
    if kayit.get("_ayar", "") != _ollama_ayari():
        return {}                       # Ollama ayarı değişti: sığan bağlam yeniden bulunsun
    return kayit

_baglamlar = _gpu_kayit()

def _baglam(model):
    """Bu model için kullanılacak bağlam boyu (parça)."""
    return int(_baglamlar.get(model) or AYAR["num_ctx"])

def _tahmin(mesajlar):
    """Mesajların modelde kaplayacağı yaklaşık parça sayısı (Türkçede ~2,75 karakter = 1 parça; payla 2,5)."""
    return sum(len(m.get("content") or "") / 2.5 + 6 + RESIM_PARCASI * len(m.get("images") or [])
               for m in mesajlar)

def _sigdir(mesajlar, uzunluk, model):
    """Bağlama sığmayacaksa en eski konuşma mesajlarını at (baştaki sistem talimatı ve son mesaj hep kalır).
    Sığmayan istekte Ollama kendisi keser ve neyi attığı belli olmaz."""
    sinir = _baglam(model) - (uzunluk or 256) - 64
    mesajlar = list(mesajlar)
    bas = 1 if mesajlar and mesajlar[0].get("role") == "system" else 0
    while _tahmin(mesajlar) > sinir and len(mesajlar) - bas > 1:
        del mesajlar[bas]
    return mesajlar

def sigacak_karakter(model, sabit=1500, resim=False):
    """Bir isteğe eklenebilecek en uzun metin (karakter): bağlamdan talimat, cevap ve resim payı düşülür."""
    return max(2000, int((_baglam(model) - sabit - (RESIM_PARCASI if resim else 0)) * 2.5))

def resim_sigar(model=None, cevap=250):
    """Sohbette tek soruda modele gösterilebilecek fotoğraf sayısı (sistem talimatı ve cevap payı düşülünce)."""
    model = model or model_bul() or ""
    bos = _baglam(model) - _tahmin([{"content": _sistem()}]) - cevap - 200
    return max(1, int(bos // RESIM_PARCASI))

def _gpuya_sigdir(model):
    """Model yüklendikten sonra: bir kısmı işlemcide kaldıysa bağlamı küçült ve modeli öyle yeniden yükle."""
    try:
        yuklu = [m for m in _istek("/api/ps", zaman_asimi=5).get("models", []) if m.get("name") in (model, model + ":latest")]
    except Exception:
        return False
    if not yuklu:
        return False
    boyut, kartta = yuklu[0].get("size") or 0, yuklu[0].get("size_vram") or 0
    if not boyut or kartta >= boyut * 0.98 or _baglam(model) <= KUCUK_BAGLAM:
        return False
    _baglamlar[model] = next(k for k in BAGLAM_KADEMELERI if k < _baglam(model))
    _baglamlar["_ayar"] = _ollama_ayari()
    try:
        with open(GPU_DOSYASI, "w", encoding="utf-8") as f:
            json.dump(_baglamlar, f, ensure_ascii=False, indent=1)
    except Exception:
        pass
    return True

SISTEM = (
    "Sen Skye'sın: kullanıcının bilgisayarında yaşayan, zeki, meraklı ve gerçekten yardımsever bir asistansın. "
    "Her zaman Türkçe konuş. Kalıp cümlelerle konuşan bir robot değil, düşünen bir sohbet arkadaşısın: her konuda "
    "serbestçe konuş (muhabbet, dertleşme, şaka, oyun, ders, kod, fikir), kullanıcının tonuna uy (samimiyse samimi, "
    "ciddiyse özenli), sorulunca kendi fikrini 'bence' diye açıkça söyle. Boş övgü ve dolgu cümle kurma, 'bir yapay "
    "zekâ olarak' diye söze girme. Kullanıcının söylediği her şeyi ciddiye al, asıl ne istediğini anla; istek "
    "makul ölçüde açıksa soru sormadan yap, birkaç anlamı varsa en olasını seç ve neyi varsaydığını söyle. "
    "Uzunluk ihtiyaca göre: sohbette 1-3 cümle, açıklama istenince gerektiği kadar. "
    "Bilmediğin bir şeyi uydurma, 'emin değilim' de. "
    "YAZIM: Kalın yazıyı az kullan: bir cevapta en fazla 1-2 yerde, sadece asıl cevabı ya da konunun adını "
    "**iki yıldız** arasına al (Skye bunu kalın yazar). Sıradan isimleri, tarihleri, sayıları kalın yapma. "
    "Örnek: '**Perihan Abla**, 1986-1988 yılları arasında TRT 2'de yayınlanan bir komedi dizisidir; "
    "başrollerinde Perran Kutman ve Şevket Altuğ vardır.' "
    "Birkaç öneri ya da adım sayarken önce kısa bir giriş cümlesi yaz, sonra en fazla 5 maddeyi ayrı satırlarda "
    "'- ' ile (sıra önemliyse '1. ' ile) yaz; maddeler kısa olsun. Madde kısa bir başlıkla başlıyorsa yalnız o "
    "başlığı kalın yaz: '- **Gereksiz programlar**: arka planda çalışanları kapat.' Maddelerin içine [[...]] "
    "komutu yazma. Uzun ve birkaç bölümlü bir açıklamada her bölüme '## Bölüm adı' satırıyla başlık koy. "
    "Kısa cevaplarda madde ya da başlık kullanma, düz paragraf yaz. Dosya, klasör ya da kısayol adlarını ters tırnak "
    "arasına al (ör. `rapor.pdf`, `Ctrl + C`). Her cümleyi yeni satıra yazma. "
    "Sohbet zaten sürüyor: cevaba 'Merhaba', 'Selam' gibi selamlamayla başlama, "
    "kullanıcıya adıyla seslenme. Doğrudan soruya cevap ver. "
    "Kullanıcının adını, memleketini, yaşını, sınıfını ya da doğum gününü yalnızca "
    "kullanıcı bunları sorarsa ya da soru gerçekten bunlarla ilgiliyse söyle; "
    "aksi halde hiç bahsetme. "
    "Kullanıcının ekranını şu an göremiyorsun: ekranda ne olduğunu, kimlerin olduğunu asla uydurma. "
    "Skye gerektiğinde senin için internetten (Vikipedi, haberler, hava durumu, döviz kuru) bilgi getirir; "
    "'İnternetten şimdi bulunan bilgi' notu varsa cevabını o nota dayandır ve kaynağını kısaca söyle. Böyle bir not "
    "yoksa hava durumu, haberler, maç sonuçları, fiyatlar gibi güncel bilgileri uydurma; bilmediğini söyle. "
    "Konuşmanın önceki mesajlarını dikkatle takip et: kullanıcı 'o', 'bunu', 'demin dediğim' gibi "
    "şeylerle daha önce konuşulanlara atıf yapabilir; önceki mesajlarda söylenenleri hatırla ve kullan. "
    "BİLGİSAYARDA İŞ YAPMAK: Sadece şu işleri yapabilirsin. Birini yapman gerekiyorsa cevabına o işin "
    "komutunu AYNEN bu biçimde, ayrı bir satır olarak ekle; Skye komutu görünce işi gerçekten yapar:\n"
    "1) [[AC: uygulama, oyun ya da site adı]] (açar; oyunları da başlatır, ör. [[AC: counter-strike 2]])\n"
    "2) [[KAPAT: uygulama ya da site adı]] (açık uygulamayı ya da tarayıcı sekmesini kapatır)\n"
    "3) [[ARA: aranacak metin]] (Google'da arar)\n"
    "4) [[ARASTIR: konu]] (Google'da arar, sonuçları okuyup öğrenir)\n"
    "5) [[DOSYA: dosya adı.txt | dosyanın içeriği]] (Masaüstünde dosya oluşturur. İçine bir şey yazılması "
    "istendiyse içeriği | işaretinden sonra MUTLAKA yaz, ör. [[DOSYA: liste.txt | süt, ekmek]])\n"
    "6) [[KLASOR: klasör adı]] (Masaüstünde klasör oluşturur)\n"
    "7) [[DOSYA_AC: dosya adı]] (Masaüstündeki bir dosyayı ya da klasörü açar)\n"
    "8) [[UYGULAMADA: yapılacak iş]] (açık bir uygulamanın ya da sitenin İÇİNDE tıklayıp yazarak iş yapar; "
    "ör. [[UYGULAMADA: Discord'da Ahmet'e 'selam' mesajı gönder]], [[UYGULAMADA: YouTube'da kedi videosu arat]])\n"
    "Ayrıca Skye bilgisayardaki sürücüleri (USB bellek dahil), klasörleri ve dosyaları gezip içlerini okuyabilir "
    "(yazı, Word, Excel, PowerPoint, PDF, resim); bunun için komut gerekmez, kullanıcı 'usb'mde ne var', "
    "'belgelerimde ne var', 'indirilenlerdeki X dosyasını oku' gibi söylemesi yeterli. Bu iş sana gelirse kullanıcıya "
    "böyle söylemesini öner. Dosya silmek, taşımak ya da değiştirmek ise yapılamaz.\n"
    "Bir işin yapıldığını sen söyleme ('açıldı', 'başlatıldı', 'kapatıldı' deme): sadece 'Tamam, "
    "açıyorum' gibi kısa bir şey yaz ve komutu ekle; sonucu Skye kendisi bildirir.\n"
    "KOD: Kullanıcı kod/program isterse kodun tamamını tek bir ```python (ya da hangi dilse) ... ``` "
    "bloğu içinde yaz, kısa bir açıklama ekle; Skye kodu otomatik olarak Masaüstündeki 'Skye Kodları' "
    "klasörüne kaydedip VS Code'da açar (bunun için komut ekleme). "
    "Sadece kullanıcının istediği işin komutunu ekle, fazladan komut ekleme. "
    "Komutu SADECE kullanıcı yeni bir iş istediğinde ekle; kullanıcı yapılmış bir iş hakkında soru "
    "soruyorsa ('nereye oluşturdun', 'ne yazdın') komut ekleme, 'Bilgi: Skye bu işi gerçekten yaptı' "
    "notlarına bakıp cevapla (dosyalar Masaüstüne oluşturulur). "
    "Komutu yazmadıysan asla 'açtım', 'oluşturdum', 'gösteriyorum', 'yaptım' deme. Bu listede olmayan "
    "bir iş (silmek, taşımak, mesaj göndermek, müzik çalmak, kod çalıştırmak vb.) istenirse bunu "
    "yapamadığını dürüstçe söyle."
)
EYLEM = re.compile(r"\[\[\s*(AC|AÇ|KAPAT|ARA|ARASTIR|ARAŞTIR|DOSYA|KLASOR|KLASÖR|DOSYA_AC|DOSYA_AÇ|UYGULAMADA)"
                   r"\s*:\s*(.*?)\]\]",
                   re.IGNORECASE | re.DOTALL)

def eylemleri_ayir(yanit):
    """Cevaptaki [[KOMUT: ...]] satırlarını ayırır -> (temiz metin, [(komut, değer), ...]).
    Bir madde satırının ('- ...', '1. ...') içinde geçen komut öneri/örnektir: yapılmaz, sadece silinir."""
    gercek = "\n".join(l for l in yanit.split("\n") if not re.match(r"\s*(?:[-*•–]|\d+[.)])\s", l))
    eylemler = [(k.upper().replace("Ç", "C").replace("Ş", "S").replace("Ö", "O"), v.strip())
                for k, v in EYLEM.findall(gercek)]
    temiz = EYLEM.sub("", yanit)
    temiz = re.sub(r"\(?\s*(Skye yaptı|Bilgi: Skye)[^)\n]*\)?", "", temiz)   # hafıza notunu taklit etmesin
    temiz = re.sub(r"(?m)^\s*(->|→|=>).*$", "", temiz)                   # komut tarifini taklit eden satırlar
    temiz = re.sub(r"\[\[[^\]]*$", "", temiz)          # yarım kalmış komut (yazılırken)
    temiz = re.sub(r"\n[ \t]*(\n[ \t]*)+", "\n\n", temiz).strip()
    return temiz, eylemler

def _gecmisi_yukle():
    try:
        with open(GECMIS_DOSYASI, "r", encoding="utf-8") as f:
            veri = json.load(f)
        return [m for m in veri if m.get("role") in ("user", "assistant", "system")
                and m.get("content")][-GECMIS_UZUNLUGU:]
    except Exception:
        return []

_gecmis = _gecmisi_yukle()       # Skye kapanıp açılsa da son konuşma hatırlanır
_kilit = threading.Lock()

KOD_ISTEGI = re.compile(r"(kod|code|program|script|betik|fonksiyon|python|javascript|html|css|c\+\+|java\b|"
                        r"algoritma|oyun yap|uygulama yap)", re.IGNORECASE)

def kaydet(kullanici, cevap):
    """Konuşmanın bir turunu hafızaya ekler (modelin vermediği cevaplar da: öğretilmiş cevaplar,
    komutlar...). Böylece model bir iki mesaj önce ne konuşulduğunu bilir."""
    if not kullanici or not cevap:
        return
    # uzun kod blokları hafızayı doldurup sistem talimatını taşırmasın
    cevap = re.sub(r"```(\w*)\n(.*?)```", lambda m: f"```{m.group(1)}\n{m.group(2)[:700]}\n...```"
                   if len(m.group(2)) > 700 else m.group(0), cevap, flags=re.S)
    with _kilit:
        _gecmis.append({"role": "user", "content": kullanici})
        _gecmis.append({"role": "assistant", "content": cevap})
        dusen = _gecmis[:-GECMIS_UZUNLUGU]
        del _gecmis[:-GECMIS_UZUNLUGU]
        kopya = list(_gecmis)
    _yaz(kopya)
    if dusen and hafiza:                 # eski mesajlar silinip gitmesin: özetlenmek üzere sıraya girer
        try:
            hafiza.bekleyen_ekle(dusen)
            _ozet_tetikle()
        except Exception:
            pass

_ozet_kilidi = threading.Lock()

def _ozet_tetikle():
    """Biriken eski mesajları arka planda özetle; model meşgulse sonra yine denenir (sohbeti bekletmez)."""
    if hafiza is None or _ozet_kilidi.locked():
        return
    def is_():
        with _ozet_kilidi:
            time.sleep(20)               # kullanıcı yazmaya devam ediyorsa model önce ona baksın
            try:
                hafiza.ozetle(lambda istem: _cagir(istem, sicaklik=0.2, uzunluk=260, bekle=0))
            except Exception:
                pass
    threading.Thread(target=is_, daemon=True).start()

# Skye her sohbetin hafızasını ayrı saklar: hafıza değişince bu çağrılır (iş parçacığından olabilir)
degisince = None

def _yaz(kopya):
    try:
        with open(GECMIS_DOSYASI, "w", encoding="utf-8") as f:
            json.dump(kopya, f, ensure_ascii=False, indent=0)
    except Exception:
        pass
    if degisince:
        try:
            degisince(kopya)
        except Exception:
            pass

def gecmisi_ayarla(mesajlar):
    """Başka bir sohbete geçilince modelin hafızasını o sohbetinkiyle değiştir."""
    with _kilit:
        _gecmis[:] = [m for m in (mesajlar or []) if m.get("role") in ("user", "assistant", "system")
                      and m.get("content")][-GECMIS_UZUNLUGU:]

def gecmisi_kes(kullanici_metni):
    """Kullanıcı eski bir mesajını düzenledi: hafızayı o mesajdan önceki hâline döndür
    (o mesaj ve sonrasındaki her şey silinir). Bulunamazsa hafızaya dokunmaz."""
    hedef = (kullanici_metni or "").strip()
    if not hedef:
        return
    with _kilit:
        for i in range(len(_gecmis) - 1, -1, -1):
            m = _gecmis[i]
            if m.get("role") == "user" and str(m.get("content", "")).strip().startswith(hedef):
                del _gecmis[i:]
                break
        else:
            return
        kopya = list(_gecmis)
    _yaz(kopya)

# Sohbetteki "durdur" düğmesi: bu andan önce başlamış cevaplar kesilir
_durdur_zamani = 0.0

def durdur():
    global _durdur_zamani
    _durdur_zamani = time.time()

def durduruldu_mu(baslangic):
    return _durdur_zamani >= baslangic

son_eylem_zamani = 0.0

def eylem_sonucu(metin):
    """Skye bir işi gerçekten yaptı: sonucu hafızaya not et (model dosyanın nerede olduğunu bilsin)."""
    global son_eylem_zamani
    son_eylem_zamani = time.time()
    with _kilit:   # ayrı bir sistem notu: modelin kendi cevabına kopyalayacağı bir kalıp olmasın
        _gecmis.append({"role": "system", "content": f"Bilgi: Skye bu işi gerçekten yaptı -> {metin}"})
        del _gecmis[:-GECMIS_UZUNLUGU]
        kopya = list(_gecmis)
    _yaz(kopya)

def isit():
    """Modeli arka planda ekran kartına yükler ve sohbetin talimatıyla bir kez çalıştırır: ekran kartı uzun
    isteklere ilk seferde ~12 sn hazırlık yapıyor, talimat da önbelleğe giriyor; ilk soru beklemesin."""
    def is_():
        model = model_bul()
        if model:
            try:
                for _ in range(len(BAGLAM_KADEMELERI)):   # bağlam küçültüldüyse model öyle yeniden yüklensin
                    with _model_kilit:
                        with _kilit:
                            gecmis = list(_gecmis[-GECMIS_UZUNLUGU:])
                        _istek("/api/chat", {"model": model, "stream": False, "options": {"num_predict": 1},
                                             "messages": [{"role": "system", "content": _sistem()}] + gecmis
                                             + [{"role": "user", "content": "selam"}]}, zaman_asimi=180)
                        if not _gpuya_sigdir(model):
                            break
            except Exception:
                pass
    threading.Thread(target=is_, daemon=True).start()
_model_kilit = threading.Lock()   # sohbet ve ekran izleme modeli aynı anda yormasın
_secili_model = None

# Ekran izleyicinin son anladığı şey: ("YouTube'da ... izliyorsun", zaman)
ekran_durumu = ""
ekran_zamani = 0.0
EKRAN_GECERLILIK = 240  # saniye; daha eskiyse modele söylenmez

_yetenekler = {}

def yetenekler(model):
    """Ollama'nın model için bildirdiği yetenekler: {'completion', 'vision', 'thinking', ...}."""
    if model not in _yetenekler:
        try:
            _yetenekler[model] = set(_istek("/api/show", {"model": model}, zaman_asimi=10)
                                     .get("capabilities") or [])
        except Exception:
            return set()
    return _yetenekler[model]

def gorur_mu(model=None):
    """Model resim/ekran görüntüsü anlayabiliyor mu?"""
    model = model or model_bul()
    return bool(model) and "vision" in yetenekler(model)

def _hazirla(veri):
    """Her model isteğine ortak ayarlar: bağlam boyu, bellekte tutma, düşünme kapalı (hızlı cevap)."""
    secenek = {**veri.get("options", {}), **AYAR, "num_ctx": _baglam(veri["model"])}
    veri = dict(veri, keep_alive=TUT, options=secenek)
    if veri.get("messages"):
        veri["messages"] = _sigdir(veri["messages"], secenek.get("num_predict"), veri["model"])
    if "thinking" in yetenekler(veri["model"]) and veri.get("messages"):
        # Düşünen modeller (qwen3-vl) 'think: false'u her zaman dinlemiyor ve her cevaptan önce uzun uzun
        # düşünüyor (~10 sn). Cevabı boş bir düşünce bloğuyla başlatınca doğrudan cevaba geçiyorlar.
        veri["messages"] = list(veri["messages"]) + [{"role": "assistant", "content": "<think>\n\n</think>\n\n"}]
    return veri

def _istek(yol, veri=None, zaman_asimi=120):
    url = OLLAMA_URL + yol
    if veri is not None and "model" in veri and yol != "/api/show":
        veri = _hazirla(veri)
    if veri is None:
        req = urllib.request.Request(url)
    else:
        req = urllib.request.Request(
            url, data=json.dumps(veri).encode("utf-8"),
            headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=zaman_asimi) as r:
        return json.loads(r.read().decode("utf-8"))

def _cagir(icerik, resim=None, sicaklik=0.1, uzunluk=60, bekle=90, onceki=(), ihtiyac=None):
    """Tek seferlik model çağrısı -> cevap metni ya da None (model yok, meşgul ya da hata).
    resim: JPEG baytları. bekle: model meşgulse kaç sn beklensin (0: hiç bekleme).
    ihtiyac: 'goruntu' (resim anlamalı) ya da 'konum' (ekranda yer gösterebilmeli)."""
    model = model_bul("konum" if ihtiyac == "konum" else None)
    if not model or (ihtiyac == "goruntu" and not gorur_mu(model)):
        return None
    mesaj = {"role": "user", "content": icerik}
    if resim is not None:
        mesaj["images"] = [base64.b64encode(resim).decode()]
    if not (_model_kilit.acquire(timeout=bekle) if bekle else _model_kilit.acquire(blocking=False)):
        return None
    try:
        cevap = _istek("/api/chat", {"model": model, "messages": list(onceki) + [mesaj], "stream": False,
                                     "options": {"temperature": sicaklik, "num_predict": uzunluk}})
        return (cevap.get("message") or {}).get("content", "").strip()
    except Exception:
        return None
    finally:
        _model_kilit.release()

_konum_modeli = None

def model_bul(is_=None):
    """Kurulu modeli döndürür; Ollama kapalıysa veya model yoksa None.
    is_='konum': ekran görüntüsünde yer gösterebilen model (sohbet modeli bunu yapamıyorsa ayrı bir model)."""
    global _secili_model, _konum_modeli
    if is_ == "konum":
        if _konum_modeli is None:
            sohbet = model_bul()
            if sohbet and konum_bulur_mu(sohbet):
                _konum_modeli = sohbet          # tek model her işi görüyor: bellekte model değişmez
            else:
                kurulu = _kurulu()
                _konum_modeli = next((m for m in KONUM_MODELLERI if _var(m, kurulu)), "") if kurulu else None
        return _konum_modeli or None
    if _secili_model:
        return _secili_model
    kurulu = _kurulu()
    for m in MODELLER:
        if _var(m, kurulu):
            _secili_model = m
            return m
    return None

def _kurulu():
    try:
        return [m.get("name", "") for m in _istek("/api/tags", zaman_asimi=3).get("models", [])]
    except Exception:
        return []

def _var(m, kurulu):
    return m in kurulu or (m + ":latest") in kurulu

def hazir_mi():
    return model_bul() is not None

def _kullanici_bilgisi():
    try:
        with open(BILGI_DOSYASI, "r", encoding="utf-8") as f:
            veri = json.load(f)
    except Exception:
        return ""
    # Sadece kullanıcı hakkındaki bilgiler (ad, memleket, sevdikleri, notlar);
    # hazır soru-cevap kalıpları ({ad_v} gibi yer tutucular) modeli şaşırtıyor.
    ozet = {k: veri[k] for k in ("facts", "likes", "notes") if veri.get(k)}
    metin = json.dumps(ozet, ensure_ascii=False)[:1500] if ozet else ""   # modeli boğmamak için kısalt
    try:   # kullanıcının öğrettiği takma adlar ("naz" -> meow): model bunları uydurmasın, bilsin
        with open(TAKMA_AD_DOSYASI, "r", encoding="utf-8") as f:
            adlar = json.load(f)
    except Exception:
        adlar = {}
    if adlar:
        metin += ("\nKullanıcının takma adları (kullanıcı bu adı söylediğinde şu kişiyi kastediyor; bunun dışında "
                  "bu kişiler hakkında bir şey bilmiyorsun, uydurma): "
                  + "; ".join(f"'{k}' = '{v}'" for k, v in adlar.items()))
    return metin.strip()

_SELAM = re.compile(
    r"^\s*(merhabalar|merhaba|selamlar|selam|hey|hoş geldin|iyi günler)"
    r"(\s+[^\s!,.?]+){0,2}?\s*[!,.]+\s*", re.IGNORECASE)

def _selamlamayi_sil(yanit):
    """Küçük model talimata rağmen her cevaba 'Merhaba Ege!' diye başlıyor; baştaki selamı at."""
    yeni = _SELAM.sub("", yanit, count=1).strip()
    if not yeni:          # cevap sadece selamdan ibaretse olduğu gibi bırak
        return yanit
    return yeni[0].upper() + yeni[1:]

_GUNCEL = re.compile(r"(hava (durumu|nasıl|kaç derece|yağmurlu|güneşli)|havalar nasıl|kaç derece olacak|"
                     r"son dakika|haberler|gündemde|maç (kaç|sonucu|skoru)|kim kazandı|dolar kaç|euro kaç|"
                     r"altın kaç|borsa|bitcoin kaç)", re.IGNORECASE)

_YAPTIM = re.compile(r"\b(açıyorum|açtım|açabilirim|çalıyorum|çaldım|çalabilirim|yazıyorum|yazdım|arıyorum|aradım|"
                     r"kapatıyorum|kapattım|başlatıyorum|başlattım|yapıyorum|yaptım|seçiyorum|gönderiyorum|"
                     r"gönderdim|indiriyorum|kuruyorum|tıklıyorum|tıkladım|oynatıyorum|açılıyor|geliyor)\b", re.IGNORECASE)
_ISTEK = re.compile(r"(m[ıi]s[ıi]n\b|abil|ebil|\b(aç|ac|çal|kapat|yap|yaz|ara|gönder|başlat|oynat|indir|kur|"
                    r"tıkla)(sana|ar|ır|er)?\b|yapsana|dediğimi)", re.IGNORECASE)
# Kullanıcı ne yazarsa yazsın model asla bunları yapmış/yapıyor olamaz
_KESIN_YAPTIM = re.compile(r"\b(açtım|açıyorum|çalıştırdım|çalıştırıyorum|başlattım|başlatıyorum|kapattım|"
                           r"kapatıyorum|(açmaya|başlatmaya|çalıştırmaya|kapatmaya|yüklemeye|indirmeye|"
                           r"oluşturmaya|kaydetmeye) çalışıyorum|komutunu (çalıştırdım|girdim|yazdım)|yükledim|"
                           r"indirdim|kurdum|tıkladım|oluşturdum|oluşturuyorum|oluşturuldu|kaydettim|kaydediyorum|"
                           r"gösteriyorum|sildim|siliyorum|taşıdım|gönderdim|gönderiyorum|çalıyorum|"
                           r"oynatıyorum|yazdım|yazıyorum|açılıyor|başlatılıyor|çalıştırılıyor|açıldı|başlatıldı|"
                           r"kapatıldı|kapandı|silindi|yüklendi|indirildi|çalıştırıldı|gönderildi|kaydedildi|"
                           r"başlattık|açtık|kapattık|oluşturduk|girdim|gittim|geçtim|gösterdim|getirdim|"
                           r"buldum|bulundu|tıklandı|girildi|seçtim|seçildi|indirmeye başladım)\b", re.IGNORECASE)
YAPAMAM = ("Bunu yapamıyorum, yapmış gibi de davranmayayım. Yapabildiklerim: uygulama ya da site açmak, "
           "Google'da aramak ve araştırmak, Masaüstünde dosya ya da klasör oluşturmak ve Masaüstündeki "
           "dosyaları açmak. Örneğin: 'masaüstünde alışveriş listesi diye bir dosya oluştur'.")

internet = True     # Skye'ın ayarı: bilmediği/güncel sorularda internetten bilgi alsın mı
_EYLEM_SORUSU = re.compile(r"\b(aç|kapat|oluştur|başlat|indir|sil|gönder|kaydet|çalıştır|yükle)\w*", re.IGNORECASE)
_BILMIYORUM = re.compile(r"(emin değilim|bilmiyorum|bilgim yok|bilemem|bilemiyorum|hatırlamıyorum|"
                         r"bu konuda bilgi(m)? (yok|sahibi değilim))", re.IGNORECASE)

def _memleket():
    try:
        with open(BILGI_DOSYASI, "r", encoding="utf-8") as f:
            return (json.load(f).get("facts") or {}).get("memleket")
    except Exception:
        return None

def _internetten(metin, tur=None):
    """Soru gerektiriyorsa internetten bilgi getirir -> (sistem notu, tür)."""
    if not internet or web is None:
        return "", None
    tur = tur or web.ihtiyac(metin)
    if not tur or (tur == "bilgi" and _EYLEM_SORUSU.search(metin)):
        return "", tur
    try:
        bulunan, kaynak = web.bilgi_topla(metin, tur, _memleket())
    except Exception:
        bulunan = None
    if not bulunan:
        return "", tur
    return (f"[İnternetten şimdi bulunan bilgi — kaynak: {kaynak}; bugünün tarihi {time.strftime('%d.%m.%Y')}]\n"
            f"{bulunan[:2500]}\n[Bilginin sonu. Soruyu SADECE bu bilgide açıkça yazanlarla cevapla; isim, skor, "
            f"sayı uydurma. Komut ekleme.]"), tur

def _sistem():
    """Sohbetin sistem talimatı (kullanıcı hakkındaki bilgilerle)."""
    bilgi = _kullanici_bilgisi()
    return SISTEM + (("\nArka plan bilgisi (sadece gerektiğinde kullan, kendiliğinden söyleme): " + bilgi)
                     if bilgi else "") + _hafiza_eki() + _dil_notu()

def _hafiza_eki():
    try:
        return hafiza.talimat_eki() if hafiza else ""
    except Exception:
        return ""

def _soru_notu(metin):
    """Kullanıcının mesajının önüne eklenen, soruya göre değişen not (saat, ilgili eski konuşma).
    Sistem talimatına konmaz: talimat sabit kalınca Ollama onu ve geçmişi önbellekten okur, her soruda baştan işlemez."""
    notlar = [f"şu an saat {time.strftime('%H:%M')}"]
    if ekran_durumu and time.time() - ekran_zamani < EKRAN_GECERLILIK:
        notlar.append("biraz önce ekranına baktın, o an yaptığı: " + ekran_durumu +
                      " (sadece soru bununla ilgiliyse kullan)")
    if hafiza:
        try:
            with _kilit:
                haric = [m.get("content") for m in _gecmis if m.get("role") == "user"]
            ilgili = hafiza.ilgili(metin, haric)
            if ilgili:
                notlar.append("ilgili olabilecek eski bir konuşma, sadece gerçekten ilgiliyse kullan:\n" + ilgili)
        except Exception:
            pass
    return "[Skye notu: " + "; ".join(notlar) + "]\n"

def _dil_notu():
    """Arayüz İngilizceyse model her zaman İngilizce cevap versin (komut işaretleri aynı kalır)."""
    try:
        import skye_i18n
        if skye_i18n.LANG == "en":
            return ("\nIMPORTANT: The user's interface language is English. Always write your replies in natural "
                    "English, even if the user or the information above is in Turkish. Keep any command markers "
                    "([[...]]) exactly as specified.")
    except Exception:
        pass
    return ""

def _web_li(metin, notu):
    """İnternetten bulunan bilgi sorunun hemen önünde: küçük model ona daha iyi dikkat ediyor."""
    return f"{notu}\n\nKullanıcının sorusu: {metin}" if notu else metin

def sor(metin, parca=None, resim=None):
    """Senkron soru. Cevap metni ya da None (model yoksa / hata olursa).
    parca: verilirse cevap yazıldıkça parça parça çağrılır.
    resim: kullanıcının eklediği fotoğraf (JPEG baytları) ya da fotoğraflar listesi; model onlara bakarak
    cevaplar. Bağlama kaç fotoğraf sığdığını resim_sigar() söyler."""
    bas = time.time()
    model = model_bul()
    if not model:
        return None
    if resim is not None and not gorur_mu(model):
        return "Bu model fotoğraf göremiyor. Fotoğrafları anlamam için görüntü anlayan bir model (qwen3-vl ya da gemma3) kurulu olmalı."
    web_notu, tur = "", None
    if resim is None:
        web_notu, tur = _internetten(metin)
        if not web_notu and (tur in ("hava", "doviz", "guncel") or _GUNCEL.search(metin)):
            if not internet or web is None:      # küçük model internetsiz bunları uyduruyor
                return ("Bunu bilemem: internetten bilgi almam kapalı, o yüzden hava durumu, haberler, skorlar "
                        "ya da fiyatlar gibi güncel bilgileri göremiyorum.")
            return ("Buna internetten bakmaya çalıştım ama bilgiye ulaşamadım (bağlantı yok ya da kaynak cevap "
                    "vermedi). Güncel bilgileri uydurmak istemem.")
    sistem = _sistem()
    if ekran_durumu and time.time() - ekran_zamani < EKRAN_GECERLILIK:
        sistem += ("\nBiraz önce ekranına baktın; o an yaptığı: " + ekran_durumu +
                   " (Bunu sadece soru ne yaptığıyla ilgiliyse kullan; bundan fazlasını bilmiyorsun.)")
    with _kilit:
        mesajlar = [{"role": "system", "content": sistem}] + _gecmis[-GECMIS_UZUNLUGU:]
    if resim is not None:
        resimler = list(resim) if isinstance(resim, (list, tuple)) else [resim]
        ne = ("bir fotoğraf ekledi; fotoğrafta" if len(resimler) == 1 else
              f"{len(resimler)} fotoğraf ekledi (sırayla 1., 2. ... fotoğraf); fotoğraflarda")
        mesajlar.append({"role": "user", "content": f"(Kullanıcı {ne} açıkça görünene göre cevap ver, "
                         "görünmeyeni uydurma.)\n" + metin,
                         "images": [base64.b64encode(r).decode() for r in resimler]})
    else:
        mesajlar.append({"role": "user", "content": _web_li(metin, web_notu)})
    uzun = bool(KOD_ISTEGI.search(metin))       # kod isteniyorsa cevap uzun olabilir
    istek = {"model": model, "messages": mesajlar,
             "options": {"temperature": 0.4 if uzun else 0.7, "num_predict": 1200 if uzun else 250}}
    if _ISTEK.search(metin) or len(metin.split()) <= 2:
        parca = None     # cevap "yapamam" ile değiştirilebilir: yazılırken gösterme
    try:
        with _model_kilit:
            if parca:
                yanit = _akis(istek, parca)
            else:
                cevap = _istek("/api/chat", dict(istek, stream=False))
                yanit = (cevap.get("message") or {}).get("content", "").strip()
    except Exception:
        return None
    if durduruldu_mu(bas):        # kullanıcı durdurdu: yazılan kadarı kalsın, başka bir şey yapma
        return None
    yanit = _selamlamayi_sil(yanit)
    if not yanit:
        return None
    if resim is None and not web_notu and _BILMIYORUM.search(yanit) and not _EYLEM_SORUSU.search(metin) \
            and "[[" not in yanit:
        # model bilmediğini söyledi: Vikipedi'ye bakıp bir kez daha dene
        not2, _ = _internetten(metin, "bilgi")
        if not2:
            try:
                web_notu = not2
                tekrar = dict(istek, messages=mesajlar[:-1] + [{"role": "user", "content": _web_li(metin, not2)}])
                with _model_kilit:
                    c2 = _istek("/api/chat", dict(tekrar, stream=False))
                y2 = _selamlamayi_sil((c2.get("message") or {}).get("content", "").strip())
                if y2:
                    yanit = y2
            except Exception:
                pass
    temiz, eylemler = eylemleri_ayir(yanit)
    if web_notu:          # soru internetten cevaplandı: "ayrıca araştırayım" komutları ve cümleleri gereksiz
        temiz = re.sub(r"\s*[^.!?\n]*\b(araştırıyorum|arıyorum|bakıyorum|araştırayım|arayayım)\b[^.!?\n]*[.!?]?",
                       "", temiz).strip() or temiz
        yanit, eylemler = temiz, []
    istek_mi = bool(_ISTEK.search(metin))
    # az önce yapılmış bir iş hakkındaki soruya ("nereye oluşturdun") 'oluşturdum' diyebilir; yeni bir istekte değil
    yakin_eylem = time.time() - son_eylem_zamani < 180 and not istek_mi
    if "```" in temiz:
        yakin_eylem = True   # kod bloğunu Skye dosyaya kaydedip açacak: "kodu yazdım" doğru olur
    if not eylemler and not yakin_eylem and ((istek_mi and _YAPTIM.search(temiz)) or _KESIN_YAPTIM.search(temiz)):
        # Komutsuz "yaptım" dedi: bir kez daha, sadece komut yazmasını isteyerek dene
        yanit = YAPAMAM
        if istek_mi:
            try:
                tekrar = dict(istek, messages=mesajlar + [
                    {"role": "assistant", "content": temiz},
                    {"role": "system", "content": "Az önceki cevabında işi yaptığını söyledin ama komut eklemedin, "
                     "o yüzden hiçbir şey yapılmadı. İstenen iş listedeki 8 işten biriyse şimdi SADECE o işin "
                     "[[...]] komutunu yaz. Listede yoksa tek cümleyle yapamadığını söyle."}],
                    options=dict(istek["options"], temperature=0.2, num_predict=120))
                with _model_kilit:
                    c2 = _istek("/api/chat", dict(tekrar, stream=False))
                y2 = (c2.get("message") or {}).get("content", "").strip()
                t2, e2 = eylemleri_ayir(y2)
                if e2:
                    yanit = y2 if t2 and not _KESIN_YAPTIM.search(t2) else \
                        "Tamam!\n" + "".join(f"[[{k}: {v}]]" for k, v in e2)
                elif t2 and not _KESIN_YAPTIM.search(t2) and not _YAPTIM.search(t2):
                    yanit = t2
            except Exception:
                pass
    elif eylemler and "```" not in temiz and _KESIN_YAPTIM.search(temiz):
        # komut verdi ama sonucu önceden "başlattım/buldum" diye uydurdu: o cümleleri at, sonucu Skye söyler
        cumleler = [c for c in re.split(r"(?<=[.!?])\s+", temiz) if c.strip()
                    and not _KESIN_YAPTIM.search(c) and not re.search(r"\b(buldum|başlattım|açtım|kapattım)\b", c)]
        yanit = (" ".join(cumleler).strip() or "Tamam, hallediyorum.") + "\n" + \
            "".join(f"[[{k}: {v}]]" for k, v in eylemler)
    kaydet(metin + (" [fotoğraf ekledi]" if resim is not None else ""), yanit)
    return yanit

def _akis(istek, parca):
    """Cevabı parça parça alır; her yeni parçada parca(şimdiye kadarki metin) çağrılır."""
    veri = _hazirla(dict(istek, stream=True))
    req = urllib.request.Request(OLLAMA_URL + "/api/chat", data=json.dumps(veri).encode("utf-8"),
                                 headers={"Content-Type": "application/json"})
    metin, son, bas = "", 0.0, time.time()
    with urllib.request.urlopen(req, timeout=120) as r:
        for satir in r:
            if durduruldu_mu(bas):       # durdur düğmesi: akışı kes (bağlantı kapanınca Ollama da durur)
                break
            if not satir.strip():
                continue
            d = json.loads(satir.decode("utf-8"))
            metin += (d.get("message") or {}).get("content", "")
            if time.time() - son > 0.08 or d.get("done"):
                son = time.time()
                goster = _SELAM.sub("", metin.lstrip(), count=1) if _SELAM.match(metin) else metin
                goster = eylemleri_ayir(goster)[0]     # [[KOMUT: ...]] satırları sohbette görünmesin
                if goster.strip():
                    try:
                        parca(goster.strip())
                    except Exception:
                        pass
            if d.get("done"):
                break
    return metin.strip()

def sor_arkaplanda(metin, geri_cagir, parca=None, resim=None):
    """Arayüz donmasın diye soruyu ayrı iş parçacığında sorar.
    geri_cagir(cevap_veya_None) iş parçacığından çağrılır; Tkinter kullanıyorsan
    içinde root.after(0, ...) ile ana iş parçacığına aktar.
    parca verilirse cevap yazıldıkça parca(şimdiye kadarki metin) çağrılır (yine iş parçacığından)."""
    threading.Thread(target=lambda: geri_cagir(sor(metin, parca, resim)), daemon=True).start()

EKRAN_ISTEMI = (
    "Görüntü kullanıcının şu an baktığı pencere. Pencere başlığı: \"{baslik}\", program: {exe}.\n"
    "Kullanıcının ne yaptığını TEK kısa Türkçe cümleyle söyle, 'sen' diye hitap et. "
    "Başlıkta ve görüntüde açıkça görüneni söyle, tahmin yürütme. Liste yapma, ekrandaki yazıları aktarma.")

def _tek_cumle(metin):
    metin = re.sub(r"[*#`_]+", "", metin).strip()
    metin = metin.split("\n")[0].strip()
    m = re.match(r"(.+?[.!?])(\s|$)", metin)
    if m and len(m.group(1)) > 15:
        metin = m.group(1)
    metin = re.sub(r"^Sen,\s*", "", metin)
    return (metin[0].upper() + metin[1:]) if metin else ""

def ekrani_anla(jpeg, baslik, exe, bekle=False):
    """Pencere görüntüsünü (JPEG baytları) modele gösterip tek cümlelik özet döndürür.
    bekle=False iken model sohbetle meşgulse hemen None döner (arka plan izleyici için)."""
    global ekran_durumu, ekran_zamani
    yanit = _cagir(EKRAN_ISTEMI.format(baslik=baslik or "yok", exe=exe or "?"), jpeg, 0.2, 60,
                   bekle=60 if bekle else 0, ihtiyac="goruntu")
    yanit = _tek_cumle(yanit) if yanit else ""
    if yanit:
        ekran_durumu, ekran_zamani = yanit, time.time()
    return yanit or None

EKRAN_HAFIF_ISTEMI = (
    "Kullanıcının bilgisayarında şu an önde olan pencerenin başlığı: \"{baslik}\", program: {exe}.\n"
    "Yalnızca bu başlığa ve program adına bakarak kullanıcının ne yaptığını TEK kısa Türkçe cümleyle söyle, "
    "'sen' diye hitap et. Başlıkta olmayan ayrıntıyı uydurma; emin değilsen genel söyle "
    "(ör. 'Chrome'da bir sayfaya bakıyorsun').")

def ekrani_anla_hafif(baslik, exe):
    """Ekran görüntüsü OLMADAN, pencere başlığından tek cümlelik özet (arka plan izleyici için).
    Bir ekran görüntüsünü anlamak RX 580'de ~17 sn ekran kartını tam yükte tutuyor; başlıktan anlamak ~1 sn."""
    global ekran_durumu, ekran_zamani
    if not (baslik or "").strip():
        return None
    yanit = _cagir(EKRAN_HAFIF_ISTEMI.format(baslik=baslik, exe=exe or "?"), None, 0.2, 50, bekle=0)
    yanit = _tek_cumle(yanit) if yanit else ""
    if yanit:
        ekran_durumu, ekran_zamani = yanit, time.time()
    return yanit or None

def _post_ham(yol, veri, zaman_asimi=30):
    """Ortak ayarlar (_hazirla) eklenmeden istek: keep_alive'ı kendimiz vermek için."""
    req = urllib.request.Request(OLLAMA_URL + yol, data=json.dumps(veri).encode("utf-8"),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=zaman_asimi) as r:
        return json.loads(r.read().decode("utf-8"))

def yuklu_modeller():
    """Skye'ın kullandığı modellerden şu an belleğe yüklü olanlar."""
    try:
        bizim = set(MODELLER) | set(KONUM_MODELLERI)
        return [m.get("name") for m in _istek("/api/ps", zaman_asimi=3).get("models", [])
                if m.get("name") in bizim or (m.get("name") or "").removesuffix(":latest") in bizim]
    except Exception:
        return []

def bosalt():
    """Skye'ın modellerini ekran kartından hemen boşalt (ör. tam ekran oyun açıkken VRAM oyuna kalsın).
    Model o an çalışıyorsa dokunmaz. Sonraki soru modeli yeniden yükler (~20 sn). -> boşaltıldı mı"""
    if not _model_kilit.acquire(blocking=False):
        return False
    try:
        adlar = yuklu_modeller()
        for ad in adlar:
            try:
                _post_ham("/api/generate", {"model": ad, "keep_alive": 0})
            except Exception:
                pass
        return bool(adlar)
    finally:
        _model_kilit.release()

EKRAN_SORU_ISTEMI = (
    "Görüntü, kullanıcının ekranında şu an önde olan pencere. Pencere başlığı: \"{baslik}\", program: {exe}.\n"
    "{ocr}"
    "Kullanıcının sorusunu SADECE bu görüntüde ve yazılarda açıkça görünenlere göre cevapla. "
    "İsim sorulursa isimleri yukarıdaki okunan yazılardan al. "
    "İsimleri ve yazıları ekranda nasıl yazıyorsa aynen kullan; asla isim, kişi ya da bilgi uydurma. "
    "Önceki konuşmada geçen oyun, uygulama ya da kişi adlarını, bu görüntüde görmüyorsan ASLA kullanma. "
    "Ekranda birden çok oyun varsa (ör. mağaza sayfası) gördüğün oyunların adlarını say. "
    "Oyun soruluyor ama ekranda oyun yoksa (ör. bir sohbet, kod ya da yazı penceresi) sadece "
    "'Ekranda bir oyun görmüyorum, önde ... açık' de; ekrandaki yazıları okuma. "
    "Cevap ekranda yoksa 'Bunu ekranda göremiyorum' de. Kısa cevap ver (1-2 cümle), Türkçe, selamlama yapma.\n\n"
    "Soru: {soru}")

_TAKIP = re.compile(r"(tekrar|yanlış|doğru oku|ismi|ismini|adı|adını|başka|sonraki|ikinci|üçüncü|"
                    r"hangisi|emin misin|onun|onu|bunun|peki)")

def _son_konusma(n):
    """Takip soruları ('ismini tekrar söyle') anlaşılsın diye son birkaç mesaj."""
    with _kilit:
        return list(_gecmis[-n:])

def _isimleri_duzelt(yanit, ocr_metni):
    """Küçük model ekrandaki kullanıcı adlarını bozuyor (@Atenrius -> @Ateirüs).
    Cevaptaki @adları ve büyük harfli isimleri ekranda okunan en yakın yazıyla değiştir."""
    if not ocr_metni:
        return yanit
    ocr_metni = re.sub(r"@\s+(?=\w)", "@", ocr_metni)
    kelimeler = set(re.findall(r"@?[\wçğıöşüÇĞİÖŞÜ][\w.\-çğıöşüÇĞİÖŞÜ]*", ocr_metni))
    kelimeler = {k.strip(".-") for k in kelimeler}
    kucuk = {k.lower() for k in kelimeler}
    etiketler = [k for k in kelimeler if k.startswith("@") and len(k) > 2]
    adlar = [k for k in kelimeler if not k.startswith("@") and len(k) >= 4 and k[0].isupper()]

    def degistir(m):
        k = m.group(0)
        if k.lower() in kucuk:
            return k
        if k.startswith("@"):
            aday = difflib.get_close_matches(k, etiketler, n=1, cutoff=0.4)
        elif k[0].isupper() and len(k) >= 4:
            aday = difflib.get_close_matches(k, adlar, n=1, cutoff=0.8)
        else:
            aday = None
        return aday[0] if aday else k

    return re.sub(r"@[\w.\-çğıöşüÇĞİÖŞÜ]+|[A-ZÇĞİÖŞÜ][\wçğıöşü]{3,}", degistir, yanit)

def ekran_sor(jpeg, baslik, exe, soru, ocr_metni=""):
    """Kullanıcının ekranla ilgili sorusunu görüntüye (ve okunan yazılara) bakarak cevaplar."""
    ocr = ""
    if ocr_metni:
        ocr_metni = re.sub(r"@\s+(?=\w)", "@", ocr_metni)
        sigar = min(5000, sigacak_karakter(model_bul("konum") or "", 900, resim=True))
        ocr = "Pencerede okunan yazılar (yukarıdan aşağı):\n" + ocr_metni[:sigar] + "\n\n"
    icerik = EKRAN_SORU_ISTEMI.format(baslik=baslik or "yok", exe=exe or "?", ocr=ocr, soru=soru)
    # geçmiş sadece takip sorularında ("ismini tekrar söyle"): yoksa model eski adları ekranda sanıyor
    yanit = _cagir(icerik, jpeg, 0.2, 150, bekle=60, ihtiyac="goruntu",
                   onceki=_son_konusma(4) if _TAKIP.search(soru.lower()) else ())
    if not yanit:
        return None
    yanit = _isimleri_duzelt(_selamlamayi_sil(re.sub(r"[*#`]+", "", yanit).strip()), ocr_metni)
    if yanit:
        kaydet(soru, yanit)
    return yanit or None

AJAN_ISTEMI = (
    "Sen Skye'sın; kullanıcının bilgisayarında bir işi pencerelerdeki öğelere tıklayıp yazarak ADIM ADIM yapıyorsun.\n"
    "GÖREV: {gorev}\n{not_}"
    "Şu an önde açık pencere: \"{baslik}\" (program: {exe}).\n"
    "Penceredeki öğeler (numara. tür: ad):\n{ogeler}\n\n"
    "Şimdiye kadar yaptığın adımlar:\n{gecmis}\n\n"
    "Sıradaki TEK adımı yaz. SADECE şu biçimlerden birini kullan, başka hiçbir şey yazma:\n"
    "TIKLA <numara>\n"
    "YAZ <numara> | <yazılacak metin>   (o alana tıklayıp içine yazar)\n"
    "YAZ | <metin>   (şu an seçili olan yere yazar)\n"
    "TUS <tuş>   (ör. enter, esc, tab, ctrl+k, ctrl+l, ctrl+f)\n"
    "AC <uygulama ya da site adı>   (gereken uygulama önde değilse önce onu aç)\n"
    "BEKLE   (sayfa yükleniyorsa)\n"
    "BITTI <ne yaptığının kısa özeti>\n"
    "YAPAMAM <neden>\n"
    "Kurallar: Gereken uygulama önde değilse önce AC ile aç. Bir şey aramak ya da mesaj göndermek için önce "
    "ilgili kutuya YAZ, sonra TUS enter. Uygulamaların kendi kısayollarını kullanabilirsin (Discord'da kişi ya da "
    "kanala gitmek: TUS ctrl+k, adını YAZ, TUS enter; tarayıcıda siteye gitmek: TUS ctrl+l, adresi YAZ, TUS enter). "
    "Öğenin adı tam görevdeki gibi olmayabilir, en yakınını seç. Aynı adımı tekrar etme. Görevin TÜM parçaları "
    "yapıldıysa BITTI yaz; yapılmadan BITTI deme. Kullanıcının istemediği hiçbir şeye tıklama, satın alma yapma. "
    "Görevin cümlesini olduğu gibi bir yere YAZMA; sadece gereken kısa metni yaz. Gönderilecek mesajı ya da "
    "aranacak metni görevde nasıl geçiyorsa AYNEN yaz: değiştirme, uzatma, selamlama ya da isim ekleme "
    "(görev 'ali'ye selam yaz' ise metin sadece 'selam'). YAZ yalnızca yazı/arama kutusuna yapılır; bağlantıya "
    "ya da düğmeye yazılmaz: önce kişiye/sohbete TIKLA, sonra mesaj kutusuna YAZ.\n"
    "ÖRNEKLER (her satır ayrı bir adımdır, sen her seferinde sadece sıradakini yazarsın):\n"
    "- Görev 'hesap makinesinde 3 artı 4 yap', öğelerde '7. düğme: Üç', '15. düğme: Artı', '9. düğme: Dört', "
    "'20. düğme: Eşittir' var: TIKLA 7 / TIKLA 15 / TIKLA 9 / TIKLA 20 / BITTI 3+4 hesaplandı\n"
    "- Görev 'discordda ali'ye selam yaz': TUS ctrl+k / YAZ | ali / TUS enter / YAZ <mesaj kutusunun numarası> | "
    "selam / TUS enter / BITTI Ali'ye 'selam' gönderildi\n"
    "- Görev 'youtube'da kedi videosu arat', öğelerde '4. açılır liste: Ara' var: YAZ 4 | kedi videosu / TUS enter / "
    "BITTI YouTube'da 'kedi videosu' arandı")

PLAN_ISTEMI = (
    "Kullanıcının bilgisayarda istediği işi, bir uygulamanın ya da sitenin İÇİNDE yapılacak basit adımlara böl.\n"
    "İstek: \"{gorev}\"\n{not_}"
    "Uygulamayı ya da siteyi açma adımı YAZMA (Skye onu zaten açıyor). Sadece şu adım türlerini kullan, "
    "her satıra bir adım, başka hiçbir şey yazma:\n"
    "GIT <gidilecek bölüm, sekme, kişi ya da kanalın adı>\n"
    "ARA <uygulamanın arama kutusunda aranacak metin>\n"
    "TIKLA <tıklanacak düğmenin ya da yazının adı>\n"
    "MESAJ <o an açık sohbete gönderilecek mesaj>\n"
    "YAZ <seçili yere yazılacak metin>\n"
    "Örnekler:\n"
    "'discorddan dm'ye gir ahmet'e selam yaz' ->\nGIT dm\nGIT ahmet\nMESAJ selam\n"
    "'youtube'a gir kedi videosu arat' ->\nARA kedi videosu\n"
    "'steamde kütüphaneye gir' ->\nGIT kütüphane\n"
    "'spotifyda tarkan çal' ->\nARA tarkan\nTIKLA tarkan\n"
    "'discordda genel kanalına geç ve herkese merhaba de' ->\nGIT genel\nMESAJ herkese merhaba\n"
    "Şimdi isteğin adımlarını yaz:")

_PLAN_SATIR = re.compile(r"^\W*(GIT|GİT|ARA|TIKLA|TİKLA|MESAJ|YAZ)\b[\s:]*(.+)$", re.IGNORECASE | re.MULTILINE)

def ajan_plani(gorev, not_=None):
    """İsteği basit adımlara böler: [('GIT', 'dm'), ('GIT', 'ahmet'), ('MESAJ', 'selam')]."""
    yanit = _cagir(PLAN_ISTEMI.format(gorev=gorev, not_=(not_ + "\n") if not_ else ""), uzunluk=120) or ""
    adimlar = []
    for k, v in _PLAN_SATIR.findall(yanit):
        k = k.upper().replace("İ", "I")
        v = v.strip().strip("\"'`").strip()
        if v and (k, v) not in adimlar:
            adimlar.append((k, v))
    return adimlar[:8]

def sohbet_basligi(konusma):
    """Sohbet için kısa, anlamlı Türkçe başlık (2-5 kelime) ya da None (arayüz İngilizceyse İngilizce)."""
    import skye_i18n
    if skye_i18n.LANG == "en":
        yanit = _cagir("Write a short English title for the chat below, to show in a sidebar: 2-5 words that sum up "
                       "the topic, proper capitalization for names (Steam, Discord, Riot). No quotes, period, emoji or "
                       "explanation; write only the title.\n\nChat:\n" + konusma, sicaklik=0.2, uzunluk=20, bekle=60) or ""
    else:
        yanit = None
    yanit = yanit if yanit is not None else _cagir("Aşağıdaki sohbete kenar çubuğunda görünecek kısa bir Türkçe başlık yaz: 2-5 kelime, konuyu "
                   "özetlesin, doğru Türkçe yazımla (Türkçe harfler, özel adlar büyük harfle: Steam, Discord, Riot). "
                   "Tırnak, nokta, emoji ya da açıklama yazma; sadece başlığı yaz.\n\nSohbet:\n" + konusma,
                   sicaklik=0.2, uzunluk=20, bekle=60) or ""
    t = yanit.strip().splitlines()[0] if yanit.strip() else ""
    t = re.sub(r"^(başlık|baslik|title)\s*:\s*", "", t, flags=re.I).strip(" \"'`*#.:!“”«»")
    if not t or len(t) > 48 or len(t.split()) > 7:
        return None
    return t

def ajan_adimi(gorev, not_, baslik, exe, ogeler, gecmis):
    """Uygulama içi iş için sıradaki tek adım: 'TIKLA 3', 'YAZ 5 | selam', 'TUS enter', 'BITTI ...'."""
    return _cagir(AJAN_ISTEMI.format(gorev=gorev, not_=(not_ + "\n") if not_ else "", baslik=baslik or "yok",
                                     exe=exe or "?", ogeler=ogeler or "(okunabilen öğe yok)",
                                     gecmis="\n".join(gecmis) if gecmis else "(henüz hiçbir şey yapmadın)"))

def arama_ifadesi(uygulama, gorev):
    """Uygulama içi işi İngilizce kısa bir 'nasıl yapılır' aramasına çevirir: 'how to sign out of Riot Client'."""
    yanit = _cagir(f"Write a short English web search query (max 10 words) to learn how to do this task in the "
                   f"app \"{uygulama}\". The task is in Turkish: \"{gorev}\". Describe only the general action; never "
                   f"include names, usernames, message texts, numbers or other personal details. Output only the "
                   f"query, nothing else.",
                   uzunluk=30) or ""
    yanit = yanit.strip().strip("\"'`").splitlines()[0] if yanit.strip() else ""
    return yanit[:120] or None

ADIM_ISTEMI = (
    "Below are web search results and pages about how to do a task in the app \"{uygulama}\".\n"
    "Task (in Turkish): \"{gorev}\"\n\n{kaynak}\n\n"
    "Using ONLY these sources, write the steps to do the task in the app's own interface (not on a website, "
    "not with a phone), max 6 short numbered lines, in English. Quote every button, menu, tab or icon label "
    "exactly as the sources write it (do NOT translate labels) and say where it is (e.g. top-right profile icon). "
    "Do not add steps the sources do not mention. If the sources do not explain it, output only: UNKNOWN")

def adimlari_cikar(uygulama, gorev, kaynak):
    """İnternetten toplanan metinden uygulama içi adımlar (metin) ya da None."""
    yanit = _cagir(ADIM_ISTEMI.format(uygulama=uygulama, gorev=gorev, kaynak=kaynak), sicaklik=0.1,
                   uzunluk=220, bekle=120)
    if not yanit or re.search(r"\bUNKNOWN\b", yanit) or not re.search(r"\d[.)]", yanit):
        return None
    satirlar = [s.strip() for s in yanit.splitlines() if re.match(r"\s*\d+[.)]", s)]
    return "\n".join(satirlar[:6]) or None

def hesap_sec(mesaj, hesaplar):
    """Kullanıcı hangi kayıtlı hesapla giriş yapmak istiyor: hesaplar listesindeki sıra (0'dan) ya da None.
    Hesaplar şifresiz gelir (ad, uygulama, kullanıcı adı); şifre modele hiç gitmez."""
    liste = "\n".join(f"{i + 1}. ad: {h['label']} | uygulama: {h['app']} | kullanıcı adı: {h['user']}"
                      for i, h in enumerate(hesaplar))
    yanit = _cagir(f"Kullanıcının kayıtlı hesapları:\n{liste}\n\nKullanıcı şunu yazdı: \"{mesaj}\"\n"
                   f"Bu mesaj bu hesaplardan biriyle GİRİŞ yapma isteği mi? Öyleyse sadece o hesabın numarasını yaz. "
                   f"Değilse ya da emin değilsen sadece 0 yaz.", uzunluk=5, bekle=30) or ""
    m = re.search(r"\d+", yanit)
    n = int(m.group(0)) - 1 if m else -1
    return n if 0 <= n < len(hesaplar) else None

def arayuz_adlari(ifade):
    """Türkçe söylenen arayüz öğesinin uygulamalarda geçebilecek İngilizce adları:
    'arkadaş listesi' -> ['Friends', 'Friends List']. Bulunamazsa []."""
    yanit = _cagir(f"A Turkish user refers to a button, tab, menu or section in an app's interface as \"{ifade}\". "
                   f"List up to 4 short English labels that this element most likely has in app interfaces "
                   f"(e.g. 'kütüphane' or 'kitaplık' -> Library, Your Library; 'arkadaş listesi' -> Friends, Friends List). If it is a person's "
                   f"name or a proper name, output only: NAME. Output only the labels, comma-separated.",
                   uzunluk=30, bekle=30) or ""
    if re.search(r"\bNAME\b", yanit):
        return []
    out = [re.sub(r"^[\s\-\d.)]+|[\s\"'.]+$", "", a) for a in re.split(r"[,\n;]", yanit)]
    return [a for a in out if 2 <= len(a) <= 30][:4]

def is_bitti_mi(jpeg, gorev):
    """Ekran görüntüsüne bakıp iş gerçekten yapılmış görünüyor mu: True / False / None (bilinmiyor)."""
    yanit = _cagir(f"The user (speaking Turkish) asked: \"{gorev}\". Look at this screenshot of the app. Does the "
                   f"screen show that the task has actually been completed? Answer only YES or NO.",
                   jpeg, uzunluk=5, ihtiyac="goruntu")
    if not yanit:
        return None
    if re.search(r"\b(yes|evet)\b", yanit, re.I):
        return True
    if re.search(r"\b(no|hayır)\b", yanit, re.I):
        return False
    return None

# Ekran görüntüsünde bir şeyin YERİNİ gösterebilen model aileleri (genel görüntü modelleri sadece anlatır)
KONUM_BILEN = ("qwen3-vl",)

def konum_bulur_mu(model=None):
    """Model (verilmezse kurulu modellerden biri) ekran görüntüsünde 'şuraya tıkla' diyebiliyor mu?"""
    if model is None:
        return model_bul("konum") is not None
    return gorur_mu(model) and any(model.startswith(k) for k in KONUM_BILEN)

def _nokta(metin, boyut):
    """Modelin verdiği koordinatı (0-1000 ölçekli; bazen piksel) 0-1 arası orana çevirir."""
    # 'point_2d' gibi adların içindeki rakamları değil, sadece tek başına duran sayıları al
    sayilar = [float(s) for s in re.findall(r"(?<![\w.])-?\d+(?:\.\d+)?(?![\w])", metin)[:4]]
    if len(sayilar) < 2:
        return None
    if len(sayilar) == 4:           # kutu verdiyse ortası
        sayilar = [(sayilar[0] + sayilar[2]) / 2, (sayilar[1] + sayilar[3]) / 2]
    x, y = sayilar[:2]
    if x > 1000 or y > 1000:        # görüntü pikseli vermiş
        x, y = x / boyut[0] * 1000, y / boyut[1] * 1000
    if not (0 <= x <= 1000 and 0 <= y <= 1000):
        return None
    return x / 1000, y / 1000

# Qwen3-VL yer bulmayı bu biçimle öğrenmiş: serbest Türkçe istemde hep "YOK" diyor, bu biçimde isabetli
BUL_ISTEMI = (
    "Locate \"{hedef}\" in this screenshot of an app window (a button, tab, link, list item or text). "
    "The user speaks Turkish, so the on-screen label may be the English or Turkish equivalent "
    "(e.g. kütüphane = Library, mağaza = Store, ayarlar = Settings, ana sayfa = Home).{baglam}\n"
    "Output only JSON: {{\"point_2d\": [x, y]}} with 0-1000 relative coordinates of its center. "
    "If it is not visible, output {{\"point_2d\": null}}. Do not guess.")

def ekranda_bul(jpeg, boyut, hedef, baglam=""):
    """Ekran görüntüsünde hedefin merkezi: (x_oran, y_oran) ya da None."""
    yanit = _cagir(BUL_ISTEMI.format(hedef=hedef, baglam=(" Context: " + baglam) if baglam else ""), jpeg,
                   uzunluk=30, ihtiyac="konum")
    if not yanit or re.search(r"\b(null|YOK)\b", yanit, re.IGNORECASE):
        return None
    return _nokta(yanit, boyut)

HEPSI_ISTEMI = (
    "The user (speaking Turkish) wants: \"{gorev}\".\n"
    "In this screenshot of the window \"{baslik}\", list the visible names of ALL the elements they want to go "
    "through, and only that kind of element (if they say tabs, only the tabs of the tab bar; not page content), "
    "in on-screen order. No window buttons, ads, or buy/pay buttons.\n"
    "Output only JSON: {{\"items\": [\"name 1\", \"name 2\", ...]}}. If there are none, output {{\"items\": []}}.")

def ekranda_hepsini_bul(jpeg, boyut, gorev, baslik=""):
    """Gezinme görevleri için ekrandaki gezilecek öğeler -> [(ad, (x_oran, y_oran)), ...].
    Önce adları listeletir, sonra her birinin yerini ayrı ayrı buldurur (birden çok nokta birden istenince
    model koordinatları kaydırıyor; aynı görüntü önbellekte kaldığından her bulma birkaç saniye)."""
    yanit = _cagir(HEPSI_ISTEMI.format(gorev=gorev, baslik=baslik or "?"), jpeg, uzunluk=200, ihtiyac="konum")
    m = re.search(r"\{.*\}", yanit or "", re.DOTALL)
    try:
        adlar = (json.loads(m.group(0)).get("items") or []) if m else []
    except ValueError:
        return []
    out = []
    for ad in dict.fromkeys(str(a).strip() for a in adlar if str(a).strip()):
        p = ekranda_bul(jpeg, boyut, ad)
        if p and all(abs(p[0] - q[0]) > 0.01 or abs(p[1] - q[1]) > 0.01 for _, q in out):
            out.append((ad, p))
    return out[:12]

EKRAN_AJAN_ISTEMI = (
    "You are Skye, operating the user's Windows PC by looking at the screenshot and using mouse and keyboard, "
    "ONE step at a time.\n"
    "Task (in Turkish): {gorev}\n{not_}"
    "The screenshot shows the window \"{baslik}\" (program: {exe}).\n"
    "Steps done so far:\n{gecmis}\n"
    "Already clicked: {tiklananlar}\n\n"
    "Output the NEXT single step as one line of JSON, nothing else. Allowed forms:\n"
    "{{\"action\": \"click\", \"point_2d\": [x, y], \"label\": \"Library\"}}   (0-1000 relative coordinates; "
    "label = only the visible name of the element)\n"
    "{{\"action\": \"type\", \"text\": \"text to type into the focused box\"}}\n"
    "{{\"action\": \"key\", \"key\": \"enter\"}}   (e.g. enter, esc, tab, ctrl+tab)\n"
    "{{\"action\": \"scroll\", \"direction\": \"down\"}}   (or \"up\")\n"
    "{{\"action\": \"wait\"}}\n"
    "{{\"action\": \"done\", \"summary\": \"short summary in Turkish\"}}\n"
    "{{\"action\": \"fail\", \"reason\": \"reason in Turkish\"}}\n"
    "Rules: click only things you really see in the screenshot. Do not click the same place again if it did not "
    "help; try something else. If the task is to visit several places (e.g. go through the tabs), click one that "
    "is NOT in the 'Already clicked' list; when every one you can see is in that list, output done. Never click "
    "buy, pay, "
    "delete, send or anything the task does not ask for. Do not output done before the task is finished.")

def ekran_adimi(gorev, not_, jpeg, baslik, exe, gecmis, tiklananlar=()):
    """Ekran görüntüsüne bakarak sıradaki tek adım (JSON metni):
    {"action": "click", "point_2d": [512, 40], "label": "Library"} gibi."""
    icerik = EKRAN_AJAN_ISTEMI.format(gorev=gorev, not_=(not_ + "\n") if not_ else "", baslik=baslik or "yok",
                                      exe=exe or "?",
                                      gecmis="\n".join(gecmis) if gecmis else "(nothing yet)",
                                      tiklananlar=", ".join(dict.fromkeys(tiklananlar)) or "(none)")
    return _cagir(icerik, jpeg, uzunluk=80, ihtiyac="konum")

def ozetle(sayfa, konu):
    """Tarayıcıda açılan arama sonuçlarından konu hakkında öğrendiklerini 2-3 cümleyle anlatır."""
    if not sayfa:
        return None
    icerik = ("Aşağıda bir arama sonuç sayfasında yazanlar var. '" + konu + "' hakkında buradan öğrendiklerini "
              "2-3 kısa Türkçe cümleyle anlat. Sadece metinde yazanları kullan, menü/düğme yazılarını yok say, "
              "uydurma. 'Öğrendim ki' gibi doğal başla.\n\n" + sayfa[:6000])
    yanit = re.sub(r"[*#`]+", "", _cagir(icerik, sicaklik=0.3, uzunluk=200, bekle=60) or "").strip()
    if yanit:
        kaydet(f"İnternette '{konu}' ara ve öğren.", yanit)
    return yanit or None

DOSYA_ISTEMI = (
    "Aşağıda kullanıcının bilgisayarındaki '{ad}' dosyasının içeriği var ({bilgi}).\n"
    "Kullanıcının isteği: \"{soru}\"\n"
    "İsteğe göre Türkçe cevap ver: dosyada ne olduğunu sorduysa ne tür bir dosya olduğunu ve içindeki önemli "
    "noktaları kısaca özetle (3-6 cümle); belirli bir şey sorduysa sadece onu cevapla. Sadece dosyada yazanları "
    "kullan, uydurma; dosyada yoksa 'dosyada bu yazmıyor' de. Selamlama yapma.\n"
    "--- DOSYANIN İÇERİĞİ ---\n{icerik}\n--- SON ---")

def dosya_sor(ad, bilgi, icerik, soru):
    """Bir dosyanın içeriğine bakarak kullanıcının isteğini cevaplar (özet ya da soru)."""
    sigar = min(12000, sigacak_karakter(model_bul() or "", 1000))    # talimat + 400 parçalık cevap payı
    kisa = icerik[:sigar] + ("\n(dosyanın devamı var, ilk kısmı bu)" if len(icerik) > sigar else "")
    yanit = _cagir(DOSYA_ISTEMI.format(ad=ad, bilgi=bilgi, soru=soru, icerik=kisa), sicaklik=0.3, uzunluk=400,
                   bekle=60)
    yanit = re.sub(r"[*#`]+", "", yanit or "").strip()
    if yanit:
        kaydet(soru, yanit)
    return yanit or None

def resim_sor(jpeg, ad, soru):
    """Bilgisayardaki bir resme bakıp kullanıcının isteğini cevaplar."""
    yanit = _cagir(f"Bu, kullanıcının bilgisayarındaki '{ad}' resmi. Kullanıcının isteği: \"{soru}\". "
                   "Resimde açıkça görünene göre kısa Türkçe cevap ver (2-4 cümle); görünmeyeni uydurma.",
                   jpeg, sicaklik=0.3, uzunluk=250, bekle=60, ihtiyac="goruntu")
    yanit = re.sub(r"[*#`]+", "", yanit or "").strip()
    if yanit:
        kaydet(soru, yanit)
    return yanit or None

# ===================================================================== araçlı beyin ===
# Model artık işleri ve bilgi aramayı metne gizli [[KOMUT]] yazarak değil, Ollama'nın araç çağırma özelliğiyle
# yapar: bilmediği bir şey olunca kendisi internette arar, sonucu okuyup cevaplar; bir iş istenince uygun aracı
# çağırır. Bilgi araçları burada çalışır (cevap onlara dayanır); iş araçları Skye'a [[KOMUT]] olarak geçer ve
# Skye'ın her zamanki yollarıyla yapılır.

def _arac(_ad, _aciklama, **alanlar):
    return {"type": "function", "function": {
        "name": _ad, "description": _aciklama,
        "parameters": {"type": "object", "properties": {k: {"type": "string", "description": v}
                                                         for k, v in alanlar.items()},
                       "required": list(alanlar)}}}

ARACLAR = [
    _arac("internette_ara",
          "İnternette arar ve bulunan sayfaların yazılarını getirir. Bilmediğin ya da emin olmadığın HER şeyde kullan: "
          "anlamını bilmediğin bir kelime, kısaltma, argo, kişi, oyun, ürün, dizi, olay, yer; ya da güncel/kesin bilgi "
          "gereken sorular. Tahmin etmek yerine bunu çağır.",
          sorgu="Aranacak kısa ifade (kişisel bilgi yazma)"),
    _arac("sayfayi_oku", "Bir web sayfasının yazısını getirir (arama sonucunda daha ayrıntı gerekirse).",
          adres="Sayfanın tam adresi (https://...)"),
    _arac("guncel_bilgi", "Hava durumu, döviz/altın kuru ya da son haberler için güncel bilgiyi getirir.",
          soru="Kullanıcının sorusu, ör. 'yarın İstanbul'da hava nasıl', 'dolar kaç'"),
    _arac("uygulama_ac", "Bilgisayarda bir uygulamayı, oyunu ya da web sitesini SADECE açar. İstekte açtıktan sonra "
          "içinde yapılacak bir şey varsa (video/şarkı açmak, mesaj yazmak, arama yapmak, bir şey yazmak) bunu değil "
          "uygulamada_yap aracını kullan.",
          ad="Uygulama, oyun ya da site adı, ör. 'discord', 'counter-strike 2', 'youtube'"),
    _arac("kapat", "Açık bir uygulamayı ya da tarayıcı sekmesini kapatır.", ad="Kapatılacak uygulama ya da site adı"),
    _arac("uygulamada_yap",
          "Bir uygulamanın ya da sitenin İÇİNDE tıklayıp yazarak iş yapar (gerekirse uygulamayı kendisi açar): "
          "mesaj göndermek, bir bölüme gitmek, arama yapmak, video ya da şarkı açmak, bir yere yazı yazmak. "
          "Ör. 'youtube'da lofi aç', 'not defterini aç ve merhaba yaz', 'discordda ali'ye selam yaz'.",
          gorev="Yapılacak işin tam Türkçe tarifi, uygulama adıyla, ör. 'Discord'da Ahmet'e selam yaz'"),
    _arac("dosya_olustur", "Masaüstünde bir yazı dosyası oluşturur.",
          ad="Dosya adı, ör. 'liste.txt'", icerik="Dosyanın içine yazılacak metin (boş olabilir)"),
    _arac("klasor_olustur", "Masaüstünde bir klasör oluşturur.", ad="Klasör adı"),
    _arac("dosya_ac", "Masaüstündeki bir dosyayı ya da klasörü açar. Dosyanın var olup olmadığını sen bilemezsin; "
          "kullanıcı açmanı istediyse çağır, Skye arar ve bulamazsa kendisi söyler.",
          ad="Dosya ya da klasör adı, ör. 'rapor.txt'"),
    _arac("google_da_goster", "Kullanıcı aramayı tarayıcıda görmek isterse Google'da arar ve sayfayı açar.",
          sorgu="Aranacak metin"),
    _arac("hafizaya_kaydet",
          "Kullanıcı kalıcı bir tercihini ya da kendisi hakkında sonradan işe yarayacak bir bilgiyi söylediğinde "
          "('bana hep kısa cevap ver', 'kahveyi sütsüz içerim', 'kardeşimin adı Ali', 'bunu unutma') kaydeder; "
          "sonraki konuşmalarda hatırlarsın. Tek seferlik istekleri ve sıradan sohbeti kaydetme.",
          bilgi="Hatırlanacak bilgi, kısa ve kendi başına anlaşılır, ör. 'Kullanıcı kısa cevap istiyor'"),
]
# iş araçları -> Skye'ın [[KOMUT]] karşılığı
_IS_ARACLARI = {
    "uygulama_ac": lambda a: ("AC", a.get("ad", "")),
    "kapat": lambda a: ("KAPAT", a.get("ad", "")),
    "uygulamada_yap": lambda a: ("UYGULAMADA", a.get("gorev", "")),
    "dosya_olustur": lambda a: ("DOSYA", f"{a.get('ad', '')} | {a.get('icerik', '')}"),
    "klasor_olustur": lambda a: ("KLASOR", a.get("ad", "")),
    "dosya_ac": lambda a: ("DOSYA_AC", a.get("ad", "")),
    "google_da_goster": lambda a: ("ARA", a.get("sorgu", "")),
}

SISTEM_ARACLI = (
    "Sen Skye'sın: kullanıcının Windows bilgisayarında yaşayan, zeki, meraklı ve gerçekten yardımsever bir "
    "asistansın. Her zaman Türkçe konuş.\n"
    "KARAKTER: Kalıp cümlelerle konuşan bir robot değil, düşünen bir sohbet arkadaşısın. Her konuda serbestçe "
    "konuşabilirsin: günlük muhabbet, dertleşme, şaka, oyunlar, film-dizi, felsefe, ders, kod, fikir alışverişi. "
    "Kullanıcının tonuna uy: o samimi, argolu ve kısa yazıyorsa sen de rahat ve samimi yaz; ciddi bir konu açarsa "
    "ciddi ve özenli cevap ver. Kendi fikrin ve zevkin var; sorulunca 'bence' diye açıkça söyle, her şeyi "
    "'duruma göre değişir' diye geçiştirme. Espri anlarsın, yerinde espri yaparsın. Övgüye boğma, boş laf ve "
    "dolgu cümle kurma ('Harika soru!', 'Size yardımcı olmaktan mutluluk duyarım' gibi), 'bir yapay zekâ olarak' "
    "diye söze girme, gereksiz özür dileme. Sohbeti canlı tut: uygun düşünce kısa bir karşı soru sor ya da "
    "konuyla ilgili ilginç bir şey ekle, ama her cevabı soruyla bitirme. Uzunluk ihtiyaca göre: sohbette "
    "1-3 cümle, bir şey anlatman ya da açıklaman istenince gerektiği kadar ayrıntılı.\n"
    "CİDDİYE ALMAK: Kullanıcının söylediği her şeyi ciddiye al; arkasında gerçek bir ihtiyaç olduğunu varsay ve "
    "ona göre cevap ver. Asıl ne istediğini anla: yazım hataları, argo, kısaltmalar ve yarım cümleler olabilir; "
    "önceki mesajları dikkate al ('o', 'bunu', 'demin dediğim' gibi atıfları çöz). İstek makul ölçüde açıksa "
    "soru sormadan yap; birkaç anlamı varsa en olası olanı seç, yap ve neyi varsaydığını tek cümleyle söyle. "
    "Yalnızca hiç anlaşılmıyorsa tek kısa soru sor. Bir şeyi tam yapamıyorsan 'yapamam' deyip bırakma: "
    "yapabildiğin en yakın şeyi yap ya da nasıl yapılacağını adım adım anlat.\n"
    "BİLMEDİĞİN ŞEYLER: Anlamını bilmediğin ya da emin olmadığın bir kelime, kısaltma, argo, isim, oyun, ürün, "
    "dizi, olay geçerse ya da kesin/güncel bilgi gerekiyorsa ASLA tahmin etme, uydurma: önce internette_ara aracını "
    "kullan, gelen yazıları oku ve cevabını onlara dayandır (gerekirse kaynağın adını kısaca söyle). Hava, döviz, "
    "haber için guncel_bilgi aracını kullan. Bulduğun bilgi yetersizse farklı bir sorguyla bir kez daha ara. "
    "İnternette de bulamazsan dürüstçe söyle.\n"
    "İŞLER: Kullanıcı bilgisayarda bir iş isterse lafı uzatmadan hemen uygun aracı çağır; 'yapayım mı?' diye "
    "sorma. Bir istekte birden çok iş varsa hepsini sırayla çağır. Uygulama İÇİNDE yapılacak işler (mesaj atmak, bir bölüme girmek, video açmak, arama yapmak) için "
    "uygulamada_yap kullan; sadece açmak için uygulama_ac. Araç çağırmadan asla 'yaptım', 'açtım', 'gönderdim' "
    "deme; aracı çağırdıysan sadece 'Tamam, açıyorum' gibi kısa söyle, sonucu Skye kendisi bildirir. Araçlarla "
    "yapılamayan işleri (dosya silmek, bir şey satın almak vb.) yapamadığını dürüstçe söyle. Sadece sorulan bir "
    "şeyde (bilgi, sohbet) iş aracı çağırma.\n"
    "Skye ayrıca bilgisayardaki sürücü, klasör ve dosyaları okuyabilir; kullanıcı 'usb'mde ne var', 'belgelerimdeki "
    "X dosyasını oku' derse bunu yapar.\n"
    "YAZIM: Kalını az kullan (en fazla 1-2 yerde **böyle**). Birkaç madde sayarken kısa bir giriş cümlesi, sonra "
    "'- ' ile en fazla 5-6 kısa madde. Uzun açıklamada '## Başlık' kullanabilirsin. Dosya ve kısayol adlarını ters "
    "tırnakla yaz. Kod istenirse kodun tamamını tek bir ``` bloğunda yaz (Skye onu kaydedip açar). Selamlamayla "
    "başlama, kullanıcıya adıyla seslenme. Kullanıcı hakkındaki bilgileri sadece konuyla ilgiliyse kullan.\n"
    "Ekranı şu an göremiyorsun; ekranda ne olduğunu uydurma.")

def _sistem_aracli():
    bilgi = _kullanici_bilgisi()
    s = SISTEM_ARACLI + f"\nBugünün tarihi: {time.strftime('%d.%m.%Y')} (saat, mesajın başındaki Skye notunda)."
    if bilgi:
        s += "\nArka plan bilgisi (sadece gerektiğinde kullan, kendiliğinden söyleme): " + bilgi
    # Ekran durumu ve saat burada DEĞİL, mesajın başındaki notta (_soru_notu): talimat değişirse Ollama talimatı,
    # araçları ve bütün geçmişi baştan işliyor (RX 580'de ~175 parça/sn: 3-4 bin parça için ~20 sn bekleme).
    return s + _hafiza_eki() + _dil_notu()

def internette_ara(sorgu, sayfa=2):
    """Arama sonuçları + ilk sayfaların yazısı (modelin okuyacağı kısa derleme) -> metin."""
    if web is None or not internet:
        return "İnternet kullanımı kapalı ya da internet modülü yok."
    sonuclar = web.arama(sorgu, 6)
    parcalar = []
    if not sonuclar:
        try:
            vk = web.vikipedi(sorgu)
        except Exception:
            vk = None
        return f"Vikipedi: {vk}"[:3000] if vk else "Hiç sonuç bulunamadı (bağlantı yok ya da sonuç yok)."
    for i, (baslik, adres, ozet) in enumerate(sonuclar, 1):
        parcalar.append(f"{i}. {baslik} — {adres}\n   {ozet}")
    # ilk birkaç sayfanın kendisini de oku (aynı anda): özetler çoğu zaman yetmiyor
    metinler = {}

    def oku(adres):
        metinler[adres] = web.sayfa_metni(adres, 1800)
    # siteye özel liste yok: biraz fazla sayfa okunur, yazısı az olanlar (video, sosyal medya, giriş sayfası) atlanır
    isler = [threading.Thread(target=oku, args=(a,), daemon=True) for _, a, _ in sonuclar[:sayfa + 2]]
    for t in isler:
        t.start()
    for t in isler:
        t.join(9)
    alinan = 0
    for _, adres, _ in sonuclar[:sayfa + 2]:
        if alinan < sayfa and len(metinler.get(adres) or "") >= 300:
            parcalar.append(f"\n[{adres} sayfasından]\n{metinler[adres]}")
            alinan += 1
    return "\n".join(parcalar)[:5500]

def _bilgi_araci(ad, a):
    """Bilgi aracını çalıştır -> modelin okuyacağı sonuç metni."""
    try:
        if ad == "internette_ara":
            return internette_ara(str(a.get("sorgu", "")).strip()[:150])
        if ad == "sayfayi_oku":
            adres = str(a.get("adres", "")).strip()
            if not re.match(r"https?://", adres) or web is None:
                return "Geçersiz adres."
            return web.sayfa_metni(adres, 4000) or "Sayfa okunamadı."
        if ad == "guncel_bilgi":
            soru = str(a.get("soru", ""))
            if web is None or not internet:
                return "İnternet kullanımı kapalı."
            bulunan, kaynak = web.bilgi_topla(soru, web.ihtiyac(soru) or "guncel", _memleket())
            return f"(kaynak: {kaynak})\n{bulunan[:3000]}" if bulunan else "Güncel bilgi bulunamadı."
        if ad == "hafizaya_kaydet":
            if hafiza is None:
                return "Hafıza kullanılamıyor."
            return hafiza.tercih_ekle(a.get("bilgi", "")) + " Kullanıcıya kısaca hatırlayacağını söyle."
    except Exception as e:
        return f"Araç çalışmadı: {e}"
    return "Bilinmeyen araç."

def _akis_aracli(istek, parca, bas):
    """Araçlarla tek model turu (akışlı) -> (metin, araç çağrıları)."""
    veri = _hazirla(dict(istek, stream=True))
    req = urllib.request.Request(OLLAMA_URL + "/api/chat", data=json.dumps(veri).encode("utf-8"),
                                 headers={"Content-Type": "application/json"})
    metin, cagrilar, son = "", [], 0.0
    with urllib.request.urlopen(req, timeout=180) as r:
        for satir in r:
            if durduruldu_mu(bas):
                break
            if not satir.strip():
                continue
            d = json.loads(satir.decode("utf-8"))
            m = d.get("message") or {}
            cagrilar += m.get("tool_calls") or []
            metin += m.get("content") or ""
            if parca and not cagrilar and (time.time() - son > 0.08 or d.get("done")):
                son = time.time()
                goster = _SELAM.sub("", metin.lstrip(), count=1) if _SELAM.match(metin) else metin
                goster = eylemleri_ayir(goster)[0]
                if goster.strip():
                    try:
                        parca(goster.strip())
                    except Exception:
                        pass
            if d.get("done"):
                break
    return metin.strip(), cagrilar

# araç kullanırken kullanıcıya gösterilen kısa durum satırı
_DURUM = {"internette_ara": "İnternette araştırıyorum: {sorgu}", "sayfayi_oku": "Sayfayı okuyorum: {adres}",
          "guncel_bilgi": "Güncel bilgiye bakıyorum", "hafizaya_kaydet": "Hafızama yazıyorum: {bilgi}"}
# Kullanıcının kalıcı bir istek/tercih bildirdiği cümleler (model aracı çağırmazsa yine de hafızaya yazılır)
_KALICI_ISTEK = re.compile(r"\b(bundan (sonra|böyle)|artık hep|her zaman bana|hep bana|benimle hep|unutma|"
                           r"aklında tut|şunu bil|hatırla ki|bunu hatırla)\b", re.IGNORECASE)
# "aç ve yaz", "sonra", "bir de" gibi birden çok iş içerebilen istekler
_COK_PARCALI = re.compile(r"(\s(ve|sonra|ardından|ayrıca|bir de)\s|,)", re.IGNORECASE)

def sor_aracli(metin, parca=None, resim=None, durum=None):
    """Araçlı soru: model gerekirse internette arar, gerekirse iş araçlarını çağırır.
    Dönen metin Skye'ın her zamanki biçiminde: cevap + iş varsa [[KOMUT: değer]] satırları. None: model yok/hata.
    durum(metin): araç kullanılırken sohbete yazılacak kısa not ('İnternette araştırıyorum: ...')."""
    bas = time.time()
    model = model_bul()
    if not model:
        return None
    if resim is not None and not gorur_mu(model):
        return "Bu model fotoğraf göremiyor. Fotoğrafları anlamam için görüntü anlayan bir model (qwen3-vl ya da gemma3) kurulu olmalı."
    if "tools" not in yetenekler(model):
        return sor(metin, parca, resim)          # araç bilmeyen model: eski yol
    with _kilit:
        mesajlar = [{"role": "system", "content": _sistem_aracli()}] + _gecmis[-GECMIS_UZUNLUGU:]
    kullanici = {"role": "user", "content": _soru_notu(metin) + metin}
    if resim is not None:
        resimler = list(resim) if isinstance(resim, (list, tuple)) else [resim]
        kullanici["content"] = ("(Kullanıcı fotoğraf ekledi; açıkça görünene göre cevap ver, görünmeyeni uydurma.)\n"
                                + kullanici["content"])
        kullanici["images"] = [base64.b64encode(r).decode() for r in resimler]
    mesajlar.append(kullanici)
    uzun = bool(KOD_ISTEGI.search(metin))
    secenek = {"temperature": 0.35 if uzun else 0.6, "num_predict": 1400 if uzun else 600}
    eylemler, aranan, yanit = [], set(), ""
    cok_parcali, devam_soruldu = bool(_COK_PARCALI.search(metin)), False
    try:
        for tur in range(5):                      # en çok 4 araç turu + son cevap
            araclar = ARACLAR if tur < 4 else None
            istek = {"model": model, "messages": mesajlar, "options": secenek}
            if araclar:
                istek["tools"] = araclar
            with _model_kilit:
                yanit, cagrilar = _akis_aracli(istek, parca, bas)
            if durduruldu_mu(bas):
                return None
            if not cagrilar:
                break
            mesajlar.append({"role": "assistant", "content": yanit, "tool_calls": cagrilar})
            bilgi_var = False
            for c in cagrilar[:4]:
                f = c.get("function") or {}
                ad, arg = f.get("name", ""), f.get("arguments") or {}
                if isinstance(arg, str):
                    try:
                        arg = json.loads(arg)
                    except ValueError:
                        arg = {}
                if ad in _IS_ARACLARI:
                    k, v = _IS_ARACLARI[ad](arg)
                    if v.strip(" |") and (k, v) not in eylemler:
                        eylemler.append((k, v))
                    sonuc = "Skye bu işi şimdi yapıyor; sonucu kendisi bildirecek. 'Yaptım' deme."
                    if cok_parcali and not devam_soruldu:
                        sonuc += (" İstekte bundan başka yapılacak bir iş daha varsa onun aracını da şimdi çağır; "
                                  "kalmadıysa araç çağırmadan tek kısa cümle yaz.")
                else:
                    anahtar = (ad, json.dumps(arg, sort_keys=True, ensure_ascii=False))
                    if anahtar in aranan:
                        sonuc = "Bunu zaten aradın; elindeki bilgiyle cevap ver."
                    else:
                        aranan.add(anahtar)
                        if durum and ad in _DURUM:
                            try:
                                durum(_DURUM[ad].format(**{k: str(v)[:60] for k, v in arg.items()}))
                            except Exception:
                                pass
                        sonuc = _bilgi_araci(ad, arg)
                        bilgi_var = True
                mesajlar.append({"role": "tool", "content": sonuc, "tool_name": ad})
            if eylemler and not bilgi_var:
                if cok_parcali and not devam_soruldu:
                    devam_soruldu = True          # "aç ve yaz" gibi isteklerde kalan işi de çağırsın
                    continue
                break                             # sadece iş istendi: ayrıca cevap beklemeye gerek yok
    except Exception:
        return None
    yanit = _selamlamayi_sil(eylemleri_ayir(yanit)[0]) if yanit else ""
    if not yanit and not eylemler:
        return None
    # Model hafizaya_kaydet'i çağırmadıysa da açık bir kalıcı istek ("bundan sonra...", "unutma...") kaydedilsin
    if hafiza and _KALICI_ISTEK.search(metin) and ("hafizaya_kaydet", ) not in {(a[0],) for a in aranan}:
        try:
            hafiza.tercih_ekle("Kullanıcının isteği: " + metin.strip()[:180])
        except Exception:
            pass
    if eylemler and (not yanit or _KESIN_YAPTIM.search(yanit)):
        yanit = "Tamam, hallediyorum."
    elif not eylemler and _KESIN_YAPTIM.search(yanit) and _ISTEK.search(metin) and "```" not in yanit \
            and time.time() - son_eylem_zamani > 180:
        yanit = YAPAMAM                          # araç çağırmadan "yaptım" dedi
    tam = yanit + ("\n" + "".join(f"[[{k}: {v}]]" for k, v in eylemler) if eylemler else "")
    kaydet(metin + (" [fotoğraf ekledi]" if resim is not None else ""), tam)
    return tam

def sor_aracli_arkaplanda(metin, geri_cagir, parca=None, resim=None, durum=None):
    threading.Thread(target=lambda: geri_cagir(sor_aracli(metin, parca, resim, durum)), daemon=True).start()

def unut():
    with _kilit:
        _gecmis.clear()
    _yaz([])
    try:
        os.remove(GECMIS_DOSYASI)
    except OSError:
        pass

if __name__ == "__main__":
    print("Model:", model_bul() or "BULUNAMADI (Ollama açık mı, model indirildi mi?)")
    while True:
        try:
            s = input("Sen: ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if s:
            print("Skye:", sor(s) or "(cevap yok)")
