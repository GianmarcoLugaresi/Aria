"""Le conferme a voce delle azioni che toccano il mondo: telefonare, mandare un messaggio, stampare, chiudere un'app, premere un bottone, spostare un evento.

Regole (blocco 4):
  - l'azione si prepara e i suoi dati restano QUI, in `Confirms`, sotto un gettone monouso che scade in due minuti. Nel
    «@CONFERMA|NOME_OK|gettone|domanda» viaggia solo il gettone: nessuno (ne' il chatbot, ne' una frase letta da una mail o dagli appunti)
    puo' fabbricare un «_OK» con dentro un numero o un testo diversi da quelli che l'utente ha sentito;
  - la domanda si costruisce dai dati salvati: quello che si sente e' esattamente quello che parte;
  - parte solo con un «sì» pieno («sì», «sì, mandalo», «ok vai»). «Sì ma cambia il testo», «ok aspetta», «va bene no» NON sono un sì:
    il gettone si brucia e non si fa niente. I verbi valgono solo per la loro azione: «chiamala» non conferma l'invio di un messaggio.
"""
from __future__ import annotations

import secrets
import time

from . import i18n
from .textutil import normalize

TTL_S = 120.0

_YES_IT_MULTI = {"va bene", "fai pure", "d accordo", "per favore", "vai pure", "certo che si", "si si"}
_YES_IT = {"si", "certo", "ok", "okay", "confermo", "conferma", "procedi", "vai", "fallo", "esatto", "giusto", "perfetto", "grazie", "pure", "dai",
           "sicuro", "assolutamente", "volentieri", "esegui", "ora", "adesso", "subito"}
_YES_EN_MULTI = {"go ahead", "do it", "all right", "of course", "yes please", "please do", "go on", "right now", "that s right", "thank you"}
_YES_EN = {"yes", "yeah", "yep", "yup", "sure", "ok", "okay", "alright", "confirm", "confirmed", "proceed", "go", "please", "absolutely", "definitely",
           "certainly", "correct", "right", "thanks", "now", "fine", "perfect", "great", "exactly"}
# i verbi che confermano SOLO la loro azione
_VERBS_IT = {
    "CHIAMA_OK": {"chiama", "chiamala", "chiamalo", "chiamali", "telefona", "telefonale", "telefonagli"},
    "MESSAGGIO_OK": {"manda", "mandalo", "mandala", "mandaglielo", "mandaglielo", "invia", "invialo", "inviala", "spedisci", "spediscilo"},
    "STAMPA_OK": {"stampa", "stampalo", "stampala", "stampali", "stampale"},
    "CHIUDI_APP_OK": {"chiudi", "chiudila", "chiudilo", "esci"},
    "MANI_OK": {"premi", "premilo", "premila", "clicca", "cliccalo", "cliccala", "schiaccia", "schiaccialo", "invia", "invialo", "inviala", "manda", "mandalo", "mandala",
                "spedisci", "spediscilo", "cancella", "cancellalo", "svuota", "svuotalo"},
    "SPOSTA_EVENTO_OK": {"sposta", "spostalo", "spostala", "spostali"},
    "TOGLI_PROMEMORIA_OK": {"togli", "toglilo", "toglila", "cancella", "cancellalo", "cancellala", "segna", "segnalo", "segnala"},
    "CASA_OK": {"apri", "aprilo", "aprila", "chiudi", "chiudila", "chiudilo", "accendi", "accendila", "accendilo", "accendile", "spegni", "spegnila",
                "spegnilo", "spegnile"},
    "ESTENSIONE_OK": {"usa", "usala", "usalo"},
}
_VERBS_EN = {
    "CHIAMA_OK": {"call", "call her", "call him", "call them", "ring", "dial"},
    "MESSAGGIO_OK": {"send", "send it", "send that"},
    "STAMPA_OK": {"print", "print it", "print them"},
    "CHIUDI_APP_OK": {"close", "close it", "quit", "quit it"},
    "MANI_OK": {"press", "press it", "click", "click it", "hit it", "send", "send it", "send that", "clear it", "delete it", "empty it"},
    "SPOSTA_EVENTO_OK": {"move", "move it"},
    "TOGLI_PROMEMORIA_OK": {"remove", "remove it", "delete", "delete it", "tick", "tick it", "mark it"},
    "CASA_OK": {"turn it on", "turn it off", "turn them on", "turn them off", "open", "open it", "close", "close it", "switch it on", "switch it off"},
    "ESTENSIONE_OK": {"use it", "use"},
}
_HALF_IT = ("si", "ok", "okay", "va bene", "certo", "vai", "d accordo", "confermo")
_HALF_EN = ("yes", "yeah", "yep", "ok", "okay", "sure", "alright", "all right", "go")
_NO_IT = ("no", "non", "annulla", "lascia stare", "lascia perdere", "niente", "neanche", "ferma", "aspetta", "stop", "basta")
_NO_EN = ("no", "nope", "nah", "not", "don t", "do not", "cancel", "never mind", "forget it", "leave it", "stop", "wait", "hold on")


def _clean(text: str) -> str:
    return " ".join(normalize(text).split())


def _words_ok(t: str, allowed: set[str]) -> bool:
    w = t.split()
    if not w or len(w) > 6:
        return False
    i = 0
    while i < len(w):
        for n in (3, 2, 1):
            if i + n <= len(w) and " ".join(w[i:i + n]) in allowed:
                i += n
                break
        else:
            return False
    return True


def is_yes(text: str, tool: str = "") -> bool:
    """«Sì», «sì, mandalo», «ok vai», «yes please»: SOLO parole di assenso (e i verbi di QUESTA azione). Qualsiasi altra parola («ma», «aspetta», «no»,
    «cambia») non e' un sì."""
    en = i18n.is_en()
    allowed = (_YES_EN | _YES_EN_MULTI | _VERBS_EN.get(tool, set())) if en else (_YES_IT | _YES_IT_MULTI | _VERBS_IT.get(tool, set()))
    return _words_ok(_clean(text), allowed)


def is_no(text: str) -> bool:
    t = _clean(text)
    return any(t == p or t.startswith(p + " ") for p in (_NO_EN if i18n.is_en() else _NO_IT))


def half_yes(text: str) -> bool:
    """Comincia come un sì ma non lo e' del tutto («sì ma cambia il testo», «ok aspetta»): nel dubbio non si fa niente, e lo si dice."""
    t = _clean(text)
    return any(t == p or t.startswith(p + " ") for p in (_HALF_EN if i18n.is_en() else _HALF_IT))


CANCELLED = {
    "CHIAMA_OK": ("Va bene, non chiamo.", "Okay, I won't call."),
    "MESSAGGIO_OK": ("Va bene, non lo mando.", "Okay, I won't send it."),
    "STAMPA_OK": ("Va bene, non stampo niente.", "Okay, I won't print anything."),
    "CHIUDI_APP_OK": ("Va bene, la lascio aperta.", "Okay, I'll leave it open."),
    "MANI_OK": ("Va bene, mi fermo qui.", "Okay, I'll stop here."),
    "SPOSTA_EVENTO_OK": ("Va bene, lo lascio dov'è.", "Okay, I'll leave it where it is."),
    "TOGLI_PROMEMORIA_OK": ("Va bene, il promemoria resta.", "Okay, the reminder stays."),
    "CASA_OK": ("Va bene, non tocco niente.", "Okay, I won't touch anything."),
    "ESTENSIONE_OK": ("Va bene, non uso l'estensione.", "Okay, I won't use the extension."),
}
STRICT = set(CANCELLED)                                 # le azioni che partono solo con un «sì» pieno e con un gettone vivo


def cancelled(tool: str) -> str:
    it, en = CANCELLED.get(tool, ("Va bene, non lo faccio.", "Okay, I won't do it."))
    return i18n.pick(it, en)


def not_done() -> str:
    return i18n.pick("Nel dubbio non l'ho fatto: se vuoi, richiedimelo.", "To be safe I didn't do it: ask me again if you want.")


def expired() -> str:
    return i18n.pick("Non ho più l'azione da confermare: richiedimela da capo.", "I no longer have that action to confirm: ask me again from the start.")


class Confirms:
    """I gettoni delle azioni in attesa di un «sì»: monouso, con scadenza, legati al nome dello strumento che li esegue."""

    def __init__(self, ttl: float = TTL_S, clock=time.monotonic):
        self.ttl, self._clock = ttl, clock
        self._live: dict[str, tuple[str, object, float]] = {}

    def issue(self, tool: str, payload) -> str:
        now = self._clock()
        self._live = {k: v for k, v in self._live.items() if v[2] > now}
        tok = secrets.token_hex(8)
        self._live[tok] = (tool, payload, now + self.ttl)
        return tok

    def take(self, tool: str, token: str):
        """I dati dell'azione, una volta sola; None se il gettone non c'e', e' scaduto o e' di un altro strumento."""
        item = self._live.pop((token or "").strip(), None)
        if item is None or item[0] != tool or item[2] < self._clock():
            return None
        return item[1]

    def drop(self, token: str) -> None:
        self._live.pop((token or "").strip(), None)

    def clear(self) -> None:
        self._live.clear()

    def __len__(self) -> int:
        return len(self._live)
