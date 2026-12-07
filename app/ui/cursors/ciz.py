"""Her tema için fare imleçlerini (ok, el, yazı) çizer: python ciz.py
Çıktı: ui/cursors/<tema>/{ok,el,yazi}.png (32x32). Yalnızca Pillow kullanır."""
import os
from PIL import Image, ImageDraw, ImageFilter, ImageChops

S = 4                      # yumuşak kenar için 4 kat büyük çizip küçültüyoruz
N = 32
BURASI = os.path.dirname(os.path.abspath(__file__))

# tema: (dolgu üst, dolgu alt, kenar, gölge rengi, gölge opaklığı, parlaklık bandı, ışıma)
TEMALAR = {
    "aero":     ("#ffffff", "#cfe6fb", "#0b2440", "#0a2a50", 110, True,  None),
    "xp":       ("#ffffff", "#ffffff", "#000000", "#000000", 120, False, None),
    "vista":    ("#ffffff", "#dde3ea", "#111111", "#000000", 100, True,  None),
    "chrome":   ("#f4f6f8", "#9aa3ad", "#2a2f36", "#000000", 110, True,  None),
    "gloss":    ("#8fd3ff", "#1d6fd8", "#ffffff", "#062a5a", 140, True,  None),
    "darkaero": ("#2a2f38", "#05070a", "#e8f4ff", "#000000",  90, True,  "#46c8ff"),
    "glacier":  ("#ffffff", "#bfe9f4", "#0e4a63", "#0e4a63",  90, True,  "#bff4ff"),
}


def _ok(d):
    p = [(0, 0), (0, 17), (4, 13.2), (7, 20), (9.4, 19), (6.5, 12.2), (12, 12.2)]
    d.polygon([((x + 2) * S, (y + 2) * S) for x, y in p], fill=255)


def _yuvarlak(d, x0, y0, x1, y1, r):
    d.rounded_rectangle([x0 * S, y0 * S, x1 * S, y1 * S], radius=r * S, fill=255)


def _el(d):
    _yuvarlak(d, 9, 2, 13, 18, 2)          # işaret parmağı
    _yuvarlak(d, 12.6, 10, 16.2, 18, 1.8)
    _yuvarlak(d, 15.8, 11, 19.4, 18.5, 1.8)
    _yuvarlak(d, 19, 12, 22.6, 19, 1.8)
    _yuvarlak(d, 9, 14.5, 22.6, 27, 4)     # avuç
    d.line([(10.5 * S, 22 * S), (5.5 * S, 16 * S)], fill=255, width=int(3.6 * S))   # başparmak
    d.ellipse([3.8 * S, 14.3 * S, 7.4 * S, 17.9 * S], fill=255)


def _el_cizgiler(d, renk):
    for x, y in ((12.8, 13.5), (16, 14.5), (19.2, 15.5)):
        d.line([(x * S, y * S), (x * S, 18.2 * S)], fill=renk, width=S)


def _yazi(d):
    w = 1.0
    d.rectangle([(16 - w) * S, 7 * S, (16 + w) * S, 25 * S], fill=255)
    d.rectangle([12 * S, 5.5 * S, 20 * S, 7.5 * S], fill=255)
    d.rectangle([12 * S, 24.5 * S, 20 * S, 26.5 * S], fill=255)


def _dolgu(ust, alt, boy):
    a, b = Image.new("RGB", (1, 1), ust).getpixel((0, 0)), Image.new("RGB", (1, 1), alt).getpixel((0, 0))
    g = Image.new("RGB", (1, boy))
    for y in range(boy):
        t = y / max(1, boy - 1)
        g.putpixel((0, y), tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3)))
    return g.resize((boy, boy))


def ciz(sekil, tema):
    ust, alt, kenar, golge, golge_a, parlak, isima = TEMALAR[tema]
    B = N * S
    m = Image.new("L", (B, B), 0)
    sekil(ImageDraw.Draw(m))
    k = m.filter(ImageFilter.MaxFilter(2 * int(1.2 * S) + 1))     # kenar çizgisi kalınlığı ~1.2 px
    out = Image.new("RGBA", (B, B), (0, 0, 0, 0))
    if isima:
        gl = k.filter(ImageFilter.MaxFilter(2 * S + 1)).filter(ImageFilter.GaussianBlur(2 * S))
        out.paste(Image.new("RGBA", (B, B), isima), (0, 0), gl.point(lambda v: v * 170 // 255))
    gm = Image.new("L", (B, B), 0)
    gm.paste(k, (int(1.5 * S), int(1.5 * S)))
    gm = gm.filter(ImageFilter.GaussianBlur(1.2 * S)).point(lambda v: v * golge_a // 255)
    out.paste(Image.new("RGBA", (B, B), golge), (0, 0), gm)
    out.paste(Image.new("RGBA", (B, B), kenar), (0, 0), k)
    out.paste(_dolgu(ust, alt, B).convert("RGBA"), (0, 0), m)
    if parlak:                                   # üst yarıda cam parıltısı
        bant = Image.new("L", (B, B), 0)
        ImageDraw.Draw(bant).ellipse([-B * 0.4, -B * 0.55, B * 0.9, B * 0.42], fill=95)
        out.paste(Image.new("RGBA", (B, B), "#ffffff"), (0, 0), ImageChops.multiply(bant, m))
    if sekil is _el:
        _el_cizgiler(ImageDraw.Draw(out), kenar)
    return out.resize((N, N), Image.LANCZOS)


if __name__ == "__main__":
    for tema in TEMALAR:
        klasor = os.path.join(BURASI, tema)
        os.makedirs(klasor, exist_ok=True)
        for ad, sekil in (("ok", _ok), ("el", _el), ("yazi", _yazi)):
            ciz(sekil, tema).save(os.path.join(klasor, ad + ".png"))
    print("tamam:", ", ".join(TEMALAR))
