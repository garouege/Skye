"""Skye'ın dili: Türkçe (asıl) ya da İngilizce.

Skye'ın kendi yazdığı her şey Türkçedir. Dil İngilizceyse Skye'ın sohbete yazdığı satırlar ve masaüstü balonundaki
sözleri buradan geçer: önce elle yazılmış çeviriler ve kalıplar, sonra daha önce çevrilmişler (skye_lang_cache.json),
hiçbiri yoksa yerel dil modeli çevirir ve sonuç saklanır (aynı cümle bir daha modele gitmez). Model çevirirken
sonraki satırlar sırasını bozmasın diye hepsi tek bir sırada bekler.
"""
import json
import os
import queue
import re
import threading
from pathlib import Path

LANG = "tr"
_CACHE_P = Path(__file__).resolve().parent / "skye_lang_cache.json"
_cache = None
_lock = threading.Lock()

# elle yazılmış çeviriler (sık görülen kısa sözler)
EXACT = {
    "Skye meşgul, birazdan tekrar dene.": "Skye is busy, try again in a moment.",
    "Bilinmeyen ayar": "Unknown setting",
    "Her şeyi unuttum… Baştan öğretir misin?": "I forgot everything… Will you teach me again?",
    "Tamam": "Okay", "Tamam!": "Okay!", "Tamamdır": "Done", "Tamamdır!": "Done!", "Hallettim": "Done",
    "Merhaba!": "Hello!", "Merhaba": "Hello", "Selam!": "Hi!", "Selam": "Hi",
    "Anlamadım": "I didn't get that", "Anlamadım.": "I didn't get that.",
    "Durdum.": "Stopped.", "Durdum": "Stopped",
}
# değer içeren kalıplar: (Türkçe düzenli ifade, İngilizce şablon)
# (Türkçe ekler uygulama adına göre değiştiği için kalıplar dar tutuldu; gerisini model çevirir ve saklanır)
TEMPLATES = [
    (re.compile(r"^(\d+) sn sonra hatırlatırım\.?$"), r"I'll remind you in \1 s."),
]

_TR_CHARS = re.compile(r"[ğışçöüĞİŞÇÖÜ]")
_TR_WORDS = set("""bir ve bu şu ne mi mı mu mü için ile da de değil var yok ama çok daha gibi sen ben seni beni sana
bana olarak oldu olur şimdi tamam evet hayır yaptım açtım bulamadım bilmiyorum biraz sonra önce kadar neden nasıl
nerede hangi bunu şunu onu artık hemen lütfen istersen yani ki dur bak""".split())


def set_lang(lang):
    global LANG
    LANG = "en" if lang == "en" else "tr"


def looks_turkish(text):
    """Metin Türkçe mi (yaklaşık): Türkçe harfli ya da sık Türkçe kelimeli kelimelerin oranı."""
    words = re.findall(r"[A-Za-zÇĞİÖŞÜçğıöşü']+", text or "")
    if not words:
        return False
    tr = sum(1 for w in words if _TR_CHARS.search(w) or w.lower().strip("'") in _TR_WORDS)
    return tr >= 1 if len(words) <= 3 else tr / len(words) >= 0.2


def _load():
    global _cache
    if _cache is None:
        try:
            _cache = json.loads(_CACHE_P.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _cache = {}
    return _cache


def _save():
    try:
        with _lock:
            items = list(_cache.items())[-4000:]           # çok büyümesin: en yeniler kalır
            tmp = _CACHE_P.with_suffix(".tmp")
            tmp.write_text(json.dumps(dict(items), ensure_ascii=False, indent=0), encoding="utf-8")
            os.replace(tmp, _CACHE_P)
    except OSError:
        pass


def quick(text):
    """Modelsiz çeviri: dil Türkçeyse ya da metin Türkçe değilse olduğu gibi; bilinen bir çeviri varsa o;
    yoksa None (model gerekir)."""
    if not text or LANG != "en" or not looks_turkish(text):
        return text
    k = text.strip()
    if k in EXACT:
        return text.replace(k, EXACT[k])
    for rx, rep in TEMPLATES:
        if rx.match(k):
            return rx.sub(rep, k)
    c = _load().get(k)
    return c


def _model(text):
    import skye_llm as llm
    n = len(text)
    out = llm._cagir(
        "Translate the following Turkish text into natural, casual English. Keep names, app names, numbers, emoji, "
        "markdown, line breaks, code and anything inside [[...]] exactly as they are. Write only the translation, "
        "nothing else.\n\nText:\n" + text,
        sicaklik=0.1, uzunluk=min(1600, 40 + n // 2), bekle=180)
    if not out:
        return None
    out = re.sub(r"^(translation|english)\s*:\s*", "", out.strip(), flags=re.I)
    if text.lstrip()[:1] not in "\"'“" and len(out) > 1 and out[0] == out[-1] and out[0] in "\"'":
        out = out[1:-1]
    return out or None


def translate(text):
    """Tam çeviri (gerekirse modelle, bekletir). Çevrilemezse metnin kendisi."""
    q = quick(text)
    if q is not None:
        return q
    t = _model(text.strip())
    if not t:
        return text
    _load()[text.strip()] = t
    _save()
    return t


# ---------------------------------------------------------------- sıralı teslim
_q = queue.Queue()
_pending = 0
_worker = None


def _work():
    while True:
        texts, deliver, later = _q.get()
        out = tuple(translate(t) if t else t for t in texts)

        def done(out=out, deliver=deliver):
            global _pending
            try:
                deliver(*out)
            finally:
                _pending -= 1
        later(done)


def through(texts, deliver, later):
    """texts'i (demet) çevirip deliver(*çeviriler) çağır. Hepsi biliniyorsa ve sırada bekleyen yoksa hemen;
    değilse arka planda çevrilir ve later ile (ana iş parçacığında) önceki satırlardan sonra teslim edilir."""
    global _pending, _worker
    if LANG != "en":
        deliver(*texts)
        return
    fast = tuple(quick(t) if t else t for t in texts)
    if _pending == 0 and all(f is not None for f in fast):
        deliver(*fast)
        return
    _pending += 1
    if _worker is None:
        _worker = threading.Thread(target=_work, daemon=True)
        _worker.start()
    _q.put((texts, deliver, later))
