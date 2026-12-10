"""Romanize Indic transcripts into the casual Latin spelling people type in chats and captions.

Tenglish = Telugu written in English letters ("meeru ela unnaru?"). Whisper transcribes Telugu speech in Telugu
script; we convert word by word so every word keeps its timestamp. The spelling follows common usage rather than a
strict scheme: long vowels double (aa, ee, oo), a final long "aa" shortens ("chaala"), anusvara becomes m/n by the
next letter.
"""
from __future__ import annotations

import re

# independent vowels
_TE_VOWELS = {
    "అ": "a", "ఆ": "aa", "ఇ": "i", "ఈ": "ee", "ఉ": "u", "ఊ": "oo", "ఋ": "ru", "ౠ": "roo",
    "ఌ": "lu", "ఎ": "e", "ఏ": "e", "ఐ": "ai", "ఒ": "o", "ఓ": "o", "ఔ": "au",
}
# consonants (without their inherent "a")
_TE_CONS = {
    "క": "k", "ఖ": "kh", "గ": "g", "ఘ": "gh", "ఙ": "ng",
    "చ": "ch", "ఛ": "chh", "జ": "j", "ఝ": "jh", "ఞ": "ny",
    "ట": "t", "ఠ": "th", "డ": "d", "ఢ": "dh", "ణ": "n",
    "త": "t", "థ": "th", "ద": "d", "ధ": "dh", "న": "n",
    "ప": "p", "ఫ": "ph", "బ": "b", "భ": "bh", "మ": "m",
    "య": "y", "ర": "r", "ఱ": "r", "ల": "l", "ళ": "l", "ఴ": "zh", "వ": "v",
    "శ": "sh", "ష": "sh", "స": "s", "హ": "h", "ౘ": "ts", "ౙ": "dz",
}
# dependent vowel signs
_TE_SIGNS = {
    "ా": "aa", "ి": "i", "ీ": "ee", "ు": "u", "ూ": "oo", "ృ": "ru", "ౄ": "roo",
    "ె": "e", "ే": "e", "ై": "ai", "ొ": "o", "ో": "o", "ౌ": "au", "ౢ": "lu",
}
_VIRAMA = "్"
_ANUSVARA, _VISARGA, _CANDRA = "ం", "ః", "ఁ"
_LABIAL = ("p", "b", "m", "ph", "bh")
_TE_DIGITS = {chr(0x0C66 + i): str(i) for i in range(10)}
_TE_RE = re.compile(r"[ఀ-౿]")


def has_telugu(text: str) -> bool:
    return bool(_TE_RE.search(text))


def telugu_to_latin(word: str) -> str:
    """One word (or any text) from Telugu script to casual Latin letters; other characters pass through."""
    out: list[str] = []
    chars = list(word)
    i = 0
    while i < len(chars):
        c = chars[i]
        nxt = chars[i + 1] if i + 1 < len(chars) else ""
        if c in _TE_CONS:
            out.append(_TE_CONS[c])
            if nxt == _VIRAMA:
                i += 2
                continue
            if nxt in _TE_SIGNS:
                out.append(_TE_SIGNS[nxt])
                i += 2
                continue
            out.append("a")
        elif c in _TE_VOWELS:
            out.append(_TE_VOWELS[c])
        elif c in _TE_SIGNS:  # stray sign
            out.append(_TE_SIGNS[c])
        elif c == _ANUSVARA:
            # m before p/b/m and at the end of a word ("kosam"), n elsewhere ("manchi", "baagundi")
            rest = telugu_to_latin("".join(chars[i + 1:i + 2])) if i + 1 < len(chars) else ""
            out.append("m" if not rest or rest.startswith(_LABIAL) or not rest[0].isalpha() else "n")
        elif c == _VISARGA:
            out.append("h")
        elif c == _CANDRA:
            out.append("n")
        elif c == _VIRAMA:
            pass
        elif c in _TE_DIGITS:
            out.append(_TE_DIGITS[c])
        else:
            out.append(c)
        i += 1
    s = "".join(out)
    # casual spelling, the way Tenglish is typed: long "aa" written short ("chaalaa" -> "chala",
    # "chestunnaanu" -> "chestunnanu") and "chch" as "ch" ("kachchitanga" -> "kachitanga")
    return s.replace("aa", "a").replace("chch", "ch")


# language codes the panel can ask for: "<base>-Latn" means transcribe in <base> and write it in English letters
ROMANIZERS = {"te": telugu_to_latin}


def split_lang(language: str | None) -> tuple[str | None, bool]:
    """("te", True) for "te-Latn"; ("en", False) for "en"; (None, False) for auto."""
    if not language or language == "auto":
        return None, False
    if language.endswith("-Latn"):
        return language[:-5], True
    return language, False


_FOREIGN = re.compile(r"[^\u0000-\u024F\u2000-\u206F\u0C00-\u0C7F]")  # not Latin, punctuation or Telugu


def romanize_words(words: list[dict], base: str) -> list[dict]:
    """Romanize each word; characters from other scripts (model noise on unclear audio) are dropped, and words left
    with no letters are removed."""
    fn = ROMANIZERS.get(base)
    if not fn:
        return words
    out = []
    for w in words:
        t = _FOREIGN.sub("", w["text"]) if base == "te" else w["text"]
        if base == "te" and has_telugu(t):
            t = tenglish_word(t)  # English loanwords back in English, the rest romanized
        if not re.search(r"\w", t):
            continue
        out.append(w if t == w["text"] else dict(w, text=t))
    return out


# ---------------------------------------------------------------- English loanwords in Telugu script
# Spoken Telugu borrows English words ("five years", "work", "restaurant"); Telugu script spells them by sound, and a
# plain romanization gives "phaiv iyars". English loanwords nearly always end on a bare consonant (virama) or a long
# ee / ai, which native Telugu words almost never do: those words are matched by sound against a frequency-ranked
# English word list and written in English.
from difflib import SequenceMatcher  # noqa: E402
from functools import lru_cache  # noqa: E402
from pathlib import Path  # noqa: E402

_SUFFIXES = [("లో", "lo"), ("కి", "ki"), ("కు", "ku"), ("ని", "ni"), ("ను", "nu"), ("తో", "tho"), ("లు", "lu"),
             ("గా", "ga"), ("దే", "de")]
_EXTRA_WORDS = ["speciality", "specialty", "biryani", "okay", "ok", "yes", "no", "sir", "madam", "bro", "video",
                "phone", "channel", "subscribe", "like", "share", "comment", "please", "sorry", "thanks", "thank"]


def _hunspell_words() -> set[str] | None:
    """Base words from an installed en_US Hunspell dictionary (Adobe apps ship one), or None."""
    import glob
    for pat in (r"C:\Program Files\Adobe\*\**\AdobeHunspellPlugin\Dictionaries\en_US\en_US.dic",
                "/Applications/Adobe*/**/AdobeHunspellPlugin*/**/en_US/en_US.dic"):
        for f in glob.glob(pat, recursive=True):
            if "Medical" in f:
                continue
            try:
                lines = Path(f).read_text("utf-8", errors="ignore").splitlines()[1:]
            except OSError:
                continue
            return {ln.split("/")[0].strip().lower() for ln in lines if ln and ln[0].isalpha()}
    return None


def _is_word(w: str, dic: set[str] | None) -> bool:
    if dic is None:
        return True
    if w in dic:
        return True
    for pre in ("re", "un", "dis", "pre", "in", "over", "out", "mis"):  # Hunspell keeps prefixes as rules
        if w.startswith(pre) and len(w) - len(pre) >= 3 and _is_word(w[len(pre):], dic):
            return True
    for suf, add in (("ies", "y"), ("es", ""), ("s", ""), ("ed", ""), ("ed", "e"), ("d", ""), ("ing", ""),
                     ("ing", "e"), ("er", ""), ("ers", "")):
        if w.endswith(suf) and (w[: -len(suf)] + add) in dic:
            return True
    return False


@lru_cache(maxsize=1)
def _english() -> dict[str, list[tuple[int, str]]]:
    """phonetic skeleton -> [(rank, word)], most frequent first. Only real English words (word fragments and
    foreign tokens in the frequency list are dropped when a dictionary is available)."""
    p = Path(__file__).with_name("data") / "english_words.txt"
    dic = _hunspell_words()
    words = _EXTRA_WORDS + [w for w in (p.read_text("utf-8").split() if p.exists() else []) if _is_word(w, dic)]
    idx: dict[str, list[tuple[int, str]]] = {}
    for rank, w in enumerate(words):
        if len(w) < 2 or not re.search(r"[aeiouy]", w):
            continue
        idx.setdefault(_eng_key(w), []).append((rank, w))
    return idx


def _eng_say(w: str) -> str:
    """Rough Indian-English pronunciation of an English word, in the same casual spelling as the romanizer."""
    w = w.lower()
    w = re.sub(r"(t|s)ion", "shan", w)
    w = re.sub(r"ci(?=[aeiou])", "sh", w)
    w = re.sub(r"([aeiou])([b-df-hj-np-tv-z])le$", r"\1\2il", w)  # title -> titil (then magic-e below)
    w = re.sub(r"i([b-df-hj-np-tv-z])(e|il)$", r"Y\1\2", w)  # five, title, time (Y = long i)
    w = re.sub(r"a([b-df-hj-np-tv-z])e$", r"e\1", w)  # name, make
    w = re.sub(r"o([b-df-hj-np-tv-z])e$", r"o\1", w)  # phone
    w = re.sub(r"u([b-df-hj-np-tv-z])e$", r"yu\1", w)  # tube
    w = re.sub(r"a([b-df-hj-np-tv-z])io$", r"e\1io", w)  # radio -> redio
    w = re.sub(r"[ie]o$", "iyo", w)  # video -> vidiyo, radio -> rediyo
    if re.fullmatch(r"[^aeiou]+y", w):  # try, fry, my
        w = w[:-1] + "Y"
    w = w.replace("ear", "iyar")  # year, clear
    for a, b in (("ph", "f"), ("ck", "k"), ("qu", "kv"), ("x", "ks"), ("igh", "Y"), ("gh", ""), ("ee", "i"),
                 ("ea", "i"), ("oo", "u"), ("au", "a"), ("ou", "au"), ("ow", "au"), ("ay", "e"), ("ai", "e"), ("oi", "ay"),
                 ("w", "v"), ("z", "j")):
        w = w.replace(a, b)
    w = re.sub(r"c(?=[eiy])", "s", w).replace("c", "k")
    w = re.sub(r"g(?=[eiy])", "j", w)  # charges -> charjes, page -> paje
    w = re.sub(r"y$", "i", w)
    w = re.sub(r"(?<=[b-df-hj-np-tv-z])o(?=[b-df-hj-np-tv-z])", "a", w)  # top -> tap, doctor -> daktar
    w = re.sub(r"(?<=[b-df-hj-np-tv-z])u(?=[b-df-hj-np-tv-z]{2})", "a", w)  # number -> namber, bus stays
    w = re.sub(r"er$|or$", "ar", w)
    w = re.sub(r"e$", "", w)
    return _squash(w.replace("Y", "ay"))


def _squash(s: str) -> str:
    return re.sub(r"(.)\1+", r"\1", s)


def _eng_key(w: str) -> str:
    w = w.lower()
    w = re.sub(r"^kn", "n", w)
    w = re.sub(r"^wr", "r", w)
    w = re.sub(r"(t|s)ion", "shn", w)
    w = re.sub(r"ci(?=[aeiou])", "sh", w)
    for a, b in (("ph", "f"), ("ck", "k"), ("qu", "kv"), ("x", "ks"), ("gh", ""), ("th", "t"), ("sh", "S"),
                 ("ch", "C"), ("w", "v"), ("z", "s"), ("q", "k")):
        w = w.replace(a, b)
    w = re.sub(r"c(?=[eiy])", "s", w).replace("c", "k")
    w = re.sub(r"g(?=[eiy])", "j", w)  # charges -> charjes, page -> paje
    w = (w[0] + re.sub(r"y", "", w[1:])) if w else w  # y is a vowel except at the start
    return _squash(re.sub(r"[aeiou]", "", w))


def _roman_key(r: str) -> str:
    r = r.lower()
    for a, b in (("chh", "C"), ("ch", "C"), ("sh", "S"), ("ph", "f"), ("th", "t"), ("dh", "d"), ("kh", "k"),
                 ("gh", "g"), ("bh", "b"), ("jh", "j"), ("w", "v"), ("z", "s")):
        r = r.replace(a, b)
    r = re.sub(r"^i(?=y)", "", r)
    return _squash(re.sub(r"[aeiou]", "", r))


def _cv(s: str) -> str:
    return re.sub(r"[aeiouy]+", "V", re.sub(r"[^aeiouy]+", "C", s))


def _norm_vowels(r: str) -> str:
    r = r.lower()
    for a, b in (("ph", "f"), ("w", "v"), ("aa", "a"), ("ee", "i"), ("oo", "u"), ("ai", "ay")):
        r = r.replace(a, b)
    return _squash(r)


def english_for(roman: str, need: float = 0.5) -> str | None:
    """The English word a romanized Telugu-script loanword stands for, or None."""
    key = _roman_key(roman)
    if len(key) < 2:
        return None
    best = None
    for rank, w in _english().get(key, [])[:60]:
        a, b = _norm_vowels(roman), _norm_vowels(_eng_say(w))
        score = SequenceMatcher(None, a, b).ratio() - rank / 400000
        if _cv(a) == _cv(b):  # same consonant / vowel rhythm ("restaarent" ~ restaurant, not restraint)
            score += 0.15
        if best is None or score > best[0]:
            best = (score, w)
    return best[1] if best and best[0] >= need else None


def _loan_candidate(te: str) -> float | None:
    """How sure a match must be for this Telugu word to be taken as English (None: not a loanword shape).
    Ending on a bare consonant is the strong sign; long ee / ai / oo and "-o" endings also occur in Telugu words,
    so those need a closer match."""
    if te.endswith(_VIRAMA):
        return 0.5
    if len(te) >= 3 and te[-1] in ("ీ", "ై", "ూ"):
        return 0.6
    return None


# English words ending in "-o" (Telugu words often end in -o too, so only these are matched)
_O_WORDS = ["video", "audio", "radio", "photo", "logo", "studio", "hello", "zero", "auto", "metro", "piano", "demo",
            "promo", "combo", "memo", "solo", "turbo", "veto", "volcano", "potato", "tomato", "mango", "disco",
            "jumbo", "tempo", "ego", "logo", "pro", "intro", "outro", "mojo", "radio", "portfolio", "scenario"]


def _o_word(roman: str) -> str | None:
    r = _norm_vowels(roman)
    if len(r) < 4:
        return None
    best = max(((SequenceMatcher(None, r, _norm_vowels(_eng_say(w))).ratio(), w) for w in _O_WORDS
                if _norm_vowels(_eng_say(w))[:1] == r[:1]), default=(0.0, ""))
    return best[1] if best[0] >= 0.8 else None


def tenglish_word(te: str) -> str:
    """Telugu-script word -> Tenglish: English loanwords in English spelling, the rest romanized."""
    te = te.strip()
    core = te.rstrip(".,!?;:")
    tail = te[len(core):]
    for ts, rs in _SUFFIXES:  # "మూవీస్లో" -> "movies lo"
        stem = core[: -len(ts)]
        need = _loan_candidate(stem) if core.endswith(ts) and len(stem) >= 2 else None
        if need is not None:
            eng = english_for(telugu_to_latin(stem), need)
            if eng:
                return f"{eng} {rs}{tail}"
    if core.endswith("ో") and len(core) >= 3:
        eng = _o_word(telugu_to_latin(core))
        if eng:
            return eng + tail
    need = _loan_candidate(core)
    if need is not None:
        eng = english_for(telugu_to_latin(core), need)
        if eng:
            return eng + tail
    return telugu_to_latin(te)


# ---------------------------------------------------------------- custom words (names, brands, dishes)
# Speech models cannot know names ("Sunrise", "Alex") or brand / dish names; editors type them once and every
# romanized word (or pair of words) that sounds like one is replaced, keeping Telugu case endings ("sunriselo" ->
# "Sunrise lo").
_TE_ENDINGS = ("lo", "ki", "ku", "ni", "nu", "tho", "lu", "ga", "de", "kosam")


def _sound(s: str) -> str:
    return _norm_vowels(re.sub(r"[^a-z]", "", s.lower()).replace("dh", "d").replace("th", "t").replace("kh", "k")
                        .replace("bh", "b").replace("gh", "g").replace("q", "k").replace("c", "k"))


def _like(a: str, b: str) -> float:
    sa, sb = _sound(a), _sound(b)
    if not sa or not sb or sa[0] != sb[0]:  # first sound must agree: keeps short words from drifting
        return 0.0
    return SequenceMatcher(None, sa, sb).ratio()


def apply_custom_words(words: list[dict], vocab: list[str], need: float = 0.72) -> list[dict]:
    """Replace words (or two-word runs) that sound like an entry of `vocab`. Multi-word entries ("home delivery")
    match runs of the same length. Timing of merged words spans the run."""
    terms = [v.strip() for v in vocab if v and v.strip()]
    if not terms:
        return words
    out: list[dict] = []
    i = 0
    while i < len(words):
        done = False
        for n in (3, 2, 1):  # longest run first
            if i + n > len(words):
                continue
            run = words[i:i + n]
            joined = "".join(w["text"] for w in run)
            for t in terms:
                tw = len(t.split())
                if n not in (tw, tw + 1) and not (n == 1 and tw == 1):
                    continue
                cand, tail = joined, ""
                for e in _TE_ENDINGS:  # "sunriselo" -> "sunrise" + "lo"
                    if _sound(joined).endswith(_sound(e)) and not _sound(t).endswith(_sound(e)) \
                            and _like(joined[: -len(e)], t) > _like(joined, t):
                        cand, tail = joined[: -len(e)], e
                        break
                # a split word merged into a shorter term must be a much closer match ("sun rise" -> Sunrise)
                bar = need if n <= tw else max(need, 0.86)
                if len(_sound(t)) >= 3 and _like(cand, t) >= bar:
                    out.append({**run[0], "text": t + (" " + tail if tail else ""), "end": run[-1]["end"]})
                    i += n
                    done = True
                    break
            if done:
                break
        if not done:
            out.append(words[i])
            i += 1
    return out
