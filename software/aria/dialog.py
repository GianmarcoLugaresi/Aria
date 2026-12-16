"""Gli "atti" della conversazione che una persona gestisce senza pensarci: saluti, grazie, «ok», «come?», risate.

Rispondere a «grazie» con un giro di chatbot («Di nulla! Se hai altre domande...») suona finto: qui le risposte sono corte, variate e immediate
(senza chiedere niente al modello, quindi anche senza attesa). Tutto cio' che non e' un atto di questo tipo prosegue normalmente.
"""
from __future__ import annotations

import datetime as dt
import random
import re

from . import dialog_en, i18n
from .textutil import normalize

_NAME = r"(?:\s+aria)?"
_FAREWELL = re.compile(
    r"^(?:(?:ok|okay|va bene|vabbe|vabbene|va be|bene|allora|beh|senti|dai|niente|e niente|grazie(?: mille| tante)?|perfetto|d accordo|ecco)\s+)*"
    r"(?:ciao(?: ciao)?|a dopo|a presto|a domani|a stasera|(?:ci sentiamo|ci vediamo|ci becchiamo)(?:\s+(?:domani|dopo|stasera|piu tardi|presto))?|buonanotte|buona notte|buona serata|"
    r"buona giornata|buon pomeriggio|buon proseguimento|arrivederci|addio|a piu tardi|alla prossima|vado a dormire|vado via|devo andare|devo scappare|scappo|ti saluto|ti lascio|"
    r"me ne vado|ho finito|e tutto|e tutto per ora|per ora basta|non mi serve altro|niente altro|e tutto grazie)"
    r"(?:\s+(?:aria|grazie|a tutti|e grazie|ancora|di nuovo|per ora|per oggi|e buonanotte|buona serata|buona notte|buonanotte|a dopo|a domani|a presto|ciao|allora|dai))*$")
_THANKS = re.compile(r"^(?:(?:ok|va bene|bene|perfetto|ottimo|grandioso|fantastico|bravissima|brava)\s+)*(?:grazie(?: mille| tante| davvero| di cuore)?|ti ringrazio|gentilissima|sei gentile|"
                     r"sei un angelo|sei stata gentile|molto gentile|sei fantastica|sei grande|sei bravissima)(?:\s+(?:mille|tante|aria|davvero|molto|ancora|di tutto|per tutto|dell aiuto))*$")
_ACK = re.compile(r"^(?:ah\s+)?(?:ok|okay|va bene|vabbe|capito|ho capito|chiaro|perfetto|ottimo|bene|benissimo|mh|mhm|mmh|uhm|aha|ah ok|ah va bene|ah capito|ah chiaro|certo|esatto|giusto|"
                  r"d accordo|molto bene|a posto|splendido)(?:\s+(?:grazie|perfetto|capito|va bene|ok|chiaro|aria))*$")
_LAUGH = re.compile(r"^(?:ah\s*){2,}h*$|^(?:ha\s*){2,}$|^(?:he\s*){2,}$|^ahah\w*$|^hahah\w*$|^ahahah\w*$|^(?:ah\s+){2,}ah$|^(?:eh\s*){2,}$|^ridicola$|^che ridere$|^mi hai fatto ridere$|^ahah che ridere$")
_REPEAT = re.compile(r"^(?:come|cosa|prego|scusa|scusami|eh|puoi ripetere|puoi ripeterlo|ripeti|ripetilo|ripeti pure|ripeti per favore|non ho capito|non ho sentito|cos hai detto|che hai detto|"
                     r"che cosa hai detto|come hai detto|me lo ripeti|ancora una volta|un altra volta|di nuovo|puoi dirlo di nuovo|non ho sentito bene)\??$")


def _t(text: str) -> str:
    return normalize(text).strip()


_GREET = re.compile(r"^(?:ciao|salve|buongiorno|buonasera|buon pomeriggio|ehi|ehila|hey|ei|pronto|ciao ciao)(?:\s+(?:aria|a te|a tutti))?$")


def is_greeting(text: str) -> bool:
    t = _t(text)
    return bool(t) and len(t.split()) <= 3 and bool(_GREET.match(t))


def is_farewell(text: str) -> bool:
    t = _t(text)
    return bool(t) and len(t.split()) <= 6 and bool(_FAREWELL.match(t))


_DISMISS = re.compile(
    r"^(?:(?:ok|ora|adesso|va bene|bene|grazie|allora|dai|aria|per ora|per favore|per piacere|senti|beh)\s+)*(?:(?:puoi|potresti|ti puoi|ti potresti|ti va di|e ora)\s+)?"
    r"(?:spegniti|spegnerti|spegni te stessa|spegni aria|chiuditi|chiuderti|chiudi aria|disattivati|disattivarti|riposati|riposarti|"
    r"(?:mettiti|metterti) in (?:background|disparte|standby|pausa|silenzio)|(?:vai|andare|torna|tornare|ritorna) in (?:background|standby|pausa|riposo|disparte)|"
    r"(?:vai|andare|torna|tornare) a (?:dormire|riposare|riposo|nanna))"
    r"(?:\s+(?:pure|ora|adesso|per ora|per favore|per piacere|grazie|aria|in background|te stessa|da sola|a dormire|ok))*$")
DISMISS_REPLIES = ["Va bene, mi metto in disparte. Chiamami quando ti serve.", "Ok, torno in background. Se ti serve, basta chiamarmi.", "Certo, resto qui in silenzio. Chiamami quando vuoi.",
                   "D'accordo, mi spengo. Per risvegliarmi basta chiamarmi."]


_FAREWELL_TIME = re.compile(r"\bci (?:sentiamo|vediamo|becchiamo) (?:domani|dopo|stasera|piu tardi|presto)\b")
_FAREWELL_SURE = re.compile(r"\b(?:ciao|buonanotte|buona notte|arrivederci|addio|buona serata|buona giornata|devo andare|devo scappare|scappo|ti saluto|vado)\b")


def farewell_has_time(text: str) -> bool:
    """«ci vediamo domani», «ci sentiamo dopo»: un saluto, ma anche la risposta a «Quando vi vedete?». Dopo una domanda di Aria vale come risposta,
    a meno che ci sia un saluto vero («ciao», «buonanotte»). «a domani», «a dopo» restano saluti: si dicono solo a chi si sta salutando."""
    t = _t(text)
    return bool(_FAREWELL_TIME.search(t)) and not _FAREWELL_SURE.search(t)


def is_dismissal(text: str) -> bool:
    """«spegniti», «vai in background», «puoi chiuderti»: l'utente vuole che Aria torni in disparte (la conversazione finisce, l'app resta nella barra dei menu)."""
    t = _t(text)
    return bool(t) and len(t.split()) <= 8 and bool(_DISMISS.match(t))


_VOICE_NAMES = {n: n for n in ("aria", "chiara", "elena", "marco", "lola", "vera", "eve", "jane", "mary", "cosette", "anna", "estelle", "fantine", "giovanni", "paul", "george", "michael", "javert")}
_VOICE_ALL = "|".join(_VOICE_NAMES)
_VOICE_NAT_ON = re.compile(r"^(?:(?:puoi |potresti |vorrei che tu |voglio che tu )?(?:attiva|attivami|accendi|metti|usa|usare|mettere|attivare|abilita|prova|provare)\s+(?:la |una |quella |l )?(?:voce\s+(?:piu\s+)?(?:naturale|umana|nuova|migliore|bella)|(?:piu\s+)?(?:naturale|umana)\s+voce)|(?:vorrei|voglio|mi piacerebbe)\s+(?:una\s+)?voce\s+(?:piu\s+)?(?:naturale|umana|migliore)|(?:parla|parlami)\s+(?:con\s+(?:una\s+|la\s+)?voce\s+(?:piu\s+)?(?:naturale|umana)|in modo piu naturale))$")
_VOICE_NAT_OFF = re.compile(r"^(?:(?:puoi |potresti )?(?:torna|tornare|ritorna|ritornare|ripassa)\s+(?:alla|a)\s+(?:voce\s+(?:di prima|normale|standard|vecchia|precedente)|quella\s+di\s+prima)|(?:togli|disattiva|spegni|metti via|elimina)\s+(?:la\s+)?voce\s+(?:naturale|nuova)|(?:rimetti|usa|metti)\s+(?:la\s+)?voce\s+(?:di prima|normale|standard|vecchia|precedente))$")
_VOICE_CYCLE = re.compile(r"^(?:(?:puoi|potresti|vorrei che tu|voglio che tu|riesci a|mi puoi)\s+)?(?:cambia|cambiare|cambiami|cambiarmi|cambi|cambiarti|variami)\s+(?:la\s+)?(?:voce|vocina)$|^(?:usa|metti|mettimi|prova|provane|fammi sentire|fammi provare|passa a)\s+(?:un altra|un altro|altra|altre|un altro tipo di)\s+(?:voce|vocina)$|^(?:un altra|altra|una diversa|diversa|un altra diversa)\s+voce$|^(?:voce|vocina)\s+(?:diversa|nuova|differente)$|^(?:voglio|vorrei|mi piacerebbe)\s+(?:cambiare\s+(?:la\s+)?voce|un altra voce|una voce diversa)$|^(?:non mi piace|odio|non sopporto)\s+(?:questa|la tua)\s+voce$")
_VOICE_SET = re.compile(r"^(?:(?:puoi|potresti|vorrei|voglio|mi piacerebbe|riesci a)\s+)?(?:(?:usa|usare|metti|mettere|mettimi|passa|passare|parla|parlami|cambia|cambiare|prova|provare|fammi sentire|fammi provare)\s+)?(?:(?:con|alla|a|in|la|come)\s+)*(?:la\s+)?voce\s+(?:di|da|come|stile)?\s*(?P<n>" + _VOICE_ALL + r")$|^(?:usa|metti|mettimi|passa a|parla come|parlami come)\s+(?P<n2>aria|chiara|elena|marco)$|^(?:voglio|vorrei|mi piacerebbe)\s+(?:una\s+)?voce\s+(?P<g>maschile|femminile|da uomo|da donna|di uomo|di donna|giovane|matura|calma|vivace)$|^(?:usa|metti|mettimi|passa a|parla con)\s+(?:una\s+|la\s+)?voce\s+(?P<g2>maschile|femminile|da uomo|da donna|di uomo|di donna|giovane|matura|calma|vivace)$")
_VOICE_GENDER = {"maschile": "marco", "da uomo": "marco", "di uomo": "marco", "femminile": "aria", "da donna": "aria", "di donna": "aria", "giovane": "chiara", "vivace": "chiara", "matura": "elena", "calma": "elena"}


def voice_request(text: str):
    """Richieste sulla voce di Aria: ('natural_on', ''), ('natural_off', ''), ('cycle', ''), ('set', 'marco'). None se non lo e'."""
    t = _t(text)
    if not t or len(t.split()) > 10:
        return None
    if _VOICE_NAT_ON.match(t):
        return ("natural_on", "")
    if _VOICE_NAT_OFF.match(t):
        return ("natural_off", "")
    m = _VOICE_SET.match(t)
    if m:
        n = m.group("n") or m.group("n2")
        return ("set", _VOICE_NAMES[n] if n else _VOICE_GENDER.get(m.group("g") or m.group("g2"), "aria"))
    if _VOICE_CYCLE.match(t):
        return ("cycle", "")
    return None


def is_thanks(text: str) -> bool:
    t = _t(text)
    return bool(t) and len(t.split()) <= 7 and bool(_THANKS.match(t))


def is_ack(text: str) -> bool:
    t = _t(text)
    return bool(t) and len(t.split()) <= 4 and bool(_ACK.match(t))


def is_laugh(text: str) -> bool:
    t = _t(text)
    return bool(t) and bool(_LAUGH.match(t))


# ---- le pre-chiusure (CONV-12): «ok allora», «vabbè dai», «allora niente», «e niente». Preparano il saluto: una persona non apre un altro argomento
# e non fa domande, chiude con calore e lascia la porta aperta (il «ciao» vero arriva dopo, oppure il silenzio).
_PC_TOK = r"(?:ok|okay|va bene|vabbe|vabbene|va be|bene|beh|perfetto|d accordo|ecco|grazie mille|grazie|allora|dai|niente|e niente|aria)"
_PRECLOSE = re.compile(rf"^{_PC_TOK}(?:\s+{_PC_TOK})*$")                          # solo parole da pre-chiusura, anche in fila («vabbè dai, ok allora»)
_PC_CLOSERS = {"allora", "dai", "niente"}
_PC_ACKS = {"ok", "okay", "va", "bene", "vabbe", "vabbene", "be", "beh", "perfetto", "d", "accordo", "ecco", "grazie", "mille"}
_NOT_PRECLOSE = {"beh dai", "be dai", "grazie dai"}                                  # «beh dai» consola («dai, non e' grave»), non chiude
_OFFER = re.compile(r"\b(?:se vuoi|se ti va|se preferisci|posso|potrei|ti va|vuoi che|ti andrebbe|ti racconto|ti dico)\b")


def is_preclosing(text: str, prev: str | None = None) -> bool:
    """True per «ok allora», «vabbè dai», «allora niente», «vabbè dai, ok allora»... detti da soli. Non lo e' se Aria aveva appena chiesto o proposto
    qualcosa («Vuoi che ti racconti com'e' finita?» → «ok dai» vuol dire «si', racconta»), ne' se e' una domanda («ok, allora?»), ne' «dai allora» (= «vai!»)."""
    raw = (text or "").strip()
    t = _t(text)
    if not t or raw.endswith("?") or not 2 <= len(t.split()) <= 8 or t in _NOT_PRECLOSE or not _PRECLOSE.match(t):
        return False
    toks = t.split()
    special = t in ("allora niente", "niente allora", "e niente", "e allora niente") or t.startswith("e niente ")
    if not special and not (_PC_CLOSERS & set(toks) and _PC_ACKS & set(toks)):
        return False                                                                # ci vuole un «ok/vabbè/bene» e un «allora/dai/niente»
    p = _t(prev or "")
    return not ((prev or "").rstrip().endswith("?") or _OFFER.search(p))


_PRESENCE = re.compile(r"^(?:aria|ci sei|ci sei ancora|sei li|sei qui|mi senti|mi ascolti|mi ricevi|pronto|ehi aria|ehi|ehila)(?:\s+(?:aria|ci sei|mi senti))?$")
_APOLOGY = re.compile(r"^(?:scusa|scusami|scusa aria|perdonami|mi dispiace|ops|oddio scusa|scusa tanto|scusa scusa)$")


def is_presence_check(text: str) -> bool:
    t = _t(text)
    return bool(t) and len(t.split()) <= 3 and bool(_PRESENCE.match(t))


def is_apology(text: str) -> bool:
    t = _t(text)
    return bool(t) and bool(_APOLOGY.match(t))


PRESENCE_REPLIES = ["Sì, sono qui.", "Eccomi, ti ascolto.", "Ci sono, dimmi pure.", "Sì, sì, ci sono."]
APOLOGY_REPLIES = ["Ma figurati, di niente.", "Non c'è problema.", "Ma di cosa, va tutto bene.", "Figurati, nessun problema."]


def presence_reply(last: str | None = None) -> str:
    return _pick(PRESENCE_REPLIES, last)


def apology_reply(last: str | None = None) -> str:
    return _pick(APOLOGY_REPLIES, last)


def is_repeat_request(text: str) -> bool:
    t = _t(text)
    return bool(t) and len(t.split()) <= 6 and bool(_REPEAT.match(t))


# ---- le lamentele su Aria stessa («ti mangi le parole», «ti sei bloccata», «non hai capito»): una persona prende atto in una frase, non fa un discorso
_C_VOICE = re.compile(r"\b(?:ti mangi le parole|mangi le parole|inghiotti le parole|non si capisce|non (?:ti )?capisco (?:niente|nulla|bene)|parli (?:troppo )?(?:veloce|in fretta|rapido|di fretta)|"
                      r"parli (?:troppo )?(?:piano|basso|sotto voce)|non ti sento (?:bene|niente|nulla)|ti sento (?:male|poco)|la voce (?:si taglia|salta|e strana)|ti si sente male)\b")
_C_GLITCH = re.compile(r"\b(?:ti (?:buggi|blocchi|sei bloccata|incanti|sei incantata|pianti|inceppi|incarti|impalli)|sei (?:bloccata|impallata|incantata|lenta|lentissima|troppo lenta)|"
                       r"ci metti (?:troppo|tanto)|non funzioni|funzioni male|ogni tanto (?:non rispondi|ti fermi))\b")
_C_WRONG = re.compile(r"\b(?:non hai capito|hai (?:capito male|sbagliato|frainteso)|rispondi a caso|non (?:c entra|ha senso)|non e quello che (?:ho detto|volevo)|sei fuori strada)\b")


def complaint_kind(text: str) -> str | None:
    """«voice» (la voce si mangia le parole), «glitch» (si blocca, e' lenta), «wrong» (ha capito male) oppure None. Solo frasi brevi dette a lei (seconda persona)."""
    t = _t(text)
    if not t or len(t.split()) > 14:
        return None
    for kind, rx in (("voice", _C_VOICE), ("glitch", _C_GLITCH), ("wrong", _C_WRONG)):
        if rx.search(t):
            return kind
    return None


COMPLAINT_REPLIES = {
    "voice": ["Hai ragione, a volte la voce mi si taglia. Se ti sfugge qualcosa dimmi «ripeti» e lo ridico.", "Eh, lo so, ogni tanto mi mangio le parole. Dimmi «ripeti» e lo rifaccio con calma.",
              "Scusa, a volte la voce mi esce male. Se non ti torna, chiedimi di ripetere."],
    "glitch": ["Lo so, ogni tanto mi incarto. Dammi un attimo e riproviamo.", "Hai ragione, a volte mi blocco. Se succede, dimmi «hey Aria» e riparto.", "Eh, ogni tanto mi inceppo, scusa. Ci riprovo."],
    "wrong": ["Scusa, mi sa che mi sono persa. Me lo dici di nuovo con altre parole?", "Hai ragione, non ci sono arrivata. Riprova a dirmelo?", "Ops, ho frainteso. Ripetimelo, per favore?"],
}


# ---- risposte: corte, diverse, mai identiche due volte di fila
THANKS_REPLIES = ["Figurati!", "Di niente!", "Ma figurati, è un piacere.", "Quando vuoi.", "Prego!", "Ci mancherebbe.", "Con piacere!", "Ma di niente."]
LAUGH_REPLIES = ["Eh, ogni tanto mi riesce.", "Mi fa piacere farti ridere.", "Ah, ti è piaciuta.", "Dai, che bello sentirti ridere.", "Lo sapevo che ti avrebbe fatto ridere."]
REPEAT_PREFIX = ["Dicevo: ", "Ti ripeto: ", "Certo. ", "Ho detto: "]
UNCLEAR = ["Scusa, non ho capito bene. Puoi ripetere?", "Mmh, non ti ho sentito bene. Me lo ridici?", "Scusa, mi è sfuggito. Puoi ripetere?",
           "Non ho afferrato, riprova pure.", "Scusami, non ho capito: lo ripeti?"]
UNCLEAR_AGAIN = ["Continuo a non capire, scusa. Prova a dirlo con altre parole?", "Niente, non riesco a sentirti bene. Prova ad avvicinarti al microfono."]


def _pick(pool: list[str], last: str | None) -> str:
    options = [p for p in pool if p != last] or pool
    return random.choice(options)


def thanks_reply(last: str | None = None) -> str:
    return _pick(THANKS_REPLIES, last)


def complaint_reply(kind: str, last: str | None = None) -> str:
    return _pick(COMPLAINT_REPLIES[kind], last)


def laugh_reply(last: str | None = None) -> str:
    return _pick(LAUGH_REPLIES, last)


def repeat_reply(previous: str) -> str:
    return random.choice(REPEAT_PREFIX) + previous


def unclear_reply(times: int = 0, last: str | None = None) -> str:
    return _pick(UNCLEAR_AGAIN if times >= 1 else UNCLEAR, last)


def farewell_reply(now: dt.datetime | None = None, name: str | None = None, text: str = "", last: str | None = None) -> str:
    """Un congedo adatto al momento: «Buonanotte!» di notte, «Buona giornata!» al mattino, e se ha detto che va a dormire/uscire, una risposta su quello."""
    n = now or dt.datetime.now()
    t = _t(text)
    nm = f", {name}" if name else ""
    night = bool(re.search(r"\b(?:buonanotte|buona notte|vado a dormire)\b", t)) or n.hour >= 23 or n.hour < 5
    m = re.search(r"\b(?:a|ci vediamo|ci sentiamo|ci becchiamo)\s+(domani|dopo|stasera|presto|piu tardi)\b", t)
    if m:                                                                       # CONV-12: «Ciao, a domani» -> «A domani!» (non «Buon pomeriggio!»: si ricambia)
        w = m.group(1).replace("piu tardi", "più tardi")
        pool = ([f"Buonanotte{nm}, a {w}!", f"A {w}{nm}, dormi bene!"] if night and w != "stasera" else
                [f"A {w}{nm}!", f"Ciao{nm}, a {w}!", f"Va bene, a {w}!"])
    elif night:
        pool = [f"Buonanotte{nm}!", f"Dormi bene{nm}.", f"Buonanotte, a domani!", "Sogni d'oro!"]
    elif re.search(r"\bbuona serata\b", t) or 18 <= n.hour < 23:
        pool = [f"Buona serata{nm}!", f"A dopo{nm}!", "Ciao, a presto!", f"Ci sentiamo{nm}."]
    elif n.hour < 12:
        pool = [f"Buona giornata{nm}!", f"Ciao{nm}, a dopo!", "A presto!", f"Ci sentiamo{nm}."]
    else:
        pool = [f"Buon pomeriggio{nm}!", f"Ciao{nm}, a dopo!", "A presto!", f"Ci sentiamo{nm}."]
    return _pick(pool, last)


PRECLOSE_REPLIES = ["Va bene! Io sono qui, se ti serve.", "D'accordo. È stato bello chiacchierare.", "Ok! Quando vuoi, io ci sono.", "Va bene{nm}. Mi ha fatto piacere."]
PRECLOSE_NIGHT = ["Va bene{nm}. Si è fatto tardi, eh.", "D'accordo. Allora riposati, eh.", "Va bene. Io sono qui, se ti serve."]
PRECLOSE_THANKS = ["Figurati! Quando vuoi, io ci sono.", "Di niente. È stato bello chiacchierare.", "Ma figurati{nm}. Io sono qui, se ti serve."]
PRECLOSE_DELICATE = ["Va bene. Io resto qui, quando vuoi.", "D'accordo. Se ti va di parlare ancora, io ci sono."]


def preclosing_reply(now: dt.datetime | None = None, name: str | None = None, text: str = "", last: str | None = None, delicate: bool = False) -> str:
    """La risposta a una pre-chiusura: corta, calda, senza domande e senza argomenti nuovi. Di notte piu' raccolta; dopo un momento giu', presente e basta."""
    n = now or dt.datetime.now()
    nm = f", {name}" if name else ""
    if delicate:
        pool = PRECLOSE_DELICATE
    elif re.search(r"\bgrazie\b", _t(text)):
        pool = PRECLOSE_THANKS
    elif n.hour >= 23 or n.hour < 5:
        pool = PRECLOSE_NIGHT
    else:
        pool = PRECLOSE_REPLIES
    return _pick([p.replace("{nm}", nm) for p in pool], last)


# ---- le interruzioni (VOCE-09): l'utente la interrompe mentre parla. Se dice solo «aspetta», «scusa», «un attimo» (o niente), lei cede la parola:
# «Scusa, dimmi.»; se poi dice «continua», «dicevi?», «no niente, vai pure», riprende dalla frase che aveva tagliato a meta'.
_ATTENTION = re.compile(r"^(?:(?:aspetta|un attimo|un momento|un secondo|attimo|momento|scusa|scusami|scusa aria|aria|ehi|eh|ehm|mmh|uhm|no|ferma|aspe)\s*)+$")
_RESUME = re.compile(
    r"^(?:(?:no|niente|nulla|ok|okay|scusa|scusami|si|dai|va bene|prego|vabbe)\s+)*"
    r"(?:continua|vai avanti|vai pure|vai|prosegui|riprendi|dicevi|stavi dicendo|cosa stavi dicendo|che stavi dicendo|cosa dicevi|che dicevi|finisci|finisci pure|"
    r"finisci di dire|dimmi pure|prego|e poi|e quindi|niente|nulla)"
    r"(?:\s+(?:pure|scusa|dai|aria|grazie|pure scusa|a dire))*$")
YIELD_REPLIES = ["Scusa, dimmi.", "Sì, dimmi.", "Scusa, dimmi pure."]
YIELD_SORRY = ["Figurati, dimmi.", "No, figurati. Dimmi pure."]
RESUME_PREFIX = ["Sì, dicevo.", "Ok, dicevo.", "Allora, dicevo."]


def is_attention(text: str) -> bool:
    """«aspetta», «scusa», «un attimo», «Aria»: interrompe per prendere la parola, senza dire ancora cosa vuole."""
    t = _t(text)
    return bool(t) and len(t.split()) <= 4 and bool(_ATTENTION.match(t))


def is_resume(text: str) -> bool:
    """«continua», «dicevi?», «no niente, vai pure»: dopo averla interrotta, le chiede di andare avanti."""
    t = _t(text)
    return bool(t) and len(t.split()) <= 6 and bool(_RESUME.match(t))


def yield_reply(text: str = "", last: str | None = None) -> str:
    return _pick(YIELD_SORRY if re.search(r"\bscus", _t(text)) else YIELD_REPLIES, last)


def resume_prefix(last: str | None = None) -> str:
    return _pick(RESUME_PREFIX, last)


# ---- le riparazioni (CONV-08): una persona non dice «puoi ripetere?» se ha capito quasi tutto. Chiede il pezzo che le manca («Scusa, a Corriva?»,
# «A che ora, scusa?») oppure, se non e' sicura di una richiesta, la ripete e chiede conferma («Hai detto «metti la sveglia alle sette»?»).
_PREPS = {"a", "ad", "in", "da", "di", "con", "per", "su", "tra", "fra", "al", "allo", "alla", "ai", "agli", "alle", "all", "dal", "dallo", "dalla", "dai", "dagli",
          "dalle", "nel", "nello", "nella", "nei", "negli", "nelle", "col", "sul", "sullo", "sulla", "sui", "sugli", "sulle", "verso", "il", "lo", "la", "i", "gli", "le", "un", "una"}
_NUMWORD = re.compile(r"^(?:\d+(?:[.,:]\d+)?|uno|una|due|tre|quattro|cinque|sei|sette|otto|nove|dieci|undici|dodici|tredici|quattordici|quindici|sedici|diciassette|diciotto|"
                      r"diciannove|venti\w*|trenta\w*|quaranta\w*|cinquanta\w*|sessanta|mezzogiorno|mezzanotte|mezza|mezzo|quarto|quarti)$")
_TIME_ASK = {"alle": "A che ora, scusa?", "all": "A che ora, scusa?", "verso": "A che ora, scusa?", "le": "A che ora, scusa?", "tra": "Tra quanto, scusa?",
             "fra": "Tra quanto, scusa?", "di": "Di quanto, scusa?", "per": "Per quanto, scusa?", "entro": "Entro quando, scusa?"}
DOUBT_FORMS = ["Scusa, {x}?", "{X}, hai detto?"]
ECHO_FORMS = ["Hai detto «{t}»?", "Ho capito «{t}»: giusto?", "Scusa, «{t}», giusto?"]
REDO_REPLIES = ["Scusa, ridimmelo.", "Ok, dimmelo di nuovo.", "Scusa. Me lo ridici?"]
_REPAIR_YES = {"si", "esatto", "esattamente", "giusto", "certo", "proprio", "ok", "okay", "confermo", "perfetto", "appunto", "gia"}
_REPAIR_NO = {"no", "nono"}
_REPAIR_NOPE = re.compile(r"^(?:no\s+)*(?:non proprio|non esattamente|non e cosi|non e giusto|non ho detto cosi|non ho detto questo|hai capito male|sbagliato|non e quello)$")
# parole che da sole non sono mai la correzione di un nome o di un numero («basta», «ciao», «niente», «lascia stare»): si tratta la frase normalmente
_NOT_FIX = {"basta", "ciao", "ok", "okay", "va", "bene", "dai", "boh", "eh", "ah", "oh", "niente", "nulla", "lascia", "stare", "perdere", "che", "cosa", "come", "grazie", "scusa",
            "scusami", "aspetta", "allora", "vabbe", "mah", "si", "no", "non", "stop", "zitta", "fermati", "aria", "ehi", "ehm", "uhm", "mmh", "importa", "fa", "lo", "so", "sai",
            "dimmi", "ripeti", "prego", "cioe", "insomma", "comunque", "pure", "ancora", "quello", "questo", "quella", "questa", "ma", "e", "perche", "chi", "dove", "quando",
            "quanto", "esatto", "giusto", "certo", "pero", "anche", "solo", "tutto", "cosi", "proprio",
            "posto", "capo", "favore", "pratica", "carita", "caso", "parte", "volte", "dire", "fare"}           # «a posto», «per favore», «in pratica», «a parte»: modi di dire


def doubt_question(prev: str, word: str, last: str | None = None) -> str:
    """«Scusa, a Corriva?» / «A Corriva, hai detto?». Se la parola incerta e' l'ora o una durata («alle [sette]», «tra [dieci] minuti»): «A che ora, scusa?»."""
    p = normalize(prev or "")
    if _NUMWORD.match(normalize(word)) and p in _TIME_ASK:
        return _TIME_ASK[p]
    x = f"{prev} {word}" if p in _PREPS else word
    return _pick([f.replace("{x}", x).replace("{X}", x[:1].upper() + x[1:]) for f in DOUBT_FORMS], last)


def echo_question(text: str, last: str | None = None) -> str:
    t = re.sub(r"[\s.!?…]+$", "", (text or "").strip())
    t = t[:1].lower() + t[1:] if t[:2].istitle() and not t[:2].isupper() else t
    return _pick([f.replace("{t}", t) for f in ECHO_FORMS], last)


def redo_reply(last: str | None = None) -> str:
    return _pick(REDO_REPLIES, last)


def _looks_like_fix(raw: str, prev: str, word: str) -> bool:
    """Una correzione si accetta solo con una prova: la stessa preposizione della domanda («a Correggio» per «a Corriva?»), una parola sola che non sia
    «basta» o «ciao», un nome proprio dopo una preposizione («in Correggio»), dei numeri al posto di un numero («le otto» per «alle [sette]»)."""
    words = _t(raw).split()
    if not words or len(words) > 5:
        return False
    toks = raw.strip(" .,!?;:").split()
    content = [w for w in words if w not in _PREPS and w not in _NOT_FIX]
    if not content:
        return False
    if word and _NUMWORD.match(normalize(word)):                                   # un'ora o una quantita': vale solo una risposta fatta di numeri
        return all(_NUMWORD.match(w) or w in _PREPS or w in ("e", "meno") for w in words)
    if len(words) == 1:
        return len(words[0]) >= 3 or words[0].isdigit()
    if prev and words[0] == normalize(prev) and len(words) <= 4:
        return True
    return words[0] in _PREPS and len(words) == 2 and toks[-1][:1].isupper() and len(content) == 1


def repair_answer(text: str, prev: str = "", word: str = "") -> tuple[str | None, str | None]:
    """La risposta a «Scusa, a Corriva?»: ('yes', None) se conferma, ('no', None) se dice solo di no, ('fix', «a Correggio») se corregge (anche «no, a Correggio»
    o solo «Correggio»), (None, None) se e' un'altra frase: «basta», «lascia stare», «ciao» non sono mai una correzione."""
    t = _t(text)
    words = t.split()
    if not words:
        return None, None
    raw = (text or "").strip()
    if words[0] in ("eh", "ah", "oh", "mh") and len(words) > 1 and words[1] in _REPAIR_YES:      # «eh sì», «ah sì»
        words, raw = words[1:], re.sub(r"^\W*\w+\W*", "", raw, count=1)
    if words[0] in _REPAIR_YES and len(words) <= 6:
        rest = re.sub(r"^(?:(?:si|sì|esatto|esattamente|giusto|certo|proprio|ok|okay|confermo|perfetto|appunto|gia|già)\b[\s,.!;:]*)+", "", raw, flags=re.I).strip(" .,!?;:")
        if word and rest and normalize(word) not in normalize(rest) and _looks_like_fix(rest, prev, word):
            return "fix", rest                                                         # «sì, a Correggio»: conferma il senso, corregge il nome
        return "yes", None
    if _REPAIR_NOPE.match(t):
        return "no", None
    if words[0] in _REPAIR_NO:
        rest = re.sub(r"^(?:(?:no|nono)\b[\s,.!;:]*)+", "", raw, flags=re.I).strip(" .,!?;:")
        if not rest:
            return "no", None
        if not word:                                                                   # «Hai detto «metti la sveglia alle sette»?» «no, alle otto»
            return ("fix", rest) if len(rest.split()) <= 8 and not all(w in _NOT_FIX for w in _t(rest).split()) else (None, None)
        return ("fix", rest) if _looks_like_fix(rest, prev, word) else (None, None)
    if word and _looks_like_fix(raw, prev, word):
        return "fix", raw.strip(" .,!?;:")
    return None, None


def splice(original: str, word: str, fix: str) -> str | None:
    """Mette la correzione al posto della parola incerta: «sono andato a Corriva con la bici» + «a Correggio» → «sono andato a Correggio con la bici»."""
    m = re.search(rf"(?:(\w+)\s+)?\b{re.escape(word)}\b", original, flags=re.I)
    if not m or not fix.strip():
        return None
    fw = fix.split()
    prev = m.group(1) or ""
    same = bool(prev) and normalize(fw[0]) == normalize(prev)
    if not same and len(fw) > 1 and normalize(fw[0]) in (_PREPS | dialog_en._PREPS):          # «le otto» per «alle [sette]»: resta «alle», entra «otto»
        fix = " ".join(fw[1:])
    start = m.start(1) if same else m.start(0) + (len(m.group(0)) - len(word) if prev else 0)
    return original[:start] + fix + original[m.end():]


_TIME_ATTEMPT = re.compile(r"\b(?:alle|all|per le|verso le|tra|fra|entro|di)\s*$")          # solo se la frase resta appesa: «metti la sveglia alle…»
_REPAIR_ASK = {"A che ora ti sveglio?": "A che ora, scusa?", "Per quando te lo ricordo?": "Per quando, scusa?", "Per quanto tempo, o a che ora?": "Per quanto tempo, scusa?",
               "Per quando lo metto in calendario? Dimmi il giorno e, se vuoi, l'ora.": "Per quando, scusa? Dimmi il giorno e, se vuoi, l'ora.",
               "Quanto hai speso?": "Quanto, scusa?", "Ogni quanto te lo ricordo?": "Ogni quanto, scusa?"}


def as_repair(question: str, said: str) -> str:
    """Se l'utente l'ora (o la durata) l'aveva detta ma si e' persa («metti la sveglia alle…»), la domanda diventa una riparazione: «A che ora, scusa?»."""
    if not _TIME_ATTEMPT.search(_t(said)):
        return question
    return _REPAIR_ASK.get(question, question)


def is_preclosing_reply(text: str | None) -> bool:
    """True se l'ultima cosa detta da Aria era gia' una risposta a una pre-chiusura (una seconda pre-chiusura, a quel punto, e' un saluto)."""
    if not text:
        return False
    pools = PRECLOSE_REPLIES + PRECLOSE_NIGHT + PRECLOSE_THANKS + PRECLOSE_DELICATE + dialog_en.PRECLOSE_ALL
    return any(re.fullmatch(re.escape(p).replace(r"\{nm\}", r"(?:, [^.!]+)?"), text.strip()) for p in pools)


def greeting_and_name(now: dt.datetime | None = None) -> str:
    """La prima volta (o finche' non sa come ti chiami): si presenta e lo chiede, come si fa quando si conosce qualcuno."""
    n = now or dt.datetime.now()
    hello = "Buongiorno" if 5 <= n.hour < 12 else "Buonasera" if 18 <= n.hour < 23 else "Ciao"
    return random.choice([f"{hello}! Piacere, sono Aria. Tu come ti chiami?", f"{hello}, io sono Aria. E tu, come ti chiami?", f"Eccomi, sono Aria! Mi dici come ti chiami?"])


def greeting(now: dt.datetime | None = None, name: str | None = None, since_last_s: float | None = None, followup: str | None = None) -> str:
    """Il «ciao» con cui Aria risponde quando la chiami (solo «hey aria», senza una richiesta). Cambia con l'ora, col nome e con quanto e' passato."""
    n = now or dt.datetime.now()
    nm = f" {name}" if name else ""
    if followup:                                                                      # c'e' qualcosa di cui chiedere: lo fa subito, come un'amica
        return random.choice([f"Ehi{nm}! {followup}", f"Ciao{nm}! {followup}", f"Eccoti{nm}. {followup}"])
    if since_last_s is not None and since_last_s < 20 * 60:
        return random.choice(["Rieccomi!", f"Eccomi di nuovo{nm}.", "Dimmi pure.", "Sì, dimmi."])
    if n.hour >= 23 or n.hour < 5:
        return random.choice([f"Ehi{nm}, sei ancora in piedi? Dimmi.", f"Ciao{nm}. A quest'ora? Dimmi pure.", f"Eccomi{nm}, dimmi."])
    if n.hour < 12:
        return random.choice([f"Buongiorno{nm}!", f"Ciao{nm}, buongiorno!", f"Eccomi{nm}, buongiorno.", "Ciao! Dimmi pure."])
    if n.hour < 18:
        return random.choice([f"Ciao{nm}!", f"Eccomi{nm}, dimmi pure.", "Ciao! Dimmi.", f"Ehi{nm}, ciao!"])
    return random.choice([f"Buonasera{nm}!", f"Ciao{nm}, buonasera.", f"Eccomi{nm}, dimmi pure.", "Ciao! Dimmi pure."])


# ---- frasi lasciate a meta': «e poi…», «quindi, ehm,»: aspetta un attimo prima di rispondere
_TRAILING = {"e", "ma", "che", "di", "da", "in", "con", "per", "tra", "fra", "il", "lo", "la", "i", "gli", "le", "un", "uno", "una", "del", "dello", "della", "dei", "degli", "delle",
             "nel", "nello", "nella", "nei", "sul", "sullo", "sulla", "al", "allo", "alla", "ai", "alle", "cioe", "tipo", "allora", "quindi", "poi", "oppure", "anche", "mentre",
             "perche", "se", "quando", "come", "ehm", "eh", "mmm", "uhm", "cioè", "o", "ed", "a", "su", "dei", "del", "pero", "ovvero", "siccome", "dunque"}


# CONV-15: modi di dire gia' finiti che chiudono con una parola di _TRAILING. «Niente di che» (senza punto, come lo scrive a volte il
# riconoscimento) faceva aspettare il seguito fino a 1,8 s; «e poi», «ma» e «che» da soli restano a meta'.
_COMPLETE_END = re.compile(
    r"(?:^|\s)(?:niente|nulla|non c e) di che$"
    r"|^(?:ma )?(?:non so|chissa|ecco) (?:come|perche|quando)$"
    r"|^ma che$"
    r"|^(?:dai|forza|vai|coraggio) su$"
    r"|^(?:ok|okay|va bene|ciao|a dopo|a domani|grazie|perfetto|d accordo|bene|benissimo) allora$"
    r"|^(?:che )?(?:bello|bella|bravo|brava|dai|attento|attenta|vero|giusto|capito|mi raccomando) eh$")


def looks_unfinished(text: str) -> bool:
    """True se la trascrizione sembra interrotta a meta': finisce con una virgola o «…», oppure senza punto e con una parola che di solito ne introduce un'altra."""
    t = (text or "").strip()
    if not t or len(t.split()) < 2:
        return False
    if t.endswith(("?", "!")):
        return False
    if t.endswith((",", "…", "...", ";", ":", "-")):
        return True
    if t.endswith("."):
        return False
    n = normalize(t)
    if _COMPLETE_END.search(n):
        return False
    return bool(n.split()) and n.split()[-1] in _TRAILING


# ---- l'inglese: le stesse funzioni, con le regole e le frasi di dialog_en.py (la lingua si sceglie nelle Impostazioni, vedi i18n.py)
_IT_FUNCS: dict = {}


def _dispatch(name: str):
    it = globals()[name]
    en = getattr(dialog_en, name)
    _IT_FUNCS[name] = it

    def f(*a, **k):
        return (en if i18n.is_en() else it)(*a, **k)
    f.__name__, f.__doc__ = name, it.__doc__
    return f


for _n in ("is_greeting", "is_farewell", "is_dismissal", "voice_request", "is_thanks", "is_ack", "is_laugh", "is_presence_check", "is_apology", "is_repeat_request", "complaint_kind",
           "presence_reply", "apology_reply", "thanks_reply", "complaint_reply", "laugh_reply", "repeat_reply", "unclear_reply", "farewell_reply", "greeting_and_name", "greeting", "looks_unfinished",
           "is_preclosing", "preclosing_reply", "is_attention", "is_resume", "yield_reply", "resume_prefix",
           "doubt_question", "echo_question", "redo_reply", "repair_answer", "as_repair", "farewell_has_time"):
    globals()[_n] = _dispatch(_n)


def looks_unfinished_in(text: str, lang: str | None) -> bool:
    """looks_unfinished con le regole della lingua della frase (SAPERE-05/06: una frase inglese con Aria in italiano, o il contrario)."""
    if lang not in ("it", "en"):
        return looks_unfinished(text)
    return (dialog_en.looks_unfinished if lang == "en" else _IT_FUNCS["looks_unfinished"])(text)


def dismiss_replies() -> list[str]:
    return dialog_en.DISMISS_REPLIES if i18n.is_en() else DISMISS_REPLIES


def unclear_list() -> list[str]:
    return dialog_en.UNCLEAR if i18n.is_en() else UNCLEAR
