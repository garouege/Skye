# -*- coding: utf-8 -*-
"""
skye_stylebg.py - Chrome, Gloss ve Dark Aero stillerinin varsayılan arka planları, tamamen kodla çizilir.

  chrome    Y2K sıvı krom: kıvrılan metal yüzey, keskin parlamalar, dört köşeli parıltılar
  gloss     Web 2.0: ince çizgili açık zemin, jöle gibi parlak baloncuklar, altta parlak dalga
  darkaero  Dark Aero: koyu zemin, parlayan ışık şeritleri, bulanık ışık topları, ufuk parıltısı
  glacier   Frutiger Glacier: keskin yüzlü buz dağları, ışık hüzmeleri, kar parıltısı (gece: aurora)

Her resim tek ton ağırlıklıdır: Skye onu temanın rengine kendiliğinden boyar (skye_textures).
Çıktı: textures/<stil>/<gunduz|gece>/varsayilan.jpg (varsa dokunulmaz; force=True ile yeniden).
Elle çalıştırmak:  python skye_stylebg.py
"""
import math
import random
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter

import skye_aurora as au

W, H = au.W, au.H
ROOT = Path(__file__).resolve().parent / "textures"
STYLES = ("chrome", "gloss", "darkaero", "glacier")


def _hue(base, spread):
    """Soldan sağa hafif kayan ton haritası."""
    g = Image.linear_gradient("L").rotate(90, expand=True).transpose(Image.FLIP_LEFT_RIGHT).resize((W, H))
    h0 = base - spread / 2
    return g.point(lambda t: int(((h0 + spread * t / 255) % 360) / 360 * 255))


def _paint(v, sat, base_hue, spread=24):
    return Image.merge("HSV", (_hue(base_hue, spread), sat, v)).convert("RGB")


def _grain(img, k=0.025):
    noise = Image.effect_noise((W, H), 6).convert("L")
    return Image.blend(img, Image.merge("RGB", (noise, noise, noise)), k)


def _sparkles(rng, n, rmin, rmax, strength, where=None):
    """Y2K dört köşeli parıltılar (+ çevresinde hafif ışık)."""
    layer = au._blank()
    d = ImageDraw.Draw(layer)
    for _ in range(n):
        x, y = where(rng) if where else (rng.uniform(0, W), rng.uniform(0, H))
        r = rng.uniform(rmin, rmax)
        w = r * 0.16
        a = int(strength * rng.uniform(0.55, 1.0))
        d.polygon([(x, y - r), (x + w, y - w), (x + r, y), (x + w, y + w), (x, y + r), (x - w, y + w),
                   (x - r, y), (x - w, y - w)], fill=a)
    sharp = layer.filter(ImageFilter.GaussianBlur(0.8))
    return au._add(sharp, au._scale(layer.filter(ImageFilter.GaussianBlur(rmax * 0.6)), 1.6))


# ------------------------------------------------------------------ chrome ---
def _metal_field(rng, night):
    """Sıvı metal: düşük çözünürlükte dalgalı bir yüzey hesaplanır, keskin parlamalar ve koyu kıvrımlarla;
    sonra büyütülür (yumuşak, akışkan geçişler)."""
    w, h = 384, 216
    waves = [(rng.uniform(0.6, 1.6), rng.uniform(-1.2, 1.2), rng.uniform(0, 6.3), rng.uniform(0.6, 1.0))
             for _ in range(3)]
    wp = (rng.uniform(0.5, 1.0), rng.uniform(0.2, 0.7), rng.uniform(0, 6.3))
    lo, hi = (14, 205) if night else (70, 255)
    px = []
    for j in range(h):
        v = j / h
        for i in range(w):
            u = i / w
            warp = 1.7 * math.sin(2 * math.pi * (wp[0] * u + wp[1] * v) + wp[2])
            t = sum(a * math.sin(2 * math.pi * (fx * u + fy * v) + ph + warp) for fx, fy, ph, a in waves)
            s = math.sin(t * 1.5)
            val = 0.42 + 0.26 * s + 0.80 * max(0.0, s) ** 14 - 0.30 * max(0.0, -s) ** 5
            val = min(1.0, max(0.0, val + 0.12 * (1 - v) - 0.06))       # üstü biraz daha aydınlık
            px.append(int(lo + (hi - lo) * val))
    img = Image.new("L", (w, h))
    img.putdata(px)
    return img.resize((W, H), Image.BICUBIC).filter(ImageFilter.GaussianBlur(1.5))


def _chrome(rng, night):
    v = _metal_field(rng, night)
    # parıltılar en parlak yerlerin yakınında
    spark = _sparkles(rng, 16, 14, 46, 255 if night else 240)
    v = au._add(v, spark, au._sunburst(W * 0.78, H * 0.12, 260, 60 if night else 40))
    # krom: az renk; parlak yerler beyaz, orta tonlarda hafif ton (temanın rengi buradan gelir)
    sat = v.point(lambda x: int(max(0, (95 if night else 70) - max(0, x - 150) * 0.9)))
    return _paint(v, sat, 210, 30)


# ------------------------------------------------------------------- gloss ---
def _bubble(v, s, x, y, r, night):
    """Jöle baloncuk: hafif dolgu, parlak kenar, üstte beyaz yansıma, altta renkli ışık."""
    k = 3
    box = [x - r, y - r, x + r, y + r]
    fill, rim, hi = au._blank(), au._blank(), au._blank()
    ImageDraw.Draw(fill).ellipse(box, fill=255)
    ImageDraw.Draw(rim).ellipse(box, outline=255, width=max(2, int(r * 0.05)))
    ImageDraw.Draw(hi).ellipse([x - r * 0.62, y - r * 0.86, x + r * 0.62, y - r * 0.18], fill=255)
    fill = fill.filter(ImageFilter.GaussianBlur(k))
    rim = rim.filter(ImageFilter.GaussianBlur(k))
    hi = hi.filter(ImageFilter.GaussianBlur(r * 0.12))
    low = au._blank()
    ImageDraw.Draw(low).ellipse([x - r * 0.7, y + r * 0.1, x + r * 0.7, y + r * 0.9], fill=255)
    low = ImageChops.multiply(low.filter(ImageFilter.GaussianBlur(r * 0.25)), fill)
    if night:
        v = au._add(v, au._scale(fill, 0.22), au._scale(low, 0.45), au._scale(rim, 0.75), au._scale(hi, 0.55))
    else:   # açık zeminde baloncuk renkle görünür: içi biraz koyulur, kenarı ve yansıması beyaz
        v = ImageChops.subtract(v, au._scale(fill, 0.10))
        v = au._add(v, au._scale(rim, 0.20), au._scale(hi, 0.30))
    s = au._add(s, au._scale(fill, 0.35 if night else 0.42), au._scale(low, 0.35))
    s = ImageChops.subtract(s, au._scale(hi, 0.9))
    return v, s


def _gloss(rng, night):
    v = au._vgradient(48, 18, 1.0) if night else au._vgradient(246, 226, 1.0)
    # ince yatay çizgiler (2000'lerin web sayfası zemini)
    stripes = au._blank()
    sd = ImageDraw.Draw(stripes)
    for y in range(0, H, 4):
        sd.line([(0, y), (W, y)], fill=12 if night else 9)
    v = au._add(v, stripes) if night else ImageChops.subtract(v, stripes)
    s = Image.new("L", (W, H), 170 if night else 26)
    # altta parlak, kıvrımlı geniş dalga (Web 2.0 sayfa altlığı)
    wave = au._blank()
    top = au._bezier((-W * 0.05, H * 0.80), (W * 0.30, H * 0.62), (W * 0.62, H * 0.95), (W * 1.05, H * 0.72), 120)
    ImageDraw.Draw(wave).polygon(top + [(W * 1.05, H * 1.1), (-W * 0.05, H * 1.1)], fill=255)
    wave = wave.filter(ImageFilter.GaussianBlur(3))
    edge = au._blank()
    ImageDraw.Draw(edge).line(top, fill=255, width=5)
    edge = edge.filter(ImageFilter.GaussianBlur(3))
    shine = au._blank()            # dalganın üst kenarı boyunca cam yansıması
    ImageDraw.Draw(shine).line([(x, y + 22) for x, y in top], fill=255, width=26)
    shine = ImageChops.multiply(shine.filter(ImageFilter.GaussianBlur(14)), wave)
    if night:
        v = au._add(v, au._scale(wave, 0.30), au._scale(edge, 0.7), au._scale(shine, 0.35))
        s = au._add(s, au._scale(wave, 0.20))
    else:
        v = ImageChops.subtract(v, au._scale(wave, 0.16))
        v = au._add(v, au._scale(edge, 0.25), au._scale(shine, 0.25))
        s = au._add(s, au._scale(wave, 0.55))
        s = ImageChops.subtract(s, au._scale(shine, 0.5))
    for _ in range(14):
        r = rng.uniform(40, 170)
        v, s = _bubble(v, s, rng.uniform(0.05, 0.95) * W, rng.uniform(0.08, 0.70) * H, r, night)
    for _ in range(26):           # küçük su damlaları
        v, s = _bubble(v, s, rng.uniform(0, W), rng.uniform(0, H * 0.75), rng.uniform(8, 22), night)
    v = au._add(v, _sparkles(rng, 8, 10, 26, 220 if night else 120))
    return _paint(v, s, 205, 26)


# ---------------------------------------------------------------- darkaero ---
def _darkaero(rng, night):
    base = au._vgradient(10, 30, 1.3) if night else au._vgradient(78, 40, 1.0)
    glow = 1.25 if night else 1.0
    a = au._ribbon(rng, (-W * 0.05, H * 0.78), (W * 0.30, H * 0.50), (W * 0.62, H * 0.88), (W * 1.05, H * 0.42),
                   strands=30, spread=90, bright=170, glow=glow)
    b = au._ribbon(rng, (-W * 0.05, H * 0.30), (W * 0.40, H * 0.46), (W * 0.70, H * 0.18), (W * 1.05, H * 0.30),
                   strands=18, spread=50, bright=120, glow=glow * 0.8, fan=0.7)
    orbs = au._orbs(rng, 22, 20, 90, 70 if night else 55)
    small = au._orbs(rng, 50, 4, 12, 140 if night else 110)
    flare = au._sunburst(W * 0.66, H * 0.70, 140, 150)
    hz = au._horizon(int(H * 0.90), 160, thick=2)
    v = au._add(base, a, b, orbs, small, flare, hz)
    # koyu yerler dolgun renkli, parlak çizgiler beyaza açılır (neon ışık gibi)
    sat = v.point(lambda x: int(max(40, 240 - max(0, x - 175) * 2.2)))
    return _paint(v, sat, 200, 34)


# ----------------------------------------------------------------- glacier ---
def _range(rng, v, s, base_y, top, low, step, lit, shade, sat_lit, sat_shade):
    """Keskin yüzlü buz dağları: her tepenin soldan ışık alan yüzü açık, sağ yüzü gölgede."""
    pts, x, up = [], -80.0, True
    while x < W + 160:
        pts.append((x, rng.uniform(*top) if up else rng.uniform(*low)))
        x += rng.uniform(*step)
        up = not up
    vd, sd = ImageDraw.Draw(v), ImageDraw.Draw(s)
    sil = [(pts[0][0], base_y)] + pts + [(pts[-1][0], base_y)]
    vd.polygon(sil, fill=shade)                       # bütün sıra önce gölgede
    sd.polygon(sil, fill=sat_shade)
    for i in range(1, len(pts) - 1, 2):
        l, p, r = pts[i - 1], pts[i], pts[i + 1]
        # ışık alan yüz: tepeden aşağı inen bir kırık çizgiyle ayrılır (buzun keskin yüzeyi)
        foot = (p[0] + rng.uniform(-0.15, 0.25) * (r[0] - l[0]), base_y)
        mid = (p[0] + (foot[0] - p[0]) * 0.5 + rng.uniform(-18, 18), p[1] + (base_y - p[1]) * 0.5)
        a = rng.uniform(0.9, 1.0)
        vd.polygon([l, p, mid, foot, (l[0], base_y)], fill=int(lit * a))
        sd.polygon([l, p, mid, foot, (l[0], base_y)], fill=sat_lit)
        vd.line([l, p, r], fill=min(255, int(lit * 1.1)), width=2)          # kar/buz sırtı parlar


def _glacier(rng, night):
    v = au._vgradient(22, 70, 1.2) if night else au._vgradient(252, 205, 1.1)
    s = Image.new("L", (W, H), 170 if night else 40)
    base_y = H * 0.80
    # uzak sıra: açık ve soluk (havadan), yakın sıra: keskin ve belirgin
    _range(rng, v, s, base_y, (H * 0.38, H * 0.50), (H * 0.58, H * 0.66), (140, 260),
           90 if night else 236, 60 if night else 212, 150 if night else 45, 190 if night else 80)
    _range(rng, v, s, base_y, (H * 0.50, H * 0.62), (H * 0.68, H * 0.76), (110, 220),
           130 if night else 248, 70 if night else 196, 120 if night else 55, 200 if night else 120)
    # buz zemin: ufuk çizgisi, altında yansıyan açık buz
    floor = au._blank()
    ImageDraw.Draw(floor).rectangle([0, base_y, W, H], fill=255)
    v = Image.composite(au._vgradient(110, 40, 1.0) if night else au._vgradient(232, 196, 1.0), v, floor)
    s = Image.composite(Image.new("L", (W, H), 150 if night else 70), s, floor)
    v = v.filter(ImageFilter.GaussianBlur(1.2))
    rays = au._rays(rng, 16, 60 if night else 70, width=(60, 240), blur=50)
    v = au._add(v, rays, au._horizon(int(base_y), 140 if night else 120, thick=2))
    if night:   # kutup gecesi: dağların üstünde aurora
        v = au._add(v, au._ribbon(rng, (-W * 0.05, H * 0.30), (W * 0.30, H * 0.12), (W * 0.65, H * 0.42),
                                  (W * 1.05, H * 0.18), strands=30, spread=90, bright=110, glow=0.9))
    v = au._add(v, _sparkles(rng, 22, 6, 22, 255 if night else 200))
    snow = au._orbs(rng, 60, 2, 5, 200 if night else 120)
    v = au._add(v, snow)
    s = ImageChops.subtract(s, au._scale(snow, 0.8))
    return _paint(v, s, 200, 24)


DESEN = {"chrome": _chrome, "gloss": _gloss, "darkaero": _darkaero, "glacier": _glacier}


def uret(style, night, seed=None):
    rng = random.Random(seed if seed is not None else hash((style, night)) & 0xFFFF)
    return _grain(DESEN[style](rng, night))


def hepsini_uret(force=False):
    """Eksik varsayılan arka planları üret. Döner: üretilen dosya sayısı."""
    n = 0
    for i, st in enumerate(STYLES):
        for night in (False, True):
            p = ROOT / st / ("gece" if night else "gunduz") / "varsayilan.jpg"
            if p.exists() and not force:
                continue
            p.parent.mkdir(parents=True, exist_ok=True)
            uret(st, night, seed=2000 + i * 11 + night).save(p, "JPEG", quality=92)
            n += 1
    return n


if __name__ == "__main__":
    import sys
    import time
    t0 = time.time()
    print(hepsini_uret(force="--force" in sys.argv), "resim üretildi", f"{time.time() - t0:.1f} sn")
