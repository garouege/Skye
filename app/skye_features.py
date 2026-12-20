"""
Skye'ın yetenekleri: hatırlatmalar, uygulama/site açma, sistem durumu,
Windows ile başlatma ve genel kısayol tuşu.
"""

import ctypes
import ctypes.wintypes as wt
import datetime as dt
import json
import os
import re
import shutil
import sys
import threading
import time
import webbrowser
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
REMINDER_FILE = APP_DIR / "skye_reminders.json"

kernel32 = ctypes.WinDLL("kernel32")
user32 = ctypes.WinDLL("user32")


def norm(text):
    """Türkçe büyük/küçük harf ve kesme işareti farklarını yok say."""
    return text.replace("İ", "i").replace("I", "ı").casefold().replace("i̇", "i").replace("’", "'")


# ------------------------------------------------------------ takma adlar ---
ALIAS_FILE = APP_DIR / "skye_aliases.json"
_FOLD = str.maketrans("ışçğöüâî", "iscgouai")


def fold(text):
    """'Aşkım' ~ 'askim': Türkçe harf ve büyük/küçük farkını yok say."""
    return norm(text).translate(_FOLD).strip(" .,!?'\"")


def load_aliases():
    try:
        return json.loads(ALIAS_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_aliases(data):
    ALIAS_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


_ALIAS_TEACH = re.compile(
    r"^(?P<names>.+?)\s+(?:dediğimde|dedigimde|dersem|deyince|diyince|yazınca|yazdığımda|derken|dediğim zaman)\s+"
    r"(?P<target>.+?)(?:'?(?:y?[ıiuüae]|n[ıiuü]|y?[ae]))?(?:\s+(?:isimli|adlı|adındaki|nickli|kullanıcı adlı))?"
    r"(?:\s+(?:kullanıcı|kişi|kisi|arkadaş|hesap|kanal|sunucu)\w*)?\s+(?:olarak\s+)?"
    r"(?:anla\w*|kastet\w*|kastediyorum|bil\w*|algıla\w*|düşün\w*)\s*[.!]*$", re.IGNORECASE)
_ALIAS_TEACH2 = re.compile(   # "naz, meow demek" / "naz = meow" / "naz'ın takma adı meow"
    r"^(?P<names>.+?)\s*(?:=|\s+demek(?:tir)?\s*:?)\s*(?P<target>[^\s].*?)(?:\s+demek(?:tir)?)?\s*[.!]*$", re.IGNORECASE)


# "adneinin gerçek adı adnan", "adnein'in asıl ismi adnan", "adnan aslında adnein", "adnan = adnein":
# kullanıcı adı (hedef) ve kişinin gerçek adı (takma ad) - ikisi de tek kelime
_ALIAS_REAL = re.compile(r"^\s*(?P<target>[^\s']+)(?:'n?[ıiuü]n|[ıiuü]n)\s+(?:gerçek|gercek|asıl|asil|esas|normal)\s+"
                         r"(?:adı|adi|ismi)\s+"
                         r"(?P<names>[^\s]+?)(?:'?(?:dır|dir|dur|dür|tır|tir|tur|tür))?\s*[.!]*$", re.IGNORECASE)
_ALIAS_ACTUALLY = re.compile(r"^\s*(?P<names>[^\s]+)\s+(?:aslında|asında|yani)\s+(?P<target>[^\s]+?)"
                             r"(?:'?(?:dır|dir|dur|dür|tır|tir|tur|tür))?\s*[.!]*$", re.IGNORECASE)


def parse_alias(text):
    """'naz veya askim dediğimde meow isimli kullanıcıyı anla' -> (['naz', 'askim'], 'meow').
    'adneinin gerçek adı adnan' / 'adnan aslında adnein' -> (['adnan'], 'adnein')."""
    t = text.strip()
    m = _ALIAS_REAL.match(t) or _ALIAS_ACTUALLY.match(t)
    if m:
        name, target = m.group("names").strip(" '\""), m.group("target").strip(" '\"")
        if name and target and norm(name) != norm(target) and len(target) <= 40:
            return [name], target
    m = _ALIAS_TEACH.match(t) or (_ALIAS_TEACH2.match(t) if re.search(r"(=|\bdemek)", t) else None)
    if not m:
        return None
    names = [n.strip(" '\"") for n in re.split(r"\s*(?:,|\bveya\b|\bya da\b|\byada\b|\bve\b|/)\s*", m.group("names"))]
    names = [n for n in names if n and len(n) <= 30]
    target = m.group("target").strip(" '\"")
    target = re.sub(r"\s+(isimli|adlı|adındaki)$", "", target)
    if not names or not target or len(target) > 40:
        return None
    return names, target


def add_aliases(names, target):
    data = load_aliases()
    for n in names:
        data[fold(n)] = target
    save_aliases(data)


def remove_aliases(names):
    data = load_aliases()
    for n in names:
        data.pop(fold(n), None)
    save_aliases(data)


def alias_keys_in(text):
    """Cümlede geçen takma adlar: {gerçek ad (fold): [söylenen ad, ...]} ('naza selam yaz' -> {'meow': ['naz']}).
    Takma ad eskiyebilir (kişi adını değiştirir): ajan gerçek adı bulamazsa söylenen adı da dener."""
    out = {}
    for tok in (text or "").split():
        tok = tok.strip(".,!?")
        hit = alias_of(tok) if tok else None
        if hit:
            target, suf = hit
            key = fold(re.sub(r"'.*$", "", tok))
            if suf and key.endswith(suf):
                key = key[:-len(suf)]
            out.setdefault(fold(target), [])
            if key and key not in out[fold(target)]:
                out[fold(target)].append(key)
    return out


_NEW_NAME_RES = [
    re.compile(r"[\"“‘']([^\"”’']{1,40})[\"”’']"),                                       # tırnak içinde
    re.compile(r"(?i)\b(?:ismini|adını|adini|nickini|takma adını)\s+(?:da\s+)?(\S+?)\s+"
               r"(?:yaptım|yaptim|koydum|değiştirdim|degistirdim|verdim|olarak)"),         # ismini Naz yaptım
    re.compile(r"(?i)\b(?:adı|adi|ismi|nicki)\s+(?:artık\s+|artik\s+|şimdi\s+|simdi\s+)?(\S+?)\s*"
               r"(?:oldu|olarak|diye|$|[,.])"),                                             # adı artık nazaskim oldu
    re.compile(r"(?i)(?:^|\s)(\S+?)\s+(?:olarak|diye)\s+(?:kaydettim|değiştirdim|degistirdim|görünüyor|"
               r"gorunuyor|geçiyor|geciyor|yazıyor|yaziyor)"),                              # Naz olarak görünüyor
    re.compile(r"(?i)\b\S+\s+değil\W*\s*(?:artık\s+|artik\s+|o\s+)?(\S+?)(?:[,.!]|\s|$)"),  # meow değil Naz
]
_NOT_NAME = {"artık", "artik", "senin", "için", "icin", "o", "bu", "şu", "onun", "benim", "adı", "ismi", "ve"}


def new_name_in(text):
    """Kişinin yeni adını söyleyen cevaptan adı çıkar: 'meow değil artık ismini Naz yaptım ...' -> 'Naz'.
    Bulamazsa None."""
    for rx in _NEW_NAME_RES:
        for m in rx.finditer(text or ""):
            v = m.group(1).strip(" \"'“”‘’.,:!")
            if v and fold(v) not in _NOT_NAME and len(v) <= 40:
                return v
    return None


def alias_of(word):
    """'naza', 'askimin' -> 'meow' (ek almış hâller de)."""
    data = load_aliases()
    w = fold(re.sub(r"'.*$", "", word))
    if w in data:
        return data[w], ""
    for k, v in data.items():
        if w.startswith(k) and fold(word)[len(k):].lstrip("'") in _ALIAS_SUFFIXES:
            return v, fold(word)[len(k):].lstrip("'")
    return None


_ALIAS_SUFFIXES = {"", "a", "e", "ya", "ye", "i", "ı", "yi", "yı", "u", "yu", "in", "nin", "ın", "nın", "un", "nun",
                   "la", "le", "yla", "yle", "dan", "den", "da", "de", "im", "ım", "ime", "ima", "imin", "imi",
                   "ima", "ma", "me", "ya", "nı", "ni", "na", "ne"}
_ALIAS_SUFFIXES = {s.translate(_FOLD) for s in _ALIAS_SUFFIXES}


def apply_aliases(text):
    """Cümledeki takma adları gerçek adla değiştir: 'naza selam yaz' -> "meow'a selam yaz"."""
    if not load_aliases():
        return text
    out = []
    for tok in text.split(" "):
        hit = alias_of(tok) if tok else None
        if hit:
            target, suf = hit
            if "'" in tok:                       # "Naz'a" -> "meow'a"
                suf = tok.split("'", 1)[1].rstrip(".,!?")
            out.append(f"{target}'{suf}" if suf else target)
        else:
            out.append(tok)
    return " ".join(out)


# ------------------------------------------------- son yapılan işler (hafıza) ---
# Uygulama içinde yapılan işler hatırlanır: "discordda meow'a selam yaz" yapıldıktan sonra
# "naz'a şunu da yaz" denince hangi uygulama olduğu buradan bulunur (her uygulama için aynı).
TASK_FILE = APP_DIR / "skye_recent_tasks.json"
RECENT_TASK_SECS = 45 * 60


def load_tasks():
    try:
        return json.loads(TASK_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def remember_task(app, person=None):
    """Bir uygulamada iş yapıldı (person: mesajın gerçekten gönderildiği kişi)."""
    if not app:
        return
    data = load_tasks()
    now = time.time()
    data["son"] = {"app": app, "person": person, "time": now}
    if person:
        data.setdefault("kisiler", {})[fold(person)] = {"name": person, "app": app, "time": now}
    TASK_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def remember_target(app, person):
    """Son görevde kiminle uğraşıldı (iş başarısız olsa da): 'bul ve selam yaz' gibi devam cümleleri için."""
    if not person:
        return
    data = load_tasks()
    data["hedef"] = {"app": app, "person": person, "time": time.time()}
    TASK_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def _plan_person(plan):
    """Plandaki mesajın gideceği kişi: MESAJ'dan hemen önceki GIT."""
    for i, (k, a) in enumerate(plan or []):
        if k == "GIT" and i + 1 < len(plan) and plan[i + 1][0] == "MESAJ":
            return a
    return None


def fill_followup(goal, plan_fn):
    """Kişisi söylenmemiş devam cümlesi ('steamden bul ve selam yaz'): az önceki görevin kişisini ekle.
    Döner: (yeni_cümle, kişi) ya da (goal, None). Hiçbir uygulamaya özel değil: sadece cümle yapısına bakar."""
    h = load_tasks().get("hedef") or {}
    p = h.get("person")
    if not p or time.time() - h.get("time", 0) > RECENT_TASK_SECS:
        return goal, None
    app = app_in_text(goal)
    if app and h.get("app") and fold(app[1]) != fold(h["app"]):
        return goal, None                                  # başka bir uygulama: o kişi değil
    plan = plan_fn(goal)
    if plan is not None and (_plan_person(plan) or not any(k == "MESAJ" for k, _ in plan)):
        return goal, None                                  # kişi zaten var ya da kişiyle ilgili değil
    if plan is None and re.search(r"(?<!\S)bul(?!\S)", goal, re.I):
        cand = re.sub(r"(?<!\S)bul(?!\S)", f"{p} isimli kişiyi bul", goal, count=1, flags=re.I)
    elif plan is not None:
        cand = f"{p} isimli kişiyi bul ve {goal}"
    else:
        return goal, None
    if fold(_plan_person(plan_fn(cand)) or "") == fold(p):
        return cand, p
    return goal, None


_SEND_REQ = re.compile(r"^(?P<who>\S+)\s+(?P<msg>.+?)\s+(?:diye\s+)?(?:mesaj(?:ı|ını)?\s+)?"
                       r"(?:yaz(?:ıp)?(?:\s+gönder)?|gönder|yolla|ilet|söyle|de)"
                       r"(?:sana|sene|ar mısın|er misin|ır mısın|ir misin|abilir misin|ebilir misin)?"
                       r"(?:\s+(?:lütfen|hemen))?$")
_DATIVE = ("a", "e", "ya", "ye", "na", "ne")
_NOT_RECIPIENT = {"bana", "sana", "ona", "bize", "size", "onlara", "kendine", "kendime", "buna", "suna", "ekrana",
                  "buraya", "oraya", "suraya", "google'a", "internete"}


def recall_task(text):
    """'naz'a ... yaz' gibi uygulama adı geçmeyen bir mesaj isteği: kişiye daha önce hangi uygulamadan
    yazıldıysa (ya da az önce hangi uygulamada mesajlaşılıyorsa) o uygulamayı ve kişiyi döndür."""
    t = norm(apply_aliases(text)).strip(" .!?")
    if app_in_text(t):
        return None                      # uygulama zaten söylenmiş: normal yol
    m = _SEND_REQ.match(t)
    if not m or fold(m.group("who")) in _NOT_RECIPIENT:
        return None
    who = m.group("who")
    data = load_tasks()
    people = data.get("kisiler", {})
    if "'" in who:
        base, suf = who.split("'", 1)
        if suf not in _DATIVE:
            return None
        base = fold(base)
    else:                                # "meowa": tanıdığımız biri, yoksa (yakın bir mesaj işi varsa) yönelme eki at
        w = fold(who)
        base = next((k for k in people if w.startswith(k) and w[len(k):] in _DATIVE), None)
        if not base:
            cut = [(w[:-len(s)], s) for s in _DATIVE if w.endswith(s) and len(w) - len(s) >= 3]
            hp = fold((data.get("hedef") or {}).get("person") or "")
            # "adneine" -> "adnein" (ünsüzden sonra -e), "ayşeye" -> "ayşe" (ünlüden sonra -ye)
            ok = [b_ for b_, s in cut if b_ == hp] or \
                 [b_ for b_, s in cut if (len(s) == 1) == (b_[-1] not in "aeıioöuü") and not s.startswith("n")]
            if not ok:
                return None
            base = ok[0]
    if base in people:
        p = people[base]
        return p["app"], p["name"], f"{p['name']} ile daha önce {p['app']} üzerinden mesajlaşmıştık"
    now = time.time()
    hedef = data.get("hedef") or {}
    if hedef.get("app") and fold(hedef.get("person") or "") == base and now - hedef.get("time", 0) < RECENT_TASK_SECS:
        return hedef["app"], hedef["person"], f"az önce {hedef['app']} üzerinden {hedef['person']} ile uğraşıyorduk"
    for last in (data.get("son") or {}, hedef):
        if last.get("app") and last.get("person") and now - last.get("time", 0) < RECENT_TASK_SECS:
            return last["app"], base, f"az önce {last['app']} üzerinden mesajlaşıyorduk"
    return None


# ------------------------------------------------------------ hatırlatmalar ---
class Reminders:
    def __init__(self):
        try:
            self.items = json.loads(REMINDER_FILE.read_text(encoding="utf-8"))
        except Exception:
            self.items = []

    def save(self):
        REMINDER_FILE.write_text(json.dumps(self.items, ensure_ascii=False, indent=1), encoding="utf-8")

    def add(self, due_ts, text):
        self.items.append({"due": due_ts, "text": text})
        self.items.sort(key=lambda r: r["due"])
        self.save()

    def pop_due(self):
        now = time.time()
        due = [r for r in self.items if r["due"] <= now]
        if due:
            self.items = [r for r in self.items if r["due"] > now]
            self.save()
        return due

    def clear(self):
        self.items = []
        self.save()

    def describe(self):
        if not self.items:
            return "Kurulu hatırlatma yok."
        lines = [f"{dt.datetime.fromtimestamp(r['due']).strftime('%d.%m %H:%M')}  {r['text']}" for r in self.items]
        return "Kurulu hatırlatmalar:\n" + "\n".join(lines)


def at_clock(hh, mm):
    """Bugün (geçtiyse yarın) saat hh:mm'in zaman damgası."""
    now = dt.datetime.now()
    t = now.replace(hour=int(hh) % 24, minute=int(mm) % 60, second=0, microsecond=0)
    if t <= now:
        t += dt.timedelta(days=1)
    return t.timestamp()


UNITS = {"saniye": 1, "sn": 1, "dakika": 60, "dk": 60, "saat": 3600, "sa": 3600}


def parse_reminder(text):
    """API'siz durum için basit hatırlatma çözümleyici. (zaman, metin) ya da None."""
    t = norm(text)
    if not re.search(r"hatırlat|uyar|haber ver", t):
        return None
    m = re.search(r"(\d+)\s*(saniye|sn|dakika|dk|saat|sa)\b\s*(sonra|içinde)?", t)
    if m:
        due = time.time() + int(m.group(1)) * UNITS[m.group(2)]
    else:
        m = re.search(r"saat\s*(\d{1,2})[:.](\d{2})", t)
        if not m:
            return None
        due = at_clock(m.group(1), m.group(2))
    msg = t[:m.start()] + " " + re.sub(r"^\s*'[a-zçğıöşü]*", "", t[m.end():])
    msg = re.sub(r"\b(bana|lütfen|hatırlat(ır mısın|ır mısin|ırmısın)?|uyar|haber ver|'?d[ae])\b", " ", msg)
    msg = re.sub(r"\s+", " ", msg).strip(" ,.!?") or "Hatırlatma zamanı!"
    return due, msg[0].upper() + msg[1:]


# --------------------------------------------------------- uygulama açma ---
# Site adları elle yazılmaz: bilgisayarda öyle bir program yoksa sitenin adresi internetten bulunur
# (skye_web.site_adresi) ve buraya kaydedilir; bir dahakine beklemeden açılır. ad -> adres
SITES_FILE = APP_DIR / "skye_sites.json"
try:
    SITES = {k: v for k, v in json.loads(SITES_FILE.read_text(encoding="utf-8")).items() if isinstance(v, str)}
except (OSError, ValueError):
    SITES = {}


def save_site(name, url):
    """İnternetten öğrenilen site adresini kaydet ('youtube' -> 'https://www.youtube.com')."""
    SITES[name] = url
    try:
        SITES_FILE.write_text(json.dumps(SITES, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError:
        pass

_shortcut_cache = {"t": 0, "items": {}}
# Başlat menüsündeki TÜM uygulamalar (Store/paketli uygulamalar dahil; bunların kısayol dosyası olmaz).
# Windows'tan almak ~1-2 sn sürdüğü için arka planda okunur: ad -> (görünen ad, "shell:AppsFolder\<AppID>")
_start_apps = {"t": 0, "items": {}, "busy": False}
APPS_FOLDER = "shell:AppsFolder\\"


def _load_start_apps():
    import subprocess
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command",
                              "Get-StartApps | Select-Object Name, AppID | ConvertTo-Json -Compress"],
                             capture_output=True, timeout=20, creationflags=0x08000000)
        data = json.loads(out.stdout.decode("utf-8", "replace") or "[]")
        if isinstance(data, dict):
            data = [data]
        items = {}
        for d in data:
            name, aid = (d.get("Name") or "").strip(), d.get("AppID") or ""
            n = norm(name)
            if n and aid and "uninstall" not in n and "kaldır" not in n:
                items.setdefault(n, (name, APPS_FOLDER + aid))
        _start_apps.update(items=items, t=time.time())
        _shortcut_cache["t"] = 0          # bir sonraki aramada listeye katılsın
    except Exception:
        _start_apps["t"] = time.time()
    finally:
        _start_apps["busy"] = False


def refresh_start_apps(wait=False):
    """Başlat menüsü uygulamalarını (10 dakikada bir) arka planda yenile."""
    if _start_apps["busy"] or time.time() - _start_apps["t"] < 600:
        return
    _start_apps["busy"] = True
    th = threading.Thread(target=_load_start_apps, daemon=True)
    _start_apps["thread"] = th
    th.start()
    if wait:
        th.join(25)


def _wait_start_apps():
    th = _start_apps.get("thread")
    if th is not None and th.is_alive():
        th.join(25)


def app_label(path):
    """Bir kısayolun/uygulamanın görünen adı."""
    if path.startswith(APPS_FOLDER):
        for name, p in _start_apps["items"].values():
            if p == path:
                return name
        return path.split("!")[-1]
    return Path(path).stem


def shortcuts():
    """Başlat menüsü ve masaüstündeki kısayollar + paketli uygulamalar: ad -> yol (5 dakikada bir yenilenir)."""
    refresh_start_apps()
    if time.time() - _shortcut_cache["t"] < 300:
        return _shortcut_cache["items"]
    roots = [Path(os.environ.get("APPDATA", "")) / r"Microsoft\Windows\Start Menu\Programs",
             Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")) / r"Microsoft\Windows\Start Menu\Programs",
             Path(os.environ.get("USERPROFILE", "")) / "Desktop",
             Path(os.environ.get("PUBLIC", r"C:\Users\Public")) / "Desktop"]
    items = {}
    for root in roots:
        try:
            for p in root.rglob("*"):
                if p.suffix.lower() in (".lnk", ".url", ".appref-ms"):
                    name = norm(p.stem)
                    if "uninstall" in name or "kaldır" in name:
                        continue
                    items.setdefault(name, str(p))
        except OSError:
            continue
    for n, (_, path) in _start_apps["items"].items():     # kısayolu olmayan (Store) uygulamalar
        items.setdefault(n, path)
    _shortcut_cache.update(t=time.time(), items=items)
    return items


def clean_target(name):
    t = norm(name).strip(" .!?\"")
    t = re.sub(r"'.*$", "", t)  # "chrome'u" -> "chrome"
    t = re.sub(r"\b(uygulamasını|uygulaması|programını|programı|sitesini|sitesi|bana|lütfen|bir)\b", " ", t)
    return re.sub(r"\s+", " ", t).strip()


# Sadece Windows'un kendi araçlarının Türkçe adları. Üçüncü parti uygulama/oyun kısaltması YOK:
# "lol", "vscode", "cs2" gibi adlar bilgisayarda bulunamazsa internetten öğrenilip kaydedilir (learn_app_name).
ALIASES = {
    "not defteri": "notepad", "hesap makinesi": "calc", "ayarlar": "ms-settings:", "dosya gezgini": "explorer",
    "gezgin": "explorer", "cmd": "cmd", "komut istemi": "cmd", "terminal": "wt", "görev yöneticisi": "taskmgr",
    "paint": "mspaint",
}


# Kısayolu olmasa da Windows'un bildiği programlar
SYSTEM_APPS = {"notepad": "Not Defteri", "calc": "Hesap Makinesi", "explorer": "Dosya Gezgini", "cmd": "Komut İstemi",
               "taskmgr": "Görev Yöneticisi", "mspaint": "Paint", "wt": "Terminal", "ms-settings:": "Ayarlar"}


def find_target(name, only=None):
    """Açılacak şeyi bulur: ('app'|'site'|'url', görünen ad, yol/adres) ya da None.
    Aynı adda hem uygulama hem site varsa kurulu uygulama seçilir. only='app' / 'site': sadece o tür."""
    t = clean_target(name)
    if not t:
        return None
    if _start_apps["t"] == 0:          # açılıştan hemen sonra: uygulama listesi gelmeden siteye kaçmasın
        refresh_start_apps(wait=True)
        _wait_start_apps()
    if only == "site":
        for cand in (t, t[:-1], t[:-2]):
            if cand in SITES:
                return "site", cand.capitalize(), SITES[cand]
        return None
    for cand in (t, t.replace(" ", ""), t[:-1], t[:-2]):     # "vscodu", "spotifyı" gibi ekli hâller
        if len(cand) >= 2 and cand in ALIASES:
            t = ALIASES[cand]
            break
    if t in SYSTEM_APPS:
        return "app", SYSTEM_APPS[t], t
    learned = _learned_name(t) if only != "site" else None     # internetten öğrenilmiş ad ("riot" -> Riot Client)
    if learned and learned != t:
        found = find_target(learned, "app")
        if found:
            return found
    found = _find_target(t, only)
    if found:
        return found
    # ekli hâl ("riotu", "obsyi"): eki atıp aynı aramayı tekrarla
    for cut in _cuts(t):
        found = _find_target(cut, only)
        if found:
            return found
    if only != "site":                        # kısayolu olmayan kurulu programlar (kayıt defterinden)
        try:
            ip = installed_programs()
        except Exception:
            ip = {}
        hit = t if t in ip else next(iter(sorted((n for n in ip if n.startswith(t + " ")), key=len)), None)
        if hit and len(t) >= 3:
            return "app", hit.title(), ip[hit]
    # "counter strike 2" ~ "Counter-Strike 2": noktalama ve boşlukları yok sayarak karşılaştır
    flat = re.sub(r"[\W_]+", "", t)
    if len(flat) >= 3:
        sc = shortcuts()
        flats = {re.sub(r"[\W_]+", "", n): n for n in sorted(sc, key=len, reverse=True)}
        for cand in (flat, flat[:-1], flat[:-2], flat[:-3]):    # önce tam eşleşme, sonra ekleri kırp
            if cand in flats:
                n = flats[cand]
                return "app", app_label(sc[n]), sc[n]
    exe = shutil.which(t) or shutil.which(t.replace(" ", ""))   # PATH'te olan programlar (code, python...)
    if exe:
        return "app", Path(exe).stem, exe
    return None


_SUFFIXES = ("dan", "den", "tan", "ten", "nda", "nde", "da", "de", "ta", "te", "ya", "ye", "yı", "yi", "yu", "yü",
             "nı", "ni", "nu", "nü", "na", "ne", "ı", "i", "u", "ü", "a", "e")    # 'defterine', 'makinesine'
_APP_SUFFIX = re.compile(r"(dan|den|tan|ten|nda|nde|da|de|ta|te|ya|ye|yı|yi|yu|yü|nı|ni|nu|nü|ı|i|u|ü|a|e)$")
_NOT_APP = {"ayarlar", "ayar", "code", "word", "terminal", "gezgin", "dm", "mesaj",
            "skye"}     # Skye'ın kendisi: cümlede adı geçse de üzerinde iş yapılacak uygulama değil


def app_in_text(text):
    """Cümlede adı geçen uygulama ya da site (sadece kesin eşleşmeler): ('app'|'site', ad, yol) ya da None.
    'discorddan dm'ye gir' -> Discord, 'youtube'a gir' -> YouTube. Uygulamaya özel kod yok: kısayol listesinden."""
    words = re.findall(r"[\w'.+-]+", norm(text))
    sc = shortcuts()
    flats = {re.sub(r"[\W_]+", "", n): n for n in sc}
    grams = [" ".join(words[i:i + 2]) for i in range(len(words) - 1)] + words
    for g in grams:
        base = re.sub(r"'.*$", "", g)
        # her olası eki ayrı dene: "discorda" -> "discord" ('da' değil 'a' eki), "steamde" -> "steam"
        cuts = [base[:-len(s)] for s in _SUFFIXES if base.endswith(s) and len(base) - len(s) >= 3]
        for cand in dict.fromkeys([base] + cuts):
            if len(cand) < 3 or cand in _NOT_APP:
                continue
            if (cand in ALIASES or cand in SITES or re.sub(r"[\W_]+", "", cand) in flats or cand in SYSTEM_APPS
                    or _learned_name(cand)):
                found = find_target(cand)
                if found:
                    return found
    # adın ilk kelimesi söylenmiş ("riot" -> "Riot Client"): o kelimeyle başlayan en fazla iki program varsa
    # ya da adın içindeki ayırt edici bir kelime ("chrome" -> "Google Chrome", 5+ harf)
    firsts, anyw = {}, {}
    for n in sc:
        parts = n.split(" ")
        firsts.setdefault(parts[0], []).append(n)
        for w in set(parts[1:]):
            anyw.setdefault(w, []).append(n)
    for g in words:
        base = re.sub(r"'.*$", "", g)
        for cand in dict.fromkeys([base] + _cuts(base)):
            hits = firsts.get(cand, []) or (anyw.get(cand, []) if len(cand) >= 5 else [])
            if len(cand) >= 4 and cand not in _NOT_APP and cand not in _CMD_WORDS and 1 <= len(hits) <= 2:
                n = min(hits, key=len)
                return "app", app_label(sc[n]), sc[n]
    # "ayarlar" tek başına uygulama sayılmaz ("discord ayarlarına gir" o uygulamanın ayarı). Ama başka uygulama
    # adı geçmeyen "ayarlarda bluetooth sayfasını aç" ya da "windows ayarlarını aç" sistemin Ayarlar'ıdır.
    if _SYS_SETTINGS.search(norm(text)):
        return find_target("ayarlar")
    return None


_SYS_SETTINGS = re.compile(r"(?:^|\b(?:windows|sistem|bilgisayar(?:ın|ımın)?)\s+)ayar(?:lar)?(?:ın|ını|ında|ından|da|dan|"
                           r"ı|a|ına)?\b(?:\s+\S+){0,5}?\s+(?:sayfa|bölüm|kısım|kısm|aç|gir|git|göster)", re.I)


# komutlarda sık geçen kelimeler: bir programın adının ilk kelimesi olsalar da ("hesap makinesi") program sayılmaz
_CMD_WORDS = {"hesap", "hesab", "oturum", "çıkış", "giriş", "dosya", "klasör", "ayar", "yeni", "ekran", "mesaj",
              "bilgisayar", "sistem", "kayıt", "ses", "müzik", "video", "resim", "fotoğraf", "oyun", "uygulama",
              "program", "site", "sayfa", "pencere", "şimdi", "sonra", "lütfen", "bana", "şunu", "bunu"}


# ------------------------------------------------------- Türkçe kök bulma ---
# Çekim ekleri (uzundan kısaya). Kurallarla: hiçbir kelimeye özel liste yok. "hesabıma" -> "hesap",
# "riot'taki" -> "riot", "kütüphanesinden" -> "kütüphane", "listelerimizden" -> "liste".
_EKLER = sorted(set("""
lerimizden larımızdan lerinizden larınızdan lerinden larından lerimden larımdan lerine larına lerini larını
lerinde larında lerden lardan lerde larda lere lara leri ları ler lar
imizden ımızdan umuzdan ümüzden imize ımıza umuza ümüze imizi ımızı umuzu ümüzü imiz ımız umuz ümüz
sinden sından sunden sünden inden ından unden ünden
sine sına sune süne ine ına une üne sini sını sunu sünü ini ını unu ünü sinde sında sunda sünde inde ında unda ünde
imden ımdan umdan ümden ime ıma uma üme imi ımı umu ümü imde ımda umda ümde im ım um üm
den dan ten tan nden ndan de da te ta nde nda ye ya ne na yi yı yu yü ni nı nu nü
deki daki teki taki ki si sı su sü in ın un ün nin nın nun nün yle yla le la e a i ı u ü
""".split()), key=len, reverse=True)
_YUMUSAK = {"b": "p", "c": "ç", "d": "t", "ğ": "k"}


def kok(word, en_az=3):
    """Kelimenin kökü (yaklaşık): ekleri sondan atar, yumuşamış ünsüzü geri çevirir. Karşılaştırma içindir."""
    w = norm(word).strip(" .,!?:;\"'“”").replace("̇", "")
    w = re.sub(r"'.*$", "", w)                     # "riot'taki" -> "riot"
    # en fazla iki ek ("hesap-lar-ımdan"); ilk ekten sonra sadece çoğul/iyelik gibi 3+ harfli ekler atılır
    # (yoksa "kütüphane-sinden" -> "kütüphane" -> "kütüpha" diye kök de yenir)
    for i in range(2):
        for ek in _EKLER:
            if (i == 0 or len(ek) >= 3) and w.endswith(ek) and len(w) - len(ek) >= en_az:
                w = w[:-len(ek)]
                break
        else:
            break
    if len(w) >= 3 and w[-1] in _YUMUSAK and w[-2] in "aeıioöuü":
        w = w[:-1] + _YUMUSAK[w[-1]]               # "hesab" -> "hesap", "kitab" -> "kitap"
    return w


def ayni_kelime(a, b):
    """İki kelime aynı kelimenin farklı çekimleri mi: 'hesap' ~ 'hesaba', 'alt' ~ 'altına', 'riot' ~ "riot'taki"."""
    a = norm(a).replace("ı", "i").replace("\u0307", "").strip("'’")
    b = norm(b).replace("ı", "i").replace("\u0307", "").strip("'’")
    if not a or not b:
        return False
    if a == b or kok(a).replace("ı", "i") == kok(b).replace("ı", "i"):
        return True
    kisa, uzun = (a, b) if len(a) <= len(b) else (b, a)
    if len(kisa) < 3:
        return False
    if uzun.startswith(kisa) and _sadece_ek(uzun[len(kisa):]):        # kök + ekler ("liste-lerimizden")
        return True
    soft = {"p": "b", "ç": "c", "t": "d", "k": "ğ"}.get(kisa[-1])    # "hesap" -> "hesab-a"
    return bool(soft) and len(kisa) >= 4 and uzun.startswith(kisa[:-1] + soft) and _sadece_ek(uzun[len(kisa):])


def _sadece_ek(rest, derin=0):
    """Kalan kısım yalnızca çekim eklerinden mi oluşuyor ('lerimizden' evet, 'htar' hayır)."""
    if not rest:
        return True
    if derin >= 4:
        return False
    for ek in list(_EKLER) + ["m", "n", "y", "s", "mız", "miz", "nız", "niz"]:
        e = ek.replace("ı", "i")
        if rest.startswith(e) and _sadece_ek(rest[len(e):], derin + 1):
            return True
    return False


def kokler(text):
    """Metindeki kelimelerin kökleri (ı/i farkı yok sayılır)."""
    return [kok(w).replace("ı", "i") for w in re.findall(r"[\w'’]+", text or "")]


# ------------------------------------------- kullanıcının öğrettiği davranış kuralları ---
# "birine bir uygulamadan bir şey yaz dediğimde o kişiyi bulmadan önce arkadaş listesini bulman lazım":
# bu bir sohbet cevabı değil, iş yaparken uyulacak bir kural. Hiçbir uygulamaya özel değil.
RULES_FILE = APP_DIR / "skye_rules.json"
_RULE_RE = re.compile(r"^(?P<when>.+?)\s+(?:dediğimde|dedigimde|dersem|deyince|diyince|denince|istediğimde|"
                      r"istedigimde|yaptığında|yaptiginda|yaparken|yazarken|ederken)\s+(?P<do>.+?)\s*[.!]*$", re.I)
# talimat işareti: zorunluluk / sıra / "-malısın" ("bulman lazım", "önce ... aç", "listeye bakmalısın")
_RULE_DO = re.compile(r"(?i)\b(lazım|lazim|gerek\w*|zorunda\w*|önce|once|sonra|ilk olarak|her zaman|asla|sakın)\b|"
                      r"\w+m[ae]l[ıi]s[ıi]n\b|\w+m[ae]n\s+(lazım|lazim|gerek)")
# "bir uygulamadan birine bir şey yaz": belirli bir şey değil, bir iş türü
_RULE_WHEN = re.compile(r"(?i)\b(birine|birini|birisine|bir kişi\w*|bir uygulama\w*|bir şey|bir sey|herhangi|her\s+\w+)\b")
_RULE_STOP = {"bir", "şey", "sey", "herhangi", "her", "birisi", "biri", "o", "bu", "şu", "da", "de", "ve", "ile",
              "uygulama", "kişi", "kisi", "dediğimde", "dersem", "zaman", "mi", "mı"}
# Aynı işi anlatan fiiller: "birine bir şey yaz" kuralı "naza seni sevdiğimi söyle" işinde de geçerli
_RULE_SAME = {k: "yaz" for k in ("yaz", "söy", "söyle", "soyle", "gönder", "gonder", "ilet", "yol", "yolla",
                                  "mesaj")}


def parse_rule(text):
    """'X dediğimde Y yapman lazım' -> (when, do) ya da None. Sadece talimat gibi görünenler (yoksa sohbet öğretimi)."""
    m = _RULE_RE.match((text or "").strip())
    if not m:
        return None
    when, do = m.group("when").strip(" '\""), m.group("do").strip(" '\"")
    if _RULE_DO.search(do) and _RULE_WHEN.search(when):
        return when, do
    return None


def load_rules():
    try:
        return json.loads(RULES_FILE.read_text(encoding="utf-8"))
    except Exception:
        return []


def add_rule(when, do):
    rules = [r for r in load_rules() if fold(r["when"]) != fold(when)]
    rules.append({"when": when, "do": do, "at": time.strftime("%Y-%m-%d %H:%M")})
    RULES_FILE.write_text(json.dumps(rules[-50:], ensure_ascii=False, indent=1), encoding="utf-8")


def rules_for(goal):
    """Bu işe uyan kurallar: kuralın 'ne zaman' kısmındaki anlamlı kelimelerden biri (kök olarak) işte de geçiyor."""
    g = {_RULE_SAME.get(k, k) for k in kokler(norm(goal))}
    out = []
    for r in load_rules():
        keys = {_RULE_SAME.get(k, k) for k in kokler(norm(r["when"])) if k not in _RULE_STOP and len(k) >= 2}
        if keys & g:
            out.append(r)
    return out


# ------------------------------------------- sohbete yazılan şifreleri gizleme ---
MASK = "••••••"
_SECRET_RE = re.compile(r"(?i)\b((?:ş|s)ifre\w*|parola\w*|password\w*|passwd|pin\s*kod\w*|pin)"
                        r"((?:\s*[:=]\s*|\s+)(?:(?:de|da|olarak|ise|ki|is|:)\s+)?)"
                        r"()(\"[^\"]+\"|“[^”]+”|'[^']+'|[^\s\"'“”]+)")
# şifre sözcüğünden sonra gelen ama şifre olmayan kelimeler ("şifremi unuttum", "şifre kutusuna yaz")
_NOT_SECRET = re.compile(r"(?i)^(yaz\w*|gir\w*|kutu\w*|alan\w*|kısm\w*|yer\w*|unut\w*|değiş\w*|sıfırla\w*|nedir|ne|"
                         r"nasıl|göster\w*|kaydet\w*|sil\w*|ekle\w*|bu|şu|o|ile|için|yok|var|gerek\w*|iste\w*|"
                         r"doğru\w*|yanlış\w*|hatalı|lazım|mı|mi|mu|mü|ve|veya|ya|yerine|olsun|bul\w*|öğren\w*|"
                         r"oluştur\w*|belirle\w*|koy\w*|hesab\w*|hesap\w*|ekran\w*|bölüm\w*)$")


def mask_secrets(text):
    """Sohbete yazılmış şifreyi gizle: 'şifreye de abc.123 yaz' -> 'şifreye de •••••• yaz'.
    Döner: (gizlenmiş metin, gizlendi mi). Şifre hiçbir kayda, modele ya da internete gitmesin diye."""
    hit = False

    def sub(m):
        nonlocal hit
        if _NOT_SECRET.match(m.group(4)) or m.group(4) == MASK:
            return m.group(0)
        hit = True
        return f"{m.group(1)}{m.group(2)}{MASK}"
    return _SECRET_RE.sub(sub, text or ""), hit


def _cuts(word):
    """Türkçe ekleri atılmış hâller (en az 3 harf kalır): 'riotu' -> ['riot'], 'steamden' -> ['steam', ...]."""
    return [word[:-len(s)] for s in _SUFFIXES if word.endswith(s) and len(word) - len(s) >= 3]


# ------------------------------------------- bilinmeyen uygulama adını öğrenme ---
LEARNED_FILE = APP_DIR / "skye_app_names.json"
_GENERIC_NAMES = {"windows", "microsoft", "settings", "ayarlar", "uninstall", "readme", "help", "yardım", "website",
                  "web sitesi", "launcher", "update", "updater", "setup", "kurulum", "documentation", "license"}


def _learned():
    try:
        return json.loads(LEARNED_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _learned_name(t):
    d = _learned()
    for cand in [t] + _cuts(t):
        if cand in d:
            return d[cand]
    return None


def installed_programs():
    """Kayıt defterindeki kurulu programlar (Başlat menüsünde kısayolu olmayanlar dahil): ad -> exe yolu."""
    if time.time() - _installed_cache["t"] < 600:
        return _installed_cache["items"]
    import winreg
    items = {}
    keys = [(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
            (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall")]
    for hive, path in keys:
        try:
            root = winreg.OpenKey(hive, path)
        except OSError:
            continue
        for i in range(winreg.QueryInfoKey(root)[0]):
            try:
                sub = winreg.OpenKey(root, winreg.EnumKey(root, i))
                name = winreg.QueryValueEx(sub, "DisplayName")[0]
                try:
                    icon = winreg.QueryValueEx(sub, "DisplayIcon")[0]
                except OSError:
                    icon = ""
            except OSError:
                continue
            exe = re.sub(r",\s*-?\d+$", "", str(icon)).strip().strip('"')
            if (name and exe.lower().endswith(".exe") and os.path.isfile(exe)
                    and not re.search(r"unins|uninstall|setup|update", Path(exe).name, re.I)):
                # "audacity 3.7.6", "winrar 7.23 (64 bit)" -> "audacity", "winrar"
                short = re.sub(r"\s*\((x64|x86|64[- ]?bit|32[- ]?bit)\)|\s+v?\d+(\.\d+)+.*$", "", norm(name)).strip()
                items.setdefault(short or norm(name), exe)
    _installed_cache.update(t=time.time(), items=items)
    return items


_installed_cache = {"t": 0, "items": {}}


def learn_app_name(said, fetch):
    """Bilgisayarda bulunamayan bir uygulama adını internetten öğren. fetch(ad) -> arama sonuçlarının metni.
    Sonuçlarda en çok geçen (ve söylenen adla en çok örtüşen) kurulu program seçilir, ad kaydedilir.
    Uygulamaya özel hiçbir bilgi yok. Döner: (bulunan find_target sonucu, öğrenilen ad) ya da (None, None)."""
    t = clean_target(said)
    if not t:
        return None, None
    found = find_target(t, "app")
    if found:
        return found, None
    def fold(x):                          # büyük I / İ farkı karşılaştırmayı bozmasın ("FACEIT" -> "faceıt")
        return x.replace("ı", "i").replace("\u0307", "")
    text = ""
    for cand in dict.fromkeys([t] + _cuts(t)):
        text = fold(norm(fetch(cand) or ""))
        if text:
            break
    if not text:
        return None, None
    flat_text = re.sub(r"[\W_]+", "", text)
    pool = dict(shortcuts())
    for n, exe in installed_programs().items():
        pool.setdefault(n, exe)
    said_words = {fold(w) for w in re.findall(r"\w+", t) if len(w) >= 2} | {fold(c) for c in _cuts(t)}
    best, best_score = None, 0.0
    for name in pool:
        n = fold(name)
        flat = re.sub(r"[\W_]+", "", n)
        if len(flat) < 3 or n in _GENERIC_NAMES or re.search(r"uninstall|kaldır|readme|help|yardım", n):
            continue
        hits = len(re.findall(r"(?<!\w)" + re.escape(n) + r"(?!\w)", text))
        if not hits and len(flat) >= 5:
            hits = flat_text.count(flat) * 0.5          # "teamspeak 3" ~ "teamspeak3"
        if not hits:
            continue
        words = set(re.findall(r"\w+", n))
        overlap = any(w.startswith(s) or s.startswith(w) for w in words for s in said_words if len(w) >= 2)
        if not overlap and hits < 2:      # adı hiç benzemeyen program: sonuçlarda birden çok geçmeli
            continue
        score = min(hits, 6) + (4 if overlap else 0) + min(len(flat), 20) / 20
        if score > best_score:
            best, best_score = name, score
    if not best or best_score < 1.5:
        return None, None
    d = _learned()
    d[t] = best
    try:
        LEARNED_FILE.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError:
        pass
    path = pool[best]
    return ("app", app_label(path) if path in shortcuts().values() else best.title(), path), best


def _find_target(t, only=None):
    if only != "app" and re.fullmatch(r"(https?://)?[\w-]+(\.[\w-]+)+(/\S*)?", t):
        return "url", t, t if t.startswith("http") else "https://" + t
    sc = shortcuts()
    if t in sc:
        return "app", app_label(sc[t]), sc[t]
    starts = sorted((n for n in sc if n.startswith(t)), key=len)
    if starts:
        return "app", app_label(sc[starts[0]]), sc[starts[0]]
    if t in SITES and only != "app":
        return "site", t.capitalize(), SITES[t]
    contains = sorted((n for n in sc if t in n), key=len)
    if contains and len(t) >= 3:
        return "app", app_label(sc[contains[0]]), sc[contains[0]]
    # son çare: ekleri kırp ("discordu" -> "discord")
    for cut in (1, 2):
        if len(t) > cut + 2 and t[:-cut] in sc:
            return "app", app_label(sc[t[:-cut]]), sc[t[:-cut]]
    return None


def open_target(found):
    kind, label, where = found
    if kind == "app" or not where.startswith("http"):
        os.startfile(where)
    else:
        webbrowser.open(where)
    return label


# Genel web araması ve Skye'ın bilgi kaynağı Vikipedi. Başka bir sitenin içinde arama ("X'te kedi ara")
# siteye özel adresle değil, DuckDuckGo'nun site kısayoluyla (!ad) yapılır: her site için aynı kod.
SITE_SEARCH = "https://duckduckgo.com/?q=!{site}+{q}"
SEARCH_URLS = {
    "google": "https://www.google.com/search?q={}",
    "vikipedi": "https://tr.wikipedia.org/w/index.php?search={}",
    "wikipedia": "https://tr.wikipedia.org/w/index.php?search={}",
    "internet": "https://www.google.com/search?q={}",
}
RANDOM_TOPICS = ["kara delikler nasıl oluşur", "ahtapotlar neden bu kadar zeki", "Göbeklitepe kaç yıllık",
                 "Mars'ta su var mı", "bal arıları nasıl dans eder", "ışık hızı nedir",
                 "piramitler nasıl yapıldı", "yunuslar nasıl uyur", "kuzey ışıkları neden oluşur",
                 "dünyanın en derin noktası neresi", "kar taneleri neden altıgen"]
_VAGUE = re.compile(r"(^$|herhangi|merak ettiğin|merak ettiğim|istediğin|ne istersen|sen seç|kendin seç|rastgele|"
                    r"ilginç bir|güzel bir|bir konu|^(bir|bi)\s*(şey|şeyi|şeyler|şeyleri)$|^bi(ş|r ş)ey(i|ler)?$|^birşey)")


def parse_search(text):
    """'google'ı aç ve X yaz', 'youtube'da X ara', 'internette X araştır ve öğren' ->
    (motor, sorgu ya da None=rastgele, öğrensin mi). Arama değilse None."""
    t = norm(text).strip(" .!?")
    t = re.sub(r"\bac\b", "aç", t)
    sites = "|".join(re.escape(s) for s in sorted(SITES, key=len, reverse=True) if len(s) >= 3 and " " not in s)
    m = re.search(r"\b(google|vikipedi|wikipedia|internet" + ("|" + sites if sites else "") + r")", t)
    if not m:
        # motor söylenmeden: "bir şeyler araştır", "kara delikleri araştır", "uzay hakkında araştırma yap"
        a = re.fullmatch(r"(?:bana\s+|sen\s+)?(.*?)\s*(?:hakkında\s+|ile ilgili\s+)?(araştır\w*|araştırma yap\w*)\b(.*)", t)
        if not a or re.search(r"\b(dosya|klasör|bilgisayar)", t):
            return None
        query = re.sub(r"(ı|i|u|ü|yı|yi|yu|yü|nı|ni)$", "", a.group(1)) if len(a.group(1)) > 6 else a.group(1)
        query = query.strip(" '\"")
        return "google", (None if _VAGUE.search(query) else query), True
    if not re.search(r"\b(ara|arat|araştır|yaz|öğren)\w*", t[m.end():]):
        return None
    engine = m.group(1)
    rest = t[m.end():]
    rest = re.sub(r"^['\w]*", "", rest, count=1)        # 'ı, 'da, te, ...
    rest = re.sub(r"^\s*(aç(ıp|ar mısın)?|açtıktan sonra)\s*(ve\s+)?", "", rest)
    rest = re.sub(r"^\s*(sonra\s+)?((arama\s+)?(motoru|kutusu|çubuğu|kısmı|yeri)\w*|kısmına|kutusuna|yerine)\s*", "", rest)
    rest = re.sub(r"^\s*(arama\s+)?(motoru|kutusu|çubuğu|kısmı)\w*\s*", "", rest)
    q = re.match(r"\s*(?P<q>.*?)\s*(diye\s+)?\b(ara|arat|araştır|yaz)\w*\b(?P<tail>.*)$", rest)
    if q:
        query, tail = q.group("q"), q.group("tail")
    else:                                   # "google'da öğren X" gibi
        query, tail = re.sub(r"\böğren\w*", "", rest), rest
    query = re.sub(r"^(bana|lütfen|şunu|şu)\s+", "", query.strip(" '\""))
    learn = bool(re.search(r"öğren|anlat|oku|özetle|bilgi ver|söyle|araştır", tail + " " + t))
    if _VAGUE.match(query):
        query = None
    return engine, query, learn


def search_url(engine, query):
    import urllib.parse
    if engine not in SEARCH_URLS and engine in SITES:         # öğrenilmiş bir sitenin içinde arama
        return SITE_SEARCH.format(site=re.sub(r"[\W_]+", "", engine), q=urllib.parse.quote_plus(query))
    return SEARCH_URLS.get(engine, SEARCH_URLS["google"]).format(urllib.parse.quote_plus(query))


# ------------------------------------------------ masaüstünde dosya işleri ---
def desktop_dir():
    """Kullanıcının gerçek Masaüstü klasörü (OneDrive'a taşınmış olsa bile)."""
    buf = ctypes.create_unicode_buffer(260)
    try:
        if ctypes.windll.shell32.SHGetFolderPathW(None, 0x10, None, 0, buf) == 0 and buf.value:
            return Path(buf.value)
    except Exception:
        pass
    return Path.home() / "Desktop"


def _safe_name(name, default):
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", (name or "").strip()).strip(" .")
    return name[:80] or default


def _free_path(p):
    """Var olan bir dosyanın üzerine yazma: 'not (2).txt' gibi yeni ad bul."""
    if not p.exists():
        return p
    for i in range(2, 100):
        q = p.with_name(f"{p.stem} ({i}){p.suffix}")
        if not q.exists():
            return q
    return p


def create_file(name, content=""):
    name = _safe_name(name, "yeni dosya.txt")
    if "." not in name:
        name += ".txt"
    p = _free_path(desktop_dir() / name)
    p.write_text(content[:20000], encoding="utf-8")
    return p


def create_folder(name):
    p = _free_path(desktop_dir() / _safe_name(name, "Yeni Klasör"))
    p.mkdir(parents=True)
    return p


def find_desktop_file(name):
    """Masaüstünde adı en çok benzeyen dosya/klasör."""
    import difflib
    want = norm(_safe_name(name, ""))
    items = list(desktop_dir().iterdir())
    for it in items:
        if norm(it.name) == want or norm(it.stem) == want:
            return it
    names = {norm(it.name): it for it in items}
    hit = difflib.get_close_matches(want, list(names), n=1, cutoff=0.5)
    return names[hit[0]] if hit else None


def parse_file(text):
    """'masaüstünde not diye bir dosya oluştur ve içine merhaba yaz', 'text dosyası oluştur',
    'oyunlar adında klasör oluştur' -> ('file', ad, içerik) / ('folder', ad) / None."""
    raw = text.strip().rstrip(".!")
    t = norm(raw)
    if not re.search(r"\b(oluştur|olustur|yarat|yap|kaydet|aç)\w*", t):
        return None
    is_folder = re.search(r"\bklasör\w*", t) and not re.search(r"\b(dosya|txt|text|metin belgesi)\w*", t)
    if not is_folder and not re.search(r"\b(dosya\w*|txt|text dosya\w*|metin belgesi\w*|not dosya\w*)\b", t):
        return None
    if re.search(r"\b(sil|taşı|kopyala|bul)\w*\b", t) or re.search(r"dosyayı aç|dosyamı aç|onu aç", t):
        return None
    content = ""
    m = re.search(r"\b(?:içine|içerisine|içinde)\s+(.+?)\s*(?:yaz\w*|ekle\w*|olsun|bulunsun|koy\w*)?\s*$", raw,
                  re.IGNORECASE)
    if m:
        content = m.group(1).strip(" '\":")
        raw_head = raw[:m.start()]
    else:
        raw_head = raw
    name = ""
    m = re.search(r"([\w\-. ]+\.\w{2,4})\b", raw_head)
    if m and not re.search(r"\s", m.group(1).strip()[-6:]):
        name = m.group(1).strip()
    if not name:
        m = re.search(r"(?:^|\s)['\"]?([\w\- ]{1,40}?)['\"]?\s+(?:adında|adlı|isimli|diye|ismiyle|adıyla)\b", raw_head,
                      re.IGNORECASE)
        if m:
            name = re.sub(r"^(masaüstünde|masaüstüne|bir|yeni)\s+", "", m.group(1).strip(), flags=re.IGNORECASE)
    name = re.sub(r"^(masaüstünde|masaüstüne|bana|bir|yeni)\s+", "", name, flags=re.IGNORECASE).strip()
    if is_folder:
        return "folder", name or "Yeni Klasör"
    ext = next((e for k, e in ((r"\bpython\b", ".py"), (r"\bhtml\b", ".html"), (r"\b(javascript|js)\b", ".js"),
                               (r"\bbat\b", ".bat")) if re.search(k, t)), ".txt")
    if name and "." not in name:
        name += ext
    return "file", name or f"yeni dosya{ext}", content


def parse_open(text):
    """'chrome'u aç', 'youtube açar mısın' gibi istekler -> açılacak hedef adı."""
    t = norm(text).strip(" .!?")
    m = re.search(r"(.+?)\s+(aç|ac|açar mısın|acar mısın|açsana|acsana|açabilir misin|başlat|çalıştır)\b", t)
    if not m:
        return None
    target = m.group(1)
    target = re.sub(r"^(bana|şu|lütfen|hemen)\s+", "", target)
    if re.search(r"\b(pencere|ikon|simge|masaüstü)", target):
        return None
    return target


# ---------------------------------------------------------- sistem durumu ---
class MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [("dwLength", wt.DWORD), ("dwMemoryLoad", wt.DWORD), ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong), ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong), ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong), ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]


class SYSTEM_POWER_STATUS(ctypes.Structure):
    _fields_ = [("ACLineStatus", ctypes.c_ubyte), ("BatteryFlag", ctypes.c_ubyte),
                ("BatteryLifePercent", ctypes.c_ubyte), ("SystemStatusFlag", ctypes.c_ubyte),
                ("BatteryLifeTime", wt.DWORD), ("BatteryFullLifeTime", wt.DWORD)]


def _cpu_times():
    idle, kern, user = wt.FILETIME(), wt.FILETIME(), wt.FILETIME()
    kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kern), ctypes.byref(user))
    v = lambda f: (f.dwHighDateTime << 32) | f.dwLowDateTime
    return v(idle), v(kern) + v(user)


def system_status():
    """Bilgisayarın anlık durumu (biraz bekler: çağrıyı arka planda yap)."""
    i1, t1 = _cpu_times()
    time.sleep(0.5)
    i2, t2 = _cpu_times()
    cpu = 100 * (1 - (i2 - i1) / max(1, t2 - t1))

    mem = MEMORYSTATUSEX()
    mem.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
    kernel32.GlobalMemoryStatusEx(ctypes.byref(mem))
    used = (mem.ullTotalPhys - mem.ullAvailPhys) / 2 ** 30
    total = mem.ullTotalPhys / 2 ** 30

    lines = [f"İşlemci: %{cpu:.0f}",
             f"Bellek: {used:.1f} / {total:.1f} GB (%{mem.dwMemoryLoad})"]
    try:
        du = shutil.disk_usage(os.environ.get("SystemDrive", "C:") + "\\")
        lines.append(f"Disk C: {du.free / 2 ** 30:.0f} GB boş / {du.total / 2 ** 30:.0f} GB")
    except OSError:
        pass
    ps = SYSTEM_POWER_STATUS()
    if kernel32.GetSystemPowerStatus(ctypes.byref(ps)) and ps.BatteryFlag != 128 and ps.BatteryLifePercent != 255:
        charging = " (şarj oluyor)" if ps.ACLineStatus == 1 else ""
        lines.append(f"Pil: %{ps.BatteryLifePercent}{charging}")
    kernel32.GetTickCount64.restype = ctypes.c_ulonglong
    up = kernel32.GetTickCount64() // 1000
    lines.append(f"Açık kalma süresi: {up // 3600} sa {up % 3600 // 60} dk")

    mood = "Her şey yolunda görünüyor."
    if cpu > 85 or mem.dwMemoryLoad > 90:
        mood = "Bilgisayar epey yorulmuş; gereksiz uygulamaları kapatmak iyi gelebilir."
    elif mem.dwMemoryLoad > 75:
        mood = "Bellek biraz dolu ama idare ediyor."
    return "\n".join(lines) + "\n" + mood


# ------------------------------------------------------ Windows ile başlat ---
def _startup_file():
    return Path(os.environ.get("APPDATA", "")) / r"Microsoft\Windows\Start Menu\Programs\Startup\Skye.vbs"


def startup_enabled():
    return _startup_file().exists()


def set_startup(enabled, script):
    f = _startup_file()
    if enabled:
        pyw = Path(sys.executable).with_name("pythonw.exe")
        exe = pyw if pyw.exists() else Path(sys.executable)
        f.write_text(f'CreateObject("WScript.Shell").Run """{exe}"" ""{script}""", 0\n', encoding="utf-8")
    elif f.exists():
        f.unlink()


# ---------------------------------------------------------- kısayol tuşu ---
MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x4000
WM_HOTKEY = 0x0312
# sırayla denenir; başka bir uygulama kullanıyorsa sıradakine geçilir
HOTKEYS = [("Ctrl + Alt + Boşluk", MOD_CONTROL | MOD_ALT, 0x20),
           ("Ctrl + Shift + Boşluk", MOD_CONTROL | MOD_SHIFT, 0x20),
           ("Alt + Shift + S", MOD_ALT | MOD_SHIFT, 0x53)]


def start_hotkey(callback):
    """Boştaki ilk kısayola basılınca callback() çağrılır (arka plan iş parçacığından!).
    Kaydedilen kısayolun adını, hiçbiri boş değilse None döndürür."""
    status = {"done": False, "label": None}

    def loop():
        for label, mods, vk in HOTKEYS:
            if user32.RegisterHotKey(None, 1, mods | MOD_NOREPEAT, vk):
                status["label"] = label
                break
        status["done"] = True
        if not status["label"]:
            return
        msg = wt.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == WM_HOTKEY:
                callback()

    threading.Thread(target=loop, daemon=True).start()
    for _ in range(100):
        if status["done"]:
            break
        time.sleep(0.01)
    return status["label"]
