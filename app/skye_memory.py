# -*- coding: utf-8 -*-
"""
skye_memory.py - Skye'ın uzun süreli hafızası (bütün konuşmaları modele yığmadan).

Üç parça:
  1) Tercihler: kullanıcının kalıcı istekleri ve kendisi hakkındaki bilgiler ("kısa cevap ver",
     "kardeşimin adı Ali"). Model bunları hafizaya_kaydet aracıyla ekler; her soruda talimata kısaca eklenir.
  2) Özet: kısa süreli geçmişten düşen eski mesajlar boşa gitmez; model boştayken birkaç cümlelik
     bir özete katılır ve özet talimata eklenir.
  3) İlgili eski konuşma: kayıtlı sohbetlerde, o anki soruyla en çok ortak kelimesi olan soru-cevap
     bulunur; yalnızca gerçekten ilgiliyse talimata eklenir.
Dosya: skye_memory.json (bu bilgisayara özel, depoya girmez).
"""
import glob
import json
import os
import re
import threading
import time

BURASI = os.path.dirname(os.path.abspath(__file__))
DOSYA = os.path.join(BURASI, "skye_memory.json")
SOHBETLER = os.path.join(BURASI, "chats")
EN_COK_TERCIH = 40
OZET_SINIRI = 900          # özet en fazla bu kadar karakter
_kilit = threading.Lock()

# Arama için anlamsız kelimeler (bağlaçlar, zamirler, soru ekleri)
_BOS = set("ve ile ama fakat de da ki mi mı mu mü bu şu o bir ben sen biz siz onlar için gibi çok daha en ne "
           "neden nasıl niye hangi kim nerede şey var yok olur oldu olarak bana sana beni seni şimdi sonra "
           "evet hayır tamam peki yani hem ya veya yada lütfen vardı yoktu olan hani kime kimi neydi nerde "
           "yaz yazar yapar yap söyle söyler".split())


def _norm(s):
    s = (s or "").replace("I", "ı").replace("İ", "i").lower()
    return re.sub(r"[^\wçğıöşü]+", " ", s)


def _kelimeler(s):
    # Türkçe ekler yüzünden kelimenin ilk 5 harfi karşılaştırılır ("discordda" ~ "discord")
    return {w[:5] for w in _norm(s).split() if len(w) > 2 and w not in _BOS}


def _oku():
    try:
        with open(DOSYA, "r", encoding="utf-8") as f:
            d = json.load(f)
            return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _yaz(d):
    tmp = DOSYA + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, DOSYA)


# ---------------------------------------------------------------- tercihler ---
def tercih_ekle(bilgi):
    """Kalıcı bir bilgi/tercih ekle. Benzeri varsa yenisi onun yerine geçer. -> modelin okuyacağı sonuç."""
    bilgi = re.sub(r"\s+", " ", str(bilgi or "")).strip()[:200]
    if len(bilgi) < 3:
        return "Kaydedilecek bilgi boş."
    with _kilit:
        d = _oku()
        liste = [t for t in d.get("prefs", []) if isinstance(t, str)]
        yeni = _kelimeler(bilgi)
        for i, eski in enumerate(liste):
            ek = _kelimeler(eski)
            if ek and yeni and len(ek & yeni) / len(ek | yeni) >= 0.6:   # aynı konunun güncel hali
                liste[i] = bilgi
                break
        else:
            liste.append(bilgi)
        d["prefs"] = liste[-EN_COK_TERCIH:]
        _yaz(d)
    return "Hafızaya kaydedildi."


def tercihler():
    return [t for t in _oku().get("prefs", []) if isinstance(t, str)]


def tercih_sil(i):
    with _kilit:
        d = _oku()
        liste = d.get("prefs", [])
        if 0 <= i < len(liste):
            del liste[i]
            _yaz(d)


# -------------------------------------------------------------------- özet ---
def ozet():
    return str(_oku().get("summary") or "")


def bekleyen_ekle(mesajlar):
    """Kısa süreli geçmişten düşen mesajları özetlenmek üzere sıraya koy."""
    if not mesajlar:
        return
    with _kilit:
        d = _oku()
        d.setdefault("pending", []).extend(
            {"role": m.get("role"), "content": str(m.get("content") or "")[:600]} for m in mesajlar
            if m.get("role") in ("user", "assistant") and m.get("content"))
        d["pending"] = d["pending"][-60:]
        _yaz(d)


def ozetle(cagir):
    """Bekleyen mesajları eski özetle birleştirip yeni özet yaz. cagir(istem) -> metin ya da None
    (model meşgulse None döner; mesajlar sırada kalır, sonra yine denenir)."""
    d = _oku()
    bekleyen = d.get("pending") or []
    if len(bekleyen) < 6:                     # birkaç mesaj birikmeden modeli yorma
        return False
    konusma = "\n".join(("Kullanıcı: " if m["role"] == "user" else "Skye: ") + m["content"] for m in bekleyen)
    istem = ("Aşağıda Skye ile kullanıcının eski konuşmasının özeti ve ardından gelen yeni mesajlar var. "
             "Bunları birleştirip EN FAZLA 6 kısa cümlelik yeni bir özet yaz. Sadece sonradan işe yarayacakları "
             "tut: kullanıcının ne üzerinde çalıştığı, verdiği kararlar, yarım kalan işler, önemli olaylar. "
             "Selamlaşmayı, şakaları, tek seferlik soruları atla. Kişisel bilgileri abartma. Sadece özeti yaz.\n\n"
             f"ESKİ ÖZET: {d.get('summary') or '(yok)'}\n\nYENİ MESAJLAR:\n{konusma[-5000:]}")
    yeni = cagir(istem)
    if not yeni:
        return False
    yeni = re.sub(r"\s+", " ", yeni).strip()[:OZET_SINIRI]
    with _kilit:
        d = _oku()
        d["summary"] = yeni
        d["pending"] = (d.get("pending") or [])[len(bekleyen):]
        d["summary_at"] = time.time()
        _yaz(d)
    return True


def unut():
    with _kilit:
        d = _oku()
        d.pop("summary", None)
        d.pop("pending", None)
        _yaz(d)


# ----------------------------------------------------- ilgili eski konuşma ---
_on_bellek = {"imza": None, "ciftler": []}


def _ciftler():
    """Kayıtlı sohbetlerdeki (kullanıcı, Skye) soru-cevap çiftleri; dosyalar değişmedikçe yeniden okunmaz."""
    dosyalar = sorted(glob.glob(os.path.join(SOHBETLER, "*.json")))
    imza = tuple((f, os.path.getmtime(f)) for f in dosyalar)
    if imza == _on_bellek["imza"]:
        return _on_bellek["ciftler"]
    ciftler = []
    for f in dosyalar:
        try:
            with open(f, "r", encoding="utf-8") as fh:
                satirlar = json.load(fh).get("lines") or []
        except Exception:
            continue
        for a, b in zip(satirlar, satirlar[1:]):
            if a and b and a[0] == "user" and b[0] == "bot" and isinstance(a[1], str) and isinstance(b[1], str):
                ciftler.append((a[1][:400], b[1][:500], _kelimeler(a[1]), _kelimeler(b[1][:300])))
    _on_bellek.update(imza=imza, ciftler=ciftler)
    return ciftler


def ilgili(metin, haric=()):
    """Soruyla ilgili en iyi eski soru-cevap -> 'Kullanıcı: ... / Skye: ...' ya da ''.
    haric: şu anki kısa süreli geçmişte zaten olan metinler (tekrar eklenmesin)."""
    soru = _kelimeler(metin)
    if not soru:
        return ""
    haric = {str(h)[:400] for h in haric}
    en_iyi, puan = None, 0.0
    for s, c, kel_s, kel_c in _ciftler():
        if s in haric:
            continue
        o_s, o_c = len(soru & kel_s), len(soru & (kel_c - kel_s))
        if not o_s:                       # eski soruda hiç ortak kelime yoksa ilgili sayılmaz
            continue
        p = (2 * o_s + o_c) / (2 * len(soru))     # sorunun kelimelerinin ne kadarı karşılanıyor (0..1+)
        if p > puan:
            en_iyi, puan = (s, c), p
    if not en_iyi or puan < 0.5:
        return ""
    return f"Kullanıcı: {en_iyi[0]}\nSkye: {en_iyi[1]}"


def talimat_eki(metin="", haric=()):
    """Sistem talimatına eklenecek hafıza bölümü (boş olabilir)."""
    parcalar = []
    t = tercihler()
    if t:
        parcalar.append("Kullanıcının kalıcı tercihleri ve kendisi hakkında söyledikleri (bunlara uy, kendiliğinden "
                        "sayıp dökme): " + "; ".join(t[-20:]))
    o = ozet()
    if o:
        parcalar.append("Daha önceki konuşmaların özeti (gerekirse kullan): " + o)
    if metin:
        i = ilgili(metin, haric)
        if i:
            parcalar.append("Bu soruyla ilgili olabilecek eski bir konuşma (sadece gerçekten ilgiliyse kullan):\n" + i)
    return ("\n" + "\n".join(parcalar)) if parcalar else ""
