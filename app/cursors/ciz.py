"""chrome, gloss, darkaero ve glacier temaları için Skye'ın imleç setlerini çizer: python ciz.py
aero/xp/vista setleri hazır indirilmiş setlerdir (readme.txt). Bu betik aynı yapıda dosyalar üretir:
cursors/<tema>/{normal,link,move,text}.cur ve busy.ani (32x32). Yalnızca Pillow kullanır."""
import io
import math
import os
import struct
from PIL import Image, ImageChops, ImageDraw, ImageFilter

S = 4                  # 4 kat büyük çizip küçültüyoruz: yumuşak kenarlar
N = 32
B = N * S
BURASI = os.path.dirname(os.path.abspath(__file__))
KARE = 12              # busy animasyonu kare sayısı
HIZ = 5                # kare süresi (1/60 sn)


# ------------------------------------------------------------- şekiller ---
def _bos():
    return Image.new("L", (B, B), 0)


def _P(x, y):
    return (x * S, y * S)


def ok():
    m = _bos()
    p = [(0, 0), (0, 17), (4, 13.2), (7, 20), (9.4, 19), (6.5, 12.2), (12, 12.2)]
    ImageDraw.Draw(m).polygon([_P(x + 1.5, y + 1.5) for x, y in p], fill=255)
    return m, (1, 1)


def el():
    m = _bos()
    d = ImageDraw.Draw(m)

    def yr(x0, y0, x1, y1, r):
        d.rounded_rectangle([x0 * S, y0 * S, x1 * S, y1 * S], radius=r * S, fill=255)
    yr(8, 1.5, 12, 17.5, 2)
    yr(11.6, 9.5, 15.2, 17.5, 1.8)
    yr(14.8, 10.5, 18.4, 18, 1.8)
    yr(18, 11.5, 21.6, 18.5, 1.8)
    yr(8, 14, 21.6, 26.5, 4)
    d.line([_P(9.5, 21.5), _P(4.5, 15.5)], fill=255, width=int(3.6 * S))
    d.ellipse([2.8 * S, 13.8 * S, 6.4 * S, 17.4 * S], fill=255)
    for x, y in ((11.8, 12.5), (15, 13.5), (18.2, 14.5)):       # parmak araları
        d.line([_P(x, y), _P(x, 17.6)], fill=0, width=int(.9 * S))
    return m, (10, 1)


def tasi():
    m = _bos()
    d = ImageDraw.Draw(m)
    c, k, u = 16, 1.3, 4.6
    d.rectangle([(c - k) * S, 5 * S, (c + k) * S, 27 * S], fill=255)
    d.rectangle([5 * S, (c - k) * S, 27 * S, (c + k) * S], fill=255)
    for a, b2, e in (((c, 1.5), (c - u, 6.5), (c + u, 6.5)), ((c, 30.5), (c - u, 25.5), (c + u, 25.5)),
                     ((1.5, c), (6.5, c - u), (6.5, c + u)), ((30.5, c), (25.5, c - u), (25.5, c + u))):
        d.polygon([_P(*a), _P(*b2), _P(*e)], fill=255)
    return m, (16, 16)


def yazi():
    m = _bos()
    d = ImageDraw.Draw(m)
    d.rectangle([15 * S, 7 * S, 17 * S, 25 * S], fill=255)
    d.rounded_rectangle([11.5 * S, 5 * S, 20.5 * S, 7.6 * S], radius=S, fill=255)
    d.rounded_rectangle([11.5 * S, 24.4 * S, 20.5 * S, 27 * S], radius=S, fill=255)
    return m, (16, 16)


# --------------------------------------------------------------- yardımcı ---
def _renk(h):
    return Image.new("RGB", (1, 1), h).getpixel((0, 0))


def _gecis(duraklar, aci=90):
    """Doğrusal renk geçişi (aci=90: yukarıdan aşağı, 45: çapraz). duraklar: [(0..1, '#rgb'), ...]"""
    g = Image.new("RGBA", (B, B))
    px = g.load()
    dur = [(t, _renk(c)) for t, c in duraklar]
    ca, sa = math.cos(math.radians(aci)), math.sin(math.radians(aci))
    tek = {}
    for y in range(B):
        for x in range(B):
            t = round(((x * ca + y * sa) / (B * (abs(ca) + abs(sa)))) * 255)
            if t not in tek:
                tt = t / 255
                for (t0, c0), (t1, c1) in zip(dur, dur[1:]):
                    if tt <= t1:
                        f = 0 if t1 == t0 else (tt - t0) / (t1 - t0)
                        tek[t] = tuple(int(c0[i] + (c1[i] - c0[i]) * max(0, f)) for i in range(3)) + (255,)
                        break
                else:
                    tek[t] = dur[-1][1] + (255,)
            px[x, y] = tek[t]
    return g


def _kalin(m, px):
    return m.filter(ImageFilter.MaxFilter(2 * int(px * S) + 1))


def _boya(out, renk, maske, opak=255):
    if opak != 255:
        maske = maske.point(lambda v: v * opak // 255)
    out.paste(Image.new("RGBA", (B, B), renk), (0, 0), maske)


def _golge(out, m, renk="#000000", opak=110, kay=1.5, bulan=1.2):
    g = Image.new("L", (B, B), 0)
    g.paste(m, (int(kay * S), int(kay * S)))
    _boya(out, renk, g.filter(ImageFilter.GaussianBlur(bulan * S)), opak)


def _yuvarla(m, r=1.0):
    return m.filter(ImageFilter.GaussianBlur(r * S)).point(lambda v: 255 if v > 110 else 0)


# --------------------------------------------------------------- temalar ---
def krom(m):
    """chrome: keskin, metalik bantlı dolgu, koyu ince kenar."""
    out = Image.new("RGBA", (B, B), (0, 0, 0, 0))
    k = _kalin(m, 1.1)
    _golge(out, k)
    _boya(out, "#23272d", k)
    dolgu = _gecis([(0, "#ffffff"), (.38, "#d9dee4"), (.52, "#8c949e"), (.7, "#c3c9d0"), (1, "#f2f4f6")], 60)
    out.paste(dolgu, (0, 0), m)
    ic = m.filter(ImageFilter.MinFilter(2 * S + 1))            # iç kenarda ince parlak çizgi
    _boya(out, "#ffffff", ImageChops.subtract(m, ic), 120)
    return out


def parlak(m):
    """gloss: yuvarlak hatlı, şeker gibi parlak; beyaz iç kenar ve büyük parıltı bandı."""
    m = _yuvarla(m, .45)
    out = Image.new("RGBA", (B, B), (0, 0, 0, 0))
    dis = _kalin(m, 1.7)
    _golge(out, dis, "#05224d", 120)
    _boya(out, "#0a2f6b", dis)
    _boya(out, "#ffffff", _kalin(m, 1.0))
    out.paste(_gecis([(0, "#a9e2ff"), (.5, "#3c95ee"), (1, "#0c4fb8")]), (0, 0), m)
    bant = Image.new("L", (B, B), 0)
    ImageDraw.Draw(bant).ellipse([-B * .45, -B * .6, B * .85, B * .4], fill=170)
    _boya(out, "#ffffff", ImageChops.multiply(bant, m.filter(ImageFilter.MinFilter(S + 1))))
    return out


def karanlik(m):
    """darkaero: koyu cam dolgu, açık ince kenar, çevresinde yumuşak ışıma."""
    out = Image.new("RGBA", (B, B), (0, 0, 0, 0))
    k = _kalin(m, 1.0)
    _boya(out, "#3fd0ff", _kalin(m, 2.2).filter(ImageFilter.GaussianBlur(2.2 * S)), 200)
    _boya(out, "#e9f7ff", k)
    out.paste(_gecis([(0, "#3a414d"), (.45, "#151920"), (1, "#05070a")]), (0, 0), m)
    bant = Image.new("L", (B, B), 0)
    ImageDraw.Draw(bant).ellipse([-B * .4, -B * .55, B * .8, B * .38], fill=70)
    _boya(out, "#ffffff", ImageChops.multiply(bant, m))
    return out


def buz(m):
    """glacier: buz kristali; açık dolgu üstünde çapraz yüzeyler, koyu camgöbeği kenar, buzlu hale."""
    out = Image.new("RGBA", (B, B), (0, 0, 0, 0))
    k = _kalin(m, 1.0)
    _boya(out, "#d8fbff", _kalin(m, 2.0).filter(ImageFilter.GaussianBlur(1.8 * S)), 220)
    _golge(out, k, "#0d4560", 80)
    _boya(out, "#14526d", k)
    out.paste(_gecis([(0, "#ffffff"), (1, "#b5e6f3")], 70), (0, 0), m)
    yuz = Image.new("L", (B, B), 0)                             # kristal yüzeyleri
    d = ImageDraw.Draw(yuz)
    for i in range(-2, 6):
        x = i * 7 * S
        d.polygon([(x, 0), (x + 3 * S, 0), (x + 3 * S - B, B), (x - B, B)], fill=110 if i % 2 else 0)
    _boya(out, "#7fc9df", ImageChops.multiply(yuz, m.filter(ImageFilter.MinFilter(S + 1))), 150)
    return out


# --------------------------------------------------- bekleme (busy) çarkı ---
def _cark(tema, kare):
    """Okun sağ altında dönen bekleme işareti; temaya göre farklı."""
    lay = Image.new("RGBA", (B, B), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    cx, cy, r = 23.5 * S, 23.5 * S, 6.2 * S
    don = kare / KARE * 2 * math.pi
    if tema == "chrome":                                     # dönen metal çubuklar
        for i in range(8):
            a = don + i * math.pi / 4
            v = int(40 + 215 * ((7 - i) / 7))
            d.line([(cx + math.cos(a) * r * .45, cy + math.sin(a) * r * .45),
                    (cx + math.cos(a) * r, cy + math.sin(a) * r)], fill=(v, v, v + 10, 255), width=int(2.2 * S))
        al = lay.getchannel("A")
        out = Image.new("RGBA", (B, B), (0, 0, 0, 0))
        _boya(out, "#23272d", _kalin(al, .9))
        out.alpha_composite(lay)
        return out
    if tema == "gloss":                                      # parlak boncuklardan halka
        out = Image.new("RGBA", (B, B), (0, 0, 0, 0))
        for i in range(6):
            a = don - i * math.pi / 3.4
            br = (1.9 - i * .22) * S
            x, y = cx + math.cos(a) * r * .85, cy + math.sin(a) * r * .85
            b = Image.new("L", (B, B), 0)
            ImageDraw.Draw(b).ellipse([x - br, y - br, x + br, y + br], fill=255)
            out.alpha_composite(parlak(b))
        return out
    if tema == "darkaero":                                   # dönen ışıklı yay
        b = Image.new("L", (B, B), 0)
        bas = math.degrees(don)
        ImageDraw.Draw(b).arc([cx - r, cy - r, cx + r, cy + r], bas, bas + 270, fill=255, width=int(2.4 * S))
        return karanlik(b)
    b = Image.new("L", (B, B), 0)                            # glacier: dönen kar kristali
    bd = ImageDraw.Draw(b)
    don /= 3                                                  # altıgen simetri: 1/6 tur = tam döngü
    for i in range(6):
        a = don + i * math.pi / 3
        ux, uy = cx + math.cos(a) * r, cy + math.sin(a) * r
        bd.line([(cx, cy), (ux, uy)], fill=255, width=int(1.6 * S))
        for s in (-1, 1):
            mx, my = cx + math.cos(a) * r * .6, cy + math.sin(a) * r * .6
            bd.line([(mx, my), (mx + math.cos(a + s * .8) * r * .38, my + math.sin(a + s * .8) * r * .38)],
                    fill=255, width=int(1.3 * S))
    return buz(b)


# ------------------------------------------------------- dosya yazımı ---
def _cur(im, hot):
    """32 bit BMP tabanlı .cur (Windows'un ve Skye'ın okuduğu biçim)."""
    w, h = im.size
    bgra = bytearray()
    for y in range(h - 1, -1, -1):
        for x in range(w):
            r, g, b, a = im.getpixel((x, y))
            bgra += bytes((b, g, r, a))
    satir = ((w + 31) // 32) * 4
    andm = bytearray()
    for y in range(h - 1, -1, -1):
        bits = bytearray(satir)
        for x in range(w):
            if im.getpixel((x, y))[3] == 0:
                bits[x // 8] |= 0x80 >> (x % 8)
        andm += bits
    dib = struct.pack("<IiiHHIIiiII", 40, w, h * 2, 1, 32, 0, len(bgra) + len(andm), 0, 0, 0, 0) + bgra + andm
    return struct.pack("<HHH", 0, 2, 1) + struct.pack("<BBBBHHII", w, h, 0, 0, hot[0], hot[1], len(dib), 22) + dib


def _parca(tag, body):
    return tag + struct.pack("<I", len(body)) + body + (b"\0" if len(body) & 1 else b"")


def _ani(kareler, hot):
    ikonlar = b"".join(_parca(b"icon", _cur(k, hot)) for k in kareler)
    anih = struct.pack("<9I", 36, len(kareler), len(kareler), 0, 0, 0, 0, HIZ, 1)
    govde = b"ACON" + _parca(b"anih", anih) + _parca(b"LIST", b"fram" + ikonlar)
    return b"RIFF" + struct.pack("<I", len(govde)) + govde


def _kucult(im):
    return im.resize((N, N), Image.LANCZOS)


TEMALAR = {"chrome": krom, "gloss": parlak, "darkaero": karanlik, "glacier": buz}
ADLAR = {"chrome": "Krom", "gloss": "Parlak", "darkaero": "Karanlık Aero", "glacier": "Buzul"}

if __name__ == "__main__":
    for tema, stil in TEMALAR.items():
        kl = os.path.join(BURASI, tema)
        os.makedirs(kl, exist_ok=True)
        for ad, sekil in (("normal", ok), ("link", el), ("move", tasi), ("text", yazi)):
            m, hot = sekil()
            with open(os.path.join(kl, ad + ".cur"), "wb") as f:
                f.write(_cur(_kucult(stil(m)), hot))
        m, hot = ok()
        taban = stil(m)
        kareler = []
        for i in range(KARE):
            k = taban.copy()
            k.alpha_composite(_cark(tema, i))
            kareler.append(_kucult(k))
        with open(os.path.join(kl, "busy.ani"), "wb") as f:
            f.write(_ani(kareler, hot))
        with io.open(os.path.join(kl, "readme.txt"), "w", encoding="utf-8") as f:
            f.write(f"=== Skye {ADLAR[tema]} imleç seti ===\n\nSkye için çizildi (cursors/ciz.py).\n"
                    "aero, xp ve vista setlerinin yapısını izler: normal, link, busy (hareketli), move, text.\n")
    print("tamam:", ", ".join(TEMALAR))
