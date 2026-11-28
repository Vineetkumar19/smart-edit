"""Text helpers: turn Hindi/Hinglish/English into one comparable 'sound key', and filler words."""
import re
from functools import lru_cache

# Hesitation sounds. Kept small on purpose: real words are never removed unless you add them.
FILLERS = {'um', 'umm', 'ummm', 'uh', 'uhh', 'uhm', 'hmm', 'hm', 'mm', 'mmm', 'ah', 'ahh', 'er', 'erm', 'eh'}

_romanizer = None


def romanize(text):
    """Devanagari / Urdu script -> Latin letters, so 'पीजी' and 'PG' can be compared."""
    global _romanizer
    if text.isascii():
        return text
    if _romanizer is None:
        from uroman import Uroman
        _romanizer = Uroman()
    return _romanizer.romanize_string(text, lcode='hin')


@lru_cache(maxsize=20000)
def key(text):
    """A forgiving spelling: 'cheezein', 'ciizem' and 'chizen' all become close keys."""
    t = romanize(text).lower()
    t = re.sub(r"[^a-z ]+", ' ', t)
    for a, b in (('ch', 'c'), ('sh', 's'), ('ph', 'f'), ('w', 'v'), ('z', 'j'), ('q', 'k'),
                 ('ee', 'i'), ('oo', 'u'), ('y', 'i')):
        t = t.replace(a, b)
    t = re.sub(r'([bcdfgjklmnprstv])h', r'\1', t)    # aspirated consonants
    t = re.sub(r'm(?=[bcdfgjklnprstv])', 'n', t)       # nasal before a consonant
    t = re.sub(r'([aeiou])m\b', r'\1', t)              # word-final nasal (mein/mem/me)
    t = re.sub(r'(.)\1+', r'\1', t)                    # double letters
    return re.sub(r'\s+', ' ', t).strip()


def word_key(text):
    return key(text).replace(' ', '')


def filler_keys(extra=()):
    return {word_key(w) for w in FILLERS | {e.strip() for e in extra if e.strip()}} - {''}


def split_script(text):
    """Script -> sentences (split on . ? ! । … and new lines)."""
    parts = re.split(r'(?<=[.?!।…])\s+|\n+', text.replace('...', '…'))
    return [p.strip() for p in parts if p and re.search(r'\w', p)]
