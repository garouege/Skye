"""
Skye'ın masaüstü konuşma balonu ve pencere simgesi (Pillow ile), tema renkleri ve balonu yumuşak kenarlı,
yarı saydam gösteren katmanlı pencere (Windows). Skye'ın kendisi ve animasyonları ui/mascot.js + ui/mascot.css'te.
"""

import ctypes
import ctypes.wintypes as wt
import io
import math
import re
import struct
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps


FONT_DIR = r"C:\Windows\Fonts"

# ------------------------------------------------------------- yardımcılar ---
@lru_cache(maxsize=64)
def font(size, bold=False, y2k=False, family=None):
    """y2k=True: Trebuchet MS (Aero/Y2K ve XP başlıkları). family='tahoma': XP arayüz yazısı."""
    if family == "tahoma":
        first = "tahomabd.ttf" if bold else "tahoma.ttf"
    elif family == "trebuc_bi":
        first = "trebucbi.ttf"
    elif family == "italic":
        first = "segoeuii.ttf"
    elif family == "mono":
        first = "consolab.ttf" if bold else "consola.ttf"
    else:
        first = ("trebucbd.ttf" if bold else "trebuc.ttf") if y2k else ("segoeuib.ttf" if bold else "segoeui.ttf")
    for name in (first, "segoeuib.ttf" if bold else "segoeui.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(f"{FONT_DIR}\\{name}", size)
        except OSError:
            continue
    return ImageFont.load_default()


def hexrgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def vgradient(size, top, bottom, a_top=255, a_bottom=255):
    """Dikey renk + saydamlık geçişi."""
    w, h = size
    g = Image.linear_gradient("L").resize((w, h))
    rgb = ImageOps.colorize(g, top, bottom).convert("RGBA")
    alpha = Image.linear_gradient("L").resize((w, h)).point(lambda v: int(a_top + (a_bottom - a_top) * v / 255))
    rgb.putalpha(alpha)
    return rgb


def masked(layer, mask):
    """layer'ın saydamlığını mask ile çarp."""
    out = layer.copy()
    out.putalpha(ImageChops.multiply(layer.getchannel("A"), mask))
    return out


def ellipse_mask(size, box, blur=0):
    m = Image.new("L", size, 0)
    ImageDraw.Draw(m).ellipse(box, fill=255)
    return m.filter(ImageFilter.GaussianBlur(blur)) if blur else m


def tint(rgb, accent=None):
    """Skye'ın orijinal aqua renklerini tema renginin tonuna kaydır (açıklık korunur)."""
    import colorsys
    ah, al, as_ = colorsys.rgb_to_hls(*[c / 255 for c in (accent or GREEN)])
    h, l, s = colorsys.rgb_to_hls(*[c / 255 for c in rgb])
    s *= min(1.0, as_ / 0.5)  # gri gibi soluk bir tema seçilirse Skye da solar
    return tuple(int(round(c * 255)) for c in colorsys.hls_to_rgb(ah, l, s))


# ---------------------------------------------------------------- simge ---
def person_icon(size=256):
    """Pencere / görev çubuğu simgesi: Skye'ın parlak cam figürü (tema renginde, durağan).
    Canlı ve hareketli hâlini ui/mascot.js + ui/mascot.css çizer; bu sadece .ico dosyası içindir."""
    n = 512
    # ui/mascot.js ile aynı renk karışımları ve aynı yollar (160x176 çizim alanı)
    base = mix((35, 37, 44), GREEN, 0.50)
    deep = mix((13, 14, 18), GREEN, 0.34)
    lite = mix((200, 204, 212), GREEN, 0.55)
    k = n / 176
    ox = (n - 160 * k) / 2

    def pts(path, mirror=False):
        out, cur, start = [], (0, 0), (0, 0)
        tok = re.findall(r"[MCQLZ]|-?\d+(?:\.\d+)?", path)
        i, cmd = 0, None
        while i < len(tok):
            if tok[i] in "MCQLZ":
                cmd = tok[i]
                i += 1
                if cmd == "Z":
                    out.append(start)
                    continue
            nums = {"M": 2, "L": 2, "Q": 4, "C": 6}[cmd]
            v = [float(t) for t in tok[i:i + nums]]
            i += nums
            if cmd == "M":
                cur = start = (v[0], v[1])
                out.append(cur)
            elif cmd == "L":
                cur = (v[0], v[1])
                out.append(cur)
            else:
                p = [cur] + [(v[j], v[j + 1]) for j in range(0, nums, 2)]
                for s in range(1, 17):
                    t = s / 16
                    if cmd == "Q":
                        x = (1 - t) ** 2 * p[0][0] + 2 * (1 - t) * t * p[1][0] + t * t * p[2][0]
                        y = (1 - t) ** 2 * p[0][1] + 2 * (1 - t) * t * p[1][1] + t * t * p[2][1]
                    else:
                        x = sum(c * q[0] for c, q in zip(((1 - t) ** 3, 3 * (1 - t) ** 2 * t, 3 * (1 - t) * t * t, t ** 3), p))
                        y = sum(c * q[1] for c, q in zip(((1 - t) ** 3, 3 * (1 - t) ** 2 * t, 3 * (1 - t) * t * t, t ** 3), p))
                    out.append((x, y))
                cur = p[-1]
        return [(ox + ((160 - x) if mirror else x) * k, y * k) for x, y in out]

    def shape(points):
        m = Image.new("L", (n, n), 0)
        ImageDraw.Draw(m).polygon(points, fill=255)
        return m

    def outline(m):
        edge = m.filter(ImageFilter.MaxFilter(13))
        img.alpha_composite(Image.composite(Image.new("RGBA", (n, n), (5, 5, 7, 255)),
                                            Image.new("RGBA", (n, n), (0, 0, 0, 0)), edge))

    img = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    BODY = "M32 160 C30 126 46 100 66 95 Q80 101 94 95 C114 100 130 126 128 160 C128 167 124 170 117 170 L43 170 C36 170 32 167 32 160Z"
    ARM = "M54 104 C36 106 22 122 18 146 C16 160 19 169 31 170 L50 170 C56 170 58 166 57 159 Z"
    for mirror in (False, True):                      # kollar: dışı açık, içi koyu
        arm = shape(pts(ARM, mirror))
        outline(arm)
        x0, x1 = (ox + 102 * k, ox + 142 * k) if mirror else (ox + 18 * k, ox + 58 * k)
        grad = Image.new("RGBA", (n, n))
        gd = ImageDraw.Draw(grad)
        for x in range(n):
            t = min(1, max(0, (x - x0) / (x1 - x0)))
            t = 1 - t if mirror else t        # açık taraf hep dış kenar
            c = mix(lite, base, t / .28) if t < .28 else mix(base, deep, (t - .28) / .72)
            gd.line((x, 0, x, n), fill=c + (255,))
        img.alpha_composite(masked(grad, arm))
    body = shape(pts(BODY))
    head = shape([(ox + (80 + 34 * math.cos(a / 40 * math.tau)) * k, (66 + 34 * math.sin(a / 40 * math.tau)) * k)
                  for a in range(40)])
    for m, box in ((body, (ox + 34 * k, 140 * k, ox + 126 * k, 192 * k)), (head, (ox + 52 * k, 86 * k, ox + 108 * k, 116 * k))):
        outline(m)
        img.alpha_composite(masked(vgradient((n, n), base, deep), m))
        img.alpha_composite(masked(Image.new("RGBA", (n, n), lite + (255,)),
                                   ImageChops.multiply(m, ellipse_mask((n, n), tuple(map(int, box)), blur=24))))
    gloss = vgradient((n, n), (255, 255, 255), (255, 255, 255), 225, 15)
    img.alpha_composite(masked(gloss, ImageChops.multiply(head, ellipse_mask(
        (n, n), tuple(map(int, (ox + 57 * k, 34 * k, ox + 103 * k, 62 * k))), blur=4))))
    img.alpha_composite(masked(gloss, ImageChops.multiply(body, ellipse_mask(
        (n, n), tuple(map(int, (ox + 54 * k, 98 * k, ox + 106 * k, 120 * k))), blur=6))))
    return img.resize((size, size), Image.LANCZOS)


# ------------------------------------------------------------ konuşma balonu ---
def wrap(text, fnt, max_w):
    lines = []
    for para in text.split("\n"):
        words, cur = para.split(" "), ""
        for w in words:
            test = (cur + " " + w).strip()
            if fnt.getlength(test) <= max_w or not cur:
                cur = test
            else:
                lines.append(cur)
                cur = w
        lines.append(cur)
    return lines


@lru_cache(maxsize=48)
def speech_bubble(text, tail_x=None, tail="down", title=None):
    """Konuşma balonu (stile göre: Aero buzlu cam, XP sarı balon ipucu, Vista cam ipucu)."""
    k = 2
    if STYLE == "xp":
        fnt, tfnt = font(13 * k, family="tahoma"), font(12 * k, bold=True, family="tahoma")
    elif STYLE == "vista":
        fnt, tfnt = font(14 * k), font(12 * k, bold=True)
    else:
        fnt, tfnt = font(14 * k), font(12 * k, bold=True, y2k=True)
    lines = wrap(text, fnt, 270 * k)
    lh = int(fnt.size * 1.32)
    tw = max(fnt.getlength(l) for l in lines)
    th = lh * len(lines)
    if title:
        tw = max(tw, tfnt.getlength(title))
        th += int(tfnt.size * 1.5)
    pad_x, pad_y, tail_h, m = 14 * k, 10 * k, 11 * k, 8 * k
    bw, bh = int(tw + 2 * pad_x), int(th + 2 * pad_y)
    W, H = bw + 2 * m, bh + tail_h + 2 * m
    top = m + (tail_h if tail == "up" else 0)
    box = (m, top, m + bw, top + bh)
    tx = int((tail_x * k) if tail_x is not None else W / 2)
    tx = max(m + 22 * k, min(W - m - 22 * k, tx))
    if tail == "down":
        tri = [(tx - 9 * k, box[3] - 2), (tx + 9 * k, box[3] - 2), (tx + 1 * k, box[3] + tail_h)]
    else:
        tri = [(tx - 9 * k, box[1] + 2), (tx + 9 * k, box[1] + 2), (tx + 1 * k, box[1] - tail_h)]

    radius = {"xp": 7 * k, "vista": 4 * k, "chrome": 14 * k, "gloss": 12 * k, "darkaero": 6 * k, "glacier": 12 * k}.get(STYLE, 10 * k)
    shape = Image.new("L", (W, H), 0)
    sd = ImageDraw.Draw(shape)
    sd.rounded_rectangle(box, radius=radius, fill=255)
    sd.polygon(tri, fill=255)

    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    shadow = Image.new("RGBA", (W, H), ((0, 0, 0) if STYLE != "aero" else tint((10, 60, 110))) + (0,))
    shadow.putalpha(ImageChops.offset(shape, 0, 2 * k).filter(ImageFilter.GaussianBlur(4 * k)).point(lambda v: v * 90 // 255))
    img.alpha_composite(shadow)

    gloss_a, low_col, star = 0, None, False
    if STYLE == "xp":  # XP balon ipucu: düz sarı (gece: koyu gri), ince siyah çerçeve
        body = ((54, 54, 60), (40, 40, 46)) if NIGHT else ((255, 255, 225), (255, 255, 225))
        border, txt, emboss = ((140, 140, 150) if NIGHT else (0, 0, 0)), (NIGHT_INK if NIGHT else (0, 0, 0)), None
    elif STYLE == "vista":  # Vista ipucu: beyazdan griye cam (gece: siyah cam)
        body = ((46, 50, 46), (8, 10, 8)) if NIGHT else ((255, 255, 255), (228, 229, 240))
        border = (125, 132, 125) if NIGHT else (118, 118, 118)
        txt, emboss = ((236, 240, 236), (0, 0, 0, 160)) if NIGHT else ((60, 60, 60), None)
        gloss_a = 52 if NIGHT else 0
    elif STYLE == "chrome":  # sıvı krom: gümüşten koyu griye metal, güçlü parlama, parıltı
        body = ((70, 74, 82), (24, 26, 30)) if NIGHT else ((250, 251, 253), (176, 184, 196))
        border = (190, 196, 206) if NIGHT else (96, 104, 116)
        txt, emboss = ((236, 240, 246), (0, 0, 0, 170)) if NIGHT else ((28, 32, 40), (255, 255, 255, 190))
        gloss_a, star = (90 if NIGHT else 230), True
    elif STYLE == "gloss":  # Web 2.0 jöle: beyaz, altta tema renginde ışık, çok parlak üst yarı
        if NIGHT:
            body, low_col = (tint((40, 52, 72)), tint((16, 22, 34))), GREEN
            border, txt, emboss = mix(GREEN, WHITE, 0.3), NIGHT_INK, (0, 0, 0, 150)
        else:
            body, low_col = (WHITE, (238, 244, 250)), mix(WHITE, GREEN, 0.55)
            border, txt, emboss = mix(GREEN, (0, 0, 0), 0.25), INK_RGB, (255, 255, 255, 200)
        gloss_a = 110 if NIGHT else 240
    elif STYLE == "darkaero":  # koyu cam, tema renginde neon kenar
        body = ((26, 30, 38), (6, 8, 12)) if NIGHT else ((44, 50, 62), (16, 20, 28))
        border = mix(GREEN, WHITE, 0.2)
        txt, emboss = (236, 242, 250), (0, 0, 0, 170)
        gloss_a = 40
    elif STYLE == "glacier":  # buzlu cam: beyazımsı buz (gece: koyu lacivert buz), buz mavisi kenar, kar parıltısı
        if NIGHT:
            body, low_col = (tint((34, 58, 88)), tint((10, 20, 36))), mix(tint((60, 120, 170)), WHITE, 0.2)
            border, txt, emboss = mix(tint((150, 210, 240)), WHITE, 0.3), NIGHT_INK, (0, 0, 0, 150)
        else:
            body, low_col = (WHITE, tint((222, 238, 250))), tint((190, 225, 248))
            border, txt, emboss = tint((110, 160, 200)), INK_RGB, (255, 255, 255, 210)
        gloss_a, star = (60 if NIGHT else 200), True
    else:  # Aero / Y2K buzlu cam
        if NIGHT:
            body, low_col = (tint((44, 62, 98)), tint((14, 22, 40))), mix(tint((30, 50, 90)), GREEN, 0.45)
            border, txt, emboss = mix(GREEN, WHITE, 0.15), NIGHT_INK, (0, 0, 0, 150)
        else:
            body, low_col = (WHITE, mix(WHITE, GREEN, 0.20)), mix(WHITE, GREEN, 0.45)
            border, txt, emboss = mix(GREEN, (10, 40, 70), 0.30), INK_RGB, (255, 255, 255, 200)
        gloss_a, star = (70 if NIGHT else 210), True
    img.alpha_composite(masked(vgradient((W, H), body[0], body[1], 246, 250), shape))
    if low_col:  # alttan yansıyan yumuşak ışık (Aero'nun "alttan aydınlanma"sı)
        low = Image.new("RGBA", (W, H), low_col + (0,))
        low.putalpha(ImageChops.multiply(
            ellipse_mask((W, H), (box[0] + bw * 0.1, box[3] - bh * 0.45, box[2] - bw * 0.1, box[3] + bh * 0.3), blur=6 * k)
            .point(lambda v: v * 120 // 255), shape))
        img.alpha_composite(low)
    if gloss_a:  # üst yarıda cam yansıması
        gloss = Image.new("L", (W, H), 0)
        ImageDraw.Draw(gloss).rounded_rectangle((box[0] + 3 * k, box[1] + 2 * k, box[2] - 3 * k,
                                                 box[1] + min(bh * 0.46, 30 * k)), radius=max(2, radius - 2 * k), fill=255)
        img.alpha_composite(masked(vgradient((W, H), WHITE, WHITE, gloss_a, gloss_a // 7), gloss))
    edge = shape.filter(ImageFilter.FIND_EDGES).point(lambda v: 255 if v > 40 else 0).filter(ImageFilter.MaxFilter(3))
    ol = Image.new("RGBA", (W, H), border + (0,))
    ol.putalpha(edge.point(lambda v: v * 210 // 255))
    img.alpha_composite(ol)
    if star:
        _star(img, box[2] - 9 * k, box[1] + 7 * k, 5 * k)

    d = ImageDraw.Draw(img)
    y = box[1] + pad_y
    if title:
        d.text((box[0] + pad_x, y), title, font=tfnt, fill=accent_dark() if STYLE != "xp" or NIGHT else (0, 0, 0))
        y += int(tfnt.size * 1.5)
    for l in lines:
        if emboss:
            d.text((box[0] + pad_x, y + k), l, font=fnt, fill=emboss)
        d.text((box[0] + pad_x, y), l, font=fnt, fill=txt)
        y += lh
    return img.resize((W // k, H // k), Image.LANCZOS)


# ------------------------------------------------------------- tema ---
# Üç stil: "aero" (Frutiger Aero + Y2K), "xp" (Windows XP Luna), "vista" (Windows Vista).
# Her stilin gündüz ve gece hâli vardır; hepsi seçilen tema renginin tonunu alır.
GREEN = (118, 222, 74)      # vurgu rengi (set_accent ile değişir)
INK_RGB = (16, 42, 66)      # gündüz: koyu lacivert yazı
NIGHT_INK = (230, 238, 248)  # gece: açık yazı
NIGHT = False               # gece modu
STYLE = "aero"              # aero | xp | vista | chrome | gloss | darkaero | glacier
STYLES = {"aero": "Aero", "darkaero": "Dark Aero", "glacier": "Glacier", "xp": "XP", "vista": "Vista", "chrome": "Chrome", "gloss": "Gloss"}
# sözlü komutta stilin söylenişleri (uzun/özel olanlar önce: "dark aero" içinde "aero" da geçer)
STYLE_WORDS = [("darkaero", r"dark ?aero|karanlik aero"), ("chrome", r"chrome|krom|chromecore"),
               ("gloss", r"gloss|jelibon|web ?2(\.0)?"), ("glacier", r"glacier|glacial|buzul|buz"), ("vista", r"vista"), ("xp", r"xp"), ("aero", r"aero")]


def style_in(text):
    """Sadeleştirilmiş metinde geçen stil: (stil ya da None, stil sözcüğü çıkarılmış metin)."""
    for key, rx in STYLE_WORDS:
        m = re.search(r"\b(" + rx + r")\b", text)
        if m:
            return key, text[:m.start()] + " " + text[m.end():]
    return None, text

# Ayarlar'daki hazır tema renkleri
ACCENTS = {
    "Yeşil": "#76de4a", "Aqua": "#3fd0e8", "Mavi": "#4a90ff", "Mor": "#a974ff",
    "Pembe": "#ff6fb4", "Kırmızı": "#ff5252", "Turuncu": "#ff9b3d", "Altın": "#f0c43c",
}
WHITE = (255, 255, 255)


def mix(c1, c2, t):
    """İki rengi karıştır (t=0 -> c1, t=1 -> c2)."""
    return tuple(int(a + (b - a) * t) for a, b in zip(c1, c2))


def to_hex(rgb):
    return "#%02x%02x%02x" % tuple(rgb[:3])


def set_accent(hex_color):
    """Tüm arayüzün vurgu rengini değiştir."""
    global GREEN
    GREEN = hexrgb(hex_color)
    speech_bubble.cache_clear()


def set_night(on):
    """Gündüz / gece arasında geçiş."""
    global NIGHT
    NIGHT = bool(on)
    speech_bubble.cache_clear()


def set_style(style):
    """Arayüz stili: aero | xp | vista."""
    global STYLE
    STYLE = style if style in STYLES else "aero"
    speech_bubble.cache_clear()


def _lum(c):
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def accent_dark():
    """Zeminde okunabilen vurgu rengi (yazılar için): gündüz koyu, gece açık ton."""
    c = GREEN
    if NIGHT or STYLE == "darkaero":          # Dark Aero gündüz de koyu zeminli
        while _lum(c) < 165:
            c = mix(c, WHITE, 0.15)
        return c
    while _lum(c) > 105:
        c = mix(c, (0, 10, 30), 0.15)
    return c


def accent_shades():
    """Masaüstü pencereleri için vurgu rengi (yazıda okunur ton) ve zemin rengi (stile ve gündüz/gece'ye göre)."""
    if STYLE == "xp":
        bg = (30, 30, 34) if NIGHT else (236, 233, 216)
    elif STYLE == "vista":
        bg = (11, 13, 11) if NIGHT else tint((241, 245, 251))
    elif STYLE == "chrome":
        bg = (22, 24, 28) if NIGHT else (228, 232, 238)
    elif STYLE == "gloss":
        bg = tint((14, 20, 32)) if NIGHT else (246, 249, 252)
    elif STYLE == "darkaero":
        bg = (8, 10, 14) if NIGHT else (20, 24, 32)
    elif STYLE == "glacier":
        bg = tint((10, 22, 38)) if NIGHT else mix(tint((232, 244, 252)), WHITE, 0.4)
    else:
        bg = tint((11, 17, 32)) if NIGHT else mix(tint((236, 247, 255)), WHITE, 0.25)
    return {"accent": to_hex(accent_dark()), "bg": to_hex(bg)}


def _star(img, x, y, r, alpha=235):
    """Y2K dört köşeli parıltı."""
    d = ImageDraw.Draw(img)
    w = r * 0.22
    d.polygon([(x, y - r), (x + w, y - w), (x + r, y), (x + w, y + w), (x, y + r), (x - w, y + w), (x - r, y),
               (x - w, y - w)], fill=(255, 255, 255, alpha))


# ------------------------------------------- sohbet yazısında biçimlendirme ---
# Modelin yazdığı basit işaretler: **kalın** (kalın ve daha belirgin renk), `kod` (kutucuk), *eğik*,
# '- madde' (renkli nokta), '1. madde' (renkli numara), '# başlık'.
_MD_INLINE = re.compile(r"\*\*(.+?)(?:\*\*|$)|`([^`\n]+)(?:`|$)|(?<![\w*])\*(?![\s*])([^*\n]+?)\*(?![\w*])")
_MD_HEAD = re.compile(r"#{1,6}\s+(.*)")
_MD_DOT = re.compile(r"[-*•–]\s+(.*)")
_MD_NUM = re.compile(r"(\d{1,3})[.)]\s+(.*)")


def _md_runs(s, base=""):
    """Bir satırın parçaları: [(yazı, stil)]; stil '' düz, 'b' kalın, 'c' kod, 'i' eğik, 'h' başlık."""
    runs, pos = [], 0
    for m in _MD_INLINE.finditer(s):
        if m.start() > pos:
            runs.append((s[pos:m.start()], base))
        if m.group(1) is not None:
            runs.append((m.group(1).rstrip("*"), "h" if base == "h" else "b"))
        elif m.group(2) is not None:
            runs.append((m.group(2), "c"))
        else:
            runs.append((m.group(3), base or "i"))
        pos = m.end()
    if pos < len(s):
        runs.append((s[pos:], base))
    return [r for r in runs if r[0]]


def _md_lines(text):
    """Her satır: (tür, işaret, parçalar). tür: None düz, 'h' başlık, 'dot' madde, 'num' numaralı madde."""
    out = []
    for raw in re.sub(r"(\*{1,2}|`)$", "", text).split("\n"):     # yazılırken yarım kalan işaret görünmesin
        s = raw.strip()
        kind, mark = None, ""
        m = _MD_HEAD.match(s)
        if m:
            kind, s = "h", m.group(1).strip("*")
        elif _MD_DOT.match(s):
            kind, s = "dot", _MD_DOT.match(s).group(1)
        elif _MD_NUM.match(s):
            m = _MD_NUM.match(s)
            kind, mark, s = "num", m.group(1) + ".", m.group(2)
        out.append((kind, mark, _md_runs(s, "h" if kind == "h" else "")))
    return out


def plain(text):
    """Biçim işaretleri olmadan düz yazı (masaüstü balonu, kopyalama için)."""
    lines = []
    for kind, mark, runs in _md_lines(text or ""):
        body = "".join(t for t, _ in runs)
        lines.append(("• " + body) if kind == "dot" else (f"{mark} {body}" if kind == "num" else body))
    return "\n".join(lines).strip()


# ------------------------------------------------------- katmanlı pencere ---
user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)


class BLENDFUNCTION(ctypes.Structure):
    _fields_ = [("BlendOp", ctypes.c_ubyte), ("BlendFlags", ctypes.c_ubyte),
                ("SourceConstantAlpha", ctypes.c_ubyte), ("AlphaFormat", ctypes.c_ubyte)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG), ("biPlanes", wt.WORD),
                ("biBitCount", wt.WORD), ("biCompression", wt.DWORD), ("biSizeImage", wt.DWORD),
                ("biXPelsPerMeter", wt.LONG), ("biYPelsPerMeter", wt.LONG), ("biClrUsed", wt.DWORD),
                ("biClrImportant", wt.DWORD)]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wt.DWORD * 3)]


user32.GetDC.argtypes = [wt.HWND]
user32.GetDC.restype = wt.HDC
user32.ReleaseDC.argtypes = [wt.HWND, wt.HDC]
user32.GetWindowLongPtrW.argtypes = [wt.HWND, ctypes.c_int]
user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.SetWindowLongPtrW.argtypes = [wt.HWND, ctypes.c_int, ctypes.c_ssize_t]
user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.UpdateLayeredWindow.argtypes = [wt.HWND, wt.HDC, ctypes.POINTER(wt.POINT), ctypes.POINTER(wt.SIZE),
                                       wt.HDC, ctypes.POINTER(wt.POINT), wt.DWORD,
                                       ctypes.POINTER(BLENDFUNCTION), wt.DWORD]
gdi32.CreateCompatibleDC.argtypes = [wt.HDC]
gdi32.CreateCompatibleDC.restype = wt.HDC
gdi32.CreateDIBSection.argtypes = [wt.HDC, ctypes.POINTER(BITMAPINFO), wt.UINT,
                                   ctypes.POINTER(ctypes.c_void_p), wt.HANDLE, wt.DWORD]
gdi32.CreateDIBSection.restype = wt.HBITMAP
gdi32.SelectObject.argtypes = [wt.HDC, wt.HGDIOBJ]
gdi32.SelectObject.restype = wt.HGDIOBJ
gdi32.DeleteObject.argtypes = [wt.HGDIOBJ]
gdi32.DeleteDC.argtypes = [wt.HDC]

GWL_EXSTYLE, WS_EX_LAYERED, WS_EX_TOOLWINDOW = -20, 0x00080000, 0x00000080


class LayeredWindow:
    """Bir pencereyi (Tk penceresi ya da doğrudan HWND), PNG gibi yarı saydam görüntü gösteren pencereye çevirir."""

    def __init__(self, tk_window=None, hwnd=None):
        self.win = tk_window
        self.hwnd = hwnd
        if tk_window is not None:
            tk_window.update_idletasks()
        self._ensure()
        self.size = (0, 0)

    def _ensure(self):
        """Tk pencerenin çerçevesini bazen yeniden oluşturur; her seferinde katmanlı olduğundan emin ol."""
        if self.win is not None:
            self.hwnd = int(self.win.wm_frame(), 16)
        ex = user32.GetWindowLongPtrW(self.hwnd, GWL_EXSTYLE)
        if ex & WS_EX_LAYERED == 0 or ex & WS_EX_TOOLWINDOW == 0:
            user32.SetWindowLongPtrW(self.hwnd, GWL_EXSTYLE, ex | WS_EX_LAYERED | WS_EX_TOOLWINDOW)

    def show(self, img, x=None, y=None):
        """img: RGBA Pillow görüntüsü; (x, y) ekrandaki sol üst köşe (verilmezse pencere yerinde kalır)."""
        self._ensure()
        w, h = img.size
        if img.mode not in ("RGBA", "RGBa"):
            img = img.convert("RGBA")
        data = img.tobytes("raw", "BGRa")      # Windows'un istediği önceden çarpılmış alfa, tek adımda

        screen = user32.GetDC(None)
        mem = gdi32.CreateCompatibleDC(screen)
        bmi = BITMAPINFO()
        bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.bmiHeader.biWidth, bmi.bmiHeader.biHeight = w, -h
        bmi.bmiHeader.biPlanes, bmi.bmiHeader.biBitCount = 1, 32
        bits = ctypes.c_void_p()
        hbmp = gdi32.CreateDIBSection(screen, ctypes.byref(bmi), 0, ctypes.byref(bits), None, 0)
        ctypes.memmove(bits, data, len(data))
        old = gdi32.SelectObject(mem, hbmp)
        blend = BLENDFUNCTION(0, 0, 255, 1)
        dst = None if x is None else ctypes.byref(wt.POINT(int(x), int(y)))
        user32.UpdateLayeredWindow(self.hwnd, screen, dst,
                                   ctypes.byref(wt.SIZE(w, h)), mem, ctypes.byref(wt.POINT(0, 0)), 0,
                                   ctypes.byref(blend), 2)
        gdi32.SelectObject(mem, old)
        gdi32.DeleteObject(hbmp)
        gdi32.DeleteDC(mem)
        user32.ReleaseDC(None, screen)
        self.size = (w, h)

    def clear(self):
        """Görünmez yap (pencereyi gizlemek saydamlığı bozduğu için boş görüntü gösterilir)."""
        self.show(Image.new("RGBA", (1, 1), (0, 0, 0, 0)), -10, -10)

    def move(self, x, y):
        # SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE
        user32.SetWindowPos(self.hwnd, None, int(x), int(y), 0, 0, 0x0001 | 0x0004 | 0x0010)


# ------------------------------------------------------------ Skye'ın imleci ---
# Skye bir iş yaparken ekranda kendi imleci görünür. İmleçler cursors/<stil>/ klasöründeki .cur/.ani dosyalarıdır
# (aero: Round Frutiger Aero, xp: Windows XP, vista: Windows 7/Vista; chrome, gloss, darkaero, glacier:
# Skye için çizildi, cursors/ciz.py), tema rengine boyanır.
CURSOR_DIR = Path(__file__).resolve().parent / "cursors"


def _cursor_blobs(path):
    """.cur dosyası: tek kare. .ani (RIFF): içindeki 'icon' kareleri, sıra ve süreleriyle (saniye)."""
    data = path.read_bytes()
    if data[:4] != b"RIFF":
        return [data], [1.0]
    icons, rate, seq, jif = [], None, None, 6

    def walk(buf):
        nonlocal rate, seq, jif
        j = 0
        while j + 8 <= len(buf):
            tag, n = buf[j:j + 4], struct.unpack("<I", buf[j + 4:j + 8])[0]
            body = buf[j + 8:j + 8 + n]
            if tag == b"LIST":
                walk(body[4:])
            elif tag == b"icon":
                icons.append(body)
            elif tag == b"anih" and len(body) >= 36:
                jif = struct.unpack("<9I", body[:36])[7] or 6
            elif tag == b"rate":
                rate = list(struct.unpack(f"<{n // 4}I", body))
            elif tag == b"seq ":
                seq = list(struct.unpack(f"<{n // 4}I", body))
            j += 8 + n + (n & 1)
    walk(data[12:])
    order = seq or list(range(len(icons)))
    delays = [(rate[i] if rate and i < len(rate) else jif) / 60 for i in range(len(order))]
    return [icons[k] for k in order if k < len(icons)], delays


def _cursor_image(blob):
    im = Image.open(io.BytesIO(blob))
    im.load()
    hot = struct.unpack("<HH", blob[10:14]) if blob[2:4] == b"\x02\x00" else (0, 0)
    return im.convert("RGBA"), hot


def _tint_cursor(im):
    """Parlaklığı koruyarak tema rengine boya: koyular koyu kalır, açıklar rengin açık tonuna döner."""
    lum = im.convert("L")
    dark, light = mix(GREEN, (0, 0, 0), 0.82), mix(GREEN, WHITE, 0.6)
    out = ImageOps.colorize(lum, dark, light, mid=GREEN).convert("RGBA")
    out.putalpha(im.getchannel("A"))
    return out


@lru_cache(maxsize=48)
def _cursor_cache(style, kind, accent, night):
    folder = CURSOR_DIR / style
    path = next((p for p in (folder / f"{kind}.ani", folder / f"{kind}.cur") if p.exists()), None)
    if path is None:
        path = folder / "normal.cur"
    blobs, delays = _cursor_blobs(path)
    hot0 = None                       # bütün karelerde aynı uç (ilk karenin)
    frames = []
    for blob in blobs:
        im, hot = _cursor_image(blob)
        hot0 = hot if hot0 is None else hot0
        frames.append(_cursor_frame(_tint_cursor(im), hot0))
    return frames, delays


def _cursor_frame(cur, hot):
    """İmlecin yanına küçük 'Skye' etiketi: kullanıcının kendi imleciyle karışmasın."""
    f = font(11, bold=True, y2k=STYLE != "xp", family="tahoma" if STYLE == "xp" else None)
    text = "Skye"
    tw = int(f.getlength(text))
    pw, ph = tw + 14, 18
    lx, ly = hot[0] + 14, hot[1] + 20
    w, h = max(cur.width, lx + pw + 2), max(cur.height, ly + ph + 3)
    shadow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle((lx, ly + 1, lx + pw, ly + ph + 1), ph // 2, fill=(0, 0, 0, 90))
    grad = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gd = ImageDraw.Draw(grad)
    top, bottom = mix(GREEN, WHITE, 0.25), mix(GREEN, (0, 0, 0), 0.25)
    for i in range(ph + 1):
        gd.line((lx, ly + i, lx + pw, ly + i), fill=mix(top, bottom, i / ph) + (255,))
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle((lx, ly, lx + pw, ly + ph), ph // 2, fill=255)
    pill = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    pill.paste(grad, (0, 0), mask)
    base = shadow.filter(ImageFilter.GaussianBlur(1.2))
    base.alpha_composite(pill)
    d = ImageDraw.Draw(base)
    d.rounded_rectangle((lx, ly, lx + pw, ly + ph), ph // 2, outline=mix(GREEN, (0, 0, 0), 0.45) + (255,), width=1)
    ink = (255, 255, 255) if _lum(GREEN) < 170 else (10, 20, 30)
    d.text((lx + pw / 2, ly + ph / 2), text, font=f, fill=ink + (255,), anchor="mm")
    base.alpha_composite(cur, (0, 0))
    return base, hot


def cursor(kind="normal", t=0.0):
    """Skye'ın imleci: (görüntü, (hotspot x, y)). kind: normal | link | busy | move | text; t: saniye (animasyon)."""
    frames, delays = _cursor_cache(STYLE, kind, GREEN, NIGHT)
    if len(frames) == 1:
        return frames[0]
    total = sum(delays) or 1
    t %= total
    for fr, dl in zip(frames, delays):
        if t < dl:
            return fr
        t -= dl
    return frames[-1]
