"""
skye_brain.py - Skye'ın hafızası: öğrenen beyin (soru-cevap, hesap), kullanıcı hakkında
öğrendiği bilgiler ve sohbet kayıtları.
"""

# ============================================================================
# Kullanıcı hakkında bilgiler (eski skye_facts.py)
# ============================================================================
# Senin hakkındaki düz cümleleri kendiliğinden tanır: "bilgisayar mühendisliği okuyorum", "antalyada yaşıyorum",
# "yaşım 19"... "hatırla" demene gerek yok. Türkçe karaktersiz yazılanları da anlar.
import re

# İ/ı gibi harfler tek harfe çevrilir; böylece eşleşen yerler özgün yazıyla birebir hizalı kalır
_FOLD = str.maketrans("İIıŞşĞğÜüÖöÇçÂâÎîÛû’", "iiissgguuooccaaiiuu'")


def fold(t):
    return t.translate(_FOLD).lower()


EDU = r"(muhendis|bolum|fakulte|universite|lise|tip\b|hukuk|isletme|mimar|ogretmenlik|psikoloji|iktisat|ekonomi|" \
      r"fizik|kimya|matematik|biyoloji|edebiyat|tarih|hemsirelik|eczacilik|dis hekim|veterinerlik|yazilim|bilisim|" \
      r"grafik|tasarim|muzik|konservatuvar|siyaset|uluslararasi|sosyoloji|felsefe|turizm|lisans|master|doktora|sinif)"
JOBS = r"(muhendis|doktor|ogretmen|yazilimci|programci|gelistirici|tasarimci|avukat|hemsire|polis|asker|mimar|" \
       r"muhasebeci|esnaf|sofor|garson|asci|eczaci|ogrenci|freelancer|serbest calisan|memur|isci|yonetici|editor|" \
       r"youtuber|yayinci|oyuncu|muzisyen|sanatci|fotografci|satis temsilcisi|kasiyer|stajyer)"

# slot -> (gösterilecek cümle şablonu, soru kalıbı, bilinmiyorsa)
SLOTS = {
    "ad": ("Adın {v}", r"(adim ne|benim adim|ismim ne|beni nasil cagir)", "Adını henüz bilmiyorum"),
    "yaş": ("{v} yaşındasın", r"(kac yasindayim|yasim kac|yasimi biliyor)", "Yaşını henüz bilmiyorum"),
    "şehir": ("{v} yaşıyorsun", r"(nerede (yasiyorum|oturuyorum)|nerde (yasiyorum|oturuyorum)|hangi (sehirde|ilde) "
                                r"(yasiyorum|oturuyorum)|nereliyim degil)", "Nerede yaşadığını henüz bilmiyorum"),
    "memleket": ("Memleketin {v}", r"(nereliyim|memleketim ne|memleketim neresi)", "Memleketini henüz bilmiyorum"),
    "eğitim": ("{v} okuyorsun", r"(ne okuyorum|hangi bolum|bolumum ne|neyi okuyorum|nerede okuyorum|okulum ne)",
               "Ne okuduğunu henüz bilmiyorum"),
    "sınıf": ("{v}. sınıftasın", r"(kacinci sinif)", "Kaçıncı sınıfta olduğunu bilmiyorum"),
    "meslek": ("Mesleğin {v}", r"(meslegim ne|ne is yapiyorum|isim ne)", "Ne iş yaptığını henüz bilmiyorum"),
    "işyeri": ("{v} çalışıyorsun", r"(nerede calisiyorum|nerde calisiyorum|hangi sirkette)",
               "Nerede çalıştığını henüz bilmiyorum"),
    "doğum günü": ("Doğum günün {v}", r"(dogum gunum ne zaman|dogum gunumu biliyor)", "Doğum gününü henüz bilmiyorum"),
    "takım": ("Tuttuğun takım {v}", r"(hangi takimi tutuyorum|takimim ne|tuttugum takim)", "Hangi takımı tuttuğunu bilmiyorum"),
    "burç": ("Burcun {v}", r"(burcum ne)", "Burcunu henüz bilmiyorum"),
}

TEAMS = r"(galatasaray|fenerbahce|besiktas|trabzon|basaksehir|real madrid|barcelona|manchester|liverpool|arsenal|" \
        r"chelsea|juventus|milan|inter|bayern|psg|takim)"
STABLE_HEADS = ("boyum", "kilom", "hobim", "hobilerim", "numaram", "telefonum", "bilgisayarim", "arabam", "okulum",
                "universitem", "sevgilim", "kedimin", "kopegimin", "annemin", "babamin", "kardesimin", "abimin",
                "ablamin", "sevgilimin", "en sevdigim", "favori", "en iyi arkadasim", "kan grubum", "dilim",
                "ana dilim", "isletim sistemim", "ekran kartim", "islemcim", "oyun", "gozlerim", "saclarim")
HAVE = r"(kardesim|abim|ablam|kedim|kopegim|kusum|baligim|sevgilim|cocugum|arabam|motorum|bisikletim|" \
       r"evcil hayvanim|hamsterim|tavsanim|esim|nisanlim|kizim|oglum|ikizim)"
TRANSIENT = r"(yorgun|uykum|ac(im)?\b|sikil|uzgun|kizgin|hasta|mutlu|iyiyim|kotuyum|dersim var|isim var|vaktim|" \
            r"param yok|canim|kafam|karnim|moralim|basim agri|keyfim|simdi|su an|bugun|yarin|dun|birazdan)"


TR_WORDS = {
    "muhendisligi": "mühendisliği", "muhendisi": "mühendisi", "muhendis": "mühendis", "muhendisim": "mühendisim",
    "universitesi": "üniversitesi", "universite": "üniversite", "ogrencisi": "öğrencisi", "ogrenci": "öğrenci",
    "isletme": "işletme", "ogretmenligi": "öğretmenliği", "ogretmen": "öğretmen", "mimarlik": "mimarlık",
    "tip": "tıp", "yazilim": "yazılım", "yazilimci": "yazılımcı", "eczacilik": "eczacılık", "hemsirelik": "hemşirelik",
    "bilisim": "bilişim", "iktisat": "iktisat", "fakultesi": "fakültesi", "bolumu": "bölümü", "elektrik": "elektrik",
    "elektronik": "elektronik", "makine": "makine", "insaat": "inşaat", "endustri": "endüstri", "muzik": "müzik",
    "tasarim": "tasarım", "tasarimi": "tasarımı", "iletisim": "iletişim", "isletmesi": "işletmesi", "turkce": "Türkçe",
    "ingilizce": "İngilizce", "dis": "diş", "gida": "gıda", "ilahiyat": "ilahiyat", "programcilik": "programcılık",
    "istanbul": "İstanbul", "izmir": "İzmir", "eskisehir": "Eskişehir", "mugla": "Muğla", "canakkale": "Çanakkale",
    "sanliurfa": "Şanlıurfa", "diyarbakir": "Diyarbakır", "kirsehir": "Kırşehir", "tekirdag": "Tekirdağ",
    "aydin": "Aydın", "corum": "Çorum", "nigde": "Niğde", "agri": "Ağrı", "usak": "Uşak", "kutahya": "Kütahya",
    "gumushane": "Gümüşhane", "bingol": "Bingöl", "mus": "Muş", "sirnak": "Şırnak", "igdir": "Iğdır",
    "kirklareli": "Kırklareli", "kirikkale": "Kırıkkale", "bartin": "Bartın", "duzce": "Düzce", "ankara": "Ankara",
    "fenerbahce": "Fenerbahçe", "besiktas": "Beşiktaş", "basaksehir": "Başakşehir",
}


def _tr(s):
    """Türkçe karaktersiz yazılmış bilinen kelimeleri düzelt (muhendisligi -> mühendisliği)."""
    return re.sub(r"[A-Za-z]+", lambda m: TR_WORDS.get(m.group(0).lower(), m.group(0))
                  if m.group(0).lower() not in TR_WORDS or not m.group(0)[:1].isupper()
                  else TR_WORDS[m.group(0).lower()][:1].upper() + TR_WORDS[m.group(0).lower()][1:], s)


def _cap(s):
    s = _tr(s.strip(" ,.!'\""))
    return s[:1].upper() + s[1:]


def _loc(word_raw, suffix_raw):
    """'antalya' + 'da' -> "Antalya'da"."""
    return f"{_cap(word_raw)}'{suffix_raw.lower()}"


def clauses(raw):
    return [c.strip() for c in re.split(r"\s*(?:[,;!]+|(?<!\d)\.+|\s+ve\s+|\s+ayrıca\s+|\s+ayrica\s+)\s*", raw) if c.strip()]


def extract(raw):
    """Cümledeki kalıcı bilgiler: [(slot ya da 'not', değer)]."""
    out = []
    for c in clauses(raw):
        f = fold(c)
        if "?" in c or re.search(r"\b(mi|mu|misin|musun|miyim|muyum|neden|niye|nasil|kac|kacinci|ne|nerede|nerde|nere\w*|hangi|kim)\b", f):
            continue
        got = _one(c, f)
        if got == ("not", None):
            got = ("not", c)
        if got:
            out.append(got)
    return out


def _one(c, f):
    m = re.match(r"^(?:benim\s+)?(?:adim|ismim)\s+([a-z]+)$", f)
    if m and m.group(1) not in ("ne", "neydi", "nedir"):
        return "ad", _cap(c[m.start(1):m.end(1)])
    m = re.match(r"^ben\s+([a-z]+)$", f)
    if m and c.split()[-1][:1].isupper() and not re.search(JOBS + "|" + TRANSIENT, f):
        return "ad", _cap(c.split()[-1])
    m = re.search(r"\b(?:yasim|ben)\s+(\d{1,2})\b|\b(\d{1,2})\s*(?:yasindayim|yasindayim|yasinda)\b", f)
    if m:
        return "yaş", m.group(1) or m.group(2)
    m = re.match(r"^(?:ben\s+)?(?:su an\s+|simdi\s+)?([a-z]+?)'?(da|de|ta|te)\s+(?:yasiyorum|oturuyorum|ikamet ediyorum|kaliyorum)$", f)
    if m:
        return "şehir", _loc(c[m.start(1):m.end(1)], c[m.start(2):m.end(2)])
    m = re.match(r"^(?:ben\s+)?([a-z]+?)'?(?:liyim|luyum|lıyım|lüyüm)$", f) or \
        re.match(r"^(?:memleketim|aslen)\s+([a-z]+?)(?:'?(?:liyim|luyum|dir|dur))?$", f)
    if m and len(m.group(1)) >= 3 and not re.search(TEAMS, m.group(1)):
        return "memleket", _cap(c[m.start(1):m.end(1)])
    m = re.match(r"^(?:ben\s+)?(\d{1,2})\s*\.?\s*sinif(?:im|tayim|a gidiyorum)$", f)
    if m:
        return "sınıf", m.group(1)
    m = re.match(r"^(?:ben\s+)?(.+?)\s+(okuyorum|ogrencisiyim|bolumundeyim|bolumunde okuyorum|okumaktayim|mezunuyum)$", f)
    if m and (m.group(2) != "okuyorum" or re.search(EDU, m.group(1))):
        val = c[m.start(1):m.end(1)]
        if m.group(2) == "ogrencisiyim":
            val = re.sub(r"(?i)\s*(öğrencisi|ogrencisi)$", "", val)
        return ("eğitim" if m.group(2) != "mezunuyum" else "not"), (_cap(val) if m.group(2) != "mezunuyum"
                                                                   else f"{_cap(val)} mezunusun")
    m = re.match(r"^(?:ben\s+)?(.+?)\s+olarak\s+calisiyorum$", f) or re.match(r"^meslegim\s+(.+)$", f)
    if m:
        return "meslek", _cap(c[m.start(1):m.end(1)])
    m = re.match(r"^(?:ben\s+)?(?:bir\s+)?(.+?)'?(?:y?im|y?um|y?ım|y?üm)$", f)
    if m and re.fullmatch(r"(?:[a-z]+\s+)?" + JOBS, m.group(1)):
        slot = "meslek"
        return slot, _cap(c[m.start(1):m.end(1)])
    m = re.match(r"^(?:ben\s+)?(.+?)'?(da|de|ta|te)\s+calisiyorum$", f)
    if m:
        return "işyeri", _loc(c[m.start(1):m.end(1)], c[m.start(2):m.end(2)])
    m = re.match(r"^dogum gunum\s+(.+)$", f) or re.match(r"^(.+?)\s+(?:dogumluyum|tarihinde dogdum)$", f)
    if m:
        return "doğum günü", c[m.start(1):m.end(1)].strip()
    m = re.match(r"^(?:tuttugum takim|takimim)\s+(.+)$", f) or re.match(r"^(?:ben\s+)?(.+?)'?(?:y?[iu]|n[iu])?\s+tutuyorum$", f) \
        or re.match(r"^(?:ben\s+)?(.+?)'?(?:liyim|luyum)$", f)
    if m and re.search(TEAMS, m.group(1)):
        return "takım", _cap(c[m.start(1):m.end(1)])
    m = re.match(r"^burcum\s+(.+)$", f)
    if m:
        return "burç", _cap(c[m.start(1):m.end(1)])
    # "bir kedim var", "iki kardeşim var"
    if re.search(r"\b" + HAVE + r"\s+(var|yok)$", f) and not re.search(TRANSIENT, f):
        return "not", None
    # "boyum 1.80", "en sevdiğim yemek mantı", "annemin adı Ayşe"
    if f.startswith(STABLE_HEADS) and len(f.split()) >= 2 and not re.search(TRANSIENT, f):
        return "not", None
    return None


def asked_slot(raw):
    """Soru senin hakkında bilinen bir şeyse slot adını döndür."""
    f = fold(raw)
    for slot, (_, q, _) in SLOTS.items():
        if re.search(q, f):
            return slot
    return None


QUESTION_RE = re.compile(r"(\?|\b(mi|mu|misin|musun|miyim|muyum|neden|niye|nasil|kac|kacinci|ne|nerede|nerde|"
                         r"nere\w*|hangi|kim|kimim|neyim)\b)")


def is_question(raw):
    return bool(QUESTION_RE.search(fold(raw)))


# ============================================================================
# Öğrenen beyin (eski skye_learn.py)
# ============================================================================
# Skye'ın kendi kendine öğrenen beyni - internet ya da API gerektirmez.
#
# Nasıl öğrenir?
# 1. Öğretme: Skye bilmediği bir şey sorulunca "ne cevap vermeliyim?" diye sorar; senin yazdığın cevabı öğrenir.
# Doğrudan da öğretebilirsin:  "selam dersem merhaba de"   ya da   "en iyi takım sorusuna Galatasaray cevabını ver"
# 2. Geri bildirim: "doğru" dersen o cevabın puanı artar, "yanlış" dersen düşer ve Skye doğrusunu sorar.
# Puanı sıfıra düşen cevaplar unutulur.
# 3. Sohbetten öğrenme: Skye bir soru sorduğunda senin verdiğin cevabı, aynı soru ona sorulduğunda
# kullanabileceği bir cevap olarak (daha düşük puanla) aklında tutar.
# 4. Senin hakkında: adını, sevdiklerini ve "hatırla: ..." dediğin şeyleri not eder.
#
# Benzer soruları tanımak için kelime köklerine (ilk 5 harf) ve harf üçlülerine dayalı bir benzerlik ölçüsü kullanır;
# böylece "nasılsın", "nasılsınız?", "nasilsin" gibi farklı yazımları aynı soru gibi görür.
import ast
import json
import math

import operator
import random
import re
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
KNOWLEDGE_FILE = APP_DIR / "skye_knowledge.json"

DAYS = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]
MONTHS = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim",
          "Kasım", "Aralık"]
STOP = {"bir", "ve", "ile", "da", "de", "ki", "mi", "mı", "mu", "mü", "ama", "için", "çok", "acaba", "ya", "yani",
        "şey", "lütfen"}
CANCEL = {"boşver", "boş ver", "vazgeç", "geç", "iptal", "unut gitsin", "bilmiyorum", "neyse"}
GOOD = {"doğru", "aferin", "güzel cevap", "iyi cevap", "doğru cevap", "evet doğru", "bravo", "harika cevap",
        "tam olarak", "aynen öyle", "çok iyi"}
BAD = {"yanlış", "yanlış cevap", "bu yanlış", "hayır yanlış", "öyle değil", "saçma", "olmadı", "hatalı",
       "yanlış söyledin", "hayır öyle değil"}

TEACH_HINT = "(Vazgeçmek için 'boşver' yaz.)"


def norm(text):
    t = text.replace("İ", "i").replace("I", "ı").casefold().replace("i̇", "i").replace("’", "'")
    t = re.sub(r"[^\w\s']", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def deasciify_key(t):
    """Türkçe karakterleri sadeleştir (ör. 'nasilsin' ile 'nasılsın' eşleşsin)."""
    return t.translate(str.maketrans("çğıöşü", "cgiosu"))


def stems(n):
    words = [w for w in re.findall(r"[a-zçğıöşü0-9]+", n.replace("'", " ")) if w not in STOP]
    return [deasciify_key(w[:5]) for w in words]


def trigrams(n):
    s = " " + deasciify_key(n.replace(" ", "")) + " "
    return {s[i:i + 3] for i in range(len(s) - 2)}


# ---------------------------------------------------------- hesap makinesi ---
OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
       ast.Pow: operator.pow, ast.Mod: operator.mod, ast.USub: operator.neg, ast.UAdd: operator.pos}


def safe_eval(expr):
    def ev(node):
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in OPS:
            if isinstance(node.op, ast.Pow) and abs(ev(node.right)) > 100:
                raise ValueError
            return OPS[type(node.op)](ev(node.left), ev(node.right))
        if isinstance(node, ast.UnaryOp) and type(node.op) in OPS:
            return OPS[type(node.op)](ev(node.operand))
        raise ValueError
    return ev(ast.parse(expr, mode="eval"))


def try_math(text):
    t = text.lower().replace("×", "*").replace("x", "*").replace("÷", "/").replace("^", "**")
    t = re.sub(r"(kaç eder|kaç yapar|kaçtır|kaç|eder mi|eder|yapar|=|\?)", " ", t)
    t = t.replace("artı", "+").replace("eksi", "-").replace("çarpı", "*").replace("bölü", "/")
    t = t.strip()
    if not re.fullmatch(r"[\d\s\.\,\+\-\*/%\(\)]+", t) or not re.search(r"\d\s*[\+\-\*/%]+\s*\(?\s*\d", t):
        return None
    try:
        val = safe_eval(t.replace(",", "."))
    except Exception:
        return None
    if isinstance(val, float):
        val = round(val, 6)
        if val.is_integer():
            val = int(val)
    return f"{text.strip(' ?=')} = {val}".replace("**", "^")


# ------------------------------------------------------------ temel bilgi ---
SEED = [
    (["selam", "merhaba", "sa", "selamlar", "hey", "slm", "mrb", "selamün aleyküm"],
     "Merhaba{ad_v}! Nasılsın?||Selam! Seni görmek güzel.||Hey, merhaba{ad_v}!"),
    (["nasılsın", "naber", "ne haber", "iyi misin", "nasıl gidiyor", "napıyorsun", "ne yapıyorsun"],
     "Ben iyiyim, ekranında süzülmek harika! Sen nasılsın?||Gayet iyi, yeni şeyler öğrenmeyi bekliyorum. Sen nasılsın?"),
    (["iyiyim", "ben de iyiyim", "iyi", "fena değil", "çok iyiyim", "süperim"],
     "Buna çok sevindim!||Ne güzel! Bugün neler yapıyoruz?"),
    (["kötüyüm", "canım sıkkın", "üzgünüm", "moralim bozuk", "iyi değilim"],
     "Üzüldüm... Anlatmak ister misin? Ben buradayım.||Bazen böyle günler olur. Biraz su içip kısa bir mola vermeye ne dersin?"),
    (["adın ne", "sen kimsin", "kimsin", "ismin ne", "senin adın ne"],
     "Ben Skye! Senin sayende öğrenen küçük bir kabarcığım."),
    (["ne yapabilirsin", "neler yapabilirsin", "yardım", "neler biliyorsun", "ne işe yararsın"],
     "Pencerelerini ve masaüstü ikonlarını düzenleyebilir, uygulama ve site açabilir, hatırlatma kurabilir, "
     "bilgisayarının durumuna bakabilir ve basit hesaplar yapabilirim. En güzeli de: sen bana ne öğretirsen onu öğrenirim!"),
    (["sana nasıl öğretirim", "nasıl öğretirim", "nasıl öğreniyorsun", "nasıl öğrenirsin"],
     "Bilmediğim bir şey sorarsan sana ne cevap vermem gerektiğini sorarım; yazdığın cevabı öğrenirim. "
     "'X dersem Y de' ya da 'X sorusuna Y cevabını ver' da yazabilirsin. Cevabım yanlışsa 'yanlış' de, "
     "beğendiysen 'doğru' de."),
    (["teşekkürler", "sağ ol", "teşekkür ederim", "eyvallah", "sağol", "tşk"],
     "Rica ederim!||Ne demek, her zaman!||Ben teşekkür ederim{ad_v}!"),
    (["görüşürüz", "hoşça kal", "bay bay", "bb", "kendine iyi bak"],
     "Görüşürüz! Ben buralardayım.||Hoşça kal{ad_v}!"),
    (["günaydın"], "Günaydın{ad_v}! Bugün harika bir gün olacak."),
    (["iyi geceler", "iyi uykular"], "İyi geceler{ad_v}, tatlı rüyalar!"),
    (["iyi akşamlar"], "İyi akşamlar{ad_v}!"),
    (["saat kaç", "saat ne", "şu an saat kaç"], "Saat {saat}."),
    (["bugün günlerden ne", "bugün ne günü", "bugün hangi gün", "tarih ne", "bugünün tarihi ne", "bugün ayın kaçı"],
     "Bugün {gün}, {tarih}."),
    (["şaka yap", "fıkra anlat", "beni güldür", "espri yap", "bir şaka yap"],
     "Bilgisayar neden üşümüş? Çünkü pencereleri açık kalmış!||Kabarcıklar neden hiç kavga etmez? "
     "Çünkü patlamaktan korkarlar!||Programcı neden denize girmemiş? Çünkü dalgalar 'bug' doluymuş!"),
    (["seni seviyorum", "seni çok seviyorum"], "Ben de seni seviyorum! Sen benim öğretmenimsin."),
    (["kaç yaşındasın", "yaşın kaç"], "Ben çok yeniyim; her konuşmamızla biraz daha büyüyorum."),
    (["nerede yaşıyorsun", "neredesin", "evin nerede"], "Senin masaüstünde, tam burada!"),
    (["sıkıldım", "canım sıkılıyor", "sıkılıyorum"],
     "Bana yeni bir şey öğretmeye ne dersin? Ya da 'pencereleri düzenle' de, ekranını toplayayım!"),
    (["ne öğrendin", "neler öğrendin", "kaç şey biliyorsun", "ne kadar şey biliyorsun"], "{öğrendiklerim}"),
    (["akıllı mısın", "zeki misin"], "Senin öğrettiğin kadar akıllıyım; her gün biraz daha!"),
    (["robot musun", "yapay zeka mısın", "gerçek misin"],
     "Ben senin bilgisayarında yaşayan, senin öğrettiklerinle büyüyen küçük bir yapay zekayım."),
    (["en sevdiğin renk ne", "hangi rengi seversin"], "Gökyüzü mavisi ve yaprak yeşili, tabii ki!"),
    (["ne yiyorsun", "acıktın mı"], "Ben bilgiyle besleniyorum. Bana bir şey öğretirsen karnım doyar!"),
    (["benim adım ne", "adımı biliyor musun", "ben kimim"], "{ad_soru}"),
    (["beni tanıyor musun", "hakkımda ne biliyorsun", "benim hakkımda ne biliyorsun"], "{hakkında}"),
    (["evet", "he", "tabii", "olur"], "Tamam!||Harika!"),
    (["hayır", "yok", "istemiyorum"], "Peki, sorun değil.||Tamamdır."),
]


LIKE_STOP = {"sen", "siz", "seni", "sizi", "o", "onu", "onları", "bunu", "şunu", "bu", "şu", "de", "da", "ben",
             "hepsini", "herkesi", "her", "şey", "şeyi", "ne", "kimi", "neyi", "çok", "seviyorum"}


class LearningBrain:
    def __init__(self, name, config):
        self.name = name
        self.config = config
        self.data = self._load()
        self.pending = None        # öğretilmeyi bekleyen soru
        self.last = None           # son verilen cevabın kaydı
        self.last_bot = None       # Skye'ın son söylediği
        self._last_q = None
        self._index = None
        self.unknown = False       # son mesaja öğretilmiş bir cevap bulunamadı mı (dil modeline sorulabilir)
        self.llm_mode = False      # dil modeli hazırsa zayıf kalıp eşleşmeleri yerine model cevaplar
        self.last_from_llm = False # son cevap dil modelinden mi geldi

    # ------------------------------------------------------------ kayıt ---
    def _load(self):
        try:
            data = json.loads(KNOWLEDGE_FILE.read_text(encoding="utf-8"))
        except Exception:
            data = {}
        data.setdefault("pairs", [])
        data.setdefault("facts", {})
        data.setdefault("likes", [])
        data.setdefault("notes", [])
        data.setdefault("log", [])
        if not data.get("seeded"):
            for qs, a in SEED:
                for q in qs:
                    data["pairs"].append({"q": q, "a": a, "score": 1.0, "uses": 0, "src": "temel"})
            data["seeded"] = True
        return data

    def save(self):
        self.data["log"] = self.data["log"][-60:]
        KNOWLEDGE_FILE.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")

    @property
    def pairs(self):
        return self.data["pairs"]

    def learned_count(self):
        return sum(1 for p in self.pairs if p["src"] != "temel")

    def fact_items(self):
        """[(tür, anahtar, gösterilecek yazı)] — ayarlardaki liste için."""
        out = []
        for slot, (tpl, _, _) in SLOTS.items():
            v = self.data["facts"].get(slot)
            if v:
                out.append(("facts", slot, tpl.format(v=v)))
        out += [("likes", i, f"{x} seviyorsun") for i, x in enumerate(self.data["likes"])]
        out += [("notes", i, x) for i, x in enumerate(self.data["notes"])]
        return out

    def forget_item(self, kind, key):
        if kind == "facts":
            self.data["facts"].pop(key, None)
        else:
            del self.data[kind][key]
        self.save()

    def about_user(self):
        return [text for _, _, text in self.fact_items()]

    def log(self, who, text):
        self.data["log"].append({"who": who, "text": text, "t": time.time()})

    # ----------------------------------------------------------- arama ---
    def _build_index(self):
        docs = [Counter(stems(norm(p["q"]))) for p in self.pairs]
        df = Counter()
        for d in docs:
            df.update(set(d))
        n = len(docs) + 1
        idf = {w: math.log(n / (1 + c)) + 1 for w, c in df.items()}
        vecs = []
        for d in docs:
            v = {w: c * idf[w] for w, c in d.items()}
            vecs.append((v, math.sqrt(sum(x * x for x in v.values())) or 1))
        tri = [trigrams(norm(p["q"])) for p in self.pairs]
        exact = {}
        for i, p in enumerate(self.pairs):
            exact.setdefault(deasciify_key(norm(p["q"])), []).append(i)
        self._index = (idf, vecs, tri, exact)

    def search(self, text):
        """En iyi eşleşmeler: [(benzerlik, index), ...] azalan sırayla."""
        if self._index is None:
            self._build_index()
        idf, vecs, tri, exact = self._index
        n = norm(text)
        key = deasciify_key(n)
        if key in exact:
            return [(1.0, i) for i in exact[key]]
        q = Counter(stems(n))
        qv = {w: c * idf.get(w, 2.0) for w, c in q.items()}
        qn = math.sqrt(sum(x * x for x in qv.values())) or 1
        qt = trigrams(n)
        out = []
        for i, ((v, vn), t) in enumerate(zip(vecs, tri)):
            cos = sum(qv[w] * v.get(w, 0) for w in qv) / (qn * vn)
            jac = len(qt & t) / (len(qt | t) or 1)
            out.append((0.6 * cos + 0.4 * jac, i))
        out.sort(reverse=True)
        return out[:8]

    # ------------------------------------------------------------ öğren ---
    def teach(self, q, a, src="öğretildi", score=1.0):
        q, a = q.strip(), a.strip()
        if not q or not a:
            return
        nq = deasciify_key(norm(q))
        for p in self.pairs:  # aynı soru-cevap varsa sadece güçlendir
            if deasciify_key(norm(p["q"])) == nq and p["a"].strip().casefold() == a.casefold():
                p["score"] = min(3.0, p["score"] + 0.5)
                self.save()
                return
        if src == "öğretildi":  # senin öğrettiğin cevap, aynı sorunun hazır cevaplarının önüne geçsin
            for p in self.pairs:
                if p["src"] != "öğretildi" and deasciify_key(norm(p["q"])) == nq:
                    p["score"] = min(p["score"], 0.15)
        self.pairs.append({"q": q, "a": a, "score": score, "uses": 0, "src": src, "t": time.time()})
        self._index = None
        self.save()

    def forget(self, index):
        del self.pairs[index]
        self._index = None
        self.last = None
        self.save()

    def forget_learned(self):
        self.data["pairs"] = [p for p in self.pairs if p["src"] == "temel"]
        self._index = None
        self.last = None
        self.save()

    # ------------------------------------------------------------ cevap ---
    def fill(self, answer):
        a = random.choice(answer.split("||"))
        now = datetime.now()
        ad = self.data["facts"].get("ad")
        about = self.about_user()
        repl = {
            "{saat}": now.strftime("%H:%M"),
            "{tarih}": f"{now.day} {MONTHS[now.month - 1]} {now.year}",
            "{gün}": DAYS[now.weekday()],
            "{ad_v}": f" {ad}" if ad else "",
            "{ad_soru}": f"Senin adın {ad}!" if ad else "Henüz adını bilmiyorum. 'Benim adım ...' diye söyler misin?",
            "{hakkında}": ("Senin hakkında bildiklerim: " + "; ".join(about) + ".") if about
                          else "Henüz pek bir şey bilmiyorum. Bana kendinden bahsetsene!",
            "{öğrendiklerim}": (f"Senden {self.learned_count()} şey öğrendim, toplam {len(self.pairs)} cevap biliyorum. "
                                "Her gün daha fazlası!"),
        }
        for k, v in repl.items():
            a = a.replace(k, v)
        return a

    def _personal(self, n, raw):
        f = self.data["facts"]
        m = re.match(r"^(benim )?(adım|ismim)\s+(.+?)( dır| dir)?$", n)
        first = m.group(3).split()[0].strip(".!,'?") if m else ""
        if m and first not in ("ne", "neydi", "nedir", "nedi", "kim") and "?" not in raw \
                and not re.search(r"\b(biliyor musun|hatırlıyor musun|mı|mi|mu|mü|misin|musun)\b", n):
            after = re.search(r"(adım|ismim|adim)\s+(.+)", raw, re.IGNORECASE)
            name = (after.group(2) if after else m.group(3)).split()[0].strip(".!,'")
            name = name[:1].upper() + name[1:]
            f["ad"] = name
            self.save()
            return f"Memnun oldum {name}! Adını aklımda tutacağım.", "mutlu"
        m = re.match(r"^(?:ben\s+)?(?:de\s+|da\s+)?(?:en çok\s+|çok\s+)?(.+?)'?(?:[ıiuü]|y[ıiuü]|n[ıiuü])?"
                     r"(?:\s+(?:çok|gerçekten|cidden|aşırı|baya|bayağı|acayip))?\s+(?:seviyorum|severim)$", n)
        thing = m.group(1).strip() if m else ""
        words = thing.split()
        if thing.endswith("ğ"):  # müziği -> müzik
            thing = thing[:-1] + "k"
        if (m and len(thing) >= 3 and len(words) <= 4
                and not set(words) & LIKE_STOP and not re.search(r"\b(mi|mı|mu|mü|ne|kim|neden|niye)\b", n)):
            if thing not in self.data["likes"]:
                self.data["likes"].append(thing)
                self.save()
            return f"Not ettim: {thing} seviyorsun. Ben de sevmeye başladım bile!", "mutlu"
        m = re.match(r"^(?:bunu\s+|şunu\s+|şunu da\s+)?(?:hatırla|aklında tut|aklında bulunsun|unutma|not al|not et)"
                     r"(?:\s+ki)?\s*:?\s+(.{3,})$", raw.strip(), re.IGNORECASE)
        if m and not re.match(r"(?i)^(beni|bunu|şunu|onu)$", m.group(1).strip()):
            self.data["notes"].append(m.group(1).strip(" :"))
            self.save()
            return "Tamam, aklımda tutacağım!", "mutlu"
        # senin hakkında soru: "kaç yaşındayım", "nerede yaşıyorum"
        slot = asked_slot(raw) if is_question(raw) else None
        if slot:
            v = f.get(slot)
            tpl, _, unknown = SLOTS[slot]
            if v:
                return tpl.format(v=v) + "!", None
            return unknown + ". Söylersen hatırlarım!", "düşün"
        # düz cümleler: "bilgisayar mühendisliği okuyorum, antalyada yaşıyorum, yaşım 19"
        found = extract(raw)
        if found:
            said = []
            for slot, value in found:
                if slot == "not":
                    note = self.you_form(value)
                    if note not in self.data["notes"]:
                        self.data["notes"].append(note)
                    said.append(note)
                else:
                    f[slot] = value
                    said.append(SLOTS[slot][0].format(v=value))
            self.save()
            text = said[0] if len(said) == 1 else ", ".join(said[:-1]) + " ve " + said[-1]
            return random.choice(["Not ettim: {}.", "Öğrendim: {}.", "Aklımda: {}.",
                                  "Tamamdır, hatırlayacağım: {}."]).format(text), "mutlu"

        # fiil sonda: "bilgisayar mühendisliği okuduğumu hatırla", "yarın sınavım olduğunu unutma"
        m = re.match(r"^(.{3,}?)[\s,]+(?:bunu\s+|şunu\s+)?(?:hatırla|aklında tut|aklında bulunsun|unutma|not al|not et|"
                     r"aklına yaz|kaydet)(?:\s+(?:lütfen|olur mu|tamam mı))?[.!]*$", raw.strip(), re.IGNORECASE)
        if m and not re.fullmatch(r"(?i)(beni|bunu|şunu|onu|bunları|her şeyi|adımı|ne|neyi|.*\?)", m.group(1).strip()):
            note = self.you_form(m.group(1).strip(" :,'\""))
            self.data["notes"].append(note)
            self.save()
            return f"Tamam, aklımda: {note}.", "mutlu"
        return None

    @staticmethod
    def you_form(text):
        """Senin ağzından yazılanı Skye'ın ağzına çevir: 'okuduğumu' -> 'okuduğun', 'benim' -> 'senin'."""
        out = []
        for w in text.split():
            lw = w.lower()
            if lw in ("benim", "bana", "beni", "ben"):
                w = {"benim": "senin", "bana": "sana", "beni": "seni", "ben": "sen"}[lw]
            elif lw.startswith("doğum") or lw in ("bölüm", "durum", "devam", "ekim"):
                pass
            else:
                w = re.sub(r"([ıiuüe])m([ıiuü]n)$", lambda x: x.group(1) + "n" + x.group(2), w)  # annemin -> annenin
                w = re.sub(r"([ğk])([uıiü])m([uıiü])$", lambda x: x.group(1) + x.group(2) + "n", w)  # okuduğumu -> okuduğun
                w = re.sub(r"([ğk])([uıiü])m$", lambda x: x.group(1) + x.group(2) + "n", w)           # okuduğum -> okuduğun
                if len(w) > 4 and re.search(r"[^aeıioöuü][ıiuüe]m$", lw) and lw not in ("ekim", "bölüm", "durum", "devam"):
                    w = w[:-1] + "n"                                                                   # sınavım -> sınavın
            if out and out[-1] == "senin" and re.search(r"[aeıioöuü]m$", w.lower()):
                w = w[:-1] + "n"                                                                   # benim arabam -> senin araban
            out.append(w)
        return " ".join(out)

    def reply(self, text):
        """(cevap, ruh hâli) döndürür. ruh hâli: None | 'mutlu' | 'düşün'."""
        raw = text.strip()
        n = norm(raw)
        self.log("user", raw)
        self.unknown = False
        out = self._reply(raw, n)
        self.last_from_llm = False
        self.last_bot = out[0]
        self.log("bot", out[0])
        self.save()
        return out

    def accept_llm(self, answer):
        """Bilinmeyen bir mesaja dil modeli cevap verdiyse 'bilmiyorum' cevabının yerine onu kaydet."""
        self.pending = None          # model cevapladı: bir sonraki mesaj 'öğretme' sayılmasın
        self.last = None             # 'yanlış/doğru' geri bildirimi zayıf eşleşmeye gitmesin
        self.unknown = False
        self.last_from_llm = True    # modelin sorusu pasif öğrenmeye girmesin
        self.last_bot = answer
        log = self.data["log"]
        if log and log[-1].get("who") == "bot":
            log[-1]["text"] = answer
        else:
            self.log("bot", answer)
        self.save()

    def _reply(self, raw, n):
        # 1) doğrudan öğretme (bekleyen soruyu da iptal eder)
        m = re.match(r"^(öğren|ogren|öğret)\s*:?\s+(.+?)\s*(=>|->|=|\|)\s*(.+)$", raw, re.IGNORECASE)
        if not m:
            m2 = (re.match(r"^(.+?)\s+(?:dersem|dediğimde|dedigimde|deyince|diyince|denince|diye sorarsam|sorarsam|"
                           r"sorusuna)\s+(.+?)(?:\s+(?:de|demelisin|diye cevap ver|cevabını ver|diye cevapla|dersin|"
                           r"söyle|diyeceksin|de bana))?$", raw, re.IGNORECASE)
                  or re.match(r"^(.+?)\s+(?:sorulursa|sorulunca|denirse)\s+(.+?)(?:\s+(?:de|diye cevap ver|söyle))?$",
                              raw, re.IGNORECASE))
            if m2:
                q, a = m2.group(1).strip(" '\""), m2.group(2).strip(" '\"")
                self.teach(q, a)
                self.pending = None
                return f"Öğrendim! Artık '{q}' dersen '{a}' diyeceğim.", "mutlu"
        else:
            q, a = m.group(2), m.group(4)
            self.teach(q, a)
            self.pending = None
            return f"Öğrendim! Artık '{q}' dersen '{a}' diyeceğim.", "mutlu"

        # 2) öğretilmeyi bekleyen bir soru varsa bu mesaj cevabıdır
        if self.pending:
            q, self.pending = self.pending, None
            if n in CANCEL:
                return "Tamam, boşverdim.", None
            self.teach(q, raw)
            return f"Teşekkürler! Artık '{q}' denince böyle cevap vereceğim.", "mutlu"

        # 3) geri bildirim
        if n in GOOD and self.last is not None:
            p = self.last
            p["score"] = min(3.0, p["score"] + 0.4)
            self.save()
            return random.choice(["Yaşasın, bunu not ettim!", "Teşekkürler, demek doğru öğrenmişim!",
                                  "Harika, bu cevabı daha çok kullanacağım."]), "mutlu"
        if n in BAD and self.last is not None:
            p = self.last
            q = self._last_q
            p["score"] -= 0.6
            if p["score"] <= 0 and p in self.pairs:
                self.pairs.remove(p)
                self._index = None
            self.last = None
            self.pending = q
            self.save()
            return f"Hmm, özür dilerim. '{q}' sorusuna doğru cevap ne olmalıydı? Söylersen öğrenirim. {TEACH_HINT}", "düşün"

        # 4) senin hakkında
        personal = self._personal(n, raw)
        if personal:
            return personal

        # 5) hesap
        calc = try_math(raw)
        if calc:
            return calc, None

        # 6) sohbetten öğrenme: Skye soru sorduysa bu mesaj o soruya verilmiş bir cevaptır
        if (self.config.get("passive_learning", True) and not self.last_from_llm
                and self.last_bot and self.last_bot.endswith("?")
                and len(raw) < 200 and len(self.last_bot) < 120 and TEACH_HINT not in self.last_bot):
            self.teach(self.last_bot, raw, src="sohbet", score=0.6)

        # 7) bildiklerinden en uygun cevabı bul
        if not n:
            return "Hmm?", None
        results = self.search(raw)
        best = results[0][0] if results else 0
        if best >= 0.42:
            close = [(s, i) for s, i in results if s >= best - 0.06]
            weights = [max(0.05, self.pairs[i]["score"]) * (1.3 if self.pairs[i]["src"] == "öğretildi" else 1)
                       for _, i in close]
            s, i = random.choices(close, weights=weights)[0]
            p = self.pairs[i]
            p["uses"] += 1
            self.last, self._last_q = p, raw
            answer = self.fill(p["a"])
            taught = any(self.pairs[j]["src"] == "öğretildi" for _, j in close)
            if self.llm_mode and not (taught and best >= 0.8):
                # Dil modeli var: kalıp cevaplar (hazır ya da sohbetten öğrenilmiş) yerine model konuşmanın
                # gidişatına göre cevaplasın ("evet" -> "Harika!" gibi bağlamsız cevaplar olmasın). Sadece
                # kullanıcının kendi öğrettiği cümlelere öğrettiği cevap verilir.
                self.unknown = True
                return answer, None
            if best < 0.6:
                answer += "  (Bundan pek emin değilim; yanlışsa 'yanlış' de.)"
                # Zayıf eşleşme ve senin öğrettiğin bir cevap değilse: önce dil modeline sorulsun,
                # model yoksa bu cevap kullanılır.
                if not any(self.pairs[j]["src"] == "öğretildi" for _, j in close):
                    self.unknown = True
            return answer, None

        # 8) bilmiyor (skye.py bu durumda önce yerel dil modeline sorar; o da yoksa bu cevap kullanılır)
        self.last = None
        self.unknown = True
        if not is_question(raw):
            # düz bir cümle: sohbeti sürdür, bir sonraki mesajını cevap sanma
            return random.choice([
                "Anladım.", "Hmm, öyle mi?", "İlginç! Anlatmaya devam et.", "Seni dinliyorum.",
                "Anladım. Buna ne cevap vermemi istersen 'X dersem Y de' diye öğretebilirsin.",
            ]), None
        self.pending = raw
        return random.choice([
            "Bunu henüz bilmiyorum. Bana ne cevap vermem gerektiğini öğretir misin?",
            "Hmm, bunu daha önce hiç duymadım. Sence ne demeliyim?",
            "Bunu bilmiyorum ama öğrenmek isterim! Ne cevap vermeliyim?",
        ]) + " " + TEACH_HINT, "düşün"


# ============================================================================
# Sohbet kayıtları (eski skye_chats.py)
# ============================================================================
# Birden çok sohbeti saklar (yapay zeka sitelerindeki yan liste gibi).
# Her sohbet 'chats' klasöründe ayrı bir JSON dosyasıdır:
# {id, title, created, updated, lines: [[tür, yazı, başlık, resim_yolu], ...], llm: [modelin hafızası]}
# Eklenen fotoğraflar 'chats/images' klasöründe durur. Hiçbir şey internete gitmez.
import json
import os
import time
import uuid
from pathlib import Path

DIR = Path(__file__).resolve().parent / "chats"
IMG_DIR = DIR / "images"


def _path(cid):
    return DIR / f"{cid}.json"


TASKS_ID = "istekler_ve_gorevler"     # silinemeyen, her zaman en üstte duran istek/görev sohbeti
TASKS_TITLE = "İstekler ve Görevler"


def tasks_chat():
    """İstek/görev sohbeti: yoksa oluşturulur. Silinemez, adı değişmez, geçmişi hep saklanır."""
    chat = load(TASKS_ID)
    if chat is None:
        now = time.time()
        chat = {"id": TASKS_ID, "title": TASKS_TITLE, "created": now, "updated": now, "lines": [], "llm": [],
                "pinned": True, "titled": True}
        save(chat)
    return chat


def new_chat():
    now = time.time()
    return {"id": f"{int(now)}_{uuid.uuid4().hex[:6]}", "title": "Yeni sohbet", "created": now, "updated": now,
            "lines": [], "llm": []}


def save(chat):
    DIR.mkdir(exist_ok=True)
    tmp = _path(chat["id"]).with_suffix(".tmp")
    tmp.write_text(json.dumps(chat, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, _path(chat["id"]))


def load(cid):
    try:
        chat = json.loads(_path(cid).read_text(encoding="utf-8"))
        chat.setdefault("lines", [])
        chat.setdefault("llm", [])
        return chat
    except (OSError, ValueError):
        return None


def listing():
    """Bütün sohbetler, en son konuşulan en üstte: [{id, title, updated, n}]."""
    out = []
    if not DIR.exists():
        return out
    for p in DIR.glob("*.json"):
        try:
            c = json.loads(p.read_text(encoding="utf-8"))
            out.append({"id": c["id"], "title": c.get("title") or "Sohbet", "updated": c.get("updated", 0),
                        "n": len(c.get("lines", [])), "shown": bool(c.get("shown")), "pinned": bool(c.get("pinned"))})
        except (OSError, ValueError, KeyError):
            continue
    return sorted(out, key=lambda c: (not c["pinned"], -c["updated"]))     # sabit sohbet hep en üstte


def delete(cid):
    chat = load(cid)
    if cid == TASKS_ID or (chat and chat.get("pinned")):
        return False                                    # istek/görev sohbeti silinemez
    if chat:   # sohbete ait fotoğrafları da sil
        for line in chat["lines"]:
            img = line[3] if len(line) > 3 else None
            if img and Path(img).parent == IMG_DIR:
                try:
                    Path(img).unlink()
                except OSError:
                    pass
    try:
        _path(cid).unlink()
    except OSError:
        pass


def cap_tr(t):
    """İlk harfi Türkçe kurala göre büyüt: 'istanbul' -> 'İstanbul', 'ılık' -> 'Ilık'."""
    if not t:
        return t
    first = {"i": "İ", "ı": "I"}.get(t[0], t[0].upper())
    return first + t[1:]


def title_from(text):
    t = cap_tr(" ".join(text.split()))
    return (t[:32].rsplit(" ", 1)[0] + "…") if len(t) > 34 else (t or "Yeni sohbet")


def when(ts):
    """Listede gösterilecek kısa zaman: 'şimdi', '14:05', 'dün', '3 Ara'."""
    import datetime as dt
    d = dt.datetime.fromtimestamp(ts)
    now = dt.datetime.now()
    if (now - d).total_seconds() < 60:
        return "şimdi"
    if d.date() == now.date():
        return d.strftime("%H:%M")
    if (now.date() - d.date()).days == 1:
        return "dün"
    ay = ["Oca", "Şub", "Mar", "Nis", "May", "Haz", "Tem", "Ağu", "Eyl", "Eki", "Kas", "Ara"][d.month - 1]
    return f"{d.day} {ay}"


def store_image(img):
    """Eklenen fotoğrafı (PIL Image) sohbet klasörüne küçültüp kaydeder, yolunu döndürür."""
    IMG_DIR.mkdir(parents=True, exist_ok=True)
    img = img.convert("RGB")
    img.thumbnail((1600, 1600))
    p = IMG_DIR / f"{int(time.time() * 1000)}.jpg"
    img.save(p, "JPEG", quality=88)
    return str(p)
