# -*- coding: utf-8 -*-
"""
skye_aurora.py - Vista havasında, tamamen kodla çizilen aurora / ışık dalgası arka planları.

Hiçbir dış resim kullanılmaz. Her desen bir "parlaklık haritası" (ışık huzmeleri, şeritler, ufuk parıltısı)
olarak çizilir, sonra yumuşak bir renk geçişiyle (soldan sağa ~50 derecelik ton farkı) boyanır.
Resimler tek renk ağırlıklı olduğu için Skye bunları temanın rengine kendiliğinden boyar (skye_textures).

Çıktı: textures/aurora/gunduz/*.jpg ve textures/aurora/gece/*.jpg
Elle çalıştırmak (yeniden üretmek):  python skye_aurora.py
"""
import math
import random
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter

OUT = Path(__file__).resolve().parent / "textures" / "aurora"
W, H = 1920, 1080
BASE_HUE = 150          # derece: yeşil-turkuaz (Skye sonra temanın rengine çevirir)
HUE_SPREAD = 50         # soldan sağa ton farkı (Vista'daki yeşilden maviye geçiş gibi)


# ------------------------------------------------------------- yardımcılar ---
def _blank():
    return Image.new("L", (W, H), 0)


def _add(*layers):
    out = layers[0]
    for l in layers[1:]:
        out = ImageChops.add(out, l)
    return out


def _screen(a, b):
    return ImageChops.screen(a, b)


def _scale(img, k):
    return img.point(lambda v: min(255, int(v * k)))


def _vgradient(top, bottom, curve=1.0):
    """Yukarıdan aşağı parlaklık geçişi."""
    col = Image.new("L", (1, H))
    for y in range(H):
        t = (y / (H - 1)) ** curve
        col.putpixel((0, y), int(top + (bottom - top) * t))
    return col.resize((W, H))


def _rays(rng, n, strength, width=(40, 220), blur=45, top_bias=True):
    """Yukarıdan inen yumuşak ışık huzmeleri (perde gibi)."""
    layer = _blank()
    d = ImageDraw.Draw(layer)
    for _ in range(n):
        x = rng.uniform(-0.1, 1.1) * W
        w = rng.uniform(*width)
        lean = rng.uniform(-0.12, 0.12) * W
        a = int(rng.uniform(0.35, 1.0) * strength)
        d.polygon([(x, 0), (x + w, 0), (x + w * 0.6 + lean, H), (x + lean, H)], fill=a)
    layer = layer.filter(ImageFilter.GaussianBlur(blur))
    if top_bias:      # huzmeler aşağıda solar
        layer = ImageChops.multiply(layer, _vgradient(255, 40, 0.8))
    return layer


def _bezier(p0, p1, p2, p3, steps=160):
    pts = []
    for i in range(steps + 1):
        t = i / steps
        u = 1 - t
        x = u ** 3 * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t ** 3 * p3[0]
        y = u ** 3 * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t ** 3 * p3[1]
        pts.append((x, y))
    return pts


def _ribbon(rng, p0, p1, p2, p3, strands=28, spread=60, bright=150, glow=1.0, fan=1.0):
    """İnce tellerden oluşan kıvrımlı şerit + çevresindeki parıltı (Vista'daki 'kurdele')."""
    lines = _blank()
    d = ImageDraw.Draw(lines)
    for i in range(strands):
        k = (i / max(1, strands - 1) - 0.5)
        off = k * spread
        j = lambda p, s=1.0: (p[0] + off * 0.3 * s + rng.uniform(-4, 4), p[1] + off * s + rng.uniform(-4, 4))
        pts = _bezier(j(p0, 0.2 * fan), j(p1, 0.7), j(p2, 1.0), j(p3, 1.6 * fan))
        a = int(bright * rng.uniform(0.35, 1.0) * (1 - abs(k) * 0.9))
        d.line(pts, fill=a, width=2)
    lines = lines.filter(ImageFilter.GaussianBlur(1.1))
    soft = lines.filter(ImageFilter.GaussianBlur(14))
    wide = lines.filter(ImageFilter.GaussianBlur(60))
    return _add(lines, _scale(soft, 1.5 * glow), _scale(wide, 2.4 * glow))


def _horizon(y, bright=200, thick=3):
    """Ufuk çizgisi ve altındaki yansıma parıltısı."""
    layer = _blank()
    d = ImageDraw.Draw(layer)
    d.rectangle([0, y - thick // 2, W, y + thick // 2], fill=bright)
    line = layer.filter(ImageFilter.GaussianBlur(1.5))
    glow = layer.filter(ImageFilter.GaussianBlur(35))
    floor = Image.new("L", (W, H), 0)
    fd = ImageDraw.Draw(floor)
    fd.rectangle([0, y, W, H], fill=int(bright * 0.22))
    floor = floor.filter(ImageFilter.GaussianBlur(25))
    return _add(line, _scale(glow, 3.0), floor)


def _orbs(rng, n, rmin, rmax, strength):
    """Yumuşak ışık topları (bokeh)."""
    layer = _blank()
    d = ImageDraw.Draw(layer)
    for _ in range(n):
        x, y = rng.uniform(0, W), rng.uniform(0, H)
        r = rng.uniform(rmin, rmax)
        d.ellipse([x - r, y - r, x + r, y + r], fill=int(strength * rng.uniform(0.3, 1.0)))
    return layer.filter(ImageFilter.GaussianBlur(rmin * 0.35 + 2))


def _sunburst(cx, cy, r, strength):
    layer = _blank()
    ImageDraw.Draw(layer).ellipse([cx - r, cy - r, cx + r, cy + r], fill=strength)
    return layer.filter(ImageFilter.GaussianBlur(r * 0.8))


# ---------------------------------------------------------------- desenler ---
def _desen_perde(rng, night):
    """Yukarıdan inen ışık perdeleri, ortada kıvrılan ince şerit, altta ufuk (2. örnek resme benzer hava)."""
    base = _vgradient(115, 185, 1.2) if not night else _vgradient(14, 60, 1.1)
    rays = _rays(rng, 22, 120 if not night else 95)
    sun = _sunburst(W * 0.28, H * 0.05, 360, 80 if not night else 70)
    rib = _ribbon(rng, (W * 0.18, H * 0.86), (W * 0.42, H * 0.70), (W * 0.52, H * 0.42), (W * 0.62, H * 0.12),
                  strands=22, spread=46, bright=120, glow=0.7)
    hz = _horizon(int(H * 0.86), 170 if not night else 140)
    return _add(base, rays, sun, rib, hz)


def _desen_dalga(rng, night):
    """Soldan yükselen geniş ışık dalgaları ve sağda dikilen bir şerit (1. örnek resme benzer hava)."""
    base = _vgradient(110, 175, 1.0) if not night else _vgradient(12, 46, 1.0)
    rays = _rays(rng, 14, 80 if not night else 60, width=(60, 260))
    w1 = _ribbon(rng, (-W * 0.05, H * 0.42), (W * 0.30, H * 0.62), (W * 0.55, H * 0.86), (W * 1.05, H * 0.92),
                 strands=46, spread=150, bright=105, glow=0.75)
    w2 = _ribbon(rng, (-W * 0.05, H * 0.80), (W * 0.35, H * 0.86), (W * 0.70, H * 0.95), (W * 1.05, H * 0.98),
                 strands=34, spread=110, bright=95, glow=0.7)
    w3 = _ribbon(rng, (W * 0.62, H * 1.02), (W * 0.80, H * 0.85), (W * 0.92, H * 0.45), (W * 0.99, H * -0.02),
                 strands=30, spread=70, bright=110, glow=0.7)
    flare = _sunburst(W * 0.58, H * 0.92, 160, 120 if not night else 150)
    return _add(base, rays, w1, w2, w3, flare)


def _desen_isik(rng, night):
    """Işık huzmeleri ve yumuşak ışık topları, sakin bir arka plan."""
    base = _vgradient(120, 180, 1.0) if not night else _vgradient(10, 40, 1.0)
    rays = _rays(rng, 26, 110 if not night else 80, width=(30, 160), blur=35)
    orbs = _orbs(rng, 26, 30, 110, 70 if not night else 85)
    small = _orbs(rng, 40, 6, 18, 90 if not night else 120)
    sweep = _ribbon(rng, (-W * 0.05, H * 0.70), (W * 0.40, H * 0.50), (W * 0.65, H * 0.80), (W * 1.05, H * 0.55),
                    strands=16, spread=40, bright=110, glow=0.8)
    return _add(base, rays, orbs, small, sweep)


def _desen_ufuk(rng, night):
    """Parlak ufuk çizgisi, yansıyan zemin ve iki çapraz şerit."""
    base = _vgradient(105, 180, 1.4) if not night else _vgradient(10, 50, 1.4)
    rays = _rays(rng, 18, 90 if not night else 70)
    hz = _horizon(int(H * 0.72), 220 if not night else 190, thick=4)
    a = _ribbon(rng, (W * 0.10, H * 0.74), (W * 0.40, H * 0.60), (W * 0.70, H * 0.30), (W * 0.95, H * 0.05),
                strands=24, spread=60, bright=120, glow=0.9)
    b = _ribbon(rng, (W * 0.30, H * 0.74), (W * 0.48, H * 0.55), (W * 0.62, H * 0.35), (W * 0.80, H * 0.10),
                strands=18, spread=40, bright=100, glow=0.7, fan=0.6)
    return _add(base, rays, hz, a, b)


DESENLER = {"perde": _desen_perde, "dalga": _desen_dalga, "isik": _desen_isik, "ufuk": _desen_ufuk}


# --------------------------------------------------------------- boyama ---
def _renklendir(v, night):
    """Parlaklık haritasını boya: ton soldan sağa kayar; parlak yerler beyaza doğru açılır (ışık gibi)."""
    h0 = BASE_HUE - HUE_SPREAD / 2
    hue = Image.linear_gradient("L").rotate(90, expand=True).transpose(Image.FLIP_LEFT_RIGHT).resize((W, H))
    hue = hue.point(lambda t: int(((h0 + HUE_SPREAD * t / 255) % 360) / 360 * 255))
    # doygunluk: koyu yerlerde dolgun, en parlak yerlerde beyaza açılır
    sat = v.point(lambda x: int(max(30, 185 - max(0, x - 170) * 1.8)) if not night
                  else int(max(60, 245 - max(0, x - 170) * 1.8)))
    return Image.merge("HSV", (hue, sat, v)).convert("RGB")


def uret(ad, night, seed=None):
    rng = random.Random(seed if seed is not None else hash((ad, night)) & 0xFFFF)
    v = DESENLER[ad](rng, night)
    img = _renklendir(v, night)
    # hafif gren: düz renk bantları (banding) görünmesin
    noise = Image.effect_noise((W, H), 6).convert("L")
    img = Image.blend(img, Image.merge("RGB", (noise, noise, noise)), 0.025)
    return img


def hepsini_uret(force=False):
    """Eksik aurora resimlerini üret (force=True: hepsini yeniden). Döner: üretilen dosya sayısı."""
    n = 0
    for i, ad in enumerate(DESENLER):
        for night in (False, True):
            p = OUT / ("gece" if night else "gunduz") / f"aurora_{ad}.jpg"
            if p.exists() and not force:
                continue
            p.parent.mkdir(parents=True, exist_ok=True)
            uret(ad, night, seed=1000 + i * 7 + night).save(p, "JPEG", quality=92)
            n += 1
    return n


if __name__ == "__main__":
    import time
    t0 = time.time()
    print(hepsini_uret(force=True), "resim üretildi", f"{time.time() - t0:.1f} sn")
