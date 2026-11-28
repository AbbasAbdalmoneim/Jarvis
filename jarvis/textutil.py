"""Small text helpers: wake-word matching, sentence splitting, TTS cleanup."""
from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher

# ------------------------------------------------------------ wake word
_AR_DIACRITICS = re.compile(r"[ؐ-ًؚ-ٰٟۖ-ۭـ]")
_PUNCT = re.compile(r"[^\w\s]", re.UNICODE)

LATIN_WAKE = "jarvis"
ARABIC_WAKE = "جارفيس"
# common ways Whisper spells it
LATIN_VARIANTS = {"jarvis", "jarviss", "jarvys", "jervis", "jarves", "jarvas", "jarbis", "garvis", "charvis", "jarvi", "jarvice"}
ARABIC_VARIANTS = {"جارفيس", "جارفس", "جرفيس", "جارڤيس", "جارفيز", "غارفيس", "جارفي", "جاريفس", "جارفيث", "شارفيس"}
# polite fillers people put before the name
_FILLERS = {"hey", "hi", "ok", "okay", "yo", "oh", "يا", "اي", "أي", "هاي", "ياخ", "ها", "يلا"}


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text or "").lower()
    text = _AR_DIACRITICS.sub("", text)
    text = text.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا").replace("ى", "ي")
    text = _PUNCT.sub(" ", text)
    return " ".join(text.split())


def _is_wake_token(tok: str) -> bool:
    if tok in LATIN_VARIANTS or tok in ARABIC_VARIANTS:
        return True
    if tok.startswith("ل") or tok.startswith("و"):  # "وجارفيس" / "لجارفيس"
        if tok[1:] in ARABIC_VARIANTS:
            return True
    if 4 <= len(tok) <= 8:
        ref = ARABIC_WAKE if re.search(r"[؀-ۿ]", tok) else LATIN_WAKE
        return SequenceMatcher(None, tok, ref).ratio() >= 0.8
    return False


def find_wake(text: str) -> int:
    """Return the token index of the wake word, or -1."""
    toks = normalize(text).split()
    for i, tok in enumerate(toks):
        if _is_wake_token(tok):
            return i
        if i + 1 < len(toks) and _is_wake_token(tok + toks[i + 1]):  # "jar vis"
            return i
    return -1


def has_wake_word(text: str) -> bool:
    return find_wake(text) >= 0


def strip_wake(text: str) -> str:
    """Remove a leading/embedded wake word (and fillers before it) from a transcript."""
    if not text:
        return ""
    words = text.split()
    out, removed, i = [], False, 0
    while i < len(words):
        w = words[i]
        n = normalize(w).replace(" ", "")
        skip = 0
        if not removed and n:
            if _is_wake_token(n):
                skip = 1
            elif i + 1 < len(words) and _is_wake_token(n + normalize(words[i + 1]).replace(" ", "")):
                skip = 2  # "Jar vis"
        if skip:
            removed = True
            while out and normalize(out[-1]) in _FILLERS:  # drop "hey" / "يا" before the name
                out.pop()
            i += skip
            continue
        out.append(w)
        i += 1
    res = " ".join(out).strip()
    return res.lstrip(" ,،.!?؟-:").strip()


# ----------------------------------------------------- language helpers
def is_arabic(text: str) -> bool:
    ar = len(re.findall(r"[؀-ۿ]", text))
    lat = len(re.findall(r"[A-Za-z]", text))
    return ar > 0 and ar >= lat * 0.6


# ---------------------------------------------------------- TTS cleanup
_MD = re.compile(r"[*_#`>|~]+")
_URL = re.compile(r"https?://\S+|www\.\S+")
_EMOJI = re.compile("[\U0001F000-\U0001FAFF☀-➿️]")


def clean_for_tts(text: str) -> str:
    text = _URL.sub("", text)
    text = _MD.sub("", text)
    text = _EMOJI.sub("", text)
    text = re.sub(r"\[\d+\]", "", text)  # [1] style citations
    return " ".join(text.split())


# --------------------------------------------------- sentence splitter


class SentenceSplitter:
    """Feed streamed text deltas, get back complete sentences to speak ASAP."""

    def __init__(self, soft_limit: int = 160):
        self.buf = ""
        self.soft_limit = soft_limit
        self.first = True

    def feed(self, delta: str) -> list[str]:
        self.buf += delta
        out = []
        while True:
            m = re.search(r"[.!?؟…]+[\"')\]]*\s|\n", self.buf)
            # don't split decimals like 3.5
            if m and self.buf[m.start()] == "." and m.start() > 0 and self.buf[m.start() - 1].isdigit() and m.end() < len(self.buf) and self.buf[m.end() - 1].isdigit():
                m = None
            if m:
                s, self.buf = self.buf[: m.end()], self.buf[m.end() :]
                if s.strip():
                    out.append(s.strip())
                continue
            # very long clause: break on a comma so speech can start
            limit = 70 if self.first else self.soft_limit
            if len(self.buf) > limit:
                c = max(self.buf.rfind("، ", 0, len(self.buf)), self.buf.rfind(", ", 0, len(self.buf)))
                if c > 25:
                    s, self.buf = self.buf[: c + 1], self.buf[c + 1 :]
                    out.append(s.strip())
                    continue
            break
        if out:
            self.first = False
        return out

    def flush(self) -> list[str]:
        s, self.buf = self.buf.strip(), ""
        self.first = True
        return [s] if s else []


# ------------------------------------------------ Whisper hallucinations
_HALLUCINATIONS = [
    "اشتركوا في القناة",
    "اشترك في القناة",
    "شكرا للمشاهدة",
    "ترجمة نانسي قنقر",
    "نانسي قنقر",
    "موسيقى",
    "thank you for watching",
    "thanks for watching",
    "please subscribe",
    "subtitles by",
    "amara.org",
    "you",
]


def is_hallucination(text: str) -> bool:
    n = normalize(text)
    if not n:
        return True
    for h in _HALLUCINATIONS:
        hn = normalize(h)
        if n == hn or (len(hn) > 6 and hn in n and len(n) < len(hn) + 12):
            return True
    return False
