"""
Skye - masaüstünde süzülen, Frutiger Aero tarzı, senin öğrettiklerinle gelişen asistan.

Çalıştırma : "Start Skye.bat" dosyasına çift tıkla  (ya da: pythonw skye.py)
Gerekenler : pip install pillow   (internet ya da API anahtarı gerekmez)

Kullanım
  Sol tık              sohbet penceresini aç/kapat
  Sürükle              Skye'ı taşı
  Sağ tık              menü
  Kısayol tuşu        her yerden sohbeti aç/kapat (Skye gizliyse geri getirir)
"""

import io
import json
import os
import math
import queue
import random
import re
import threading
import time
import ctypes as _ct
import ctypes.wintypes as _wt
import urllib.parse
import tkinter as tk
import webbrowser
import winsound
from datetime import datetime
from pathlib import Path

from tkinter import messagebox

from PIL import Image, ImageTk

import skye_features as feat
try:
    import skye_spell as spell         # Türkçe yazım düzeltici (yanlış yazılan kelimeyi kastedilene benzetir)
    spell.warm()
except Exception:
    spell = None
import skye_render as rnd
import skye_pc as pc              # bilgisayar: uygulamalar, fare/klavye, ekran, pencere ve ikon düzeni
import skye_brain as chats        # hafıza: öğrenen beyin, kullanıcı bilgileri, sohbet kayıtları
import skye_files as files        # sürücü, klasör ve dosyaları gezip okuma (sadece okur)
import skye_webui as webui        # HTML/CSS sohbet penceresi: yerel köprü sunucusu
import skye_i18n as i18n          # arayüz dili (Türkçe / İngilizce) ve Skye'ın sözlerinin çevirisi
from skye_brain import LearningBrain

scr = act = pc
Arranger, IconArranger = pc.Arranger, pc.IconArranger
# pencere içindeki yazıları uygulamanın kendisinden okur (comtypes ilk kullanımda yüklenir)
uia = pc if pc.UIA_OK else None

try:
    import skye_llm as llm  # yerel dil modeli (Ollama); yoksa Skye eskisi gibi çalışır
except Exception:
    llm = None
try:
    import skye_agent as agent_mod  # açık uygulamaların içinde tıklayıp yazarak iş yapar
    if uia is None or llm is None:
        agent_mod = None
except Exception:
    agent_mod = None

# ----------------------------------------------------------------- ayarlar ---
NAME = "Skye"
APP_DIR = Path(__file__).resolve().parent
CONFIG_FILE = APP_DIR / "skye_settings.json"
DEFAULTS = {"chatter": True, "accent": "#76de4a", "night": False, "style": "aero", "passive_learning": True,
            "screen_access": True, "mouse_access": True, "screen_comments": True, "screen_watch": True,
            "screen_watch_vision": False}   # izlerken ekran görüntüsüne de baksın mı (ekran kartını her bakışta ~17 sn yorar)
WATCH_EVERY = 120     # sn: aynı pencerede ekranı yeniden anlama aralığı (oyunda ekran kartını yormasın)
WATCH_SETTLE = 15     # sn: yeni pencereye geçince bakmadan önce bekle (hızlı pencere değişimlerinde bakmasın)
WATCH_QUIET = 90      # sn: son mesajdan sonra bakma. Bir bakış ekran kartını ~20 sn tutar, o arada
                      # yazılan mesajın cevabı bekler; sohbet sürerken ekranı izlemek sohbeti yavaşlatıyordu
WATCH_TALK_GAP = 300  # sn: ekrandakine kendiliğinden yorum yapma aralığı
# Ekranda görünenle ilgili sorular: bunlar ekran görüntüsüne bakılarak cevaplanır
SCREEN_Q = re.compile(
    r"(ekran|pencere|sekme|(bu|şu) (sayfa|video|oyun|kanal)\w*|sayfada|kanal(da|daki)|sesli|"
    r"sohbette|videoda|videodaki|videonun|"
    r"burada|burda|şurada|şurda|görüyor|görebiliyor|görünüyor|\bbu ne\b|\bşu ne\b|ne yazıyor|ne yazmış|"
    r"kimler|kim var|ne izliyorum|ne oynuyorum|ne dinliyorum|hangi (şarkı|video|oyun|site|kanal)|"
    r"yorum(u|unu|ları|lar|da)\b|\boku\b|kim yazmış)")
# Ekranla ilgili bir cevaptan hemen sonra gelen takip soruları ("ismini tekrar söyle", "yanlış okudun")
SCREEN_ACT = re.compile(r"\b(aç|açıp|açar|açsana|başlat|çalıştır|bul|bulup|bulur|oyna|kapat|indir|yükle|"
                        r"kaydet|oluştur)\w*|\b(ara|arar|arasana|arat\w*|araştır\w*)\b")
# Bir uygulamanın içinde yapılacak iş: emir kipindeki "gir/git/tıkla/arat/gönder..." ya da "mesaj at"
_IMP = r"(\s+ve\b|\s+sonra\b|\s*$|sene|sana|ar m|er m|ır m|ir m|abilir|ebilir|\s+lütfen)"
APP_TASK = re.compile(r"(\w('?(y?[ae]|n[ae]|s[ıi]n[ae]))\s+(gir|git|geç|dön)" + _IMP +
                      r"|\b(tıkla|arat|oynat|gönder|yolla|katıl)" + _IMP + "|"
                      r"\bmesaj(ı|ını)? (at|gönder|yaz|yolla)|\bdm\w*\b|\bözel\w* mesaj|yaz(ıp)? gönder)")
# açılacak şeyin türü: "X uygulamasını aç" / "X sitesini aç"
OPEN_KIND = re.compile(r"\b(?:(?P<app>uygulamas[ıi]n?[ıi]?|programın?ı?|masaüstü uygulamas\w*)|"
                       r"(?P<site>sitesin?i?|web sitesi\w*|internet sitesi\w*))\b")
# az önce açılan şeyi düzeltme: "uygulama olan", "hayır masaüstü olanı aç", "site olanı", "web sürümü"
KIND_FIX = re.compile(r"(?:hayır|yok|değil|ben|o)?\s*(?:o\s+)?(?:(?P<app>uygulama|program|masaüstü)|"
                      r"(?P<site>site|web|internet|tarayıcı))\w*"
                      r"(?:\s+(?:olan|versiyon|sürüm|hal|hâl|uygulama|program)\w*)?"
                      r"(?:\s+(?:aç|olsun|lazım|istiyorum|diyorum|demek istedim|dedim|açsana)\w*)?")
SCREEN_FOLLOW = re.compile(r"(tekrar|yanlış|doğru oku|ismi|ismini|adı|adını|kim|ne yazıyor|başka|sonraki|"
                           r"ikinci|üçüncü|son(uncu)?|hangisi|nerede|emin misin)")
FPS_MS = 33                 # mantık adımı (hareket hızları buna göre)
LOGIC_DT = FPS_MS / 1000
FRAME_MS = 16               # çizim: ~60 kare/sn

# tema renkleri: hepsi seçilen tema renginden türetilir (sohbet penceresi kendi CSS temasını kullanır)
BG = "#eef6ff"        # masaüstü Skye'ın ve balonunun arkasındaki (görünmeyen) zemin
GREEN = "#2f6fd0"     # vurgu renginin yazılarda okunur koyu tonu (sohbet penceresine de gider)


def apply_theme(hex_color, night=False, style="aero"):
    """Vurgu rengini, gündüz/gece modunu ve stili (aero / xp / vista) masaüstü çizimlerine uygula."""
    global GREEN, BG
    rnd.set_style(style)
    rnd.set_night(night)
    rnd.set_accent(hex_color)
    sh = rnd.accent_shades()
    GREEN, BG = sh["accent"], sh["bg"]


LAYOUT_NAMES = {"ızgara": "ızgara düzeninde", "yanyana": "yan yana", "basamak": "basamak basamak"}

IDLE_LINES = [
    "Bugün gökyüzü de ekranın kadar ferah mı?",
    "Biraz su içmeye ne dersin? Ben zaten su damlasıyım.",
    "Ekranın biraz karıştıysa 'pencereleri düzenle' demen yeter.",
    "Bir şey hatırlatmamı istersen söylemen yeterli.",
    "Uzun süredir ekrana bakıyorsun; gözlerini biraz dinlendir.",
    "Kısayol tuşuyla beni her yerden çağırabilirsin; Ayarlar'da yazıyor.",
    "Burası güzel bir köşe. Biraz süzüleyim.",
    "Bana yeni bir şey öğretmek ister misin? 'selam dersem merhaba de' gibi yazman yeterli.",
    "Yanlış bir şey söylersem 'yanlış' de; doğrusunu senden öğrenirim.",
    "Her konuştuğumuzda biraz daha akıllanıyorum.",
    "Ekranda bir yere tıklamamı istersen 'Kaydet'e tıkla' gibi söylemen yeterli.",
    "'Ekranıma bak' dersen ekrandaki yazıları okurum.",
    "Bana komut öğretebilirsin: 'oyun modu dediğimde Discord'u aç sonra Steam'i aç'.",
]


def load_config():
    cfg = dict(DEFAULTS)
    try:
        cfg.update(json.loads(CONFIG_FILE.read_text(encoding="utf-8")))
    except Exception:
        pass
    for old in ("api_key", "model"):  # eski Claude API ayarları
        cfg.pop(old, None)
    return cfg


def save_config(cfg):
    CONFIG_FILE.write_text(json.dumps(cfg, ensure_ascii=False, indent=1), encoding="utf-8")


def work_area():
    """Görev çubuğu hariç ekran alanı (sol, üst, sağ, alt)."""
    import ctypes
    import ctypes.wintypes as wt
    r = wt.RECT()
    ctypes.windll.user32.SystemParametersInfoW(0x30, 0, ctypes.byref(r), 0)
    return r.left, r.top, r.right, r.bottom




# ==================================================================== Skye ===
class Skye:
    def __init__(self):
        self.config = load_config()
        save_config(self.config)  # eski API anahtarı varsa dosyadan da silinsin
        i18n.set_lang(self.config.get("lang", "tr"))
        apply_theme(self.config.get("accent", DEFAULTS["accent"]), self.config.get("night", False),
                    self.config.get("style", "aero"))
        self.root = tk.Tk()
        self.root.title(NAME)
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.withdraw()          # Tk sadece imleç, balon ve zamanlayıcılar için; sohbet HTML pencerede
        self.icon = ImageTk.PhotoImage(rnd.person_icon(64))
        self.root.iconphoto(True, self.icon)

        self.area = work_area()
        left, top, right, bottom = self.area
        self.x, self.y = (left + right) / 2, (top + bottom) / 2   # Skye'ın imlecinin ucu (mantıksal piksel)
        self.vx = self.vy = 0.0
        self.t = 0
        self.drawn = None          # (görüntü anahtarı, pencere x, y): ekrandaki imlecin şu anki hâli

        self.state, self.state_until, self.target = "idle", time.time() + 3, None
        self.mood, self.mood_until = None, 0
        self.talk_until = 0
        self.next_chatter = time.time() + random.randint(120, 240)
        self.last_interaction = time.time()
        self.hidden = False
        self.busy = False
        self.events = queue.Queue()

        self.brain = LearningBrain(NAME, self.config)
        if llm is not None:   # model hazırsa ekran kartına önceden yükle, beyin de ona öncelik versin
            def _prepare():
                if llm.hazir_mi():
                    self.brain.llm_mode = True
                    llm.isit()
            threading.Thread(target=_prepare, daemon=True).start()
        self._load_chats()
        self.my_pid = os.getpid()
        self.last_fg = ("", "")       # Skye dışında en son önde olan pencere
        self.last_fg_hwnd = None
        self.activity = ""            # ekran izleyicinin anladığı: "YouTube'da ... izliyorsun."
        self.activity_key = None      # hangi pencere için (hwnd, başlık)
        self.activity_at = 0.0
        self.watch_busy = False
        self.full_since = None        # önde tam ekran bir uygulama ne zamandan beri var (model boşaltma için)
        self.full_freed = False
        self.watch_key = None         # en son önde görülen pencere ve ne zamandan beri
        self.watch_since = 0.0
        self.watch_talked = time.time()
        self.last_chat_at = time.time()    # açılınca genelde sohbet edilir: izleyici hemen ekran kartını tutmasın
        self.screen_followup_until = 0.0
        self.prev_msg = None          # "dediğimi yap" için bir önceki istek
        self.last_search = None       # (sorgu, zaman): "ne öğrendin" diye sorulursa sayfayı okumak için
        self.offer = None             # modelin son önerisi: ("search"|"question", sorgu, zaman)
        self._streaming = False       # model cevabı sohbete canlı yazılıyor mu
        self.hands_busy = False       # fare şu an Skye'da mı
        self.macros = act.Macros()
        self.macro_steps = None       # çalışan komutun kalan adımları
        self.reminders = feat.Reminders()
        self.arranger = Arranger() if Arranger else None
        self.icon_arranger = IconArranger() if IconArranger else None
        self.last_undo = None

        self.build_cursor()
        self.build_bubble()

        self.hotkey = feat.start_hotkey(lambda: self.events.put(("hotkey", None)))

        greeting = (f"Merhaba, ben {NAME}! Senin sayende öğreniyorum: bilmediğim bir şeyi sorarsan "
                    "bana öğretebilirsin.")
        self.root.after(700, lambda: self.say(greeting, 7))
        self.start_web()
        self.work_arrived = None       # Skye işin yapılacağı yere varınca işaretlenir
        self._work_unhid = False       # iş için ortaya çıktıysa: bitince yine gizlen
        self.set_hidden(True)          # Skye'ın imleci sadece bir iş yaparken görünür
        if self.use_web():             # açılınca sohbet penceresi gelsin
            self.root.after(800, lambda: self.web.show())
        scr.set_act_hook(self._act_hook)
        self.tick()

    def start_web(self):
        """HTML sohbet penceresinin bağlandığı yerel köprüyü başlat (sadece bu bilgisayardan erişilir)."""
        self.web = None
        try:
            # accent: yazılarda okunur koyu ton; bright: seçilen rengin kendisi (karakter gibi süslerde)
            self.web = webui.Bridge(self, chats, lambda: {"accent": GREEN, "bright": self.config.get("accent", DEFAULTS["accent"]),
                                                          "night": bool(self.config.get("night", False)),
                                                          "style": self.config.get("style", "aero"),
                                                          # sohbet penceresinin üç nokta menüsü: özel arka plan
                                                          # (resmin sürümü; yoksa None) ve sohbet kutusu saydamlığı (%)
                                                          "bg": self.config.get("bg_v") if webui.bg_path(self.config) else None,
                                                          "chat_alpha": int(self.config.get("chat_alpha", 0)),
                                                          # arayüz dili (tr / en)
                                                          "lang": self.config.get("lang", "tr"),
                                                          # temanın arka plan resmi (seçilen; tek renkliyse temanın
                                                          # rengine boyanmış hâlinin adresi)
                                                          "sky": self._sky_url()})
            self.save_icon()
            # kodla çizilen aurora arka planları yoksa (ilk açılış ya da silindiyse) arka planda üret (~5 sn)
            threading.Thread(target=lambda: (__import__("skye_aurora").hepsini_uret(),
                                              __import__("skye_stylebg").hepsini_uret()), daemon=True).start()
        except Exception as e:
            print("Web penceresi köprüsü başlamadı:", e)

    def _sky_url(self):
        try:
            import skye_textures
            return skye_textures.sky_url(self.config, self.config.get("style", "aero"),
                                         bool(self.config.get("night", False)),
                                         self.config.get("accent", DEFAULTS["accent"]))
        except Exception:
            return None

    def save_icon(self):
        """Sohbet penceresinin ve görev çubuğunun simgesi: o anki tema rengindeki figür (birkaç boyut)."""
        rnd.person_icon(256).save(webui.UI_DIR / "skye.ico",
                                  sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (256, 256)])

    def use_web(self):
        """Sohbet, ayarlar ve öğrendiklerim HTML pencerede açılır (pywebview gerekir)."""
        return bool(getattr(self, "web", None)) and webui.Bridge.available()

    # ------------------------------------------------------------ davranış ---
    def set_state(self, state, seconds=None):
        if self.state in ("work", "organize") and state not in ("work", "organize"):
            self._work_end()
        self.state = state
        self.state_until = time.time() + (seconds if seconds else random.uniform(4, 8))
        self.target = None

    def express(self, name):
        if name == "mutlu":
            self.mood, self.mood_until = "mutlu", time.time() + 4
        elif name == "düşün":
            self.mood, self.mood_until = "düşün", time.time() + 3
        elif name == "uyu":
            self.set_state("sleep", 40)

    def choose_next(self):
        self.set_state("sleep" if time.time() - self.last_interaction > 600 else "idle", 30)

    def update(self):
        now = time.time()
        working = self.state == "work" and (self.busy or self.hands_busy)   # iş sürüyor: yerinden ayrılma
        if self.state not in ("think", "organize") and not working and now > self.state_until:
            self.choose_next()

        if self.state in ("work", "organize") and self.target:
            # imleç işin yapılacağı noktaya kayar: uzaksa hızlı, yaklaştıkça yavaşlayarak (~1 sn)
            dx, dy = self.target[0] - self.x, self.target[1] - self.y
            dist = math.hypot(dx, dy)
            if dist < 3:
                self.x, self.y = self.target
                self.vx = self.vy = 0.0
                if self.state == "work" and self.work_arrived:
                    self.work_arrived.set()
            else:
                step = min(dist, max(2.0, min(60.0, dist * 0.16)))
                k = 0.35                                  # yumuşak kalkış
                self.vx = self.vx * (1 - k) + dx / dist * step * k
                self.vy = self.vy * (1 - k) + dy / dist * step * k
                if math.hypot(self.vx, self.vy) > dist:
                    self.vx, self.vy = dx, dy
        else:
            self.vx *= 0.8
            self.vy *= 0.8
        self.x += self.vx
        self.y += self.vy

        if now > self.next_chatter:
            self.next_chatter = now + random.randint(180, 420)
            if self.config.get("chatter", True) and self.state != "sleep" and not self.busy:
                lines = None
                if self.config.get("screen_access", True) and self.config.get("screen_comments", True):
                    lines = scr.comment_for(*self.last_fg)
                self.say(random.choice(lines if lines and random.random() < 0.6 else IDLE_LINES), 5)

    # ---------------------------------------------------------------- çizim ---
    # Skye bir iş yaparken ekranda kendi imleci görünür (cursors/<stil>, tema rengine boyalı; skye_render.cursor).
    def build_cursor(self):
        c = tk.Toplevel(self.root)
        c.overrideredirect(True)
        c.attributes("-topmost", True)
        c.geometry("1x1+-10+-10")
        self.cursor_win, self.cursor_lw = c, rnd.LayeredWindow(c)
        self.cursor_lw.clear()
        u = _ct.windll.user32
        h = _wt.HWND(self.cursor_lw.hwnd)
        try:
            u.SetWindowDisplayAffinity(h, 0x11)      # ekran görüntülerine girmesin (Skye'ın okuması onu görmesin)
        except Exception:
            pass
        u.GetWindowLongPtrW.restype = u.SetWindowLongPtrW.restype = _ct.c_ssize_t
        u.GetWindowLongPtrW.argtypes = (_wt.HWND, _ct.c_int)
        u.SetWindowLongPtrW.argtypes = (_wt.HWND, _ct.c_int, _ct.c_ssize_t)
        ex = u.GetWindowLongPtrW(h, -20)
        u.SetWindowLongPtrW(h, -20, ex | 0x20 | 0x08000000)   # TRANSPARENT | NOACTIVATE: tıklamalar içinden geçer

    def cursor_kind(self):
        if self.state == "organize":
            return "move"
        if self.state == "work":
            moving = self.target and math.hypot(self.target[0] - self.x, self.target[1] - self.y) > 3
            return "normal" if moving else "link"
        if self.busy or self.state == "think":
            return "busy"
        return "normal"

    def draw(self, alpha=1.0):
        """alpha: son iki mantık adımı arasındaki konum (0..1); imleç ara karelerde de yumuşakça ilerler."""
        if self.hidden:
            return
        px, py = getattr(self, "_prev_xy", (self.x, self.y))
        fx, fy = px + (self.x - px) * alpha, py + (self.y - py) * alpha
        img, (hx, hy) = rnd.cursor(self.cursor_kind(), time.perf_counter())
        x, y = round(fx) - hx, round(fy) - hy
        key = id(img)
        if not self.drawn or self.drawn[0] != key:
            self.cursor_lw.show(img, x, y)
        elif self.drawn[1:] != (x, y):
            self.cursor_lw.move(x, y)
        self.drawn = (key, x, y)

    def set_hidden(self, hidden):
        self.hidden = hidden
        if hidden:
            self.hide_bubble()
            self.cursor_lw.clear()
        self.drawn = None

    # ------------------------------------------------------- konuşma balonu ---
    def build_bubble(self):
        b = tk.Toplevel(self.root)
        b.overrideredirect(True)
        b.attributes("-topmost", True)
        f = tk.Frame(b, bg=BG, cursor="hand2")
        f.pack(fill="both", expand=True)
        f.bind("<Button-1>", lambda e: self.hide_bubble())
        b.geometry("1x1+-10+-10")
        self.bubble, self.bubble_lw = b, rnd.LayeredWindow(b)
        self.bubble_lw.clear()
        self.bubble_drawn = None
        self.bubble_until = 0

    def say(self, text, seconds=None, title=None, _tr=False):
        if not text or self.hidden:
            return
        if not _tr and i18n.LANG == "en":          # İngilizce arayüzde balondaki söz de çevrilir
            i18n.through((text, title), lambda t, ti: self.say(t, seconds, ti, _tr=True), self.later)
            return
        text = rnd.plain(text)            # masaüstü balonunda **, ` gibi işaretler görünmesin
        shown = text if len(text) < 420 else text[:420].rsplit(" ", 1)[0] + " … (devamı sohbette)"
        self.bubble_text, self.bubble_title = shown, title
        dur = seconds or min(22, 3.5 + len(shown) / 13)
        self.bubble_until = time.time() + dur
        self.talk_until = time.time() + min(dur, 1.2 + len(shown) / 22)
        self.bubble_drawn = None

    def hide_bubble(self):
        if self.bubble_until:
            self.bubble_lw.clear()
        self.bubble_until = 0
        self.bubble_drawn = None

    def place_bubble(self):
        if not self.bubble_until:
            return
        if time.time() > self.bubble_until:
            self.hide_bubble()
            return
        img0 = rnd.speech_bubble(self.bubble_text, None, "down", self.bubble_title)
        bw, bh = img0.size
        l, t, r, b = self.area
        cx, top = self.x, self.y                     # imlecin ucu
        bx = int(min(max(cx - bw / 2, l + 4), r - bw - 4))
        tail = "down"
        by = int(top - 6 - bh)
        if by < t:
            tail, by = "up", int(top + 44)
        tail_x = int(cx - bx) // 4 * 4
        key = (self.bubble_text, self.bubble_title, tail_x, tail)
        if not self.bubble_drawn or self.bubble_drawn[0] != key:
            img = rnd.speech_bubble(self.bubble_text, tail_x, tail, self.bubble_title)
            self.bubble.geometry(f"{img.width}x{img.height}+{bx}+{by}")
            self.bubble_lw.show(img, bx, by)
        elif self.bubble_drawn[1:] != (bx, by):
            self.bubble_lw.move(bx, by)
        self.bubble_drawn = (key, bx, by)

    # ---------------------------------------------------- pencere düzenleme ---
    def organize(self, kind="ızgara"):
        if not self.arranger:
            self.notify("Pencere düzenleme sadece Windows'ta çalışıyor.")
            return
        if self.state == "organize":
            return
        try:
            self.org_queue = self.arranger.plan(kind)
        except Exception as e:
            self.notify(f"Pencereleri okuyamadım: {e}")
            return
        if not self.org_queue:
            self.notify("Düzenleyecek açık bir pencere bulamadım.")
            return
        self.org_kind, self.org_done, self.org_failed = kind, 0, []
        self.last_undo = self.arranger
        self._appear()
        self.set_state("organize", 999)
        self.say("Hemen topluyorum!", 2)
        self.root.after(350, self.organize_step)

    def organize_step(self):
        if not self.org_queue:
            msg = f"{self.org_done} pencereyi {LAYOUT_NAMES.get(self.org_kind, '')} dizdim."
            if self.org_failed:
                msg += f" {len(self.org_failed)} tanesine erişemedim (yönetici olarak çalışıyor olabilir)."
            self.finish_organize(msg)
            return
        h, title, rect = self.org_queue.pop(0)
        center = self.arranger.place(h, rect)
        if center:
            self.org_done += 1
            self.target = (center[0], center[1])
        else:
            self.org_failed.append(title)
        self.root.after(320, self.organize_step)

    def organize_icons(self):
        if not self.icon_arranger:
            self.notify("İkon düzenleme sadece Windows'ta çalışıyor.")
            return
        if self.state == "organize":
            return
        try:
            self.icon_queue = self.icon_arranger.plan()
        except Exception as e:
            self.notify(f"{e}.")
            return
        if not self.icon_queue:
            self.notify("Masaüstünde düzenlenecek ikon yok.")
            return
        self.icon_total = len(self.icon_queue)
        self.last_undo = self.icon_arranger
        self._appear()
        self.set_state("organize", 999)
        self.say("Masaüstünü topluyorum!", 2)
        self.root.after(350, self.icon_step)

    def icon_step(self):
        for _ in range(3):
            if not self.icon_queue:
                break
            index, name, pos = self.icon_queue.pop(0)
            try:
                cx, cy = self.icon_arranger.place(index, pos)
                self.target = (cx, cy)
            except Exception:
                pass
        if self.icon_queue:
            self.root.after(110, self.icon_step)
            return
        self.icon_arranger.finish()
        self.finish_organize(f"{self.icon_total} ikonu dizdim: önce sistem ikonları, sonra klasörler, "
                             "kısayollar ve dosyalar; hepsi alfabetik.")

    def finish_organize(self, msg):
        self.set_state("idle", 5)
        self.express("mutlu")
        self.notify(msg + " Beğenmezsen 'geri al' demen yeterli.", 8)

    def undo_organize(self):
        last = self.last_undo
        if last is None or not last.saved:
            self.notify("Geri alınacak bir düzenleme yok.")
            return
        n = last.undo()
        what = "ikonu" if last is self.icon_arranger else "pencereyi"
        self.notify(f"Tamam, {n} {what} eski yerine koydum.")

    # ------------------------------------------------------ öğretilen komutlar ---
    def macro_command(self, mc):
        if mc[0] == "teach":
            name, steps = mc[1], mc[2]
            if act.parse_macro_command(name) or name.lower() in ("dur", "iptal"):
                self.notify("Bu isim olmaz, başka bir isim seç.", 4)
                return
            self.macros.teach(name, steps)
            self.express("mutlu")
            self.chat_line(f"Yeni komut: {name}\n" + "\n".join(f"  {i}. {st}" for i, st in enumerate(steps, 1)),
                           "sys", "Komut öğrendim")
            self.say(f"Öğrendim! '{name}' dediğinde {len(steps)} adımı sırayla yapacağım.", 5)
        elif mc[0] == "remove":
            ok = self.macros.remove(mc[1])
            self.notify(f"'{mc[1]}' komutunu unuttum." if ok else f"'{mc[1]}' diye bir komut bilmiyorum.", 4)
        else:
            items = self.macros.items()
            if not items:
                self.notify("Henüz komut öğretmedin. Örnek: 'oyun modu dediğimde Discord'u aç sonra Steam'i aç'", 7)
                return
            self.chat_line("\n".join(f"{m['name']}:  " + "  →  ".join(m["steps"]) for m in items), "sys",
                           "Öğrettiğin komutlar")
            self.say(f"{len(items)} komut biliyorum; listesi sohbette.", 4)

    def run_macro(self, macro, depth=0):
        if depth > 3:
            self.notify("Komutlar birbirini çok derin çağırıyor, durdum.", 5)
            self.macro_steps = None
            return
        if depth == 0:
            if self.macro_steps is not None:
                self.say("Zaten bir komut çalışıyor. Durdurmak için 'dur' yaz.", 3)
                return
            self.macro_steps = []
            self.macro_name = macro["name"]
            self.say(f"'{macro['name']}' başlıyor!", 2)
            self.chat_line(f"'{macro['name']}' komutu çalışıyor… (durdurmak için 'dur' yaz)", "sys")
        self.macro_steps[0:0] = [(st, depth + 1) for st in macro["steps"]]
        if depth == 0:
            self.root.after(500, self.macro_next)

    def macro_next(self):
        if self.macro_steps is None:
            return
        if not self.macro_steps:
            self.macro_steps = None
            self.express("mutlu")
            self.notify(f"'{self.macro_name}' bitti!", 3)
            return
        step, depth = self.macro_steps.pop(0)
        kind, val = act.parse_step(step)
        if kind == "wait":
            self.root.after(int(val * 1000), self.macro_next)
            return
        if kind == "say":
            self.say(val, 3)
            self.chat_line(val, "bot")
            self.root.after(600, self.macro_next)
            return
        if kind in ("type", "press") and not self.config.get("mouse_access", True):
            self.notify("Klavyeni kullanma iznim kapalı, komutu durdurdum.", 5)
            self.macro_steps = None
            return
        if kind in ("type", "press"):
            self.do_keys(kind, val)
        else:
            sub = self.macros.get(val)
            if sub:
                self.run_macro(sub, depth)
            else:
                try:
                    self.handle(val, depth)
                except Exception as e:
                    self.notify(f"'{val}' adımında sorun çıktı: {e}", 5)
        self.root.after(350, self.macro_wait)

    def macro_wait(self):
        """Önceki adım bitene kadar bekle (tıklama, düzenleme, okuma…)."""
        if self.macro_steps is None:
            return
        if self.busy or self.hands_busy or self.state in ("organize", "think"):
            self.root.after(200, self.macro_wait)
            return
        self.root.after(300, self.macro_next)

    @staticmethod
    def _keys(kind, val):
        if kind == "type":
            act.type_text(val)
        else:
            act.press(val)

    def do_keys(self, kind, val):
        self.hands_busy = True

        def work():
            try:
                self._keys(kind, val)
                err = None
            except Exception as e:
                err = str(e)
            self.later(lambda: (setattr(self, "hands_busy", False),
                                err and self.notify(f"Tuşlara basamadım: {err}", 4)))

        threading.Thread(target=work, daemon=True).start()

    # ------------------------------------------------------ uygulama kaldırma ---
    def uninstall_command(self, kind, name, strict):
        apps = act.find_apps(name)
        if kind == "installed":
            if apps:
                self.notify("Evet, kurulu: " + ", ".join(a["name"] for a in apps[:4]), 6)
            else:
                self.notify(f"'{name}' adında kurulu bir program bulamadım.", 5)
            return True
        if not apps:
            if not strict:
                return False  # belki başka bir şeydi; normal sohbete devam
            self.notify(f"'{name}' adında kurulu bir program bulamadım. Microsoft Store uygulamaysa "
                        "'Yüklü uygulamalar' ayarından kaldırabilirsin; sayfayı açıyorum.", 7)
            act.open_apps_settings()
            return True
        app = apps[0]
        if len(apps) > 1:
            self.chat_line("Bulduklarım: " + ", ".join(a["name"] for a in apps[:5]), "sys")
        self.set_state("think", 999)
        who = f" ({app['publisher']})" if app["publisher"] else ""
        ok = messagebox.askyesno(f"{NAME} — Uygulama kaldırma",
                                 f"{app['name']}{who} bilgisayardan kaldırılsın mı?\n\n"
                                 "Programın kendi kaldırma penceresi açılacak; son onayı orada sen vereceksin.",
                                 parent=self.root, icon="warning", default="no")
        self.set_state("idle", 4)
        if not ok:
            self.notify(f"Tamam, {app['name']} kalıyor.", 3)
            return True
        try:
            act.run_uninstaller(app)
            self.notify(f"{app['name']} için kaldırma penceresini açtım. Gerisini oradan onayla.", 6)
        except Exception as e:
            self.notify(f"Kaldırıcıyı başlatamadım: {e}. 'Yüklü uygulamalar' sayfasını açıyorum.", 6)
            act.open_apps_settings()
        return True

    # ------------------------------------------------------ ekran ve fare ---
    def track_foreground(self):
        """Skye dışında kullanılan son gerçek uygulama penceresini hatırla. Görev çubuğu, masaüstü,
        gizli yardımcı pencereler sayılmaz; hatırlanan pencere kapandıysa/küçüldüyse ekranda en üstteki alınır."""
        try:
            h = scr.user32.GetForegroundWindow()
            if not scr.is_skipped(h, self.my_pid) and scr.is_app_window(h):   # sohbet penceresi de Skye'ın
                self.last_fg_hwnd = h
            elif not scr.is_app_window(self.last_fg_hwnd):
                self.last_fg_hwnd = scr.top_app_window(self.my_pid)
            self.last_fg = scr.window_info(self.last_fg_hwnd) if self.last_fg_hwnd else ("", "")
        except Exception:
            pass

    def later(self, fn):
        """İş parçacığından ana iş parçacığına iş gönder."""
        self.events.put(("call", fn))

    # ------------------------------------------------- sürekli ekran izleme ---
    def _fg_is_me(self):
        try:
            return scr.is_skipped(scr.user32.GetForegroundWindow(), self.my_pid)   # HTML sohbet penceresi dahil
        except Exception:
            return False

    @staticmethod
    def _window_image(hwnd):
        """Pencerenin görüntüsü ve sol üst köşesinin ekran koordinatı (sadece bellekte)."""
        rect = scr.window_rect(hwnd)
        if not rect:
            return None, None
        img, origin = scr.grab()
        x0, y0 = max(0, rect[0] - origin[0]), max(0, rect[1] - origin[1])
        img = img.crop((x0, y0, min(img.width, rect[2] - origin[0]), min(img.height, rect[3] - origin[1])))
        if img.width < 80 or img.height < 60:
            return None, None
        return img, (origin[0] + x0, origin[1] + y0)

    @staticmethod
    def _to_jpeg(img, size=1024):
        img = img.convert("RGB")
        img.thumbnail((size, size))
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=85)
        return buf.getvalue()

    def _window_jpeg(self, hwnd):
        img, _ = self._window_image(hwnd)
        return self._to_jpeg(img) if img else None

    @staticmethod
    def _is_fullscreen(hwnd):
        """Pencere bütün ekranı kaplıyor ve başlık çubuğu yok mu (oyun, tam ekran video)? Uygulamaya özel değil."""
        try:
            u = _ct.windll.user32
            if not hwnd or u.GetWindowLongW(hwnd, -16) & 0x00C00000 == 0x00C00000:   # WS_CAPTION var: normal pencere
                return False
            r = _wt.RECT()
            if not u.GetWindowRect(hwnd, _ct.byref(r)):
                return False

            class _MI(_ct.Structure):
                _fields_ = [("cbSize", _wt.DWORD), ("rcMonitor", _wt.RECT), ("rcWork", _wt.RECT), ("dwFlags", _wt.DWORD)]
            mi = _MI()
            mi.cbSize = _ct.sizeof(_MI)
            if not u.GetMonitorInfoW(u.MonitorFromWindow(hwnd, 2), _ct.byref(mi)):
                return False
            m = mi.rcMonitor
            return r.left <= m.left and r.top <= m.top and r.right >= m.right and r.bottom >= m.bottom
        except Exception:
            return False

    def _free_gpu_if_fullscreen(self, hwnd):
        """Önde 60 sn'den uzun tam ekran bir uygulama varsa dil modelini ekran kartından boşalt (VRAM ona kalsın).
        Sonraki soruda model kendiliğinden yeniden yüklenir."""
        fg = scr.user32.GetForegroundWindow()
        if hwnd and fg == hwnd and self._is_fullscreen(hwnd):
            now = time.time()
            self.full_since = self.full_since or now
            if not self.full_freed and now - self.full_since > 60 and not self.busy:
                self.full_freed = True
                threading.Thread(target=llm.bosalt, daemon=True).start()
            return True
        self.full_since, self.full_freed = None, False
        return False

    def watch_screen(self):
        """Önde olan pencereye arada bir bakıp ne yapıldığını anlar (yerel modelle, ekran hiçbir yere gitmez).
        Varsayılan: pencere başlığından anlar (görüntü modeli çalışmaz). Ayarlarda "screen_watch_vision" açıksa
        ekran görüntüsüne bakar; bu RX 580'de her bakışta ~17 sn ekran kartını tam yükte tutar."""
        if not llm:
            return
        hwnd, (title, exe) = self.last_fg_hwnd, self.last_fg
        if self._free_gpu_if_fullscreen(hwnd):
            return                          # oyun/tam ekran video: ekrana bakıp ekran kartını yorma
        if (self.watch_busy or not self.config.get("screen_access", True)
                or not self.config.get("screen_watch", True)):
            return
        if not hwnd or self._fg_is_me():
            return
        now = time.time()
        key = (hwnd, title)
        if key != self.watch_key:          # yeni pencere/sekme: biraz yerleşsin
            self.watch_key, self.watch_since = key, now
            return
        if now - self.watch_since < WATCH_SETTLE:
            return
        if key == self.activity_key and now - self.activity_at < WATCH_EVERY:
            return
        if self.busy or self.state == "sleep" or now - getattr(self, "last_chat_at", 0) < WATCH_QUIET:
            return
        self.watch_busy = True

        vision = bool(self.config.get("screen_watch_vision", False))

        def work():
            text = None
            try:
                if vision:
                    jpeg = self._window_jpeg(hwnd)
                    if jpeg:
                        text = llm.ekrani_anla(jpeg, title, exe)
                else:
                    text = llm.ekrani_anla_hafif(title, exe)
            except Exception:
                text = None
            self.later(lambda: self._watch_done(key, text))

        threading.Thread(target=work, daemon=True).start()

    def _watch_done(self, key, text):
        self.watch_busy = False
        if not text:
            # model meşguldü ya da göremedi: hemen tekrar deneme
            self.activity_key, self.activity_at = key, time.time() - WATCH_EVERY + 30
            return
        changed = key != self.activity_key
        self.activity, self.activity_key, self.activity_at = text, key, time.time()
        now = time.time()
        if (changed and self.config.get("screen_comments", True) and self.config.get("chatter", True)
                and now - self.watch_talked > WATCH_TALK_GAP and not self.busy and self.state != "sleep"
                and random.random() < 0.5):
            self.watch_talked = now
            self.say(text, 6)

    def screen_command(self, kind, val):
        self.last_interaction = time.time()
        self.track_foreground()
        needs_screen = kind in ("look", "find", "where", "screenshot", "click_text", "last_msgs")
        needs_mouse = kind in ("click_text", "click_here", "scroll", "move")
        if needs_screen and not self.config.get("screen_access", True):
            self.notify("Ekranına bakma iznim kapalı. Ayarlar > Ekran ve fare bölümünden açabilirsin.", 6)
            return
        if needs_mouse and not self.config.get("mouse_access", True):
            self.notify("Fareni kullanma iznim kapalı. Ayarlar > Ekran ve fare bölümünden açabilirsin.", 6)
            return
        if needs_mouse and self.hands_busy:
            self.say("Bir saniye, elim dolu!", 2)
            return
        if kind == "where":
            if (self.activity and self.activity_key == (self.last_fg_hwnd, self.last_fg[0])
                    and time.time() - self.activity_at < 90):
                self.chat_line(self.activity, "bot")
                self.say(self.activity, 6)
                self.express("mutlu")
            else:
                self.look_now()
        elif kind == "look":
            self.look_now()
        elif kind == "last_msgs":
            self.say("Sohbete bakıyorum…", 2)
            self.set_state("think", 999)
            rect = scr.window_rect(self.last_fg_hwnd)
            self.capture(lambda lines: self._last_msgs_done(val, lines, rect), crop=rect)
        elif kind == "find":
            self.say(f"'{val}' arıyorum…", 2)
            self.capture(lambda lines: self._find_done(val, lines))
        elif kind == "screenshot":
            self.capture(None, save=True)
        elif kind == "click_text":
            target, button = val
            self.say(f"'{scr.strip_suffix(target)[0]}' arıyorum…", 2)
            self.hands_busy = True
            self.capture(lambda lines: self._click_found(target, button, lines))
        elif kind == "click_here":
            what = {"left": "tıklayacağım", "double": "çift tıklayacağım", "right": "sağ tıklayacağım"}[val]
            self.countdown(f"3 saniye içinde fareyi istediğin yere götür, oraya {what}.",
                           lambda: (scr.click("left" if val == "double" else val, val == "double"), "Tıkladım!"))
        elif kind == "scroll":
            yon = "yukarı" if val > 0 else "aşağı"
            self.countdown(f"3 saniye içinde fareyi kaydırmak istediğin yere götür, {yon} kaydıracağım.",
                           lambda: (scr.scroll(val), "Kaydırdım!"))
        elif kind == "move":
            self.move_mouse(val)

    def my_rects(self):
        """Skye'ın ekrandaki parçaları (gerçek piksel): okumada yok sayılır. İmleç ekran görüntülerine hiç girmez."""
        return []

    def capture(self, then, save=False, crop=None):
        """Skye'ın pencerelerini bir anlığına gizle, ekranı çek, geri getir; okuma arka planda yapılır."""
        self.hide_bubble()
        exclude = self.my_rects()

        def shoot():
            try:
                if save:
                    path = scr.save_screenshot()
                    img = None
                else:
                    img, origin = scr.grab()
                    if crop:  # sadece istenen pencere
                        x0, y0 = crop[0] - origin[0], crop[1] - origin[1]
                        img = img.crop((max(0, x0), max(0, y0), min(img.width, crop[2] - origin[0]),
                                        min(img.height, crop[3] - origin[1])))
                        origin = (origin[0] + max(0, x0), origin[1] + max(0, y0))
            except Exception as e:
                path, img = None, None
                self.notify(f"Ekranı göremedim: {e}")
            if save:
                if path:
                    self.express("mutlu")
                    self.notify(f"Ekran görüntüsünü kaydettim: Resimler\\Skye\\{path.name}", 6)
                return
            if img is None:
                self.set_state("idle", 4)
                self.hands_busy = False
                return

            def work():
                try:
                    lines = scr.ocr(img, origin, exclude)
                except Exception as e:
                    err = str(e)
                    self.later(lambda: (self.set_state("idle", 4), setattr(self, "hands_busy", False),
                                        self.notify(f"Ekrandaki yazıları okuyamadım: {err}")))
                    return
                self.later(lambda: then(lines))

            threading.Thread(target=work, daemon=True).start()

        self.root.update_idletasks()
        self.root.after(220, shoot)

    def look_now(self, question=None, act=False):
        """'Ekranıma bak': önde olan pencereye bakıp ne yapıldığını tek cümleyle söyler (yazıları dökmez).
        question verilirse ekranla ilgili o soruyu görüntüye ve okunan yazılara bakarak cevaplar.
        act=True: question bir iş isteğidir; ekranda ne olduğu anlaşılıp istek modele (komutlarıyla) gider."""
        self.track_foreground()
        hwnd, (title, exe) = self.last_fg_hwnd, self.last_fg
        if act:
            if not hwnd:
                return False
            request = question
            question = (f"Kullanıcının isteği: \"{request}\". Bu istekte ekranda gördüğünü söylediği şey (oyun, "
                        "video, kişi, uygulama...) bu görüntüde hangisi? SADECE onun adını yaz. "
                        "Görüntüde yoksa SADECE 'YOK' yaz.")
            self._act_request = request
        fallback = (f"Şu an önde {title} var." if title else "Önde bir pencere görmüyorum, masaüstündesin galiba.")
        if not llm or not hwnd:
            if question:
                return False
            self.chat_line(fallback, "bot")
            self.say(fallback, 6)
            return True
        if question:
            fallback = "Şu an ekranına bakamadım, biraz sonra tekrar sorar mısın?"
        self.busy = True
        self.set_state("think", 999)
        self.hide_bubble()
        key = (hwnd, title)
        exclude = self.my_rects()

        def shoot():
            try:
                img, origin = self._window_image(hwnd)
            except Exception:
                img, origin = None, None
            self.say("Bir bakayım…", 60)

            def work():
                text = None
                try:
                    if img is None:
                        pass
                    elif question:
                        # küçük yazıları (isimler vb.) model tek başına okuyamıyor: önce pencerenin kendi
                        # yazılarını (erişilebilirlik) dene, olmazsa ekrandaki yazıları OCR ile oku
                        words = uia.window_text(hwnd) if uia else ""
                        if words.count("\n") < 15:
                            try:
                                words = scr.summary(scr.ocr(img, origin, exclude))
                            except Exception:
                                words = words or ""
                        text = llm.ekran_sor(self._to_jpeg(img), title, exe, question, words)
                    else:
                        text = llm.ekrani_anla(self._to_jpeg(img), title, exe, bekle=True)
                except Exception:
                    text = None
                if act:
                    self.later(lambda: self._act_on_screen(request, text, title))
                    return
                self.later(lambda: self._look_done(key, text, fallback, question))

            threading.Thread(target=work, daemon=True).start()

        self.root.update_idletasks()
        self.root.after(220, shoot)

    def _act_on_screen(self, request, seen, title):
        """Ekranda görüleni isteğe ekleyip modele ver: model [[AC: oyun]] gibi komutlarla işi yapar."""
        self.busy = False
        self.set_state("idle", 2)
        seen = (seen or "").strip()
        if not seen or re.match(r"\W*(yok|hayır)\b", seen.lower()) or re.search(r"görünmüyor|göremiyorum", seen.lower()):
            text = (f"Bahsettiğin şeyi ekranında göremedim (önde '{title}' açık). Adını yazar mısın?" if title
                    else "Bahsettiğin şeyi ekranında göremedim. Adını yazar mısın?")
            self.chat_line(text, "bot")
            self.say(text, 6)
            if llm is not None:
                llm.kaydet(request, text)
            return
        thing = seen.splitlines()[0].strip(" .'\"*")
        self.run_agent(request, note=f"Kullanıcının ekranda kastettiği şey: {thing} (önde açık pencere: '{title}').")

    def _look_done(self, key, text, fallback, question=None):
        self.busy = False
        self.set_state("idle", 4)
        text = text or fallback
        if not question and text != fallback:
            self.activity, self.activity_key, self.activity_at = text, key, time.time()
        self.chat_line(text, "bot")
        self.say(text, 8)
        if text != fallback:
            self.express("mutlu")
            self.screen_followup_until = time.time() + 120

    def _last_msgs_done(self, n, lines, rect):
        self.set_state("idle", 4)
        title = self.last_fg[0] or "pencere"
        msgs = scr.last_messages(lines, n, rect)
        if not msgs:
            self.notify(f"'{title}' içinde okuyabildiğim bir mesaj yok.", 5)
            return
        out = [f"{who}: {text}" if who else text for who, text in msgs]
        if n == 1:
            who, text = msgs[-1]
            short = text if len(text) < 160 else text[:160].rsplit(" ", 1)[0] + "…"
            self.say(f"En son {who} yazmış: \"{short}\"" if who else f"En son yazılan: \"{short}\"", 8)
        else:
            self.say(f"Son {len(msgs)} mesajı sohbete yazdım.", 4)
        self.chat_line("\n".join(out), "sys", f"Son mesajlar — {title}")
        self.express("mutlu")

    def locate(self, target, lines):
        for cand in scr.strip_suffix(target):
            hit = scr.find_text(cand, lines)
            if hit:
                return hit
        return None

    def _find_done(self, target, lines):
        hit = self.locate(target, lines)
        if not hit:
            self.notify(f"Ekranda '{target}' göremedim.", 5)
            return
        x, y, found = hit
        self.fly_near(x, y)
        self.notify(f"Buldum! '{found}' şurada, yanında bekliyorum.", 5)

    def fly_near(self, px, py):
        """Skye'ın imleci noktayı göstersin. (px, py gerçek piksel)"""
        tx, ty = scr.to_logical(px, py)
        self._appear()
        self.set_state("organize", 999)
        self.target = (tx, ty)
        self.root.after(1500, lambda: self.state == "organize" and not self.hands_busy and self.set_state("idle", 5))

    # ------------------------------------------- iş yaparken o yere yürümek ---
    def _act_hook(self, px, py):
        """skye_pc bir işi (tıklama, yazma, pencereye geçme) yapmadan hemen önce çağırır (gerçek piksel).
        Skye oraya yürür; iş, Skye varınca (en çok ~3 sn sonra) yapılır. Ana iş parçacığında asla bekletmez."""
        if threading.current_thread() is threading.main_thread():
            self.walk_to(px, py)
            return
        arrived = threading.Event()
        self.later(lambda: self.walk_to(px, py, arrived))
        arrived.wait(3.0)
        time.sleep(0.12)          # varınca bir an dursun, sonra iş yapılsın

    def walk_to(self, px, py, arrived=None):
        """Skye'ın imleci noktaya kaysın (iş, imleç varınca yapılır)."""
        self._appear()
        if self.state != "work":
            self._capture_exclude(True)
        tx, ty = scr.to_logical(px, py)
        self.set_state("work", 6)
        self.target = (tx, ty)
        self.work_arrived = arrived
        if arrived and math.hypot(tx - self.x, ty - self.y) < 3:
            arrived.set()

    def _work_end(self):
        """İş bitti: Skye yine ekran görüntülerinde görünsün; iş için ortaya çıktıysa biraz sonra gizlensin."""
        if self.work_arrived:
            self.work_arrived.set()
            self.work_arrived = None
        self._capture_exclude(False)
        self._hide_later(8000)

    def _appear(self):
        """Gizliyse bir iş için ortaya çık (iş bitince _hide_later ile yine gizlenir).
        İmleç, kullanıcının imlecinin olduğu yerden yola çıkar."""
        if self.hidden:
            self.x, self.y = self.root.winfo_pointerxy()
            self.vx = self.vy = 0.0
            self._prev_xy = (self.x, self.y)
            self.set_hidden(False)
            self._work_unhid = True

    def _hide_later(self, ms):
        """İş için ortaya çıktıysa, biraz sonra (yeni bir iş başlamadıysa) yine gizlen."""
        if not self._work_unhid:
            return

        def hide():
            if self._work_unhid and self.state not in ("work", "organize") and not self.busy and not self.hands_busy:
                self._work_unhid = False
                self.set_hidden(True)
        self.root.after(ms, hide)

    def _capture_exclude(self, on):
        """İş sırasında Skye ve balonu ekran görüntülerine girmesin (Skye'ın kendi okuması onları
        düğme/yazı sanmasın). Windows 10 2004 ve sonrası; olmazsa sessizce geçer."""
        u = _ct.windll.user32
        for lw in (self.bubble_lw,):
            try:
                u.SetWindowDisplayAffinity(lw.hwnd, 0x11 if on else 0)
            except Exception:
                pass
            # iş sırasında fare Skye'ın içinden geçsin: hedefin önüne denk gelse bile tıklama asıl
            # uygulamaya gitsin (yoksa tıklama Skye'a gider, iş yapılmış sanılır)
            try:
                u.GetWindowLongPtrW.restype = u.SetWindowLongPtrW.restype = _ct.c_ssize_t
                u.SetWindowLongPtrW.argtypes = (_wt.HWND, _ct.c_int, _ct.c_ssize_t)
                ex = u.GetWindowLongPtrW(_wt.HWND(lw.hwnd), -20)
                u.SetWindowLongPtrW(_wt.HWND(lw.hwnd), -20, (ex | 0x20) if on else (ex & ~0x20))
            except Exception:
                pass

    def _click_found(self, target, button, lines):
        hit = self.locate(target, lines)
        if not hit:
            self.hands_busy = False
            self.notify(f"Ekranda '{scr.strip_suffix(target)[0]}' göremedim. Pencere başka bir şeyin "
                        "altında kalmış olabilir.", 6)
            return
        px, py, found = hit
        lx, ly = scr.to_logical(px, py)
        self.fly_near(px, py)
        self.say(f"'{found}' buldum, tıklıyorum!", 2)

        def go():
            self.hide_bubble()
            self.root.update_idletasks()

            def work():
                try:
                    scr.glide(px, py)
                    if scr.window_pid_at(px, py) == self.my_pid:
                        msg = "Hedefin önünde kendi pencerem var, tıklamadım."
                    else:
                        scr.click("left" if button == "double" else button, button == "double")
                        msg = None
                except scr.Interrupted:
                    msg = "Tamam, fare sende!"
                verb = {"double": "çift tıkladım", "right": "sağ tıkladım"}.get(button, "tıkladım")
                self.later(lambda: self._hands_done(msg or f"'{found}' yazısına {verb}."))

            threading.Thread(target=work, daemon=True).start()

        self.root.after(900, go)

    def _hands_done(self, msg):
        self.hands_busy = False
        if self.state in ("organize", "work"):
            self.set_state("idle", 5)
        self.express("mutlu")
        self.chat_line(msg, "sys")
        self.say(msg, 3)

    def countdown(self, intro, action):
        """Kullanıcıya fareyi yerleştirmesi için süre ver, sonra işi yap."""
        self.hands_busy = True
        self.say(intro, 3)
        self.chat_line(intro, "sys")

        def tick(n):
            if n:
                self.say(f"{n}…", 1)
                self.root.after(1000, lambda: tick(n - 1))
                return

            def work():
                try:
                    msg = action()[1]
                except Exception as e:
                    msg = f"Yapamadım: {e}"
                self.later(lambda: self._hands_done(msg))

            threading.Thread(target=work, daemon=True).start()

        self.root.after(1500, lambda: tick(3))

    def move_mouse(self, where):
        l, t, r, b = scr.screen_rect()
        if where == "center":
            x, y, msg = (l + r) // 2, (t + b) // 2, "Fareyi ekranın ortasına getirdim."
        elif where == "skye":
            x, y = scr.to_physical(self.x, self.y)
            msg = "Fare yanımda!"
        else:
            side, vert = where.split("-")
            x = l + 40 if side == "sol" else r - 40
            y = t + 40 if vert == "üst" else b - 40
            msg = f"Fareyi {side} {vert} köşeye götürdüm."
        self.hands_busy = True

        def work():
            try:
                scr.glide(x, y, 0.6)
                m = msg
            except scr.Interrupted:
                m = "Tamam, fare sende!"
            self.later(lambda: self._hands_done(m))

        threading.Thread(target=work, daemon=True).start()

    # ------------------------------------------------------------ yetenekler ---
    def notify(self, text, seconds=None, title=None):
        """Hem balonda göster hem sohbete not düş."""
        self.say(text, seconds, title)
        self.chat_line(text, "sys" if not title else "sys", title)

    def show_system(self):
        self.say("Bir bakayım...", 2)
        threading.Thread(target=lambda: self.events.put(("status", feat.system_status())), daemon=True).start()

    def show_reminders(self):
        self.notify(self.reminders.describe(), 8, "Hatırlatmalar")

    def add_reminder(self, due, text):
        self.reminders.add(due, text)
        when = datetime.fromtimestamp(due)
        day = "" if when.date() == datetime.now().date() else "yarın "
        self.chat_line(f"Hatırlatma kuruldu: {day}{when:%H:%M} — {text}", "sys")
        return when

    def web_search(self, engine, query, learn):
        """Tarayıcıda arama yapar; 'öğren' istendiyse sonuç sayfasını okuyup öğrendiğini anlatır."""
        if query is None:
            query = random.choice(feat.RANDOM_TOPICS)
            self.chat_line(f"Ne arayacağımı ben seçtim: \"{query}\"", "sys")
        try:
            webbrowser.open(feat.search_url(engine, query))
        except Exception as e:
            self.notify(f"Tarayıcıyı açamadım: {e}", 5)
            return
        where = ({"vikipedi": "Vikipedi'de", "wikipedia": "Vikipedi'de", "google": "Google'da", "internet": "Google'da"}
                 .get(engine) or f"{engine[:1].upper() + engine[1:]} sitesinde")
        self.last_search = (query, time.time())
        if not (learn and llm and uia and self.config.get("screen_access", True)):
            text = f"{where} \"{query}\" diye aradım."
            self.chat_line(text, "bot")
            self.say(text, 4)
            self.express("mutlu")
            return
        self.say(f"{where} \"{query}\" diye arıyorum, sonuçları okuyup öğreneceğim…", 30)
        self.learn_from_page(query, wait=3)

    def learn_from_page(self, query, wait=0):
        """Tarayıcıda açık arama sonuçlarını okuyup öğrendiklerini anlatır."""
        if not (llm and uia):
            return False
        self.busy = True
        self.set_state("think", 999)

        def work():
            time.sleep(wait)            # sayfa yüklensin
            page, word = "", feat.norm(query.split()[0])
            for _ in range(5):
                h = scr.top_app_window(self.my_pid)
                title = scr.window_info(h)[0] if h else ""
                if h and word in feat.norm(title):
                    text = uia.window_text(h, max_items=700)
                    # tarayıcının kendi menü/yer işareti yazılarını at: sayfa başlığından sonrası sayfanın içi
                    tab = title.rsplit(" - ", 1)[0]
                    if tab in text:
                        text = text[text.rfind(tab):]
                    if text.count("\n") > len(page.split("\n")):
                        page = text
                    if page.count("\n") > 50:
                        break
                time.sleep(2)
            text = llm.ozetle(page, query) if page else None
            self.later(lambda: finish(text))

        def finish(text):
            self.busy = False
            self.set_state("idle", 4)
            text = text or "Sonuç sayfasını okuyamadım. Tarayıcıda arama sayfası önde açık mı?"
            self.chat_line(text, "bot")
            self.say(text, 10)
            self.express("mutlu")

        threading.Thread(target=work, daemon=True).start()
        return True

    def close_thing(self, msg, name, record=True):
        """'chrome'u kapat', 'google kapat': gerçekten kapatır ve sonucu doğru söyler."""
        name = re.sub(r"^(şu|bu|bana|lütfen)\s+", "", name).strip()
        also = []
        try:   # kurulu programın görünen adı ve exe adı ('lol' -> League of Legends): pencereyi onlarla da tanı
            t = feat.find_target(name, "app")
            # tarayıcıda o adda bir sekme açıksa site demektir ("google kapat"): tarayıcının kendisini kapatma
            tab_open = any(exe in scr.browsers() and feat.norm(name) in feat.norm(title)
                           for _, title, exe in scr.app_windows(self.my_pid))
            if t and t[0] == "app" and not tab_open:
                also = [t[1]] + ([Path(t[2]).stem] if t[2].lower().endswith((".exe", ".lnk")) else [])
        except Exception:
            pass
        try:
            kind, titles = scr.close_app(name, self.my_pid, also)
        except Exception as e:
            kind, titles = None, []
            self.notify(f"Kapatırken sorun çıktı: {e}", 4)
        try:   # "görev yöneticisini" -> "Görev Yöneticisi" (mesajda düzgün ad)
            t = feat.find_target(name)
            if (t and t[0] == "app" and t[1].lower().startswith(name.lower()[:4])
                    and len(t[1]) <= len(name) + 3):   # "google" -> "Google Chrome" olmasın (o bir sekme)
                name = t[1]
        except Exception:
            pass

        def report():
            if not titles:
                text = f"Açık bir '{name}' bulamadım, o yüzden bir şey kapatmadım."
            else:
                still = {t for _, t, _ in scr.app_windows(self.my_pid)}
                left = [t for t in titles if t in still]
                what = "sekmesini" if kind == "tab" else "penceresini" if len(titles) == 1 else f"{len(titles)} penceresini"
                if kind == "tab":
                    text = f"'{name}' {what} kapattım."
                elif not left:
                    text = f"'{name}' {what} kapattım."
                elif len(left) == len(titles):
                    text = (f"'{name}' kapanmadı. Ya kaydedilmemiş bir şey için soru soruyor ya da kapatmak için "
                            f"yönetici izni gerekiyor (Görev Yöneticisi gibi).")
                else:
                    text = f"'{name}' pencerelerinin bir kısmını kapattım, {len(left)} tanesi açık kaldı."
            self.chat_line(text, "bot")
            self.say(text, 5)
            if llm is not None:
                if record:
                    llm.kaydet(msg, text)
                if titles:
                    llm.eylem_sonucu(text)
        self.root.after(1500, report)

    def run_agent(self, goal, note=None):
        """Açık bir uygulamanın içinde iş yap (tıkla/yaz/tuş). Hangi uygulama olursa olsun aynı yol."""
        if agent_mod is None or llm is None:
            text = "Uygulamaların içinde iş yapamıyorum: erişilebilirlik ya da dil modeli yok."
            self.chat_line(text, "bot")
            self.say(text, 5)
            return
        if getattr(self, "agent", None) is not None:
            self.chat_line("Şu an başka bir iş yapıyorum, bitince söylerim.", "bot")
            return
        self.busy = True
        self.set_state("think", 999)
        self.say("Hallediyorum…", 120)
        # sohbet penceresi hedef uygulamanın üstünü kapatmasın: iş bitene kadar gizle
        self._hide_own_windows()
        self.app_ctx_until = time.time() + 300

        def step(text):
            self.later(lambda: (self.chat_line(f"→ {text}", "sys"), self.say(text + "…", 60)))

        def done(ok, text, steps):
            ag = self.agent
            try:   # bir sonraki istekte "hangi uygulama, kime" hatırlansın
                app = ag.prepared[1] if ag is not None and ag.prepared else None
                if app and (ok or ag.sent_to or steps):
                    feat.remember_task(app, ag.sent_to)
            except Exception:
                pass
            try:   # "bunun nasıl yapıldığını araştır" denince hangi iş olduğu bilinsin
                app_n = ag.prepared[1] if ag is not None and ag.prepared else None
                if app_n:
                    self.last_task = (app_n, goal, ok, time.time())
            except Exception:
                pass
            miss = (getattr(ag, "missing_person", None), list(getattr(ag, "person_choices", []) or [])) \
                if ag is not None and not ok else (None, [])
            ren = getattr(ag, "renamed", None) if ag is not None and ok else None
            if ren:   # eski takma ad ('naz' -> 'meow') kişiyi artık bulmuyor: söylenen ad doğrudan görünüyor
                try:
                    old, said = ren
                    keys = [k for k, v in feat.load_aliases().items() if feat.fold(v) == feat.fold(old)]
                    feat.remove_aliases([k for k in keys if feat.fold(k) == feat.fold(said)])
                    others = [k for k in keys if feat.fold(k) != feat.fold(said)]
                    if others:                       # 'aşkım' da aynı kişiydi: artık yeni adına gitsin
                        feat.add_aliases(others, said)
                    self.later(lambda: self.chat_line(
                        f"→ '{old}' artık görünmüyordu, '{said}' adıyla buldum; bundan sonra '{said}' diye arayacağım",
                        "sys"))
                except Exception:
                    pass
            self.later(lambda: self._agent_done(goal, ok, text, steps, miss))

        real = feat.apply_aliases(goal)          # "naza selam yaz" -> "meow'a selam yaz"
        if real != goal:
            note = ((note + " ") if note else "") + f"(Takma adlar çözüldü; asıl istek: '{goal}'.)"
        try:   # "steamden bul ve selam yaz": kişi söylenmemiş, az önceki görevin kişisi
            real, who = feat.fill_followup(real, agent_mod.rule_plan)
            if who:
                self.chat_line(f"→ Az önceki kişi: {who}", "sys")
            app_t = feat.app_in_text(real)
            feat.remember_target(app_t[1] if app_t else None, feat._plan_person(agent_mod.rule_plan(real)))
        except Exception:
            pass
        rules = feat.rules_for(real)            # kullanıcının öğrettiği iş kuralları ("önce arkadaş listesini bul")
        if rules:
            note = ((note + "\n") if note else "") + "Kullanıcının kuralları (mutlaka uy):\n" + "\n".join(
                f"- '{r['when']}' gibi bir işte: {r['do']}" for r in rules)
        self.agent = agent_mod.Agent(real, note, self.my_pid, step, done, self.my_rects)   # Skye yer değiştirir: güncel sorulsun
        self.agent.rules = rules
        try:   # takma ad eskimişse ajan söylenen adı da denesin ('naz' -> 'meow' ama kişi artık 'Naz')
            self.agent.person_alts = feat.alias_keys_in(goal)
        except Exception:
            pass
        self.agent.start()

    def account_login(self, msg):
        """Mesaj kayıtlı bir hesapla giriş isteğiyse girişi başlat. İşlendiyse True."""
        try:
            import skye_accounts
            hit = skye_accounts.bul(msg, llm.hesap_sec if llm is not None else None)
        except Exception:
            return False
        if not hit:
            return False

        def reply(text):
            self.chat_line(text, "bot")
            self.say(text, 6)
            if llm is not None:
                llm.kaydet(msg, text)

        if hit[0] == "çok":
            reply("Bu adla birden çok hesap var, hangisi? " +
                  ", ".join(f"{h['label']} ({h['app']})" for h in hit[1]) + ". Uygulamanın adını da söyler misin?")
            return True
        account, app = hit
        self._start_login(msg, app, account, reply)
        return True

    # modelin bilgisayarda yapmadığı bir işi yapmış gibi anlatması: "Adnan'ı aradım", "mesajı gönderdim"
    CLAIMED_ACT = re.compile(r"(?i)\b(ara|gönder|tıkla|aç|yolla|ilet|kapat|sil|ekle|kaydet|indir|yükle|başlat|"
                             r"oynat|seç|bas|temizle)(dı|di|du|dü|tı|ti|tu|tü)m\b|\b(giriş|çıkış|mesaj)\w*\s+(yaptım|attım)\b|"
                             # "temizliyorum", "siliyorum", "gönderiyorum": şimdi yapıyormuş gibi
                             r"\b(temizl|sil|gönder|yoll|kapat|açı|tıkl|arı|indir|yükl|kayded|başlat|oynat|kur)"
                             r"(ıyor|iyor|uyor|üyor|yor)(um|uz)\b")
    # "sohbeti temizle", "sohbet geçmişini sil", "mesajları sil" (harfleri sadeleştirilmiş metinde)
    CLEAR_ASK = re.compile(r"^(bu |su )?(sohbet\w*|konusma\w*|chat\w*|mesajlar\w*)( gecmis\w*)?\s+"
                           r"(temizle|sil|sifirla|bosalt)\w*( lutfen)?\W*$")

    # ------------------------------------------------- arayüz komutları (modele gitmez, anında) ---
    def parse_ui(self, msg):
        """Skye'ın kendi arayüzüyle ilgili komut: (tür, değer) ya da None. Harfleri sadeleştirilmiş metinde bakılır."""
        p = self._plain(msg).strip(" .!?")
        p = re.sub(r"\s+(lutfen|hemen|simdi)$", "", p)
        n = feat.norm(msg).strip(" .!?")
        # soru ("mod nasıl değiştirilir?", "renk neden değişti") komut değildir
        if msg.strip().endswith("?") or re.search(r"\b(nasil|neden|niye|nedir|ne zaman|nerede|nereden)\b", p):
            return None
        do = r"(yap|yapar misin|yapsana|ac|acar misin|gec|gecer misin|getir|ol|olsun|degistir|kullan)"
        # "sohbeti sil": sohbetin kendisi; "sohbeti temizle / mesajları sil / geçmişini sil": sadece içi
        if re.fullmatch(r"(bu |su )?(sohbet|konusma|chat)(i|imizi|ini)? (sil|kaldir|yok et)\w*", p):
            return ("delete", None)
        if self.CLEAR_ASK.search(p):
            return ("clear", None)
        if re.fullmatch(r"(yeni (bir )?(sohbet|konusma|chat)( (ac|baslat|olustur|basla)\w*)?|"
                        r"(sohbet|konusma)(i|yi)? (yeniden|bastan) baslat\w*)", p):
            return ("new", None)
        m = re.search(r"^(?:bu\s+)?(?:sohbet|konuşma|konusma)\w*\s+(?:adını|adini|ismini|başlığını|basligini)\s+"
                      r"['\"“]?(.+?)['\"”]?\s+(?:yap|koy|olsun|olarak\s+\S+|diye\s+\S+)\w*$", msg.strip(" .!?"), re.I)
        if m:
            return ("rename", chats.cap_tr(m.group(1).strip()))
        if re.search(r"\b(istekler|gorevler)\w*", p) and re.search(r"\b(ac|git|gec|goster|don)\w*$", p):
            return ("tasks", None)
        if re.fullmatch(r"(ayarlar\w*|ayar sayfas\w*) (ac|git|goster|gec)\w*|ayarlar", p):
            return ("page", "settings")
        if re.fullmatch(r"(ogrendiklerim\w*|ogrendiklerin\w*|ogrendigin\w*) (ac|git|goster|gec)\w*", p):
            return ("page", "knowledge")
        if re.fullmatch(r"sohbete (don|gec|git)\w*", p):
            return ("page", "chat")
        # kenar çubuğu
        if re.search(r"(kenar cubu|yan (cubuk|panel|liste)|sidebar|sohbet listesi)", p):
            if re.search(r"(daralt|kucult|gizle|kapat|sakla|kucuk)", p):
                return ("side", True)
            if re.search(r"(genislet|buyut|ac|goster|buyuk)", p):
                return ("side", False)
        # ölçek / yazı boyu
        if re.search(r"(olce[kg]|yakinlas|uzaklas|zoom|yazi\w* (boyut|buyukl)|yazilari|yaziyi|arayuz\w*|pencereyi|sohbeti)", p) \
                and re.search(r"(buyut|buyusun|kucult|kucuksun|sifirla|normal|%|yuzde|\d)", p):
            pct = re.search(r"(?:%|yuzde)\s*(\d{2,3})|(\d{2,3})\s*%", p)
            if pct:
                return ("zoom", int(pct.group(1) or pct.group(2)) / 100)
            if re.search(r"(sifirla|normal)", p):
                return ("zoom", 1.0)
            return ("zoom", "+" if re.search(r"(buyut|buyusun|yakinlas)", p) else "-")
        # tema: gece/gündüz, stil, renk (sadece tema/renk/mod/stil sözcüğü varsa)
        if re.search(r"\b(tema|temay|temas|renk|rengi|mod|modu|moda|stil|gorunum|karanlik|aydinlik|koyu)\w*", p):
            style, rest = rnd.style_in(p)            # "dark aero" bir stil: içindeki "dark" gece demek değil
            night = True if re.search(r"(gece|karanlik|koyu|dark)", rest) else \
                False if re.search(r"(gunduz|aydinlik|acik tema|acik mod|light)", rest) else None
            accent = next((v for k, v in rnd.ACCENTS.items() if re.search(r"\b" + feat.fold(k), p)), None)
            if night is not None or style or accent:
                return ("theme", (accent, night, style))
            # "rengi değiştir", "temayı değiştir", "modu değiştir": hangisi olduğunu sor / gece-gündüz çevir
            if re.search(r"(degistir|degissin|baska|farkli|ayarla|sec)\w*", p):
                if re.search(r"\b(mod|modu)\b", p):
                    return ("theme", (None, not self.config.get("night", False), None))
                return ("pick", "color" if re.search(r"\b(renk|rengi)", p) else "style")
        return None

    def parse_pick(self, msg):
        """'rengi değiştir' sorusuna verilen kısa cevap: 'pembe', 'xp', 'gece' -> (accent, night, style) ya da None."""
        p = self._plain(msg).strip(" .!?")
        if len(p.split()) > 4:
            return None
        style, rest = rnd.style_in(p)
        night = True if re.search(r"(gece|karanlik|koyu)", rest) else \
            False if re.search(r"(gunduz|aydinlik)", rest) else None
        accent = next((v for k, v in rnd.ACCENTS.items() if re.search(r"\b" + feat.fold(k), p)), None)
        return (accent, night, style) if (night is not None or style or accent) else None

    def ui_command(self, msg):
        """Arayüz komutunu hemen yap (dil modeline gitmez). İşlendiyse True."""
        cmd = self.parse_ui(msg)
        if not cmd:
            return False
        kind, val = cmd
        web = getattr(self, "web", None)

        def reply(text):
            self.chat_line(text, "bot")
            self.say(text, 4)

        def ui(act, value=None):
            if web:
                web.emit({"t": "ui", "act": act, "value": value})
        if kind == "clear":
            reply("Bu sohbetin bütün mesajları silinecek, geri alınamaz. Sileyim mi? (evet / hayır)")
            self.offer = ("clear", self.cur_chat["id"], time.time())
        elif kind == "delete":
            if self.cur_chat.get("pinned"):
                reply("İstekler ve Görevler sohbeti kalıcıdır, silinemez. İstersen 'sohbeti temizle' de.")
            else:
                reply(f"'{self.cur_chat.get('title', 'Bu sohbet')}' sohbeti tamamen silinecek, geri alınamaz. "
                      f"Sileyim mi? (evet / hayır)")
                self.offer = ("delete", self.cur_chat["id"], time.time())
        elif kind == "new":
            self._req_t0 = None
            self.new_chat()
        elif kind == "rename":
            if self.cur_chat.get("pinned"):
                reply("Bu sohbetin adı değiştirilemez.")
            else:
                self.rename_chat(self.cur_chat["id"], val)
                reply(f"Sohbetin adını '{val}' yaptım.")
        elif kind == "tasks":
            self._req_t0 = None
            chats.save(self.cur_chat)
            self._switch_now(chats.tasks_chat())
        elif kind == "page":
            self._req_t0 = None
            ui("page", val)
        elif kind == "side":
            ui("side", val)
            reply("Kenar çubuğunu daralttım." if val else "Kenar çubuğunu genişlettim.")
        elif kind == "zoom":
            ui("zoom", val)
            reply("Ölçeği sıfırladım." if val == 1.0 else "Yazıları büyüttüm." if val == "+" else
                  "Yazıları küçülttüm." if val == "-" else f"Ölçeği %{round(val * 100)} yaptım.")
        elif kind == "pick":
            names = ", ".join(rnd.ACCENTS) if val == "color" else ", ".join(rnd.STYLES.values()) + " (ya da gece / gündüz)"
            reply(("Hangi renk olsun? " if val == "color" else "Hangi stil olsun? ") + names)
            self.offer = ("pick", val, time.time())
        elif kind == "theme":
            self.ui_apply_theme(*val)
        return True

    def ui_apply_theme(self, accent, night, style):
        self.set_theme(accent or self.config.get("accent", "#4a90ff"), night, style)
        parts = ([("gece" if night else "gündüz") + " modu"] if night is not None else []) + \
                ([rnd.STYLES[style] + " stili"] if style else []) + \
                ([next(k for k, v in rnd.ACCENTS.items() if v == accent).lower() + " renk"] if accent else [])
        text = "Tamam: " + ", ".join(parts) + "."
        self.chat_line(text, "bot")
        self.say(text, 4)

    def clear_current_chat(self):
        """O anki sohbetin mesajlarını ve modelin o sohbetteki hafızasını sil (sohbetin kendisi kalır)."""
        c = self.cur_chat
        c["lines"], c["llm"] = [], []
        if llm is not None:
            llm.gecmisi_ayarla([])
        chats.save(c)
        self._req_t0 = None
        web = getattr(self, "web", None)
        if web:
            try:
                web.emit({"t": "reset", "state": web.state()})
            except Exception:
                pass
        self.say("Sohbeti temizledim.", 4)
        self.express("mutlu")

    # harfleri sadeleştirilmiş metinde aranır (ç->c, ı->i ...): "cıkış", "cikis" de anlaşılsın
    SIGNOUT_ASK = re.compile(r"\b(hesa[pb]\w*|oturum\w*|profil\w*)\s+(\w+\s+)?(cik\b|cikis|kapat)|"
                             r"\b(cikis yap|log ?out|sign ?out|oturumu kapat)\b")

    @staticmethod
    def _plain(text):
        return feat.norm(text).translate(str.maketrans("çğıöşüâî", "cgiosuai")).replace("\u0307", "")

    def learn_app(self, name, then, only=None):
        """Bilgisayarda bulunamayan adı internetten öğren (arka planda), sonra then(found|None).
        Önce bilgisayardaki bir programla eşleştirilir; olmazsa adı o olan bir web sitesi aranır.
        only='app' / 'site': sadece o tür."""
        tried = self.__dict__.setdefault("_learn_tried", {})
        if time.time() - tried.get(name, 0) < 600:      # az önce bakıldı: tekrar arama (döngü de olmasın)
            then(None)
            return
        tried[name] = time.time()
        self.chat_line(f"→ '{name}' adında bir program ya da site bilmiyorum, internetten bakıyorum", "sys")
        self.say("İnternetten bakıyorum…", 30)

        def work():
            found, learned = None, None
            try:
                import skye_web
                if only != "site":
                    found, learned = feat.learn_app_name(name, skye_web.uygulama_ipuclari)
                if not found and only != "app":
                    url = skye_web.site_adresi(name)
                    if url:
                        feat.save_site(name, url)
                        found, learned = ("site", name[:1].upper() + name[1:], url), url
            except Exception:
                pass
            self.later(lambda: (self.chat_line(f"→ '{name}' = {found[1] if found[0] == 'app' else found[2]} "
                                               f"(internetten öğrendim, hatırlayacağım)", "sys")
                                if learned else None, then(found)))
        threading.Thread(target=work, daemon=True).start()

    def _start_login(self, msg, app, account, reply):
        """Giriş (account verilirse) ya da sadece çıkış (account=None) işini başlat."""
        if not self.config.get("mouse_access", True):
            reply("Klavyeni kullanma iznim kapalı. Ayarlar > Ekran ve fare bölümünden açabilirsin.")
            return True
        if agent_mod is None:
            reply("Uygulamaların içinde iş yapamıyorum: erişilebilirlik yok.")
            return True
        if getattr(self, "agent", None) is not None:
            reply("Şu an başka bir iş yapıyorum, bitince söylerim.")
            return True
        self.busy = True
        self.set_state("think", 999)
        self.say("Giriş yapıyorum…" if account else "Çıkış yapıyorum…", 120)
        if account:     # sohbette de görünsün: hangi kayıtlı hesap kullanılıyor (şifre değil)
            self.chat_line(f"→ Kayıtlı '{account['label']}' hesabıyla ({account['user']}) giriş yapıyorum", "sys")
        self._hide_own_windows()

        def step(text):
            self.later(lambda: (self.chat_line(f"→ {text}", "sys"), self.say(text + "…", 60)))

        def done(ok, text, steps):
            self.later(lambda: self._agent_done(msg, ok, text, steps))

        self.agent = agent_mod.LoginAgent(app, account, self.my_pid, step, done, self.my_rects)
        self.agent.start()
        return True

    def _hide_own_windows(self):
        """Uygulama içi iş başlarken Skye'ın sohbet penceresini küçült: hedef uygulamanın üstünü
        kapatmasın, tıklamalar yanlış pencereye gitmesin."""
        self._agent_min = []
        try:
            for h, _, _ in scr.app_windows():
                if scr.is_skipped(h, self.my_pid) and scr.window_pid(h) != self.my_pid \
                        and not scr.user32.IsIconic(h):
                    # pencerenin kendi küçült düğmesi gibi (WM_SYSCOMMAND): ShowWindow ile küçültülüp geri getirilen
                    # WebView2 içeriği yeniden çizilmiyor, pencere boş kalıyordu
                    scr.user32.PostMessageW(h, 0x0112, 0xF020, 0)      # SC_MINIMIZE
                    self._agent_min.append(h)
        except Exception:
            pass

    def _restore_own_windows(self):
        for h in getattr(self, "_agent_min", []):
            try:
                if scr.user32.IsWindow(h) and scr.user32.IsIconic(h):
                    scr.user32.PostMessageW(h, 0x0112, 0xF120, 0)  # SC_RESTORE
            except Exception:
                pass
        self._agent_min = []

    def _agent_done(self, goal, ok, text, steps, miss=(None, [])):
        self.last_action_ok = ok          # başarısız iş "tekrar dene" denince gerçekten yeniden denensin
        self.agent = None
        self.busy = False
        self.set_state("idle", 4)
        self._restore_own_windows()
        if ok:
            msg = f"Bitti: {text}"
        elif steps:
            msg = f"İşi tamamlayamadım: {text} (Yaptıklarım: {', '.join(steps)}.)"
        else:
            msg = f"Yapamadım: {text}"
        self.chat_line(msg, "bot")
        self.say(msg, 7)
        self.express("mutlu" if ok else "üzgün")
        llm.kaydet(goal, msg)
        if steps:
            llm.eylem_sonucu(f"'{goal}' için şunlar gerçekten yapıldı: {', '.join(steps)}. Sonuç: {msg}")
        if not ok and miss and miss[0]:
            self._ask_person(goal, miss[0], miss[1])

    def _ask_person(self, goal, old, choices):
        """Mesaj gidecek kişi bulunamadı: şimdiki adını sor (adı değişmiş ya da takma adı eskimiş olabilir).
        Cevap takma ad olarak kaydedilir ve iş tekrar denenir (handle -> offer 'person')."""
        said = [k for k, v in feat.load_aliases().items() if feat.fold(v) == feat.fold(old)]
        who = f"'{said[0]}' dediğin kişiyi '{old}' diye biliyordum" if said else f"'{old}' diye birini aradım"
        if len(choices) == 1:
            q = f"{who}. Listede '{choices[0]}' var, onu mu kastettin? (evet / doğru adını yaz)"
        elif choices:
            q = (f"{who}, birden çok benzer ad var: " + ", ".join(f"{i}) {c}" for i, c in enumerate(choices, 1))
                 + ". Hangisi? (numarasını ya da adını yaz)")
        else:
            q = (f"{who} ama bulamadım; adı değişmiş ya da listede görünmüyor olabilir. "
                 f"Şu an nasıl görünüyor? Adını yazarsan hatırlarım ve tekrar denerim.")
        self.chat_line(q, "bot")
        self.say(q, 10)
        self.offer = ("person", {"goal": goal, "old": old, "said": said, "choices": choices}, time.time())

    def _answer_person(self, data, msg, t):
        """'person' sorusuna gelen cevap. İşlendiyse True (cevap değilse normal mesaj gibi işlensin)."""
        choices = data["choices"]
        if re.fullmatch(r"(hayır|hayir|yok|vazgeç|vazgec|iptal|boşver|bosver|gerek yok)\W*", t):
            self.chat_line("Tamam, vazgeçtim; mesajı göndermedim.", "bot")
            return True
        new = None
        if choices:
            yes = re.fullmatch(r"(evet|evt|he|aynen|doğru|dogru|o|odur|evet o|tamam|olur)\W*", t)
            num = re.fullmatch(r"\W*(\d)\W*(\.|'?(ci|cı|cu|cü|nci|ncı|ncu|ncü|si|sı|su|sü))?\W*", t)
            if yes and len(choices) == 1:
                new = choices[0]
            elif num and 1 <= int(num.group(1)) <= len(choices):
                new = choices[int(num.group(1)) - 1]
            else:
                hit = [c for c in choices if feat.fold(c).startswith(feat.fold(msg)) and len(feat.fold(msg)) >= 2]
                new = hit[0] if len(hit) == 1 else None
        if not new and re.fullmatch(r"(bilmiyorum|bilmem|emin değilim|emin degilim|unuttum|hatırlamıyorum)\W*", t):
            self.chat_line("Tamam, mesajı göndermedim. Adını öğrenince söylersen tekrar denerim.", "bot")
            return True
        if not new and re.fullmatch(r"(evet|evt|hayır|tamam|olur|he|aynen)\W*", t):
            return False                         # seçenek yokken 'evet' bir ad değil
        if not new and len(msg.split()) > 3:
            # uzun cevap: "meow değil artık ismini Naz yaptım ve ..." -> 'Naz'
            new = feat.new_name_in(msg)
        if not new:
            # serbest cevap: yeni ad ('nazaskim!!', "adı artık nazaskim oldu")
            v = re.sub(r"(?i)\b(adı|adi|ismi|artık|artik|şimdi|simdi|oldu|olarak|diye|görünüyor|gorunuyor|"
                       r"yazıyor|yaziyor|geçiyor|geciyor|değişti|degisti)\b", " ", msg)
            v = re.sub(r"\s+", " ", v).strip(" \"'“”‘’.,:")
            if not v or len(v) > 40 or len(v.split()) > 3 or re.search(r"[?]$", msg.strip()):
                return False                     # soruya cevap değil: normal mesaj gibi işlensin
            new = v
        keys = data["said"] or [data["old"]]
        same = [k for k in keys if feat.fold(k) == feat.fold(new)]
        feat.remove_aliases(same)            # 'naz' -> 'Naz': takma ada gerek yok, eskisi silinsin
        if [k for k in keys if k not in same]:
            feat.add_aliases([k for k in keys if k not in same], new)
        text = (f"Tamam, artık '{new}' diye arayacağım. Tekrar deniyorum." if same else
                f"Tamam, bundan sonra '{keys[0]}' deyince '{new}' kişisini anlayacağım. Tekrar deniyorum.")
        self.chat_line(text, "bot")
        self.say(text, 5)
        self.run_agent(data["goal"])
        return True

    # ------------------------------------------------- sürücü, klasör ve dosyalar ---
    fs_cwd, fs_time = None, 0.0     # az önce bakılan klasör ("içindeki oyunlar klasörüne gir" için)

    def _fs_reply(self, msg, text, mood="mutlu"):
        self.busy = False
        self.set_state("idle", 4)
        self.chat_line(text, "bot")
        self.say(text.split("\n")[0][:160], 8)
        self.express(mood)
        if llm is not None:
            llm.kaydet(msg, text)

    def file_task(self, msg):
        """Sürücüleri, klasörleri ve dosyaları gezip okuma (hiçbir şeyi değiştirmez). İşlendiyse True."""
        cwd = self.fs_cwd if time.time() - self.fs_time < 900 else None
        try:
            req = files.parse(msg, cwd)
        except Exception:
            req = None
        if not req:
            return False
        kind = req["kind"]
        if kind == "usb-none":
            self._fs_reply(msg, "Takılı bir USB bellek ya da harici disk göremiyorum. " + files.drives_summary(),
                           "üzgün")
            return True
        if kind == "usb-many":
            self._fs_reply(msg, "Birden çok USB sürücü takılı, hangisine bakayım?\n" +
                           "\n".join("• " + files.drive_name(d) for d in req["drives"]))
            return True
        if kind == "drives":
            self._fs_reply(msg, files.drives_summary())
            return True
        path = req["path"]
        if kind == "open":
            try:
                os.startfile(str(path))
                self._fs_reply(msg, f"'{path.name or path}' açıldı.")
            except OSError as e:
                self._fs_reply(msg, f"'{path.name or path}' açılamadı: {e}", "üzgün")
            return True
        self.busy = True
        self.set_state("think", 999)
        self.say("Bakıyorum…", 30)

        def work():
            try:
                if kind in ("list", "up"):
                    text = files.summary(path, req.get("title"))
                    self.fs_cwd, self.fs_time = path, time.time()
                else:
                    text = self._read_file(path, req.get("question") or msg)
                    self.fs_cwd, self.fs_time = path.parent, time.time()
            except Exception as e:
                text = f"Buna bakamadım: {e}"
            self.later(lambda: self._fs_reply(msg, text))

        threading.Thread(target=work, daemon=True).start()
        return True

    def _read_file(self, path, question):
        """Dosyanın içine bak: yazıysa oku/özetle, resimse modele göster, değilse künyesini söyle."""
        about = files.info(path)
        ext = path.suffix.lower().lstrip(".")
        if ext in files.IMAGE_EXT:
            if llm is not None and llm.gorur_mu():
                said = llm.resim_sor(files.image_jpeg(path), path.name, question)
                if said:
                    return f"{about}\n{said}"
            return about
        text = files.read_text(path)
        if not text or not text.strip():
            return about + " Bu türün içini okuyamıyorum" + \
                (", istersen 'aç' de, kendi programıyla açayım." if ext not in ("dll", "sys") else ".")
        if llm is not None and llm.hazir_mi():
            said = llm.dosya_sor(path.name, about, text, question)
            if said:
                return f"{about}\n{said}"
        return f"{about}\nİçinden:\n{text[:1500]}" + (" …" if len(text) > 1500 else "")

    def is_app_task(self, msg):
        """'discorddan dm'ye gir X'e mesaj at', 'youtube'a gir şunu arat', 'kütüphaneye gir' gibi
        bir uygulamanın İÇİNDE yapılacak işler (hangi uygulama olduğuna bakmadan)."""
        t = feat.norm(msg)
        if APP_TASK.search(t):
            return True
        # bir uygulamanın adı geçiyor ve cümle bir emirle bitiyor: "discordda naza naber yaz", "riot hesabımdan
        # çıkış yap", "spotifyda bu şarkıyı listeden çıkar": hangi iş olursa olsun genel yardımcı yapar
        # (bilmediği işin yolunu internetten öğrenir)
        if re.search(r"\b(\w+\s+)?(yap|et|yaz|gönder|at|arat|ara|bul|göster|oynat|çal|tıkla|seç|dolaş|gez|gezin|"
                     r"incele|çık|çıkar|ekle|sil|kaldır|değiştir|ayarla|aç|kapat|kur|yükle|indir|kaydet|paylaş|"
                     r"oluştur|düzenle|işaretle|bağla|güncelle|başlat|durdur|sırala|filtrele|engelle|sabitle|"
                     r"gizle|taşı|kopyala|yapıştır|geç|gir|bırak|katıl|davet et|onayla|iptal et|sustur|aktar|hesapla|hesaplat|"
                     r"topla|çarp|böl|çevir)"
                     r"(sana|ar mısın|er misin|ır mısın|ir misin|ur musun|abilir misin|ebilir misin)?\s*[.!]*$", t) \
                and feat.app_in_text(t) and not re.search(r"\b(kod|script|python|dosya|klasör)\w*\b", t) \
                and not re.fullmatch(r"\S+\s+(aç|kapat|başlat)\w*\s*[.!]*", t):   # "steam'i aç": sadece açma
            return True
        # zayıf fiiller ("kütüphanede göster", "şunu bul") ancak az önce bir uygulamayla uğraşıyorsak
        return bool(time.time() < getattr(self, "app_ctx_until", 0)
                    and re.search(r"\b(göster|bul|seç|aç|dolaş|gez|gezin)(\s|$|sana|ar m|ır m|abilir|ebilir)", t))

    def fix_last_open(self, msg):
        """Az önce bir şey açıldıysa ve kullanıcı türünü düzeltiyorsa ("uygulama olan", "site olanı aç"),
        aynı adın o türünü aç. İşlendiyse True."""
        last = getattr(self, "last_open", None)
        if not last or time.time() - last[2] > 300:
            return False
        m = KIND_FIX.fullmatch(feat.norm(msg).strip(" .!?,"))
        if not m:
            return False
        target, prev, _ = last
        want = "app" if m.group("app") else "site"
        name = feat.clean_target(target) or target
        if (prev[0] == "app") == (want == "app"):
            text = f"{prev[1]} zaten {'uygulama olarak' if want == 'app' else 'sitesiyle'} açıldı."
            self.chat_line(text, "bot")
            return True
        found = feat.find_target(target, want)
        if not found:
            text = (f"Bilgisayarında '{name}' adında kurulu bir uygulama bulamadım, o yüzden sitesini açmıştım."
                    if want == "app" else f"'{name}' için bildiğim bir site yok.")
            self.chat_line(text, "bot")
            self.say(text, 5)
            return True
        self.open_thing(target, found)
        self.last_open = (target, found, time.time())
        self.say("Tamam, onu açıyorum!", 2)
        if llm is not None:
            llm.kaydet(msg, f"{found[1]} {'uygulaması' if want == 'app' else 'sitesi'} açıldı.")
        return True

    def open_thing(self, name, found=None):
        found = found or feat.find_target(name)
        if not found:
            self.notify(f"'{name}' diye bir uygulama ya da site bulamadım.")
            return False
        try:
            label = feat.open_target(found)
        except OSError as e:
            self.notify(f"{found[1]} açılamadı: {e}")
            return False
        self.chat_line(f"{label} açıldı.", "sys")
        before = scr.top_app_window(self.my_pid)

        def follow():         # açılan pencere öne gelince Skye yanına yürüsün (en çok ~10 sn bekler)
            for _ in range(40):
                time.sleep(0.25)
                top = scr.top_app_window(self.my_pid)
                if top and top != before:
                    time.sleep(0.6)            # pencere yerine otursun
                    scr.act_at_window(top)
                    return

        threading.Thread(target=follow, daemon=True).start()
        return True

    def run_actions(self, actions):
        for name, val in actions:
            if name in ("mutlu", "düşün", "uyu", "gez", "takip"):
                self.express(name)
            elif name == "düzenle":
                self.organize(val if val in LAYOUT_NAMES else "ızgara")
            elif name == "ikonlar":
                self.organize_icons()
            elif name == "geri_al":
                self.undo_organize()
            elif name == "sistem":
                self.show_system()
            elif name == "aç" and val:
                self.open_thing(val)
            elif name == "hatırlat":
                m = re.match(r"\s*(\d+(?:[.,]\d+)?)\s*:(.*)", val)
                if m:
                    mins = float(m.group(1).replace(",", "."))
                    self.add_reminder(time.time() + mins * 60, m.group(2).strip() or "Hatırlatma zamanı!")
            elif name == "hatırlat_saat":
                m = re.match(r"\s*(\d{1,2})[:.](\d{2})\s*:(.*)", val)
                if m:
                    self.add_reminder(feat.at_clock(m.group(1), m.group(2)), m.group(3).strip() or "Hatırlatma zamanı!")

    @staticmethod
    def local_intent(text):
        """API'ye gitmeden anında yapılabilecek istekler."""
        t = feat.norm(text)
        if re.search(r"geri al", t) and re.search(r"(pencere|uygulama|düzen|ikon|simge|geri al$)", t.strip(" .!?")):
            return ("geri_al", "")
        verb = r"(düzenle|düzelt|sırala|sıraya|topla|diz|organize)"
        if re.search(r"(ikon|simge)", t) and re.search(verb, t):
            return ("ikonlar", "")
        if re.search(verb, t) and re.search(r"(pencere|uygulama|ekran|masaüstü|program|sekme)", t):
            if re.search(r"(yan ?yana|sütun)", t):
                return ("düzenle", "yanyana")
            if re.search(r"(basamak|kademe|üst üste|cascade)", t):
                return ("düzenle", "basamak")
            return ("düzenle", "ızgara")
        if re.search(r"(sistem durumu|bilgisayar(ım)?( nasıl| durumu)|ram (ne kadar|durumu)|pil (ne kadar|durumu)|"
                     r"şarj (ne kadar|durumu)|işlemci (durumu|ne kadar))", t):
            return ("sistem", "")
        if re.search(r"hatırlatmalar(ım|ı göster|ı listele)", t):
            return ("liste", "")
        return None

    # -------------------------------------------------------------- sohbet ---
    def send(self, msg):
        msg = feat.mask_secrets(msg.strip())[0]       # sohbete yazılan şifre kaydedilmeden gizlenir
        if not msg or self.busy:
            return
        self.last_interaction = time.time()
        if self.state == "sleep":
            self.set_state("idle", 4)
        self.route_chat(msg)                      # istek/görev -> sabit sohbet; normal konuşma -> ayrı sohbet
        self.chat_line(msg, "user")
        t0 = self._req_t0 = time.time()       # işlem süresi: cevap bitince altına yazılır
        self.root.after(400, lambda: self._watch_time(t0))
        if feat.MASK in msg:
            text = ("Şifreni sohbete yazmışsın; kaydetmeden gizledim (••••••), ne sohbet geçmişine ne modele gitti. "
                    "Sohbete yazılan şifreyi kullanmıyorum. Şifreyi Ayarlar > Hesaplarım'a ekle (Windows "
                    "şifrelemesiyle saklanır), sonra örneğin 'riot'a <hesabın adı> hesabıyla gir' de.")
            self.chat_line(text, "bot")
            self.say(text, 8)
            return
        self.handle(msg)

    # ------------------------------------------------- istek/görev sohbeti yönlendirmesi ---
    FOLLOWUP_RE = re.compile(r"^(tekrar( dene)?|yeniden dene|bir daha( dene)?|bi daha( dene)?|tekrar yap|devam( et)?|"
                             r"evet|hayır|hayir|tamam|olur|dur|durdur|iptal|vazgeç|olmadı|olmadi|neden olmadı|"
                             r"niye olmadı|ne oldu|yapsana|yap|dene|aynısını yap)\b", re.I)

    def is_task_msg(self, msg):
        """Mesaj bir istek/görev mi (bir şey yaptırmak, açmak, aramak, hatırlatmak, öğretmek...)? Sadece bakar,
        hiçbir şey yapmaz. Soru sormak ve sohbet etmek görev değildir."""
        m = msg
        if spell is not None:
            try:
                m = spell.correct(msg)[0]
            except Exception:
                pass
        nl = feat.norm(m).strip(" .!?")

        def acc():
            import skye_accounts
            return skye_accounts.bul(m)

        def opened():
            target = feat.parse_open(m)
            return target and feat.find_target(target)
        checks = (
            lambda: self.macros.get(m),
            lambda: feat.parse_alias(m) or feat.parse_rule(m),
            lambda: act.parse_uninstall(m),
            lambda: self.SIGNOUT_ASK.search(self._plain(m)),
            acc,
            lambda: self.RESEARCH_LAST.search(nl) and getattr(self, "last_task", None),
            lambda: files.parse(m, None),
            lambda: self.fix_verb_typo(m),
            lambda: feat.recall_task(m),
            lambda: self.is_app_task(m),
            lambda: feat.parse_search(m),
            lambda: act.parse_step(m)[0] in ("type", "press"),
            lambda: self.local_intent(m),
            lambda: scr.parse(m),
            lambda: feat.parse_file(m),
            lambda: re.match(r"^(.+?)\s+(kapat|kapatır mısın|kapatsana|kapatabilir misin)$", nl),
            opened,
            lambda: feat.parse_reminder(m),
            lambda: re.search(r"\b(hatırlat|hatirlat|uyandır|uyandir|alarm)\w*", nl),
        )
        for c in checks:
            try:
                if c():
                    return True
            except Exception:
                continue
        return False

    def _switch_now(self, chat):
        """Sohbeti değiştir ve HTML pencereyi hemen yenile (kullanıcının satırından ÖNCE; yoksa yenileme satırı siler)."""
        self._set_chat(chat)
        web = getattr(self, "web", None)
        if web:
            try:
                web.reset_id = chat["id"]
                web.emit({"t": "reset", "state": web.state()})
            except Exception:
                pass

    def route_chat(self, msg):
        """İstekler ve görevler hep 'İstekler ve Görevler' sohbetine; sohbet/soru ise normal bir sohbete."""
        try:
            in_tasks = self.cur_chat.get("id") == chats.TASKS_ID
            recent = time.time() - getattr(self, "_tasks_at", 0) < 600
            if self.parse_ui(msg):
                return                                # "bu sohbeti sil": hangi sohbetteysek o
            offer = getattr(self, "offer", None)
            if offer and time.time() - offer[2] < 300:
                return                                # Skye bu sohbette bir şey sordu ("sileyim mi?"): cevabı burada
            if in_tasks and recent and self.FOLLOWUP_RE.match(feat.norm(msg).strip()):
                self._tasks_at = time.time()          # az önceki işin devamı ("tekrar dene", "dur"): burada kal
                return
            if self.is_task_msg(msg):
                self._tasks_at = time.time()
                if not in_tasks:
                    if self.cur_chat.get("lines"):
                        self._prev_chat = (self.cur_chat["id"], time.time())
                    chats.save(self.cur_chat)
                    self._switch_now(chats.tasks_chat())
                return
            if in_tasks:
                # normal konuşma: az önce konuşulan sohbete dön (30 dk içinde), yoksa yeni sohbet aç
                prev = getattr(self, "_prev_chat", None)
                chat = chats.load(prev[0]) if prev and time.time() - prev[1] < 1800 else None
                chats.save(self.cur_chat)
                if chat is None:
                    chat = chats.new_chat()
                    chat["shown"] = True
                    chats.save(chat)
                self._switch_now(chat)
        except Exception:
            pass

    @staticmethod
    def _fmt_secs(sec):
        if sec < 60:
            return f"{sec:.1f}".replace(".", ",") + " sn"
        return f"{int(sec // 60)} dk {int(sec % 60)} sn"

    def _watch_time(self, t0):
        """İstek bitti mi (cevap yazıldı, iş/yazma sürmüyor)? Bittiyse süreyi sohbete yaz."""
        if getattr(self, "_req_t0", None) != t0:
            return
        now, bot_at = time.time(), getattr(self, "_req_bot_at", 0)
        if now - t0 > 1800:
            self._req_t0 = None
            return
        idle = not self.busy and getattr(self, "agent", None) is None and not getattr(self, "_streaming", False)
        if bot_at >= t0 and idle and now - bot_at > 0.7:
            self._req_t0 = None
            if bot_at - t0 >= 1.0:          # anında biten komutlarda ("rengi değiştir", "yeşil") süre yazılmaz
                self.chat_line(f"⏱ {self._fmt_secs(bot_at - t0)} sürdü", "sys")
            return
        self.root.after(300, lambda: self._watch_time(t0))

    # uygulama içi iş fiilleri: yazım hatası düzeltmesi için ("az" -> "yaz")
    TASK_VERBS = ("yaz", "gönder", "yolla", "arat", "ara", "bul", "göster", "oynat", "çal", "tıkla", "seç", "çıkar",
                  "ekle", "sil", "kaldır", "değiştir", "ayarla", "kapat", "kaydet", "paylaş", "oluştur", "düzenle",
                  "başlat", "durdur", "engelle", "sabitle", "gizle", "taşı", "kopyala", "katıl", "onayla", "sustur")

    # "istediğim şeyin / bunun nasıl yapıldığını araştır ve öğren": az önceki işe dönük bir istek
    RESEARCH_LAST = re.compile(r"(istediğim|istedigim|bunun|bu işin|bu isin|onun|şunun|sunun|az önceki|son)\b.*"
                               r"nasıl\s+yap\w*.*\b(araştır|arastir|öğren|ogren|bak|bul)\w*", re.I)

    def research_last_task(self, msg):
        """Son uygulama işi (özellikle yapılamayan) nasıl yapılır: internetten araştır, öğrendiğini kaydet.
        Hangi uygulama olduğu son işten gelir; uygulamaya özel hiçbir şey yok. İşlendiyse True."""
        last = getattr(self, "last_task", None)
        if not last or not self.RESEARCH_LAST.search(feat.norm(msg)) or time.time() - last[3] > 3600:
            return False
        app, goal = last[0], last[1]
        self.chat_line(f"→ '{goal}' işini {app} içinde nasıl yapacağımı internetten araştırıyorum", "sys")
        self.busy = True
        self.set_state("think", 999)

        def work():
            try:
                import skye_howto as howto
                import skye_web
                steps = howto.arastir(app, goal, llm, skye_web)
            except Exception:
                steps = None
            if steps:
                text = (f"Öğrendim! {app} içinde bu iş internetteki anlatımlara göre şöyle yapılıyor:\n{steps}\n"
                        f"Bunu hafızama kaydettim; 'tekrar dene' dersen bu yolu izleyerek yeniden denerim.")
            else:
                text = (f"{app} içinde bunun nasıl yapıldığını anlatan işe yarar bir kaynak bulamadım. "
                        f"Arayüzü ekranda görerek denemeye devam edebilirim ('tekrar dene').")

            def show():
                self.busy = False
                self.set_state("idle", 4)
                self.chat_line(text, "bot")
                self.say(text.split("\n")[0], 6)
                if llm is not None:
                    llm.kaydet(msg, text)
            self.later(show)
        threading.Thread(target=work, daemon=True).start()
        return True

    def fix_verb_typo(self, msg):
        """Uygulama adı geçen ama emri yanlış yazılmış cümle ('steamden adnana selam az'): son kelimeyi en yakın
        iş fiiline düzelt. Döner: (düzeltilmiş, eski, yeni) ya da None."""
        t = feat.norm(msg).strip(" .!?")
        words = t.split()
        if len(words) < 2 or not feat.app_in_text(t) or self.is_app_task(msg):
            return None
        last = words[-1]
        if last in self.TASK_VERBS:
            return None
        import difflib
        folded = {feat.fold(v): v for v in self.TASK_VERBS}       # "cal" -> "çal", "gonder" -> "gönder"
        hit = difflib.get_close_matches(feat.fold(last), list(folded), n=1, cutoff=0.75)
        if not hit or abs(len(hit[0]) - len(last)) > 1:      # 'nasil' -> 'sil' değil; 'az' -> 'yaz' evet
            return None
        hit = [folded[hit[0]]]
        fixed = " ".join(msg.rstrip(" .!?").split()[:-1] + [hit[0]])
        return (fixed, last, hit[0]) if self.is_app_task(fixed) else None

    def handle(self, msg, depth=0):
        """Bir mesajı ya da öğretilmiş komutun bir adımını işle."""
        t = msg.strip().lower().rstrip(".!")
        if self.macro_steps is not None and t in ("dur", "durdur", "iptal", "vazgeç", "stop"):
            self.macro_steps = None
            self.notify("Komutu durdurdum.", 3)
            return
        # "kişiyi bulamadım, şimdi adı ne?" sorusunun cevabı: yazım düzeltmesinden ÖNCE (adlar bozulmasın)
        if not depth and self.offer and self.offer[0] == "person":
            offer, self.offer = self.offer, None
            if time.time() - offer[2] < 300 and self._answer_person(offer[1], msg, t):
                return
        if not depth and spell is not None:
            try:
                fixed, changes = spell.correct(msg)
            except Exception:
                fixed, changes = msg, []
            if changes:
                msg = fixed                      # düzeltme sessizce yapılır (sohbete not düşülmez)
        al = feat.parse_alias(msg) if not depth else None
        if al:   # "naz veya askim dediğimde meow isimli kullanıcıyı anla": takma ad, cevap öğretmek değil
            names, target = al
            feat.add_aliases(names, target)
            shown = " ya da ".join(f"'{n}'" for n in names)
            text = f"Tamam! Artık {shown} dediğinde '{target}' isimli kişiyi kastettiğini anlayacağım."
            self.chat_line(text, "bot")
            self.say(text, 6)
            self.express("mutlu")
            if llm is not None:
                llm.kaydet(msg, text)
            return
        rule = feat.parse_rule(msg) if not depth else None
        if rule:   # "birine bir uygulamadan bir şey yaz dediğimde önce arkadaş listesini bul": iş kuralı
            feat.add_rule(*rule)
            text = (f"Tamam, bunu bir kural olarak öğrendim: '{rule[0]}' gibi bir iş yaparken "
                    f"{rule[1]}. Uygulamalarda iş yaparken buna uyacağım.")
            self.chat_line(text, "bot")
            self.say(text, 6)
            self.express("mutlu")
            if llm is not None:
                llm.kaydet(msg, text)
            return
        m_who = re.fullmatch(r"\s*(.+?)\s+(kim|kimdi|kimdir|kim\?|ne demek|kimi kastediyorum|kim oluyor)\s*\??\s*",
                             msg, re.IGNORECASE)
        hit = feat.alias_of(m_who.group(1)) if m_who else None
        if hit:
            text = (f"'{m_who.group(1).strip()}' dediğinde '{hit[0]}' isimli kişiyi kastediyorsun "
                    f"(bana böyle öğrettin).")
            self.chat_line(text, "bot")
            self.say(text, 6)
            if llm is not None:
                llm.kaydet(msg, text)
            return
        mc = act.parse_macro_command(msg)
        if mc:
            self.macro_command(mc)
            return
        macro = self.macros.get(msg)
        if macro:
            self.run_macro(macro, depth)
            return
        un = act.parse_uninstall(msg)
        if un and self.uninstall_command(*un):
            return
        # kayıtlı hesapla giriş ("lol'e ikinci hesapla gir"): şifre sohbete hiç girmez, Ayarlar > Hesaplarım'dan gelir
        # "riotu aç ana hesaptan çıkış yap": kayıtlı hesap adı geçse de giriş isteği değil (çıkışı genel yardımcı yapar)
        if not depth and not self.SIGNOUT_ASK.search(self._plain(msg)) and self.account_login(msg):
            return
        if re.fullmatch(r"(tamam |hadi |evet |o zaman |şimdi |bir daha |bi daha |yeniden )?"
                        r"(dediğimi|söylediğimi|şunu|onu|bunu|hadi|o zaman)? ?"
                        r"(yap|yapsana|yapar mısın|yap lütfen|dene|tekrar dene)|yapsana|tekrar dene", t) \
                and not (self.offer and self.offer[0] == "search" and time.time() - self.offer[2] < 300) \
                and self.prev_msg and self.prev_msg != msg and not depth:
            if llm is not None and time.time() - getattr(llm, "son_eylem_zamani", 0) < 90 \
                    and getattr(self, "last_action_ok", True):
                # iş az önce gerçekten yapıldı: aynısını ikinci kez yapma (çift dosya vb.)
                text = "Onu az önce yaptım zaten. Başka bir şey mi istiyorsun?"
                self.chat_line(text, "bot")
                self.say(text, 5)
                return
            msg, self.prev_msg = self.prev_msg, None
            self.handle(msg, depth)
            return
        self.prev_msg = msg
        offer, self.offer = self.offer, None
        if offer and time.time() - offer[2] < 300 and not depth:
            yes = re.fullmatch(r"(evet|olur|tamam|tamamdır|ok|okey|peki|yap|hadi|isterim|evet isterim|olur yap|"
                               r"evet yap|tabii|tabi|elbette|aynen|evt|he|hı hı)( lütfen)?", t)
            if offer[0] == "search" and yes:
                self.web_search("google", offer[1], True)
                return
            if offer[0] == "pick":
                pick = self.parse_pick(msg)
                if pick:
                    self.ui_apply_theme(*pick)
                    return
            if offer[0] == "delete" and yes:
                self._req_t0 = None
                self.delete_chat(offer[1])
                self.say("Sohbeti sildim.", 4)
                return
            if offer[0] in ("clear", "delete") and re.fullmatch(
                    r"(hayır|hayir|yok|vazgeç|vazgec|iptal|istemiyorum|boşver|bosver)\W*", t):
                self.chat_line("Tamam, silmedim.", "bot")
                return
            if offer[0] == "clear":
                if yes and self.cur_chat.get("id") == offer[1]:   # sadece sorunun sorulduğu sohbet temizlenir
                    self.clear_current_chat()
                    return
                if re.fullmatch(r"(hayır|hayir|yok|vazgeç|vazgec|iptal|istemiyorum|boşver|bosver)\W*", t):
                    self.chat_line("Tamam, silmedim.", "bot")
                    return
            if offer[0] == "question" and llm is not None and len(t.split()) <= 4:
                self.ask(msg, force_llm=True)   # kısa cevap Skye'ın sorusuna: öğretilmiş "Harika!" değil
                return
        # arayüz komutları ("sohbeti sil", "gece moduna geç", "kenar çubuğunu daralt"): modele gitmeden, anında
        if not depth and self.ui_command(msg):
            return
        # sürücü/klasör/dosya işleri ("usb'mde ne var", "belgelerdeki cv'yi oku"): uygulama işlerinden önce,
        # yoksa "usb'ye gir" bir uygulamanın içinde yapılacak iş sanılıyor
        if not depth and self.file_task(msg):
            return
        # uygulama içi işler ("discorddan dm'ye gir ...", "google'ı aç youtube'a gir ... arat") arama ve ekran
        # yönlendirmesinden önce: yoksa 'discord' kelimesi ekrana bakmaya, 'arat' Google aramasına gidiyor
        nl = feat.norm(msg)
        # "giriş ekranında", "ana ekrana": uygulamanın bir ekranı; bilgisayarın ekranına bakma isteği değil
        about_screen = re.search(r"(ekran|gördüğün|görüyor)", re.sub(
            r"\b(giriş|giris|ana|başlangıç|oyun|ayarlar|ayar|yükleme|kilit|bekleme|login|profil|hesap|"
            r"kayıt|açılış|menü|sonuç|lobi)\w*\s+ekran\w*", " ", nl))
        # "naz'a şunu yaz": uygulama söylenmemiş ama bu kişiye daha önce bir uygulamadan yazılmıştı
        if self.research_last_task(msg):
            return
        typo = None if about_screen else self.fix_verb_typo(msg)
        if typo:
            msg = typo[0]
            nl = feat.norm(msg)
        recall = None if about_screen else feat.recall_task(msg)
        if recall:
            app, person, why = recall
            self.chat_line(f"→ Hatırladım: {why}, oradan yazıyorum", "sys")
            self.run_agent(f"{app}'da {msg}", f"Önceki işten hatırlandı: {why}. Mesaj {person} kişisine gidecek.")
            return
        # "hesap makinesini kapat sonra not defterini aç ...": önce kapat, kapanınca kalanı ayrı istek gibi işle
        m = re.match(r"^(.+?)\s+kapat(?:ıp|tıktan sonra)?\s*,?\s+(?:(?:ve|sonra|ardından|da|de)\s+)*(\S.{3,})$",
                     msg.strip(" .!?"), re.I)
        if m and depth < 3 and len(m.group(1).split()) <= 4 \
                and not re.search(r"\b(bilgisayar|pc|ekran|sohbet|skye|kendini|seni)\w*", feat.norm(m.group(1))):
            rest = m.group(2)
            self.close_thing(m.group(0), feat.norm(m.group(1)), record=False)
            self.root.after(2500, lambda: self.handle(rest, depth + 1))
            return
        if not (about_screen or re.search(r"(burada|burda)", nl)) and (
                self.is_app_task(msg) or re.search(r"\b(aç|ac)\w*\s+(ve\s+|sonra\s+)?\S+('?[ny]?[ae])\s+"
                                                   r"(gir|git|geç)\b", nl)):
            if self.open_or_agent(msg, depth):
                return
        srch = feat.parse_search(msg)
        if srch:
            self.web_search(*srch)
            return
        # az önceki aramayla ilgili: "ne öğrendin", "araştırmandan ne öğrendin", "sonuçları anlat"
        if (self.last_search and time.time() - self.last_search[1] < 900 and not depth
                and re.search(r"(ne(ler)? öğrendin|ne buldun|araştırma(n|ndan|nın)|öğrendiklerini|"
                              r"sonuçlar\w* (ne|anlat|oku|özetle)|sonuç ne|bana anlat|özetle|ne yazıyor)", t)
                and self.learn_from_page(self.last_search[0])):
            return
        step = act.parse_step(msg)
        if step[0] in ("type", "press"):
            if not self.config.get("mouse_access", True):
                self.notify("Klavyeni kullanma iznim kapalı. Ayarlar > Ekran ve fare bölümünden açabilirsin.", 6)
                return
            if depth:  # komutun içinde: hemen yap
                self.do_keys(*step)
            else:
                self.countdown("3 saniye içinde yazmak istediğin yere tıkla, sonra ben yazacağım.",
                               lambda: (self._keys(*step), "Yaptım!"))
            return

        intent = self.local_intent(msg)
        if intent:
            if intent[0] == "liste":
                self.show_reminders()
            else:
                self.run_actions([intent])
            return
        cmd = scr.parse(msg)
        if cmd:
            self.screen_command(*cmd)
            return
        low = msg.lower().replace("İ", "i")
        # "ekrandaki oyunu steamde bul ve başlat": önce ekrana bakıp ne olduğunu anla, sonra işi model yapsın
        if (llm is not None and SCREEN_Q.search(low) and SCREEN_ACT.search(low)
                and re.search(r"(ekran|gördüğün|görüyor|burada|burda|şurada|şurda|bu (oyun|video|sayfa))", low)
                and self.config.get("screen_access", True) and not self.busy
                and self.look_now(msg, act=True) is not False):
            return
        followup = time.time() < self.screen_followup_until and SCREEN_FOLLOW.search(low)
        if ((SCREEN_Q.search(low) or followup) and self.config.get("screen_access", True)
                and not self.busy and self.look_now(msg) is not False):
            return
        fc = feat.parse_file(msg)
        if fc:
            if fc[0] == "folder":
                self.run_llm_actions([("KOLAY_KLASOR", fc[1])], msg)
            else:
                self.run_llm_actions([("KOLAY_DOSYA", f"{fc[1]} | {fc[2]}")], msg)
            return
        m = re.match(r"^(.+?)\s+(kapat|kapatır mısın|kapatsana|kapatabilir misin|kapat lütfen|kapatır mısın lütfen)$",
                     feat.norm(msg).strip(" .!?"))
        if m and not re.search(r"\b(bilgisayar|pc|ekran|sohbet|skye|kendini|seni)\w*", m.group(1)):
            self.close_thing(msg, m.group(1))
            return
        if self.open_or_agent(msg, depth):
            return
        rem = feat.parse_reminder(msg)
        if rem:
            when = self.add_reminder(*rem)
            self.say(f"Tamam, {when:%H:%M}'de hatırlatırım.", 4)
            return
        self.ask(msg)

    def open_or_agent(self, msg, depth=0):
        """Uygulama açma ("chrome'u aç ve ...") ya da uygulama içi iş. İşlendiyse True."""
        if self.fix_last_open(msg):
            return True
        target = feat.parse_open(msg)
        # "X uygulamasını aç" / "X sitesini aç": kullanıcı türünü söylediyse sadece o tür aransın
        kind = OPEN_KIND.search(feat.norm(target or msg)) if target else None
        only = ("app" if kind.group("app") else "site") if kind else None
        found = feat.find_target(target, only) if target else None
        if (not found or depth) and self.is_app_task(msg):
            # uygulamanın içinde yapılacak iş: genel yardımcı (pencereyi okuyup tıklar/yazar)
            note, self.agent_note = getattr(self, "agent_note", None), None
            self.run_agent(msg, note)
            return True
        if target:
            # "vscode'u aç ve bana python kodu yaz", "google'ı aç youtube'a gir": önce aç, kalanı ayrıca işle
            rest = re.search(r"\b(aç|ac)\w*\s+(?:(?:ve|sonra|ardından|da|de)\s+)?(.{4,})$", feat.norm(msg))
            rest = msg[len(msg) - len(rest.group(2)):] if rest else None
            if rest and re.fullmatch(r"\W*(lütfen|hadi|bakalım|hemen|şimdi|mısın|misin|bana)\W*", rest.lower()):
                rest = None
            if found:
                self.app_ctx_until = time.time() + 300
                self.agent_note = (f"Kullanıcı az önce {found[1]} açtırdı; bu iş büyük ihtimalle onun içinde. "
                                   f"Tam istek: '{msg}'.") if rest else None
                self.open_thing(target, found)
                self.last_open = (target, found, time.time())
                self.say("Açıyorum!", 2)
                if llm is not None:
                    llm.kaydet(f"{feat.clean_target(target)} aç", f"{feat.clean_target(target)} açıldı.")
                    llm.eylem_sonucu(f"{found[1]} açıldı")
                if rest and not depth:
                    # kalan istek açılan uygulamanın içinde bir işse ("riotu aç hesaptan çıkış yap") genel yardımcı
                    # yapsın; değilse normal bir istek gibi işlensin ("counter-strike 2'yi başlat", "merhaba diye yaz")
                    inside = f"{found[1]} {rest}"
                    if act.parse_step(rest)[0] not in ("type", "press") and self.is_app_task(inside):
                        self.root.after(2500, lambda: self.run_agent(inside, f"Tam istek: '{msg}'."))
                    else:
                        typing = act.parse_step(rest)[0] in ("type", "press") or self.is_app_task(rest)
                        self.root.after(3000 if typing else 600, lambda: self.handle(rest, 1))
            elif self.open_desktop_file(feat.clean_target(target) or target):
                self.say("Açıyorum!", 2)
            elif not depth and feat.clean_target(target):
                # bilinmeyen ad: internetten öğrenip bilgisayarda ara; bulunursa isteği baştan işle
                def then(f, msg=msg, target=target):
                    if f:
                        self.handle(msg)
                    else:
                        name = feat.clean_target(target) or target
                        text = (f"'{name}' diye bir uygulama ya da site bulamadım, internette de bilgisayarındaki "
                                f"bir programla eşleştiremedim. Başlat menüsündeki adıyla yazar mısın?")
                        self.chat_line(text, "bot")
                        self.say(text, 6)
                        if llm is not None:
                            llm.kaydet(msg, text)
                self.learn_app(feat.clean_target(target), then, only)
            elif llm is not None and self.brain.llm_mode and not self.busy:
                self.ask(msg, force_llm=True)   # model komut listesiyle ne açılacağını bulsun
            else:
                name = feat.clean_target(target) or target
                text = (f"'{name}' diye bir uygulama ya da site bulamadım. Başlat menüsündeki adıyla "
                        f"yazar mısın? (ör. 'visual studio code aç')")
                self.chat_line(text, "bot")
                self.say(text, 6)
                if llm is not None:
                    llm.kaydet(msg, text)
            return True
        return False

    CODE_EXT = {"python": ".py", "py": ".py", "javascript": ".js", "js": ".js", "html": ".html", "css": ".css",
                "java": ".java", "c": ".c", "cpp": ".cpp", "c++": ".cpp", "csharp": ".cs", "cs": ".cs",
                "bat": ".bat", "batch": ".bat", "powershell": ".ps1", "json": ".json", "sql": ".sql", "lua": ".lua"}

    @staticmethod
    def open_for_editing(path):
        """Dosyayı Windows'ta o türe kayıtlı DÜZENLEYİCİDE aç ('edit' işlemi; hangi program olduğu kullanıcının
        seçimi). Düzenleyici kayıtlı değilse çalıştırmadan klasörde göster: .py/.bat gibi dosyalar açılınca
        çalışmasın. Döner: 'düzenleyicide' ya da 'klasörde'."""
        try:
            os.startfile(str(path), "edit")
            return "düzenleyicide"
        except OSError:
            import subprocess
            subprocess.Popen(["explorer", "/select,", str(path)], close_fds=True)
            return "klasörde"

    def save_code(self, reply, msg):
        """Modelin cevabındaki kod bloğunu Masaüstü\\Skye Kodları'na kaydedip kayıtlı düzenleyicide açar.
        Sadece kullanıcı kod istediyse."""
        if not llm.KOD_ISTEGI.search(msg):
            return
        blocks = re.findall(r"```([\w+#-]*)[ \t]*\n(.*?)```", reply, re.S)
        blocks = [(lang.lower(), code.strip()) for lang, code in blocks if code.strip().count("\n") >= 1]
        if not blocks:
            return
        lang, code = max(blocks, key=lambda b: len(b[1]))
        ext = self.CODE_EXT.get(lang, ".py" if not lang else ".txt")
        try:
            folder = feat.desktop_dir() / "Skye Kodları"
            folder.mkdir(exist_ok=True)
            path = folder / f"kod_{datetime.now():%Y%m%d_%H%M%S}{ext}"
            path.write_text(code + "\n", encoding="utf-8")
            self.last_file, self.last_file_at = path, time.time()
            where = self.open_for_editing(path)
            self.chat_line(f"Kodu kaydettim ve {where} açtım: Masaüstü\\Skye Kodları\\{path.name}", "sys")
            llm.eylem_sonucu(f"kod {path} dosyasına kaydedilip {where} açıldı")
        except Exception as e:
            self.chat_line(f"Kodu kaydedemedim: {e}", "sys")

    def run_llm_actions(self, actions, msg=""):
        """Modelin cevabına eklediği [[KOMUT: ...]] işlerini gerçekten yap; sonucu sohbete yaz."""
        m = feat.norm(msg)
        # Model bazen istenmeyen bir uygulamayı da açmaya kalkıyor: açma isteği yoksa açma
        wants_open = re.search(r"\b(aç|ac|açar|açsana|başlat|çalıştır|göster|oyna|dinle|izle|gir|evet|olur|"
                               r"tamam|hadi|yap)", m)
        actions = [(k, v) for k, v in actions if k not in ("AC", "DOSYA_AC") or wants_open]
        # KOLAY_: kullanıcının doğrudan komutu (model yok): sonuç Skye'ın cevabı olarak yazılır
        direct = any(k.startswith("KOLAY_") for k, _ in actions)

        def done(text, memo=None):
            if direct:
                self.chat_line(text, "bot")
                self.say(text, 4)
                self.express("mutlu")
            else:
                self.chat_line(text, "sys")
            if llm is not None:
                if direct:
                    llm.kaydet(msg, text)
                llm.eylem_sonucu(memo or text)

        for kind, val in actions[:3]:
            kind = kind.replace("KOLAY_", "")
            try:
                if kind == "AC":
                    if re.fullmatch(r"masaüstü\w*|desktop", feat.norm(val)):
                        os.startfile(str(feat.desktop_dir()))
                        done("Masaüstü klasörü açıldı.")
                    elif feat.find_target(val):
                        self.open_thing(val)
                        llm.eylem_sonucu(f"{val} açıldı")
                    elif not self.open_desktop_file(val):
                        self.chat_line(f"'{val}' diye bir uygulama, site ya da dosya bulamadım.", "sys")
                elif kind == "KAPAT":
                    self.close_thing(msg, val, record=False)
                elif kind == "UYGULAMADA":
                    self.root.after(300, lambda v=val: self.run_agent(v, f"Kullanıcının isteği: '{msg}'."))
                elif kind in ("ARA", "ARASTIR"):
                    self.web_search("google", val or None, kind == "ARASTIR")
                    llm.eylem_sonucu(f"Google'da '{val}' arandı")
                elif kind == "DOSYA":
                    name, _, content = val.partition("|")
                    last = getattr(self, "last_file", None)
                    want = feat._safe_name(name.strip(), "yeni dosya.txt")
                    if (not direct and last and last.exists() and time.time() - getattr(self, "last_file_at", 0) < 180
                            and feat.norm(last.stem) == feat.norm(want.rsplit(".", 1)[0])):
                        if content.strip():   # aynı dosya: yenisini açma, içeriği güncelle
                            last.write_text(content.strip()[:20000], encoding="utf-8")
                            done(f"'{last.name}' dosyasının içi güncellendi.")
                        continue
                    p = feat.create_file(name.strip(), content.strip())
                    self.last_file_at = time.time()
                    self.last_file = p
                    done(f"Masaüstünde '{p.name}' dosyası oluşturuldu"
                         + (f", içine \"{content.strip()[:80]}\" yazıldı." if content.strip() else "."),
                         f"'{p.name}' dosyası oluşturuldu: {p}" + (f" (içinde: {content.strip()[:200]})"
                                                                   if content.strip() else " (boş)"))
                elif kind == "KLASOR":
                    p = feat.create_folder(val)
                    self.last_file = p
                    done(f"Masaüstünde '{p.name}' klasörü oluşturuldu.", f"'{p.name}' klasörü oluşturuldu: {p}")
                elif kind == "DOSYA_AC":
                    if not self.open_desktop_file(val):
                        self.chat_line(f"Masaüstünde '{val}' diye bir dosya bulamadım.", "sys")
            except Exception as e:
                self.chat_line(f"Bunu yapamadım: {e}", "sys")

    GENERIC_FILE = re.compile(r"^(dosya|dosyayı|dosyamı|dosyası|klasör|klasörü|klasörümü|onu|bunu|şunu|"
                              r"oluşturduğun dosya(yı)?|yeni dosya(yı)?|son dosya(yı)?)$")

    def open_desktop_file(self, name):
        """Masaüstündeki dosyayı aç; 'dosyayı', 'onu' gibi denirse en son oluşturulanı."""
        n = feat.norm(name or "").strip(" '\"")
        p = None
        if n and not self.GENERIC_FILE.match(n):
            try:
                p = feat.find_desktop_file(n)
            except OSError:
                p = None
        if p is None and (not n or self.GENERIC_FILE.match(n)):
            p = getattr(self, "last_file", None)
        if p is None or not p.exists():
            return False
        os.startfile(str(p))
        self.chat_line(f"'{p.name}' açıldı.", "sys")
        if llm is not None:
            llm.eylem_sonucu(f"'{p.name}' açıldı")
        return True

    def remember_offer(self, reply):
        """Model bir şey önerip soru sorduysa ("'X' diye arayabiliriz, ister misin?") hatırla:
        kullanıcı 'evet' derse öneriyi gerçekten yapalım ya da cevabı modele götürelim."""
        self.offer = None
        if not reply.rstrip().endswith("?"):
            return
        m = re.search(r"[\"“'‘]([^\"”'’]{3,80})[\"”'’]\s*(diye|şeklinde|hakkında)?\s*\w*\s*(ara|arat|araştır)", reply)
        if m or re.search(r"\b(arayayım|araştırayım|arayabiliriz|araştırabiliriz|aramamı|araştırmamı)\b", reply):
            self.offer = ("search", m.group(1) if m else None, time.time())
        else:
            self.offer = ("question", None, time.time())

    def ask(self, msg, force_llm=False, image=None):
        """Öğrenen beyinden cevap al (kısa bir 'düşünme' payıyla).
        force_llm: Skye'ın az önce sorduğu soruya verilen 'evet/hayır' gibi cevaplar doğrudan modele gider.
        image: eklenen fotoğraf (JPEG baytları): doğrudan modele, fotoğrafla birlikte gider."""
        self.busy = True
        self.last_chat_at = time.time()      # sohbet sürüyor: ekran izleyici modeli bir süre meşgul etmesin
        self.set_state("think", 999)

        def answer():
            if image is not None:
                text, mood = "Fotoğrafa bakamadım: dil modeli şu an kapalı (Ollama çalışıyor mu?).", None
            elif force_llm:
                text, mood = "Hmm, tam anlayamadım. Biraz daha açar mısın?", None
            else:
                try:
                    text, mood = self.brain.reply(msg)
                except Exception as e:
                    text, mood = f"Kafam karıştı: {e}", None
            # Öğretilmiş cevap yoksa son çare olarak yerel dil modeline sor (arayüzü dondurmadan).
            if (force_llm or getattr(self.brain, "unknown", False)) and llm is not None:
                self.say("Düşünüyorum...", 120)
                self._streaming = False

                def got(reply):  # arka plan iş parçacığından gelir -> ana iş parçacığına aktar
                    self.events.put(("call", lambda: finish(reply, text, mood)))

                def part(sofar):  # cevap yazıldıkça sohbette canlı göster
                    self.events.put(("call", lambda: self.chat_stream(sofar)))

                def status(note):  # model internette araştırırken sohbete kısa not ("→ İnternette araştırıyorum: ...")
                    self.events.put(("call", lambda: (self.chat_line("→ " + note, "sys"),
                                                      self.say(note + "...", 60))))
                # araçlı beyin: bilmediğini internette arar, istenen işleri araçlarla yapar
                llm.sor_aracli_arkaplanda(msg, got, part, image, status)
                return
            if llm is not None:   # öğretilmiş cevaplar da hafızaya: model sonra neyin konuşulduğunu bilsin
                llm.kaydet(msg, text)
            show(text, mood)

        def finish(reply, fallback, fallback_mood):
            if getattr(self, "_muted", False):     # kullanıcı durdurdu: cevabı gösterme, komutlarını çalıştırma
                return
            if reply:
                reply, actions = llm.eylemleri_ayir(reply)
                if not reply and actions:
                    reply = "Tamam!"
                # model, geçmişteki iş sonuçlarını taklit edip yapılmamış bir işi "Bitti: ..." diye anlatmasın
                if not actions and (re.match(r"\s*(bitti|yaptım|tamamlandı|tamamladım)\s*[:!]", reply, re.I)
                                    or ("```" not in reply and self.CLAIMED_ACT.search(reply))):
                    reply = ("Bunu kendim yapmadım, sadece tahmin ederdim. İstersen ne yapmamı istediğini tam söyle "
                             "(ör. 'riot hesabımdan çıkış yap') ya da 'ekrana bak' de, bakayım.")
                if not force_llm:
                    self.brain.accept_llm(reply)
                self.remember_offer(reply)
                show(reply, None)
                if actions:
                    self.run_llm_actions(actions, msg)
                if "```" in reply:
                    self.save_code(reply, msg)
            else:  # Ollama kapalı / model yok / hata: eski 'bilmiyorum, öğret' cevabı
                show(fallback, fallback_mood)

        def show(text, mood):
            self.busy = False
            self.last_chat_at = time.time()
            self.set_state("idle", 4)
            if getattr(self, "_streaming", False):
                self.chat_stream(text, final=True)   # yazılırken gösterilen satırın son hâli (efekt bitirir)
                self._streaming = False
                self.record_line("bot", text)
            else:
                self.chat_line(text, "bot")
            self.say(text)
            if mood:
                self.express(mood)

        self.root.after(random.randint(80, 180), answer)

    def handle_events(self):
        while True:
            try:
                kind, data = self.events.get_nowait()
            except queue.Empty:
                return
            if kind == "call":
                try:
                    data()
                except Exception as e:
                    self.notify(f"Bir sorun çıktı: {e}")
            elif kind == "status":
                self.notify(data, 10, "Sistem durumu")
            elif kind == "hotkey":
                self.toggle_chat()

    def check_reminders(self):
        for r in self.reminders.pop_due():
            self._appear()               # senin istediğin bir hatırlatma: göster, sonra yine gizlen
            if self.state == "sleep":
                self.set_state("idle", 5)
            self.express("mutlu")
            self.notify(r["text"], 20, "Hatırlatma")
            self._hide_later(21000)
            try:
                winsound.MessageBeep(winsound.MB_ICONASTERISK)
            except Exception:
                pass

    # ----------------------------------------------------- sohbet penceresi ---
    def _no_window(self):
        self.say("Sohbet penceresi açılamadı: pywebview kurulu değil ya da çalışmıyor "
                 "('pip install pywebview' ile kurabilirsin).", 8)

    def show_section(self, key):
        """Sohbet penceresinde Ayarlar ya da Öğrendiklerim sayfasını aç."""
        if not self.use_web():
            return self._no_window()
        self.web.show({"ayarlar": "settings", "bilgi": "knowledge"}.get(key))

    def open_settings(self):
        self.show_section("ayarlar")

    def open_knowledge(self):
        self.show_section("bilgi")

    def toggle_chat(self):
        """Skye'a tıklayınca / kısayolla: sohbet penceresini aç ya da kapat."""
        if not self.use_web():
            return self._no_window()
        self.web.show(toggle=True)

    # ------------------------------------------------------------ fotoğraf ---

    def send_image(self, msg, path):
        self.last_interaction = time.time()
        if self.state == "sleep":
            self.set_state("idle", 4)
        self.chat_line(msg, "user", image=path)
        try:
            im = Image.open(path).convert("RGB")
            im.thumbnail((1024, 1024))
            buf = io.BytesIO()
            im.save(buf, "JPEG", quality=85)
            jpeg = buf.getvalue()
        except Exception as e:
            self.chat_line(f"Fotoğrafı okuyamadım: {e}", "sys")
            return
        self.ask(msg or "Bu fotoğrafta ne var? Kısaca anlat.", force_llm=True, image=jpeg)

    @staticmethod
    def _jpeg_of(path, size=1024):
        im = Image.open(path).convert("RGB")
        im.thumbnail((size, size))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=85)
        return buf.getvalue()

    def send_attachments(self, msg, images, others):
        """Birden çok ek: fotoğraflar (bağlama sığdığı kadarı birlikte) modele gösterilir, diğer dosyaların
        içine tek tek bakılır; her cevap hazır olunca sohbete yazılır."""
        self.last_interaction = self.last_chat_at = time.time()
        if self.state == "sleep":
            self.set_state("idle", 4)
        names = ", ".join(p.name for p in others)
        head = "\n".join(s for s in (msg, f"📎 {names}" if names else "") if s)
        self.chat_line(head, "user", image=images[0] if images else None)
        for p in images[1:]:
            self.chat_line("", "user", image=p)
        question = msg or ("Bunlarda ne var? Her birini kısaca anlat." if len(images) + len(others) > 1
                           else "Bunda ne var? Kısaca anlat.")
        self.busy = True
        self.set_state("think", 999)
        self.say("Eklerine bakıyorum…", 60)

        def post(text):
            def show():
                self.chat_line(text, "bot")
                self.say(text.split("\n")[0][:160], 8)
            self.later(show)

        def work():
            try:
                if images:
                    if llm is None or not llm.hazir_mi() or not llm.gorur_mu():
                        post("Fotoğraflara bakamıyorum: görüntü anlayan bir model çalışmıyor (Ollama açık mı?).")
                    else:
                        jpegs = []
                        for p in images:
                            try:
                                jpegs.append(self._jpeg_of(p))
                            except Exception as e:
                                post(f"'{p.name}' fotoğrafını okuyamadım: {e}")
                        n = llm.resim_sigar()
                        for i in range(0, len(jpegs), n):
                            grup = jpegs[i:i + n]
                            tek = len(jpegs) <= n
                            ek = "" if tek else (f" (Bu {i + 1}. fotoğraf.)" if len(grup) == 1
                                                 else f" (Bunlar {i + 1}.-{i + len(grup)}. fotoğraflar.)")
                            cevap = llm.sor(question + ek, resim=grup)
                            cevap = llm.eylemleri_ayir(cevap)[0] if cevap else "Bu fotoğraflara bakamadım."
                            etiket = "" if tek else (f"**{i + 1}. fotoğraf:** " if len(grup) == 1
                                                     else f"**{i + 1}.–{i + len(grup)}. fotoğraflar:** ")
                            post(etiket + cevap)
                for p in others:
                    try:
                        text = self._read_file(p, question)
                    except Exception as e:
                        text = f"'{p.name}' dosyasına bakamadım: {e}"
                    post(text)
                    if llm is not None:
                        llm.kaydet(f"[{p.name} dosyasını ekledi] {question}", text)
                    self.fs_cwd, self.fs_time = p.parent, time.time()
            finally:
                def done():
                    self.busy = False
                    self.last_chat_at = time.time()
                    self.set_state("idle", 4)
                    self.express("mutlu")
                self.later(done)

        threading.Thread(target=work, daemon=True).start()

    def send_file(self, msg, path):
        """Sohbete sürüklenip bırakılan (ya da eklenen) dosya: içine bak, soruyu ona göre cevapla."""
        self.last_interaction = time.time()
        self.last_chat_at = time.time()
        if self.state == "sleep":
            self.set_state("idle", 4)
        shown = f"📎 {path.name}" + (f"\n{msg}" if msg else "")
        self.chat_line(shown, "user")
        question = msg or "Bu dosyada ne var? Kısaca anlat."
        self.busy = True
        self.set_state("think", 999)
        self.say("Dosyaya bakıyorum…", 30)

        def work():
            try:
                text = self._read_file(path, question)
            except Exception as e:
                text = f"'{path.name}' dosyasına bakamadım: {e}"
            # "bunun 2. sayfasında ne var" gibi devam soruları bu dosyanın klasöründen aransın
            self.fs_cwd, self.fs_time = path.parent, time.time()
            self.later(lambda: self._fs_reply(f"[{path.name} dosyasını ekledi] {question}", text))

        threading.Thread(target=work, daemon=True).start()

    # ------------------------------------------------------------ sohbetler ---
    def record_line(self, kind, text, title=None, image=None):
        """Sohbete yazılan her satırı o anki sohbetin dosyasına ekle."""
        if kind == "bot":
            self._req_bot_at = time.time()
        c = self.cur_chat
        c["lines"].append([kind, text, title, image])
        del c["lines"][:-(3000 if c.get("pinned") else 400)]     # istek/görev sohbetinin geçmişi uzun tutulur
        c["updated"] = time.time()
        if kind == "user" and c.get("title", "Yeni sohbet") == "Yeni sohbet":
            c["title"] = chats.title_from(text) if text else "Fotoğraf"
        if kind == "bot" and not c.get("titled"):
            self.auto_title(c)
        self.save_chat_soon()

    def auto_title(self, c):
        """İlk cevaptan sonra sohbete modelle anlamlı bir başlık ver (elle verilmiş başlığa dokunma)."""
        if llm is None or getattr(self, "_titling", None) == c.get("id"):
            return
        users = [ln[1] for ln in c["lines"] if ln[0] == "user" and ln[1]]
        if not users or chats.cap_tr(c.get("title", "")) not in (chats.title_from(users[0]), "Yeni sohbet", "Fotoğraf"):
            return                                 # kullanıcı adını kendisi vermiş
        self._titling = c.get("id")
        talk = "\n".join(f"{'Kullanıcı' if k == 'user' else 'Skye'}: {(t or '')[:200]}"
                         for k, t, *_ in c["lines"][:6] if k in ("user", "bot"))

        def work():
            try:
                t = llm.sohbet_basligi(talk)
            except Exception:
                t = None

            def apply():
                self._titling = None
                if not t:
                    return
                c["title"] = chats.cap_tr(t)
                c["titled"] = True
                try:
                    chats.save(c)
                except OSError:
                    pass
                web = getattr(self, "web", None)
                if web:
                    try:
                        web.emit({"t": "chats", "chats": web.state()["chats"], "title": self.cur_chat.get("title")})
                    except Exception:
                        pass
            self.later(apply)
        threading.Thread(target=work, daemon=True).start()

    def save_chat_soon(self):
        if getattr(self, "_chat_save_job", None):
            return

        def do():
            self._chat_save_job = None
            try:
                chats.save(self.cur_chat)
            except OSError:
                pass
        self._chat_save_job = self.root.after(600, do)

    def _llm_changed(self, history):
        """Modelin hafızası değişti (iş parçacığından gelebilir): o anki sohbetle sakla."""
        chat = self.cur_chat
        self.later(lambda: (chat.__setitem__("llm", history), self.save_chat_soon() if chat is self.cur_chat
                            else chats.save(chat)))

    def switch_chat(self, cid):
        if cid == self.cur_chat["id"] or self.busy:
            return
        chats.save(self.cur_chat)
        chat = chats.load(cid)
        if not chat:
            return
        self._set_chat(chat)

    def new_chat(self):
        if self.busy:
            return
        if not self.cur_chat["lines"]:      # zaten boş bir sohbetteyiz: yenisini açma, bunu listede göster
            if not self.cur_chat.get("shown"):
                self.cur_chat["shown"] = True
                chats.save(self.cur_chat)
                self._set_chat(self.cur_chat)
            return
        chats.save(self.cur_chat)
        chat = chats.new_chat()
        chat["shown"] = True                # kullanıcı açtı: boş da olsa listede görünsün
        chats.save(chat)
        self._set_chat(chat)

    def _set_chat(self, chat):
        self.cur_chat = chat
        self.config["chat_id"] = chat["id"]
        save_config(self.config)
        if llm is not None:
            llm.gecmisi_ayarla(chat.get("llm", []))
        self.brain.pending, self.brain.last, self.offer, self.last_search = None, None, None, None

    def delete_chat(self, cid):
        """Sohbeti sil (onay sohbette ya da HTML pencerenin kendi kutusunda alınır)."""
        if self.busy:
            return
        info = next((c for c in chats.listing() if c["id"] == cid), None)
        if info and info.get("pinned"):
            self.notify("İstekler ve Görevler sohbeti kalıcıdır, silinemez.", 4)
            return
        if not info:
            return
        chats.delete(cid)
        if cid == self.cur_chat["id"]:
            # İstekler ve Görevler kendiliğinden açılmasın: başka sohbet yoksa boş karşılama ekranı
            rest = [c for c in chats.listing() if not c.get("pinned") and c.get("n")]
            chat = (chats.load(rest[0]["id"]) if rest else None) or chats.new_chat()
            chats.save(chat)
            self._set_chat(chat)

    def rename_chat(self, cid, name):
        chat = self.cur_chat if cid == self.cur_chat["id"] else chats.load(cid)
        if not chat or chat.get("pinned"):
            return
        if name and name.strip():
            chat["title"] = name.strip()[:60]
            chat["titled"] = True                  # elle verilen ad: otomatik başlık değiştirmesin
            chats.save(chat)

    def _load_chats(self):
        """Açılışta son sohbeti yükle; hiç sohbet yoksa eski sohbet kaydından ilkini oluştur."""
        first_run = not chats.listing()        # hiç sohbet dosyası yok: eski kayıttan ilk sohbet oluşturulur
        try:
            chats.tasks_chat()                   # silinemeyen "İstekler ve Görevler" sohbeti hep var
        except OSError:
            pass
        chat = chats.load(self.config.get("chat_id", "")) if self.config.get("chat_id") else None
        if chat is not None and chat.get("pinned"):
            chat = None                          # açılışta İstekler ve Görevler değil, normal sohbet ya da karşılama
        if chat is None:
            rest = [c for c in chats.listing() if not c.get("pinned") and c.get("n")]
            chat = chats.load(rest[0]["id"]) if rest else None
        if chat is None:
            chat = chats.new_chat()
            for m in (self.brain.data.get("log", [])[-40:] if first_run else []):
                chat["lines"].append(["user" if m["who"] == "user" else "bot", m["text"], None, None])
            if chat["lines"]:
                chat["title"] = "Önceki sohbet"
            if llm is not None and first_run:
                chat["llm"] = list(llm._gecmis)
            chats.save(chat)
        self.cur_chat = chat
        self.config["chat_id"] = chat["id"]
        if llm is not None:
            llm.gecmisi_ayarla(chat.get("llm", []))
            llm.degisince = self._llm_changed

    def chat_line(self, text, kind, title=None, image=None, record=True, _tr=False):
        if kind == "user":
            self._muted = False              # yeni mesaj: durdurulmuş işin sessizliği biter
        elif getattr(self, "_muted", False):
            return                           # durdurulan işin geç gelen cevabı sohbete yazılmasın
        if kind == "bot":
            self._req_bot_at = time.time()
        if not record:
            return
        # İngilizce arayüzde Skye'ın kendi satırları çevrilip yazılır (kullanıcının yazdıkları olduğu gibi)
        if kind != "user" and not _tr and i18n.LANG == "en":
            i18n.through((text, title), lambda t, ti: self.chat_line(t, kind, ti, image, record, _tr=True), self.later)
            return
        web = getattr(self, "web", None)
        if web:
            web.line(kind, text, title, image)
        if hasattr(self, "cur_chat"):
            self.record_line(kind, text, title, image)    # pencere kapalıyken de sohbete kaydedilir

    def chat_stream(self, text, final=False):
        """Model cevabı yazarken sohbetteki son Skye satırını canlı güncelle."""
        if getattr(self, "_muted", False):
            return
        web = getattr(self, "web", None)
        if web:
            web.stream(text, final)
        self._stream_last = text
        self._streaming = bool(web and web.active() and not final)

    def stop_work(self):
        """Sohbetteki durdur düğmesi: süren işi (model cevabı, uygulama içi iş, fare hareketi) bırak."""
        if not (self.busy or self.hands_busy or getattr(self, "agent", None) is not None
                or self.macro_steps is not None or self.state in ("work", "organize")):
            return False
        ag = getattr(self, "agent", None)
        if ag is not None:
            ag.stop = True                   # iş kendi adımlarının arasında durur, sonra _agent_done çağrılır
        if llm is not None:
            llm.durdur()
        scr.STOP_AT = time.time()
        self.macro_steps = None
        self.org_queue, self.icon_queue = [], []
        partial = getattr(self, "_stream_last", "") if getattr(self, "_streaming", False) else ""
        if getattr(self, "_streaming", False):
            self.chat_stream(partial or "…", final=True)       # yarım kalan cevap olduğu gibi kalsın
            if partial and hasattr(self, "cur_chat"):
                self.record_line("bot", partial)
            self._streaming = False
        self.busy = self.hands_busy = False
        self.set_state("idle", 4)
        self._restore_own_windows()
        self.hide_bubble()
        self.chat_line("Durdurdum.", "sys")
        self._muted = True                   # durdurulan işin geç gelen cevapları yazılmasın (yeni mesaja kadar)
        return True

    def edit_resend(self, from_end, text, chat_id=None):
        """Kullanıcı eski bir mesajını düzenledi: o mesaj ve sonrasındaki her şey silinir (modelin hafızası da),
        düzenlenmiş mesaj yeniden gönderilir. from_end: sondan kaçıncı kullanıcı mesajı (0 = en son)."""
        text = (text or "").strip()
        if not text:
            raise ValueError("Mesaj boş olamaz")
        if self.busy or self.hands_busy or getattr(self, "agent", None) is not None:
            raise ValueError("Skye şu an meşgul")
        c = self.cur_chat
        if chat_id and c.get("id") != chat_id:
            raise ValueError("Sohbet değişmiş, tekrar dene")
        users = [i for i, ln in enumerate(c["lines"]) if ln[0] == "user"]
        if not 0 <= from_end < len(users):
            raise ValueError("Mesaj bulunamadı")
        i = users[-1 - from_end]
        old = c["lines"][i]
        image = old[3] if len(old) > 3 else None
        if llm is not None and old[1]:
            llm.gecmisi_kes(old[1])
            c["llm"] = list(llm._gecmis)
        del c["lines"][i:]
        c["updated"] = time.time()
        chats.save(c)
        web = getattr(self, "web", None)
        if web:
            web.emit({"t": "reset", "state": web.state()})
        if image and Path(image).exists():
            self.send_image(text, Path(image))
        else:
            self.send(text)
        return True

    # ------------------------------------------------------------- ayarlar ---
    def set_theme(self, hex_color, night=None, style=None):
        """Vurgu rengini, gündüz-gece modunu ve/veya stili değiştir; Skye'ın imleci yeni stil
        ve renkle çizilir, sohbet penceresi temayı kendi çizer."""
        if night is None:
            night = self.config.get("night", False)
        if style is None:
            style = self.config.get("style", "aero")
        if (self.config.get("accent", "").lower() == hex_color.lower() and self.config.get("night", False) == night
                and self.config.get("style", "aero") == style):
            return
        mode_changed = self.config.get("night", False) != night
        style_changed = self.config.get("style", "aero") != style
        self.config["accent"] = hex_color
        self.config["night"] = night
        self.config["style"] = style
        save_config(self.config)
        apply_theme(hex_color, night, style)
        self.bubble_drawn = None
        self.drawn = None                                     # imleç yeni renkle çizilsin
        # simgeleri çizmek ~1 sn sürüyor: arka planda çiz, ana döngü (imleç, sohbet penceresi) donmasın.
        # Üst üste hızlı değişimlerde yalnızca en son temanın simgesi kullanılır.
        self._icon_gen = getattr(self, "_icon_gen", 0) + 1
        gen = self._icon_gen

        def make_icons():
            try:
                small = rnd.person_icon(64)
                if gen != self._icon_gen:
                    return
                self.save_icon()
            except Exception:
                return

            def use():
                if gen == self._icon_gen:
                    self.icon = ImageTk.PhotoImage(small)
                    self.root.iconphoto(True, self.icon)
            self.later(use)
        threading.Thread(target=make_icons, daemon=True).start()
        self.express("mutlu")
        if style_changed:
            self.say({"xp": "XP zamanı! Mavi gökyüzü, yeşil tepeler…", "vista": "Vista camı parlıyor!",
                      "chrome": "Krom parlıyor, Y2K'ya hoş geldin!", "gloss": "Jöle düğmeler hazır, Web 2.0 modu!",
                      "darkaero": "Işıklar karardı, Dark Aero!", "glacier": "Buzullar parlıyor, Glacier!"}
                     .get(style, "Frutiger Aero'ya döndük!"), 3)
        elif mode_changed:
            self.say("İyi geceler, yıldızlar çıktı!" if night else "Günaydın, güneş doğdu!", 3)
        else:
            self.say("Yeni rengim nasıl olmuş?", 3)

    # --------------------------------------------------------------- döngü ---
    def quit(self):
        self.say("Görüşürüz!", 1)
        self.root.after(700, self.root.destroy)

    def tick(self):
        """Mantık sabit 30 Hz'de (hızlar, zamanlayıcılar değişmesin), çizim ~60 FPS'te ara konumlarla."""
        now = time.perf_counter()
        if not hasattr(self, "_last_tick"):
            self._last_tick, self._acc = now, LOGIC_DT
            try:
                ctypes.windll.winmm.timeBeginPeriod(1)   # Windows zamanlayıcısı 15 ms yerine 1 ms hassas
            except Exception:
                pass
        self._acc = min(self._acc + now - self._last_tick, 0.25)
        self._last_tick = now
        while self._acc >= LOGIC_DT:
            self._acc -= LOGIC_DT
            self._prev_xy = (self.x, self.y)
            self.t += 1
            self.handle_events()
            if self.t % 30 == 0:
                self.check_reminders()
                self.track_foreground()
                self.watch_screen()
            self.update()
        self.draw(self._acc / LOGIC_DT)
        self.place_bubble()
        spent = (time.perf_counter() - now) * 1000
        self.root.after(max(1, round(FRAME_MS - spent)), self.tick)

    def run(self):
        self.root.mainloop()


def _already_running():
    """Skye zaten açıksa ona sohbet penceresini açtır ve True döndür (ikinci bir Skye başlamasın)."""
    try:
        import urllib.request
        info = json.loads(webui.INFO_FILE.read_text(encoding="utf-8"))
        url, key = info["url"].split("/?k=", 1)
        req = urllib.request.Request(url + "/api/show", b"{}", {"X-Skye-Key": key, "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=3) as r:
            return r.status == 200
    except Exception:
        return False


if __name__ == "__main__":
    if not _already_running():
        Skye().run()
