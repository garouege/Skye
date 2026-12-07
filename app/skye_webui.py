"""
Skye'ın HTML/CSS sohbet penceresi (deneme).

İki parçası var:
1) Bridge: Skye'ın içinde çalışan küçük yerel sunucu (yalnızca 127.0.0.1). Sohbet penceresine (ui/ klasörü)
   dosyaları sunar, mesajları Skye'a iletir, Skye'ın cevaplarını canlı olarak pencereye yollar (SSE).
   Her istek açılışta üretilen rastgele bir anahtar ister: başka bir web sayfası Skye'a mesaj gönderemez.
2) Bu dosya tek başına çalıştırılınca (pythonw skye_webui.py) pywebview ile pencereyi açar.
   Pencere ayrı bir süreçtir: pywebview de Tkinter de ana iş parçacığını ister.
Skye'ın beyni (model, ajan, dosyalar, internet) hiç değişmez; mesajlar Skye.send() yolundan geçer.
"""
import base64
import io
import json
import mimetypes
import os
import queue
import secrets
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse

APP_DIR = Path(__file__).resolve().parent
UI_DIR = APP_DIR / "ui"
TEX_DIR = APP_DIR / "textures"
INFO_FILE = APP_DIR / "skye_webui.json"      # pencerenin bağlanacağı adres ve anahtar (her açılışta yenilenir)
DROP_DIR = APP_DIR / "gelen_dosyalar"         # sohbete sürüklenip bırakılan dosyaların kopyası
BG_DIR = APP_DIR / "arka_plan"                # sohbet penceresinin özel arka plan resmi (seçilen resmin küçültülmüş kopyası)
BG_FILE = BG_DIR / "ozel.jpg"


def bg_path(cfg):
    """Özel arka plan seçiliyse ve dosyası duruyorsa yolu, yoksa None."""
    return BG_FILE if cfg.get("bg_v") and BG_FILE.is_file() else None


def save_dropped(name, raw):
    """Sohbete bırakılan dosyayı kaydet -> yolu. Ad temizlenir (klasör kısmı ve Windows'un yasak karakterleri
    atılır); aynı adda dosya varsa üstüne yazılmaz, sonuna (2), (3)... eklenir."""
    import re
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", Path(name).name).strip(" .") or "dosya"
    stem, ext = os.path.splitext(name)
    DROP_DIR.mkdir(exist_ok=True)
    p, i = DROP_DIR / name, 2
    while p.exists():
        p, i = DROP_DIR / f"{stem} ({i}){ext}", i + 1
    p.write_bytes(raw)
    return p


class Bridge:
    """Skye ile HTML pencere arasındaki köprü. app: Skye nesnesi; theme(): {'accent', 'night'}."""

    def __init__(self, app, chats, theme):
        self.app, self.chats, self.theme = app, chats, theme
        self.key = secrets.token_urlsafe(24)
        self.clients = []                     # her açık sohbet penceresi için bir olay kuyruğu
        self.lock = threading.Lock()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), self._handler())
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]
        self.url = f"http://127.0.0.1:{self.port}/?k={self.key}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        try:
            INFO_FILE.write_text(json.dumps({"url": self.url, "pid": os.getpid()}), encoding="utf-8")
        except OSError:
            pass

    # ------------------------------------------------------- Skye'dan gelenler ---
    def active(self):
        return bool(self.clients)

    def emit(self, ev):
        """Bütün açık pencerelere bir olay yolla (her iş parçacığından çağrılabilir)."""
        with self.lock:
            for q in self.clients:
                q.put(ev)

    def line(self, kind, text, title=None, image=None):
        self.emit({"t": "line", "kind": kind, "text": text, "title": title, "image": self.img_url(image)})

    def stream(self, text, final=False):
        self.emit({"t": "stream", "text": text, "final": final})

    def img_url(self, path):
        return f"/file?k={self.key}&p={quote(str(path))}" if path else None

    def open_window(self, page=None):
        """Pencereyi ayrı bir süreçte aç. page: 'settings' / 'knowledge' ile açılsın."""
        import subprocess
        exe = Path(sys.executable)
        pyw = exe.with_name("pythonw.exe")
        url = self.url + (f"&p={page}" if page else "")
        subprocess.Popen([str(pyw if pyw.exists() else exe), str(APP_DIR / "skye_webui.py"), url],
                         cwd=str(APP_DIR), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self._opened = time.time()

    @staticmethod
    def available():
        """pywebview kurulu mu (sohbet penceresi onunla açılır)."""
        import importlib.util
        return importlib.util.find_spec("webview") is not None

    @staticmethod
    def find_window():
        """Açık HTML sohbet penceresinin tutamacı (yoksa None). Tk pencereleri de 'Skye' adlı olduğu için
        pywebview'in WinForms penceresi sınıf adından tanınır."""
        import ctypes
        import ctypes.wintypes as wt
        u = ctypes.windll.user32
        found = []
        proto = ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)

        def cb(h, _):
            if u.GetWindowTextLengthW(h) == 4:
                t = ctypes.create_unicode_buffer(8)
                u.GetWindowTextW(h, t, 8)
                c = ctypes.create_unicode_buffer(64)
                u.GetClassNameW(h, c, 64)
                if t.value == "Skye" and c.value.startswith("WindowsForms10.Window"):
                    found.append(h)
            return True
        u.EnumWindows(proto(cb), 0)
        return found[0] if found else None

    def show(self, page=None, toggle=False):
        """Pencereyi göster: kapalıysa aç, arkadaysa öne getir. toggle=True: zaten öndeyse küçült
        (Skye'a tıklayınca/kısayolla aç-kapa). page verilirse o sayfa açılır."""
        import ctypes
        import skye_pc as pc
        u = ctypes.windll.user32
        h = self.find_window()
        if h is None:
            if time.time() - getattr(self, "_opened", 0) > 6:     # açılmakta olan pencereyi ikinci kez açma
                self.open_window(page)
            return
        if page:
            self.emit({"t": "page", "page": page})
        # Küçültme / geri getirme pencerenin kendi başlık düğmeleri gibi WM_SYSCOMMAND ile yapılır:
        # dışarıdan ShowWindow ile geri getirilen WebView2 içeriği yeniden çizilmiyor, pencere boş kalıyordu.
        WM_SYSCOMMAND, SC_MINIMIZE, SC_RESTORE = 0x0112, 0xF020, 0xF120
        if toggle and not page and u.GetForegroundWindow() == h and not u.IsIconic(h):
            u.SendMessageW(h, WM_SYSCOMMAND, SC_MINIMIZE, 0)
            return
        if u.IsIconic(h):
            u.SendMessageW(h, WM_SYSCOMMAND, SC_RESTORE, 0)
            time.sleep(0.15)
        pc.focus(h)

    # ----------------------------------------------------------- durum özeti ---
    def state(self):
        app = self.app
        chat = app.cur_chat
        lines = []
        for ln in list(chat["lines"])[-200:]:
            kind, text = ln[0], ln[1]
            title = ln[2] if len(ln) > 2 else None
            image = ln[3] if len(ln) > 3 else None
            lines.append({"kind": kind, "text": text, "title": title, "image": self.img_url(image)})
        return {"chat": {"id": chat["id"], "title": chat.get("title", "Sohbet"), "lines": lines},
                # boş sohbetler yalnızca kullanıcı "Yeni sohbet"e bastıysa listede görünür; silmeden sonra kendiliğinden
                # açılan boş sohbet görünmez (sohbet kalmayınca liste boş, sohbet alanında karşılama ekranı)
                "chats": [dict(c, when=self.chats.when(c["updated"])) for c in self.chats.listing()
                          if c.get("n") or c.get("shown") or c.get("pinned")],
                "busy": self.busy(), "theme": self.theme()}

    def busy(self):
        app = self.app
        return bool(app.busy or getattr(app, "state", "") == "think")

    # ------------------------------------------------- ayarlar ve öğrendikleri ---
    TOGGLES = ("chatter", "passive_learning", "screen_access", "screen_watch", "screen_watch_vision",
               "mouse_access", "screen_comments")

    def run_main(self, fn, timeout=20):
        """fn'i Skye'ın ana iş parçacığında çalıştır ve sonucunu bekle (Tk ile çakışmasın)."""
        box, done = {}, threading.Event()

        def call():
            try:
                box["r"] = fn()
            except Exception as e:      # hata pencereye mesaj olarak gider
                box["e"] = str(e)
            done.set()
        self.app.later(call)
        if not done.wait(timeout):
            raise TimeoutError("Skye meşgul, birazdan tekrar dene.")
        if "e" in box:
            raise RuntimeError(box["e"])
        return box.get("r")

    def _mod(self):
        return sys.modules[type(self.app).__module__]      # skye.py (save_config, DEFAULTS, NAME...)

    def settings(self):
        import skye_features as feat
        import skye_render as rnd
        app, mod = self.app, self._mod()
        cfg = app.config
        return {
            "theme": self.theme(),
            "accent": cfg.get("accent", mod.DEFAULTS["accent"]),
            "accents": rnd.ACCENTS, "styles": rnd.STYLES,
            "toggles": {k: bool(cfg.get(k, mod.DEFAULTS.get(k, True))) for k in self.TOGGLES},
            "startup": feat.startup_enabled(),
            "hotkey": app.hotkey,
            "learned": app.brain.learned_count(), "total": len(app.brain.pairs),
            "facts": [text for _, _, text in app.brain.fact_items()],
            "accounts": self._accounts(),          # şifreler asla gönderilmez
        }

    @staticmethod
    def _accounts():
        try:
            import skye_accounts
            return skye_accounts.listele()
        except Exception:
            return []

    def knowledge(self, needle="", only=True):
        app = self.app
        needle = (needle or "").strip().casefold()
        rows = []
        for m in app.macros.items():
            line = f"{m['name']}  →  " + " ; ".join(m["steps"])
            if not needle or needle in line.casefold():
                rows.append({"kind": "macro", "key": m["name"], "q": m["name"], "a": " ; ".join(m["steps"]),
                             "tag": "komut", "low": False})
        for i, p in reversed(list(enumerate(app.brain.pairs))):
            if only and p["src"] == "temel":
                continue
            a = p["a"].replace("||", " / ")
            if needle and needle not in f"{p['q']} {a}".casefold():
                continue
            tag = {"öğretildi": "öğretti", "sohbet": "sohbetten", "temel": "temel"}.get(p["src"], p["src"])
            rows.append({"kind": "pair", "key": i, "q": p["q"], "a": a, "tag": tag, "score": round(p["score"], 1),
                         "low": p["score"] < 0.5})
        return {"rows": rows[:500], "count": len(rows), "macros": len(app.macros.items()),
                "learned": app.brain.learned_count()}

    def do(self, op, d):
        """HTML penceredeki bir ayar/düğme işlemi. Ana iş parçacığında çalışır."""
        import skye_features as feat
        app, mod = self.app, self._mod()
        llm = sys.modules.get("skye_llm")
        after = []                                     # işlemden sonra pencereye gidecek olaylar

        if op == "theme":
            app.set_theme(d.get("accent") or app.config.get("accent", mod.DEFAULTS["accent"]),
                          d.get("night"), d.get("style"))
        elif op == "lang":
            lang = "en" if d.get("lang") == "en" else "tr"
            app.config["lang"] = lang
            mod.save_config(app.config)
            import skye_i18n
            skye_i18n.set_lang(lang)
        elif op == "toggle":
            key, val = d.get("key"), bool(d.get("value"))
            if key not in self.TOGGLES:
                raise ValueError("Bilinmeyen ayar")
            app.config[key] = val
            mod.save_config(app.config)
        elif op == "startup":
            feat.set_startup(bool(d.get("value")), Path(sys.modules[type(app).__module__].__file__).resolve())
        elif op == "forget_learned":
            app.brain.forget_learned()
            app.say("Her şeyi unuttum… Baştan öğretir misin?", 4)
        elif op == "fact_delete":
            items = app.brain.fact_items()
            i = int(d.get("index", -1))
            if 0 <= i < len(items):
                kind, key, _ = items[i]
                app.brain.forget_item(kind, key)
        elif op == "facts_clear":
            data = app.brain.data
            data["facts"].clear()
            data["likes"].clear()
            data["notes"].clear()
            app.brain.save()
        elif op == "chat_clear":
            app.brain.data["log"] = []
            app.brain.save()
            app.cur_chat["lines"] = []
            app.cur_chat["llm"] = []
            if llm is not None:
                llm.gecmisi_ayarla([])
            self.chats.save(app.cur_chat)
            app.say("Bu sohbetin geçmişini sildim.", 3)
            after.append({"t": "reset", "state": self.state()})
        elif op == "reminders_clear":
            app.reminders.clear()
            app.say("Tüm hatırlatmaları sildim.", 3)
        elif op == "forget":
            if d.get("kind") == "macro":
                app.macros.remove(str(d.get("key")))
            else:
                app.brain.forget(int(d.get("key")))
        elif op == "teach":
            q, a = str(d.get("q", "")).strip(), str(d.get("a", "")).strip()
            if not (q and a):
                raise ValueError("İki kutuyu da doldur.")
            app.brain.teach(q, a)
            app.express("mutlu")
            app.say("Öğrendim, teşekkürler!", 3)
        elif op == "chat_delete":
            if str(d.get("id")) == self.chats.TASKS_ID:
                raise ValueError("İstekler ve Görevler sohbeti silinemez")
            app.delete_chat(str(d.get("id")))
            after.append({"t": "chats", "chats": self.state()["chats"], "title": app.cur_chat.get("title")})
        elif op == "chat_rename":
            if str(d.get("id")) == self.chats.TASKS_ID:
                raise ValueError("Bu sohbetin adı değiştirilemez")
            app.rename_chat(str(d.get("id")), str(d.get("title", "")))
            after.append({"t": "chats", "chats": self.state()["chats"], "title": app.cur_chat.get("title")})
        elif op == "stop":                             # durdur düğmesi
            app.stop_work()
        elif op == "edit":                             # kullanıcı eski mesajını düzenleyip yeniden gönderdi
            app.edit_resend(int(d.get("from_end", -1)), str(d.get("text", "")), d.get("chat"))
        elif op == "bg_set":                           # üç nokta menüsü: özel arka plan resmi
            from PIL import Image, ImageOps
            raw = base64.b64decode(str(d.get("data", "")).split(",", 1)[-1])
            d["data"] = None
            img = ImageOps.exif_transpose(Image.open(io.BytesIO(raw))).convert("RGB")
            img.thumbnail((2560, 2560))                # pencere için yeterli; dosya küçük kalsın
            BG_DIR.mkdir(exist_ok=True)
            img.save(BG_FILE, "JPEG", quality=90)
            app.config["bg_v"] = int(time.time())     # sürüm: pencere resmi yeniden yüklesin
            mod.save_config(app.config)
        elif op == "bg_clear":                         # temanın kendi arka planına dön (kopya dosya yerinde kalır)
            app.config.pop("bg_v", None)
            mod.save_config(app.config)
        elif op == "tex_set":                          # üç nokta menüsü: temanın arka plan resimlerinden biri
            import skye_textures
            skye_textures.sec(app.config, app.config.get("style", "aero"), bool(app.config.get("night", False)),
                              str(d.get("id", "")))
            app.config.pop("bg_v", None)                # özel resim seçiliyse bırak: seçilen görünsün
            mod.save_config(app.config)
        elif op == "tex_tint":                         # seçili resim temanın rengine boyansın mı (resim başına)
            import skye_textures
            style, night = app.config.get("style", "aero"), bool(app.config.get("night", False))
            skye_textures.boya_ayarla(app.config, skye_textures.secili(app.config, style, night),
                                      bool(d.get("value")))
            mod.save_config(app.config)
        elif op == "chat_alpha":                       # sohbet kutusu saydamlığı (%0 = temanın kendisi)
            app.config["chat_alpha"] = max(0, min(90, int(d.get("value", 0))))
            mod.save_config(app.config)
        elif op == "account_add":
            import skye_accounts
            skye_accounts.ekle(d.get("label"), d.get("app"), d.get("user"), d.get("password"))
            d["password"] = None              # bu istekten sonra bellekte de tutma
        elif op == "account_delete":
            import skye_accounts
            if not skye_accounts.sil(str(d.get("id"))):
                raise ValueError("Hesap bulunamadı")
        else:
            raise ValueError("Bilinmeyen işlem")
        for ev in after:
            self.emit(ev)
        return True

    # ------------------------------------------------------------ sunucu ---
    def _handler(self):
        bridge = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _ok_host(self):
                # DNS yeniden bağlama saldırısına karşı: sadece 127.0.0.1 adresiyle gelen istekler
                return self.headers.get("Host", "") in (f"127.0.0.1:{bridge.port}", f"localhost:{bridge.port}")

            def _send(self, code, body=b"", ctype="application/json; charset=utf-8", extra=None):
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                for k, v in (extra or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                if body:
                    self.wfile.write(body)

            def _json(self, obj, code=200):
                self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"))

            def _safe(self, fn):
                try:
                    return self._json(fn())
                except Exception as e:
                    import skye_i18n               # hata İngilizce arayüzde de anlaşılsın (bilinmiyorsa olduğu gibi)
                    return self._json({"ok": False, "why": skye_i18n.quick(str(e)) or str(e)}, 500)

            def _authed(self, q):
                return secrets.compare_digest((q.get("k") or [""])[0], bridge.key) or \
                    secrets.compare_digest(self.headers.get("X-Skye-Key", ""), bridge.key)

            def do_GET(self):
                if not self._ok_host():
                    return self._send(403)
                u = urlparse(self.path)
                q = parse_qs(u.query)
                path = u.path
                if path == "/" or path.startswith("/ui/"):
                    rel = "index.html" if path == "/" else path[len("/ui/"):]
                    return self._static(UI_DIR, rel)
                if path.startswith("/textures/"):
                    return self._static(TEX_DIR, path[len("/textures/"):])
                if path == "/tex":                    # temanın arka planı: seçilen resim, gerekirse renge boyanmış
                    import skye_textures
                    try:
                        p = skye_textures.resim((q.get("f") or [""])[0], (q.get("c") or [""])[0],
                                                (q.get("w") or [None])[0])
                    except Exception:
                        p = None
                    if not p:
                        return self._send(404)
                    return self._send(200, p.read_bytes(), mimetypes.guess_type(p.name)[0] or "image/jpeg",
                                      {"Cache-Control": "max-age=604800"})
                if not self._authed(q):
                    return self._send(403)
                if path == "/api/tex":                # üç nokta menüsündeki arka plan seçici
                    def tex_list():
                        import skye_textures
                        cfg = bridge.app.config
                        style, night = cfg.get("style", "aero"), bool(cfg.get("night", False))
                        color = str(cfg.get("accent", "")).lstrip("#")
                        items = skye_textures.listele(style, night)
                        for it in items:
                            it["tint"] = skye_textures.boyansin_mi(cfg, it["id"])
                            it["thumb"] = f"/tex?f={quote(it['id'])}&c={color if it['tint'] else ''}&w=320"
                        sel = None if cfg.get("bg_v") else skye_textures.secili(cfg, style, night)
                        tint = next((it["tint"] for it in items if it["id"] == sel), False)
                        return {"items": items, "sel": sel, "tint": tint}
                    return self._safe(tex_list)
                if path == "/api/state":
                    return self._json(bridge.state())
                if path == "/api/settings":
                    return self._safe(lambda: bridge.run_main(bridge.settings))
                if path == "/api/knowledge":
                    needle, only = (q.get("q") or [""])[0], (q.get("only") or ["1"])[0] == "1"
                    return self._safe(lambda: bridge.run_main(lambda: bridge.knowledge(needle, only)))
                if path == "/api/events":
                    return self._events()
                if path == "/file":
                    return self._file((q.get("p") or [""])[0])
                if path == "/bg":                     # özel arka plan resmi
                    p = bg_path(bridge.app.config)
                    if not p:
                        return self._send(404)
                    return self._send(200, p.read_bytes(), "image/jpeg", {"Cache-Control": "max-age=86400"})
                self._send(404)

            def _static(self, root, rel):
                p = (root / rel).resolve()
                if root.resolve() not in p.parents or not p.is_file():
                    return self._send(404)
                ctype = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
                if ctype.startswith("text/") or ctype in ("application/javascript",):
                    ctype += "; charset=utf-8"
                self._send(200, p.read_bytes(), ctype)

            def _file(self, raw):
                # sadece sohbete eklenen fotoğraflar sunulur
                p = Path(raw).resolve()
                img_dir = bridge.chats.IMG_DIR.resolve()
                if img_dir not in p.parents or not p.is_file():
                    return self._send(404)
                self._send(200, p.read_bytes(), mimetypes.guess_type(p.name)[0] or "image/jpeg",
                           {"Cache-Control": "max-age=86400"})

            def _events(self):
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                q = queue.Queue()
                with bridge.lock:
                    bridge.clients.append(q)
                last_busy, last_id, last_upd, last_ping, last_theme = None, None, None, 0, None
                try:
                    while True:
                        try:
                            ev = q.get(timeout=0.25)
                        except queue.Empty:
                            ev = None
                        out = [ev] if ev else []
                        # Skye sohbeti değiştirip yenilemeyi kendisi gönderdiyse bu pencere o sohbette sayılır:
                        # aşağıdaki yoklama ikinci bir yenileme göndermesin (her pencere için ayrı; ortak bir işaret
                        # iki pencere açıkken birinde yenilemeyi tekrarlatıp kullanıcının satırını çift gösteriyordu)
                        if ev and ev.get("t") == "reset":
                            last_id = ev["state"]["chat"]["id"]
                        # Skye tarafındaki değişiklikleri yokla: meşgul mü, sohbet değişti mi, liste güncel mi
                        b = bridge.busy()
                        if b != last_busy:
                            out.append({"t": "busy", "busy": b})
                            last_busy = b
                        th = bridge.theme()
                        if th != last_theme:         # tema Ayarlar'dan (iki pencerenin birinden) değişti
                            if last_theme is not None:
                                out.append({"t": "theme", "theme": th})
                            last_theme = th
                        chat = bridge.app.cur_chat
                        if chat["id"] != last_id:
                            # Skye yenilemeyi kendisi gönderdiyse (sohbet değiştirip hemen satır yazarken) tekrar etme
                            if last_id is not None and getattr(bridge, "reset_id", None) != chat["id"]:
                                out.append({"t": "reset", "state": bridge.state()})
                            bridge.reset_id = None      # bir kez: sonra elle geçişlerde yine yenilensin
                            last_id = chat["id"]
                        upd = chat.get("updated")
                        if upd != last_upd:
                            if last_upd is not None:
                                out.append({"t": "chats", "chats": bridge.state()["chats"],
                                            "title": chat.get("title", "Sohbet")})
                            last_upd = upd
                        now = time.time()
                        if not out and now - last_ping > 15:
                            self.wfile.write(b": ping\n\n")
                            self.wfile.flush()
                            last_ping = now
                        for e in out:
                            self.wfile.write(b"data: " + json.dumps(e, ensure_ascii=False).encode("utf-8") + b"\n\n")
                        if out:
                            self.wfile.flush()
                except (OSError, ValueError):
                    pass
                finally:
                    with bridge.lock:
                        if q in bridge.clients:
                            bridge.clients.remove(q)

            def do_POST(self):
                if not self._ok_host():
                    return self._send(403)
                u = urlparse(self.path)
                if not self._authed(parse_qs(u.query)):
                    return self._send(403)
                n = int(self.headers.get("Content-Length") or 0)
                if n > 60_000_000:         # sürüklenen dosya en çok 40 MB (base64 ile ~53 MB)
                    return self._send(413)
                try:
                    data = json.loads(self.rfile.read(n) or b"{}")
                except ValueError:
                    return self._send(400)
                app = bridge.app
                path = u.path
                if path == "/api/send":
                    text = str(data.get("text", "")).strip()
                    import skye_features as _feat
                    text = _feat.mask_secrets(text)[0]      # şifre hiçbir kayda/modele/internete gitmesin
                    if app.busy:
                        return self._json({"ok": False, "why": "busy"})
                    # ekler: fotoğraflar (data URL listesi) ve diğer dosyalar ({name, data} listesi); eski tekli alanlar da
                    imgs = [i for i in (data.get("images") or []) + [data.get("image")] if isinstance(i, str) and i]
                    fils = [f for f in (data.get("files") or []) + [data.get("file")]
                            if isinstance(f, dict) and f.get("data")]
                    img_paths, file_paths = [], []
                    for i in imgs[:10]:
                        try:
                            from PIL import Image
                            raw = base64.b64decode(i.split(",", 1)[-1])
                            img_paths.append(bridge.chats.store_image(Image.open(io.BytesIO(raw))))
                        except Exception as e:
                            return self._json({"ok": False, "why": f"Bir fotoğrafı okuyamadım: {e}"})
                    for f in fils[:10]:
                        try:
                            file_paths.append(save_dropped(str(f.get("name") or "dosya"),
                                                           base64.b64decode(str(f["data"]).split(",", 1)[-1])))
                        except Exception as e:
                            return self._json({"ok": False, "why": f"'{f.get('name')}' dosyasını alamadım: {e}"})
                    if len(img_paths) + len(file_paths) > 1:
                        app.later(lambda: app.send_attachments(text, img_paths, file_paths))
                    elif file_paths:
                        app.later(lambda: app.send_file(text, file_paths[0]))
                    elif img_paths:
                        app.later(lambda: app.send_image(text, img_paths[0]))
                    elif text:
                        app.later(lambda: app.send(text))
                    return self._json({"ok": True})
                if path == "/api/do":
                    op = str(data.get("op", ""))
                    return self._safe(lambda: {"ok": bridge.run_main(lambda: bridge.do(op, data))})
                if path == "/api/show":          # Skye ikinci kez başlatıldı: yenisi yerine sohbet penceresini aç
                    app.later(lambda: bridge.show())
                    return self._json({"ok": True})
                if path == "/api/chat/new":
                    app.later(app.new_chat)
                    return self._json({"ok": True})
                if path == "/api/chat/open":
                    cid = str(data.get("id", ""))
                    app.later(lambda: app.switch_chat(cid))
                    return self._json({"ok": True})
                self._send(404)

        return H


# ------------------------------------------------------------ pencere ---
def _target_url():
    if len(sys.argv) > 1 and sys.argv[1].startswith("http://127.0.0.1:"):
        return sys.argv[1]
    try:
        return json.loads(INFO_FILE.read_text(encoding="utf-8"))["url"]
    except (OSError, ValueError, KeyError):
        return None


def _alive(url):
    import urllib.request
    u = urlparse(url)
    try:
        with urllib.request.urlopen(f"{u.scheme}://{u.netloc}/api/state?{u.query}", timeout=3) as r:
            return r.status == 200
    except Exception:
        return False


class WindowApi:
    """Pencerenin Windows başlık çubuğu yok; temaya uygun başlık çubuğu HTML'de çizilir (ui/titlebar.js).
    Taşıma ve boyutlandırma Windows'un kendi yoluyla yapılır (ekran kenarına yapışma dahil)."""

    _HIT = {"l": 10, "r": 11, "t": 12, "tl": 13, "tr": 14, "b": 15, "bl": 16, "br": 17}

    def __init__(self, window):
        self._w = window
        self._restore = None          # büyütülmeden önceki yer ve boyut

    @staticmethod
    def _u():
        import ctypes
        return ctypes.windll.user32

    def _hwnd(self):
        return Bridge.find_window()

    def _rect(self, h):
        import ctypes.wintypes as wt
        import ctypes
        r = wt.RECT()
        self._u().GetWindowRect(h, ctypes.byref(r))
        return r.left, r.top, r.right, r.bottom

    def _work_area(self, h):
        import ctypes
        import ctypes.wintypes as wt

        class MI(ctypes.Structure):
            _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT), ("rcWork", wt.RECT), ("dwFlags", wt.DWORD)]
        mi = MI(cbSize=ctypes.sizeof(MI))
        self._u().GetMonitorInfoW(self._u().MonitorFromWindow(h, 2), ctypes.byref(mi))
        w = mi.rcWork
        return w.left, w.top, w.right, w.bottom

    def _cursor(self):
        import ctypes
        import ctypes.wintypes as wt
        pt = wt.POINT()
        self._u().GetCursorPos(ctypes.byref(pt))
        return pt.x, pt.y

    def _grab(self, edge):
        """Taşıma/boyutlandırma başlar: fare tuşu bırakılana kadar sayfa track() çağırır.
        (Windows'un kendi taşıma döngüsü burada çalışmaz: fare tıklaması tarayıcı motorunun penceresine gider.)"""
        h = self._hwnd()
        if h:
            self._track = (h, edge, self._cursor(), self._rect(h))

    def track(self):
        t = getattr(self, "_track", None)
        if not t:
            return
        h, edge, (cx, cy), (l, top, r, b) = t
        x, y = self._cursor()
        dx, dy = x - cx, y - cy
        if edge == "move":
            self._u().SetWindowPos(h, 0, l + dx, top + dy, 0, 0, 0x0015)       # NOSIZE | NOZORDER | NOACTIVATE
            return
        try:
            k = self._u().GetDpiForWindow(h) / 96
        except Exception:
            k = 1.0
        mw, mh = int(720 * k), int(520 * k)
        if "l" in edge:
            l = min(l + dx, r - mw)
        if "r" in edge:
            r = max(r + dx, l + mw)
        if "t" in edge:
            top = min(top + dy, b - mh)
        if "b" in edge:
            b = max(b + dy, top + mh)
        self._u().SetWindowPos(h, 0, l, top, r - l, b - top, 0x0014)

    def end(self):
        self._track = None

    def setup(self):
        """Başlık çubuğu olmayan pencereye simge durumuna küçültme (görev çubuğundan da) ve yuvarlak köşe."""
        import ctypes
        h = self._hwnd()
        if not h:
            return
        u = self._u()
        u.GetWindowLongW.restype = ctypes.c_long
        style = u.GetWindowLongW(h, -16)
        u.SetWindowLongW(h, -16, style | 0x00020000 | 0x00010000 | 0x00080000)   # MINIMIZEBOX | MAXIMIZEBOX | SYSMENU
        self.set_icon()
        try:
            pref = ctypes.c_int(2)                                                # Windows 11: yuvarlak köşeler
            ctypes.windll.dwmapi.DwmSetWindowAttribute(h, 33, ctypes.byref(pref), 4)
        except Exception:
            pass

    def set_icon(self):
        """Pencerenin (ve görev çubuğunun) simgesi: ui/skye.ico. Skye tema değişince dosyayı yeni renkle yeniden
        üretir; sohbet penceresi temanın değiştiğini görünce bunu çağırır."""
        import ctypes
        h = self._hwnd()
        ico = UI_DIR / "skye.ico"
        if not h or not ico.exists():
            return False
        try:
            stamp = ico.stat().st_mtime
        except OSError:
            return False
        if stamp == getattr(self, "_icon_stamp", None):
            return False                         # dosya henüz değişmedi (Skye yazıyor olabilir): sonra tekrar
        u = self._u()
        u.LoadImageW.restype = ctypes.c_void_p
        u.SendMessageW.argtypes = (ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_void_p)
        u.SendMessageW.restype = ctypes.c_void_p
        u.DestroyIcon.argtypes = (ctypes.c_void_p,)
        for which, metric in ((1, 11), (0, 49)):     # ICON_BIG / SM_CXICON, ICON_SMALL / SM_CXSMICON
            size = u.GetSystemMetrics(metric)
            hicon = u.LoadImageW(None, str(ico), 1, size, size, 0x10)   # IMAGE_ICON, LR_LOADFROMFILE
            if hicon:
                old = u.SendMessageW(h, 0x0080, which, hicon)            # WM_SETICON
                if old and old in getattr(self, "_icons", ()):
                    u.DestroyIcon(old)
                self._icons = getattr(self, "_icons", set()) | {hicon}
        self._icon_stamp = stamp
        return True

    def drag(self):
        if self._restore:                 # büyütülmüşken sürüklenirse eski boyutuna dönüp imleçle birlikte gelsin
            import ctypes
            import ctypes.wintypes as wt
            h = self._hwnd()
            l, t, r, b = self._rect(h)
            pt = wt.POINT()
            self._u().GetCursorPos(ctypes.byref(pt))
            ow, oh = self._restore[2] - self._restore[0], self._restore[3] - self._restore[1]
            k = (pt.x - l) / max(1, r - l)
            self._restore = None
            self._u().SetWindowPos(h, 0, int(pt.x - ow * k), t, ow, oh, 0x0014)
        self._grab("move")
        return False

    def resize(self, edge):
        if not self._restore and edge in self._HIT:
            self._grab(edge)

    def minimize(self):
        h = self._hwnd()
        if h:
            self._u().PostMessageW(h, 0x0112, 0xF020, 0)    # SC_MINIMIZE

    def toggle_max(self):
        """Ekranın görev çubuğu dışındaki alanını kapla / eski hâline dön. Döndürür: büyük mü."""
        h = self._hwnd()
        if not h:
            return False
        if self._restore:
            l, t, r, b = self._restore
            self._restore = None
        else:
            self._restore = self._rect(h)
            l, t, r, b = self._work_area(h)
        self._u().SetWindowPos(h, 0, l, t, r - l, b - t, 0x0014)     # NOZORDER | NOACTIVATE
        return bool(self._restore)

    def is_max(self):
        return bool(self._restore)

    def close(self):
        self._w.destroy()


def main():
    import ctypes
    import webview
    try:   # görev çubuğunda python'un altında toplanmasın, kendi (Skye) simgesiyle dursun
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Skye.Sohbet")
    except Exception:
        pass
    url = _target_url()
    if url and _alive(url):
        w = webview.create_window("Skye", url, width=1060, height=760, min_size=(720, 520), background_color="#0e1a24",
                                  text_select=True, frameless=True, easy_drag=False)
        api = WindowApi(w)
        w.expose(api.drag, api.resize, api.track, api.end, api.minimize, api.toggle_max, api.is_max, api.close,
                 api.set_icon)

        def to_front():
            # arka planda başlatılan pencere Windows'ta öne gelmez: açılınca kendini öne getirsin
            api.setup()
            h = Bridge.find_window()
            if h:
                import skye_pc as pc
                pc.focus(h)
        w.events.shown += to_front
    else:
        webview.create_window("Skye", html="<body style='font:15px Segoe UI;background:#0e1a24;color:#dde;"
                                           "display:grid;place-items:center;height:95vh'>"
                                           "<div>Skye çalışmıyor. Önce <b>Start Skye.bat</b> ile Skye'ı başlat.</div>"
                                           "</body>", width=520, height=220)
    webview.start(private_mode=False, storage_path=str(APP_DIR / "ui" / ".webview"))


if __name__ == "__main__":
    main()
