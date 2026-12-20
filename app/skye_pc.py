"""
skye_pc.py - Skye'ın bilgisayarla ilgili her şeyi: uygulama bulma/açma, fare ve klavye,
ekranı okuma (OCR ve Windows erişilebilirliği), pencere ve masaüstü ikonu düzenleme.
"""

# ============================================================================
# Uygulamalar, fare ve klavye (eski skye_actions.py)
# ============================================================================
# Skye'ın yeni becerileri:
# - klavye: yazı yazma ve tuş kombinasyonları
# - uygulama kaldırma: kurulu programları bulur, Windows'un resmi kaldırıcısını başlatır (onay sende)
# - öğretilebilir komutlar: bildiği adımları birleştirip yeni bir komuta isim verme
import ctypes
import ctypes.wintypes as wt
import json
import re
import time
import unicodedata
import winreg
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
MACRO_FILE = APP_DIR / "skye_macros.json"
user32 = ctypes.windll.user32


# ---------------------------------------------------------------- klavye ---
class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wt.WORD), ("wScan", wt.WORD), ("dwFlags", wt.DWORD), ("time", wt.DWORD),
                ("dwExtraInfo", ctypes.c_size_t)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("pad", ctypes.c_byte * 32)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wt.DWORD), ("u", _INPUTUNION)]


KEYEVENTF_KEYUP, KEYEVENTF_UNICODE = 0x0002, 0x0004
VK = {
    "ctrl": 0x11, "control": 0x11, "kontrol": 0x11, "shift": 0x10, "alt": 0x12, "win": 0x5B, "windows": 0x5B,
    "enter": 0x0D, "giriş": 0x0D, "esc": 0x1B, "escape": 0x1B, "tab": 0x09, "boşluk": 0x20, "space": 0x20,
    "sil": 0x2E, "delete": 0x2E, "del": 0x2E, "backspace": 0x08, "geri": 0x08,
    "yukarı": 0x26, "aşağı": 0x28, "sol": 0x25, "sağ": 0x27, "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27,
    "home": 0x24, "end": 0x23, "pageup": 0x21, "pagedown": 0x22, "f1": 0x70, "f2": 0x71, "f3": 0x72, "f4": 0x73,
    "f5": 0x74, "f6": 0x75, "f7": 0x76, "f8": 0x77, "f9": 0x78, "f10": 0x79, "f11": 0x7A, "f12": 0x7B,
    "printscreen": 0x2C, "sesaç": 0xAF, "seskıs": 0xAE, "sessiz": 0xAD, "oynat": 0xB3, "sonraki": 0xB0, "önceki": 0xB1,
}


def _send(inputs):
    arr = (INPUT * len(inputs))(*inputs)
    user32.SendInput(len(inputs), arr, ctypes.sizeof(INPUT))


def _key(vk=0, scan=0, flags=0):
    i = INPUT(type=1)
    i.u.ki = KEYBDINPUT(vk, scan, flags, 0, 0)
    return i


# ------------------------------------------------- Skye'ın işi yaptığı yere gitmesi ---
_act_hook = None


def set_act_hook(fn):
    """fn(x, y): birazdan ekranın bu noktasında (gerçek piksel) bir iş yapılacak; Skye oraya gider.
    fn iş parçacığından çağrılır ve Skye varana kadar (kısa bir süre) bekletebilir."""
    global _act_hook
    _act_hook = fn


def act_at(x, y):
    if _act_hook is not None:
        try:
            _act_hook(int(x), int(y))
        except Exception:
            pass


def act_at_window(hwnd):
    """İş bu pencerede yapılacak: Skye pencerenin üst-orta kısmına gitsin."""
    r = window_rect(hwnd) if hwnd else None
    if r:
        act_at((r[0] + r[2]) // 2, r[1] + (r[3] - r[1]) // 3)


class _GUITHREADINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("flags", wt.DWORD), ("hwndActive", wt.HWND), ("hwndFocus", wt.HWND),
                ("hwndCapture", wt.HWND), ("hwndMenuOwner", wt.HWND), ("hwndMoveSize", wt.HWND),
                ("hwndCaret", wt.HWND), ("rcCaret", wt.RECT)]


def typing_point():
    """Yazının gideceği yer (gerçek piksel): yazı imleci görünüyorsa orası, yoksa öndeki pencerenin ortası."""
    old = None
    try:
        old = user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        pass
    try:
        gi = _GUITHREADINFO(cbSize=ctypes.sizeof(_GUITHREADINFO))
        if user32.GetGUIThreadInfo(0, ctypes.byref(gi)) and gi.hwndCaret:
            pt = wt.POINT(gi.rcCaret.left, gi.rcCaret.bottom)
            if user32.ClientToScreen(gi.hwndCaret, ctypes.byref(pt)):
                return pt.x, pt.y
        h, r = user32.GetForegroundWindow(), wt.RECT()
        if h and user32.GetWindowRect(h, ctypes.byref(r)):
            return (r.left + r.right) // 2, (r.top + r.bottom) // 2
    except Exception:
        pass
    finally:
        if old:
            try:
                user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(old))
            except Exception:
                pass
    return None


def type_text(text):
    """Klavyeden yazıyormuş gibi yaz (Türkçe karakterler dahil).
    Tuşlar hep öndeki pencereye gider: yazmaya başlarken önde olan pencere, Skye oraya yürürken ya da yazarken
    değişirse (kullanıcı başka pencereye geçti) durur; yazının kullanıcının o an kullandığı yere gitmesin."""
    front = user32.GetAncestor(user32.GetForegroundWindow(), 2)        # GA_ROOT
    p = typing_point() if _act_hook is not None else None
    if p:
        act_at(*p)
    for ch in text:
        if user32.GetAncestor(user32.GetForegroundWindow(), 2) != front:
            raise RuntimeError("yazarken öndeki pencere değişti (başka bir pencereye geçildi), yazmayı bıraktım")
        if ch == "\n":
            _send([_key(0x0D), _key(0x0D, flags=KEYEVENTF_KEYUP)])
        else:
            code = ord(ch)
            _send([_key(0, code, KEYEVENTF_UNICODE), _key(0, code, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP)])
        # 12 ms'de Windows 11 Not Defteri harf kaçırıp tekrarlıyordu ("merhaba" -> "mmmmerhaba"); 30 ms'de
        # denemelerin hepsi doğru çıktı (ölçüldü). Skye zamanlayıcıyı 1 ms hassas yaptığı için süre gerçekten bu kadar.
        time.sleep(0.03)


def focused_text(limit=4000):
    """Klavye odağındaki yazı alanının içeriği (UI Automation: önce Value, sonra Text deseni).
    Okunamıyorsa None: bazı uygulamalar alanlarını Windows'a göstermez, o zaman doğrulama yapılamaz."""
    return focused_info(limit)[1]


def focused_info(limit=4000):
    """Klavye odağındaki öğe: (UIA kontrol türü, içindeki yazı). 50030 = belge, 50004 = yazı kutusu.
    Okunamayan kısım None."""
    if not _uia_load():
        return None, None
    comtypes.CoInitialize()
    try:
        uia = comtypes.client.CreateObject("{ff48dba4-60ef-4201-aa87-54103eef594e}", interface=U.IUIAutomation)
        el = uia.GetFocusedElement()
        if not el:
            return None, None
        try:
            ct = int(el.CurrentControlType)
        except Exception:
            ct = None
        try:
            p = el.GetCurrentPattern(10002)                      # Value
            if p:
                v = p.QueryInterface(U.IUIAutomationValuePattern).CurrentValue
                if v:
                    return ct, str(v)[:limit]
        except Exception:
            pass
        try:
            p = el.GetCurrentPattern(10014)                      # Text
            if p:
                return ct, str(p.QueryInterface(U.IUIAutomationTextPattern).DocumentRange.GetText(limit))
        except Exception:
            pass
        return ct, None
    except Exception:
        return None, None
    finally:
        try:
            comtypes.CoUninitialize()
        except Exception:
            pass


def press(combo):
    """'ctrl+s', 'alt+f4', 'win+d', 'enter' gibi tuş kombinasyonları."""
    keys = []
    for part in re.split(r"\s*\+\s*", combo.strip().lower()):
        if part in VK:
            keys.append(VK[part])
        elif len(part) == 1 and part.isalnum():
            keys.append(ord(part.upper()))
        else:
            raise ValueError(f"'{part}' tuşunu tanımıyorum")
    if not keys:
        raise ValueError("tuş yok")
    if keys == [0x12, 0x73] or (0x12 in keys and 0x73 in keys):
        pass  # alt+f4'e izin var; pencereyi sen istedin
    _send([_key(k) for k in keys])
    time.sleep(0.03)
    _send([_key(k, flags=KEYEVENTF_KEYUP) for k in reversed(keys)])


# ------------------------------------------------------- uygulama kaldırma ---
UNINSTALL_KEYS = [
    (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
    (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
    (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
]


def _n_app(t):
    t = unicodedata.normalize("NFC", t).replace("İ", "i").replace("I", "ı").lower()
    t = t.translate(str.maketrans("ıçğöşü", "icgosu"))
    return re.sub(r"[^a-z0-9 ]", " ", t).split()


def installed_apps():
    """Kurulu programlar: [{'name', 'publisher', 'uninstall'}]"""
    out, seen = [], set()
    for root, path in UNINSTALL_KEYS:
        try:
            key = winreg.OpenKey(root, path)
        except OSError:
            continue
        for i in range(winreg.QueryInfoKey(key)[0]):
            try:
                sub = winreg.OpenKey(key, winreg.EnumKey(key, i))
                def val(n):
                    try:
                        return winreg.QueryValueEx(sub, n)[0]
                    except OSError:
                        return None
                name, cmd = val("DisplayName"), val("UninstallString")
                if not name or not cmd or val("SystemComponent") == 1 or val("ParentKeyName"):
                    continue
                if re.search(r"(KB\d{6,}|Update for|Security Update|Hotfix)", name):
                    continue
                if name.lower() in seen:
                    continue
                seen.add(name.lower())
                out.append({"name": name.strip(), "publisher": val("Publisher") or "", "uninstall": cmd})
            except OSError:
                continue
    return out


def find_apps(query):
    """Sorguya uyan kurulu programlar, en iyisi önce."""
    q = _n_app(query)
    if not q:
        return []
    scored = []
    for app in installed_apps():
        words = _n_app(app["name"])
        joined = " ".join(words)
        if " ".join(q) == joined:
            s = 100
        elif all(any(w.startswith(x) for w in words) for x in q):
            s = 60 - len(words)
        elif "".join(q) in "".join(words) and len("".join(q)) >= 4:
            s = 30 - len(words)
        else:
            continue
        scored.append((s, app))
    scored.sort(key=lambda x: -x[0])
    return [a for _, a in scored]


def run_uninstaller(app):
    """Programın kendi kaldırıcısını başlat. Son onayı kaldırıcı penceresi ister."""
    cmd = app["uninstall"].strip()
    m = re.match(r"(?i)msiexec(\.exe)?\s+(.*)", cmd)
    if m:
        exe, args = "msiexec.exe", re.sub(r"(?i)/I\s*\{", "/X{", m.group(2))
    elif cmd.startswith('"'):
        exe, _, args = cmd[1:].partition('"')
        args = args.strip()
    else:
        m = re.match(r"(?i)(.+?\.exe)\s*(.*)", cmd)
        exe, args = (m.group(1), m.group(2)) if m else (cmd, "")
    r = ctypes.windll.shell32.ShellExecuteW(None, "open", exe, args or None, None, 1)
    if r <= 32:
        raise OSError(f"kaldırıcı başlatılamadı (kod {r})")


def open_apps_settings():
    ctypes.windll.shell32.ShellExecuteW(None, "open", "ms-settings:appsfeatures", None, None, 1)


def parse_uninstall(text):
    """('uninstall', ad, kesin_mi) | ('installed', ad, True) | None"""
    t = text.strip().rstrip(".!? ")
    m = re.match(r"(?i)^(?:bilgisayar(?:ım)?dan\s+)?(.+?)\s+(kaldır|sil|kaldırır mısın|kaldırabilir misin|silebilir misin)"
                 r"(?:\s+(?:bakalım|lütfen))?$", t)
    if m:
        name = m.group(1).strip(" '\"")
        typed = re.search(r"(?i)\s+(uygulamasını|programını|oyununu|uygulamayı|programı)$", name)
        if typed:
            name = name[:typed.start()]
        if "'" in name:
            name = name.split("'")[0]
        if not name or re.fullmatch(r"(?i)(bunu|şunu|onu|hepsini|tümünü|hatırlatma.*|not(u|ları|larımı|umu)?|sohbet.*|komut.*|.*geçmiş.*|pencere.*|ikon.*|simge.*)", name):
            return None
        strict = bool(typed) or m.group(2).lower().startswith("kaldır")
        return "uninstall", name, strict
    m = re.match(r"(?i)^(?:bilgisayar(?:ım)?da\s+)?(.+?)\s+(?:yüklü mü|kurulu mu)$", t)
    if m:
        return "installed", m.group(1).strip(" '\"").split("'")[0], True
    return None


# ------------------------------------------------------ öğretilen komutlar ---
def _key_name(name):
    return " ".join(_n_app(name))


class Macros:
    """Öğretilmiş komutlar: isim -> adımlar listesi."""

    def __init__(self):
        try:
            self.data = json.loads(MACRO_FILE.read_text(encoding="utf-8"))
        except Exception:
            self.data = {}

    def save(self):
        MACRO_FILE.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")

    def teach(self, name, steps):
        self.data[_key_name(name)] = {"name": name.strip(), "steps": steps, "t": time.time()}
        self.save()

    def remove(self, name):
        for k in (_key_name(name), _key_name(name + " komutu"), _key_name(re.sub(r"(?i)\s+komutu$", "", name))):
            if k in self.data:
                del self.data[k]
                self.save()
                return True
        return False

    def get(self, text):
        return self.data.get(_key_name(text))

    def items(self):
        return sorted(self.data.values(), key=lambda m: m["name"].lower())


def split_steps(text):
    parts = re.split(r"\s*(?:;|\n|->|,?\s+(?:ve\s+)?(?:daha\s+)?sonra\s+|,?\s+ardından\s+|,?\s+sonrasında\s+)\s*", text.strip())
    return [re.sub(r"(?i)\s+(yap|yapsın|yaparsın)$", "", p.strip(" ,.")) for p in parts if p.strip(" ,.")]


ACTION_RE = re.compile(
    r"(?i)^(aç\b|.+\s+aç$|.+'?[ıiuü]?\s+(başlat|kapat)$|.*\btıkla$|.*\bkaydır\b|pencereleri|ikonları|simgeleri|"
    r"masaüstünü|geri al$|sistem durumu|fareyi|ekran|son \d* ?mesaj|.*\bkaldır$)")


def is_combo(text):
    parts = re.split(r"\s*\+\s*", text.strip().lower())
    if not parts or not all(parts):
        return False
    ok = all(p in VK or (len(p) == 1 and p.isalnum()) for p in parts)
    return ok and (len(parts) > 1 or parts[0] in VK)


def is_action(step):
    return parse_step(step)[0] != "command" or bool(ACTION_RE.search(step.strip()))


def parse_macro_command(text):
    """('teach', ad, adımlar) | ('remove', ad) | ('list',) | None"""
    t = text.strip()
    m = re.match(r"(?is)^(?:komut öğren|yeni komut|komut ekle)\s*:?\s+(.+?)\s*=\s*(.+)$", t)
    if m:
        steps = split_steps(m.group(2))
        if steps:
            return ("teach", m.group(1).strip(" '\""), steps)
    m = re.match(r"(?is)^(.+?)\s+(?:dediğimde|dedigimde|dersem|deyince|diyince|yazınca|yazdığımda)\s+"
                 r"(?:(?:şunları|şunu|sırayla|bunları)\s+yap\s*:?\s*)?(.+)$", t)
    if m:
        explicit = re.search(r"(?i)(şunları|şunu|sırayla|bunları)\s+yap", t)
        body = m.group(2).strip()
        steps = split_steps(body)
        if (not explicit and re.search(r"(?i)\s(de|söyle|diye cevap ver|cevabını ver|demelisin|diyeceksin)$", body)
                and not (len(steps) >= 2 and is_action(steps[0]))):
            return None  # bu bir cevap öğretme ("X dersem Y de")
        if steps and (explicit or len(steps) >= 2 or is_action(steps[0])):
            return ("teach", m.group(1).strip(" '\""), steps)
    m = re.match(r"(?i)^(?:komutu sil|komutu unut)\s*:?\s+(.+)$", t) or \
        re.match(r"(?i)^(.+?)\s+komutunu\s+(?:sil|unut)$", t)
    if m:
        return ("remove", m.group(1).strip(" '\""))
    if re.fullmatch(r"(?i)(komutlarım|komutlarımı göster|komutları göster|hangi komutları biliyorsun|komut listesi)\s*[?!.]*", t):
        return ("list",)
    return None


def parse_step(step):
    """Skye'ın kendi içinde yaptığı adımlar: bekle / yaz / tuşa bas / söyle. İki nokta şart değil."""
    s = step.strip().rstrip(".!")
    m = re.match(r"(?i)^(?:bekle\s*:?\s*(\d+(?:[.,]\d+)?)?\s*(?:sn|saniye|s)?|(\d+(?:[.,]\d+)?)\s*(?:sn|saniye)\s*bekle)$", s)
    if m:
        return "wait", float((m.group(1) or m.group(2) or "1").replace(",", "."))
    m = re.match(r"(?is)^(?:yaz|yazı yaz|klavyeyle yaz)\s*:?\s+(.+)$", s) or \
        re.match(r"(?is)^[\"“'](.+)[\"”']\s+(?:yaz|diye yaz)$", s) or re.match(r"(?is)^(.+?)\s+diye yaz$", s)
    if m:
        return "type", m.group(1).strip()
    m = re.match(r"(?i)^(?:tuşa bas|tuşlara bas|tuş|bas|kısayol)\s*:?\s+(.+)$", s)
    if m and is_combo(m.group(1)):
        return "press", m.group(1)
    m = re.match(r"(?i)^(.+?)(?:'?\s*(?:y?[ae]|n[ae]))?\s+(?:tuşuna\s+|tuşlarına\s+|kısayoluna\s+)?bas$", s)
    if m:
        combo = re.sub(r"(?i)'.*$", "", m.group(1)).strip()
        if is_combo(combo):
            return "press", combo
    m = re.match(r"(?is)^söyle\s*:?\s+(.+)$", s) or re.match(r"(?is)^de\s*:\s*(.+)$", s) or \
        re.match(r"(?is)^(.+?)\s+diye söyle$", s)
    if m:
        return "say", m.group(1).strip()
    return "command", s


# ============================================================================
# Ekran: pencereler, ekran görüntüsü, OCR (eski skye_screen.py)
# ============================================================================
# Skye'ın gözleri ve elleri: ekranı görme (Windows'un kendi OCR'ı ile yazı okuma, etkin pencere)
# ve fareyi kullanma (yumuşak hareket, tıklama, kaydırma).
#
# Gizlilik: ekran sadece istendiğinde okunur, görüntüler diske yazılmaz (yalnızca "ekran görüntüsü al"
# dendiğinde Resimler\Skye klasörüne kaydedilir) ve hiçbir yere gönderilmez.
import ctypes
import ctypes.wintypes as wt
import json
import math
import os
import re
import subprocess
import tempfile
import time
import unicodedata
from datetime import datetime
from pathlib import Path

from PIL import ImageGrab

APP_DIR = Path(__file__).resolve().parent
OCR_SCRIPT = APP_DIR / "skye_ocr.ps1"

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32
user32.SetThreadDpiAwarenessContext.argtypes = [ctypes.c_void_p]
user32.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
user32.WindowFromPoint.argtypes = [wt.POINT]
user32.WindowFromPoint.restype = wt.HWND
user32.GetAncestor.argtypes = [wt.HWND, ctypes.c_uint]
user32.GetAncestor.restype = wt.HWND

MOUSEEVENTF = {"left": (0x0002, 0x0004), "right": (0x0008, 0x0010), "middle": (0x0020, 0x0040)}
MOUSEEVENTF_WHEEL = 0x0800


class Physical:
    """Bu blok içinde koordinatlar gerçek ekran pikselidir (ölçeklemeden bağımsız)."""

    def __enter__(self):
        self.old = user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
        return self

    def __exit__(self, *a):
        if self.old:
            user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(self.old))


def scale():
    """Ekran ölçeği (100% = 1.0). Skye'ın kendi penceresi mantıksal koordinatla çalışır."""
    try:
        return user32.GetDpiForSystem() / 96
    except Exception:
        return 1.0


def to_logical(x, y):
    s = scale()
    return x / s, y / s


def to_physical(x, y):
    s = scale()
    return int(x * s), int(y * s)


# ------------------------------------------------------------------- görme ---
SHELL_CLASSES = {"Shell_TrayWnd", "Shell_SecondaryTrayWnd", "Progman", "WorkerW", "XamlExplorerHostIslandWindow",
                 "XamlExplorerHostIslandWindow_WASDK", "Windows.UI.Core.CoreWindow", "MultitaskingViewFrame",
                 "ForegroundStaging", "TopLevelWindowForOverflowXamlIsland", "NotifyIconOverflowWindow",
                 "TaskListThumbnailWnd", "ThumbnailDeviceHelperWnd", "RzMonitorForegroundWindowClass"}


def window_pid(hwnd):
    pid = wt.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def is_app_window(hwnd):
    """Kullanıcının gerçekten kullandığı bir uygulama penceresi mi? (görev çubuğu, masaüstü,
    gizli yardımcı pencereler, simge durumundakiler hariç)"""
    if not hwnd or not user32.IsWindow(hwnd) or not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
        return False
    if user32.GetWindowTextLengthW(hwnd) == 0:
        return False
    cls = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, cls, 256)
    if cls.value in SHELL_CLASSES:
        return False
    ex = user32.GetWindowLongW(hwnd, -20)
    if ex & 0x80 or ex & 0x08000000:            # WS_EX_TOOLWINDOW / WS_EX_NOACTIVATE
        return False
    cloaked = ctypes.c_int(0)
    try:
        ctypes.windll.dwmapi.DwmGetWindowAttribute(wt.HWND(hwnd), 14, ctypes.byref(cloaked), 4)
    except Exception:
        pass
    if cloaked.value:                            # başka masaüstünde / gizlenmiş
        return False
    return window_rect(hwnd) is not None


_parent_cache = {}


def _parent_pid(pid):
    """Sürecin ana süreci (önbellekli). Bulunamazsa None."""
    if pid in _parent_cache:
        return _parent_cache[pid]
    ppid = None

    class PE(ctypes.Structure):
        _fields_ = [("dwSize", wt.DWORD), ("cntUsage", wt.DWORD), ("th32ProcessID", wt.DWORD),
                    ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wt.DWORD), ("cntThreads", wt.DWORD),
                    ("th32ParentProcessID", wt.DWORD), ("pcPriClassBase", ctypes.c_long), ("dwFlags", wt.DWORD),
                    ("szExeFile", ctypes.c_wchar * 260)]
    kernel32.CreateToolhelp32Snapshot.restype = ctypes.c_ssize_t
    snap = kernel32.CreateToolhelp32Snapshot(0x2, 0)
    if snap and snap != -1:
        snap = wt.HANDLE(snap)
        e = PE()
        e.dwSize = ctypes.sizeof(PE)
        ok = kernel32.Process32FirstW(snap, ctypes.byref(e))
        while ok:
            if e.th32ProcessID == pid:
                ppid = e.th32ParentProcessID
                break
            ok = kernel32.Process32NextW(snap, ctypes.byref(e))
        kernel32.CloseHandle(snap)
    if len(_parent_cache) > 500:
        _parent_cache.clear()
    _parent_cache[pid] = ppid
    return ppid


def is_skipped(hwnd, skip_pid):
    """Pencere Skye'ın kendisine mi ait: skip_pid ya da onun başlattığı bir süreç (ör. HTML sohbet penceresi)."""
    if not skip_pid:
        return False
    pid = window_pid(hwnd)
    return pid == skip_pid or _parent_pid(pid) == skip_pid


def top_app_window(skip_pid=None):
    """Ekranda en üstte görünen gerçek uygulama penceresi (Skye'ınkiler hariç)."""
    found = []

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def cb(h, _):
        if not is_skipped(h, skip_pid) and is_app_window(h):
            found.append(h)
            return False
        return True

    user32.EnumWindows(cb, 0)
    return found[0] if found else None


def window_info(hwnd):
    """(başlık, program adı) — verilen pencere için."""
    n = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    exe = ""
    hp = kernel32.OpenProcess(0x1000, False, window_pid(hwnd))
    if hp:
        size = wt.DWORD(520)
        pbuf = ctypes.create_unicode_buffer(520)
        if kernel32.QueryFullProcessImageNameW(hp, 0, pbuf, ctypes.byref(size)):
            exe = Path(pbuf.value).stem
        kernel32.CloseHandle(hp)
    return buf.value, exe


# ------------------------------------------------------ uygulama kapatma ---
_browser_cache = {"t": 0, "items": set()}


def browsers():
    """Bilgisayarda kurulu tarayıcıların program adları (kayıt defterindeki StartMenuInternet listesinden):
    {'chrome', 'msedge', ...}. Hiçbir tarayıcının adı elle yazılmaz."""
    if time.time() - _browser_cache["t"] < 600:
        return _browser_cache["items"]
    import winreg
    out = set()
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        for path in (r"SOFTWARE\Clients\StartMenuInternet", r"SOFTWARE\WOW6432Node\Clients\StartMenuInternet"):
            try:
                root = winreg.OpenKey(hive, path)
            except OSError:
                continue
            for i in range(winreg.QueryInfoKey(root)[0]):
                try:
                    cmd = winreg.QueryValue(root, winreg.EnumKey(root, i) + r"\shell\open\command")
                except OSError:
                    continue
                m = re.search(r'([^"\\]+)\.exe', cmd or "", re.I)
                if m:
                    out.add(m.group(1).lower())
    _browser_cache.update(t=time.time(), items=out)
    return out


# Windows'un kendi araçları: Türkçe adı programın adına benzemiyor (üçüncü parti uygulama yok)
CLOSE_ALIASES = {
    "görev yöneticisi": "taskmgr", "gorev yoneticisi": "taskmgr", "task manager": "taskmgr",
    "not defteri": "notepad", "hesap makinesi": "calculatorapp", "dosya gezgini": "explorer", "paint": "mspaint",
}
_BROWSER_WORD = re.compile(r"^(tarayıcı|tarayici|browser)\w*$")


def _flat(s):
    return re.sub(r"[\W_]+", "", (s or "").lower())


def app_windows(skip_pid=None):
    """Görünen uygulama pencereleri: [(hwnd, başlık, program)]."""
    out = []

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def cb(h, _):
        if not is_skipped(h, skip_pid) and (is_app_window(h) or (
                user32.IsWindowVisible(h) and user32.IsIconic(h)
                and user32.GetWindowTextLengthW(h))):
            title, exe = window_info(h)
            out.append((h, title, exe.lower()))
        return True

    user32.EnumWindows(cb, 0)
    return out


def _ctrl_w():
    for vk, up in ((0x11, 0), (0x57, 0), (0x57, 2), (0x11, 2)):
        user32.keybd_event(vk, 0, up, 0)
        time.sleep(0.03)


def close_app(name, skip_pid=None, also=()):
    """'chrome', 'görev yöneticisi', 'google' gibi bir şeyi kapatır.
    Uygulamaysa pencerelerine kapan der (kaydedilmemiş iş varsa uygulama kendisi sorar);
    tarayıcıda açık bir siteyse sadece o sekmeyi kapatır (Ctrl+W).
    also: aynı şeyin bilinen başka adları (kurulu programın görünen adı ve exe adı; 'lol' -> 'League of Legends').
    Döndürür: (tür, kapatılan pencere başlıkları) ya da (None, [])."""
    n = name.strip(" '\"").lower().replace("İ", "i")
    n = re.sub(r"'.*$", "", n)
    n = re.sub(r"(yı|yi|yu|yü|nı|ni|nu|nü|ı|i|u|ü)$", "", n) if n not in CLOSE_ALIASES else n
    wins = app_windows(skip_pid)
    if _BROWSER_WORD.match(n.replace(" ", "")):        # "tarayıcıyı kapat": kurulu tarayıcılardan açık olan
        hits = [w for w in wins if w[2] in browsers()]
        for h, _, _ in hits:
            user32.PostMessageW(h, 0x0010, 0, 0)
        return ("app", [t for _, t, _ in hits]) if hits else (None, [])
    want = CLOSE_ALIASES.get(n) or CLOSE_ALIASES.get(name.strip().lower()) or n.replace(" ", "")
    wants = {want} | {_flat(a) for a in also if len(_flat(a)) >= 3}
    labels = [a.lower() for a in also if len(a) >= 4]
    hits = [w for w in wins if any(w[2] == x or (len(x) >= 4 and x in _flat(w[2])) for x in wants)
            or (w[2] not in browsers() and any(w[1].lower().endswith(lb) or w[1].lower() == lb for lb in labels))]
    if hits:
        for h, _, _ in hits:
            user32.PostMessageW(h, 0x0010, 0, 0)      # WM_CLOSE
        return "app", [t for _, t, _ in hits]
    # tarayıcıda açık bir site: o sekmeyi kapat
    tabs = [w for w in wins if w[2] in browsers() and n in w[1].lower()]
    if tabs:
        done = []
        for h, t, _ in tabs:
            if user32.IsIconic(h):
                user32.ShowWindow(h, 9)
            user32.SetForegroundWindow(h)
            time.sleep(0.25)
            if user32.GetForegroundWindow() == h:      # sadece gerçekten öne geldiyse tuşa bas
                _ctrl_w()
                done.append(t)
        return "tab", done
    # başlığında geçen başka bir pencere
    other = [w for w in wins if len(n) >= 3 and n in w[1].lower()]
    for h, _, _ in other:
        user32.PostMessageW(h, 0x0010, 0, 0)
    return ("app", [t for _, t, _ in other]) if other else (None, [])


def window_rect(hwnd):
    """Pencerenin ekrandaki dikdörtgeni (gerçek piksel), görünmüyorsa None."""
    if not hwnd or not user32.IsWindow(hwnd) or user32.IsIconic(hwnd):
        return None
    with Physical():
        r = wt.RECT()
        try:
            ctypes.windll.dwmapi.DwmGetWindowAttribute(wt.HWND(hwnd), 9, ctypes.byref(r), ctypes.sizeof(r))
        except Exception:
            user32.GetWindowRect(wt.HWND(hwnd), ctypes.byref(r))
    if r.right - r.left < 50 or r.bottom - r.top < 50:
        return None
    return r.left, r.top, r.right, r.bottom


def grab():
    """Tüm ekranların görüntüsü ve sol üst köşesinin gerçek koordinatı."""
    with Physical():
        left, top = user32.GetSystemMetrics(76), user32.GetSystemMetrics(77)  # SM_XVIRTUALSCREEN / Y
        img = ImageGrab.grab(all_screens=True)
    return img, (left, top)


def _thumb(hwnd):
    """Pencerenin küçük gri görüntüsü (değişti mi diye karşılaştırmak için)."""
    rect = window_rect(hwnd)
    if not rect:
        return None
    img, (ox, oy) = grab()
    part = img.crop((rect[0] - ox, rect[1] - oy, rect[2] - ox, rect[3] - oy))
    return part.convert("L").resize((96, 60)).tobytes()


def settle(hwnd, longest, shortest=0.3, step=0.2):
    """Bir tıklama/yazmadan sonra pencere yerine oturana kadar bekle: görüntüsü art arda iki kez
    değişmeyince döner (en az `shortest`, en çok `longest` saniye). Sabit beklemenin yerine geçer:
    hızlı tepki veren pencerede boşuna beklenmez, yavaş olanda eskisi kadar beklenir."""
    end = time.time() + longest
    time.sleep(min(shortest, longest))
    last = None
    try:
        last, same = _thumb(hwnd), 0
        while last is not None and time.time() < end:
            time.sleep(step)
            cur = _thumb(hwnd)
            if cur is None:
                return
            diff = sum(abs(a - b) for a, b in zip(cur, last)) / len(cur)
            same = same + 1 if diff < 0.6 else 0     # imleç yanıp sönmesi gibi küçük kıpırtılar sayılmaz
            if same >= 2:
                return
            last = cur
    except Exception:
        pass
    rest = end - time.time()
    if rest > 0 and last is None:
        time.sleep(rest)       # pencere okunamadı: eskisi gibi tam bekle


def ocr(img, origin=(0, 0), exclude=()):
    """Görüntüdeki yazılar: [{'text': satır, 'words': [(x, y, w, h, kelime), ...]}] (ekran koordinatıyla).
    exclude: yok sayılacak dikdörtgenler (Skye'ın kendi pencereleri)."""
    fd, path = tempfile.mkstemp(suffix=".png", prefix="skye_")
    os.close(fd)
    try:
        img.convert("RGB").save(path)
        out = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(OCR_SCRIPT), path],
            capture_output=True, timeout=40, creationflags=0x08000000)  # CREATE_NO_WINDOW
    finally:
        try:
            os.remove(path)  # görüntü hemen silinir
        except OSError:
            pass
    if out.returncode != 0:
        raise RuntimeError(out.stderr.decode("utf-8", "replace").strip().splitlines()[0]
                           if out.stderr else "yazı tanıma çalışmadı")
    raw = json.loads(out.stdout.decode("utf-8-sig") or "[]")
    ox, oy = origin
    lines = []
    for line in raw if isinstance(raw, list) else [raw]:
        words = line.get("words") or []
        if words and not isinstance(words[0], list):  # tek kelimelik satır
            words = [words]
        ws = []
        for x, y, w, h, t in words:
            X, Y = x + ox, y + oy
            cx, cy = X + w / 2, Y + h / 2
            if any(a <= cx <= c and b <= cy <= d for a, b, c, d in exclude):
                continue
            ws.append((X, Y, w, h, t))
        if ws:
            lines.append({"text": " ".join(w[4] for w in ws), "words": ws})
    return lines


def _n(t):
    t = unicodedata.normalize("NFC", t).replace("İ", "i").replace("I", "ı").lower()
    t = t.translate(str.maketrans("ıİçğöşü", "iicgosu"))
    return re.sub(r"[^\w ]", "", t).strip()


def find_text(query, lines):
    """Ekranda aranan yazının merkezi: (x, y, bulunan yazı) ya da None. Yazım farkını tolere eder."""
    q = _n(query).split()
    if not q:
        return None
    best = None
    for line in lines:
        words = line["words"]
        nw = [_n(w[4]) for w in words]
        for i in range(len(words) - len(q) + 1):
            seg = nw[i:i + len(q)]
            if seg == q:
                score = 3
            elif all(s.startswith(a) for s, a in zip(seg, q)) and len(seg[-1]) <= len(q[-1]) + 3:
                score = 2
            elif " ".join(q) in " ".join(seg) and len(" ".join(q)) >= 3:
                score = 1
            else:
                continue
            ws = words[i:i + len(q)]
            x0, y0 = ws[0][0], min(w[1] for w in ws)
            x1, y1 = ws[-1][0] + ws[-1][2], max(w[1] + w[3] for w in ws)
            cand = (score, -y0, ((x0 + x1) / 2, (y0 + y1) / 2, " ".join(w[4] for w in ws)))
            if best is None or cand[:2] > best[:2]:
                best = cand
    return best[2] if best else None


def summary(lines, limit=900):
    """Okunan yazıların derli toplu özeti (yukarıdan aşağıya)."""
    keep = [l["text"].strip() for l in sorted(lines, key=lambda l: (l["words"][0][1] // 12, l["words"][0][0]))
            if len(l["text"].strip()) > 2]
    out, total = [], 0
    for t in keep:
        if total + len(t) > limit:
            out.append("…")
            break
        out.append(t)
        total += len(t) + 1
    return "\n".join(out)


def save_screenshot():
    img, _ = grab()
    folder = Path(os.path.expanduser("~")) / "Pictures" / "Skye"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"Ekran {datetime.now():%Y-%m-%d %H.%M.%S}.png"
    img.save(path)
    return path


# -------------------------------------------------------------------- fare ---
def cursor():
    with Physical():
        p = wt.POINT()
        user32.GetCursorPos(ctypes.byref(p))
        return p.x, p.y


def set_cursor(x, y):
    with Physical():
        user32.SetCursorPos(int(x), int(y))


class Interrupted(Exception):
    """Kullanıcı fareyi geri aldı."""


STOP_AT = 0.0      # sohbetteki "durdur" düğmesine basıldığı an: o andan önce başlamış fare hareketleri kesilir


def glide(x, y, duration=0.45):
    """Fareyi yumuşakça (x, y)'ye götür. Kullanıcı fareyi oynatırsa ya da durdurursa Interrupted fırlatır."""
    t0 = time.time()
    sx, sy = cursor()
    dist = math.hypot(x - sx, y - sy)
    steps = max(8, int(min(duration, 0.15 + dist / 2500) * 120))
    last = (sx, sy)
    for i in range(1, steps + 1):
        now = cursor()
        if math.hypot(now[0] - last[0], now[1] - last[1]) > 12 or STOP_AT >= t0:
            raise Interrupted()
        k = i / steps
        e = k * k * (3 - 2 * k)  # yumuşak hızlanıp yavaşlama
        nx, ny = round(sx + (x - sx) * e), round(sy + (y - sy) * e)
        set_cursor(nx, ny)
        last = (nx, ny)
        time.sleep(1 / 120)


def click(button="left", double=False):
    down, up = MOUSEEVENTF[button]
    for _ in range(2 if double else 1):
        user32.mouse_event(down, 0, 0, 0, 0)
        time.sleep(0.03)
        user32.mouse_event(up, 0, 0, 0, 0)
        time.sleep(0.06)


def scroll(notches):
    """Pozitif: yukarı, negatif: aşağı."""
    for _ in range(abs(notches)):
        user32.mouse_event(MOUSEEVENTF_WHEEL, 0, 0, 120 if notches > 0 else -120, 0)
        time.sleep(0.04)


def window_pid_at(x, y):
    with Physical():
        h = user32.WindowFromPoint(wt.POINT(int(x), int(y)))
    pid = wt.DWORD()
    user32.GetWindowThreadProcessId(h, ctypes.byref(pid))
    return pid.value


def screen_rect():
    """Birincil ekran (gerçek piksel)."""
    with Physical():
        return 0, 0, user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)


# ------------------------------------------------------------ komut çözme ---
SUFFIX = r"(?:'?(?:y?[ae]|n[ae]|y?[ıiuü]|n[ıiuü]))?"
TARGET_WORDS = r"(?:\s+(?:yazısın|yazan yer|düğmesin|butonun|tuşun|simgesin|ikonun|linkin|bağlantısın|sekmesin|menüsün)[ae]?)?"


def parse(text):
    """Ekran/fare komutu ise (eylem, değer) döndürür."""
    raw = text.strip().rstrip(".!? ")
    t = raw.lower().replace("İ", "i")
    # sohbetteki son mesajlar: "son mesajı oku", "sohbette en son kim ne yazmış", "son 3 mesaj"
    if (re.search(r"son (\d+ |birkaç |kaç )?mesaj", t) or re.search(r"(sohbet|chat|kanal|grup).*(son|en son).*(yaz|ne dedi|ne demiş)", t)
            or re.search(r"(en )?son (kim|ne) (ne )?(yaz|de)", t)):
        m = re.search(r"son (\d+)", t)
        n = int(m.group(1)) if m else (3 if "birkaç" in t else 1)
        return "last_msgs", max(1, min(n, 10))
    if re.fullmatch(r"(bir kere |şimdi |)(tıkla|bas)", t):
        return "click_here", "left"
    if re.fullmatch(r"(iki kere tıkla|çift tıkla)", t):
        return "click_here", "double"
    if re.fullmatch(r"sağ tıkla", t):
        return "click_here", "right"
    # yazıya tıklama: "Kaydet'e tıkla", "Dosya menüsüne çift tıkla", "ayarlar yazısına sağ tıkla"
    m = re.match(r"^(?:ekrandaki\s+)?(.+?)" + TARGET_WORDS + r"\s+(çift tıkla|sağ tıkla|tıkla|bas)(?:\s*(?:sana|lütfen))?$",
                 raw, re.IGNORECASE)
    if m and not re.fullmatch(r"(bir|bi|şuraya|buraya|oraya|fareye|bir kere|iki kere)", m.group(1).lower()):
        target = m.group(1).strip(" '\"")
        target = re.sub(r"\s+(yazısın|yazan yer|düğmesin|butonun|tuşun|simgesin|ikonun|linkin|bağlantısın|sekmesin|menüsün)[ae]?$",
                        "", target, flags=re.IGNORECASE)
        kind = {"çift tıkla": "double", "sağ tıkla": "right"}.get(m.group(2).lower(), "left")
        return "click_text", (target, kind)
    m = re.fullmatch(r"(?:biraz |)(aşağı|yukarı)(?: doğru)? kaydır(?:\s*(\d+)\s*(?:kere|kez|defa))?", t)
    if m:
        n = int(m.group(2) or 5)
        return "scroll", (n if m.group(1) == "yukarı" else -n)
    if re.search(r"fare(yi|m[iı]) (ortala|ortaya)", t):
        return "move", "center"
    m = re.search(r"fare(yi|m[iı]) (sol|sağ) (üst|alt)", t)
    if m:
        return "move", f"{m.group(2)}-{m.group(3)}"
    if re.search(r"fare(yi|m[iı]) (bana|yanına|sana) (getir|gel|al)", t):
        return "move", "skye"
    if re.search(r"ekran görüntüsü (al|çek|kaydet)", t):
        return "screenshot", ""
    m = re.match(r"^ekran(?:ım)?da\s+(.+?)\s+(var mı|yazıyor mu|görünüyor mu|nerede)$", t)
    if m:
        return "find", m.group(1).strip(" '\"")
    m = re.match(r"^(.+?)\s+(nerede|ekranda mı)$", t)
    if m and re.search(r"(yazı|düğme|buton)", m.group(1)):
        return "find", re.sub(r"\s+(yazısı|düğmesi|butonu)$", "", m.group(1))
    if re.search(r"(ekran(ım)?(a|ı)? (bak|oku|incele|göz at)|ekran(ım)?da ne (var|yazıyor|görüyorsun)|"
                 r"ne görüyorsun|ekranımı gör)", t):
        return "look", ""
    if re.search(r"(hangi (pencere|uygulama|program)(de|da|deyim|dayım)|ne yapıyorum|şu an ne açık)", t):
        return "where", ""
    return None


def strip_suffix(word):
    """'Kaydet'e' -> 'Kaydet', 'Dosyaya' -> ['Dosyaya', 'Dosya'] gibi aday listesi."""
    w = word.strip(" '\"")
    out = [w]
    if "'" in w:
        out.insert(0, w.split("'")[0])
    for suf in ("yazısına", "düğmesine", "butonuna", "ya", "ye", "na", "ne", "a", "e", "yı", "yi", "yu", "yü",
                "ı", "i", "u", "ü"):
        if w.lower().endswith(suf) and len(w) - len(suf) >= 2:
            out.append(w[: -len(suf)])
    seen, res = set(), []
    for x in out:
        if x and x.lower() not in seen:
            seen.add(x.lower())
            res.append(x)
    return res


# ------------------------------------------------------ pencereye yorumlar ---
# Uygulama adına göre değil, pencere başlığındaki genel işaretlere göre (dosya uzantısı, genel kelimeler).
# Ne yapıldığını asıl ekran izleyici (model) anlar; bunlar sadece kısa, tahmini yorumlar.
APP_COMMENTS = [
    (r"\b(video|izle|watch|bölüm|episode|film|movie)\b", ["Ne izliyoruz? Ben de bakabilir miyim?",
                                                           "Güzel bir şey mi bu?"]),
    (r"\b(müzik|music|şarkı|song|playlist|çalma listesi)\b", ["Ne dinliyorsun?",
                                                               "Bu şarkıya ritim tutuyorum!"]),
    (r"\.(py|js|ts|cpp|c|cs|java|go|rs|html|css|json)\b", ["Kod yazıyorsun! Kolay gelsin, hata çıkmasın.",
                                                            "Bir mola vermeyi unutma, kod kaçmaz."]),
    (r"\.(docx?|odt|txt|md|rtf)\b|\b(belge|document)\b", ["Bir şeyler yazıyorsun, yardım lazım olursa buradayım."]),
    (r"\.(xlsx?|ods|csv)\b|\b(tablo|spreadsheet)\b", ["Tablolar, sayılar… Hesap lazımsa bana sorabilirsin."]),
]


def comment_for(title, exe):
    s = f"{title} {exe}".lower()
    for pat, lines in APP_COMMENTS:
        if re.search(pat, s):
            return lines
    return None


# ------------------------------------------------------- sohbet mesajları ---
TIME_RE = re.compile(r"(\b\d{1,2}[:.]\d{2}\b|bugün|dün|today|yesterday|\d{1,2}[./]\d{1,2}[./]\d{2,4})", re.IGNORECASE)
INPUT_RE = re.compile(r"(mesaj gönder|bir mesaj yaz|mesaj yaz|message @|message #|send a message|type a message|"
                      r"mesajınızı yazın|bir mesaj yazın|yanıtla|reply to)", re.IGNORECASE)


def _rows(lines):
    """OCR satırlarını yukarıdan aşağıya (x, y, x1, y1, yazı) olarak sırala."""
    rows = []
    for l in lines:
        ws = l["words"]
        x0 = min(w[0] for w in ws)
        y0 = min(w[1] for w in ws)
        x1 = max(w[0] + w[2] for w in ws)
        y1 = max(w[1] + w[3] for w in ws)
        rows.append((x0, y0, x1, y1, l["text"].strip()))
    rows.sort(key=lambda r: (r[1], r[0]))
    return rows


def _is_header(text):
    """'Ege  Bugün 21:04' / 'Ali — 21:04' gibi: kısa isim + zaman."""
    m = TIME_RE.search(text)
    if not m:
        return None
    name = text[:m.start()].strip(" —-–·•|,")
    name = re.sub(r"\b(bugün|dün|today|yesterday|at|saat)\b", "", name, flags=re.IGNORECASE).strip(" —-–·•|,")
    if 1 <= len(name) <= 32 and len(name.split()) <= 4 and len(text) <= 60:
        return name
    return None


def last_messages(lines, n=1, window=None):
    """Görünen sohbetin en alttaki n mesajı: [(yazan ya da None, mesaj), ...] (eskiden yeniye)."""
    rows = _rows(lines)
    if not rows:
        return []
    # mesaj yazma kutusu ve altını at
    bottom = None
    for r in reversed(rows):
        if INPUT_RE.search(r[4]):
            bottom = r[1]
            break
    if bottom is not None:
        rows = [r for r in rows if r[1] < bottom - 2]
    heads = [(i, _is_header(r[4])) for i, r in enumerate(rows)]
    heads = [(i, name) for i, name in heads if name]
    if heads:
        # mesaj sütunu: başlıkların sol kenarı (kenar çubukları ve üye listesi dışarıda kalsın)
        xs = sorted(rows[i][0] for i, _ in heads)
        colx = xs[len(xs) // 2]
        width = (window[2] - window[0]) if window else max(r[2] for r in rows) - colx
        heads = [(i, name) for i, name in heads if abs(rows[i][0] - colx) < 40]
        msgs = []
        for k, (i, name) in enumerate(heads):
            end = heads[k + 1][0] if k + 1 < len(heads) else len(rows)
            body = [r for r in rows[i + 1:end]
                    if colx - 40 <= r[0] <= colx + width * 0.5 and not _is_header(r[4])]
            text = " ".join(r[4] for r in body).strip()
            if text:
                msgs.append((name, text))
        if msgs:
            # Discord gibi: aynı kişinin art arda mesajları tek başlık altında; son satırları ayrı say
            return msgs[-n:]
    # başlık yoksa (WhatsApp vb.): sonu saatle biten balonlar
    msgs = []
    for r in rows:
        m = re.search(r"\s*\b\d{1,2}[:.]\d{2}\s*[✓√v/]*$", r[4])
        if m and len(r[4][:m.start()].strip()) > 1:
            msgs.append((None, r[4][:m.start()].strip()))
    if msgs:
        return msgs[-n:]
    return [(None, r[4]) for r in rows[-n:]]


# ============================================================================
# Pencere içini okuma ve öğelere tıklama: UI Automation (eski skye_uia.py)
# ============================================================================
# Pencerenin içindeki yazıları Windows erişilebilirlik (UI Automation) ile okur.
# Ekran görüntüsünden okumaktan (OCR) çok daha kesindir: isimler, mesajlar, sesli kanaldakiler
# uygulamanın kendisinden harfi harfine gelir. Discord, Chrome, Edge, VS Code gibi uygulamalarda çalışır.
# Hiçbir yere bir şey göndermez.
import ctypes
import ctypes.wintypes as wt
import time

# comtypes (~7 MB) Skye açılırken değil, pencere içi ilk kez okunacağı zaman yüklenir
import importlib.util
import threading
UIA_OK = importlib.util.find_spec("comtypes") is not None
comtypes = U = _IID_IACC = None
_uia_lock = threading.Lock()


def _uia_load():
    """UI Automation'ı ilk kullanımda yükle. Olmazsa False (o zaman OCR'a düşülür)."""
    global comtypes, U, _IID_IACC, UIA_OK
    if U is not None:
        return True
    if not UIA_OK:
        return False
    with _uia_lock:
        if U is not None:
            return True
        try:
            import comtypes as _ct
            import comtypes.client
            _ct.client.GetModule("UIAutomationCore.dll")
            from comtypes.gen import UIAutomationClient as _U
            _IID_IACC = _ct.GUID("{618736E0-3C3D-11CF-810C-00AA00389B71}")
            comtypes, U = _ct, _U
            return True
        except Exception:
            UIA_OK = False
            return False

user32 = ctypes.windll.user32
try:
    user32.SetThreadDpiAwarenessContext.argtypes = [ctypes.c_void_p]
    user32.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
except AttributeError:
    pass
user32.WindowFromPoint.argtypes = [wt.POINT]
user32.WindowFromPoint.restype = wt.HWND
user32.GetAncestor.argtypes = [wt.HWND, ctypes.c_uint]
user32.GetAncestor.restype = wt.HWND
_NAME, _TYPE, _OFFSCREEN = 30005, 30003, 30022
_SCOPE_DESCENDANTS = 4
_CHROMIUM = "Chrome_RenderWidgetHostHWND"
_enabled = set()


def _render_children(hwnd):
    found = []

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def cb(h, _):
        cls = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(h, cls, 64)
        if cls.value == _CHROMIUM:
            found.append(h)
        return True

    user32.EnumChildWindows(hwnd, cb, 0)
    return found


def _wake_chromium(hwnd):
    """Chromium tabanlı uygulamalar (Discord, Chrome...) erişilebilirliği ancak biri isteyince açar."""
    kids = _render_children(hwnd)
    for h in kids:
        ptr = ctypes.c_void_p()
        try:
            ctypes.oledll.oleacc.AccessibleObjectFromWindow(h, -4, ctypes.byref(_IID_IACC), ctypes.byref(ptr))
        except Exception:
            pass
    return bool(kids)


def _collect(uia, hwnd, max_items):
    root = uia.ElementFromHandle(hwnd)
    cache = uia.CreateCacheRequest()
    cache.AddProperty(_NAME)
    cache.AddProperty(_TYPE)
    cond = uia.CreatePropertyCondition(_OFFSCREEN, False)   # sadece ekranda görünenler
    arr = root.FindAllBuildCache(_SCOPE_DESCENDANTS, cond, cache)
    out, seen = [], set()
    for i in range(min(arr.Length, 6000)):
        try:
            name = (arr.GetElement(i).CachedName or "").strip()
        except Exception:
            continue
        name = " ".join(name.split())
        if len(name) < 2 or name in seen:
            continue
        seen.add(name)
        out.append(name[:300])
        if len(out) >= max_items:
            break
    return out


def window_text(hwnd, max_items=400):
    """Pencerede görünen yazılar, belge sırasıyla, satır satır. Okunamazsa ""."""
    if not hwnd or not _uia_load():
        return ""
    comtypes.CoInitialize()
    try:
        uia = comtypes.client.CreateObject("{ff48dba4-60ef-4201-aa87-54103eef594e}", interface=U.IUIAutomation)
        chromium = _wake_chromium(hwnd)
        if chromium and hwnd not in _enabled:
            time.sleep(1.2)            # ilk seferde ağacın kurulmasını bekle
        items = _collect(uia, hwnd, max_items)
        if chromium and len(items) < 15:
            time.sleep(1.5)
            items = _collect(uia, hwnd, max_items)
        if len(items) >= 15:
            _enabled.add(hwnd)
        # konteynerlerin adı çoğu zaman çocuklarının yazılarının birleşimi: onları at
        keep = [s for s in items if not (len(s) > 40 and sum(1 for o in items if o != s and o in s) >= 3)]
        return "\n".join(keep)
    except Exception:
        return ""
    finally:
        try:
            comtypes.CoUninitialize()
        except Exception:
            pass


# ------------------------------------------------- tıklanabilir öğeler + eylem ---
_RECT, _ENABLED, _VALUE, _PASSWORD = 30001, 30010, 30045, 30019     # 30019: IsPassword
KINDS = {50000: "düğme", 50031: "düğme", 50002: "onay kutusu", 50003: "açılır liste", 50004: "yazı alanı",
         50005: "bağlantı", 50007: "liste öğesi", 50011: "menü öğesi", 50013: "seçenek", 50019: "sekme",
         50024: "ağaç öğesi", 50029: "öğe", 50030: "belge"}
_INVOKE, _SELECTITEM, _TOGGLE, _EXPAND, _LEGACY = 10000, 10010, 10015, 10005, 10018


class Ui:
    """Bir pencerenin tıklanabilir/yazılabilir öğelerini okur ve onlarla işlem yapar.
    COM nesneleri iş parçacığına bağlıdır: oluşturan iş parçacığında kullan, işin bitince close()."""

    def __init__(self):
        if not _uia_load():
            raise RuntimeError("UI Automation yok")
        comtypes.CoInitialize()
        self.uia = comtypes.client.CreateObject("{ff48dba4-60ef-4201-aa87-54103eef594e}", interface=U.IUIAutomation)
        self.items = []

    def close(self):
        self.items = []
        self.uia = None
        try:
            comtypes.CoUninitialize()
        except Exception:
            pass

    def _cond(self):
        u = self.uia
        types = None
        for ct in KINDS:
            c = u.CreatePropertyCondition(_TYPE, ct)
            types = c if types is None else u.CreateOrCondition(types, c)
        return u.CreateAndCondition(u.CreatePropertyCondition(_OFFSCREEN, False), types)

    def read(self, hwnd, max_items=120):
        """Ekranda görünen öğeler: [{'name', 'kind', 'x', 'y'}] (self.items'a da yazar).
        Chromium tabanlı uygulamalar (Spotify, Discord, Chrome...) öğelerini ilk istekten birkaç saniye sonra
        verir: o yüzden az öğe gelirse bekleyip yeniden okur."""
        chromium = _wake_chromium(hwnd)
        items = self._read_once(hwnd, max_items)
        if chromium and len(items) < 15:
            for wait in (1.0, 1.5, 2.5):
                time.sleep(wait)
                _wake_chromium(hwnd)
                items = self._read_once(hwnd, max_items)
                if len(items) >= 15:
                    break
        if len(items) >= 15:
            _enabled.add(hwnd)
        self.items = items
        return items

    def _read_once(self, hwnd, max_items):
        root = self.uia.ElementFromHandle(hwnd)
        cache = self.uia.CreateCacheRequest()
        for p in (_NAME, _TYPE, _RECT, _VALUE, _PASSWORD):
            cache.AddProperty(p)
        arr = root.FindAllBuildCache(_SCOPE_DESCENDANTS, self._cond(), cache)
        items, seen = [], set()
        for i in range(min(arr.Length, 3000)):
            try:
                el = arr.GetElement(i)
                ct = el.CachedControlType
                name = " ".join((el.CachedName or "").split())
                r = el.CachedBoundingRectangle
                if r.right - r.left < 3 or r.bottom - r.top < 3:
                    continue
                pw = False
                if ct == 50004:
                    try:      # Windows'un "şifre alanı" dediği kutu (içeriği okunmaz, sadece yazılır)
                        pw = bool(el.GetCachedPropertyValue(_PASSWORD))
                    except Exception:
                        pw = False
                if ct == 50004 and not name and not pw:
                    try:
                        name = (el.GetCachedPropertyValue(_VALUE) or "")[:40]
                    except Exception:
                        name = ""
                    name = name or "(boş)"
                if pw and not name:
                    name = "(şifre alanı)"
                if not name or ct == 50030 and len(name) > 60:
                    continue
                key = (name, ct, (r.left, r.top) if ct == 50004 else None)    # aynı adlı ayrı kutular kaybolmasın
                if key in seen:
                    continue
                seen.add(key)
                items.append({"el": el, "name": name[:80], "kind": KINDS[ct], "ct": ct, "pw": pw,
                              "x": (r.left + r.right) // 2, "y": (r.top + r.bottom) // 2,
                              "rect": (r.left, r.top, r.right, r.bottom)})
            except Exception:
                continue
            if len(items) >= max_items:
                break
        return items

    def listing(self):
        return "\n".join(f"{i}. {it['kind']}: {it['name']}" for i, it in enumerate(self.items, 1))

    def _pattern(self, el, pid, iface):
        try:
            p = el.GetCurrentPattern(pid)
            return p.QueryInterface(iface) if p else None
        except Exception:
            return None

    def click(self, n, hwnd):
        """n: 1'den başlayan numara. Önce erişilebilirlikle 'bas', olmazsa fareyle tıkla."""
        it = self.items[n - 1]
        el = it["el"]
        act_at(it["x"], it["y"])
        focus(hwnd)
        if it["ct"] in (50000, 50031, 50005, 50011, 50029):
            p = self._pattern(el, _INVOKE, U.IUIAutomationInvokePattern)
            if p:
                try:
                    p.Invoke()
                    return it["name"]
                except Exception:
                    pass
        if it["ct"] in (50007, 50019, 50013, 50024):
            p = self._pattern(el, _SELECTITEM, U.IUIAutomationSelectionItemPattern)
            if p and it["ct"] == 50019:
                try:
                    p.Select()
                    return it["name"]
                except Exception:
                    pass
        if mouse_click(it["x"], it["y"], hwnd):
            return it["name"]
        p = self._pattern(el, _LEGACY, U.IUIAutomationLegacyIAccessiblePattern)
        if p:
            try:
                p.DoDefaultAction()
                return it["name"]
            except Exception:
                pass
        raise RuntimeError(f"'{it['name']}' öğesine tıklayamadım (üstünde başka bir pencere olabilir)")

    def focus_item(self, n, hwnd):
        it = self.items[n - 1]
        act_at(it["x"], it["y"])
        focus(hwnd)
        try:
            it["el"].SetFocus()
        except Exception:
            mouse_click(it["x"], it["y"], hwnd)
        time.sleep(0.15)
        return it["name"]


def _root(h):
    return user32.GetAncestor(h, 2) if h else 0     # GA_ROOT


def focus(hwnd):
    """Pencereyi öne getir (Windows'un 'arka plandan öne geçemezsin' kuralını Alt hilesiyle aş)."""
    if user32.GetForegroundWindow() == hwnd:
        return True
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)
    user32.keybd_event(0x12, 0, 0, 0)
    user32.keybd_event(0x12, 0, 2, 0)
    user32.SetForegroundWindow(hwnd)
    time.sleep(0.25)
    return user32.GetForegroundWindow() == hwnd


def mouse_click(x, y, hwnd):
    """Ekranın gerçek piksel koordinatına tıkla; o noktada hedef pencere yoksa tıklama (yanlış yere basmasın)."""
    act_at(x, y)
    old = None
    try:
        old = user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        pass
    try:
        pt = wt.POINT(int(x), int(y))
        hidden = []
        # noktanın üstünde Skye'ın kendi penceresi (avatarı, balonu, sohbet penceresi) varsa: tıklama süresince
        # gizle. Skye işi yapmak için hedefin yanına yürüyor ve bazen tam tıklanacak yerin üstüne geliyor.
        for _ in range(4):
            top = _root(user32.WindowFromPoint(pt))
            if not top or top == _root(hwnd) or not is_skipped(top, os.getpid()):
                break
            user32.ShowWindow(top, 0)                  # SW_HIDE
            hidden.append(top)
        try:
            if _root(user32.WindowFromPoint(pt)) != _root(hwnd):
                return False
            user32.SetCursorPos(int(x), int(y))
            time.sleep(0.05)
            user32.mouse_event(0x0002, 0, 0, 0, 0)
            user32.mouse_event(0x0004, 0, 0, 0, 0)
            time.sleep(0.15)
            return True
        finally:
            for h in hidden:
                user32.ShowWindow(h, 4)                # SW_SHOWNOACTIVATE: odağı hedef uygulamadan çalma
    finally:
        if old:
            try:
                user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(old))
            except Exception:
                pass


# ============================================================================
# Pencereleri düzenleme (eski arrange.py)
# ============================================================================
# Ekrandaki açık pencereleri düzenler (Windows).
#
# Düzenler:  "ızgara"  - pencereleri eşit kutulara böler
# "yanyana" - sütunlar halinde yan yana dizer (4'ten fazlaysa ızgara)
# "basamak" - pencereleri kademeli olarak üst üste dizer
# Her monitördeki pencereler kendi monitöründe düzenlenir. undo() eski hallerine döndürür.
import ctypes
import ctypes.wintypes as wt
import math
import os
from contextlib import contextmanager

_wu32 = ctypes.WinDLL("user32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi")

EnumWindowsProc = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)


class WINDOWPLACEMENT(ctypes.Structure):
    _fields_ = [("length", wt.UINT), ("flags", wt.UINT), ("showCmd", wt.UINT),
                ("ptMinPosition", wt.POINT), ("ptMaxPosition", wt.POINT),
                ("rcNormalPosition", wt.RECT)]


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT), ("rcWork", wt.RECT),
                ("dwFlags", wt.DWORD)]


_wu32.EnumWindows.argtypes = [EnumWindowsProc, wt.LPARAM]
_wu32.IsWindowVisible.argtypes = [wt.HWND]
_wu32.IsIconic.argtypes = [wt.HWND]
_wu32.IsZoomed.argtypes = [wt.HWND]
_wu32.IsWindow.argtypes = [wt.HWND]
_wu32.GetWindowTextLengthW.argtypes = [wt.HWND]
_wu32.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
_wu32.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
_wu32.GetWindow.argtypes = [wt.HWND, wt.UINT]
_wu32.GetWindow.restype = wt.HWND
_wu32.GetWindowLongPtrW.argtypes = [wt.HWND, ctypes.c_int]
_wu32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
_wu32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
_wu32.GetWindowRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
_wu32.SetWindowPos.argtypes = [wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                ctypes.c_int, wt.UINT]
_wu32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
_wu32.GetWindowPlacement.argtypes = [wt.HWND, ctypes.POINTER(WINDOWPLACEMENT)]
_wu32.SetWindowPlacement.argtypes = [wt.HWND, ctypes.POINTER(WINDOWPLACEMENT)]
_wu32.MonitorFromWindow.argtypes = [wt.HWND, wt.DWORD]
_wu32.MonitorFromWindow.restype = ctypes.c_void_p
_wu32.GetMonitorInfoW.argtypes = [ctypes.c_void_p, ctypes.POINTER(MONITORINFO)]
dwmapi.DwmGetWindowAttribute.argtypes = [wt.HWND, wt.DWORD, ctypes.c_void_p, wt.DWORD]

try:
    _wu32.SetThreadDpiAwarenessContext.argtypes = [ctypes.c_void_p]
    _wu32.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
    _HAS_DPI_CTX = True
except AttributeError:
    _HAS_DPI_CTX = False

GWL_STYLE, GWL_EXSTYLE = -16, -20
WS_THICKFRAME = 0x00040000
WS_EX_TOOLWINDOW, WS_EX_NOACTIVATE = 0x00000080, 0x08000000
GW_OWNER = 4
SW_RESTORE = 9
SWP_NOZORDER, SWP_NOACTIVATE = 0x0004, 0x0010
DWMWA_EXTENDED_FRAME_BOUNDS, DWMWA_CLOAKED = 9, 14
MONITOR_DEFAULTTONEAREST = 2
SKIP_CLASSES = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"}
GAP = 8


@contextmanager
def physical_pixels():
    """Gerçek piksellerle çalış (yüksek DPI ekranlarda doğru konumlama için)."""
    old = _wu32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4)) if _HAS_DPI_CTX else None
    try:
        yield
    finally:
        if old:
            _wu32.SetThreadDpiAwarenessContext(ctypes.c_void_p(old))


def _title(h):
    buf = ctypes.create_unicode_buffer(512)
    _wu32.GetWindowTextW(h, buf, 512)
    return buf.value


def _is_app_window(h, own_pid):
    if not _wu32.IsWindowVisible(h) or _wu32.IsIconic(h):
        return False
    if _wu32.GetWindowTextLengthW(h) == 0 or _wu32.GetWindow(h, GW_OWNER):
        return False
    ex = _wu32.GetWindowLongPtrW(h, GWL_EXSTYLE)
    if ex & (WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE):
        return False
    if not _wu32.GetWindowLongPtrW(h, GWL_STYLE) & WS_THICKFRAME:
        return False  # boyutu değiştirilemeyen diyalogları elleme
    cloaked = ctypes.c_int(0)
    dwmapi.DwmGetWindowAttribute(h, DWMWA_CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
    if cloaked.value:
        return False  # başka sanal masaüstündeki / gizli UWP pencereleri
    pid = wt.DWORD()
    _wu32.GetWindowThreadProcessId(h, ctypes.byref(pid))
    if pid.value == own_pid:
        return False  # Nova'nın kendi pencereleri
    cls = ctypes.create_unicode_buffer(256)
    _wu32.GetClassNameW(h, cls, 256)
    return cls.value not in SKIP_CLASSES


def list_windows():
    """Açık uygulama pencereleri, en öndekinden başlayarak."""
    own, found = os.getpid(), []

    def cb(h, _):
        if _is_app_window(h, own):
            found.append(h)
        return True

    _wu32.EnumWindows(EnumWindowsProc(cb), 0)
    return found


def _frame_margins(h):
    """Windows 10/11'deki görünmez kenarlık payı (sol, üst, sağ, alt)."""
    r, f = wt.RECT(), wt.RECT()
    _wu32.GetWindowRect(h, ctypes.byref(r))
    if dwmapi.DwmGetWindowAttribute(h, DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.byref(f), ctypes.sizeof(f)):
        return 0, 0, 0, 0
    return f.left - r.left, f.top - r.top, r.right - f.right, r.bottom - f.bottom


def _work_area(h):
    mi = MONITORINFO()
    mi.cbSize = ctypes.sizeof(MONITORINFO)
    _wu32.GetMonitorInfoW(_wu32.MonitorFromWindow(h, MONITOR_DEFAULTTONEAREST), ctypes.byref(mi))
    w = mi.rcWork
    return w.left, w.top, w.right - w.left, w.bottom - w.top


def _layout(n, area, kind):
    x0, y0, aw, ah = area
    if kind == "yanyana" and n > 4:
        kind = "ızgara"
    if kind == "basamak":
        step = 36
        w, h = int(aw * 0.62), int(ah * 0.7)
        out = []
        for i in range(n):
            k = i % max(1, int((ah - h) / step))
            out.append((x0 + GAP + k * step + (i // 8) * 140, y0 + GAP + k * step, w, h))
        return out[::-1]  # en öndeki pencere en üste/öne gelsin
    if kind == "yanyana":
        cols, rows = n, 1
    else:
        cols = math.ceil(math.sqrt(n * (aw / ah) / (16 / 9)))
        cols = max(1, min(n, cols))
        rows = math.ceil(n / cols)
    rects, i = [], 0
    cell_h = (ah - GAP * (rows + 1)) / rows
    for r in range(rows):
        in_row = min(cols, n - i)
        cell_w = (aw - GAP * (in_row + 1)) / in_row
        for c in range(in_row):
            rects.append((int(x0 + GAP + c * (cell_w + GAP)), int(y0 + GAP + r * (cell_h + GAP)),
                          int(cell_w), int(cell_h)))
            i += 1
    return rects


class Arranger:
    def __init__(self):
        self.saved = []  # geri almak için: (hwnd, WINDOWPLACEMENT)

    def plan(self, kind="ızgara"):
        """Yerleştirme listesi döndürür: [(hwnd, başlık, (x, y, w, h)), ...]."""
        with physical_pixels():
            wins = list_windows()
            self.saved = []
            for h in wins:
                wp = WINDOWPLACEMENT()
                wp.length = ctypes.sizeof(WINDOWPLACEMENT)
                _wu32.GetWindowPlacement(h, ctypes.byref(wp))
                self.saved.append((h, wp))
            groups = {}
            for h in wins:
                groups.setdefault(_work_area(h), []).append(h)
            plan = []
            for area, hs in groups.items():
                for h, rect in zip(hs, _layout(len(hs), area, kind)):
                    plan.append((h, _title(h), rect))
        return plan

    @staticmethod
    def place(h, rect):
        """Pencereyi yerleştirir; başarılıysa pencerenin (mantıksal) merkezini döndürür."""
        if not _wu32.IsWindow(h):
            return None
        with physical_pixels():
            if _wu32.IsZoomed(h):
                _wu32.ShowWindow(h, SW_RESTORE)
            l, t, r, b = _frame_margins(h)
            x, y, w, hh = rect
            ok = _wu32.SetWindowPos(h, None, x - l, y - t, w + l + r, hh + t + b,
                                     SWP_NOZORDER | SWP_NOACTIVATE)
        if not ok:
            return None  # ör. yönetici olarak çalışan uygulamalar
        rc = wt.RECT()
        _wu32.GetWindowRect(h, ctypes.byref(rc))
        return (rc.left + rc.right) // 2, (rc.top + rc.bottom) // 2

    def undo(self):
        n = 0
        with physical_pixels():
            for h, wp in self.saved:
                if _wu32.IsWindow(h) and _wu32.SetWindowPlacement(h, ctypes.byref(wp)):
                    n += 1
        self.saved = []
        return n


# ============================================================================
# Masaüstü ikonlarını düzenleme (eski desktop_icons.py)
# ============================================================================
# Masaüstü ikonlarını düzenler (Windows).
#
# İkonları türlerine göre gruplayıp ana monitörün sol üst köşesinden başlayarak
# sütun sütun dizer:  sistem ikonları (Bu bilgisayar, Geri Dönüşüm Kutusu...) -> klasörler
# -> kısayollar/uygulamalar -> dosyalar (uzantıya göre). Her grup kendi içinde isme göre sıralı.
# undo() ikonları eski yerlerine koyar.
import ctypes
import ctypes.wintypes as wt
import os
from pathlib import Path


_wk32 = ctypes.WinDLL("kernel32", use_last_error=True)

_wu32.FindWindowW.argtypes = [wt.LPCWSTR, wt.LPCWSTR]
_wu32.FindWindowW.restype = wt.HWND
_wu32.FindWindowExW.argtypes = [wt.HWND, wt.HWND, wt.LPCWSTR, wt.LPCWSTR]
_wu32.FindWindowExW.restype = wt.HWND
_wu32.SendMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
_wu32.SendMessageW.restype = ctypes.c_ssize_t
_wu32.ScreenToClient.argtypes = [wt.HWND, ctypes.POINTER(wt.POINT)]
_wu32.ClientToScreen.argtypes = [wt.HWND, ctypes.POINTER(wt.POINT)]
_wu32.SystemParametersInfoW.argtypes = [wt.UINT, wt.UINT, ctypes.c_void_p, wt.UINT]
_wu32.InvalidateRect.argtypes = [wt.HWND, ctypes.c_void_p, wt.BOOL]
_wk32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
_wk32.OpenProcess.restype = wt.HANDLE
_wk32.VirtualAllocEx.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_size_t, wt.DWORD, wt.DWORD]
_wk32.VirtualAllocEx.restype = ctypes.c_void_p
_wk32.VirtualFreeEx.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_size_t, wt.DWORD]
_wk32.ReadProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t,
                                       ctypes.POINTER(ctypes.c_size_t)]
_wk32.WriteProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t,
                                        ctypes.POINTER(ctypes.c_size_t)]
_wk32.CloseHandle.argtypes = [wt.HANDLE]

LVM_GETITEMCOUNT = 0x1004
LVM_SETITEMPOSITION = 0x100F
LVM_GETITEMPOSITION = 0x1010
LVM_GETITEMSPACING = 0x1033
LVM_GETITEMTEXTW = 0x1073
LVM_SETEXTENDEDLISTVIEWSTYLE = 0x1036
LVM_GETEXTENDEDLISTVIEWSTYLE = 0x1037
LVS_EX_SNAPTOGRID = 0x00080000
LVS_AUTOARRANGE = 0x0100
SPI_GETWORKAREA = 0x0030
PROCESS_ACCESS = 0x0008 | 0x0010 | 0x0020 | 0x0400
MEM_COMMIT_RESERVE, MEM_RELEASE, PAGE_READWRITE = 0x3000, 0x8000, 0x04
MARGIN = 12


class LVITEMW(ctypes.Structure):
    _fields_ = [("mask", wt.UINT), ("iItem", ctypes.c_int), ("iSubItem", ctypes.c_int),
                ("state", wt.UINT), ("stateMask", wt.UINT), ("pszText", ctypes.c_void_p),
                ("cchTextMax", ctypes.c_int), ("iImage", ctypes.c_int), ("lParam", wt.LPARAM),
                ("iIndent", ctypes.c_int), ("iGroupId", ctypes.c_int), ("cColumns", wt.UINT),
                ("puColumns", ctypes.c_void_p), ("piColFmt", ctypes.c_void_p), ("iGroup", ctypes.c_int)]


def find_desktop_listview():
    """Masaüstü ikonlarını tutan liste kontrolünü bulur (Progman ya da WorkerW altında)."""
    def from_parent(parent):
        dv = _wu32.FindWindowExW(parent, None, "SHELLDLL_DefView", None)
        return _wu32.FindWindowExW(dv, None, "SysListView32", None) if dv else None

    lv = from_parent(_wu32.FindWindowW("Progman", None))
    w = None
    while not lv:
        w = _wu32.FindWindowExW(None, w, "WorkerW", None)
        if not w:
            break
        lv = from_parent(w)
    return lv


class _RemoteBuffer:
    """Explorer'ın belleğinde geçici alan (liste kontrolü veriyi oraya yazıyor)."""

    def __init__(self, hwnd, size=4096):
        pid = wt.DWORD()
        _wu32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        self.proc = _wk32.OpenProcess(PROCESS_ACCESS, False, pid.value)
        if not self.proc:
            raise OSError("Explorer işlemine erişilemedi")
        self.addr = _wk32.VirtualAllocEx(self.proc, None, size, MEM_COMMIT_RESERVE, PAGE_READWRITE)
        if not self.addr:
            _wk32.CloseHandle(self.proc)
            raise OSError("Explorer içinde bellek ayrılamadı")

    def write(self, obj, offset=0):
        _wk32.WriteProcessMemory(self.proc, self.addr + offset, ctypes.byref(obj), ctypes.sizeof(obj), None)

    def read(self, obj, offset=0):
        _wk32.ReadProcessMemory(self.proc, self.addr + offset, ctypes.byref(obj), ctypes.sizeof(obj), None)
        return obj

    def close(self):
        _wk32.VirtualFreeEx(self.proc, self.addr, 0, MEM_RELEASE)
        _wk32.CloseHandle(self.proc)


def _desktop_entries():
    """Masaüstü klasörlerindeki öğeler: görünen ad -> (grup, uzantı)."""
    folders = [Path(os.environ.get("USERPROFILE", "")) / "Desktop",
               Path(os.environ.get("PUBLIC", r"C:\Users\Public")) / "Desktop",
               Path(os.environ.get("USERPROFILE", "")) / "OneDrive" / "Desktop"]
    info = {}
    for folder in folders:
        try:
            items = list(folder.iterdir())
        except OSError:
            continue
        for p in items:
            ext = p.suffix.lower()
            if p.is_dir():
                kind = 1
            elif ext in (".lnk", ".url", ".exe", ".appref-ms"):
                kind = 2
            else:
                kind = 3
            info.setdefault(p.name.casefold(), (kind, ext))
            info.setdefault(p.stem.casefold(), (kind, ext))  # uzantılar gizliyse
    return info


def _sort_key(name, info):
    kind, ext = info.get(name.casefold(), (0, ""))  # eşleşmeyen = sistem ikonu
    return kind, ext if kind == 3 else "", name.casefold()


class IconArranger:
    def __init__(self):
        self.saved = []  # (index, x, y)

    def plan(self):
        """[(index, ad, (x, y)), ...] döndürür. Hata durumunda OSError."""
        with physical_pixels():
            lv = find_desktop_listview()
            if not lv:
                raise OSError("Masaüstü ikonlarını bulamadım")
            if _wu32.GetWindowLongPtrW(lv, -16) & LVS_AUTOARRANGE:
                raise OSError("Masaüstünde 'Simgeleri otomatik düzenle' açık; Windows zaten diziyor. "
                              "Masaüstüne sağ tık > Görünüm'den kapatırsan ben düzenlerim")
            self.lv = lv
            count = _wu32.SendMessageW(lv, LVM_GETITEMCOUNT, 0, 0)
            spacing = _wu32.SendMessageW(lv, LVM_GETITEMSPACING, 0, 0)
            sx, sy = spacing & 0xFFFF, (spacing >> 16) & 0xFFFF

            buf = _RemoteBuffer(lv)
            items = []
            try:
                text_off = 512
                for i in range(count):
                    item = LVITEMW(iSubItem=0, pszText=buf.addr + text_off, cchTextMax=260)
                    buf.write(item)
                    _wu32.SendMessageW(lv, LVM_GETITEMTEXTW, i, buf.addr)
                    name = buf.read(ctypes.create_unicode_buffer(260), text_off).value
                    _wu32.SendMessageW(lv, LVM_GETITEMPOSITION, i, buf.addr)
                    pt = buf.read(wt.POINT())
                    items.append((i, name, pt.x, pt.y))
            finally:
                buf.close()
            self.saved = [(i, x, y) for i, _, x, y in items]

            wa = wt.RECT()
            _wu32.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(wa), 0)
            origin = wt.POINT(wa.left, wa.top)
            _wu32.ScreenToClient(lv, ctypes.byref(origin))
            # Windows'un kendi ızgarasına otur (mevcut ikonların hizasından bulunur)
            gx = min(x for _, _, x, _ in items) if items else origin.x + MARGIN
            gy = min(y for _, _, _, y in items) if items else origin.y + MARGIN
            bx = origin.x + (gx - origin.x) % sx
            by = origin.y + (gy - origin.y) % sy
            rows = max(1, (wa.bottom - by) // sy)

            info = _desktop_entries()
            ordered = sorted(items, key=lambda it: _sort_key(it[1], info))
            plan = []
            for n, (i, name, _, _) in enumerate(ordered):
                col, row = divmod(n, rows)
                plan.append((i, name, (bx + col * sx, by + row * sy)))
            self.spacing = (sx, sy)
            self._snap_off()
            return plan

    def _snap_off(self):
        """Taşırken 'ızgaraya hizala'yı geçici kapat; yoksa dolu hücreye gelen ikon kayar."""
        self.ex_style = _wu32.SendMessageW(self.lv, LVM_GETEXTENDEDLISTVIEWSTYLE, 0, 0)
        if self.ex_style & LVS_EX_SNAPTOGRID:
            _wu32.SendMessageW(self.lv, LVM_SETEXTENDEDLISTVIEWSTYLE, LVS_EX_SNAPTOGRID, 0)

    def finish(self):
        """Taşıma bitti: hizalama ayarını eski haline getir."""
        if getattr(self, "ex_style", 0) & LVS_EX_SNAPTOGRID:
            _wu32.SendMessageW(self.lv, LVM_SETEXTENDEDLISTVIEWSTYLE, LVS_EX_SNAPTOGRID, LVS_EX_SNAPTOGRID)
        self.ex_style = 0

    def place(self, index, pos):
        """İkonu yerleştirir; ikonun ekrandaki (mantıksal) merkezini döndürür."""
        x, y = pos
        with physical_pixels():
            _wu32.SendMessageW(self.lv, LVM_SETITEMPOSITION, index, (y << 16) | (x & 0xFFFF))
        pt = wt.POINT(x + self.spacing[0] // 2, y + self.spacing[1] // 2)
        with physical_pixels():
            _wu32.ClientToScreen(self.lv, ctypes.byref(pt))
            dpi = _wu32.GetDpiForSystem() if hasattr(_wu32, "GetDpiForSystem") else 96
        return int(pt.x * 96 / dpi), int(pt.y * 96 / dpi)

    def undo(self):
        if not self.saved:
            return 0
        with physical_pixels():
            self._snap_off()
            for i, x, y in self.saved:
                _wu32.SendMessageW(self.lv, LVM_SETITEMPOSITION, i, (y << 16) | (x & 0xFFFF))
            self.finish()
            _wu32.InvalidateRect(self.lv, None, True)
        n, self.saved = len(self.saved), []
        return n
