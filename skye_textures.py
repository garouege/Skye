# -*- coding: utf-8 -*-
"""
skye_textures.py - Temaların arka plan resimleri: listeleme, seçme ve temanın rengine boyama.

Resimler (hepsi textures/ altında):
  <stil>/gunduz/, <stil>/gece/           stilin resimleri (aero, xp, vista, chrome, gloss, darkaero): varsayilan.jpg stilin kendi resmi,
                                         yanındakiler kullanıcının eklediği resimler (jpg, jpeg, png, webp)
  aurora/gunduz/, aurora/gece/           kodla üretilen aurora resimleri (skye_aurora.py), her stilde görünür
  _cache/                                renge boyanmış kopyalar (gizli klasör; silinirse yeniden üretilir)

Boyama: resim tek renk ağırlıklıysa (soyut dalgalar, aurora) baskın tonu temanın rengine çevrilir; ışıklar ve
koyu-açık yerler aynen kalır. Fotoğraf gibi çok renkli resimler (gökyüzü + çimen) hiç boyanmaz. Hangi resmin
boyanacağı resme bakılarak anlaşılır; hiçbir resme özel ayar yok. Boyanmış kopyalar textures/_cache'te saklanır.
"""
import hashlib
import json
import math
import threading
from pathlib import Path

from PIL import Image

TEX_DIR = Path(__file__).resolve().parent / "textures"
CACHE = TEX_DIR / "_cache"
DEFAULT = "varsayilan"              # <stil>/<gunduz|gece>/varsayilan.jpg: stilin kendi resmi
AURORA = "aurora"
STYLES = ("aero", "xp", "vista", "chrome", "gloss", "darkaero", "glacier")
EXTS = (".jpg", ".jpeg", ".png", ".webp")
_lock = threading.Lock()
_info = None                       # id -> {"m": mtime, "hue": derece, "tint": bool}


def _cache_dir():
    """Boyanmış kopyaların klasörü: yoksa açılır ve gizlenir (kullanıcının resim klasörlerini karıştırmasın)."""
    if not CACHE.is_dir():
        CACHE.mkdir(parents=True, exist_ok=True)
        try:
            import ctypes
            ctypes.windll.kernel32.SetFileAttributesW(str(CACHE), 0x2)      # FILE_ATTRIBUTE_HIDDEN
        except Exception:
            pass


def _mode(night):
    return "gece" if night else "gunduz"


def _key(style, night):
    return f"{style}_{'night' if night else 'day'}"


def _safe(rel):
    """textures/ içindeki bir resim (dışarı çıkan ya da önbellekteki yollar kabul edilmez)."""
    p = (TEX_DIR / rel).resolve()
    if TEX_DIR.resolve() not in p.parents or CACHE.resolve() in p.parents or p.suffix.lower() not in EXTS \
            or not p.is_file():
        return None
    return p


def _label(p):
    n = p.stem.replace("_", " ").replace("-", " ").strip()
    if n.lower().startswith("aurora "):
        n = "Aurora · " + n[7:]
    return n[:1].upper() + n[1:]


def listele(style, night):
    """Bu stil ve modda seçilebilecek resimler: [{'id', 'name', 'tint'}] (ilk sıradaki varsayılan)."""
    style = style if style in STYLES else "aero"
    out, seen = [], set()
    cands = []
    for folder in (TEX_DIR / style / _mode(night), TEX_DIR / AURORA / _mode(night)):
        if folder.is_dir():   # her klasörde önce varsayılan, sonra ada göre
            cands += sorted((p for p in folder.iterdir() if p.suffix.lower() in EXTS),
                            key=lambda p: (p.stem.lower() != DEFAULT, p.name.lower()))
    for p in cands:
        if not p.is_file():
            continue
        rel = p.relative_to(TEX_DIR).as_posix()
        if rel in seen:
            continue
        seen.add(rel)
        out.append({"id": rel, "name": "Varsayılan" if p.stem.lower() == DEFAULT else _label(p),
                    "tint": bilgi(rel).get("tint", False)})
    return out


def boyansin_mi(cfg, rel):
    """Bu resim temanın rengine boyansın mı: kullanıcı menüdeki kutuyla seçtiyse o, yoksa Skye'ın tahmini."""
    paint = {_eski_ad(k): v for k, v in (cfg.get("tex_paint") or {}).items()}
    over = paint.get(rel)
    return bool(over) if over is not None else bool(_info_cached(rel).get("tint"))


def boya_ayarla(cfg, rel, value):
    if not _safe(rel):
        raise ValueError("Böyle bir arka plan resmi yok")
    cfg.setdefault("tex_paint", {})[rel] = bool(value)


def secili(cfg, style, night):
    """Seçilen resmin kimliği (yoksa ya da silindiyse stilin varsayılanı)."""
    rel = _eski_ad((cfg.get("tex") or {}).get(_key(style, night)))
    if rel and _safe(rel):
        return rel
    return f"{style if style in STYLES else 'aero'}/{_mode(night)}/{DEFAULT}.jpg"


def _eski_ad(rel):
    """Eski düzende kaydedilmiş seçim ('vista_night.jpg') -> yeni yeri ('vista/gece/varsayilan.jpg')."""
    for st in STYLES:
        for night in (False, True):
            if rel == f"{_key(st, night)}.jpg":
                return f"{st}/{_mode(night)}/{DEFAULT}.jpg"
    return rel


def sec(cfg, style, night, rel):
    if not _safe(rel):
        raise ValueError("Böyle bir arka plan resmi yok")
    cfg.setdefault("tex", {})[_key(style, night)] = rel


def sky_url(cfg, style, night, accent):
    """Pencerenin kullanacağı arka plan adresi. Boyanacaksa renk de adreste: renk değişince yeni resim gelir.
    Ucuzdur (her 0.25 sn'de çağrılabilir): dosya üretmez, sadece adres yazar."""
    from urllib.parse import quote
    rel = secili(cfg, style, night)
    color = (accent or "").lstrip("#").lower() if boyansin_mi(cfg, rel) else ""
    return f"/tex?f={quote(rel)}&c={color}"


# ------------------------------------------------------------ renk analizi ---
INFO_V = 2          # boyama kuralı değişince artar: eski analizler yeniden yapılır

def _load_info():
    global _info
    if _info is None:
        try:
            _info = json.loads((CACHE / "info.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _info = {}
    return _info


def _info_cached(rel):
    """Analiz edilmiş bilgi (yoksa boş: ilk listelemede ya da ilk resim isteğinde hesaplanır)."""
    d = _load_info().get(rel) or {}
    p = TEX_DIR / rel
    try:
        if d and d.get("v") == INFO_V and abs(d.get("m", 0) - p.stat().st_mtime) < 1:
            return d
    except OSError:
        return {}
    return bilgi(rel)


def bilgi(rel):
    """Resmin baskın tonu ve boyanabilir mi (tek renk ağırlıklı mı). Sonuç saklanır."""
    p = _safe(rel)
    if not p:
        return {}
    with _lock:
        info = _load_info()
        d = info.get(rel)
        m = p.stat().st_mtime
        if d and d.get("v") == INFO_V and abs(d.get("m", 0) - m) < 1:
            return d
        im = Image.open(p).convert("RGB").resize((96, 54)).convert("HSV")
        sx = sy = wsum = 0.0
        n = 0
        px = im.get_flattened_data() if hasattr(im, "get_flattened_data") else im.getdata()
        for h, s, v in px:
            w = (s / 255) * (v / 255)
            a = h / 255 * 2 * math.pi
            sx += math.cos(a) * w
            sy += math.sin(a) * w
            wsum += w
            n += 1
        conc = math.hypot(sx, sy) / wsum if wsum else 0.0       # 1: tek ton, 0: her renkten
        hue = (math.degrees(math.atan2(sy, sx)) + 360) % 360
        # Tahmin: neredeyse tek ton ve yeterince renkli (soyut/aurora) ise boyanır; çok renkli fotoğraf ya da gri
        # resim boyanmaz. Tahmin her resimde doğru olamaz (mavi ağırlıklı bir gece fotoğrafı da tek tonlu
        # görünür): kullanıcı menüdeki "Bu resmi temanın rengine boya" kutusuyla değiştirebilir (boyansin_mi).
        d = {"v": INFO_V, "m": m, "hue": round(hue, 1), "conc": round(conc, 3), "tint": conc >= 0.93 and wsum / n >= 0.08}
        info[rel] = d
        try:
            _cache_dir()
            (CACHE / "info.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
        except OSError:
            pass
        return d


def _hex_hsv(color):
    import colorsys
    c = color.lstrip("#")
    r, g, b = (int(c[i:i + 2], 16) / 255 for i in (0, 2, 4))
    return colorsys.rgb_to_hsv(r, g, b)


# --------------------------------------------------------------- üretim ---
def resim(rel, color="", width=None):
    """İstenen resmin (boyanmış / küçültülmüş) JPEG dosyası. Döner: yol ya da None."""
    p = _safe(rel)
    if not p:
        return None
    color = "".join(ch for ch in (color or "").lower() if ch in "0123456789abcdef")[:6]
    color = color if len(color) == 6 else ""
    width = int(width) if width else None
    if not color and not width:
        return p
    d = bilgi(rel)
    if not d:
        return None
    tag = hashlib.sha1(f"{rel}|{d.get('m')}".encode()).hexdigest()[:12]
    out = CACHE / f"{tag}_{color or 'orj'}_{width or 'tam'}.jpg"
    if out.is_file():
        return out
    im = Image.open(p).convert("RGB")
    if width:
        im.thumbnail((width, width))
    if color:
        th, ts, _ = _hex_hsv(color)
        delta = int(round((th * 360 - d["hue"]) / 360 * 256))
        h, s, v = im.convert("HSV").split()
        h = h.point(lambda x: (x + delta) % 256)
        if ts < 0.35:             # griye yakın bir renk seçildiyse resim de solsun
            k = max(0.12, ts / 0.35)
            s = s.point(lambda x: int(x * k))
        im = Image.merge("HSV", (h, s, v)).convert("RGB")
    _cache_dir()
    tmp = out.with_suffix(".tmp")
    im.save(tmp, "JPEG", quality=90 if not width else 82)
    tmp.replace(out)
    return out
