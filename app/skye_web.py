# -*- coding: utf-8 -*-
"""
skye_web.py - Skye'ın internetten bilgi alması (tarayıcı açmadan, arka planda).

Sadece programların kullanması için açık, ücretsiz ve anahtarsız kaynaklar:
  Vikipedi (genel bilgi), Google Haberler RSS (güncel olaylar), Open-Meteo (hava durumu),
  Frankfurter / Avrupa Merkez Bankası (döviz kurları).
bilgi_topla(soru) soruya uyan kaynaklardan kısa bir metin döndürür; model cevabını buna dayandırır.
"""
import html
import json
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

UA = {"User-Agent": "SkyeAssistant/1.0 (yerel masaustu asistani)"}
ZAMAN_ASIMI = 8


def _al(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=ZAMAN_ASIMI) as r:
        return r.read().decode("utf-8", "ignore")


def _json(url, **q):
    return json.loads(_al(url + "?" + urllib.parse.urlencode(q)))


def _temiz(t):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", t or ""))).strip()


# ------------------------------------------------------------------ Vikipedi ---
def vikipedi(sorgu, dil="tr"):
    """Sorguya en uyan maddenin giriş kısmı: (başlık, metin) ya da None."""
    try:
        bul = _json(f"https://{dil}.wikipedia.org/w/api.php", action="query", list="search", srsearch=sorgu,
                    format="json", srlimit=5, srprop="")
        sonuc = bul.get("query", {}).get("search") or []
        if not sonuc:
            return None
        # ilk sonuç bazen alt madde ('... duraklama dönemi'): adı sorudaki kelimelerle en çok örtüşeni seç
        kelimeler = set(re.findall(r"\w+", sorgu.lower()))

        def puan(i_t):
            i, t = i_t
            ad = set(re.findall(r"\w+", t["title"].lower()))
            return (len(ad & kelimeler) / max(1, len(ad)), -i)
        baslik = max(enumerate(sonuc), key=puan)[1]["title"]
        sayfa = _json(f"https://{dil}.wikipedia.org/w/api.php", action="query", prop="extracts", exintro=1,
                      explaintext=1, redirects=1, titles=baslik, format="json")
        for p in sayfa.get("query", {}).get("pages", {}).values():
            metin = (p.get("extract") or "").strip()
            if metin:
                return baslik, metin[:1800]
    except Exception:
        return None
    return None


# --------------------------------------------------------- uygulama adı öğrenme ---
def uygulama_ipuclari(ad):
    """Kullanıcının söylediği uygulama adı ('riot', 'ts3', 'obs') için internette ne yazıyor: arama sonuçlarının
    başlık ve özetleri (küçük harf, düz metin) ya da ''. Bilgisayardaki doğru programı bulmak için kullanılır."""
    parca = []
    try:
        req = urllib.request.Request("https://www.bing.com/search?" + urllib.parse.urlencode(
            {"q": f"{ad} program windows", "setlang": "tr"}),
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"})
        with urllib.request.urlopen(req, timeout=ZAMAN_ASIMI) as r:
            t = r.read().decode("utf-8", "ignore")
        parca += re.findall(r"<h2[^>]*>(.*?)</h2>", t, re.S)[:10]
        parca += re.findall(r'<p[^>]*class="[^"]*b_lineclamp[^"]*"[^>]*>(.*?)</p>', t, re.S)[:10]
    except Exception:
        pass
    if not parca:                         # arama motoru cevap vermezse: Vikipedi'deki madde adları
        try:
            r = _json("https://en.wikipedia.org/w/api.php", action="query", list="search",
                      srsearch=f"{ad} software", format="json", srlimit=8)
            parca += [s["title"] + " " + s.get("snippet", "") for s in r.get("query", {}).get("search", [])]
        except Exception:
            pass
    return " \n ".join(_temiz(p) for p in parca).lower()


_TARAYICI = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}


def site_adresi(ad):
    """Söylenen ad ('youtube', 'ekşi sözlük') bir web sitesiyse ana adresi: arama sonuçlarında alan adı söylenen
    adla örtüşen ilk sonuç ('https://www.youtube.com'). Bulunamazsa None. Hiçbir siteye özel bilgi yok."""
    duz = re.sub(r"[\W_]+", "", (ad or "").lower().translate(str.maketrans("çğıöşü", "cgiosu")))   # alan adında Türkçe harf yok
    if len(duz) < 2:
        return None
    for _, adres, _ in arama(f"{ad} resmi site", 8):
        p = urllib.parse.urlparse(adres)
        host = (p.netloc or "").lower().split(":")[0]
        if not host:
            continue
        etiket = host[4:] if host.startswith("www.") else host
        govde = re.sub(r"[\W_]+", "", etiket.rsplit(".", 1)[0])       # "youtube.com" -> "youtube"
        ana = etiket.split(".")[-2] if etiket.count(".") >= 1 else etiket   # "mail.google.com" -> "google"
        if duz == govde or duz == ana or (len(duz) >= 4 and (govde.startswith(duz) or duz.startswith(govde)
                                                            and len(govde) >= 4)):
            return f"{p.scheme or 'https'}://{host}"
    return None


def _gercek_adres(adres):
    """Arama motorunun yönlendirme bağlantısından asıl sayfa adresi (bing.com/ck/a?...&u=a1<base64>)."""
    m = re.search(r"[?&]u=a1([^&]+)", adres)
    if "bing.com/ck/" in adres and m:
        import base64
        try:
            return base64.urlsafe_b64decode(m.group(1) + "=" * (-len(m.group(1)) % 4)).decode("utf-8", "ignore")
        except ValueError:
            pass
    return adres


_CHROME = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                         "Chrome/131.0 Safari/537.36"}


def _ddg(sorgu, adet, dil=None):
    """DuckDuckGo (HTML sürümü) sonuçları: 'nasıl yapılır' sayfalarını iyi buluyor."""
    q = {"q": sorgu}
    if dil == "en":
        q["kl"] = "us-en"
    req = urllib.request.Request("https://html.duckduckgo.com/html/?" + urllib.parse.urlencode(q), headers=_CHROME)
    with urllib.request.urlopen(req, timeout=ZAMAN_ASIMI) as r:
        t = r.read().decode("utf-8", "ignore")
    out = []
    for blok in re.split(r'<div class="result results_links', t)[1:]:
        a = re.search(r'class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>', blok, re.S)
        if not a or "ad_domain" in blok[:400]:
            continue
        adres = html.unescape(a.group(1))
        m = re.search(r"[?&]uddg=([^&]+)", adres)
        if m:
            adres = urllib.parse.unquote(m.group(1))
        if adres.startswith("//"):
            adres = "https:" + adres
        ozet = re.search(r'class="result__snippet"[^>]*>(.*?)</a>', blok, re.S)
        out.append((_temiz(a.group(2)), adres, _temiz(ozet.group(1)) if ozet else ""))
        if len(out) >= adet:
            break
    return out


def arama(sorgu, adet=8, dil=None):
    """Arama motorundan sonuçlar: [(başlık, adres, özet)]. Bağlantı yoksa []. dil='en': İngilizce sonuçlar.
    Önce DuckDuckGo; cevap vermezse Bing."""
    try:
        out = _ddg(sorgu, adet, dil)
        if out:
            return out
    except Exception:
        pass
    q = {"q": sorgu}
    if dil:
        q["setlang"] = dil
    try:
        req = urllib.request.Request("https://www.bing.com/search?" + urllib.parse.urlencode(q), headers=_TARAYICI)
        with urllib.request.urlopen(req, timeout=ZAMAN_ASIMI) as r:
            t = r.read().decode("utf-8", "ignore")
    except Exception:
        return []
    out = []
    for blok in re.findall(r'<li class="b_algo".*?</li>', t, re.S):
        a = re.search(r'<h2[^>]*>\s*<a[^>]*href="(https?://[^"]+)"[^>]*>(.*?)</a>', blok, re.S)
        if not a:
            continue
        ozet = re.search(r"<p[^>]*>(.*?)</p>", blok, re.S)
        out.append((_temiz(a.group(2)), _gercek_adres(html.unescape(a.group(1))), _temiz(ozet.group(1)) if ozet else ""))
        if len(out) >= adet:
            break
    return out


def sayfa_metni(adres, uzunluk=3000):
    """Bir web sayfasının düz yazısı (betikler, menüler atılmış), en fazla `uzunluk` karakter."""
    try:
        req = urllib.request.Request(adres, headers=_TARAYICI)
        with urllib.request.urlopen(req, timeout=ZAMAN_ASIMI) as r:
            if "html" not in (r.headers.get("Content-Type") or ""):
                return ""
            t = r.read(800_000).decode("utf-8", "ignore")
    except Exception:
        return ""
    t = re.sub(r"(?is)<(script|style|nav|header|footer|aside|noscript|svg)[^>]*>.*?</\1>", " ", t)
    m = re.search(r"(?is)<(article|main)[^>]*>(.*?)</\1>", t)
    return _temiz(m.group(2) if m else t)[:uzunluk]


# ------------------------------------------------------------------ haberler ---
def haberler(sorgu, adet=6):
    """Google Haberler'de sorguyla ilgili son başlıklar: ['başlık (kaynak, tarih)', ...]."""
    try:
        xml = _al("https://news.google.com/rss/search?" +
                  urllib.parse.urlencode({"q": sorgu, "hl": "tr", "gl": "TR", "ceid": "TR:tr"}))
        kok = ET.fromstring(xml)
    except Exception:
        return []
    out = []
    for it in kok.iter("item"):
        baslik = _temiz(it.findtext("title"))
        try:
            zaman = datetime.strptime((it.findtext("pubDate") or "")[:25], "%a, %d %b %Y %H:%M:%S")
        except ValueError:
            zaman = datetime.min
        if baslik:
            out.append((zaman, baslik))
    out.sort(key=lambda x: x[0], reverse=True)          # en yeni haber en üstte ("son maç" doğru anlaşılsın)
    return [b + (f" ({z:%d.%m.%Y})" if z != datetime.min else "") for z, b in out[:adet]]


# ---------------------------------------------------------------- hava durumu ---
KOD = {0: "açık", 1: "çoğunlukla açık", 2: "parçalı bulutlu", 3: "kapalı", 45: "sisli", 48: "kırağılı sis",
       51: "hafif çisenti", 53: "çisenti", 55: "yoğun çisenti", 61: "hafif yağmurlu", 63: "yağmurlu",
       65: "şiddetli yağmurlu", 66: "dondurucu yağmur", 67: "dondurucu yağmur", 71: "hafif karlı", 73: "karlı",
       75: "yoğun karlı", 77: "kar taneli", 80: "sağanak", 81: "sağanak", 82: "şiddetli sağanak",
       85: "kar sağanağı", 86: "kar sağanağı", 95: "gök gürültülü fırtına", 96: "dolulu fırtına",
       99: "dolulu fırtına"}

_EK = re.compile(r"(?:'?(?:daki|deki|taki|teki|da|de|ta|te|nın|nin|nun|nün|ın|in|un|ün|ya|ye|a|e|dan|den|tan|ten))$")
_HAVA_DISI = {"hava", "havalar", "durumu", "nasıl", "nasil", "bugün", "yarın", "yarin", "kaç", "derece", "olacak",
              "yağmur", "yağacak", "mı", "mi", "mu", "mü", "şu", "an", "şimdi", "bu", "hafta", "sonu", "sıcaklık",
              "soğuk", "sıcak", "karlı", "güneşli", "yağmurlu", "ne", "var", "acaba", "skye", "bana", "söyle",
              "öğren", "bak", "durum", "akşam", "sabah", "gece"}


def _yer(ad):
    try:
        r = _json("https://geocoding-api.open-meteo.com/v1/search", name=ad, count=1, language="tr")
        return (r.get("results") or [None])[0]
    except Exception:
        return None


def sehir_bul(metin):
    """Cümledeki yer adı ('izmir'de hava nasıl' -> İzmir bilgisi) ya da None."""
    for k in re.findall(r"[\wçğıöşüÇĞİÖŞÜ']+", metin):
        k = k.lower()
        if k in _HAVA_DISI or len(k) < 3:
            continue
        for aday in dict.fromkeys([k.replace("'", ""), _EK.sub("", k)]):
            if len(aday) >= 3 and aday not in _HAVA_DISI:
                yer = _yer(aday)
                if yer:
                    return yer
    return None


def hava(metin, varsayilan=None):
    """Cümledeki şehrin (yoksa varsayılan şehrin) hava durumu: kısa metin ya da None."""
    yer = sehir_bul(metin) or (_yer(varsayilan) if varsayilan else None)
    if not yer:
        return None
    try:
        r = _json("https://api.open-meteo.com/v1/forecast", latitude=yer["latitude"], longitude=yer["longitude"],
                  current="temperature_2m,apparent_temperature,weather_code,wind_speed_10m,relative_humidity_2m",
                  daily="weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
                  timezone="auto", forecast_days=3)
    except Exception:
        return None
    c, d = r.get("current", {}), r.get("daily", {})
    satirlar = [f"{yer['name']} ({yer.get('admin1') or yer.get('country', '')}) şu an: "
                f"{c.get('temperature_2m')}°C (hissedilen {c.get('apparent_temperature')}°C), "
                f"{KOD.get(c.get('weather_code'), 'bilinmiyor')}, rüzgar {c.get('wind_speed_10m')} km/sa, "
                f"nem %{c.get('relative_humidity_2m')}."]
    for i, gun in enumerate(("Bugün", "Yarın", "Öbür gün")):
        try:
            satirlar.append(f"{gun}: {KOD.get(d['weather_code'][i], '?')}, en düşük {d['temperature_2m_min'][i]}°C, "
                            f"en yüksek {d['temperature_2m_max'][i]}°C, yağış ihtimali "
                            f"%{d['precipitation_probability_max'][i]}.")
        except (KeyError, IndexError, TypeError):
            break
    return "\n".join(satirlar)


# ------------------------------------------------------------------- döviz ---
PARA = {"dolar": "USD", "usd": "USD", "euro": "EUR", "avro": "EUR", "eur": "EUR", "sterlin": "GBP", "pound": "GBP",
        "gbp": "GBP", "yen": "JPY", "frank": "CHF", "ruble": "RUB", "yuan": "CNY", "riyal": "SAR", "dinar": "KWD",
        "manat": "AZN", "lira": "TRY", "tl": "TRY"}


def doviz(metin):
    """'dolar kaç tl' -> 1 USD = ... TRY (Avrupa Merkez Bankası günlük kuru)."""
    bulunan = []
    for k in re.findall(r"[\wçğıöşü]+", metin.lower()):
        for ad, kod in PARA.items():
            if k.startswith(ad) and kod not in bulunan:
                bulunan.append(kod)
    bulunan = [b for b in bulunan if b != "TRY"]
    if not bulunan:
        return None
    satirlar = []
    for kod in bulunan[:3]:
        try:
            r = _json("https://api.frankfurter.app/latest", **{"from": kod, "to": "TRY"})
            satirlar.append(f"1 {kod} = {r['rates']['TRY']} TRY ({r.get('date')} tarihli Avrupa Merkez Bankası kuru)")
        except Exception:
            pass
    return "\n".join(satirlar) or None


# ------------------------------------------------------------------ yönlendirme ---
HAVA_RE = re.compile(r"(hava (durumu|nasıl|nasil|kaç|kac|yağ|soğuk|sıcak)|havalar|kaç derece|yağmur yağ|kar yağ)", re.I)
DOVIZ_RE = re.compile(r"\b(dolar|euro|avro|sterlin|döviz|yen|frank|ruble|yuan)\w*", re.I)
GUNCEL_RE = re.compile(r"(son dakika|haber|gündem|bugün ne oldu|son durum|maç|skor|kim kazandı|seçim|deprem|"
                       r"açıklandı|çıktı mı|ne zaman çıkacak|fiyatı|kaç para|borsa|bitcoin|altın|güncel|şu an|"
                       r"bu yıl|geçen hafta|dün|transfer)", re.I)
BILGI_RE = re.compile(r"(nedir|ne demek|kimdir|\bkim\b|kimin|ne zaman|hangi yıl|kaç yılında|nerede|nerededir|"
                      r"başkenti|nüfusu|en büyük|en uzun|en yüksek|kaç (?:yaşında|metre|kilometre|kişi)|"
                      r"tarihi|hakkında bilgi|anlat|açıkla|bilgi ver|ne işe yarar|icat|keşfet|yazarı|"
                      r"yönetmeni|oyuncu|şarkıcı|hangi ülke|hangi şehir)", re.I)
_SORU_DOLGU = re.compile(r"\b(nedir|ne demek|kimdir|kim|kimin|ne zaman|nerede|nerededir|hakkında bilgi ver|hakkında|"
                         r"bilgi ver|bana|anlat|anlatır mısın|açıkla|söyle|skye|lütfen|acaba|mı|mi|mu|mü|"
                         r"misin|mısın|biliyor musun)\b|[?!.]", re.I)


def ihtiyac(soru):
    """Soru internete bakmayı gerektiriyor mu? 'hava' / 'doviz' / 'guncel' / 'bilgi' / None."""
    if HAVA_RE.search(soru):
        return "hava"
    if DOVIZ_RE.search(soru) and re.search(r"(kaç|kac|ne kadar|kuru|fiyat)", soru, re.I):
        return "doviz"
    if GUNCEL_RE.search(soru):
        return "guncel"
    if BILGI_RE.search(soru):
        return "bilgi"
    return None


def bilgi_topla(soru, tur=None, varsayilan_sehir=None):
    """Soruya uyan kaynaklardan bilgi: (metin, kaynak adı) ya da (None, None)."""
    tur = tur or ihtiyac(soru) or "bilgi"
    if tur == "hava":
        m = hava(soru, varsayilan_sehir)
        return (m, "Open-Meteo hava durumu") if m else (None, None)
    if tur == "doviz":
        m = doviz(soru)
        return (m, "Avrupa Merkez Bankası kurları") if m else (None, None)
    konu = re.sub(r"\s+", " ", _SORU_DOLGU.sub(" ", soru)).strip() or soru
    if tur == "guncel":
        with ThreadPoolExecutor(2) as ex:
            h, v = ex.submit(haberler, konu), ex.submit(vikipedi, konu)
            h, v = h.result(), v.result()
        parca = []
        if h:
            parca.append("Son haber başlıkları:\n" + "\n".join("- " + x for x in h))
        if v:
            parca.append(f"Vikipedi '{v[0]}': {v[1][:800]}")
        return ("\n\n".join(parca), "Google Haberler ve Vikipedi") if parca else (None, None)
    v = vikipedi(konu) or vikipedi(konu, "en")
    return (f"Vikipedi '{v[0]}': {v[1]}", "Vikipedi") if v else (None, None)


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    for s in sys.argv[1:]:
        print(s, "->", ihtiyac(s))
        print(bilgi_topla(s, varsayilan_sehir="Antalya"))
        print()
