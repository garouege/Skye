# -*- coding: utf-8 -*-
"""
skye_agent.py - Açık bir uygulamanın İÇİNDE iş yapan genel yardımcı.

Hiçbir uygulamaya özel kod yoktur. Her adımda:
  1) önde olan pencerenin tıklanabilir/yazılabilir öğeleri okunur (erişilebilirlik; olmazsa ekrandaki
     yazılar OCR ile),
  2) yerel model görevle birlikte bu listeyi görür ve TEK bir adım seçer (TIKLA 3, YAZ 5 | selam, TUS enter...),
  3) Skye o adımı gerçekten yapar ve sonucu bir sonraki adımda modele söyler.
Model 'BITTI' ya da 'YAPAMAM' diyene, ya da adım sınırı dolana kadar sürer.
"""
import ctypes
import difflib
import re
import threading
import time

user32 = ctypes.windll.user32

import skye_features as feat
import skye_howto as howto
import skye_llm as llm
import skye_pc as pc
import skye_web as web

act = scr = uia = pc       # uygulama/fare-klavye, ekran ve pencere içi okuma: hepsi skye_pc'de

MAX_STEPS = 14

# Kullanıcı açıkça istemedikçe tıklanmayacak riskli öğeler: silme, satın alma/ödeme, hesap ve güvenlik, sistem ayarı
# sıfırlama. Görevde bu iş geçiyorsa (kullanıcının kendi isteği = onayı) engellenmez.
RISKY = re.compile(r"\b(sil|silin|kalıcı olarak|delete|remove|kaldır|uninstall|satın al|buy|purchase|öde|ödeme|pay|"
                   r"checkout|sipariş|order|abone ol|subscribe|çıkış yap|oturumu kapat|sign out|log ?out|hesabı|"
                   r"account|şifre|parola|password|sıfırla|reset|format|biçimlendir|engelle|block|rapor et|report)\b",
                   re.IGNORECASE)


# ---------------------------------------------------------------- işlemler ---
# Uygulamaya doğrudan yazılan "12+7", "3 x 4", "10 ÷ 2" gibi bir işlem: yazıp bırakmak yerine hesaplatılır.
_OPS = {"Add": lambda a, b: a + b, "Sub": lambda a, b: a - b, "Mult": lambda a, b: a * b, "Div": lambda a, b: a / b}


def _calc(node):
    import ast
    if isinstance(node, ast.Expression):
        return _calc(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.UnaryOp) and type(node.op).__name__ in ("USub", "UAdd"):
        v = _calc(node.operand)
        return -v if type(node.op).__name__ == "USub" else v
    if isinstance(node, ast.BinOp) and type(node.op).__name__ in _OPS:
        return _OPS[type(node.op).__name__](_calc(node.left), _calc(node.right))
    raise ValueError("izin verilmeyen ifade")


def math_expr(text):
    """Metin bir hesap işlemiyse -> (klavyeyle yazılacak hâli, sonucu ya da None); değilse None.
    '3 x 4' -> ('3*4', 12), '10:2' -> ('10/2', 5.0), '2,5+1' -> ('2,5+1', 3.5)."""
    import ast
    t = text.strip().rstrip("=").strip()
    if not re.fullmatch(r"[\d\s+\-*/×xX÷:().,]+", t) or not re.search(r"\d\s*[+\-*/×xX÷:]\s*[\d(]", t) \
            or re.fullmatch(r"\d{1,2}:\d{2}", t):            # '12:30' bir saat, bölme değil
        return None
    typed = re.sub(r"\s+", "", t)
    typed = re.sub(r"(?<=[\d)])[xX×:](?=[\d(])", lambda m: "/" if m.group(0) == ":" else "*", typed).replace("÷", "/")
    try:
        val = _calc(ast.parse(typed.replace(",", "."), mode="eval"))
    except Exception:          # sıfıra bölme, bozuk ifade: yine yazılır, sonuç söylenmez
        val = None
    return typed, val


def num_text(v):
    """19.0 -> '19', 2.5 -> '2,5' (Türkçe ondalık)."""
    if abs(v - round(v)) < 1e-9:
        return str(int(round(v)))
    return format(round(v, 10), "g").replace(".", ",")


def shows_number(text, v):
    """Yazının içinde v sayısı geçiyor mu? ('Görüntü 19 değeridir', '1.234,5', '1,234.5' hepsi olur)."""
    for s in re.findall(r"-?\d[\d.,  ]*\d|-?\d", text or ""):
        s = s.replace(" ", "").replace(" ", "")
        for cand in (s.replace(".", "").replace(",", "."), s.replace(",", "")):
            try:
                if abs(float(cand) - v) < 1e-6 * max(1, abs(v)):
                    return True
            except ValueError:
                pass
    return False
STEP = re.compile(r"^\W*(TIKLA|TİKLA|TIKLAT|YAZ|TUS|TUŞ|AC|AÇ|BEKLE|BITTI|BİTTİ|YAPAMAM)\b\s*(.*)$",
                  re.IGNORECASE | re.MULTILINE)


_VERB = re.compile(r"(.*?)\b(mesaj(?:ı|ını)? (?:at|gönder|yaz|yolla)|yazıp gönder|yaz(?:ıp)? gönder|gir|git|geç|dön|"
                   r"arat|ara|tıkla|bas|oynat|çal|gönder|yolla|yaz|aç|göster|bul)"
                   r"(?:sana|sene|ar mısın|er misin|ır mısın|ir misin|ur musun|abilir misin|ebilir misin)?"
                   r"(?:\s+(?:lütfen|hemen))?(?=\s|$|[.,!?:])", re.IGNORECASE)
_FILLER = re.compile(r"\b(bana|lütfen|hemen|şu|bu|bir|oradan|ordan|orada|sonra|ve|ardından|da|de|kanalına|kanalı|kanal|"
                     r"sekmesine|sekmesi|bölümüne|bölümü|sayfasına|sayfası|tuşuna|düğmesine|butonuna|kısmına|diye|"
                     r"adlı|isimli|adındaki|mesaj|mesajı|kişiye|kisiye|kullanıcıya|arkadaşıma|arkadaşa)\b", re.IGNORECASE)
_QUOTE = re.compile(r"[\"“”«»](.+?)[\"“”«»]")
_LOC = re.compile(r"^(.{3,}?)'?(nda|nde|da|de|ta|te)$")


_VOWELS = "aeıioöuüâî"


def _drop_dative(w):
    """Yönelme eki Türkçe ses kuralıyla: ünsüzden sonra -a/-e ('adnana' -> 'adnan', 'mehmete' -> 'mehmet'),
    ünlüden sonra -ya/-ye ('ayşeye' -> 'ayşe'), iyelikten sonra -na/-ne ('kardeşine' -> 'kardeşi')."""
    m = re.match(r"^(.+?[" + _VOWELS + r"])y[ae]$", w)
    if m:
        return m.group(1)
    m = re.match(r"^(.+?[sş]?[ıiuü])n[ae]$", w)
    if m and re.search(r"(s[ıiuü]|[^" + _VOWELS + r"][ıiuü])$", m.group(1)) and len(m.group(1)) >= 5 \
            and m.group(1)[-1] in "ıiuü" and m.group(1)[-2:-1] == "s":
        return m.group(1)
    m = re.match(r"^(.+[^" + _VOWELS + r"])[ae]$", w)
    if m:
        return m.group(1)
    return w


def _strip(word_group, dative=False, acc=False):
    t = _FILLER.sub(" ", word_group)
    t = re.sub(r"\s+", " ", t).strip(" .,!?:\"'")
    if "'" in t:
        t = re.sub(r"'\w*$", "", t)
    elif dative:
        t = _drop_dative(t) if len(t) > 3 else t
    elif acc:
        t = re.sub(r"(yı|yi|yu|yü|nı|ni|nu|nü)$", "", t) if len(t) > 3 else t
    return t.strip()


_EDGE = re.compile(r"^(?:(?:bana|lütfen|şu|bir|mesaj|mesajı|diye|kişiye|kisiye|kullanıcıya|arkadaşıma|"
                   r"içine|içerisine|buraya|oraya|şuraya|ekrana)(?:\s+|$))+|"
                   r"(?:(?:^|\s+)(?:diye|mesajı|mesaj|lütfen))+$", re.IGNORECASE)


def _msg_text(text):
    """Mesajın kendisi: sadece baştaki/sondaki dolgu kelimeleri at, içindeki hiçbir kelimeye dokunma
    ('... çünkü ege bana böyle emretti' içindeki 'bana' mesajın parçası)."""
    t = text.strip(" .,!?:\"'“”«»")
    prev = None
    while prev != t:
        prev, t = t, _EDGE.sub("", t).strip(" .,!?:\"'“”«»")
    return t


# "<kişi>'e <mesaj> yaz/gönder/de": mesajın içinde 'aç', 'göster' gibi fiiller olsa da hepsi mesajdır
_SEND_END = re.compile(r"\s+(?:diye\s+)?(?:mesaj(?:ı|ını)?\s+)?(?:yaz(?:ıp)?(?:\s+gönder)?|gönder|yolla|ilet|söyle|de)"
                       r"(?:sana|sene|ar mısın|er misin|ır mısın|ir misin|abilir misin|ebilir misin)?"
                       r"(?:\s+(?:lütfen|hemen))?$", re.IGNORECASE)
_PERSON = re.compile(r"(?:^|(?<=\s))([^\s'\"]+'(?:y?[ae]|n[ae]))\s+")
_NOT_PERSON = re.compile(r"^(bana|sana|ona|bize|size|onlara|kendine|kendime|buna|şuna|ekrana|buraya|oraya|şuraya|"
                         r"içine|içerisine)$")
_NAV = re.compile(r"^(gir|git|geç|dön|aç|tıkla|bas)\w*\b")


def _drop_app(words, app):
    """Uygulamanın adını taşıyan kelimeleri çıkar; ad birden çok kelime olabilir
    ('hesap makinesinde 7' -> ['7'], 'discorddan dm'ye' -> ["dm'ye"])."""
    if not app:
        return list(words)
    label = feat.norm(app[1])

    def is_app(g):
        # 'ayarlarda' -> 'ayarlar' (uygulamanın görünen adı; tek başına uygulama sayılmayan adlar da)
        g = re.sub(r"'.*$", "", g)
        return feat.app_in_text(g) == app or label in [g] + [g[:-len(s)] for s in feat._SUFFIXES if g.endswith(s)]
    out, i = [], 0
    while i < len(words):
        n = next((n for n in (1, 2, 3) if i + n <= len(words) and is_app(" ".join(words[i:i + n]))), 0)
        if n:
            i += n
        else:
            out.append(words[i])
            i += 1
    return out


def _send_plan(t, app):
    end = _SEND_END.search(t)
    if not end:
        return None
    body = t[:end.start()]
    for m in _PERSON.finditer(body):         # soldan sağa: önündeki kısım çözülebilen ilk kişi
        person, msg = m.group(1), body[m.end():]
        if _NOT_PERSON.match(person) or _NAV.match(msg):   # "dm'ye gir ahmet'e ...": dm kişi değil
            continue
        words = msg.split()
        while words and app:                   # "meow'a discorddan selam yaz": baştaki uygulama adı mesaj değil
            rest = _drop_app(words[:3], app)
            if len(rest) == len(words[:3]):
                break
            words = rest + words[3:]
        pre = " ".join(_drop_app(body[:m.start()].split(), app))
        head = []
        if pre.strip(" ,"):
            head = rule_plan(pre)
            if head is None:
                continue
        msg = _msg_text(" ".join(words))
        if msg:
            return head + [("GIT", _strip(person, dative=True)), ("MESAJ", msg)]
    return None


def _person_and_msg(obj, words, verb):
    """'ADNEIN isimli kişiye "naber"', 'ahmet'e selam', 'ahmete' -> (kişi, mesaj)."""
    q = _QUOTE.search(obj)
    msg = q.group(1).strip() if q else ""
    rest = _QUOTE.sub(" ", obj).strip()
    m = re.search(r"(\S+)\s+(?:isimli|adlı|adındaki|isimdeki|nickli)\b", rest)
    if m:
        person = m.group(1).strip("'\"")
        after = rest[m.end():]
        if not msg:
            msg = _msg_text(re.sub(r"^\s*\S+", "", after))     # 'kişiye' kelimesinden sonrası
        return person, msg
    mm = re.match(r"^(\S+?(?:'(?:y?[ae]|n[ae])|y?[ae]|n[ae]))(?=\s|$)\s*(.*)$", rest)
    if mm and not _NOT_PERSON.match(mm.group(1).lower()) and (("'" in mm.group(1)) or len(rest.split()) >= 2 or verb.startswith("mesaj") or msg):
        return _strip(mm.group(1), dative=True), msg or _msg_text(mm.group(2))
    return "", msg or _msg_text(rest)


# "X adlı listeye", "X isimli kanala": ad işaretinden sonraki kelime sadece türü söyler
_NAMED = re.compile(r"^(.*?)\s+(?:adlı|isimli|adındaki|isimdeki|adında|isminde|diye)\s+(.*)$")
# yer bildiren kelime: "kütüphanesinde", "steamde", "ayarlar'da"
_AT = re.compile(r"^(.{3,}?)(?:'?(?:s[ıiuü]nd[ae]|[ıiuü]nd[ae]|nd[ae]|[dt][ae]))$")
# adın arkasından gelen tür adı: "psikoz listesine", "genel kanalına" (tek başına gelirse ad odur)
_KIND_NOUN = re.compile(r"^(liste|çalma listesi|playlist|kanal|sunucu|klasör|grup|oda|albüm|sekme|sayfa|bölüm|"
                        r"oyun|sohbet|konuşma)\w*$")


def _loc_and_name(obj):
    """'kütüphanesinde psikoz adlı listeye' -> (['kütüphane'], 'psikoz'); 'kütüphaneye' -> ([], 'kütüphane')."""
    obj = re.sub(r"\s+", " ", obj).strip()
    m = _NAMED.match(obj)
    named = bool(m)
    words = (m.group(1) if m else obj).split()
    locs = []
    while len(words) > 1:                      # baştaki yer kelimeleri ayrı adımlar
        a = _AT.match(words[0])
        if not a or _FILLER.fullmatch(words[0]):
            break
        locs.append(a.group(1).strip("'"))
        words.pop(0)
    whole = _strip(" ".join(words), dative=True)
    if not named and len(words) > 1 and whole not in Agent.SYN and _KIND_NOUN.match(" ".join(words[-2:]) if len(words) > 2 and
                                                         words[-2] == "çalma" else words[-1]):
        words = words[:-2] if len(words) > 2 and words[-2] == "çalma" else words[:-1]
    name = " ".join(words)
    name = _strip(name) if named else _strip(name, dative=True)
    return locs, name


# "-de/-den" ekli kelime bir yer bildirir: "arkadaş listesinden", "kitaplığımdan", "ayarlarda"
_PLACE_END = re.compile(r"^(.{3,}?)'?(?:[sn]?[ıiuü]n)?(?:[dt][ae]n?|nd[ae]n?)$")


def _split_place(obj):
    """'arkadaş listesinden adnein isimli kişi' -> (['arkadaş liste'], 'adnein isimli kişi').
    Yer bildiren kelimeye kadar olan kısım ayrı bir 'git' adımı olur; son kelime asla yer sayılmaz."""
    words = obj.split()
    places, start = [], 0
    for i, w in enumerate(words[:-1]):
        if _PLACE_END.match(w) and not _FILLER.fullmatch(w) and len(w) >= 5:
            places.append(" ".join(words[start:i] + [feat.kok(w)]))
            start = i + 1
    return places, " ".join(words[start:])


# sözlü işlem: "125 artı 375 hesapla", "12 çarpı 4 kaç eder" -> klavyeyle yazılacak "125+375"
_SPOKEN_OPS = (("artı", "+"), ("eksi", "-"), ("çarpı", "*"), ("kere", "*"), ("bölü", "/"))
_CALC_VERB = re.compile(r"\s*(?:'?[iıuü]?\s*)?(?:hesapla\w*|hesaplat\w*|kaç\s+eder\w*|kaçtır|sonucu\s+bul\w*|"
                        r"topla\w*|çarp\w*|böl\w*|çıkar\w*)\s*[.!?]*$", re.I)


def spoken_math(text):
    """Cümlenin sonundaki işlemi bul: '... ve 125 artı 375 hesapla' -> '125+375'; işlem yoksa None."""
    m = _CALC_VERB.search(text)
    if not m:
        return None
    head = text[:m.start()]
    for w, op in _SPOKEN_OPS:
        head = re.sub(rf"(?<=\d)\s*\b{w}\b\s*(?=[\d(-])", op, head, flags=re.I)
    e = re.search(r"[\d(][\d\s+\-*/×xX÷:().,]*$", head)
    if not e:
        return None
    r = math_expr(e.group(0))
    return r[0] if r else None


def rule_plan(goal):
    """Türkçe cümle yapısından adımlar: 'discorddan dm'ye gir ahmet'e selam yaz' ->
    [GIT dm, GIT ahmet, MESAJ selam]. Çözemediği bir parça kalırsa None (o zaman model böler)."""
    t = feat.norm(goal).strip(" .!?")
    calc = spoken_math(t)
    if calc:                 # hesap: işlemi klavyeyle yaz, Enter, sonucu pencerede oku (_type_to_app)
        return [("MESAJ", calc)]
    app = feat.app_in_text(t)
    sent = _send_plan(t, app)
    if sent:
        return [(k, _msg_case(goal, v) if k == "MESAJ" else _orig_case(goal, v)) for k, v in sent if v] or None
    plan, pos, pending_msg = [], 0, None
    for m in _VERB.finditer(t):
        obj, verb = m.group(1).strip(), m.group(2).lower()
        pos = m.end()
        words = obj.split()
        if app:      # uygulama adını taşıyan kelimeleri çıkar ("discorddan", "steamde", "hesap makinesinde")
            words = _drop_app(words, app)
        obj = " ".join(words)
        if verb.startswith("mesaj") or verb in ("gönder", "yolla") or verb.startswith("yaz"):
            person, msg = _person_and_msg(obj, words, verb)
            if person:
                plan.append(("GIT", person))
            if msg:
                plan.append(("MESAJ", msg))
            else:
                pending_msg = True
            continue
        if not obj:
            if app and verb in ("aç", "gir", "git", "geç"):
                continue          # "youtube'a gir": uygulamanın kendisi, zaten açılıyor
            return None
        if verb in ("gir", "git", "geç", "dön", "aç"):
            # "kütüphanesinde psikoz adlı listeye" -> önce kütüphane, sonra psikoz
            places, obj = _split_place(obj)
            plan += [("GIT", p) for p in places]
            locs, target = _loc_and_name(obj)
            if verb == "aç":                     # "kütüphaneyi aç" -> kütüphane
                target = _strip(target, acc=True)
            for loc in locs:
                plan.append(("GIT", loc))
            if not target or (app and feat.app_in_text(target) == app):
                continue
            plan.append(("GIT", target))
        elif verb in ("göster", "bul"):
            # "csyi kütüphanede göster" -> önce kütüphaneye, sonra cs'ye;
            # "arkadaş listesinden adnein isimli kişi bul" -> önce arkadaş listesi, sonra adnein
            places, obj = _split_place(obj)
            plan += [("GIT", p) for p in places]
            locs = [w for w in obj.split() if _LOC.match(w) and not _FILLER.fullmatch(w)]
            others = " ".join(w for w in obj.split() if w not in locs)
            for w in locs:
                plan.append(("GIT", _LOC.match(w).group(1).strip("'")))
            m_named = _NAMED.match(others)
            name = _strip(m_named.group(1)) if m_named else _strip(others, acc=True)
            if name:
                plan.append(("GIT", name))
        elif verb in ("arat", "ara"):
            plan.append(("ARA", _strip(obj, acc=True)))
        elif verb in ("tıkla", "bas"):
            plan.append(("TIKLA", _strip(obj, dative=True)))
        elif verb in ("oynat", "çal"):
            q = _strip(obj, acc=True)
            plan += [("ARA", q), ("TIKLA", q)]
    rest = _strip(t[pos:])
    if rest:
        if pending_msg:
            plan.append(("MESAJ", _strip(t[pos:].strip(" :"))))
        else:
            return None
    plan = [(k, _orig_case(goal, v)) for k, v in plan if v]
    return plan or None


# kullanıcının kuralı: "o kişiyi bulmadan önce uygulamanın arkadaş listesini bulman lazım", "önce X'i aç sonra ..."
_RULE_BEFORE = re.compile(r"^(?P<a>.+?)\s+\w+(?:madan|meden|mazdan|mezden)\s+önce\s+(?P<b>.+?)\s+"
                          r"(?:bul|aç|git|gir|geç|bak|seç)\w*(?:\s+(?:lazım|gerek\w*))?\s*[.!]*$", re.I)
_RULE_FIRST = re.compile(r"^(?:her zaman\s+)?önce\s+(?P<b>.+?)\s+(?:bul|aç|git|gir|geç|bak|seç)\w*\s*(?:,|ve)?\s*"
                         r"(?:sonra|ondan sonra|daha sonra)\s+(?P<a>.+)$", re.I)
_RULE_FILL = re.compile(r"(?i)^(uygulama\w*|programın|programdaki|sitenin|sitedeki|onun|o|bu|şu)$")


def apply_rules(plan, rules):
    """Kullanıcının kurallarına göre plana 'GIT <bölüm>' ekle (cümle yapısından; uygulamaya özel değil).
    Döner: (yeni_plan, eklenenler)."""
    added = []
    for r in rules or []:
        do = feat.norm(r.get("do", "")).strip()
        m = _RULE_BEFORE.match(do) or _RULE_FIRST.match(do)
        if not m:
            continue
        words = [w for w in m.group("b").split() if not _RULE_FILL.match(w)]
        if not words:
            continue
        place = " ".join(words[:-1] + [feat.kok(words[-1])])
        a = m.group("a")
        # 'A' planın hangi adımı: kişi -> mesajdan önceki GIT; mesaj/yazmak -> MESAJ; yoksa adı geçen adım
        idx = None
        if re.search(r"\b(kişi\w*|birini|birine|onu|ona|arkadaş\w*|kullanıcı\w*)\b", a):
            idx = next((i for i, (k, v) in enumerate(plan) if k == "GIT" and i + 1 < len(plan)
                        and plan[i + 1][0] == "MESAJ"), None)
            if idx is None:
                continue          # kural bir kişiyle ilgili ama bu işte kişi yok ("not defterine yaz")
        if idx is None and re.search(r"\b(mesaj\w*|yaz\w*|gönder\w*)\b", a):
            idx = next((i for i, (k, v) in enumerate(plan) if k == "MESAJ"), None)
        if idx is None:      # adı geçen adım: kök kelime olarak geçmeli ('o' gibi kısa bir parça değil)
            idx = next((i for i, (k, v) in enumerate(plan)
                        if len(feat.kok(feat.norm(v))) >= 3
                        and re.search(r"(?<!\w)" + re.escape(feat.kok(feat.norm(v))), a)), None)
        if idx is None:
            continue
        known = {feat.fold(" ".join(feat.kokler(v))) for _, v in plan}
        if feat.fold(" ".join(feat.kokler(place))) in known:
            continue                                   # zaten planda
        plan = plan[:idx] + [("GIT", place)] + plan[idx:]
        added.append(place)
    return plan, added


def json_points(v):
    """[x, y] / [x1, y1, x2, y2] listesini _nokta'nın okuyacağı metne çevir."""
    return " ".join(str(n) for n in v) if isinstance(v, (list, tuple)) else str(v or "")


def _msg_case(goal, text):
    """Mesajı kullanıcının yazdığı gibi (büyük/küçük harf, noktalama) geri al."""
    low = feat.norm(goal)
    i = low.find(text)
    if i >= 0 and len(low) == len(goal):
        return goal[i:i + len(text)]
    return _orig_case(goal, text)


def _orig_case(goal, text):
    """Küçük harfe çevrilmiş adı kullanıcının yazdığı hâline döndür ('adneın' -> 'ADNEIN'): aramada 'ı/i' karışmasın."""
    toks = re.findall(r"[^\s\"“”']+", goal)
    out = []
    for w in text.split():
        hit = next((o for o in toks if feat.norm(o) == w), None) or \
            next((o[:len(w)] for o in toks if feat.norm(o).startswith(w) and len(o) >= len(w)), None)
        out.append(hit if hit and feat.norm(hit) == w else w)
    return " ".join(out)


_UI_WORDS = feat.APP_DIR / "skye_ui_words.json"


def ui_words(text):
    """Türkçe arayüz sözünün İngilizce karşılıkları (model bir kez çevirir, dosyada saklanır)."""
    import json
    key = feat.norm(text).strip()
    try:
        cache = json.loads(_UI_WORDS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cache = {}
    if key in cache:
        return cache[key]
    if not re.search(r"[çğıöşü]|\b(liste|ayar|arkadaş|mesaj|sohbet|sayfa|bölüm|kişi|oyun|hesap|profil|giriş|çıkış|"
                     r"kütüphane|mağaza|indir|geçmiş|bildirim)", key):
        return []          # zaten İngilizce/özel ad gibi duruyor: modele sorma
    words = llm.arayuz_adlari(text)
    cache[key] = words
    try:
        _UI_WORDS.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError:
        pass
    return words


class Agent:
    def __init__(self, goal, note, skip_pid, on_step, on_done, exclude_rects=()):
        self.goal, self.note, self.skip_pid = goal, note, skip_pid
        self.rules = []
        self.on_step, self.on_done = on_step, on_done      # arka plan iş parçacığından çağrılır
        self.exclude = exclude_rects
        self.stop = False
        self.done_steps = []        # kullanıcıya söylenecek, gerçekten yapılan adımlar
        self.hwnd = self.pid = None
        self.prepared = None
        self.person = None
        self.blocked = None
        self.sent_to = None         # mesaj gerçekten gönderildiyse kime (Skye bir sonraki istekte hatırlasın)
        self.trace = []             # tekrar oynatılabilir adımlar [(tür, metin)]: iş başarılı olursa kaydedilir
        self.trace_ok = True        # adı okunamayan bir yere tıklandıysa (sadece konum) tekrar oynatılamaz
        self.missing_person = None  # mesaj gidecek kişi bulunamadıysa söylenen ad (Skye yeni adını sorar)
        self.person_choices = []    # adı söylenen kelimeyle başlayan kişiler ('naz' -> ['nazaskim!!', 'Nazlı'])
        self.person_alts = {}       # takma adı çözülen kişinin kullanıcının söylediği adları {'meow': ['naz']}
        self.renamed = None         # takma ad eskimiş, söylenen adla bulundu: (eski ad, söylenen ad)

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()

    # ------------------------------------------------------------ okuma ---
    def _target(self):
        """Sadece işin yapıldığı uygulamanın penceresi (başka pencerelere asla yazma/tıklama)."""
        top = scr.top_app_window(self.skip_pid)
        if not self.pid:
            return top
        if top and scr.window_pid(top) == self.pid:
            return top                    # aynı uygulamanın açtığı yeni pencere / iletişim kutusu
        if self.hwnd and user32.IsWindow(self.hwnd) and user32.IsWindowVisible(self.hwnd):
            uia.focus(self.hwnd)
            return self.hwnd
        wins = [h for h, _, _ in scr.app_windows(self.skip_pid) if scr.window_pid(h) == self.pid]
        if not wins and self.prepared:
            # uygulama penceresini kapatıp yenisini açtı (ör. çıkış yapınca giriş ekranı yeni pencere, hatta yeni
            # süreç): aynı uygulamanın penceresine yeniden kilitlen
            wins = [h for h, t, e in scr.app_windows(self.skip_pid) if self._matches(self.prepared, h, t, e)]
        if wins:
            self.hwnd, self.pid = wins[0], scr.window_pid(wins[0])
            uia.focus(wins[0])
            return wins[0]
        return None

    def _excluded(self):
        """Skye'ın kendi parçaları (gerçek piksel). exclude bir fonksiyonsa her seferinde güncel hâli sorulur:
        Skye iş sırasında yer değiştirir."""
        try:
            return list(self.exclude() if callable(self.exclude) else self.exclude or ())
        except Exception:
            return []

    def _front(self, hwnd):
        """Klavyeyle yazmadan/tuşa basmadan önce: tuşlar hep öndeki pencereye gider, o yüzden hedef pencere
        gerçekten önde değilse yazma (yoksa kullanıcının o an kullandığı pencereye yazılır)."""
        root = lambda h: user32.GetAncestor(h, 2) if h else 0      # GA_ROOT
        for _ in range(2):
            uia.focus(hwnd)
            if root(user32.GetForegroundWindow()) == root(hwnd):
                return
            time.sleep(0.3)
        raise RuntimeError(f"'{scr.window_info(hwnd)[0]}' penceresini öne getiremedim; başka bir pencereye "
                           f"yazmamak için yazmadım")

    def _keys(self, hwnd, text=None, combo=None):
        """Hedef pencere öndeyse yaz ya da tuşa bas."""
        self._front(hwnd)
        if text is not None:
            act.type_text(text)          # yazarken pencere değişirse kendisi durur
        if combo:
            if text is not None and user32.GetAncestor(user32.GetForegroundWindow(), 2) != \
                    user32.GetAncestor(hwnd, 2):
                # yazdıktan sonra kullanıcı başka pencereye geçti: geri çekip Enter'a basma (yanlış yere gider)
                raise RuntimeError("yazdıktan sonra öndeki pencere değişti, tuşa basmadım")
            act.press(combo)

    def _lock(self, hwnd):
        self.hwnd = hwnd
        self.pid = scr.window_pid(hwnd) if hwnd else None
        pc.act_at_window(hwnd)           # Skye işin yapılacağı pencereye gitsin

    @staticmethod
    def _matches(found, h, title, exe):
        names = {re.sub(r"[\W_]+", "", found[1].lower()), re.sub(r"[\W_]+", "", str(found[2]).lower().split("\\")[-1]
                                                                  .split(".")[0])}
        flat_t, flat_e = re.sub(r"[\W_]+", "", title.lower()), re.sub(r"[\W_]+", "", exe.lower())
        return any(n and len(n) >= 3 and (n in flat_e or flat_e in n or n in flat_t) for n in names)

    def _prepare(self, found=None):
        """Görevde bir uygulama/site adı geçiyorsa önce onu öne getir (yoksa aç) ve işi o pencereye kilitle.
        found: açılacak şey önceden bulunduysa (feat.find_target sonucu)."""
        found = found or feat.app_in_text(self.goal)
        self.prepared = found
        if not found:
            self._lock(scr.top_app_window(self.skip_pid))
            return None
        if found[0] == "app":
            for h, title, exe in scr.app_windows(self.skip_pid):
                if self._matches(found, h, title, exe):
                    uia.focus(h)
                    self._lock(h)
                    return f"{found[1]} zaten açıktı, öne getirildi"
        before = {h for h, _, _ in scr.app_windows(self.skip_pid)}
        top_before = scr.top_app_window(self.skip_pid)
        label = feat.open_target(found)
        self.on_step(f"{label} açılıyor")
        self.done_steps.append(f"{label} açıldı")
        # Açılan pencereyi adından/programından tanı. "O an en üstteki pencere" yetmez: Windows yeni açılan
        # pencereyi her zaman öne almıyor ve iş, kullanıcının o an kullandığı başka bir pencereye kilitlenebiliyor.
        target = None
        for i in range(24):                       # yeni pencere ya da sekme gelsin (en çok ~12 sn)
            time.sleep(0.5)
            wins = scr.app_windows(self.skip_pid)
            hit = next((h for h, t, e in wins if self._matches(found, h, t, e)), None)
            if hit:
                target = hit
                break
            if found[0] == "app":
                new = [h for h, _, _ in wins if h not in before]
                if new:                           # uygulamanın adı başlıkta yazmayan yeni penceresi
                    target = new[0]
                    break
            elif i >= 5:                          # site: sekme başlığı gelmediyse öne yeni gelen tarayıcı
                top = scr.top_app_window(self.skip_pid)
                if top and top != top_before:
                    target = top
                    break
        if not target:
            self.on_step(f"{label} penceresini bulamadım; başka bir pencerede iş yapmamak için durdum")
            self.done_steps.pop()
            self.hwnd = None
            return None
        uia.focus(target)
        scr.settle(target, 1.5)
        self._lock(target)
        return f"{label} açıldı"

    def _read(self, ui, hwnd, add_ocr=False):
        """Öğeleri oku; erişilebilirlik az şey verirse (ya da add_ocr) ekrandaki yazılardan da öğe yap (OCR)."""
        items = []
        try:
            items = ui.read(hwnd)
        except Exception:
            items = []
        if len(items) < 8 or add_ocr:
            try:
                boxes = [it["rect"] for it in items if it.get("ct") in (50004, 50003) and it.get("rect")]
                # yazı alanlarının içindeki metin (kullanıcının yazdığı arama vb.) tıklanacak bir şey değil
                items += [o for o in self._ocr_items(hwnd, tiles=(add_ocr == "tiles"))
                          if not any(b[0] <= o["x"] <= b[2] and b[1] <= o["y"] <= b[3] for b in boxes)]
            except Exception:
                pass
        ui.items = items[:220]
        return ui.items

    def _ocr_items(self, hwnd, tiles=False):
        """Ekrandaki yazılardan öğeler. tiles=True: pencereyi parça parça büyütüp oku (çok küçük yazılar için)."""
        rect = scr.window_rect(hwnd)
        img, origin = scr.grab()
        x0, y0 = max(0, rect[0] - origin[0]), max(0, rect[1] - origin[1])
        img = img.crop((x0, y0, min(img.width, rect[2] - origin[0]), min(img.height, rect[3] - origin[1])))
        ox, oy = origin[0] + x0, origin[1] + y0
        parts = []
        if tiles:
            # sekmeler/menüler çoğu zaman pencerenin üstünde ve küçük yazılı: üst kısmı ince şeritler hâlinde
            # büyütüp oku (Windows OCR küçük yazıyı ancak böyle yakalıyor)
            top = max(120, int(img.height * 0.25))
            for by in range(0, top, 28):
                parts.append((img.crop((0, by, img.width, min(img.height, by + 40))), 0, by, 3))
        else:
            parts.append((img, 0, 0, 2 if img.width * img.height < 2600 * 1500 else 1))
        ex = [tuple(r) for r in self._excluded()]
        out, seen = [], set()
        root = user32.GetAncestor(hwnd, 2)       # GA_ROOT

        def mine(x, y):
            """Bu nokta gerçekten hedef pencerenin mi? Üstüne binen başka bir pencerenin yazısı tıklanacak
            bir öğe sayılmasın (yoksa o pencereye tıklanıp yazılabiliyor)."""
            with scr.Physical():
                h = user32.WindowFromPoint(pc.wt.POINT(int(x), int(y)))
            return bool(h) and user32.GetAncestor(h, 2) == root
        for part, bx, by, k in parts:
            if k > 1:
                part = part.resize((part.width * k, part.height * k))
            for ln in scr.ocr(part, (0, 0)):
                ws = [(ox + bx + w[0] // k, oy + by + w[1] // k, max(1, w[2] // k), max(1, w[3] // k), w[4])
                      for w in ln.get("words") or []]
                ws = sorted((w for w in ws if not any(r[0] <= w[0] <= r[2] and r[1] <= w[1] <= r[3] for r in ex)),
                            key=lambda w: w[0])
                # aynı satırdaki ayrı düğmeleri ('Store  Library  Community') boşluklarından ayır
                groups, cur = [], []
                for w in ws:
                    if cur and w[0] - (cur[-1][0] + cur[-1][2]) > max(cur[-1][3], w[3]) * 1.2:
                        groups.append(cur)
                        cur = []
                    cur.append(w)
                if cur:
                    groups.append(cur)
                for g in groups:
                    text = " ".join(str(w[4]) for w in g).strip()
                    x1, y1 = min(w[0] for w in g), min(w[1] for w in g)
                    x2, y2 = max(w[0] + w[2] for w in g), max(w[1] + w[3] for w in g)
                    key = (text.lower(), (x1 + x2) // 40, (y1 + y2) // 40)
                    if len(text) < 2 or key in seen or not mine((x1 + x2) // 2, (y1 + y2) // 2):
                        continue
                    seen.add(key)
                    out.append({"el": None, "name": text[:80], "kind": "yazı", "ct": 0,
                                "x": (x1 + x2) // 2, "y": (y1 + y2) // 2})
        return out

    # ------------------------------------------------- ekrana bakarak (görüntü modeli) ---
    def _shot(self, hwnd):
        """Pencerenin görüntüsü (modele gidecek JPEG), görüntü boyutu ve pencerenin ekrandaki yeri."""
        import io
        if user32.GetForegroundWindow() != hwnd:    # görüntüde başka bir pencere olmasın
            uia.focus(hwnd)
            time.sleep(0.4)
        rect = scr.window_rect(hwnd)
        if not rect:
            return None
        img, origin = scr.grab()
        img = img.crop((rect[0] - origin[0], rect[1] - origin[1], rect[2] - origin[0], rect[3] - origin[1]))
        k = min(1.0, 1280 / max(img.size))
        if k < 1:
            img = img.resize((int(img.width * k), int(img.height * k)))
        buf = io.BytesIO()
        img.convert("RGB").save(buf, "JPEG", quality=85)
        return buf.getvalue(), img.size, rect

    def _point_click(self, hwnd, rect, fx, fy):
        """Pencere içinde oranla verilen noktaya tıkla (Skye'ın kendi penceresine asla)."""
        x = int(rect[0] + fx * (rect[2] - rect[0]))
        y = int(rect[1] + fy * (rect[3] - rect[1]))
        # Skye'ın kendi penceresi o noktanın üstündeyse mouse_click tıklama süresince onu gizler; tıklama yalnızca
        # hedef pencereye gider (başka bir pencere varsa tıklamaz)
        uia.focus(hwnd)
        time.sleep(0.15)
        if not uia.mouse_click(x, y, hwnd):
            raise RuntimeError("o noktanın üstünde başka bir pencere var")
        return x, y

    def _vision_click(self, hwnd, target, person=False):
        """Öğe listesinde bulunamayanı ekran görüntüsünde modele buldurup tıkla.
        person: mesaj gidecek kişi; benzer başka bir ad ya da bir kutuya yazılmış yazı kişi sanılmasın."""
        if not llm.konum_bulur_mu() or self.BUY_RE.search(target) and not self.BUY_RE.search(self.goal):
            return None
        shot = self._shot(hwnd)
        if not shot:
            return None
        jpeg, size, rect = shot
        ask = target
        if person:
            ask = (f"the contact/user entry whose displayed name is exactly '{target}' (a person in a friends, "
                   f"contacts or chat list). NOT text typed inside a search or input box, NOT a search suggestion, "
                   f"NOT a different person with another name. If no such entry is visible, answer YOK")
        p = llm.ekranda_bul(jpeg, size, ask, f"Kullanıcının isteği: {self.goal}")
        if not p:
            return None
        self._point_click(hwnd, rect, *p)
        return f"'{target}' öğesini ekranda görüp tıkladım"

    VISIT_RE = re.compile(r"(arasında|hepsin|hepsi|tümün|bütün|tek tek|sırayla|sırasıyla|dolaş|gez)")

    def _visit_all(self, goal):
        """Gezinme görevi: ekrana bir kez bakıp gezilecek öğelerin hepsini bul, sırayla tıkla.
        Hiç öğe bulunamazsa None (adım adım döngü dener)."""
        hwnd = self._target()
        shot = self._shot(hwnd) if hwnd else None
        if not shot:
            return None
        jpeg, size, rect = shot
        wants_buy = bool(self.BUY_RE.search(goal))
        items = [(n, p) for n, p in llm.ekranda_hepsini_bul(jpeg, size, goal, scr.window_info(hwnd)[0])
                 if wants_buy or not self.BUY_RE.search(n)]
        if not items:
            return None
        self.on_step(f"{len(items)} yer buldum: " + ", ".join(n for n, _ in items))
        visited = []
        for name, p in items[:MAX_STEPS]:
            if self.stop:
                return False, "Durdurdum."
            if self._target() != hwnd:
                break                      # başka bir pencere açıldı: kalanlar artık aynı yerde olmayabilir
            try:
                self._point_click(hwnd, rect, *p)
            except Exception as e:
                self.on_step(f"'{name}' öğesine tıklayamadım ({e})")
                continue
            visited.append(name)
            self.done_steps.append(f"'{name}' öğesine tıkladım")
            self.on_step(f"'{name}' öğesine tıkladım")
            time.sleep(2.0)              # kullanıcı her yeri görebilsin
        if not visited:
            return None
        return True, "Gezdiğim yerler: " + ", ".join(visited) + "."

    @staticmethod
    def _vision_step(reply):
        """Modelin JSON adımı -> sözlük ya da None ('{"action": "click", "point_2d": [x, y], ...}')."""
        import json
        m = re.search(r"\{.*\}", reply or "", re.DOTALL)
        if not m:
            return None
        try:
            step = json.loads(m.group(0))
        except ValueError:
            return None
        return step if isinstance(step, dict) and step.get("action") else None

    def _vision_loop(self, goal, history, max_steps):
        """Görev kurallarla adımlara bölünemediyse: model her adımda ekrana bakıp ne yapacağını seçer
        ('sekmeler arasında dolaş', 'ilk videoyu aç' gibi)."""
        clicks, labels, fails, again = [], [], 0, 0
        checked = False
        # "sekmeler arasında dolaş", "hepsini tek tek gez": aynı yere ikinci kez gitmek ilerleme değildir
        visiting = bool(self.VISIT_RE.search(feat.norm(goal)))
        if visiting:
            done = self._visit_all(goal)
            if done:
                return done
        for step in range(max_steps):
            if self.stop:
                return False, "Durdurdum."
            hwnd = self._target()
            shot = self._shot(hwnd) if hwnd else None
            if not shot:
                return False, "İşin yapılacağı pencere kapandı."
            jpeg, size, rect = shot
            title, exe = scr.window_info(hwnd)
            reply = llm.ekran_adimi(goal, self.note, jpeg, title, exe, history[-10:], labels)
            if reply is None:
                return False, "Görüntü modeline ulaşamadım (Ollama çalışıyor mu?)."
            st = self._vision_step(reply)
            if not st:
                fails += 1
                history.append(f"(unreadable reply {reply[:60]!r}; answer with one JSON line only)")
                if fails >= 3:
                    return False, "Ne yapacağıma karar veremedim."
                continue
            kind = str(st.get("action")).lower()
            if kind == "done":
                if not step:
                    return False, "Hiçbir şey yapmadan bitti dedi; yapamadım."
                if not self._verified(hwnd, history, checked):
                    checked = True
                    continue
                return True, st.get("summary") or "Bitti." 
            if kind == "fail":
                return False, st.get("reason") or "Bunu yapamadım."
            shown = None
            try:
                if kind == "click":
                    name = str(st.get("label") or "bir yer").strip()
                    p = llm._nokta(json_points(st.get("point_2d")), size)
                    if not p:
                        raise RuntimeError("no valid point_2d [x, y]")
                    if self.BUY_RE.search(name) and not self.BUY_RE.search(goal):
                        raise RuntimeError("buying/paying is not allowed")
                    if visiting and feat.norm(name) in {feat.norm(x) for x in labels}:
                        again += 1
                        if again >= 2:          # gezilmemiş yer kalmadı
                            return True, "Gezdiğim yerler: " + ", ".join(dict.fromkeys(labels)) + "."
                        raise RuntimeError(f"'{name}' was already visited; click one not in 'Already clicked' "
                                           f"or output done")
                    again = 0
                    if sum(abs(p[0] - q[0]) < 0.02 and abs(p[1] - q[1]) < 0.02 for q in clicks[-3:]) >= 2:
                        raise RuntimeError("you keep clicking the same place; try something else")
                    clicks.append(p)
                    labels.append(name)
                    self._point_click(hwnd, rect, *p)
                    line, shown = f"clicked '{name}'", f"'{name}' öğesine tıkladım"
                    if name == "bir yer" or len(name) < 2:
                        self.trace_ok = False        # adı bilinmeyen yer: bir dahaki sefere adla bulunamaz
                    self.trace.append(("TIKLA", name))
                elif kind == "type":
                    text = str(st.get("text") or "").strip()
                    if not text or difflib.SequenceMatcher(None, feat.norm(text), feat.norm(goal)).ratio() > 0.6:
                        raise RuntimeError("do not type the task itself; type only the short text the box needs")
                    self._keys(hwnd, text=text)
                    line, shown = f"typed '{text}'", f"'{text}' yazdım"
                    self.trace.append(("YAZ", text))
                elif kind == "key":
                    combo = str(st.get("key") or "enter").strip().lower()
                    self._keys(hwnd, combo=combo)
                    line, shown = f"pressed {combo}", f"{combo} tuşuna bastım"
                    self.trace.append(("TUS", combo))
                elif kind == "scroll":
                    up = "up" in str(st.get("direction")).lower()
                    with scr.Physical():
                        user32.SetCursorPos((rect[0] + rect[2]) // 2, (rect[1] + rect[3]) // 2)
                    scr.scroll(5 if up else -5)
                    line = f"scrolled {'up' if up else 'down'}"
                    self.trace.append(("KAYDIR", "yukarı" if up else "aşağı"))
                elif kind == "wait":
                    time.sleep(2.0)
                    line = "waited"
                    self.trace.append(("BEKLE", ""))
                else:
                    raise RuntimeError(f"unknown action {kind!r}")
                fails = 0
            except Exception as e:
                fails += 1
                line = f"{kind} -> NOT DONE: {e}"
                if fails >= 4:
                    return False, "İlerleyemedim: " + str(e)
            history.append(f"{step + 1}) {line}")
            if shown:
                self.done_steps.append(shown)
                self.on_step(shown)
            scr.settle(hwnd, 1.5)
        return False, "Adım sınırına geldim."

    def _check(self, kind, arg, last, ui=None):
        """Modelin saçma ya da riskli adımlarını yapmadan önce yakala (görevi kopyalayıp yazmak, istenmeden
        'Sil'/'Satın al' gibi bir düğmeye basmak)."""
        if kind == "TIKLA" and ui is not None:
            m = re.match(r"\s*(\d+)", arg)
            items = getattr(ui, "items", None) or []
            if m and 0 < int(m.group(1)) <= len(items):
                name = str(items[int(m.group(1)) - 1].get("name") or "")
                hit = RISKY.search(name)
                if hit and not RISKY.search(self.goal or "") and not RISKY.search(self.note or ""):
                    return (f"'{name}' riskli bir işlem ({hit.group(0)}); kullanıcı bunu istemedi. Ona tıklama: "
                            "başka yol dene ya da YAPAMAM yazıp kullanıcıya sor")
        if kind == "YAZ":
            m = re.match(r"\s*(\d+)?\s*\|?\s*(.*)$", arg, re.DOTALL)
            text = (m.group(2) if m else arg).strip().strip("\"'")
            if difflib.SequenceMatcher(None, feat.norm(text), feat.norm(self.goal)).ratio() > 0.6 \
                    or re.search(r"\b(aç|başlat|gir|tıkla|gönder|arat)\b", feat.norm(text)) and len(text) > 25:
                return "görevin kendisini yazma; sadece kutuya yazılması gereken kısa metni yaz"
            if not self.hwnd:
                return "önde işin yapılacağı uygulama yok"
        if kind == "AC" and feat.app_in_text(arg) is None and feat.find_target(arg) is None:
            return "böyle bir uygulama yok"
        return None

    # ------------------------------------------------------------ eylem ---
    def _click(self, ui, n, hwnd):
        it = ui.items[n - 1]
        if it["el"] is None:            # OCR'dan gelen yazı: fareyle tıkla
            uia.focus(hwnd)
            if not uia.mouse_click(it["x"], it["y"], hwnd):
                raise RuntimeError(f"'{it['name']}' yazısının üstünde başka bir pencere var")
            return it["name"]
        return ui.click(n, hwnd)

    def _type(self, ui, n, text, hwnd):
        name = None
        if n:
            it = ui.items[n - 1]
            if it["el"] is None:
                uia.focus(hwnd)
                if not uia.mouse_click(it["x"], it["y"], hwnd):
                    raise RuntimeError(f"'{it['name']}' alanına ulaşamadım")
                name = it["name"]
            else:
                name = ui.focus_item(n, hwnd)
            time.sleep(0.2)
            if it["ct"] in (50004, 50003):
                self._keys(hwnd, combo="ctrl+a")    # alanda eski yazı varsa üstüne yaz
                before = ""
            else:
                before = act.focused_text()
        else:
            before = act.focused_text()
        self._keys(hwnd, text=text)
        if not (n and ui.items[n - 1].get("pw")):     # şifre alanı geri okunmaz
            self._verify_typed(hwnd, text, before)
        return name

    @staticmethod
    def _same_text(a):
        """Karşılaştırma için sadeleştirilmiş yazı (boşluklar tek, küçük harf)."""
        return re.sub(r"\s+", " ", a or "").strip().casefold()

    def _verify_typed(self, hwnd, text, before):
        """Yazılan metin alanda gerçekten var mı (UI Automation ile geri okunur)? Alan önceden boşsa ve yazı
        bozuk çıktıysa bir kez temizleyip yeniden yazar; alanda kullanıcının yazısı varsa ona dokunmaz, hata verir.
        Alan okunamıyorsa (uygulama göstermiyor) doğrulama atlanır."""
        time.sleep(0.4)
        got = act.focused_text()
        if got is None or self._same_text(text) in self._same_text(got):
            return
        if not (before or "").strip():
            self._keys(hwnd, combo="ctrl+a")
            time.sleep(0.15)
            self._keys(hwnd, combo="delete")
            time.sleep(0.3)
            self._keys(hwnd, text=text)
            time.sleep(0.4)
            got = act.focused_text()
            if got is None or self._same_text(text) in self._same_text(got):
                return
        raise RuntimeError(f"yazı doğru yazılamadı: alanda '{(got or '')[:60]}' görünüyor")

    def _do(self, ui, hwnd, kind, arg):
        """Bir adımı yap. Döndürür: (geçmiş satırı, kullanıcıya gösterilecek satır ya da None)."""
        kind = kind.upper().replace("İ", "I").replace("Ş", "S").replace("Ç", "C")
        if kind in ("TIKLA", "TIKLAT"):
            m = re.match(r"\s*(\d+)", arg)
            if not m or not (1 <= int(m.group(1)) <= len(ui.items)):
                return f"TIKLA {arg} -> geçersiz numara, listeden bir numara seç", None
            name = self._click(ui, int(m.group(1)), hwnd)
            self.trace.append(("TIKLA", name))
            return f"TIKLA {m.group(1)} -> '{name}' tıklandı", f"'{name}' öğesine tıkladım"
        if kind == "YAZ":
            m = re.match(r"\s*(\d+)?\s*\|?\s*(.*)$", arg, re.DOTALL)
            n = int(m.group(1)) if m and m.group(1) else None
            text = (m.group(2) if m else arg).strip().strip('"').strip("'")
            if not text:
                return "YAZ -> yazılacak metin yoktu", None
            if n and not (1 <= n <= len(ui.items)):
                return f"YAZ {n} -> geçersiz numara", None
            name = self._type(ui, n, text, hwnd)
            if name:
                self.trace.append(("KUTU", name))
            self.trace.append(("YAZ", text))
            where = f"'{name}' alanına " if name else ""
            return f"YAZ -> {where}'{text}' yazıldı", f"{where}'{text}' yazdım"
        if kind == "TUS":
            combo = arg.strip().strip('"').lower() or "enter"
            self._keys(hwnd, combo=combo)
            self.trace.append(("TUS", combo))
            return f"TUS {combo} -> basıldı", f"{combo} tuşuna bastım"
        if kind == "AC":
            name = arg.strip().strip('"')
            found = feat.find_target(name)
            if not found:
                return f"AC {name} -> böyle bir uygulama ya da site bulunamadı", None
            label = feat.open_target(found)
            self.trace_ok = False                # iş başka bir uygulamaya geçti: tek uygulamalık kayıt tutmaz
            time.sleep(1.0)                      # yeni pencere öne gelsin
            scr.settle(scr.top_app_window(self.skip_pid), 2.0)
            self._lock(scr.top_app_window(self.skip_pid))
            return f"AC {name} -> {label} açıldı", f"{label} uygulamasını açtım"
        if kind == "BEKLE":
            time.sleep(2.0)
            self.trace.append(("BEKLE", ""))
            return "BEKLE -> beklendi", None
        return f"{kind} -> anlaşılmadı", None


    # ------------------------------------------------- planın adımları (modelsiz) ---
    # Arayüzlerde sık geçen Türkçe/İngilizce karşılıklar (hiçbir uygulamaya özel değil)
    SYN = {"dm": ["direct messages", "doğrudan mesajlar", "özel mesajlar", "messages", "mesajlar"],
           "özel mesaj": ["direct messages", "doğrudan mesajlar"],
           "kütüphane": ["library"], "mağaza": ["store"], "ayarlar": ["settings", "user settings"],
           "ana sayfa": ["home"], "anasayfa": ["home"], "arkadaşlar": ["friends"], "profil": ["profile"],
           "bildirimler": ["notifications", "inbox"], "mesajlar": ["messages", "direct messages"],
           "keşfet": ["explore", "discover"], "abonelikler": ["subscriptions"], "geçmiş": ["history"],
           "indirilenler": ["downloads"], "topluluk": ["community"], "oyunlar": ["games"],
           "çalma listesi": ["playlist", "playlists"], "sohbet": ["chat"], "sunucu": ["server"]}
    SEARCH_RE = re.compile(r"(\bara\b|arama|\bara\w*|search|find|\bbul\b|filtre|filter|conversation|sohbet bul)",
                           re.IGNORECASE)
    MSG_RE = re.compile(r"(mesaj|message|write|send|gönder|reply|yanıt|sohbet|chat)", re.IGNORECASE)
    ADDRESS_RE = re.compile(r"(adres|address)", re.IGNORECASE)
    CLICKABLE = ("bağlantı", "düğme", "liste öğesi", "sekme", "ağaç öğesi", "menü öğesi", "öğe", "yazı", "seçenek")

    def _variants(self, text):
        t = feat.norm(text).strip(" .'\"")
        base = re.sub(r"'.*$", "", t)
        out = [t, base] + [base[:-len(s)] for s in feat._SUFFIXES if base.endswith(s) and len(base) - len(s) >= 2]
        for v in list(out):
            out += self.SYN.get(v, [])
            a = feat.ALIASES.get(v)
            if a and a not in feat.SYSTEM_APPS and ":" not in a:
                out.append(a)                      # kısaltma: 'cs' -> 'counter-strike 2'
        return [v for v in dict.fromkeys(out) if len(v) >= 2]

    @staticmethod
    def _score(name, variants):
        n = feat.norm(name)
        # 'Bluetooth ve cihazlar' söylenirken çoğu zaman 've' düşer: 'bluetooth cihazlar' da tam eşleşsin
        if any(re.sub(r"\s+(?:ve|and|&)\s+", " ", n) == v for v in variants):
            return 1.0
        best = 0.0
        for v in variants:
            if n == v:
                return 1.0
            if re.match(re.escape(v) + r"\b", n):
                best = max(best, 0.92 - min(len(n) - len(v), 60) / 300)
            elif re.search(r"\b" + re.escape(v) + r"\b", n):
                # uzun bir yazının içinde geçiyorsa (ör. 'Hide items in my library') zayıf eşleşme
                best = max(best, 0.88 - (len(n) - len(v)) / 40)
            elif abs(len(n) - len(v)) <= 1 and len(v) >= 4:       # yazım/okuma hatası ('Lbrary' ~ 'library'); 'kütüphanede' değil
                best = max(best, difflib.SequenceMatcher(None, n, v).ratio() * 0.9)
        return best

    BUY_RE = re.compile(r"(\$\s?\d|\d\s?(\$|₺|tl|usd|eur|€)\b|add to cart|sepete ekle|satın al|\bbuy\b|purchase|"
                        r"ödeme|checkout|abone ol|subscribe|bağış|donate)", re.IGNORECASE)

    def _prefix_hits(self, ui, variants):
        """Adı söylenen kelimeyle BAŞLAYAN tıklanabilir öğeler (en az 3 harf; 'naz' -> 'nazaskim!!').
        Aynı ad bir kez sayılır. Döner: öğe numaraları."""
        keys = {k for k in (feat.fold(v) for v in variants) if len(k) >= 3}
        hits, seen = [], set()
        for i, it in enumerate(ui.items, 1):
            if it["kind"] not in self.CLICKABLE or not it["name"] or len(it["name"]) > 40:
                continue
            f = feat.fold(it["name"])
            if f not in seen and any(f.startswith(k) and f != k for k in keys):
                seen.add(f)
                hits.append(i)
        return hits

    def _best(self, ui, variants, kinds=None, skip=()):
        wants_buy = bool(self.BUY_RE.search(self.goal))
        scored = [(self._score(it["name"], variants), -len(it["name"]), i) for i, it in enumerate(ui.items, 1)
                  if (kinds is None or it["kind"] in kinds) and i not in skip
                  and (wants_buy or not self.BUY_RE.search(it["name"]))]    # fiyatlı/satın alma öğelerine dokunma
        scored = [s for s in scored if s[0] >= 0.8]
        return max(scored)[2] if scored else None

    def _find_box(self, ui, regex, prefer_edit=True):
        """Adı regex'e uyan yazı alanı (yoksa düğme): arama kutusu, mesaj kutusu..."""
        cands = []
        for i, it in enumerate(ui.items, 1):
            if self.ADDRESS_RE.search(it["name"]):
                continue
            is_edit = it["ct"] in (50004, 50003)
            if regex.search(it["name"]) and (is_edit or not prefer_edit or it["kind"] == "düğme"):
                cands.append((is_edit, it["y"], i))
        if not cands:
            return None
        cands.sort(key=lambda c: (not c[0], c[1]))           # önce yazı alanları, sonra yukarıdakiler
        return cands[0][2]

    def _wait_read(self, ui, hwnd, wait=1.3):
        scr.settle(hwnd, wait)
        hwnd = self._target() or hwnd
        self._read(ui, hwnd)
        return hwnd

    def _type_box(self, ui, hwnd, n, text, enter=True):
        it = ui.items[n - 1]
        if it["ct"] in (50004, 50003) or it["el"] is None:
            self._type(ui, n, text, hwnd)
        else:                                  # arama 'düğmesi': tıkla, açılan kutuya yaz
            self._click(ui, n, hwnd)
            time.sleep(0.8)
            self._keys(hwnd, text=text)
        if enter:
            time.sleep(0.6)
            self._keys(hwnd, combo="enter")
        return it["name"]

    def _exec(self, ui, hwnd, kind, arg):
        """Planın bir adımını öğe adlarına bakarak yap. Döndürür: yapılanı anlatan metin ya da None (olmadı)."""
        self._read(ui, hwnd)
        if kind in ("GIT", "TIKLA"):
            # erişilebilirliğin göstermediği yerler: ekrandan, olmazsa büyüterek oku; en iyi eşleşmeyi seç
            var = self._variants(arg)
            n = self._best(ui, var, self.CLICKABLE)
            best = (self._score(ui.items[n - 1]["name"], var) if n else 0, False)
            if best[0] < 0.9:
                # Türkçe söylendi, uygulama İngilizce olabilir: 'arkadaş listesi' -> Friends / Friends List
                extra = [v for v in (feat.norm(x) for x in ui_words(arg)) if v not in var]
                if extra:
                    var = var + extra
                    n = self._best(ui, var, self.CLICKABLE)
                    best = (self._score(ui.items[n - 1]["name"], var) if n else 0, False)
            mode = False
            for mode in (True, "tiles"):
                if best[0] >= 0.9:
                    break
                self._read(ui, hwnd, add_ocr=mode)
                m = self._best(ui, var, self.CLICKABLE)
                s = self._score(ui.items[m - 1]["name"], var) if m else 0
                if s > best[0]:
                    best = (s, mode)
            if best[0] and best[1] != mode:
                self._read(ui, hwnd, add_ocr=best[1])
            n = self._best(ui, var, self.CLICKABLE) if best[0] else None
            if n:
                name = self._click(ui, n, hwnd)
                if best[0] < 0.9:          # ekrandan yanlış okunmuş ad ('Lbrary'): kullanıcının dediğini göster
                    name = f"{arg} ({name})"
                return f"'{name}' öğesine tıkladım"
            # söylenen ad bir adın sadece başı ('naz' -> 'nazaskim!!'): ekranda öyle başlayan TEK öğe varsa o;
            # birden çok varsa kişiye giderken tahmin etme, kullanıcıya hangisi olduğu sorulsun
            # Mesaj gidecek kişide tek eşleşme bile olsa ilk sefer sorulur ('ali' derken 'Alican'a gitmesin);
            # kullanıcı onaylayınca takma ad olarak kaydedilir, sonraki seferlerde sorulmaz.
            is_person = kind == "GIT" and self.person and feat.norm(self.person) == feat.norm(arg)
            # takma ad eskimiş olabilir ('naz' -> 'meow' diye kaydedilmişti, kişi adını 'Naz' yaptı):
            # kullanıcının söylediği ad ekranda birebir görünüyorsa o kişidir
            alts = self.person_alts.get(feat.fold(arg), []) if is_person else []
            for alt in alts:
                av = self._variants(alt)
                m = self._best(ui, av, self.CLICKABLE)
                if m and self._score(ui.items[m - 1]["name"], av) >= 0.9:
                    name = self._click(ui, m, hwnd)
                    self.renamed = (arg, alt)
                    self.person = alt            # sohbetin açıldığı bu adla doğrulansın
                    return f"'{arg}' görünmüyor; söylediğin ad '{name}' listede var, ona tıkladım"
            pre = self._prefix_hits(ui, var + [v for a in alts for v in self._variants(a)]) if kind == "GIT" else []
            if pre and is_person:
                self.person_choices = [ui.items[i - 1]["name"] for i in pre][:6]
                return None
            if len(pre) == 1:
                name = self._click(ui, pre[0], hwnd)
                return f"'{arg}' ile başlayan tek öğe '{name}', ona tıkladım"
            # erişilebilirlik ve OCR bulamadı: ekran görüntüsüne bakarak bul (simgeler, çizilmiş sekmeler...)
            did = self._vision_click(hwnd, arg, person=is_person)
            if did:
                return did
            if kind == "TIKLA" or any(v in self.SYN for v in var):
                return None          # 'kütüphane', 'ayarlar' gibi bir bölüm: aramaya yazmak yanlış olur
            # birçok uygulamada Ctrl+K hızlı geçiş kutusu açar: yeni bir yazı alanı belirirse oraya yaz
            before = {(it["name"], it.get("rect")) for it in ui.items if it["ct"] in (50004, 50003)}
            self._keys(hwnd, combo="ctrl+k")
            hwnd = self._wait_read(ui, hwnd, 0.9)
            new = [it for it in ui.items if it["ct"] in (50004, 50003) and (it["name"], it.get("rect")) not in before
                   and not self.ADDRESS_RE.search(it["name"])]
            if new:
                self._keys(hwnd, text=arg)
                hwnd = self._wait_read(ui, hwnd, 1.4)
                # çıkan sonuçlardan adı gerçekten uyanı seç; körü körüne Enter'a basıp yanlış yeri açma
                typed = {it["name"] for it in ui.items if it["ct"] in (50004, 50003)}
                n = self._best(ui, var, self.CLICKABLE, skip={i for i, it in enumerate(ui.items, 1)
                                                              if it["name"] in typed})
                if n and self._score(ui.items[n - 1]["name"], var) >= 0.9:
                    name = self._click(ui, n, hwnd)
                    return f"hızlı geçişte (Ctrl+K) '{arg}' yazıp '{name}' öğesini açtım"
            self._keys(hwnd, combo="esc")     # hızlı geçiş yok ya da uyan sonuç yok: kapat, arama kutusunu dene
            hwnd = self._wait_read(ui, hwnd, 0.5)
            # görünmüyorsa uygulamanın kendi arama kutusuyla bul
            box = self._find_box(ui, self.SEARCH_RE, prefer_edit=False)
            if not box:
                return None
            box_name = ui.items[box - 1]["name"]
            self._type_box(ui, hwnd, box, arg, enter=False)
            hwnd = self._wait_read(ui, hwnd, 1.5)
            n = self._best(ui, self._variants(arg), self.CLICKABLE,
                           skip={i for i, it in enumerate(ui.items, 1) if it["name"] == box_name})
            if n:
                name = self._click(ui, n, hwnd)
                return f"'{arg}' diye arayıp '{name}' öğesine tıkladım"
            # sonuçlarda adı uyan bir şey yok: yazdığımı kutuda bırakma (sonraki denemede ekranda o yazı
            # kişi sanılıp tıklanıyordu), tahminle açma, dürüstçe söyle
            try:
                self._keys(hwnd, combo="ctrl+a")
                self._keys(hwnd, combo="backspace")
                self._keys(hwnd, combo="esc")
            except Exception:
                pass
            return None
        if kind == "ARA":
            box = self._find_box(ui, self.SEARCH_RE, prefer_edit=False)
            if not box:
                return None
            name = self._type_box(ui, hwnd, box, arg)
            return f"'{name}' kutusunda '{arg}' arattım"
        # kayıtlı adımları tekrar oynatırken gelen türler (model döngülerinin yaptığı adımlar)
        if kind == "KUTU":                       # adıyla bilinen yazı alanına odaklan
            n = self._best(ui, self._variants(arg))
            if not n or self._score(ui.items[n - 1]["name"], self._variants(arg)) < 0.9 \
                    or ui.items[n - 1]["ct"] not in (50004, 50003):
                return None
            it = ui.items[n - 1]
            if it["el"] is None:
                uia.focus(hwnd)
                uia.mouse_click(it["x"], it["y"], hwnd)
            else:
                ui.focus_item(n, hwnd)
            return f"'{it['name']}' alanına geçtim"
        if kind == "TUS":
            self._keys(hwnd, combo=arg or "enter")
            return f"{arg or 'enter'} tuşuna bastım"
        if kind == "KAYDIR":
            r = scr.window_rect(hwnd)
            if r:
                with scr.Physical():
                    user32.SetCursorPos((r[0] + r[2]) // 2, (r[1] + r[3]) // 2)
            scr.scroll(5 if arg == "yukarı" else -5)
            return f"{arg} kaydırdım"
        if kind == "BEKLE":
            time.sleep(2.0)
            return "bekledim"
        if kind == "MESAJ":
            box = self._msg_box(ui)
            if not box and self.person:
                # sohbet çoğu uygulamada ayrı bir pencerede açılır ya da kişiye tıklamak sadece seçer:
                # 1) aynı uygulamanın öbür pencereleri, 2) seçili kişide Enter, 3) ekran görüntüsünden mesaj kutusu
                hwnd, box = self._chat_window(ui, hwnd)
                if not box:
                    self._keys(hwnd, combo="enter")
                    hwnd = self._wait_read(ui, hwnd, 1.5)
                    box = self._msg_box(ui)
                    if not box:
                        hwnd, box = self._chat_window(ui, hwnd)
                if not box:
                    if not self._is_chat_with(ui, hwnd):
                        return None
                    if not self._vision_click(hwnd, "mesaj yazma kutusu (message input box)"):
                        return None
                    self._keys(hwnd, text=arg, combo="enter")
                    self.sent_to = self.person
                    return f"mesaj kutusunu ekranda görüp '{arg}' yazıp gönderdim"
            if not box:
                if self.person:
                    return None
                # kime gideceği belli olmayan bir yazı ve yazı kutusu yok ("hesap makinesinde 12+7 yaz"):
                # uygulamanın kendisine klavyeden yaz
                return self._type_to_app(ui, hwnd, arg)
            if self.person and not self._is_chat_with(ui, hwnd):
                return None
            name = self._type_box(ui, hwnd, box, arg)
            self.sent_to = self.person
            return f"'{name}' kutusuna '{arg}' yazıp gönderdim"
        if kind == "YAZ":
            if not any(it["ct"] in (50004, 50003) for it in ui.items):
                return self._type_to_app(ui, hwnd, arg)       # yazı kutusu olmayan uygulama
            self._keys(hwnd, text=arg)
            return f"'{arg}' yazdım"
        return None

    def _msg_box(self, ui):
        box = self._find_box(ui, self.MSG_RE)
        if not box:
            edits = [(it["y"], i) for i, it in enumerate(ui.items, 1) if it["ct"] == 50004
                     and not self.ADDRESS_RE.search(it["name"]) and not self.SEARCH_RE.search(it["name"])]
            box = max(edits)[1] if edits else None          # sohbet uygulamalarında mesaj kutusu en altta
        return box

    def _is_chat_with(self, ui, hwnd):
        """Yanlış kişiye gitmesin: açık sohbetin (pencerenin ya da öğelerin adında) o kişi olmalı."""
        fold = lambda s: feat.norm(s).replace("ı", "i")      # 'ADNEIN' ~ 'adnein'
        # Kişinin adı sohbetin KENDİSİNİ gösteren yerlerde aranır: pencere başlığı, yazı kutularının adı
        # ('X'e mesaj gönder') ve pencerenin üst kısmındaki başlık yazıları. Listelerdeki öğeler (kişi listesi)
        # ve mesajların içi sayılmaz: başkasıyla sohbette biri o adı yazmış olsa da geçmesin.
        rect = scr.window_rect(hwnd)
        top = (rect[1] + (rect[3] - rect[1]) * 0.22) if rect else None
        parts = [scr.window_info(hwnd)[0]]
        for it in ui.items:
            if it["ct"] in (50004, 50003):
                parts.append(it["name"])
            elif top is not None and it.get("y", 1e9) <= top and it["kind"] not in self.LIST_KINDS \
                    and len(it["name"]) <= 60:
                parts.append(it["name"])
        p = fold(self.person)
        if any(re.search(r"(?<!\w)" + re.escape(p) + r"(?!\w)", fold(x)) for x in parts if x):
            return True
        self.missing_person = self.missing_person or self.person
        self.blocked = (f"'{self.person}' ile sohbet açılmadı (açık olan: '{scr.window_info(hwnd)[0]}'), "
                        f"o yüzden mesajı GÖNDERMEDİM")
        return False

    # kişi listesi gibi yerlerdeki öğe türleri: sohbetin kimle olduğunu göstermez
    LIST_KINDS = ("liste öğesi", "bağlantı", "ağaç öğesi", "menü öğesi", "sekme")

    def _chat_window(self, ui, hwnd):
        """Aynı uygulamanın başka bir penceresinde (ayrı sohbet penceresi) mesaj kutusu var mı: (hwnd, kutu)."""
        fold = lambda s: feat.norm(s).replace("ı", "i")
        wins = [(h, t) for h, t, e in scr.app_windows(self.skip_pid) if h != hwnd and
                (scr.window_pid(h) == self.pid or (self.prepared and self._matches(self.prepared, h, t, e)))]
        wins.sort(key=lambda w: fold(self.person or "") not in fold(w[1]))     # adında kişi geçen önce
        for h, _ in wins:
            try:
                uia.focus(h)
                self._read(ui, h)
            except Exception:
                continue
            box = self._msg_box(ui)
            if box:
                self.hwnd = h
                return h, box
        self._read(ui, hwnd)
        return hwnd, None

    def _type_to_app(self, ui, hwnd, arg):
        """Yazı kutusu olmayan bir uygulamaya klavyeden yaz. Yazılan bir hesap işlemiyse ('12+7') yazıp bırakmak
        anlamsız: Enter'a basıp hesaplat ve sonucun pencerede gerçekten çıktığını oku."""
        m = math_expr(arg)
        if not m:
            ct, before = act.focused_info()
            if ct not in (50030, 50004):
                # odak belgede değil (pencere yeni öne geldi): pencerede bir belge alanı varsa önce ona geç ve
                # içini oku, yoksa yazı nereye gideceği bilinmeden kullanıcının belgesine girebilir
                doc = next((i for i, it in enumerate(ui.items, 1) if it["ct"] == 50030 and it["el"] is not None),
                           None)
                if doc:
                    ui.focus_item(doc, hwnd)
                    time.sleep(0.3)
                    ct, before = act.focused_info()
            new_doc = ""
            # açık belgede zaten yazı var (kullanıcının dosyası olabilir): içine/imlecin yerine yazmak yerine
            # yeni bir belge aç. Uygulamayı Skye açsa da istek ajana "içine X yaz" diye gelir, o yüzden
            # istekte "aç" geçmesine bakılmaz.
            if not self.person and ct in (50030, 50004) and (before or "").strip():
                self._keys(hwnd, combo="ctrl+n")               # çoğu belge uygulamasında 'yeni belge'
                for _ in range(10):
                    time.sleep(0.4)
                    hwnd = self._target() or hwnd              # yeni belge yeni bir pencere de olabilir
                    ct2, before = act.focused_info()
                    if ct2 in (50030, 50004) and not (before or "").strip():
                        break
                else:
                    raise RuntimeError("açık belgede yazı var ve yeni boş belge açamadım; o belgeye eklememek "
                                       "için hiçbir şey yazmadım")
                new_doc = "yeni bir belge açıp "
            self._keys(hwnd, text=arg)
            if ct in (50030, 50004):
                self._verify_typed(hwnd, arg, before)
            return f"{new_doc}'{arg}' yazdım"
        typed, val = m
        self._keys(hwnd, text=typed, combo="enter")
        if val is None:
            return f"'{typed}' yazıp Enter'a bastım"
        scr.settle(hwnd, 1.0)
        # sonuç çoğu zaman tıklanabilir bir öğe değil, düz yazı ('Ekran değeri 19'): pencerenin bütün yazıları
        try:
            shown = scr.window_text(hwnd) or ""
        except Exception:
            shown = ""
        if any(shows_number(line, val) for line in shown.splitlines()
               if not re.search(r"=|\d\s*[+\-*/×÷]\s*\d", line)):       # '12 + 7 =' gibi ifade satırı sonuç sayılmaz
            return f"'{typed}' yazıp hesaplattım, sonuç: {num_text(val)}"
        return f"'{typed}' yazıp Enter'a bastım (sonuç {num_text(val)} olmalı ama pencerede göremedim)"

    # ------------------------------------------------------------- döngü ---
    def _llm_loop(self, ui, goal, history, max_steps):
        """Plan adımı öğe adlarıyla yapılamadıysa: model her adımda listeye bakıp ne yapacağını seçer."""
        repeats, last = 0, None
        checked = False
        for step in range(max_steps):
            if self.stop:
                return False, "Durdurdum."
            hwnd = self._target()
            if not hwnd:
                return False, "İşin yapılacağı pencere kapandı."
            title, exe = scr.window_info(hwnd)
            self._read(ui, hwnd)
            listing = "\n".join(f"{i}. {it['kind']}: {it['name']}" for i, it in enumerate(ui.items, 1))
            reply = llm.ajan_adimi(goal, self.note, title, exe, listing, history[-10:])
            if reply is None:
                return False, "Dil modeline ulaşamadım (Ollama çalışıyor mu?)."
            m = STEP.search(reply)
            if not m:
                history.append(f"(anlaşılmayan cevap: {reply[:60]!r}; sadece verilen biçimlerden birini yaz)")
                repeats += 1
                if repeats >= 3:
                    return False, "Ne yapacağıma karar veremedim."
                continue
            kind, arg = m.group(1).upper().replace("İ", "I"), m.group(2).strip()
            if kind == "BITTI":
                if not step:
                    return False, "Bu adımı yapamadım."
                if not self._verified(hwnd, history, checked):
                    checked = True
                    continue
                return True, arg
            if kind == "YAPAMAM":
                return False, arg or "Bunu yapamadım."
            problem = self._check(kind, arg, last, ui)
            if problem:
                history.append(f"{kind} {arg} -> YAPILMADI: {problem}")
                repeats += 1
                if repeats >= 4:
                    return False, "Ne yapacağıma karar veremedim."
                continue
            repeats = repeats + 1 if (kind, arg) == last else 0
            last = (kind, arg)
            if repeats >= 2:
                return False, "Aynı adımı tekrar tekrar deniyorum, ilerleyemedim."
            try:
                line, shown = self._do(ui, hwnd, kind, arg)
            except Exception as e:
                line, shown = f"{kind} {arg} -> olmadı: {e}", None
            history.append(f"{step + 1}) {line}")
            if shown:
                self.done_steps.append(shown)
                self.on_step(shown)
            scr.settle(hwnd, 1.3)
        return False, "Adım sınırına geldim."

    def _run_plan(self, ui, plan, history, replay=False):
        """Planın adımlarını modelsiz, öğe adlarına bakarak yap.
        Döner: (başardı mı, sonuç metni, başarısız olan adımın sırası ya da None)."""
        for idx, (kind, arg) in enumerate(plan):
            if self.stop:
                return False, "Durdurdum.", None
            hwnd = self._target()
            if not hwnd:
                return False, "İşin yapılacağı pencere kapandı.", None
            self.blocked = None
            if kind == "GIT" and idx + 1 < len(plan) and plan[idx + 1][0] == "MESAJ" \
                    and feat.norm(arg) not in self.SYN:
                self.person = arg          # mesaj ancak bu kişiyle sohbet açıksa gönderilecek
            try:
                did = self._exec(ui, hwnd, kind, arg)
            except Exception as e:
                did = None
                history.append(f"{kind} {arg} -> olmadı: {e}")
                if kind in ("MESAJ", "YAZ"):
                    # yazma sırasında çıkan hata ('yazı doğru yazılamadı', 'yeni belge açamadım'): asıl sebebi
                    # söyle, 'kutu bulamadım' deme; yazı kısmen girmiş olabilir, bu adım tekrar denenmez
                    self.write_error = True
                    return False, f"Yazarken sorun çıktı: {e}.", idx
            if did:
                self.done_steps.append(did)
                self.trace.append((kind, arg))
                self.on_step(did)
                history.append(f"{kind} {arg} -> {did}")
                scr.settle(self._target() or hwnd, 1.5 if kind in ("GIT", "TIKLA", "ARA") else 0.8)
                continue
            if kind == "GIT" and not replay and idx + 1 < len(plan) and plan[idx + 1][0] == "GIT":
                history.append(f"GIT {arg} -> bulunamadı, sonraki adıma geçildi")
                continue         # 'dm'ye gir' bulunamasa da kişiye doğrudan gidilebilir
            if kind == "GIT" and self.person and feat.norm(self.person) == feat.norm(arg):
                self.missing_person = arg      # Skye kullanıcıya bu kişinin şimdiki adını sorsun
                if self.person_choices:
                    return False, (f"'{arg}' diye tam o adda birini bulamadım; benzer adlar: "
                                   + ", ".join(f"'{c}'" for c in self.person_choices)
                                   + ". Hangisi olduğunu bilmeden mesajı GÖNDERMEDİM."), idx
            if self.blocked:
                return False, self.blocked + ".", idx
            # tahminle rastgele yerlere tıklamak yerine dürüstçe söyle
            what = {"GIT": f"'{arg}' diye bir bölüm/kişi", "TIKLA": f"'{arg}' diye bir düğme",
                    "ARA": "bir arama kutusu", "MESAJ": "bir mesaj kutusu"}.get(kind, f"'{arg}'")
            title = scr.window_info(hwnd)[0]
            return (False, f"'{title}' penceresinde {what} bulamadım"
                    + (" (bu uygulama düğmelerini Windows'a göstermiyor olabilir)" if len(ui.items) < 40 else "")
                    + ".", idx)
        return True, "; ".join(self.done_steps[-len(plan) - 1:]) + ".", None

    def _replay(self, ui, history):
        """Bu iş bu uygulamada daha önce yapıldıysa kaydedilen adımları modele sormadan, yeni adlarla tekrar yap.
        Döner: sonuç (başardı, metin) ya da None (kayıt yok / ekran farklı çıktı: normal yoldan devam edilsin)."""
        app = self._app_name()
        try:
            plan = howto.tekrar_plani(app, self.goal)
        except Exception:
            plan = None
        if not plan:
            return None
        # kalıbın yer tutucusu baştaki bağlaç/dolguları da alabilir ('aç <ve içine metin> yaz'): yazılacak metni temizle
        plan = [(k, _msg_text(re.sub(r"^(?:(?:ve|sonra|ardından)\s+)+", "", v, flags=re.I))
                 if k in ("MESAJ", "YAZ") and isinstance(v, str) else v) for k, v in plan]
        if any(k in ("MESAJ", "YAZ") and not v for k, v in plan):
            return None
        self.on_step("bunu daha önce yapmıştım, aynı adımları tekrarlıyorum")
        self.used_howto = True
        ok, text, failed = self._run_plan(ui, plan, history, replay=True)
        if ok:
            return True, text
        if self.stop or failed is None or any(k in ("MESAJ", "YAZ") for k, _ in plan[:failed]) \
                or getattr(self, "write_error", False):
            # bir şey yazıldıysa (yazarken hata çıkan adım dahil) baştan denemek yazıyı ikinci kez girebilir
            return False, text       # bir şey yazılmışsa baştan denemek iki kez gönderebilir: dürüstçe söyle
        self.on_step("ekran bu sefer farklı, kendim bakarak devam ediyorum")
        history.append(f"(kayıtlı adımlar {failed + 1}. adımda tutmadı: {plan[failed][0]} {plan[failed][1]})")
        self.trace = []              # yarım kalan tekrar kaydedilmesin: normal yol baştan kaydeder
        return None

    def _run(self):
        try:
            ui = uia.Ui()
        except Exception as e:
            self.on_done(False, f"Uygulamaların içini okuyamıyorum ({e}).", [])
            return
        result = (False, "Bir sorun çıktı.")
        try:
            history = []
            try:
                prep = self._prepare()
            except Exception as e:
                prep = None
                history.append(f"(uygulama açılamadı: {e})")
            if prep:
                history.append(f"0) {prep} (bunu tekrar açma)")
            if not self.hwnd:
                result = (False, "İşi yapacağım bir uygulama penceresi bulamadım.")
                return
            replayed = self._replay(ui, history)     # daha önce yapılmış iş: kayıtlı adımlar, modelsiz
            if replayed:
                result = replayed
                return
            plan = rule_plan(self.goal)
            if not plan:
                self._howto_hint()         # bu uygulamada bu iş nasıl yapılır: hafızadan ya da internetten
            if not plan and llm.konum_bulur_mu():
                # kurallarla bölünemeyen iş ('sekmeler arasında dolaş'): model ekrana bakarak adım adım yapar
                result = self._vision_loop(self.goal, history, MAX_STEPS)
                return
            plan = plan or llm.ajan_plani(self.goal, self.note)
            if not plan:                     # bölemedi: tamamen adım adım modele bırak
                result = self._llm_loop(ui, self.goal, history, MAX_STEPS)
                return
            if getattr(self, "prepared", None):     # "GIT youtube": uygulama zaten açıldı, o adımı atla
                plan = [(k, a) for k, a in plan if not (k == "GIT" and feat.app_in_text(a) == self.prepared)]
            if getattr(self, "rules", None) and plan:   # kullanıcının öğrettiği kurallar (her uygulama için)
                plan, added = apply_rules(plan, self.rules)
                if added:
                    history.append("Kullanıcının kuralına göre eklenen adımlar: " + ", ".join(f"GIT {a}" for a in added))
                    self.on_step("kuralın gereği önce: " + ", ".join(added))
            ok, text, _ = self._run_plan(ui, plan, history)
            if not ok:
                result = (False, text)
                return
            summary = "; ".join(self.done_steps[-len(plan) - 1:]) + "."
            # adımlardan biri ekran görüntüsünden tahminle yapıldıysa (öğe adı okunamadı): gerçekten olmuş mu bak
            if any("ekranda görüp" in d for d in self.done_steps):
                hwnd = self._target()
                shot = self._shot(hwnd) if hwnd else None
                if shot and llm.is_bitti_mi(shot[0], self.goal) is False:
                    result = (False, f"Ekranda bulduğum yere tıkladım ama iş olmuş görünmüyor ({summary}) "
                                     f"Tıkladığım yer yanlış olabilir.")
                    return
            result = (True, summary)
        except Exception as e:
            result = (False, f"Bir sorun çıktı: {e}")
        finally:
            ui.close()
            try:
                self._remember(result[0])
            except Exception:
                pass
            self.on_done(result[0], result[1], list(self.done_steps))

    # ------------------------------------------------- öğrenme (genel) ---
    def _app_name(self):
        if self.prepared:
            return self.prepared[1]
        if self.hwnd:
            title, exe = scr.window_info(self.hwnd)
            return exe or title
        return None

    def _howto_hint(self):
        """Bu uygulamada bu işin yolu: önce hafıza, yoksa internet. Bulunan yol modele ipucu olarak verilir."""
        app = self._app_name()
        if not app:
            return
        try:
            kayit = howto.bul(app, self.goal)
            if not kayit:
                self.on_step(f"{app}'da bunun nasıl yapıldığını bilmiyorum, internetten araştırıyorum")
                if howto.arastir(app, self.goal, llm, web):
                    kayit = howto.bul(app, self.goal)
                    if kayit:
                        self.on_step(f"öğrendim ve hafızama ekledim: {kayit['steps'].splitlines()[0][:90]}…")
                else:
                    self.on_step("internette işe yarar bir anlatım bulamadım, ekrana bakarak deneyeceğim")
            else:
                self.on_step("bunu nasıl yapacağımı hafızamdan hatırladım"
                             if kayit.get("source") == "yaptım" else "bunun yolunu daha önce internetten öğrenmiştim")
        except Exception:
            kayit = None
        hint = howto.not_metni(kayit)
        if hint:
            self.note = (self.note + "\n" if self.note else "") + hint
            self.used_howto = True

    def _remember(self, ok):
        """İş bitti: kullanılan yolun işe yarayıp yaramadığını say; başardıysa gerçekten yapılan adımları kaydet."""
        app = self._app_name()
        if not app:
            return
        if getattr(self, "used_howto", False):
            howto.sonuc(app, self.goal, ok)
        done = [d for d in self.done_steps if not re.search(r"(açıldı|açılıyor|öne getir)", d)]
        if ok and done:
            plan = self.trace if self.trace_ok else None
            howto.kaydet(app, self.goal, "\n".join(f"{i}. {d}" for i, d in enumerate(done, 1)), "yaptım", plan)

    def _verified(self, hwnd, history, checked):
        """Model 'bitti' dediğinde ekrana bakıp gerçekten bitmiş mi diye sor. Bir kez 'hayır' derse devam ettir."""
        if checked or not hwnd:
            return True
        shot = self._shot(hwnd)
        if not shot:
            return True
        if llm.is_bitti_mi(shot[0], self.goal) is False:
            history.append("(check: the screen does NOT look like the task is completed yet; continue the task, "
                           "or output fail with the reason)")
            return False
        return True


# ============================================================================
# Kayıtlı hesapla giriş ("lol'e ikinci hesapla gir")
# ============================================================================
class LoginAgent(Agent):
    """Uygulamayı aç; başka bir hesap açıksa çıkış yap; kayıtlı kullanıcı adı ve şifreyle giriş yap.
    Hiçbir uygulamaya özel değil: Windows'un 'şifre alanı' dediği kutuyu ve 'çıkış yap' gibi genel düğme adlarını
    arar. Şifre yalnızca o kutuya yazılır; adımlara, geçmişe, modele ya da kayıtlara hiç girmez.
    Doğrulama kodu / 'robot değilim' gibi bir şey çıkarsa durur ve kullanıcıya bırakır."""

    SIGNOUT_RE = re.compile(r"^(çıkış yap|çıkış|oturumu kapat|oturumdan çık|hesaptan çık|sign out|log ?out|"
                            r"sign off|switch account|hesap değiştir|hesabı değiştir)\b", re.IGNORECASE)
    CONFIRM_RE = re.compile(r"^(çıkış yap|oturumu kapat|sign out|log ?out|evet|yes|onayla|confirm|tamam|ok)$",
                            re.IGNORECASE)
    # giriş ekranında "kendi" düğmesi: başka bir hesapla giriş seçeneği (kayıtlı hesap listesi gösteren ekranlar)
    OTHER_RE = re.compile(r"(başka (bir )?hesap|farklı (bir )?hesap|another account|other account|use another|"
                          r"add account|hesap ekle)", re.IGNORECASE)
    # "protected by hCaptcha" gibi alt yazılar doğrulama isteği değil: sadece gerçekten çözülmesi istenen
    STOP_RE = re.compile(r"((solve|complete|çöz|doğrula|verify)\w*\s+(the\s+|bu\s+)?\w*captcha|"
                         r"captcha\w*\s+(çöz|doğrula|gerek|required)|robot değil|i'?m not a robot|ben robot|doğrulama kodu|verification code|"
                         r"güvenlik kodu|security code|iki adımlı|two-?factor|2fa|authenticator|e-?posta(na|nıza) "
                         r"(gönder|kod)|we sent|kodu gir|enter the code)", re.IGNORECASE)
    FAIL_RE = re.compile(r"(hatalı|yanlış|geçersiz|incorrect|invalid|wrong|doesn't match|eşleşmiyor|"
                         r"çok fazla deneme|too many)", re.IGNORECASE)

    def __init__(self, app, account, skip_pid, on_step, on_done, exclude_rects=()):
        super().__init__(app, None, skip_pid, on_step, on_done, exclude_rects)
        self.app, self.account = app, account       # account: {'id', 'label', 'app', 'user'} (şifresiz)

    def _say(self, text):
        self.done_steps.append(text)
        self.on_step(text)

    def _open_app(self):
        """Uygulamayı bul/aç ve işi onun penceresine kilitle. Bulunamazsa hiçbir pencereye kilitlenme."""
        fake = ("app", self.app, self.app)
        for h, title, exe in scr.app_windows(self.skip_pid):     # zaten açıksa onu kullan
            if self._matches(fake, h, title, exe):
                uia.focus(h)
                self._lock(h)
                self.prepared = fake          # pencere yenilenirse (çıkışta yeni pencere) yeniden bulunabilsin
                self._say(f"{self.app} zaten açıktı, öne getirdim")
                return
        found = feat.app_in_text(self.app) or feat.find_target(self.app, "app")   # site değil, kurulu uygulama
        if found:
            prep = self._prepare(found)
            if prep and "zaten" in prep:          # "açıldı" adımını _prepare kendisi ekliyor
                self._say(prep)

    def _fields(self, ui, hwnd):
        """(kullanıcı adı kutusunun numarası ya da None, şifre kutusunun numarası ya da None)."""
        self._read(ui, hwnd)
        pws = [i for i, it in enumerate(ui.items, 1) if it.get("pw")]
        if not pws:
            return None, None
        p = pws[0]
        px, py = ui.items[p - 1]["x"], ui.items[p - 1]["y"]
        # kullanıcı adı: şifre kutusunun üstündeki (ya da aynı satırda solundaki) en yakın yazı kutusu
        users = [(py - it["y"] if it["y"] < py - 5 else abs(px - it["x"]) + 10_000, i)
                 for i, it in enumerate(ui.items, 1) if it["ct"] == 50004 and not it.get("pw")
                 and (it["y"] < py - 5 or (abs(it["y"] - py) <= 5 and it["x"] < px))]
        return (min(users)[1] if users else None), p

    def _text(self, hwnd):
        try:
            return scr.window_text(hwnd) or ""
        except Exception:
            return ""

    def _click_named(self, ui, hwnd, regex, kinds=None):
        for i, it in enumerate(ui.items, 1):
            if regex.search(it["name"]) and (kinds is None or it["kind"] in kinds):
                self._click(ui, i, hwnd)
                return it["name"]
        return None

    # çıkış düğmesini barındırabilecek menüler (sırayla denenir); profil önce, ayarlar sonra
    ACCOUNT_RE = re.compile(r"(profil|profile|account|hesab|hesap|avatar|kullanıcı menü|user menu|my account|"
                            r"settings|ayarlar|more options|diğer seçenekler|menü|menu)", re.IGNORECASE)
    MENU_LOOKS = ("the current user's own profile picture / avatar button (a round picture or person silhouette, "
                  "usually in a top corner). Not an arrow, collapse/expand button or window control",
                  "Settings (gear icon) or a '...' / three-dots / hamburger menu button")

    def _signout_visible(self, ui, hwnd):
        """Ekranda (öğe listesi + yazı tanıma) bir çıkış düğmesi varsa tıkla; tıkladıysa adını döndür."""
        self._read(ui, hwnd, add_ocr=True)
        return self._click_named(ui, hwnd, self.SIGNOUT_RE, self.CLICKABLE)

    def _sign_out(self, ui, hwnd):
        """Açık hesaptan çıkış düğmesine bas. Düğme bir menünün içindeyse menü adaylarını sırayla açıp içine bakar;
        menüde çıkış yoksa Esc ile kapatıp sonrakine geçer. Sadece adı 'çıkış' olan bir şeye basıldıysa True."""
        name = self._signout_visible(ui, hwnd)
        tried_pts = []
        if not name:
            # 1) adı hesap/profil/ayarlar olan düğmeler (pencere düğmeleri hariç)
            cands = [it["name"] for it in ui.items
                     if it["kind"] in self.CLICKABLE and self.ACCOUNT_RE.search(it["name"] or "")
                     and not re.search(r"(minimize|maximize|close|küçült|büyüt|kapat)", it["name"], re.I)][:2]
            for cname in cands:
                if self.stop:
                    return False
                self._read(ui, hwnd)
                i = next((k for k, it in enumerate(ui.items, 1) if it["name"] == cname), None)
                if not i:
                    continue
                self._click(ui, i, hwnd)
                self._say(f"'{cname}' menüsüne baktım")
                scr.settle(hwnd, 1.5)
                name = self._signout_visible(ui, hwnd)
                if name:
                    break
                self._keys(hwnd, combo="esc")
                scr.settle(hwnd, 1.0)
        if not name and llm.konum_bulur_mu():
            # 2) ekran görüntüsünde profil simgesi, sonra ayarlar / '...' menüsü
            for look in self.MENU_LOOKS:
                if self.stop:
                    return False
                shot = self._shot(hwnd)
                if not shot:
                    break
                jpeg, size, rect = shot
                p = llm.ekranda_bul(jpeg, size, look, "The user wants to sign out; the sign-out button is usually "
                                                      "inside this menu.")
                if not p or any(abs(p[0] - q[0]) < 0.02 and abs(p[1] - q[1]) < 0.02 for q in tried_pts):
                    continue
                tried_pts.append(p)
                self._point_click(hwnd, rect, *p)
                self._say("hesap menüsü olabilecek yere tıkladım")
                scr.settle(hwnd, 1.5)
                # çıkış düğmesi yalnızca yazısı okunabiliyorsa tıklanır: görüntüden tahminle rastgele bir yere
                # (ör. 'Oyna') basılmasın
                name = self._signout_visible(ui, hwnd)
                if name:
                    break
                self._keys(hwnd, combo="esc")
                scr.settle(hwnd, 1.0)
        if not name:
            return False
        self._say(f"'{name}' düğmesine bastım")
        scr.settle(hwnd, 2.0)
        # "Çıkış yapılsın mı?" onayı
        self._read(ui, hwnd)
        if any(self.SIGNOUT_RE.search(it["name"]) or re.search(r"\?$", it["name"]) for it in ui.items):
            self._click_named(ui, hwnd, self.CONFIRM_RE, ("düğme",))
            scr.settle(hwnd, 2.0)
        return True

    def _run(self):
        try:
            ui = uia.Ui()
        except Exception as e:
            self.on_done(False, f"Uygulamaların içini okuyamıyorum ({e}).", [])
            return
        result = (False, "Bir sorun çıktı.")
        label = f"'{self.account['label']}' hesabı"
        try:
            self._open_app()
            hwnd = self.hwnd
            if not hwnd:
                result = (False, f"'{self.app}' uygulamasını bulamadım. Ayarlar > Hesaplarım'da uygulamanın adını "
                                 f"Başlat menüsündeki adıyla yaz (ör. 'Riot Client').")
                return
            user_n = pw_n = None
            signed_out = other_tried = False
            end = time.time() + 45                 # uygulama yavaş açılabilir; giriş ekranını bekle
            while time.time() < end:
                if self.stop:
                    result = (False, "Durdurdum.")
                    return
                hwnd = self._target() or hwnd
                if self.STOP_RE.search(self._text(hwnd)):
                    result = (False, "Uygulama doğrulama istiyor (kod ya da 'robot değilim'). Bu adımı sen yap, "
                                     "sonra istersen tekrar söyle.")
                    return
                user_n, pw_n = self._fields(ui, hwnd)
                if pw_n:
                    break
                # giriş ekranında kayıtlı hesap listesi: "başka hesap" seçeneği
                if not other_tried and self._click_named(ui, hwnd, self.OTHER_RE, self.CLICKABLE):
                    other_tried = True
                    self._say("başka bir hesapla giriş seçeneğini açtım")
                    scr.settle(hwnd, 2.0)
                    continue
                # giriş kutusu yok: muhtemelen başka bir hesap açık
                if not signed_out and time.time() > end - 38:
                    signed_out = True
                    if self._sign_out(ui, hwnd):
                        continue
                time.sleep(1.5)
            if not pw_n:
                result = (False, ("Giriş ekranını bulamadım" + (" (çıkış düğmesini de bulamadım)" if signed_out else "")
                                  + ". Uygulama giriş kutularını Windows'a göstermiyor olabilir; çıkış yapıp giriş "
                                    "ekranını açarsan tekrar deneyebilirim."))
                return
            # ---- kullanıcı adı ve şifre (şifre yalnızca burada, yalnızca şifre alanına) ----
            import skye_accounts
            if user_n:
                self._type(ui, user_n, self.account["user"], hwnd)
                self._say("kullanıcı adını yazdım")
            elif self.account["user"]:
                self._say("kullanıcı adı kutusu görünmüyor; uygulama hatırlıyor olabilir, sadece şifreyi yazıyorum")
            secret = skye_accounts.sifre(self.account["id"])
            try:
                self._read(ui, hwnd)                      # yazdıktan sonra kutular yer değiştirmiş olabilir
                pw_now = next((i for i, it in enumerate(ui.items, 1) if it.get("pw")), None)
                if not pw_now:
                    raise RuntimeError("şifre kutusu kayboldu")
                self._type(ui, pw_now, secret, hwnd)
            finally:
                secret = None
            self._say("şifreyi yazdım")
            self._keys(hwnd, combo="enter")
            # ---- sonuç: şifre kutusu kayboldu mu, hata/doğrulama var mı ----
            for _ in range(10):
                time.sleep(1.5)
                hwnd = self._target() or hwnd
                text = self._text(hwnd)
                if self.STOP_RE.search(text):
                    result = (False, f"{label} için uygulama doğrulama istiyor (kod ya da 'robot değilim'). "
                                     f"Bu adımı sen yap.")
                    return
                self._read(ui, hwnd)
                still = any(it.get("pw") for it in ui.items)
                bad = next((ln for ln in text.splitlines() if self.FAIL_RE.search(ln)), None)
                if still and bad:
                    result = (False, f"Giriş olmadı, uygulama şunu diyor: '{bad[:120]}'. Kayıtlı şifre eskimiş "
                                     f"olabilir; Ayarlar > Hesaplarım'dan silip yeniden ekleyebilirsin.")
                    return
                if not still:
                    result = (True, f"{label} ile giriş yapıldı ({self.account['user']}).")
                    return
            result = (False, "Bilgileri yazıp Enter'a bastım ama giriş ekranı hâlâ açık. Ekranda ne olduğuna bir bakar "
                             "mısın?")
        except Exception as e:
            result = (False, f"Bir sorun çıktı: {e}")
        finally:
            ui.close()
            self.on_done(result[0], result[1], list(self.done_steps))
