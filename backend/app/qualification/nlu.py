"""Bilingual (Bahasa Indonesia / English) lightweight NLU used by the rules extractor and the
deterministic conversation engine. Pure functions, no network.

Design rule: return None when unsure. Never guess a value the customer did not say.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.domain.enums import CustomerInterest, InterestType, MortgageStatus

# --------------------------------------------------------------------------- helpers


def norm(text: str) -> str:
    t = text.lower()
    t = t.replace("’", "'").replace("`", "'")
    t = re.sub(r"\s+", " ", t)
    return t.strip()


def _has_any(text: str, phrases: list[str]) -> str | None:
    """Return the first phrase found as a whole-word-ish match."""
    for p in phrases:
        if re.search(r"(?<![a-z0-9])" + re.escape(p) + r"(?![a-z0-9])", text):
            return p
    return None


# --------------------------------------------------------------------------- language

ID_MARKERS = {
    "saya", "aku", "ya", "iya", "tidak", "nggak", "ngga", "gak", "enggak", "bukan", "sudah", "belum",
    "masih", "berapa", "kira", "kira-kira", "sekitar", "juta", "ribu", "tahun", "bulan", "bunga",
    "cicilan", "boleh", "bisa", "mau", "terima", "kasih", "baik", "silakan", "betul", "benar",
    "apa", "kenapa", "siapa", "dari", "dengan", "untuk", "lagi", "nanti", "besok", "jam", "sore",
    "pagi", "siang", "malam", "lunas", "tertarik", "menarik", "kalau", "tergantung", "mungkin", "di",
    "itu", "ini", "dong", "deh", "sih", "kok", "aja", "saja", "persen", "bapak", "ibu", "pak", "bu",
    "sedang", "lagi", "tahu", "ingat", "kurang", "lebih", "lumayan", "oke", "nya", "punya", "ada",
}
EN_MARKERS = {
    "i", "i'm", "im", "my", "me", "yes", "yeah", "yep", "no", "not", "don't", "dont", "the", "a",
    "is", "are", "it's", "about", "years", "year", "months", "million", "thousand", "interest",
    "rate", "mortgage", "bank", "would", "could", "please", "thanks", "thank", "you", "sure",
    "okay", "maybe", "depends", "interested", "call", "later", "tomorrow", "what", "why", "who",
    "how", "much", "around", "percent", "still", "have", "had", "paid", "off", "know", "speak",
    "english", "sorry", "fine", "good", "that", "sounds", "with", "at", "pm", "am", "can", "we",
}

EXPLICIT_EN = ["speak english", "in english", "english please", "bahasa inggris", "pakai inggris",
               "can we speak english", "do you speak english", "english, please"]
EXPLICIT_ID = ["bahasa indonesia", "pakai bahasa indonesia", "in indonesian", "speak indonesian",
               "indonesian please", "pake bahasa indonesia"]


def detect_language(text: str) -> str | None:
    """Return 'id', 'en' or None (too short / ambiguous)."""
    t = norm(text)
    if not t:
        return None
    explicit = explicit_language_request(t)
    if explicit:
        return explicit
    tokens = re.findall(r"[a-z']+", t)
    id_hits = sum(1 for tok in tokens if tok in ID_MARKERS)
    en_hits = sum(1 for tok in tokens if tok in EN_MARKERS)
    # "ok"/"oke" etc are neutral; need a margin
    if id_hits == en_hits:
        return None
    if id_hits > en_hits and id_hits >= 1:
        return "id"
    if en_hits > id_hits and en_hits >= 1:
        return "en"
    return None


def explicit_language_request(text: str) -> str | None:
    t = norm(text)
    if _has_any(t, EXPLICIT_EN):
        return "en"
    if _has_any(t, EXPLICIT_ID):
        return "id"
    return None


# --------------------------------------------------------------------------- yes / no

AFFIRM = ["ya", "iya", "iyaa", "yaa", "betul", "benar", "bener", "boleh", "bisa", "oke", "ok", "okay",
          "silakan", "silahkan", "tentu", "tentu saja", "sure", "yes", "yeah", "yep", "yup", "correct",
          "that's right", "thats right", "of course", "go ahead", "please do", "mau", "masih", "ada",
          "saya sendiri", "dengan saya", "speaking", "it's me", "this is", "tidak masalah",
          "nggak apa-apa", "gak apa-apa", "tidak apa-apa", "no problem", "sounds good", "absolutely",
          "certainly", "definitely", "fine", "sip", "siap", "punya", "still"]
NEGATE = ["tidak", "nggak", "ngga", "gak", "ga", "enggak", "engga", "tdk", "bukan", "belum", "jangan",
          "no", "nope", "not", "don't", "dont", "never", "nah", "tidak usah", "ga usah", "gak usah",
          "nggak usah", "no thanks", "no thank you"]
NEUTRAL_NEG_PHRASES = ["tidak masalah", "nggak apa-apa", "gak apa-apa", "tidak apa-apa", "ga apa-apa",
                       "no problem", "not a problem", "nggak masalah", "gak masalah", "why not",
                       "tidak keberatan", "nggak keberatan", "don't mind", "dont mind"]


# Indonesian/English question tags: "lebih murah nggak?", "bisa tidak?", "is it cheaper or not?" are
# questions, not refusals. The tag is stripped before yes/no or interest classification.
QUESTION_TAG_RE = re.compile(r"(?<![a-z])(nggak|ngga|enggak|engga|gak|ga|tidak|tdk|or not|kan|bukan)\s*\?+")


def strip_question_tag(t: str) -> str:
    return QUESTION_TAG_RE.sub("?", t)


def yes_no(text: str) -> bool | None:
    t = norm(text)
    if not t or QUESTION_TAG_RE.search(t):
        return None  # a tagged question ("bisa tidak?") is neither yes nor no
    if _has_any(t, NEUTRAL_NEG_PHRASES):
        return True
    neg = _has_any(t, NEGATE)
    pos = _has_any(t, AFFIRM)
    if neg and not pos:
        return False
    if pos and not neg:
        return True
    if neg and pos:
        # "ya, tapi tidak sekarang" vs "tidak, ..." -> first occurrence wins
        i_neg = re.search(r"(?<![a-z])" + re.escape(neg) + r"(?![a-z])", t)
        i_pos = re.search(r"(?<![a-z])" + re.escape(pos) + r"(?![a-z])", t)
        if i_neg and i_pos:
            return i_pos.start() < i_neg.start()
    return None


# --------------------------------------------------------------------------- intents

DNC_PHRASES = [
    "jangan hubungi", "jangan telepon", "jangan telpon", "jangan menelepon", "jangan ditelepon",
    "jangan nelpon", "jangan call", "hapus nomor", "hapus data", "tidak mau ditelepon", "nggak mau ditelepon",
    "gak mau ditelepon", "jangan hubungi saya lagi", "berhenti menelepon", "stop telepon", "stop nelpon",
    "stop calling", "don't call", "dont call", "do not call", "do not contact", "don't contact",
    "remove my number", "take me off", "never call", "stop contacting", "unsubscribe", "blacklist",
    "jangan ganggu", "tidak usah menghubungi", "nggak usah nelpon", "gak usah nelpon lagi",
]
BUSY_PHRASES = [
    "sibuk", "lagi rapat", "sedang rapat", "meeting", "busy", "nanti saja", "nanti aja", "call me later",
    "call back later", "telepon lagi nanti", "hubungi lagi nanti", "hubungi nanti", "lain kali",
    "bad time", "not a good time", "can't talk", "cant talk", "tidak bisa bicara", "nggak bisa ngobrol",
    "lagi kerja", "sedang bekerja", "di kantor", "telepon nanti", "nanti telepon", "nanti saja ya",
    "telepon besok", "hubungi besok", "telpon lagi", "call me tomorrow", "callback", "call back",
]
DRIVING_PHRASES = ["nyetir", "menyetir", "lagi di jalan", "sedang di jalan", "sedang mengemudi", "driving",
                   "on the road", "di motor", "bawa mobil"]
HUMAN_PHRASES = ["bicara dengan manusia", "ngomong sama orang", "orang asli", "manusia saja", "agen manusia",
                 "petugas", "customer service", "cs nya", "real person", "human agent", "speak to a human",
                 "talk to a human", "speak to a person", "talk to a person", "a real human",
                 "representative", "operator", "sama orangnya", "dengan orang", "konsultan langsung",
                 "bicara dengan konsultan", "talk to someone", "speak with someone", "bicara sama manusia"]
IS_AI_PHRASES = ["robot", "mesin", "ini ai", "pakai ai", "anda ai", "kamu ai", "are you a robot",
                 "are you human", "are you a human", "is this ai", "is this a robot", "is this a bot",
                 "are you real", "apakah ini manusia", "manusia bukan", "anda manusia", "kamu manusia",
                 "bot ya", "ini bot", "are you an ai", "are you ai", "rekaman ya"]
WHY_PHRASES = ["dapat nomor saya dari mana", "dapat nomor dari mana", "tahu nomor saya", "kenapa menghubungi",
               "kenapa telepon", "kenapa nelpon", "kok tahu nomor", "why are you calling", "why did you call",
               "where did you get my number", "how did you get my number", "how do you have my number",
               "dari mana nomor", "kenapa saya"]
WHO_PHRASES = ["siapa ini", "dari mana ini", "perusahaan apa", "dari perusahaan mana", "who is this",
               "who are you", "which company", "what company", "never heard", "tidak kenal", "nggak kenal",
               "gak kenal", "belum pernah dengar", "don't recognize", "dont recognize"]
RATE_Q_PHRASES = ["bunganya berapa", "suku bunganya berapa", "bunga berapa", "berapa bunganya",
                  "berapa persen bunganya", "what rate", "what's the rate", "whats the rate",
                  "what interest rate", "how much is the interest", "what is the interest rate",
                  "bunga yang ditawarkan", "rate nya berapa", "ratenya berapa", "how low"]
GUARANTEE_PHRASES = ["jamin", "dijamin", "garansi", "pasti lebih murah", "pasti lebih ringan", "pasti hemat",
                     "guarantee", "guaranteed", "promise", "for sure cheaper", "pasti turun",
                     "berapa hematnya", "how much will i save", "how much can i save", "hemat berapa"]
UNKNOWN_PHRASES = ["tidak tahu", "nggak tahu", "ngga tahu", "gak tahu", "ga tahu", "enggak tahu", "kurang tahu",
                   "tidak tau", "nggak tau", "gak tau", "ga tau", "kurang tau", "lupa", "tidak ingat",
                   "nggak ingat", "gak ingat", "kurang ingat", "tidak hafal", "nggak hafal", "don't know",
                   "dont know", "not sure", "no idea", "don't remember", "dont remember", "can't remember",
                   "i forgot", "belum cek", "harus cek", "need to check", "tidak yakin", "nggak yakin"]
DECLINE_PHRASES = ["rahasia", "tidak mau sebut", "nggak mau sebut", "gak mau sebut", "privasi", "pribadi",
                   "prefer not", "rather not", "skip", "lewati", "lewat saja", "pass dulu", "tidak mau jawab",
                   "nggak mau jawab", "gak mau jawab", "not comfortable", "kurang nyaman", "tidak nyaman",
                   "nggak nyaman", "keberatan", "none of your business"]
WRONG_PERSON_PHRASES = ["salah sambung", "salah orang", "wrong number", "wrong person", "bukan saya",
                        "tidak ada yang namanya", "no one by that name", "nobody by that name",
                        "bukan dia", "orangnya tidak ada"]
GOODBYE_PHRASES = ["sudah dulu", "udah dulu", "bye", "goodbye", "dah", "sampai jumpa"]


@dataclass
class Intents:
    dnc: bool = False
    busy: bool = False
    driving: bool = False
    wants_human: bool = False
    asks_is_ai: bool = False
    asks_why: bool = False
    asks_who: bool = False
    asks_rate: bool = False
    asks_guarantee: bool = False
    unknown: bool = False
    declined: bool = False
    wrong_person: bool = False
    not_interested: bool = False
    language_request: str | None = None


def detect_intents(text: str) -> Intents:
    t = norm(text)
    return Intents(
        dnc=bool(_has_any(t, DNC_PHRASES)),
        busy=bool(_has_any(t, BUSY_PHRASES)),
        driving=bool(_has_any(t, DRIVING_PHRASES)),
        wants_human=bool(_has_any(t, HUMAN_PHRASES)),
        asks_is_ai=bool(_has_any(t, IS_AI_PHRASES)),
        asks_why=bool(_has_any(t, WHY_PHRASES)),
        asks_who=bool(_has_any(t, WHO_PHRASES)),
        asks_rate=bool(_has_any(t, RATE_Q_PHRASES)),
        asks_guarantee=bool(_has_any(t, GUARANTEE_PHRASES)),
        unknown=bool(_has_any(t, UNKNOWN_PHRASES)),
        declined=bool(_has_any(t, DECLINE_PHRASES)),
        wrong_person=bool(_has_any(t, WRONG_PERSON_PHRASES)),
        not_interested=bool(_has_any(t, EXPLICIT_NOT_INTERESTED)),
        language_request=explicit_language_request(t),
    )


APPROX_PHRASES = ["sekitar", "kira-kira", "kurang lebih", "kisaran", "an", "around", "about", "roughly",
                  "approximately", "maybe", "mungkin", "kayaknya", "sepertinya", "jutaan", "ish", "lebih kurang",
                  "kalau tidak salah", "kalau nggak salah", "i think", "i believe"]


def is_approximate(text: str) -> bool:
    t = norm(text)
    return bool(_has_any(t, [p for p in APPROX_PHRASES if p != "an"])) or bool(re.search(r"\d+\s*-?\s*an\b", t))


# --------------------------------------------------------------------------- numbers

ID_UNITS = {"nol": 0, "satu": 1, "se": 1, "dua": 2, "tiga": 3, "empat": 4, "lima": 5, "enam": 6, "tujuh": 7,
            "delapan": 8, "sembilan": 9, "sepuluh": 10, "sebelas": 11, "seratus": 100}
EN_UNITS = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
            "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
            "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30,
            "forty": 40, "fifty": 50, "a": 1, "an": 1}


def _words_to_number(text: str) -> str:
    """Replace simple Indonesian/English number words with digits (0..99, with halves)."""
    t = norm(text)
    # Indonesian compounds: "dua puluh lima", "lima belas", "tiga setengah"
    def id_compound(m: re.Match) -> str:
        tens = ID_UNITS.get(m.group(1), 0)
        unit = ID_UNITS.get(m.group(2), 0) if m.group(2) else 0
        return str(tens * 10 + unit)

    t = re.sub(r"\b(satu|dua|tiga|empat|lima|enam|tujuh|delapan|sembilan) puluh(?: (satu|dua|tiga|empat|lima|enam|tujuh|delapan|sembilan))?\b",
               id_compound, t)
    t = re.sub(r"\b(satu|dua|tiga|empat|lima|enam|tujuh|delapan|sembilan) belas\b",
               lambda m: str(10 + ID_UNITS[m.group(1)]), t)
    # "setengah" alone = 0.5 ; "<n> setengah" = n.5
    t = re.sub(r"\b(\d+|nol|satu|dua|tiga|empat|lima|enam|tujuh|delapan|sembilan|sepuluh|sebelas) setengah\b",
               lambda m: str((int(m.group(1)) if m.group(1).isdigit() else ID_UNITS[m.group(1)]) + 0.5), t)
    t = re.sub(r"\bsetengah\b", "0.5", t)
    # English "four and a half"
    t = re.sub(r"\b(\d+|" + "|".join(k for k in EN_UNITS if k not in ("a", "an")) + r") and a half\b",
               lambda m: str((int(m.group(1)) if m.group(1).isdigit() else EN_UNITS[m.group(1)]) + 0.5), t)
    t = re.sub(r"\b(twenty|thirty|forty|fifty)[- ](one|two|three|four|five|six|seven|eight|nine)\b",
               lambda m: str(EN_UNITS[m.group(1)] + EN_UNITS[m.group(2)]), t)
    for w, n in ID_UNITS.items():
        if w == "se":
            continue
        t = re.sub(r"\b" + w + r"\b", str(n), t)
    # "setahun", "sejuta" style prefix
    t = re.sub(r"\bse(tahun|bulan|juta|ratus|ribu)\b", r"1 \1", t)
    for w, n in EN_UNITS.items():
        if w in ("a", "an"):
            continue
        t = re.sub(r"\b" + w + r"\b", str(n), t)
    t = re.sub(r"\b(a|an) (million|thousand|year|month|half)\b", r"1 \2", t)
    return t


def _parse_decimal(num: str) -> float | None:
    """Handle '4,5' '4.5' '4.500.000' '4,500,000'."""
    s = num.strip()
    if re.fullmatch(r"\d{1,3}([.,]\d{3})+", s):
        return float(re.sub(r"[.,]", "", s))
    s = s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


MONEY_UNIT = {
    "juta": 1_000_000, "jt": 1_000_000, "jutaan": 1_000_000, "million": 1_000_000, "mil": 1_000_000,
    "m": 1_000_000, "ribu": 1_000, "rb": 1_000, "k": 1_000, "thousand": 1_000, "ribuan": 1_000,
    "miliar": 1_000_000_000, "milyar": 1_000_000_000, "billion": 1_000_000_000, "m-an": 1_000_000,
    "ratus ribu": 100_000, "ratus": 100,
}


def parse_money_idr(text: str) -> int | None:
    """'4,5 juta' -> 4500000 ; 'Rp 4.500.000' -> 4500000 ; 'four and a half million' -> 4500000."""
    t = _words_to_number(text)
    m = re.search(r"(\d+(?:[.,]\d+)*)\s*(ratus ribu|juta|jutaan|jt|million|mil|miliar|milyar|billion|ribu|rb|thousand|k)\b", t)
    if m:
        val = _parse_decimal(m.group(1))
        if val is None:
            return None
        return int(round(val * MONEY_UNIT[m.group(2)]))
    m = re.search(r"(?:rp\.?|idr)\s*(\d{1,3}(?:[.,]\d{3})+|\d+)", t)
    if m:
        val = _parse_decimal(m.group(1))
        return int(val) if val is not None else None
    m = re.search(r"\b(\d{1,3}(?:[.,]\d{3}){2,}|\d{6,})\b", t)
    if m:
        val = _parse_decimal(m.group(1))
        return int(val) if val is not None else None
    return None


def parse_years(text: str, reference_year: int | None = None) -> float | None:
    """'3 tahun' -> 3 ; '18 bulan' -> 1.5 ; 'sejak 2020' -> ref-2020 ; '5 years' -> 5."""
    t = _words_to_number(text)
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*(tahun|thn|th|years?|yrs?)\b", t)
    if m:
        v = _parse_decimal(m.group(1))
        if v is not None:
            mm = re.search(r"(\d+)\s*(bulan|months?)\b", t[m.end():])
            if mm:
                v += int(mm.group(1)) / 12
            return round(v, 2)
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*(bulan|bln|months?)\b", t)
    if m:
        v = _parse_decimal(m.group(1))
        if v is not None:
            return round(v / 12, 2)
    m = re.search(r"(?:sejak|dari|tahun|since|in)\s*((?:19|20)\d{2})\b", t)
    if m and reference_year:
        y = int(m.group(1))
        if 1980 <= y <= reference_year:
            return float(reference_year - y)
    return None


def parse_rate(text: str) -> float | None:
    """'7,5 persen' / '7.5%' / 'eight percent' -> 7.5 ; plausible range 0..30."""
    t = _words_to_number(text)
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*(%|persen|percent|per cent|pct)", t)
    if m:
        v = _parse_decimal(m.group(1))
        if v is not None and 0 < v <= 30:
            return v
    return None


# --------------------------------------------------------------------------- banks

BANKS: list[tuple[str, list[str]]] = [
    ("BCA", ["bca", "bank central asia"]),
    ("Bank Mandiri", ["mandiri"]),
    ("BRI", ["bri", "bank rakyat indonesia"]),
    ("BNI", ["bni", "bank negara indonesia"]),
    ("BTN", ["btn", "bank tabungan negara"]),
    ("Bank Syariah Indonesia", ["bsi", "bank syariah indonesia", "syariah indonesia"]),
    ("CIMB Niaga", ["cimb niaga", "cimb", "niaga"]),
    ("Bank Danamon", ["danamon"]),
    ("Bank Permata", ["permata"]),
    ("OCBC", ["ocbc", "ocbc nisp", "nisp"]),
    ("Maybank", ["maybank"]),
    ("Panin Bank", ["panin"]),
    ("UOB", ["uob"]),
    ("HSBC", ["hsbc"]),
    ("Bank DKI", ["bank dki", "dki"]),
    ("Bank BJB", ["bjb", "bank jabar"]),
    ("Bank Mega", ["bank mega", "mega"]),
    ("Bank Muamalat", ["muamalat"]),
    ("Bank Sinarmas", ["sinarmas"]),
    ("BTPN", ["btpn", "jenius"]),
    ("Bank Jatim", ["bank jatim", "jatim"]),
    ("Bank Jateng", ["bank jateng", "jateng"]),
    ("Commonwealth Bank", ["commonwealth"]),
    ("Bank Example", ["bank example"]),
]


def parse_bank(text: str) -> str | None:
    t = norm(text)
    for canonical, aliases in BANKS:
        if _has_any(t, aliases):
            return canonical
    m = re.search(r"\bbank ([a-z]{3,}(?: [a-z]{3,})?)", t)
    if m and m.group(1).split()[0] not in {"mana", "apa", "lain", "yang", "itu", "ini", "swasta", "pemerintah", "which"}:
        return "Bank " + m.group(1).title()
    return None


# --------------------------------------------------------------------------- interest type / mortgage status


def parse_interest_type(text: str) -> InterestType | None:
    t = norm(text)
    fixed = _has_any(t, ["fixed", "fix", "tetap", "flat"])
    floating = _has_any(t, ["floating", "float", "mengambang", "variable", "variabel"])
    if fixed and floating:
        if _has_any(t, ["masih fixed", "masih fix", "still fixed", "masih tetap", "currently fixed"]):
            return InterestType.FIXED
        if _has_any(t, ["sudah floating", "udah floating", "already floating", "sekarang floating", "now floating",
                        "sudah masuk floating", "now it's floating", "sudah float"]):
            return InterestType.FLOATING
        return InterestType.MIXED
    if fixed:
        return InterestType.FIXED
    if floating:
        return InterestType.FLOATING
    return None


PAID_OFF_PHRASES = ["sudah lunas", "udah lunas", "lunas", "paid off", "paid it off", "fully paid", "already paid",
                    "sudah selesai", "sudah beres", "done paying", "finished paying"]
NO_MORTGAGE_PHRASES = ["tidak punya kpr", "nggak punya kpr", "gak punya kpr", "tidak ada kpr", "nggak ada kpr",
                       "gak ada kpr", "belum punya kpr", "belum ada kpr", "tidak punya", "nggak punya", "gak punya",
                       "no mortgage", "don't have a mortgage", "dont have a mortgage", "i rent", "ngontrak",
                       "kontrak", "sewa", "beli cash", "bought it cash", "paid cash", "tunai", "tidak ada",
                       "nggak ada", "gak ada", "don't have one", "dont have one", "no i don't", "no, i don't"]
ACTIVE_PHRASES = ["masih ada", "masih punya", "masih jalan", "masih berjalan", "masih nyicil", "masih cicil",
                  "masih kpr", "ada kpr", "punya kpr", "iya masih", "ya masih", "still have", "i do", "yes i do",
                  "still paying", "have a mortgage", "i have one", "yes, i do", "ada", "punya"]


def parse_mortgage_status(text: str) -> MortgageStatus | None:
    t = norm(text)
    i = detect_intents(t)
    if _has_any(t, PAID_OFF_PHRASES):
        return MortgageStatus.MORTGAGE_PAID_OFF
    if _has_any(t, NO_MORTGAGE_PHRASES):
        return MortgageStatus.NO_ACTIVE_MORTGAGE
    if _has_any(t, ACTIVE_PHRASES):
        return MortgageStatus.ACTIVE_MORTGAGE
    if i.declined:
        return MortgageStatus.DECLINED_TO_ANSWER
    if i.unknown:
        return MortgageStatus.UNCERTAIN
    yn = yes_no(t)
    if yn is True:
        return MortgageStatus.ACTIVE_MORTGAGE
    if yn is False:
        return MortgageStatus.NO_ACTIVE_MORTGAGE
    return None


# --------------------------------------------------------------------------- interest level

NOT_INTERESTED_PHRASES = ["tidak tertarik", "nggak tertarik", "ngga tertarik", "gak tertarik", "ga tertarik",
                          "kurang tertarik", "belum tertarik", "tidak, terima kasih", "tidak terima kasih",
                          "nggak, makasih", "gak usah", "ga usah", "tidak usah", "nggak usah", "tidak perlu",
                          "nggak perlu", "gak perlu", "not interested", "no thanks", "no thank you", "no, thank you",
                          "not for me", "i'm good", "im good", "not now", "tidak mau", "nggak mau", "gak mau",
                          "ga mau", "ogah", "sudah cukup", "sudah nyaman", "i'll pass", "pass", "no need"]
HIGHLY_PHRASES = ["sangat tertarik", "tertarik sekali", "tertarik banget", "pasti mau", "mau banget",
                  "saya mau", "aku mau", "mau dong", "boleh banget", "very interested", "definitely",
                  "absolutely", "yes please", "sign me up", "i'd love", "i would love", "count me in",
                  "really interested", "definitely interested", "of course i'm interested", "segera"]
MAYBE_PHRASES = ["mungkin", "tergantung", "lihat dulu", "liat dulu", "pikir-pikir", "pikir pikir", "dipikirkan",
                 "pertimbangkan", "maybe", "depends", "perhaps", "possibly", "not sure", "might be", "could be",
                 "kurang yakin", "belum tahu", "belum tau", "we'll see", "it depends", "boleh juga dipertimbangkan"]
INTERESTED_PHRASES = ["menarik", "tertarik", "boleh", "interested", "sounds good", "sounds interesting",
                      "that's interesting", "thats interesting", "good idea", "ok juga", "oke juga", "mau",
                      "i'm interested", "im interested", "why not", "yes", "ya", "iya", "bisa", "sure", "okay"]
MORE_INFO_PHRASES = ["jelaskan", "dijelaskan", "maksudnya", "gimana caranya", "bagaimana caranya", "info dulu",
                     "informasi dulu", "kirim info", "kirim informasi", "detailnya", "how does it work",
                     "tell me more", "more information", "more info", "explain", "what do you mean", "what's the catch",
                     "syaratnya apa", "biayanya", "what are the fees", "requirements"]


# Unambiguous statements of disinterest, honoured at any stage of the conversation. (Plain "no thanks"
# is excluded: during a data question it usually means "I'd rather not say".)
EXPLICIT_NOT_INTERESTED = ["tidak tertarik", "nggak tertarik", "ngga tertarik", "gak tertarik", "ga tertarik",
                           "enggak tertarik", "kurang tertarik", "belum tertarik", "not interested",
                           "not for me", "i'll pass", "no interest"]


EMPHASIS_IF = ["apalagi kalau", "apalagi jika", "terutama kalau", "terutama jika", "especially if",
               "particularly if", "even more if", "kalau begitu", "kalau gitu", "kalo gitu", "if that's the case",
               "if so"]


def classify_interest(text: str) -> CustomerInterest | None:
    raw = norm(text)
    t = strip_question_tag(raw)
    if not t:
        return None
    if t != raw and not _has_any(t, ["tertarik", "interested"]):
        return None  # a question back to the agent ("bisa tidak?"), not an answer
    if _has_any(t, NOT_INTERESTED_PHRASES) and not _has_any(t, ["kalau", "if", "asal", "as long as"]):
        return CustomerInterest.NOT_INTERESTED
    if _has_any(t, HIGHLY_PHRASES):
        return CustomerInterest.HIGHLY_INTERESTED
    # conditional acceptance: "kalau cicilannya bisa lebih ringan, saya mau"
    # ("apalagi kalau" / "especially if" is emphasis, not a condition)
    conditional = _has_any(t, ["kalau", "if", "asal", "as long as"]) and not _has_any(t, EMPHASIS_IF)
    if conditional and _has_any(t, ["mau", "want", "would", "tertarik", "interested", "in"]):
        if _has_any(t, ["tidak mau", "nggak mau", "gak mau", "not interested"]):
            return CustomerInterest.MAYBE
        if _has_any(t, ["mau", "i'm in", "im in", "i'd do it", "i would"]) and not _has_any(t, MAYBE_PHRASES):
            return CustomerInterest.HIGHLY_INTERESTED
        return CustomerInterest.MAYBE
    if _has_any(t, MAYBE_PHRASES):
        return CustomerInterest.MAYBE
    if _has_any(t, INTERESTED_PHRASES):
        return CustomerInterest.INTERESTED
    if _has_any(t, MORE_INFO_PHRASES):
        return CustomerInterest.NEEDS_MORE_INFORMATION
    yn = yes_no(t)
    if yn is True:
        return CustomerInterest.INTERESTED
    if yn is False:
        return CustomerInterest.NOT_INTERESTED
    return None


def motivation(text: str) -> tuple[bool, bool]:
    """(mentions lower installments, mentions lower interest rate)."""
    t = norm(text)
    inst = bool(_has_any(t, ["cicilan", "cicilannya", "angsuran", "installment", "installments", "monthly payment",
                             "bayaran bulanan", "per bulan"]))
    rate = bool(_has_any(t, ["bunga", "bunganya", "suku bunga", "interest", "rate", "ratenya"]))
    return inst, rate


# --------------------------------------------------------------------------- callback time

WEEKDAYS = {
    "senin": 0, "selasa": 1, "rabu": 2, "kamis": 3, "jumat": 4, "jum'at": 4, "sabtu": 5, "minggu": 6, "ahad": 6,
    "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3, "friday": 4, "saturday": 5, "sunday": 6,
}
PART_OF_DAY = {"pagi": 9, "siang": 13, "sore": 16, "malam": 19, "morning": 9, "afternoon": 14, "evening": 18,
               "noon": 12, "lunch": 12}


def parse_callback_time(text: str, reference: datetime, tz_name: str = "Asia/Jakarta") -> datetime | None:
    """Resolve a spoken callback time to an aware datetime in tz_name. None if no time cue."""
    tz = ZoneInfo(tz_name)
    ref = reference.astimezone(tz)
    t = _words_to_number(text)
    day_offset: int | None = None
    if re.search(r"\b(lusa|day after tomorrow)\b", t):
        day_offset = 2
    elif re.search(r"\b(besok|besoknya|tomorrow)\b", t):
        day_offset = 1
    elif re.search(r"\b(hari ini|nanti|today|later today|this afternoon|this evening|tonight)\b", t):
        day_offset = 0
    elif re.search(r"\b(minggu depan|next week)\b", t):
        day_offset = 7 - ref.weekday()  # next Monday
    else:
        for name, wd in WEEKDAYS.items():
            if re.search(r"\b" + re.escape(name) + r"\b", t) and not (name == "minggu" and "minggu depan" in t):
                delta = (wd - ref.weekday()) % 7
                day_offset = delta or 7
                break

    hour: int | None = None
    minute = 0
    m = re.search(r"\b(\d{1,2})(?:[.:](\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)", t)
    if m:
        hour = int(m.group(1)) % 12
        minute = int(m.group(2) or 0)
        if m.group(3).startswith("p"):
            hour += 12
    else:
        m = re.search(r"\b(?:jam|pukul|pkl|at|around|sekitar jam)\s*(\d{1,2})(?:[.:](\d{2}))?", t)
        if m:
            hour = int(m.group(1))
            minute = int(m.group(2) or 0)
            pod = re.search(r"\b(pagi|siang|sore|malam|morning|afternoon|evening)\b", t[m.end():m.end() + 20] + " " + t)
            if pod:
                p = pod.group(1)
                if p in ("siang",) and hour <= 5:
                    hour += 12
                elif p in ("sore", "malam", "afternoon", "evening") and hour < 12:
                    hour += 12
            elif hour < 7:  # "jam 2" with no qualifier during business context = 14:00
                hour += 12
    if hour is None:
        pod = re.search(r"\b(pagi|siang|sore|malam|morning|afternoon|evening|noon)\b", t)
        if pod:
            hour = PART_OF_DAY[pod.group(1)]
    if hour is None and day_offset is None:
        return None
    if hour is None:
        hour = 10
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    base_day = ref.date() + timedelta(days=day_offset or 0)
    result = datetime.combine(base_day, time(hour, minute), tzinfo=tz)
    if day_offset is None and result <= ref:
        result += timedelta(days=1)
    if result <= ref:
        result = ref + timedelta(hours=2)
    return result
