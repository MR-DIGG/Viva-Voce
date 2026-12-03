"""Turn book text into what a narrator would actually say.

Voices read what they are given literally, so "Dr. Watson" can come out as
"D R" plus a sentence pause, "Ch. XII" as "C H, X I I", and "1984" as "one
thousand nine hundred eighty-four". ``for_speech`` rewrites one chunk of text
just before it is spoken:

* titles and common abbreviations      Dr. → Doctor, St. Paul → Saint Paul, Baker St. → Baker Street
* chapter words and Roman numerals     Ch. XII → Chapter 12, Henry VIII → Henry the Eighth
* numbers, money, percentages          1,250 → one thousand two hundred fifty, $3.50, 40%
* years, decades, dates, times         1984, the 1920s, 4th July, 3:30 p.m.
* shouty all-capitals headings         CHAPTER ONE → Chapter One
* the reader's own name list           "Hermione" → "Her-my-oh-nee"

The on-screen text is never changed: only the audio. Everything here is plain
Python, so it works for every voice engine.
"""

from __future__ import annotations

import re

# --------------------------------------------------------------------------- numbers

_ONES = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
         "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen",
         "nineteen"]
_TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
_SCALES = [(10 ** 12, "trillion"), (10 ** 9, "billion"), (10 ** 6, "million"), (1000, "thousand")]
_ORD_IRREGULAR = {"one": "first", "two": "second", "three": "third", "five": "fifth", "eight": "eighth",
                  "nine": "ninth", "twelve": "twelfth"}


def _under_100(n: int) -> str:
    if n < 20:
        return _ONES[n]
    t, o = divmod(n, 10)
    return _TENS[t] + (f"-{_ONES[o]}" if o else "")


def _under_1000(n: int) -> str:
    h, r = divmod(n, 100)
    if not h:
        return _under_100(r)
    return f"{_ONES[h]} hundred" + (f" {_under_100(r)}" if r else "")


def number_words(n: int) -> str:
    """12345 -> 'twelve thousand three hundred forty-five'."""
    if n < 0:
        return "minus " + number_words(-n)
    if n < 1000:
        return _under_1000(n)
    for value, name in _SCALES:
        if n >= value:
            q, r = divmod(n, value)
            rest = ""
            if r:
                rest = (" " + number_words(r)) if r >= 100 else (" and " + _under_100(r))
            return f"{number_words(q)} {name}{rest}"
    return str(n)  # pragma: no cover


def ordinal_words(n: int) -> str:
    """21 -> 'twenty-first'."""
    words = number_words(n)
    head, sep, last = words.rpartition("-") if "-" in words.split(" ")[-1] else words.rpartition(" ")
    if last in _ORD_IRREGULAR:
        last = _ORD_IRREGULAR[last]
    elif last.endswith("y"):
        last = last[:-1] + "ieth"
    else:
        last += "th"
    return f"{head}{sep}{last}"


def year_words(n: int) -> str:
    """1984 -> 'nineteen eighty-four', 1900 -> 'nineteen hundred', 2005 -> 'two thousand five'."""
    if 2000 <= n <= 2009:
        return number_words(n)
    if n % 1000 == 0 or n < 1000 or n > 9999:
        return number_words(n)
    hi, lo = divmod(n, 100)
    if lo == 0:
        return f"{_under_100(hi)} hundred"
    if lo < 10:
        return f"{_under_100(hi)} oh {_ONES[lo]}"
    return f"{_under_100(hi)} {_under_100(lo)}"


def _plural(words: str) -> str:
    """'nineteen twenty' -> 'nineteen twenties'."""
    if words.endswith("y"):
        return words[:-1] + "ies"
    if words.endswith("x"):
        return words + "es"
    return words + "s"


def _digits(s: str) -> str:
    return " ".join(_ONES[int(c)] for c in s)


# --------------------------------------------------------------------------- roman numerals

_ROMAN = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}
_ROMAN_RE = r"(?=[MDCLXVI])M{0,3}(?:CM|CD|D?C{0,3})(?:XC|XL|L?X{0,3})(?:IX|IV|V?I{0,3})"


def roman_value(s: str) -> int | None:
    s = s.upper()
    if not s or not re.fullmatch(_ROMAN_RE, s):
        return None
    total = 0
    for a, b in zip(s, s[1:] + " "):
        v = _ROMAN[a]
        total += -v if b != " " and _ROMAN[b] > v else v
    return total


# --------------------------------------------------------------------------- abbreviations

# Always the same, wherever they appear. (written, spoken) — matched as whole words.
_ABBREV = [
    ("Mr.", "Mister"), ("Mrs.", "Missus"), ("Ms.", "Miz"), ("Messrs.", "Messieurs"),
    ("Prof.", "Professor"), ("Rev.", "Reverend"), ("Revd.", "Reverend"), ("Fr.", "Father"),
    ("Capt.", "Captain"), ("Col.", "Colonel"), ("Gen.", "General"), ("Lt.", "Lieutenant"),
    ("Sgt.", "Sergeant"), ("Cpl.", "Corporal"), ("Maj.", "Major"), ("Adm.", "Admiral"),
    ("Cmdr.", "Commander"), ("Gov.", "Governor"), ("Sen.", "Senator"), ("Rep.", "Representative"),
    ("Pres.", "President"), ("Hon.", "Honourable"), ("Supt.", "Superintendent"),
    ("Insp.", "Inspector"), ("Det.", "Detective"), ("Jr.", "Junior"), ("Sr.", "Senior"),
    ("Mt.", "Mount"), ("Ft.", "Fort"), ("Ave.", "Avenue"), ("Rd.", "Road"), ("Blvd.", "Boulevard"),
    ("Ln.", "Lane"), ("Sq.", "Square"), ("Pl.", "Place"),
    ("vs.", "versus"), ("v.", "versus"), ("etc.", "et cetera"), ("e.g.", "for example"),
    ("i.e.", "that is"), ("approx.", "approximately"), ("viz.", "namely"), ("cf.", "compare"),
    ("Co.", "Company"), ("Corp.", "Corporation"), ("Inc.", "Incorporated"), ("Ltd.", "Limited"),
    ("Bros.", "Brothers"), ("Dept.", "Department"), ("Univ.", "University"),
    ("Jan.", "January"), ("Feb.", "February"), ("Mar.", "March"), ("Apr.", "April"),
    ("Aug.", "August"), ("Sept.", "September"), ("Sep.", "September"), ("Oct.", "October"),
    ("Nov.", "November"), ("Dec.", "December"),
    ("Mon.", "Monday"), ("Tues.", "Tuesday"), ("Wed.", "Wednesday"), ("Thurs.", "Thursday"),
    ("Fri.", "Friday"), ("Sat.", "Saturday"),
    ("a.m.", "A M"), ("p.m.", "P M"), ("A.M.", "A M"), ("P.M.", "P M"),
    ("A.D.", "A D"), ("B.C.", "B C"), ("U.S.", "U S"), ("U.K.", "U K"),
]
_UNITS = {"ft": "feet", "in": "inches", "lb": "pounds", "lbs": "pounds", "oz": "ounces", "mi": "miles",
          "km": "kilometres", "kg": "kilograms", "cm": "centimetres", "mm": "millimetres",
          "mph": "miles per hour", "kph": "kilometres per hour"}
# Before a number: "Ch. 3", "No. 5", "p. 12", "Vol. II"
_BEFORE_NUMBER = {"ch": "chapter", "chap": "chapter", "no": "number", "nos": "numbers",
                  "vol": "volume", "vols": "volumes", "p": "page", "pp": "pages", "pg": "page",
                  "fig": "figure", "figs": "figures", "pt": "part", "art": "article",
                  "sec": "section", "sect": "section", "para": "paragraph", "ed": "edition",
                  "bk": "book", "ex": "example", "eq": "equation", "op": "opus"}
# Words after which a Roman numeral is a plain number: "Chapter XII" -> "Chapter 12"
_NUMBERED = ("chapter", "book", "part", "volume", "act", "scene", "canto", "section", "appendix",
             "lesson", "letter", "stave", "psalm", "article", "phase", "episode", "round", "level",
             "number", "world war", "fig", "figure", "table", "plate", "vol", "ch", "chap", "pt", "bk")
# Names before a Roman numeral that is a regnal number: "Henry VIII" -> "Henry the Eighth"
_NOT_REGNAL = set("""I A AN THE AND OR OF IN ON AT TO BY FOR IS IT AS SO THEN THUS BUT YES NO NOW WHAT WHERE
WHEN WHY HOW HERE THERE WHO ONLY SAID SAYS AM CAN MAY SHALL WILL MUST DID DO DOES HAVE HAD WAS WERE IF THAT THIS
COULD WOULD SHOULD MIGHT TOO ALSO AGAIN WELL OH AH CHAPTER BOOK PART ACT SCENE ME YOU HE SHE WE THEY""".split())

_CURRENCY = {"$": ("dollar", "dollars", "cent", "cents"), "£": ("pound", "pounds", "penny", "pence"),
             "€": ("euro", "euros", "cent", "cents"), "¥": ("yen", "yen", "", "")}
_SCALE_WORDS = {"k": "thousand", "m": "million", "bn": "billion", "b": "billion",
                "thousand": "thousand", "million": "million", "billion": "billion", "trillion": "trillion"}


def _abbrev_regex():
    alts = sorted((re.escape(a) for a, _ in _ABBREV), key=len, reverse=True)
    return re.compile(r"(?<![\w.])(" + "|".join(alts) + r")(?=[\s,;:!?)\]\"'”’]|$)")


_ABBREV_RE = _abbrev_regex()
_ABBREV_MAP = {a: b for a, b in _ABBREV}


def _expand_abbreviations(t: str) -> str:
    # Dr. and St. depend on what's around them.
    t = re.sub(r"\bDr\.(?=\s+[A-Z])", "Doctor", t)
    t = re.sub(r"\b([A-Z][a-z]+) Dr\.", r"\1 Drive", t)
    t = re.sub(r"\bDr\.", "Doctor", t)
    t = re.sub(r"\bSt\.(?=\s+[A-Z])", "Saint", t)
    t = re.sub(r"\b([A-Z][a-z]+) St\.", r"\1 Street", t)
    t = re.sub(r"\bSt\.", "Saint", t)
    t = re.sub(r"\bSts\.(?=\s+[A-Z])", "Saints", t)
    # "Ch. 3", "No. 5", "p. 12", "Vol. IV"
    keys = "|".join(sorted(_BEFORE_NUMBER, key=len, reverse=True))

    def before_number(m):
        word = _BEFORE_NUMBER[m.group(1).lower()]
        if m.group(1)[0].isupper():
            word = word.capitalize()
        return word + " "
    t = re.sub(rf"\b(?i:({keys}))\.\s*(?=\d|(?:[IVXLC]{{2,}}|[VX])\b)", before_number, t)
    # units after a number: "6 ft.", "10 lbs"
    t = re.sub(r"(\d)\s?(ft|in|lbs?|oz|mi|km|kg|cm|mm|mph|kph)\b\.?",
               lambda m: f"{m.group(1)} {_UNITS[m.group(2).lower()]}", t)
    t = re.sub(r"(?<![\w#])#\s?(?=\d)", "number ", t)
    t = _ABBREV_RE.sub(lambda m: _ABBREV_MAP[m.group(1)], t)
    t = re.sub(r"\s&\s", " and ", t)
    return t


# --------------------------------------------------------------------------- numbers in text

_MONTHS = ("January February March April May June July August September October November "
           "December").split()
_MONTH_RE = "|".join(_MONTHS)


_NOT_PLURAL = {"was", "is", "has", "as", "this", "his", "its", "does", "goes", "us", "yes", "thus", "unless",
               "whereas", "towards", "across", "plus", "less"}


def _year_or_number(s: str) -> str:
    n = int(s)
    return year_words(n) if 1000 <= n <= 2099 else number_words(n)


def _money(m) -> str:
    sym, whole, frac, scale = m.group(1), m.group(2).replace(",", ""), m.group(3), m.group(4)
    one, many, sub_one, sub_many = _CURRENCY[sym]
    if scale:
        num = whole + (("." + frac) if frac else "")
        return f"{_plain_number(num)} {_SCALE_WORDS[scale.lower()]} {many}"
    n = int(whole) if whole else 0
    out = f"{number_words(n)} {one if n == 1 else many}" if whole else ""
    if frac and sub_one and int(frac.ljust(2, '0')[:2]):
        c = int(frac.ljust(2, "0")[:2])
        cents = f"{number_words(c)} {sub_one if c == 1 else sub_many}"
        out = f"{out} and {cents}" if out and n else cents
    return out or f"zero {many}"


def _plain_number(s: str) -> str:
    s = s.replace(",", "")
    if "." in s:
        whole, frac = s.split(".", 1)
        return f"{number_words(int(whole or 0))} point {_digits(frac)}"
    return number_words(int(s))


def _numbers(t: str) -> str:
    # money: $5, $3.50, £20, $2.5 million, $10k
    t = re.sub(r"([$£€¥])\s?(\d[\d,]*)?(?:\.(\d+))?(?:\s?(k|m|bn|b|thousand|million|billion|trillion)\b)?",
               lambda m: _money(m) if (m.group(2) or m.group(3)) else m.group(0), t, flags=re.IGNORECASE)
    # percent
    t = re.sub(r"(\d[\d,]*(?:\.\d+)?)\s?%", lambda m: f"{_plain_number(m.group(1))} percent", t)
    # times: 3:30, 10:05, 12:00 (optionally a.m./p.m. which were already spelled 'a m')
    def clock(m):
        h, mi = int(m.group(1)), int(m.group(2))
        if mi == 0:
            return f"{number_words(h)} o'clock" if not m.group(3) else number_words(h)
        return f"{number_words(h)} {('oh ' + _ONES[mi]) if mi < 10 else _under_100(mi)}"
    t = re.sub(r"\b(\d{1,2}):(\d{2})\b(\s?[AP] M\b)?", lambda m: clock(m) + (m.group(3) or ""), t)
    # decades: 1920s, '60s, 60s
    t = re.sub(r"\b(1[1-9]|20)(\d)0s\b", lambda m: _plural(year_words(int(m.group(0)[:4]))), t)
    t = re.sub(r"(?:(?<=\s)|^)['’](\d)0s\b", lambda m: _plural(_TENS[int(m.group(1))]), t)
    # ordinals: 1st 2nd 3rd 21st
    t = re.sub(r"\b(\d+)(st|nd|rd|th)\b", lambda m: ordinal_words(int(m.group(1))), t)
    # dates: "July 4, 1776" / "4 July 1776" / "July 4" -> ordinal day
    t = re.sub(rf"\b({_MONTH_RE})\s+(\d{{1,2}})\b(?!:)",
               lambda m: f"{m.group(1)} {ordinal_words(int(m.group(2)))}", t)
    t = re.sub(rf"\b(\d{{1,2}})\s+({_MONTH_RE})\b",
               lambda m: f"the {ordinal_words(int(m.group(1)))} of {m.group(2)}", t)
    # year ranges: 1914-1918, 1939–45
    def yrange(m):
        a, b = m.group(1), m.group(2)
        if len(b) == 2:
            b = a[:2] + b
        return f"{_year_or_number(a)} to {_year_or_number(b)}"
    t = re.sub(r"\b(1\d\d\d|20\d\d)\s?[-–]\s?(\d{4}|\d{2})\b", yrange, t)
    # other ranges: 10-20 -> ten to twenty (only plain small numbers)
    t = re.sub(r"\b(\d{1,3})\s?–\s?(\d{1,3})\b", lambda m: f"{m.group(1)} to {m.group(2)}", t)
    # simple fractions
    fr = {"1/2": "one half", "1/3": "one third", "2/3": "two thirds", "1/4": "one quarter",
          "3/4": "three quarters", "½": "one half", "¼": "one quarter", "¾": "three quarters"}
    for k, v in fr.items():
        t = re.sub(rf"(?<![\d/]){re.escape(k)}(?![\d/])", v, t)
    # years after "in", "of", "since"... and any lone 4-digit 1100-2099 number not part of a bigger one
    def year(m):
        nxt = (m.group(2) or "").lower()
        if nxt.endswith("s") and nxt not in _NOT_PLURAL:      # "1500 soldiers", "2000 miles"
            return number_words(int(m.group(1))) + m.group(0)[len(m.group(1)):]
        return year_words(int(m.group(1))) + m.group(0)[len(m.group(1)):]
    t = re.sub(r"(?<![\d,.$£€])\b(1\d\d\d|20\d\d)\b(?![,.]\d)(?:\s+([a-z]+))?", year, t)
    # the remaining numbers: 1,250 / 3.14 / 42
    t = re.sub(r"(?<![\w.])\d{1,3}(?:,\d{3})+(?:\.\d+)?\b|(?<![\w.])\d+\.\d+\b|(?<![\w.])\d+\b",
               lambda m: _plain_number(m.group(0)), t)
    return t


def _roman_ok(num: str, single_ok: str = "IVX") -> int | None:
    """Value of a numeral we're confident about: single letters only from ``single_ok``."""
    if len(num) == 1 and num not in single_ok:
        return None
    return roman_value(num)


def _romans(t: str) -> str:
    # "Chapter XII", "Book IV", "World War II", "Part I"
    words = "|".join(sorted((w.replace(" ", r"\s+") for w in _NUMBERED), key=len, reverse=True))

    def numbered(m):
        v = _roman_ok(m.group(3))
        return f"{m.group(1)}{m.group(2)}{v}" if v else m.group(0)
    t = re.sub(rf"\b(?i:({words}))(\.?\s+)({_ROMAN_RE})\b(?!['’]\w)", numbered, t)

    # "Henry VIII", "Louis XIV", "Elizabeth II", "Charles I of England"
    def regnal(m):
        name, num, after = m.group(1), m.group(2), m.group(3) or ""
        if name.upper() in _NOT_REGNAL:
            return m.group(0)
        if num == "I" and not after.strip():
            return m.group(0)
        v = _roman_ok(num, single_ok="IV")
        if not v or v > 40:
            return m.group(0)
        return f"{name} the {ordinal_words(v).capitalize()}{after}"
    t = re.sub(rf"\b([A-Z][a-z]+)\s+({_ROMAN_RE})\b(\s+of\b|\s*[,.;:!?]|\s*$)?", regnal, t)

    # A heading that is just a numeral: "XII." or "IV"
    def lone(m):
        v = _roman_ok(m.group(1), single_ok="VX")
        return number_words(v).capitalize() + "." if v else m.group(0)
    t = re.sub(rf"^\s*({_ROMAN_RE})\s*\.?\s*$", lone, t)
    return t


def _calm_capitals(t: str) -> str:
    """'CHAPTER ONE: THE BOY WHO LIVED' -> 'Chapter One: The Boy Who Lived'.

    Only when most of the text is capitals (a heading or a shouted title), so
    real acronyms in normal sentences ('the FBI', 'NASA') are left alone."""
    letters = [c for c in t if c.isalpha()]
    if len(letters) < 6 or sum(c.isupper() for c in letters) / len(letters) < 0.8:
        return t
    return re.sub(r"[A-Z][A-Z'’]+", lambda m: m.group(0).capitalize() if len(m.group(0)) > 3 or m.group(0) in (
        "THE", "AND", "OF", "TO", "IN", "ON", "AT", "WHO", "WAS", "FOR", "HIS", "HER", "ONE", "TWO", "SIX", "TEN",
        "BOY", "MAN", "OLD", "NEW", "DAY", "WAR", "END", "SEA", "RED", "BUT", "NOT", "ALL", "OUT", "OUR") else m.group(0), t)


def _tidy(t: str) -> str:
    t = re.sub(r"\.{3,}|(?:\.\s){2,}\.", "…", t)
    t = re.sub(r"^\s*(?:[*•·~#=_-]\s*){3,}$", "", t)            # scene-break rows like * * *
    t = re.sub(r"(?<!\w)[_*]{1,2}(?=\S)(.+?)(?<=\S)[_*]{1,2}(?!\w)", r"\1", t)   # *emphasis*
    t = re.sub(r"\[\d+\]|\[citation needed\]", "", t)         # footnote markers
    t = re.sub(r"(?<=\w)\s*-{2,}\s*(?=\w)", " — ", t)          # double hyphen dashes
    t = re.sub(r"\s{2,}", " ", t)
    return t.strip()


# --------------------------------------------------------------------------- the reader's name list

def apply_pronunciations(t: str, names: dict | None) -> str:
    """Replace each written name with how it should be said (whole words, any case)."""
    if not names:
        return t
    items = sorted(((k.strip(), v.strip()) for k, v in names.items() if k and k.strip() and v and v.strip()),
                   key=lambda kv: len(kv[0]), reverse=True)
    for written, said in items:
        t = re.sub(rf"(?<!\w){re.escape(written)}(?=['’]s\b|\W|$)", said, t, flags=re.IGNORECASE)
    return t


# --------------------------------------------------------------------------- public

def for_speech(text: str, names: dict | None = None, heading: bool = False) -> str:
    """The words a narrator would say for ``text`` (one chunk of a book)."""
    t = _tidy(text)
    if not t:
        return t
    t = apply_pronunciations(t, names)
    t = _calm_capitals(t)
    t = _expand_abbreviations(t)
    t = _romans(t)
    t = _numbers(t)
    t = re.sub(r"\s{2,}", " ", t).strip()
    if text.rstrip().endswith(".") and t and t[-1].isalnum():
        t += "."                       # "...on Baker St." keeps its full stop after becoming "Street"
    if heading and t and t[-1] not in ".!?…:;\"'”’)":
        t += "."                       # a heading ends like a statement, not trailing off
    return t
