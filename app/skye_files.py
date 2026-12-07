# -*- coding: utf-8 -*-
"""
skye_files.py - Bilgisayardaki sürücüleri, klasörleri ve dosyaları gezmek, okumak (sadece okur).

Hiçbir dosyayı silmez, taşımaz, değiştirmez. Genel çalışır: USB bellek, D: sürücüsü, Belgeler, İndirilenler,
herhangi bir klasör yolu, "içindeki X klasörüne gir", "şu dosyayı oku", "resimde ne var" gibi.
  drives()                     -> takılı sürücüler (USB mi, disk mi...)
  place_of(text)               -> cümledeki yer (sürücü, bilinen klasör, yol) -> Path
  summary(path)                -> klasörün içeriği ve dosya türleri (alt klasörler dahil, sınırlı)
  read_text(path)              -> dosyanın içindeki yazı (txt, kod, csv, Word, Excel, PowerPoint...)
  parse(msg, cwd)              -> isteğin ne olduğu: liste / oku / aç / bul / üst klasör ...
"""
import ctypes
import difflib
import json
import os
import re
import string
import subprocess
import time
import zipfile
from pathlib import Path

# --------------------------------------------------------------- dosya türleri ---
CATS = {
    "fotoğraf": "jpg jpeg png gif bmp webp heic heif tif tiff raw cr2 nef arw svg ico",
    "video": "mp4 mkv avi mov wmv webm flv m4v mpg mpeg 3gp ts",
    "müzik/ses": "mp3 wav flac aac ogg m4a wma opus mid",
    "yazı belgesi": "txt md rtf doc docx odt log",
    "PDF": "pdf",
    "tablo": "xls xlsx xlsm csv ods",
    "sunum": "ppt pptx odp",
    "sıkıştırılmış arşiv": "zip rar 7z tar gz bz2 xz",
    "program/kurulum": "exe msi bat cmd ps1 appx msix",
    "kısayol": "lnk url",
    "kod": "py js ts jsx tsx html htm css java c cpp h cs go rs php rb kt swift sql sh json xml yml yaml ini toml xaml",
    "disk görüntüsü": "iso vhd vhdx",
    "yazı tipi": "ttf otf woff woff2",
    "sistem/kütüphane": "dll sys tmp dat db cab",
}
EXT_CAT = {e: c for c, es in CATS.items() for e in es.split()}
TEXT_EXT = set("txt md log csv tsv ini cfg conf toml yml yaml json xml html htm css js ts jsx tsx py java c cpp h cs "
               "go rs php rb kt swift sql sh bat cmd ps1 srt vtt reg properties gitignore".split())
OFFICE_EXT = {"docx", "xlsx", "xlsm", "pptx", "odt", "ods", "odp"}
IMAGE_EXT = set("jpg jpeg png gif bmp webp tif tiff ico".split())


def category(p):
    return EXT_CAT.get(p.suffix.lower().lstrip("."), "diğer")


def human(n):
    for u in ("bayt", "KB", "MB", "GB", "TB"):
        if n < 1024 or u == "TB":
            return f"{n:.0f} {u}" if u == "bayt" else f"{n:.1f} {u}"
        n /= 1024


# ------------------------------------------------------------------ sürücüler ---
_bus = {"t": 0.0, "map": {}}


def _bus_types():
    """Sürücü harfi -> veri yolu ('USB', 'NVMe', 'SATA'...). Harici USB diskler 'sabit disk' görünse de USB'dir."""
    if time.time() - _bus["t"] < 30:
        return _bus["map"]
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "Get-Partition | Where-Object DriveLetter | ForEach-Object { [pscustomobject]@{L=[string]$_.DriveLetter;"
             "B=[string](Get-Disk -Number $_.DiskNumber).BusType} } | ConvertTo-Json -Compress"],
            capture_output=True, text=True, timeout=10, creationflags=0x08000000).stdout
        data = json.loads(out or "[]")
        data = [data] if isinstance(data, dict) else data
        _bus.update(t=time.time(), map={d["L"].upper(): d["B"] for d in data if d.get("L")})
    except Exception:
        _bus["t"] = time.time()
    return _bus["map"]


def drives():
    """[{'root': Path('E:/'), 'letter': 'E', 'kind': 'USB bellek'|'disk'|..., 'label', 'total', 'free'}]"""
    k32 = ctypes.windll.kernel32
    mask = k32.GetLogicalDrives()
    bus = _bus_types()
    out = []
    for i, letter in enumerate(string.ascii_uppercase):
        if not mask & (1 << i):
            continue
        root = f"{letter}:\\"
        dtype = k32.GetDriveTypeW(root)
        if dtype in (0, 1):
            continue
        label = ctypes.create_unicode_buffer(261)
        ok = k32.GetVolumeInformationW(root, label, 261, None, None, None, None, 0)
        if not ok and dtype in (2, 5):
            continue                                  # boş kart okuyucu / boş CD sürücüsü
        free, total = ctypes.c_ulonglong(), ctypes.c_ulonglong()
        k32.GetDiskFreeSpaceExW(root, None, ctypes.byref(total), ctypes.byref(free))
        if dtype == 2:
            kind = "USB bellek"
        elif dtype == 3 and bus.get(letter) == "USB":
            kind = "harici USB disk"
        else:
            kind = {3: "disk", 4: "ağ sürücüsü", 5: "CD/DVD", 6: "RAM disk"}.get(dtype, "sürücü")
        out.append({"root": Path(root), "letter": letter, "kind": kind, "label": label.value,
                    "total": total.value, "free": free.value})
    return out


def drive_name(d):
    lab = f" '{d['label']}'" if d["label"] else ""
    return f"{d['letter']}:{lab} ({d['kind']}, {human(d['total'])}, {human(d['free'])} boş)"


# ------------------------------------------------------------ bilinen klasörler ---
_KNOWN = {  # Windows'un bilinen klasör kimlikleri (OneDrive'a taşınmışsa da doğru yeri verir)
    "masaüstü": "{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}",
    "belgeler": "{FDD39AD0-238F-46AF-ADB4-6C85480369C7}",
    "indirilenler": "{374DE290-123F-4565-9164-39C4925E467B}",
    "resimler": "{33E28130-4E1E-4676-835A-98395C3BC3BB}",
    "müzik": "{4BD8D571-6D19-48D3-BE97-422220080E43}",
    "videolar": "{18989B1D-99B5-455B-841C-AB7C74E4DDFC}",
}
ALIASES = {
    "masaüstü": "masaüstü", "masa üstü": "masaüstü", "desktop": "masaüstü",
    "belgeler": "belgeler", "belgelerim": "belgeler", "dokümanlar": "belgeler", "documents": "belgeler",
    "indirilenler": "indirilenler", "indirmeler": "indirilenler", "downloads": "indirilenler",
    "resimler": "resimler", "resimlerim": "resimler", "fotoğraflar": "resimler", "pictures": "resimler",
    "müzik": "müzik", "müzikler": "müzik", "müziklerim": "müzik",
    "videolar": "videolar", "videolarım": "videolar",
}


def known_folder(key):
    guid = _KNOWN.get(key)
    if not guid:
        return None

    class GUID(ctypes.Structure):
        _fields_ = [("a", ctypes.c_ulong), ("b", ctypes.c_ushort), ("c", ctypes.c_ushort), ("d", ctypes.c_ubyte * 8)]
    g = GUID()
    ctypes.oledll.ole32.CLSIDFromString(guid, ctypes.byref(g))
    p = ctypes.c_wchar_p()
    try:
        ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(g), 0, None, ctypes.byref(p))
        path = Path(p.value) if p.value else None
    finally:
        ctypes.windll.ole32.CoTaskMemFree(p)
    return path if path and path.exists() else None


# ---------------------------------------------------------------- yer bulma ---
def norm(t):
    return t.replace("İ", "i").replace("I", "ı").casefold().replace("i̇", "i").replace("’", "'")


_SUF = r"(?:'?(?:y?[ıiuü]|y?[ae]|n?d[ae]|n?t[ae]|n?d[ae]ki|n?d[ae]n|n?t[ae]n|s[ıiuü]|s[ıiuü]n?[ıiuü]|s[ıiuü]n[ae]|" \
       r"s[ıiuü]nd[ae]|s[ıiuü]nd[ae]ki|n[ıiuü]n|m|ım|im|um|üm|ki))?"
USB_RE = re.compile(r"\b(usb|flash|bellek|taşınabilir|harici|taktığım|takılı|hafıza kart|sd kart)\w*")
DRIVE_RE = re.compile(r"(?:^|\s)([a-zçğıöşü])(?::\\?|\s*(?:sürücü|disk|diski|bölüm)\w*)(?=\s|$|[.,!?])")
PATH_RE = re.compile(r"[\"']?([a-zA-Z]:\\[^\"'\n]*?)[\"']?(?=\s+(?:klasör|dizin|içinde|içindeki|deki|daki|'|$)|$)")


def usb_drives():
    return [d for d in drives() if d["kind"] in ("USB bellek", "harici USB disk")]


def place_of(text):
    """Cümlede geçen yer -> (Path, açıklama) / ('usb-none', açıklama) / ('usb-many', [sürücüler]) / None."""
    raw = text.strip()
    m = PATH_RE.search(raw)
    if m and Path(m.group(1).rstrip("\\ .")).exists():
        p = Path(m.group(1).rstrip(" ."))
        return p, str(p)
    t = norm(raw)
    if USB_RE.search(t) or re.search(r"\b(sürücü|disk)\w*\b", t) and not DRIVE_RE.search(t):
        usb = usb_drives()
        if USB_RE.search(t):
            if not usb:
                return "usb-none", None
            if len(usb) > 1:
                return "usb-many", usb
            return usb[0]["root"], drive_name(usb[0])
    m = DRIVE_RE.search(t)
    if m:
        letter = m.group(1).upper().replace("Ç", "C").replace("Ş", "S").replace("İ", "I")
        for d in drives():
            if d["letter"] == letter:
                return d["root"], drive_name(d)
    for word, key in sorted(ALIASES.items(), key=lambda kv: -len(kv[0])):
        if re.search(r"\b" + re.escape(word) + _SUF + r"\b", t):
            p = known_folder(key)
            if p:
                return p, ("İ" + key[1:] if key[0] == "i" else key[0].upper() + key[1:]) + " klasörü"
    return None


def child(cwd, name):
    """Klasörde adı en çok uyan öğe ('oyunlar' ~ 'Oyunlar', 'tatil fotoğrafı' ~ 'tatil.jpg')."""
    if not cwd or not name:
        return None
    try:
        items = list(Path(cwd).iterdir())
    except OSError:
        return None
    want = norm(name).strip(" .'\"")
    for it in items:
        if norm(it.name) == want or norm(it.stem) == want:
            return it
    for it in items:
        if norm(it.name).startswith(want) and len(want) >= 3:
            return it
    names = {norm(it.stem): it for it in items}
    hit = difflib.get_close_matches(want, list(names), n=1, cutoff=0.7)
    return names[hit[0]] if hit else None


# ---------------------------------------------------------------- klasör özeti ---
def scan(path, limit=40000, seconds=6.0):
    """Klasör ve alt klasörlerinin türlere göre dökümü (çok büyükse sınırda durur)."""
    t0 = time.time()
    cats, exts, size, files, folders, cut = {}, {}, 0, 0, 0, False
    stack = [Path(path)]
    while stack:
        d = stack.pop()
        try:
            with os.scandir(d) as it:
                for e in it:
                    if files + folders >= limit or time.time() - t0 > seconds:
                        cut = True
                        break
                    try:
                        if e.is_dir(follow_symlinks=False):
                            folders += 1
                            if not e.name.startswith(("$", ".")) and e.name != "System Volume Information":
                                stack.append(Path(e.path))
                        else:
                            files += 1
                            st = e.stat(follow_symlinks=False)
                            size += st.st_size
                            c = category(Path(e.name))
                            ext = Path(e.name).suffix.lower() or "(uzantısız)"
                            cats[c] = cats.get(c, 0) + 1
                            exts[ext] = exts.get(ext, 0) + 1
                    except OSError:
                        pass
        except OSError:
            pass
        if cut:
            break
    return {"files": files, "folders": folders, "size": size, "cats": cats, "exts": exts, "cut": cut}


def summary(path, title=None):
    """Klasörün kullanıcıya gösterilecek özeti (metin)."""
    p = Path(path)
    try:
        top = sorted(p.iterdir(), key=lambda x: (not x.is_dir(), norm(x.name)))
    except PermissionError:
        return f"'{p}' klasörüne girmeye iznim yok."
    except OSError as e:
        return f"'{p}' açılamadı: {e}"
    top = [x for x in top if not x.name.startswith(("$", ".")) and x.name not in ("System Volume Information",
                                                                                     "desktop.ini", "Thumbs.db")]
    dirs = [x for x in top if x.is_dir()]
    fls = [x for x in top if not x.is_dir()]
    s = scan(p)
    lines = [f"{title or p}: {len(dirs)} klasör, {len(fls)} dosya."]
    if not top:
        return lines[0].replace(": 0 klasör, 0 dosya.", " boş.")
    if s["files"]:
        cats = sorted(s["cats"].items(), key=lambda kv: -kv[1])
        exts = sorted(s["exts"].items(), key=lambda kv: -kv[1])[:8]
        lines.append(("Alt klasörler dahil " if dirs else "") + f"{s['files']} dosya, toplam {human(s['size'])}"
                     + (" (çok büyük olduğu için bir kısmına baktım)" if s["cut"] else "") + ".")
        lines.append("Türler: " + ", ".join(f"{n} {c}" for c, n in cats) + ".")
        lines.append("Uzantılar: " + ", ".join(f"{e} ({n})" for e, n in exts) + ".")
    if dirs:
        lines.append("Klasörler: " + ", ".join(d.name for d in dirs[:15]) + (" …" if len(dirs) > 15 else ""))
    if fls:
        lines.append("Dosyalar: " + ", ".join(f.name for f in fls[:15]) + (" …" if len(fls) > 15 else ""))
    return "\n".join(lines)


def drives_summary():
    ds = drives()
    return "Takılı sürücüler:\n" + "\n".join("• " + drive_name(d) for d in ds) if ds else "Hiç sürücü bulamadım."


# ---------------------------------------------------------------- dosya okuma ---
def _decode(b):
    for enc in ("utf-8-sig", "utf-16") if b[:2] in (b"\xff\xfe", b"\xfe\xff") else ("utf-8-sig", "cp1254", "latin-1"):
        try:
            return b.decode(enc)
        except UnicodeDecodeError:
            continue
    return b.decode("utf-8", "ignore")


def _office_text(p):
    """Word/Excel/PowerPoint (ve OpenDocument) dosyalarının yazıları: içleri zip içinde XML."""
    ext = p.suffix.lower().lstrip(".")
    with zipfile.ZipFile(p) as z:
        names = z.namelist()
        if ext == "docx":
            parts = ["word/document.xml"]
        elif ext == "pptx":
            parts = sorted((n for n in names if re.match(r"ppt/slides/slide\d+\.xml$", n)),
                           key=lambda n: int(re.findall(r"\d+", n)[-1]))
        elif ext in ("xlsx", "xlsm"):
            parts = ["xl/sharedStrings.xml"] + sorted(n for n in names if n.startswith("xl/worksheets/sheet"))
        else:
            parts = ["content.xml"]
        out = []
        for n in parts:
            if n not in names:
                continue
            x = z.read(n).decode("utf-8", "ignore")
            x = re.sub(r"</(w:p|a:p|text:p|row|si)>", "\n", x)
            x = re.sub(r"<(w:tab|c )[^>]*>", "\t", x)
            if n.startswith("xl/worksheets"):
                x = re.sub(r"<f>.*?</f>", "", x)
            out.append(re.sub(r"<[^>]+>", "", x))
    import html
    return re.sub(r"\n{3,}", "\n\n", html.unescape("\n".join(out))).strip()


def read_text(p, limit=60000):
    """Dosyanın içindeki yazı ya da None (okunamayan türler). Çok büyükse baştan bir kısmı."""
    p = Path(p)
    ext = p.suffix.lower().lstrip(".")
    if ext in OFFICE_EXT:
        return _office_text(p)[:limit]
    if ext in TEXT_EXT or (not ext and p.stat().st_size < 2_000_000):
        with open(p, "rb") as f:
            b = f.read(limit * 2)
        if b"\x00" in b[:4000] and not b.startswith((b"\xff\xfe", b"\xfe\xff")):
            return None                                   # aslında ikili dosya
        return _decode(b)[:limit]
    if ext == "pdf":
        return _pdf_text(p, limit) or pdf_ocr(p)
    return None


PDF_SCRIPT = Path(__file__).with_name("skye_pdf.ps1")


def pdf_ocr(p, pages=5):
    """PDF'in ilk sayfalarını Windows'un PDF ve yazı tanıma bileşenleriyle oku (yazısı gömülü olmasa da)."""
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(PDF_SCRIPT),
                              str(p), str(pages)], capture_output=True, timeout=120, creationflags=0x08000000)
        data = json.loads(out.stdout.decode("utf-8-sig") or "{}")
    except Exception:
        return None
    texts = data.get("text") or []
    texts = [texts] if isinstance(texts, str) else texts
    body = "\n\n".join(f"[{i}. sayfa]\n{t}" for i, t in enumerate(texts, 1) if t.strip())
    if not body:
        return None
    more = data.get("pages", 0) - len(texts)
    return body + (f"\n\n(Toplam {data['pages']} sayfa; ilk {len(texts)} sayfayı okudum.)" if more > 0 else "")


def _pdf_text(p, limit):
    """Ek kütüphane olmadan PDF'deki düz yazı (sıkıştırılmış akışlar açılır; her PDF'de işe yaramaz)."""
    import zlib
    data = p.read_bytes()[:30_000_000]
    out = []
    for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", data, re.S):
        s = m.group(1)
        try:
            s = zlib.decompress(s)
        except zlib.error:
            pass
        for t in re.findall(rb"\[(.*?)\]\s*TJ|\((.*?)(?<!\\)\)\s*Tj", s, re.S):
            chunk = t[0] or t[1]
            parts = re.findall(rb"\((.*?)(?<!\\)\)", chunk) if t[0] else [chunk]
            out.append(b"".join(parts).decode("latin-1", "ignore"))
        if sum(map(len, out)) > limit:
            break
    text = re.sub(r"\\([()\\])", r"\1", " ".join(out))
    text = re.sub(r"\s+", " ", text).strip()
    return text[:limit] if len(text) > 40 else None


def info(p):
    """Dosyanın kısa künyesi: tür, boyut, tarih (ve resimse ölçüleri)."""
    p = Path(p)
    st = p.stat()
    parts = [f"{p.name}: {category(p)} ({p.suffix.lower() or 'uzantısız'}), {human(st.st_size)}, "
             f"son değişiklik {time.strftime('%d.%m.%Y %H:%M', time.localtime(st.st_mtime))}"]
    if p.suffix.lower().lstrip(".") in IMAGE_EXT:
        try:
            from PIL import Image
            with Image.open(p) as im:
                parts.append(f"{im.width}x{im.height} piksel")
        except Exception:
            pass
    return ", ".join(parts) + "."


def image_jpeg(p, side=1280):
    """Resmi modele gösterilecek JPEG'e çevir."""
    import io
    from PIL import Image
    with Image.open(p) as im:
        im = im.convert("RGB")
        im.thumbnail((side, side))
        b = io.BytesIO()
        im.save(b, "JPEG", quality=85)
        return b.getvalue()


# ---------------------------------------------------------------- istek ayrıştırma ---
LIST_RE = re.compile(r"(ne var|neler var|nel(er)? bulunuyor|içinde\w*|içeri\w*|listele|göster|türleri|türler\w*|"
                     r"kaç (dosya|klasör|tane)|gir|git|aç|bak)")
READ_RE = re.compile(r"(\boku\w*|ne yazıyor|ne yazıyo|içeriğ\w*|özetle|anlat|ne diyor|ne var içinde|neler yazıyor|"
                     r"ne anlatıyor|ne hakkında|resimde|fotoğrafta|görselde)")
OPEN_RE = re.compile(r"\b(aç|açsana|açar mısın|çalıştır|başlat|oynat)\b")
UP_RE = re.compile(r"^(geri (git|dön|çık)|üst klasör\w*( çık| git| dön)?|bir üst\w*( klasör\w*)?( çık| git)?|"
                   r"geri çık|yukarı çık)$")
# dosyaları değiştiren işler bu modülün işi değil (Masaüstünde oluşturma Skye'da ayrı)
WRITE_RE = re.compile(r"\b(oluştur|yarat|sil|taşı|kopyala|yeniden adlandır|kaydet|düzenle|değiştir)\w*")
DRIVES_RE = re.compile(r"(hangi (sürücü|disk)|sürücüler\w*|diskler\w*|takılı (ne|neler|hangi)|"
                       r"bilgisayar\w* (ne|neler) takılı)")
ITEM_RE = re.compile(r"(?:^|\s)(?:içindeki\s+|oradaki\s+|şu\s+|bu\s+)?(.+?)\s+(?:adlı\s+|isimli\s+)?"
                     r"(klasör|dosya|resim|fotoğraf|belge|video|şarkı|pdf)\w*", re.I)


def parse(msg, cwd=None):
    """İsteği çöz -> {'kind': 'drives'|'list'|'read'|'open'|'up'|'usb-none'|'usb-many', 'path': Path, ...}
    ya da None (dosya işi değil). cwd: az önce bakılan klasör ('içindeki oyunlar klasörüne gir')."""
    t = norm(msg).strip(" .!?")
    if WRITE_RE.search(t):
        return None
    if DRIVES_RE.search(t) and not re.search(r"\b(usb|flash|bellek)", t):
        return {"kind": "drives"}
    if cwd and UP_RE.match(t):
        return {"kind": "up", "path": Path(cwd).parent if Path(cwd).parent != Path(cwd) else Path(cwd)}
    place = place_of(msg)
    if place and place[0] in ("usb-none", "usb-many"):
        if LIST_RE.search(t) or READ_RE.search(t):
            return {"kind": place[0], "drives": place[1]}
        return None
    base = place[0] if place else (Path(cwd) if cwd else None)
    title = place[1] if place else None
    if base is None:
        return None
    # yerin içindeki bir öğe: "usb'deki oyunlar klasörüne gir", "belgelerdeki cv dosyasını oku", "rapor.docx'i oku"
    item = None
    m = ITEM_RE.search(t)
    cand = []
    if m:
        cand.append(m.group(1))
    q = re.search(r"[\"“']([^\"”']+)[\"”']", msg)
    if q:
        cand.insert(0, q.group(1))
    cand += re.findall(r"([\w\-. ]+\.[a-z0-9]{2,5})\b", t)            # uzantılı ad: "rapor.docx"
    for c in cand:
        words = c.split()
        # cümlenin baştaki yer kelimelerini at: "usb'deki oyunlar" -> "oyunlar"
        while words and (place_of(words[0]) or USB_RE.match(words[0]) or words[0] in ("içindeki", "oradaki", "şu",
                                                                                      "bu", "o")):
            words.pop(0)
        c = re.sub(r"'\w*$", "", " ".join(words)).strip()
        c = re.sub(r"(?<=\w)(?:'?(?:y?[ıiuü]|y?[ae]|n[ıiuü]n|n[ae]))$", "", c) if not re.search(r"\.\w+$", c) else c
        if c:
            item = child(base, c) or child(base, " ".join(words))
            if item:
                break
    if not place and not item:
        # sadece klasör bağlamı var: ancak açıkça bir dosya işi soruluyorsa
        if not re.search(r"(klasör|dosya|içindeki|oku|resim|fotoğraf|belge|türleri|ne var)", t):
            return None
    target = item or base
    if not (LIST_RE.search(t) or READ_RE.search(t) or OPEN_RE.search(t) or item):
        return None
    if target.is_dir():
        if OPEN_RE.search(t) and re.search(r"(gezgin|explorer|pencere)", t):
            return {"kind": "open", "path": target}
        return {"kind": "list", "path": target, "title": title if target == base else None}
    if OPEN_RE.search(t) and not READ_RE.search(t):
        return {"kind": "open", "path": target}
    return {"kind": "read", "path": target, "question": msg}


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    print(drives_summary())
    for k in _KNOWN:
        print(k, known_folder(k))
    for s in sys.argv[1:]:
        print(s, "->", parse(s))
