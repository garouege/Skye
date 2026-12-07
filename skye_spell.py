# -*- coding: utf-8 -*-
"""
skye_spell.py - Türkçe yazım düzeltici: yanlış yazılan kelimeyi asıl kastedilen kelimeye benzetir.

  * Türkçe harfleri geri koyar:      'cikarmasini' -> 'çıkarmasını', 'gonder' -> 'gönder'
  * küçük yazım hatalarını düzeltir: 'yapamiyosun' -> 'yapamıyorsun', 'arkdaş' -> 'arkadaş'
Kelime bilgisi: data/tr_50k.txt (en sık 50 bin Türkçe kelime ve sıklığı, FrequencyWords projesi, CC-BY-SA 4.0).
Dokunulmayanlar: kişi/takma ad/uygulama adları, kullanıcının öğrettiği kelimeler, tırnak içi metinler,
gönderilecek mesajın kendisi ("adnana <mesaj> yaz"), rakam/sembol içeren kelimeler. Uygulamaya özel değil.
"""
import re
import threading
from pathlib import Path

import skye_features as feat

DIR = Path(__file__).resolve().parent
WORDS_FILE = DIR / "data" / "tr_50k.txt"
_FOLD = str.maketrans("çğıöşüâîû", "cgiosuaiu")

_lock = threading.Lock()
_freq = None          # kelime -> sıklık
_by_fold = {}         # Türkçe harfsiz hâli -> en sık kelime
_deletes = {}         # harfsiz hâlin 1 harf silinmiş biçimleri -> [harfsiz kelimeler]
_prefixes = set()     # harfsiz kelimelerin baş kısımları (4+ harf): listede olmayan ekli kelime gerçek mi

# mesaj gönderme fiilleri: bu cümlelerde mesajın kendisine dokunulmaz
_SEND_VERBS = {"yaz", "gönder", "yolla", "ilet", "söyle", "de", "at", "yazar", "yazsana", "gönderir", "yollar"}
# kısa ve çok yaygın olduğu için düzeltilmeyecek kelimeler
_MIN_LEN = 4


def _fold(w):
    return w.translate(_FOLD)


def _load():
    global _freq
    with _lock:
        if _freq is not None:
            return
        freq = {}
        try:
            for line in WORDS_FILE.read_text(encoding="utf-8").splitlines():
                parts = line.split()
                if len(parts) == 2 and parts[1].isdigit() and re.fullmatch(r"[a-zçğıöşüâîû]+", parts[0]):
                    freq[parts[0]] = int(parts[1])
        except OSError:
            pass
        by_fold, dels = {}, {}
        for w, n in freq.items():
            f = _fold(w)
            if f not in by_fold or freq[by_fold[f]] < n:
                by_fold[f] = w
        for f in by_fold:
            if len(f) >= 3:
                for i in range(len(f)):
                    dels.setdefault(f[:i] + f[i + 1:], []).append(f)
        pre = set()
        for f in by_fold:
            for i in range(4, len(f) + 1):
                pre.add(f[:i])
        _prefixes.update(pre)
        _by_fold.update(by_fold)
        _deletes.update(dels)
        _freq = freq


def warm():
    """Kelime listesini arka planda yükle (ilk mesaj beklemesin)."""
    threading.Thread(target=_load, daemon=True).start()


def _dist(a, b, limit=2):
    """Damerau-Levenshtein (yan yana harf yer değiştirmesi 1 sayılır)."""
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    prev2, prev = None, list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        cur = [i] + [0] * len(b)
        for j in range(1, len(b) + 1):
            cost = a[i - 1] != b[j - 1]
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost)
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                cur[j] = min(cur[j], prev2[j - 2] + 1)
        prev2, prev = prev, cur
    return prev[-1]


def _protected():
    """Düzeltilmeyecek adlar (harfsiz). Döner: (adlar, öğretilen kelimeler). Adların ekli hâlleri de korunur
    ('steamden', 'meowa'); öğretilen kelimeler sadece aynen yazılınca."""
    out = set()
    try:
        for k, v in feat.load_aliases().items():
            out.add(_fold(feat.norm(k)))
            out.add(_fold(feat.norm(v)))
    except Exception:
        pass
    try:
        for k, p in (feat.load_tasks().get("kisiler") or {}).items():
            out.add(_fold(feat.norm(p.get("name", k))))
        h = feat.load_tasks().get("hedef") or {}
        if h.get("person"):
            out.add(_fold(feat.norm(h["person"])))
    except Exception:
        pass
    try:       # uygulama/site adları: Türkçede sık geçen kelime olmayanlar ('bug', 'ac' gibi kısa parçalar değil)
        _load()
        apps = set()
        for name in feat.shortcuts():
            apps.update(_fold(w) for w in feat.norm(name).split())
        apps.update(_fold(feat.norm(s)) for s in getattr(feat, "SITES", {}))
        apps.update(_fold(feat.norm(s)) for s in getattr(feat, "ALIASES", {}))
        out.update(a for a in apps if len(a) >= 4 and _freq.get(_by_fold.get(a, a), 0) < 2000)
    except Exception:
        pass
    taught = set()
    try:                       # Skye'a öğretilmiş sorular/cevaplar: kullanıcının kendi kelimeleri
        txt = (DIR / "skye_knowledge.json").read_text(encoding="utf-8")
        taught.update(re.findall(r"[a-zçğıöşüâîû]{2,}", feat.norm(txt)))
    except Exception:
        pass
    return {w for w in out if len(w) >= 2}, taught


def fix_word(w, protected=(frozenset(), frozenset())):
    """Tek kelime: düzeltilmiş hâli (değişmediyse kendisi)."""
    _load()
    names, taught = protected
    if not _freq or not re.fullmatch(r"[a-zçğıöşüâîû]+", w):
        return w
    f = _fold(w)
    if f in names or any(f.startswith(p) and len(p) >= 3 for p in names) or w in taught:
        return w                                       # ad ya da adın ekli hâli ('steamden', 'meowa')
    alt = _by_fold.get(f)
    if w in _freq:
        # listede Türkçe harfsiz yanlış yazımlar da var ('bugun', 'nasil'): doğrusu çok daha sıksa onu al
        if alt and alt != w and w == f and _freq[alt] >= 5 * _freq[w]:
            return alt
        return w
    if alt:                                            # sadece Türkçe harf eksik: 'cikarmasini'
        return alt
    if len(w) < _MIN_LEN:
        return w
    # listede yok ama başı listedeki kelimelerle örtüşüyor: doğru yazılmış ekli bir kelime
    # ('anlatılmak', 'benzetip'); yazım hatası genelde kelimenin başını bozar ('arkdaş', 'bilgisyarımı')
    if len(f) >= 6 and f[:len(f) - 2] in _prefixes:
        return w
    # imla: soru eki ayrı yazılır ('anlatırmısın' -> 'anlatır mısın', 'yaparmısınız' -> 'yapar mısınız')
    q = re.match(r"^(.{3,}?)(m[ıiuü])(s[ıiuü]n|y[ıiuü]m|y[ıiuü]z|s[ıiuü]n[ıiuü]z)$", w)
    if q:
        stem = fix_word(q.group(1), protected)
        if stem in _freq:
            return f"{stem} {q.group(2)}{q.group(3)}"
    # başı biraz uyuyorsa sadece tek harflik hata düzeltilir ('yapamiyosun' -> 'yapamıyorsun' evet,
    # 'anlatılmak' -> 'anlatmak' hayır)
    limit = 1 if len(f) < 6 or f[:len(f) - 3] in _prefixes else 2
    # aday: aynı silinmiş biçimi paylaşan kelimeler (1-2 harf farkı)
    keys = {f} | {f[:i] + f[i + 1:] for i in range(len(f))}
    if limit == 2:
        keys |= {k[:i] + k[i + 1:] for k in list(keys) for i in range(len(k))}
    cands = set()
    for k in keys:
        if k in _by_fold:
            cands.add(k)
        cands.update(_deletes.get(k, ()))
    best, best_key = None, None
    for c in cands:
        d = _dist(f, c, limit)
        if d > limit:
            continue
        word = _by_fold[c]
        n = _freq.get(word, 0)
        if d == 2 and n < 300:
            continue
        key = (d, c[0] != f[0], -n)                    # az fark, ilk harf aynı, sık kullanılan
        if best_key is None or key < best_key:
            best, best_key = word, key
    return best or w


def correct(text):
    """Cümleyi düzelt. Döner: (düzeltilmiş, [(eski, yeni), ...]). Mesaj gönderme cümlelerinde mesajın kendisine
    ve kişiye dokunulmaz; tırnak içleri ve öğretme cümleleri hiç değiştirilmez."""
    if not text or re.search(r"(dersem|dediğimde|dedigimde|=>|->|```|https?://)", text, re.I):
        return text, []
    _load()
    if not _freq:
        return text, []
    protected = _protected()
    # tırnak içlerini ayır (değiştirilmez)
    parts = re.split(r"(\"[^\"]*\"|“[^”]*”|'[^'\s][^']*'(?=\s|$))", text)
    toks = []
    for i, p in enumerate(parts):
        if i % 2:
            toks.append((p, False))
        else:
            toks += [(t, True) for t in re.split(r"(\s+)", p) if t]
    words = [i for i, (t, ok) in enumerate(toks) if ok and t.strip()]
    lowered = {i: feat.norm(toks[i][0]) for i in words}
    # gönderme cümlesi mi: son kelime (ya da düzeltilmiş hâli) bir gönderme fiili
    editable = set(words)
    if words:
        last = re.sub(r"[.!?,]+$", "", lowered[words[-1]])
        last_fixed = fix_word(last, protected)
        if last in _SEND_VERBS or last_fixed in _SEND_VERBS:
            # sadece baştaki uygulama/yer kelimeleri ve sondaki fiil (+ 'mesaj') düzeltilebilir
            keep = {words[-1]}
            if len(words) >= 2 and re.match(r"mesaj", lowered[words[-2]]):
                keep.add(words[-2])
            editable = keep
    changes = []
    for i in words:
        if i not in editable:
            continue
        raw = toks[i][0]
        m = re.match(r"^([^\w]*)([\w]+)([^\w]*)$", raw)
        if not m or "'" in raw or re.search(r"\d", raw):
            continue
        low = feat.norm(m.group(2))
        new = fix_word(low, protected)
        if new != low:
            changes.append((m.group(2), new))
            toks[i] = (m.group(1) + new + m.group(3), True)
    return "".join(t for t, _ in toks), changes
