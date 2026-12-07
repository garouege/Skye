# -*- coding: utf-8 -*-
"""
skye_accounts.py - "Hesaplarım": uygulamalara giriş için kullanıcı adı ve şifre deposu.

Şifreler Windows'un DPAPI'siyle (CryptProtectData) şifrelenip saklanır: dosyayı yalnızca bu bilgisayardaki
bu Windows kullanıcısı açabilir, başka bir bilgisayara/kullanıcıya kopyalansa da okunamaz.
Şifreler sohbete, dil modeline, sohbet geçmişine ya da hiçbir kayda yazılmaz; sadece giriş anında,
Windows'un "şifre alanı" olarak bildirdiği kutuya klavyeyle yazılır.
"""
import base64
import ctypes
import ctypes.wintypes as wt
import json
import os
import re
import threading
import time
import uuid

DOSYA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "skye_accounts.json")
_ENTROPY = b"Skye.Hesaplarim.v1"      # ek anahtar: başka bir program DPAPI ile aynı veriyi kolayca açamasın
_kilit = threading.Lock()


class _BLOB(ctypes.Structure):
    _fields_ = [("cbData", wt.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _blob(data):
    buf = ctypes.create_string_buffer(data, len(data))
    return _BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), buf


def _dpapi(data, encrypt):
    crypt32, kernel32 = ctypes.windll.crypt32, ctypes.windll.kernel32
    src, _k1 = _blob(data)
    ent, _k2 = _blob(_ENTROPY)
    out = _BLOB()
    fn = crypt32.CryptProtectData if encrypt else crypt32.CryptUnprotectData
    # CRYPTPROTECT_UI_FORBIDDEN (0x1): hiçbir pencere açma
    ok = fn(ctypes.byref(src), None, ctypes.byref(ent), None, None, 0x1, ctypes.byref(out))
    if not ok:
        raise OSError("şifre çözülemedi (başka bir Windows kullanıcısında ya da bilgisayarda kaydedilmiş olabilir)")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        kernel32.LocalFree(out.pbData)


def _yukle():
    try:
        with open(DOSYA, "r", encoding="utf-8") as f:
            veri = json.load(f)
        return [h for h in veri if isinstance(h, dict) and h.get("id")]
    except Exception:
        return []


def _yaz(hesaplar):
    tmp = DOSYA + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(hesaplar, f, ensure_ascii=False, indent=1)
    os.replace(tmp, DOSYA)


def listele():
    """Hesaplar, ŞİFRESİZ: [{'id', 'label', 'app', 'user'}]."""
    with _kilit:
        return [{k: h.get(k, "") for k in ("id", "label", "app", "user")} for h in _yukle()]


def ekle(label, app, user, password):
    label, app, user = (str(x or "").strip() for x in (label, app, user))
    if not app or not user or not password:
        raise ValueError("uygulama, kullanıcı adı ve şifre gerekli")
    label = label or user
    sifre = base64.b64encode(_dpapi(str(password).encode("utf-8"), True)).decode()
    with _kilit:
        hesaplar = _yukle()
        if any(_sade(h["label"]) == _sade(label) and _sade(h["app"]) == _sade(app) for h in hesaplar):
            raise ValueError(f"'{label}' adında bir {app} hesabı zaten var")
        hesaplar.append({"id": uuid.uuid4().hex[:12], "label": label, "app": app, "user": user, "secret": sifre,
                         "added": time.strftime("%Y-%m-%d %H:%M")})
        _yaz(hesaplar)


def sil(hid):
    with _kilit:
        hesaplar = _yukle()
        kalan = [h for h in hesaplar if h["id"] != hid]
        if len(kalan) == len(hesaplar):
            return False
        _yaz(kalan)
        return True


def sifre(hid):
    """Giriş anında: hesabın şifresi (düz). Hiçbir yere kaydetme, yazdırma."""
    with _kilit:
        h = next((h for h in _yukle() if h["id"] == hid), None)
    if not h:
        raise KeyError("hesap bulunamadı")
    return _dpapi(base64.b64decode(h["secret"]), False).decode("utf-8")


def _sade(s):
    s = str(s or "").lower().replace("ı", "i").replace("İ", "i")
    return re.sub(r"[\W_]+", "", s)


GIRIS = re.compile(r"\b(gir|giriş yap|giris yap|geç|gec|bağlan|oturum aç|aç)\w*", re.IGNORECASE)
HESAP = re.compile(r"\b(hesab|hesap|account)\w*", re.IGNORECASE)


_GENEL = {"hesap", "account", "hesabı", "hesabim", "giriş", "login", "oturum"}


def bul(mesaj, secici=None):
    """Mesaj kayıtlı bir hesapla giriş isteğiyse -> (hesap, uygulama adı); birden çok aday -> ("çok", liste);
    değilse None. Kelimeler çekim eklerinden bağımsız karşılaştırılır ('riot alt hesap' ~ 'riot alt hesaba gir',
    'ikinci hesabımla', 'ana hesabıma geç'). Kurallar karar veremezse secici(mesaj, adaylar) -> sıra no | None
    (dil modeli) hangi hesabın kastedildiğini seçer."""
    import skye_features as feat
    if not GIRIS.search(mesaj):
        return None
    kelimeler = re.findall(r"[\w'’@.]+", mesaj)
    hesap_sozu = HESAP.search(mesaj) or any(feat.ayni_kelime("hesap", w) for w in kelimeler)
    hesaplar = listele()
    if not hesaplar:
        return None

    def gecer(parca):
        return any(feat.ayni_kelime(parca, w) for w in kelimeler)

    puanli = []
    for h in hesaplar:
        app_t = set(re.findall(r"\w+", feat.norm(h["app"])))
        ozel = [t for t in re.findall(r"\w+", feat.norm(h["label"]))
                if t not in _GENEL and not feat.ayni_kelime("hesap", t)]
        ad_ozel = [t for t in ozel if t not in app_t]          # 'riot alt hesap' -> ['alt']
        puan = 0
        if ad_ozel and all(gecer(t) for t in ad_ozel):
            puan = 2 + len(ad_ozel)
        elif not ad_ozel and ozel and all(gecer(t) for t in ozel) and hesap_sozu:
            puan = 1                                           # ad sadece uygulamanın adı ('riot hesabı')
        kul = _sade(h["user"])
        if kul and len(kul) >= 3 and kul in _sade(mesaj):
            puan = max(puan, 5)
        if puan and any(gecer(t) for t in app_t):
            puan += 1                                          # uygulamanın adı da geçiyor
        if puan:
            puanli.append((puan, h))
    if puanli:
        en = max(p for p, _ in puanli)
        uygun = [h for p, h in puanli if p == en]
        if len(uygun) == 1:
            return uygun[0], uygun[0]["app"]
        return ("çok", uygun)
    # kurallar bulamadı ama 'hesap' sözü ve giriş fiili var: hangi hesabın kastedildiğini modele sor
    if hesap_sozu and secici:
        try:
            n = secici(mesaj, hesaplar)
        except Exception:
            n = None
        if n is not None and 0 <= n < len(hesaplar):
            return hesaplar[n], hesaplar[n]["app"]
    return None
