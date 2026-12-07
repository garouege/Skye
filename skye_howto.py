# -*- coding: utf-8 -*-
"""
skye_howto.py - Skye'ın "bu uygulamada bu iş nasıl yapılır" hafızası.

Hiçbir uygulamaya özel bilgi içermez. Skye bir uygulamada bir işi nasıl yapacağını bilmiyorsa:
  1) hafızasına bakar (daha önce gerçekten yaptığı ya da internetten öğrendiği adımlar),
  2) yoksa internette arar (uygulamanın adı + iş), bulduğu sayfalardan dil modeline kısa adımlar çıkartır,
  3) iş başarıyla bitince gerçekten yaptığı adımları kaydeder (bir dahaki sefere en güvenilir ipucu bu olur).
Hafıza: skye_howto.json  ->  [{"app", "goal", "steps", "source": "web"|"yaptım", "ok", "fail", "at"}]
"""
import difflib
import json
import re
import threading
import time
from pathlib import Path

import skye_features as feat

DOSYA = Path(__file__).resolve().parent / "skye_howto.json"
_kilit = threading.Lock()

# görev cümlesindeki, işin kendisini anlatmayan kelimeler (karşılaştırırken atılır)
_DOLGU = re.compile(r"\b(lütfen|bana|benim|şu|bu|bir|hemen|şimdi|sonra|ve|da|de|mı|mi|mu|mü|misin|mısın|"
                    r"abilir|ebilir|sana|ar|er|yap|et)\b")


def _sade(s):
    s = feat.norm(s or "").replace("ı", "i").replace("̇", "")
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", s)).strip()


def _is_cumlesi(goal, app):
    """Görev cümlesinden uygulamanın adını ve dolgu kelimeleri at: 'riot hesabımdan çıkış yap' -> 'hesabımdan çıkış'."""
    t = _sade(goal)
    for w in _sade(app).split():
        if len(w) >= 3:
            t = re.sub(r"\b" + re.escape(w[:max(3, len(w) - 1)]) + r"\w*", " ", t)
    t = _DOLGU.sub(" ", t)
    return re.sub(r"\s+", " ", t).strip()


def _oku():
    try:
        return json.loads(DOSYA.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _yaz(kayitlar):
    with _kilit:
        DOSYA.write_text(json.dumps(kayitlar[-300:], ensure_ascii=False, indent=1), encoding="utf-8")


def _benzerlik(a, b):
    return difflib.SequenceMatcher(None, a, b).ratio()


# ------------------------------------------------------------- kalıplar ---
# Görevdeki değişen parçalar (kişi adı, mesaj, aranan şey) kayıtta yer tutucuyla saklanır:
#   'discordda meow'a seni seviyorum yaz'  ->  kalıp 'YER0 YER1 yaz', adımlar [GIT Friends, GIT <0>, MESAJ <1>]
# Böylece 'discordda ahmete selam yaz' aynı kaydı bulur ve adımlar yeni adlarla tekrar oynatılır.
# Hangi parçanın değişken olduğu adımlardan anlaşılır: adımda geçen ve görev cümlesinde de yazan metin.
_YER = "yer{}tutucu"
_YER_RE = re.compile(r"^yer(\d+)tutucu$")
_DOLGU_KELIME = r"(?:lütfen|lutfen|bana|benim|şimdi|simdi|hemen|bir|şu|su|bu|da|de|ve|sonra|mısın|misin|musun|müsün|" \
                r"mı|mi|mu|mü|ar|er|abilir|ebilir|sana|hadi)"


def _tok(s, app=""):
    """Görevin kelimeleri: küçük harf (ı/i korunur: mesajlar bozulmasın), kesme işareti atılmış
    ('meow'a' -> 'meowa'), uygulamanın adı çıkarılmış."""
    t = feat.norm(re.sub(r"['’`]", "", s or "")).replace("̇", "")
    t = re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", t))
    for w in feat.norm(app or "").split():
        if len(w) >= 3:
            t = re.sub(r"(?<!\w)" + re.escape(w[:max(3, len(w) - 1)]) + r"\w*", " ", t)
    return t.split()


def orijinal(goal, v):
    """Kalıptan çıkan değerin görevde kullanıcının yazdığı hâli (büyük harf, noktalama): 'selam naber' -> 'Selam, naber!'."""
    low = feat.norm(goal)
    if not v or len(low) != len(goal):
        return v
    kel = ["['’`]?".join(re.escape(c) for c in w) for w in v.split()]
    m = re.search(r"(?<!\w)" + r"[\W_]*".join(kel) + r"(?!\w)[.!?…]*", low)
    return goal[m.start():m.end()] if m else v


def _span(G, A):
    """A kelimeleri G'de art arda geçiyor mu (son kelimede ek olabilir: 'meow' ~ 'meowa'):
    (başlangıç, bitiş, ek) ya da None. ek: son kelimeye gelen ek ('a') ya da ''."""
    for i in range(len(G) - len(A) + 1):
        ek = ""
        for k, a in enumerate(A):
            g = G[i + k]
            if g == a:
                continue
            if k == len(A) - 1 and g.startswith(a) and len(g) - len(a) <= 4 and len(a) >= 2:
                ek = g[len(a):]
                continue
            break
        else:
            return i, i + len(A), ek
    return None


# Aynı görevi gören ek grupları (ünlü uyumu ve kaynaştırma harfleri): kayıttaki ek hangi gruptansa,
# yeni addan da o gruptan bir ek atılır ('meow'a' kaydı -> 'ahmete' -> 'ahmet', 'Ayşe'ye' -> 'Ayşe')
_EK_GRUPLARI = [("ya", "ye", "na", "ne", "a", "e"),                                   # -e hâli: kime
                ("yı", "yi", "yu", "yü", "nı", "ni", "nu", "nü", "ı", "i", "u", "ü"),  # -i hâli: kimi
                ("nda", "nde", "da", "de", "ta", "te"),                               # -de hâli
                ("ndan", "nden", "dan", "den", "tan", "ten"),                         # -den hâli
                ("yla", "yle", "la", "le")]                                           # ile


def _eki_at(kelime, ek):
    grup = next((g for g in _EK_GRUPLARI if ek in g), (ek,))
    for e in sorted(grup, key=len, reverse=True):
        if kelime.endswith(e) and len(kelime) - len(e) >= 2:
            return kelime[:-len(e)]
    return kelime


def kalip_cikar(app, goal, plan):
    """Başarıyla yapılmış adımlardan tekrar oynatılabilir kayıt: (kalıp metni, adımlar, yer tutucuların ek bilgisi)
    ya da None. adımlar: [[tür, metin] | [tür, {"yer": i}]]."""
    G = _tok(goal, app)
    if not G or not plan:
        return None
    spans, steps, kinds = [], [], []
    for kind, arg in plan:
        A = _tok(arg)
        sp = _span(G, A) if A else None
        if sp:
            same = next((i for i, s in enumerate(spans) if s[:2] == sp[:2]), None)
            if same is None and any(not (sp[1] <= s[0] or sp[0] >= s[1]) for s in spans):
                sp = None                                  # başka bir yer tutucuyla çakışıyor: sabit say
        if sp:
            if same is None:
                spans.append(sp)
                kinds.append(kind)
                same = len(spans) - 1
            steps.append([kind, {"yer": same}])
        elif kind in ("MESAJ", "YAZ"):
            # yazılan metin görevde geçmiyor (model kendi cümlesini yazdı): tekrar oynatılırsa eski metin
            # yeni yere gider. Bu kayıt tekrar oynatılmaz, sadece ipucu olarak kalır.
            return None
        else:
            steps.append([kind, arg])
    words, i = [], 0
    order = sorted(range(len(spans)), key=lambda j: spans[j][0])
    for j in order:
        s, e, _ = spans[j]
        words += G[i:s] + [_YER.format(j)]
        i = e
    words += G[i:]
    # yazılan metin (mesaj, aranan şey) uzunluğu ne olursa olsun hepsini alır; ad/bölüm aynı sayıda kelimedir
    yerler = [{"ek": s[2], "n": 0 if k in ("MESAJ", "YAZ", "ARA") else s[1] - s[0]} for s, k in zip(spans, kinds)]
    return " ".join(words), steps, yerler


def _kalip_eslestir(kalip, goal, app, yerler=None):
    """Kalıp bu görevle eşleşiyor mu: yer tutucuların yeni değerleri {i: metin} ya da None.
    yerler: kayıttaki yer tutucu bilgisi ({'n': kelime sayısı, 0 = yazılan metin: hepsi})."""
    G = _tok(goal, app)
    if not G or not kalip:
        return None
    yerler = yerler or []
    items, groups = [], []                 # (desen, metin mi)
    for w in kalip.split():
        m = _YER_RE.match(w)
        if m:
            i = int(m.group(1))
            n = yerler[i].get("n", 1) if i < len(yerler) and isinstance(yerler[i], dict) else 1
            # yazılan metin: içindeki 'misin', 'bir' gibi kelimeler de metne aittir, hepsi alınır
            items.append((r"(\S+(?:\s+\S+)*)" if n == 0 else r"(\S+" + r"(?:\s+\S+)" * (n - 1) + ")", n == 0))
            groups.append(i)
        elif re.fullmatch(_DOLGU_KELIME, w):
            continue                                       # dolgu kelimeler isteğe bağlı
        else:
            items.append((re.escape(w) + r"\w*", False))
    if not groups or len(items) == len(groups):            # sabit kelimesi olmayan kalıp her şeye uyar: kullanma
        return None
    dolgu = r"(?:\s+" + _DOLGU_KELIME + r")*\s+"
    pat = "" if items[0][1] else r"(?:" + _DOLGU_KELIME + r"\s+)*"
    for k, (d, metin) in enumerate(items):
        if k:
            pat += r"\s+" if metin or items[k - 1][1] else dolgu   # metnin yanındaki kelimeler metne ait
        pat += d
    pat += "" if items[-1][1] else r"(?:\s+" + _DOLGU_KELIME + r")*"
    m = re.fullmatch(pat, " ".join(G))
    if not m:
        return None
    return {g: m.group(n + 1).strip() for n, g in enumerate(groups)}


def tekrar_plani(app, goal):
    """Bu iş daha önce bu uygulamada yapıldıysa yeni değerlerle doldurulmuş adımlar: [(tür, metin)] ya da None."""
    if not app or _GIZLI.search(goal or ""):
        return None
    a = _sade(app)
    for k in sorted(_oku(), key=lambda k: k.get("at", ""), reverse=True):
        if _sade(k["app"]) != a or not k.get("plan") or k.get("source") != "yaptım" \
                or k.get("fail", 0) > k.get("ok", 0) + 1:
            continue
        yerler = k.get("yerler") or []
        degerler = _kalip_eslestir(k.get("kalip"), goal, app, yerler)
        if degerler is None:
            continue
        plan = []
        for kind, arg in k["plan"]:
            if isinstance(arg, dict):
                i = arg.get("yer")
                v = degerler.get(i)
                if not v:
                    plan = None
                    break
                ek = yerler[i].get("ek") if i < len(yerler) else ""
                if ek:                                     # 'ahmete' -> 'ahmet' (kayıtta da ekli yazılmıştı)
                    ws = v.split()
                    v = " ".join(ws[:-1] + [_eki_at(ws[-1], ek)])
                plan.append((kind, orijinal(goal, v)))
            else:
                plan.append((kind, arg))
        if plan:
            return plan
    return None


def bul(app, goal):
    """Bu uygulamada bu işe en çok benzeyen kayıt (benzerlik >= 0.72) ya da None. Gerçekten yapılmış olan önce."""
    if not app:
        return None
    a, g = _sade(app), _is_cumlesi(goal, app)
    if not g:
        return None
    best, best_s = None, 0.0
    for k in _oku():
        if _sade(k["app"]) != a:
            continue
        s = _benzerlik(g, k["goal"])
        if k.get("kalip") and _kalip_eslestir(k["kalip"], goal, app, k.get("yerler")) is not None:
            s = max(s, 1.0)                            # kişi/mesaj farklı ama aynı iş
        if k.get("fail", 0) > k.get("ok", 0) + 1:   # birkaç kez işe yaramadı: güvenme
            s -= 0.3
        if k.get("source") == "yaptım":
            s += 0.05
        if s > best_s:
            best, best_s = k, s
    return best if best_s >= 0.72 else None


def kaydet(app, goal, steps, source, plan=None):
    """Kayıt ekle ya da aynı işin kaydını güncelle. steps: metin (satırlar). Şifre/kişisel bilgi geçen iş kaydedilmez;
    adımlarda yazılan metinler ('...' yazdım) genel bir yer tutucuyla saklanır.
    plan: gerçekten yapılan, tekrar oynatılabilir adımlar [(tür, metin)]; kişi/mesaj gibi değişen parçalar
    yer tutucuya çevrilir (kalip_cikar), kişinin adı ve mesaj dosyaya yazılmaz."""
    if not app or not steps or _GIZLI.search(goal):
        return
    steps = re.sub(r"'[^']*'(?=( kutusuna)? ?(yaz|'))", "'<metin>'", steps)
    steps = re.sub(r"'[^']*' (yazdım|yazıp)", r"'<metin>' \1", steps)
    kal = kalip_cikar(app, goal, plan) if plan else None
    g = _is_cumlesi(goal, app)
    if kal:                       # kayıttaki görev de yer tutuculu: kişinin adı ve mesaj saklanmaz
        g = " ".join(w for w in kal[0].split() if not _YER_RE.match(w)) or g
    if not g:
        return
    ek = {"kalip": kal[0], "plan": kal[1], "yerler": kal[2]} if kal else {}
    kayitlar = _oku()
    for k in kayitlar:
        ayni = (k.get("kalip") == kal[0]) if kal and k.get("kalip") else _benzerlik(g, k["goal"]) >= 0.9
        if _sade(k["app"]) == _sade(app) and ayni and k.get("source") == source:
            k.update(steps=steps, at=time.strftime("%Y-%m-%d %H:%M"), **ek)
            _yaz(kayitlar)
            return
    kayitlar.append({"app": app, "goal": g, "steps": steps, "source": source, "ok": 0, "fail": 0,
                     "at": time.strftime("%Y-%m-%d %H:%M"), **ek})
    _yaz(kayitlar)


def sonuc(app, goal, ok):
    """İş bittiğinde: kullanılan kaydın kaç kez işe yaradığını say (işe yaramayanlara sonra güvenilmez)."""
    k = bul(app, goal)
    if not k:
        return
    kayitlar = _oku()
    for x in kayitlar:
        if x["app"] == k["app"] and x["goal"] == k["goal"] and x.get("source") == k.get("source"):
            x["ok" if ok else "fail"] = x.get("ok" if ok else "fail", 0) + 1
    _yaz(kayitlar)


_GIZLI = re.compile(r"(?i)(şifre|sifre|parola|password|pin\b|kullanıcı ad|kullanici ad|username|e-?posta|email|"
                    r"telefon|kart|iban|\u2022)")


def _kisisel_parcalar(goal):
    """Görevdeki kişisel olabilecek parçalar (internete gitmesin): tırnak içi metinler, rakam/@/nokta içeren
    kelimeler (kullanıcı adı, adres...), büyük harfle yazılmış adlar."""
    out = set()
    for q in re.findall(r"[\"“'‘]([^\"”'’]+)[\"”'’]", goal):
        out |= {_sade(w) for w in q.split()}
    for w in re.findall(r"\S+", goal):
        if re.search(r"[\d@./\\]", w) or (w[:1].isupper() and len(w) > 2):
            out.add(_sade(re.sub(r"'.*$", "", w)))
    return {w for w in out if w}


def guvenli_sorgu(sorgu, goal, app):
    """Aramayı internete göndermeden önce temizle: görevdeki kişisel parçalar sorgudan atılır."""
    if not sorgu:
        return None
    kotu = _kisisel_parcalar(goal) - set(_sade(app).split())
    kelimeler = [w for w in sorgu.split() if _sade(w) not in kotu and not re.search(r"[\d@\\]", w)
                 or _sade(w) in _sade(app).split()]
    temiz = " ".join(kelimeler).strip()
    return temiz if len(temiz.split()) >= 2 else None


def arastir(app, goal, llm, web):
    """İnternette bu uygulamada bu işin nasıl yapıldığını araştır, kısa adımlar çıkar ve kaydet.
    Döner: adımlar (metin) ya da None. llm: skye_llm, web: skye_web (bağımlılıklar dışarıdan).
    Şifre/kullanıcı adı geçen işler hiç aranmaz; aramaya kişisel parça (ad, mesaj, kullanıcı adı) girmez."""
    if _GIZLI.search(goal):
        return None
    is_ = _is_cumlesi(goal, app) or goal
    ing = guvenli_sorgu(llm.arama_ifadesi(app, goal), goal, app)   # 'how to sign out of Riot Client' gibi
    tr = guvenli_sorgu(f"{app} {is_} nasıl yapılır", goal, app)
    sorgular = [(q, d) for q, d in ((ing, "en"), (tr, None)) if q]
    sonuclar, gorulen = [], set()
    for q, dil in sorgular:
        for baslik, adres, ozet in web.arama(q, 6, dil):
            if adres not in gorulen:
                gorulen.add(adres)
                sonuclar.append((baslik, adres, ozet))
    if not sonuclar:
        return None
    # uygulamanın adı geçen sonuçlar önce; en çok iki sayfanın içi okunur
    ad = _sade(app).split()[0] if _sade(app) else ""
    sonuclar.sort(key=lambda s: ad not in _sade(s[0] + " " + s[2]))
    parca = ["Arama sonuçları:"] + [f"- {b}: {o}" for b, _, o in sonuclar[:8]]
    for _, adres, _ in [x for x in sonuclar if ad and ad in _sade(x[0] + " " + x[2])][:2]:
        metin = web.sayfa_metni(adres, 2200)
        if metin:
            parca.append(f"\nSayfa ({adres[:80]}):\n{metin}")
    adimlar = llm.adimlari_cikar(app, goal, "\n".join(parca)[:6000])
    if adimlar:
        kaydet(app, goal, adimlar, "web")
    return adimlar


def not_metni(kayit):
    """Ajana verilecek ipucu."""
    if not kayit:
        return None
    if kayit.get("source") == "yaptım":
        return (f"Bu işi bu uygulamada daha önce başarıyla şöyle yaptın (aynı yolu izle, ekranda farklıysa uyarla):\n"
                f"{kayit['steps']}")
    return (f"İnternetten öğrenilen yol (uygulamanın arayüzü değişmiş olabilir; ekranda gördüğünle karşılaştır, "
            f"düğme adları İngilizce ya da Türkçe olabilir):\n{kayit['steps']}")
