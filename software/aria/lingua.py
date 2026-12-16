"""Le frasi in un'altra lingua (SAPERE-05 allenamento d'inglese, SAPERE-06 interprete) senza cambiare la lingua di Aria.

La lingua di Aria (i18n.language()) resta quella scelta nelle Impostazioni: una frase da dire in inglese viaggia come `Line(testo, "en")` e il
riconoscimento o la voce ricevono la lingua frase per frase (Router.transcribe / Router.synthesize con `lang=`). Una `Line` e' una stringa vera:
tutto il resto (sottotitoli, eco per l'interruzione a voce, «continua» dopo un'interruzione) la tratta come sempre, e la lingua resta attaccata."""
from __future__ import annotations

import inspect

from . import i18n


class Line(str):
    """Una frase con la sua lingua («en», «it»)."""

    lang: str = ""

    def __new__(cls, text: str, lang: str):
        s = super().__new__(cls, text)
        s.lang = lang
        return s

    def __reduce__(self):                                                    # (copy/pickle: la lingua non si perde)
        return (Line, (str(self), self.lang))


def lang_of(text) -> str | None:
    """La lingua di una frase se e' diversa da quella di Aria, altrimenti None (una frase normale)."""
    lang = getattr(text, "lang", "") or ""
    return lang if lang and lang != i18n.language() else None


def foreign(lang: str | None) -> str | None:
    """`lang` se e' una lingua diversa da quella di Aria, altrimenti None."""
    return lang if lang and lang != i18n.language() else None


AUTO = "auto"                                                                # SAPERE-06: «capisci tu se e' italiano o inglese» (l'interprete)
PAIR = ("it", "en")


def other_of(lang: str | None) -> str:
    """L'altra lingua della coppia italiano/inglese."""
    return "en" if (lang or i18n.language()) == "it" else "it"


def pick_pair(probs: dict | None) -> str | None:
    """Tra le probabilita' delle lingue che da' Whisper (99 lingue), sceglie solo tra italiano e inglese: un turista che dice «OK» non diventa
    olandese. A pari merito vince la lingua di Aria; None se mancano tutte e due."""
    p = {k: float((probs or {}).get(k) or 0.0) for k in PAIR}
    if not any(p.values()):
        return None
    mine = i18n.language() if i18n.language() in PAIR else "it"
    other = other_of(mine)
    return other if p[other] > p[mine] else mine


_WORDS = {                                                                     # (le parole uguali nelle due lingue, «a», «in», «i», «no», «me», «come», «so», non contano)
    "it": {"il", "lo", "la", "le", "gli", "un", "una", "uno", "di", "da", "che", "non", "per", "con", "sono", "sei", "siamo", "ho", "hai", "abbiamo", "dove",
           "quando", "perche", "cosa", "questo", "questa", "anche", "molto", "grazie", "ciao", "buongiorno", "buonasera", "si", "della", "del", "nel", "nella",
           "al", "alla", "mi", "ti", "ci", "vi", "io", "tu", "lui", "lei", "noi", "voi", "loro", "e", "ma", "o", "c", "l", "sta", "va", "fa", "piu", "tutto",
           "bene", "scusi", "scusa", "prego", "quanto", "costa", "vorrei", "posso", "puoi", "devo", "qui", "oggi", "domani", "ieri", "anno", "giorno", "sto",
           "siete", "suo", "sua", "mio", "mia", "tuo", "tua", "nostro", "nostra", "dei", "delle", "degli", "sul", "sulla", "ancora", "sempre", "adesso", "allora"},
    "en": {"the", "an", "of", "to", "and", "is", "are", "was", "were", "you", "we", "they", "he", "she", "it", "my", "your", "our", "this", "that", "what",
           "where", "when", "why", "how", "do", "does", "did", "have", "has", "can", "could", "would", "will", "please", "thank", "thanks", "hello", "hi", "yes",
           "not", "with", "for", "from", "on", "at", "there", "here", "much", "many", "very", "good", "s", "m", "t", "re", "ll", "ve", "be", "like", "want",
           "need", "know", "think", "today", "tomorrow", "yesterday", "excuse", "sorry", "about", "if", "or", "but", "just", "some", "any", "his", "her",
           "their", "them", "us", "been", "being", "which", "who", "whom", "should", "might", "must", "shall", "am", "an", "than", "then", "also", "only"},
}


def guess_lang(text: str) -> str | None:
    """Italiano o inglese dalle parole di servizio (quando il riconoscimento non lo dice, o per controllare una traduzione). None se non si capisce
    (una parola sola, un nome, dei numeri)."""
    from .textutil import normalize
    words = normalize(text or "").split()
    if not words:
        return None
    it = float(sum(w in _WORDS["it"] for w in words))
    en = float(sum(w in _WORDS["en"] for w in words))
    it += 0.34 * sum(len(w) > 3 and w[-1] in "aio" and w not in _WORDS["en"] for w in words)      # (le parole italiane finiscono quasi sempre per vocale)
    if max(it, en) < 1 or abs(it - en) < 1:
        return None
    return "it" if it > en else "en"


_ACCEPTS: dict = {}


def accepts_lang(fn) -> bool:
    """Il metodo (transcribe/synthesize di un motore) accetta `lang=`? I motori che non lo sanno fare (e quelli finti delle prove) non lo ricevono mai."""
    key = getattr(fn, "__func__", fn)
    if key not in _ACCEPTS:
        try:
            _ACCEPTS[key] = "lang" in inspect.signature(fn).parameters
        except (TypeError, ValueError):
            _ACCEPTS[key] = False
    return _ACCEPTS[key]
