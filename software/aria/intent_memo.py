"""Le frasi della memoria (blocco 2 della 0.5), italiano e inglese: dove ho messo le cose (MEMO-01), compleanni (MEMO-02), diario a voce
(MEMO-03), «cosa ti avevo detto di…?» (MEMO-04), modalita' privata (MEMO-06), come vuoi le risposte (MEMO-07), parole nuove (VOCE-08).

Chiamate da intent_plus PRIMA delle regole di sempre: ogni schema e' ancorato e specifico; nel dubbio la frase passa (alle regole di prima
o al chatbot). `t` = testo normalizzato (minuscolo, senza accenti e punteggiatura); `raw` = com'e' stato detto (i pezzi da scrivere o da
ripetere si ritagliano da li', con maiuscole e accenti).

Le domande «dove e' la X?» senza un «mio/mia» sono domande di memoria SOLO se la X e' tra le cose che l'utente ha detto dove ha messo
(KNOWN, tenuto aggiornato da memoria.py): «dov'e' la Torre Eiffel?» resta una domanda per il chatbot.
"""
from __future__ import annotations

import re

from .textutil import ToolCall, normalize

KNOWN: set[str] = set()                                       # chiavi (memory.item_key) delle cose di cui si sa il posto

MESI = ["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre", "ottobre", "novembre", "dicembre"]
MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"]
_MESE = "|".join(MESI)
_MONTH = "|".join(MONTHS)
_DAYW = (r"\d{1,2}|primo|uno|due|tre|quattro|cinque|sei|sette|otto|nove|dieci|undici|dodici|tredici|quattordici|quindici|sedici|diciassette|diciotto|"
         r"diciannove|venti|ventuno|ventidue|ventitre|ventiquattro|venticinque|ventisei|ventisette|ventotto|ventinove|trenta|trentuno")
_DATE_IT = rf"(?:il\s+|l\s+)?(?P<d>{_DAYW})\s+(?:di\s+)?(?P<m>{_MESE})(?:\s+(?:del\s+)?(?P<y>\d{{4}}))?"
_DATE_EN = (rf"(?:on\s+)?(?:the\s+)?(?:(?P<m1>{_MONTH})\s+(?:the\s+)?(?P<d1>\d{{1,2}})(?:st|nd|rd|th)?|(?P<d2>\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?(?P<m2>{_MONTH}))"
            rf"(?:\s+(?P<y>\d{{4}}))?")
_REM = r"(?:ricordati|ricorda|ricordatelo|segnati|segna|tieni a mente|sappi)"
_REM_EN = r"(?:remember|note|keep in mind|just so you know|fyi)"
_POSS_IT = re.compile(r"\b(?:mio|mia|miei|mie|nostro|nostra|nostri|nostre)\b")
_POSS_EN = re.compile(r"\b(?:my|our|mine)\b")

# ------------------------------------------------------------------------------------------- posti
_PLACE_V = r"messo|lasciato|nascosto|riposto|appoggiato|posato|infilato|sistemato|parcheggiato|mollato"         # (non «ho dimenticato…»: e' uno sfogo, non un «segnatelo»)
_PLACE_VQ = r"(?:mess|lasciat|nascost|ripost|appoggiat|posat|infilat|sistemat|parcheggiat|mollat|dimenticat)[oaie]"      # nelle domande: «dove le ho messe?»
_STRONG = {"in", "nel", "nella", "nello", "nell", "nei", "negli", "nelle", "sul", "sulla", "sullo", "sull", "sui", "sugli", "sulle", "su", "sotto", "sopra",
           "dentro", "dietro", "davanti", "accanto", "vicino", "tra", "fra", "dal", "dalla", "dallo", "dall", "dai", "dagli", "dalle", "presso", "fuori"}
_WEAK = {"a", "al", "alla", "allo", "all", "ai", "agli", "alle", "da"}
_DETS = {"il", "lo", "la", "l", "i", "gli", "le", "un", "uno", "una", "mio", "mia", "miei", "mie", "nostro", "nostra", "nostri", "nostre", "quel", "quello",
         "quella", "quei", "quegli", "quelle", "questo", "questa", "questi", "queste", "tutti", "tutte", "tutto", "tutta", "entrambi", "entrambe"}
_PLURAL = {"i", "gli", "le", "miei", "mie", "nostri", "nostre", "quei", "quegli", "quelle", "questi", "queste", "tutti", "tutte", "entrambi", "entrambe"}
_THINGS_IT = re.compile(r"\b(?:chiav[ei]|occhiali|portafogli[oe]?|portamonete|telefon[oi]|telefonin[oi]|cellular[ei]|smartphone|iphone|telecomand[oi]|ombrell[oi]|borsa|borse|borsell[oi]|zain[oi]|"
                        r"giacc[ae]|giubbott[oi]|cappott[oi]|piumin[oi]|passaport[oi]|document[oi]|carta d identita|patente|tessera|tessere|badge|abbonamento|biglietti?|auricolari|cuffie|"
                        r"caricator[ei]|cavo|macchina|auto|automobile|bici|bicicletta|moto|motorino|scooter|orologio|anell[oi]|penna|penne|quaderno|libro|libri|agenda|tablet|ipad|"
                        r"computer|portatile|pc|mac|mouse|scarpe|guanti|sciarpa|cappello|berretto|medicine|pillole|farmaci|ricetta|ricette|bollett[ae]|lettera|pacco|valigia|"
                        r"trolley|casco|lucchetto|telecomandi|airpods|apparecchio|dentiera|accendino|sigarette|portachiavi|tessera sanitaria|libretto|scontrino|scontrini)\b")
_THINGS_EN = re.compile(r"\b(?:keys?|glasses|sunglasses|wallet|purse|phone|cellphone|iphone|remote|umbrella|bag|handbag|backpack|jacket|coat|passport|documents|papers|id|license|"
                        r"licence|badge|pass|ticket|tickets|earbuds|earphones|headphones|airpods|charger|cable|car|bike|bicycle|motorbike|scooter|watch|ring|pen|notebook|book|"
                        r"diary|tablet|ipad|laptop|computer|mouse|shoes|gloves|scarf|hat|cap|medicine|pills|meds|prescription|bill|bills|letter|package|parcel|suitcase|helmet|"
                        r"lock|lighter|keychain|receipt|receipts|card|cards)\b")
_VEHICLE = re.compile(r"^(?:la\s+|l\s+|lo\s+|il\s+|mia\s+|mio\s+)*(?:macchina|auto|automobile|moto|motorino|scooter|bici|bicicletta|furgone|camper|vespa)$")
_PLACE_SET = re.compile(rf"^(?:{_REM}\s+(?:che\s+)?)?(?:allora\s+|ok\s+|guarda\s+|senti\s+|ecco\s+)?(?:io\s+)?(?:ho|abbiamo)\s+(?P<v>{_PLACE_V})\s+(?P<rest>.+)$")
_PLACE_IS = re.compile(rf"^{_REM}\s+che\s+(?P<rest>.+?)\s+(?P<v>e|sono|sta|stanno|si trova|si trovano)\s+(?P<place>.+)$")
_PLACE_Q = re.compile(rf"^(?:(?:sai|ti ricordi|ricordi|mi dici|mi ricordi|ricordami|dimmi|ma)\s+)*(?:dove|in che posto)\s+(?:ho|avevo|abbiamo|avevamo|l ho|li ho|le ho)\s+"
                      rf"(?P<v>{_PLACE_VQ})\s*(?P<item>.*)$")
_PLACE_Q2 = re.compile(r"^(?:(?:sai|ti ricordi|ricordi|mi dici|dimmi|ma)\s+)*(?:dove|dov)\s+(?P<cop>sono|e|stanno|sta|si trova|si trovano|erano|era)\s+(?P<item>.+)$")
_PLACE_BAD = re.compile(
    r"^(?:alle|all|per le|verso le|dalle|entro le|tra|fra)\s+(?:\d|una\b|due|tre|quattro|cinque|sei\b|sette|otto|nove|dieci|undici|dodici|mezz|qualche|un po|poco)|"
    rf"^(?:a|in|di|per|entro|da|dal|dalla|il|nel)\s+(?:{_MESE}|lunedi|martedi|mercoledi|giovedi|venerdi|sabato|domenica|domani|stasera|oggi|ieri|settimana|estate|inverno)\b|"
    r"^(?:in|a|al|alla)\s+(?:pausa|ordine|carica|moto|funzione|vendita|dubbio|discussione|evidenza|risalto|conto|chiaro|pratica|atto|onda|scena|piega|gioco|"
    r"silenzioso|vibrazione|modalita|muto|tutto volume|massimo|minimo|posto|punto|forse|fretta|ritardo|anticipo|tempo|ansia|crisi|difficolta|imbarazzo|"
    r"ginocchio|ginocchia|dieta|regola|lista|bozza|bella|brutta|discussione|cassa integrazione|malattia|ferie|aspettativa)\b|"
    r"^(?:a|da)\s+[a-z]{3,}(?:are|ere|ire)\b|"
    r"\b(?:lista|elenco|calendario|agenda|promemoria|carrello|playlist|preferiti|coda|post|foto|storia|storie)\b")

_STRONG_EN = {"in", "inside", "into", "on", "onto", "under", "underneath", "behind", "beside", "near", "by", "between", "above", "below", "next", "at", "upstairs",
              "downstairs", "outside", "with"}
_DETS_EN = {"the", "my", "our", "a", "an", "this", "that", "these", "those", "both", "all"}
_PLACE_SET_EN = re.compile(rf"^(?:{_REM_EN}\s+(?:that\s+)?)?(?:ok\s+|so\s+)?(?:i|we)\s+(?:ve\s+|have\s+|just\s+)*(?P<v>put|left|placed|hid|hidden|stored|parked|dropped|stashed|kept)\s+(?P<rest>.+)$")
_PLACE_IS_EN = re.compile(rf"^{_REM_EN}\s+(?:that\s+)?(?P<rest>.+?)\s+(?P<v>is|are|s|re)\s+(?P<place>.+)$")
_PLACE_Q_EN = re.compile(r"^(?:(?:do you know|do you remember|can you remember|can you tell me|tell me|remind me)\s+)?where\s+(?:did|have|had)\s+(?:i|we)\s+"
                         r"(?P<v>put|leave|left|place|placed|hide|hid|hidden|store|stored|park|parked|keep|kept|drop|dropped)\s*(?P<item>.*)$")
_PLACE_Q2_EN = re.compile(r"^(?:(?:do you know|do you remember)\s+)?where\s+(?P<cop>are|is|s|re|were|was)\s+(?P<item>.+)$")
_PLACE_BAD_EN = re.compile(
    r"^(?:at|by|around|before|after|in)\s+(?:\d|one\b|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|noon|midnight|the morning|the evening|a minute|a few)|"
    rf"^(?:on|in|by|at)\s+(?:{_MONTH}|monday|tuesday|wednesday|thursday|friday|saturday|sunday|tomorrow|tonight|today|yesterday|the weekend)\b|"
    r"^(?:on|in|at)\s+(?:hold|silent|mute|vibrate|sale|charge|pause|order|fire|time|purpose|top of|track|loop|repeat|shuffle|speaker|standby|a diet|the spot)\b|"
    r"\b(?:list|calendar|agenda|reminders?|cart|playlist|favorites|queue|post|story)\b")
_VEHICLE_EN = re.compile(r"^(?:the\s+|my\s+)*(?:car|bike|motorbike|motorcycle|scooter|van|truck)$")


def _toks(raw: str) -> list[tuple[str, int, int]]:
    """Le parole di `raw` (minuscole, senza accenti) con la loro posizione: cosi' un pezzo trovato si ritaglia dal testo detto davvero."""
    from .intent import _fold
    f = _fold(raw)
    return [(m.group(0), m.start(), m.end()) for m in re.finditer(r"[a-z0-9]+", f)]


def _cut(raw: str, tk: list, i: int, j: int | None = None) -> str:
    j = len(tk) if j is None else j
    return raw[tk[i][1]:tk[j - 1][2]].strip(" ,;:.!?") if 0 <= i < j <= len(tk) else ""


def _after(tk: list, words: list[str]) -> int | None:
    """L'indice del primo token dopo la sequenza `words` (cercata dall'inizio)."""
    n = len(words)
    seq = [w for w, _, _ in tk]
    for i in range(len(seq) - n + 1):
        if seq[i:i + n] == words:
            return i + n
    return None


def _split_item(words: list[str], strong: set, weak: set, dets: set, max_item: int = 8) -> tuple[int, bool] | None:
    """Dove finisce la cosa e comincia il posto: «gli occhiali da sole | sul tavolo». (indice, debole?) o None."""
    if not words or words[0] not in dets:
        return None
    start = 1
    if words[0] in ("tutti", "tutte", "tutto", "tutta", "both", "all"):
        if len(words) < 3 or words[1] not in ("i", "gli", "le", "il", "lo", "la", "l", "the", "my", "our"):
            return None
        start = 2
    first_weak = None
    for i in range(start + 1, min(len(words), max_item + 1)):
        w = words[i]
        if w == "next" and i + 1 < len(words) and words[i + 1] == "to":
            return i, False
        if w in strong and w != "next":
            return i, False
        if w in weak and first_weak is None:
            first_weak = i
    return (first_weak, True) if first_weak is not None else None


_CLAUSE_IT = {"ma", "pero", "perche", "poiche", "quando", "mentre", "eppure", "invece", "se", "quindi", "allora", "sennonche", "tranne"}
_CLAUSE_EN = {"but", "because", "when", "while", "though", "although", "if", "unless", "whenever", "since", "yet"}
_PURPOSE_IT = {"cosi"}
_PURPOSE_EN = {"so"}


def _trim_place(words: list[str], en: bool) -> int | None:
    """Quante parole del posto tenere: «sul tavolo | così non le dimentico» -> 2; None se dopo il posto c'e' altro discorso
    («un timer sul forno MA non suona»: e' uno sfogo, non una cosa da segnare)."""
    clause, purpose = (_CLAUSE_EN, _PURPOSE_EN) if en else (_CLAUSE_IT, _PURPOSE_IT)
    for i, w in enumerate(words):
        if i == 0:
            continue
        if w in clause or (w in ("e", "and") and i + 1 < len(words) and words[i + 1] in ("non", "poi", "adesso", "ora", "then", "now", "it", "not")):
            return None
        if w in purpose or (w == "in" and words[i + 1:i + 3] == ["modo", "da"]):
            return i
    return len(words)


def _place_set_it(raw: str, t: str) -> ToolCall | None:
    m = _PLACE_SET.match(t)
    if m:
        v = m.group("v")
        tk = _toks(raw)
        rest_words = m.group("rest").split()
        i0 = len(tk) - len(rest_words)
        if i0 < 0 or [w for w, _, _ in tk[i0:]] != rest_words:
            return None
        words = rest_words
        if v == "parcheggiato":                                                    # «ho parcheggiato in via Roma» / «…la macchina al secondo piano»
            if words[0] in _STRONG | _WEAK:
                keep = _trim_place(words, False)
                if keep is None or keep < 2 or _PLACE_BAD.search(" ".join(words[:keep])):
                    return None
                return ToolCall("POSTO", f"set||{_cut(raw, tk, i0, i0 + keep)}|hai parcheggiato|park")
            sp = _split_item(words, _STRONG, _WEAK, _DETS)
            if not sp or not _VEHICLE.match(" ".join(words[:sp[0]])):
                return None
            keep = _trim_place(words[sp[0]:], False)
            if keep is None or keep < 2:
                return None
            return ToolCall("POSTO", f"set|{_cut(raw, tk, i0, i0 + sp[0])}|{_cut(raw, tk, i0 + sp[0], i0 + sp[0] + keep)}|hai parcheggiato|park")
        sp = _split_item(words, _STRONG, _WEAK, _DETS)
        if not sp:
            return None
        i, weak = sp
        keep = _trim_place(words[i:], False)
        if keep is None:
            return None
        place = " ".join(words[i:i + keep])
        if keep < 2 or _PLACE_BAD.search(place) or (weak and words[0] in ("un", "uno", "una")):
            return None
        fact = "|fact" if re.match(_REM, t) else ""
        return ToolCall("POSTO", f"set|{_cut(raw, tk, i0, i0 + i)}|{_cut(raw, tk, i0 + i, i0 + i + keep)}|hai {v}{fact}")
    m = _PLACE_IS.match(t)
    if m:
        item, place = m.group("rest").split(), m.group("place").split()
        if not item or item[0] not in _DETS or len(item) > 7 or len(place) < 2 or place[0] not in _STRONG | _WEAK or _PLACE_BAD.search(" ".join(place)) \
                or _trim_place(place, False) != len(place):
            return None
        tk = _toks(raw)
        i_item = len(tk) - len(place) - len(m.group("v").split()) - len(item)
        if i_item < 0:
            return None
        v = {"e": "è", "si trova": "si trova", "si trovano": "si trovano"}.get(m.group("v"), m.group("v"))
        return ToolCall("POSTO", f"set|{_cut(raw, tk, i_item, i_item + len(item))}|{_cut(raw, tk, len(tk) - len(place))}|{v}|fact")
    return None


def _place_q_it(raw: str, t: str) -> ToolCall | None:
    m = _PLACE_Q.match(t)
    if m:
        item = m.group("item").strip()
        tk = _toks(raw)
        if m.group("v").startswith("parcheggiat") and (not item or _VEHICLE.match(item)):
            return ToolCall("POSTO", "get|park")
        if not item:
            return ToolCall("POSTO", "get|")
        if len(item.split()) > 8:
            return None
        return ToolCall("POSTO", "get|" + _cut(raw, tk, len(tk) - len(item.split())))
    m = _PLACE_Q2.match(t)
    if m:
        item = m.group("item").split()
        if not item or item[0] not in _DETS or len(item) > 6:
            return None
        from .memory import item_key
        if not ((_POSS_IT.search(" ".join(item)) and _THINGS_IT.search(" ".join(item))) or item_key(" ".join(item)) in KNOWN):
            return None                                                            # «dov'e' il Colosseo?», «dov'e' finita la mia vita?»: per il chatbot
        tk = _toks(raw)
        return ToolCall("POSTO", "get|" + _cut(raw, tk, len(tk) - len(item)))
    return None


def _place_set_en(raw: str, t: str) -> ToolCall | None:
    m = _PLACE_SET_EN.match(t)
    if m:
        v = m.group("v")
        tk = _toks(raw)
        words = m.group("rest").split()
        i0 = len(tk) - len(words)
        if i0 < 0 or [w for w, _, _ in tk[i0:]] != words:
            return None
        verb = {"put": "put", "left": "left", "placed": "put", "hid": "hid", "hidden": "hid", "stored": "stored", "parked": "parked", "dropped": "left",
                "stashed": "hid", "kept": "kept", "forgot": "left", "forgotten": "left"}[v]
        if v == "parked":
            if words[0] in _STRONG_EN:
                keep = _trim_place(words, True)
                if keep is None or keep < 2 or _PLACE_BAD_EN.search(" ".join(words[:keep])):
                    return None
                return ToolCall("POSTO", f"set||{_cut(raw, tk, i0, i0 + keep)}|parked|park")
            sp = _split_item(words, _STRONG_EN, set(), _DETS_EN)
            if not sp or not _VEHICLE_EN.match(" ".join(words[:sp[0]])):
                return None
            keep = _trim_place(words[sp[0]:], True)
            if keep is None or keep < 2:
                return None
            return ToolCall("POSTO", f"set|{_cut(raw, tk, i0, i0 + sp[0])}|{_cut(raw, tk, i0 + sp[0], i0 + sp[0] + keep)}|parked|park")
        sp = _split_item(words, _STRONG_EN, set(), _DETS_EN)
        if not sp:
            return None
        i = sp[0]
        keep = _trim_place(words[i:], True)
        if keep is None:
            return None
        place = " ".join(words[i:i + keep])
        if keep < 2 or _PLACE_BAD_EN.search(place):
            return None
        fact = "|fact" if re.match(_REM_EN, t) else ""
        return ToolCall("POSTO", f"set|{_cut(raw, tk, i0, i0 + i)}|{_cut(raw, tk, i0 + i, i0 + i + keep)}|{verb}{fact}")
    m = _PLACE_IS_EN.match(t)
    if m:
        item, place = m.group("rest").split(), m.group("place").split()
        if not item or item[0] not in _DETS_EN or len(item) > 7 or len(place) < 2 or place[0] not in _STRONG_EN or _PLACE_BAD_EN.search(" ".join(place)) \
                or _trim_place(place, True) != len(place):
            return None
        tk = _toks(raw)
        start = len(tk) - len(place) - len(m.group("v").split()) - len(item)
        if start < 0:
            return None
        v = {"s": "is", "re": "are"}.get(m.group("v"), m.group("v"))
        return ToolCall("POSTO", f"set|{_cut(raw, tk, start, start + len(item))}|{_cut(raw, tk, len(tk) - len(place))}|{v}|fact")
    return None


def _place_q_en(raw: str, t: str) -> ToolCall | None:
    m = _PLACE_Q_EN.match(t)
    if m:
        item = m.group("item").strip()
        tk = _toks(raw)
        if m.group("v") in ("park", "parked") and (not item or _VEHICLE_EN.match(item)):
            return ToolCall("POSTO", "get|park")
        if not item:
            return ToolCall("POSTO", "get|")
        if len(item.split()) > 8:
            return None
        return ToolCall("POSTO", "get|" + _cut(raw, tk, len(tk) - len(item.split())))
    m = _PLACE_Q2_EN.match(t)
    if m:
        item = m.group("item").split()
        if not item or item[0] not in ("my", "our", "the") or len(item) > 6:
            return None
        from .memory import item_key
        if not ((_POSS_EN.search(" ".join(item)) and _THINGS_EN.search(" ".join(item))) or item_key(" ".join(item)) in KNOWN):
            return None                                                            # «where is my mind?» is a song, not a lost thing
        tk = _toks(raw)
        return ToolCall("POSTO", "get|" + _cut(raw, tk, len(tk) - len(item)))
    return None


# ------------------------------------------------------------------------------------------- compleanni
_WHO_PREP = r"(?:di|del|della|dello|dell|dei|degli|delle)"
_BDAY_SET = [
    re.compile(rf"^(?:{_REM}\s+(?:che\s+)?)?il compleanno {_WHO_PREP}\s+(?P<who>.+?)\s+(?:e|cade|sara)\s+{_DATE_IT}$"),
    re.compile(rf"^(?:{_REM}\s+(?:che\s+)?)?(?P<who>.+?)\s+(?:compie|fa)\s+(?:gli\s+)?anni\s+{_DATE_IT}$"),
    re.compile(rf"^(?:{_REM}\s+(?:che\s+)?)?{_DATE_IT}\s+e\s+il compleanno {_WHO_PREP}\s+(?P<who>.+)$"),
    re.compile(rf"^(?:{_REM}\s+(?:che\s+)?)?(?:il\s+)?mio compleanno\s+(?:e|cade)\s+{_DATE_IT}$"),
    re.compile(rf"^(?:{_REM}\s+(?:che\s+)?)?(?:io\s+)?(?:sono nato|sono nata|compio\s+(?:gli\s+)?anni|faccio\s+(?:gli\s+)?anni)\s+{_DATE_IT}$"),
]
_BDAY_GET = [
    re.compile(rf"^(?:(?:sai|ti ricordi|ricordi|mi dici|dimmi|mi ricordi)\s+)?quando\s+(?:e|cade|sara|fa|c e)\s+il compleanno {_WHO_PREP}\s+(?P<who>.+)$"),
    re.compile(r"^(?:(?:sai|ti ricordi|ricordi|mi dici|dimmi|mi ricordi)\s+)?quando\s+(?:compie|fa)\s+(?:gli\s+)?anni\s+(?P<who>.+)$"),
    re.compile(r"^(?:(?:sai|ti ricordi|ricordi|mi dici|dimmi|mi ricordi)\s+)?quando\s+(?:e|cade|sara)\s+il mio compleanno$"),
    re.compile(r"^(?:(?:sai|ti ricordi|ricordi|mi dici|dimmi|mi ricordi)\s+)?quando\s+(?:compio|faccio)\s+(?:gli\s+)?anni$"),
]
_WHEN_LIST = r"(?P<when>oggi|domani|dopodomani|questa settimana|la settimana prossima|nei prossimi giorni|questo mese|il mese prossimo|(?:a|in|di|nel mese di)\s+(?:" + _MESE + r"))"
_BDAY_LIST = [
    re.compile(rf"^(?:quali|che)\s+compleanni\s+(?:ci sono|ho|abbiamo|arrivano|si avvicinano|ci aspettano)(?:\s+{_WHEN_LIST})?$"),
    re.compile(rf"^(?:ci sono|c e qualche|ci sono dei|ci sono altri)\s+compleanni(?:\s+{_WHEN_LIST})?$"),
    re.compile(rf"^chi\s+(?:compie|fa)\s+(?:gli\s+)?anni(?:\s+{_WHEN_LIST})?$"),
    re.compile(rf"^(?:(?:dimmi|elencami|mi dici|ricordami)\s+)?(?:i\s+)?(?:prossimi\s+)?compleanni(?:\s+{_WHEN_LIST})?$"),
]
_BDAY_SET_EN = [
    re.compile(rf"^(?:{_REM_EN}\s+(?:that\s+)?)?(?P<who>.+?)\s+s\s+birthday\s+is\s+{_DATE_EN}$"),
    re.compile(rf"^(?:{_REM_EN}\s+(?:that\s+)?)?(?:the\s+)?birthday\s+of\s+(?P<who>.+?)\s+is\s+{_DATE_EN}$"),
    re.compile(rf"^(?:{_REM_EN}\s+(?:that\s+)?)?{_DATE_EN}\s+is\s+(?P<who>.+?)\s+s\s+birthday$"),
    re.compile(rf"^(?:{_REM_EN}\s+(?:that\s+)?)?my\s+birthday\s+is\s+{_DATE_EN}$"),
    re.compile(rf"^(?:{_REM_EN}\s+(?:that\s+)?)?i\s+was\s+born\s+{_DATE_EN}$"),
]
_BDAY_GET_EN = [
    re.compile(r"^(?:(?:do you know|do you remember|can you tell me|tell me)\s+)?when\s+(?:is|s)\s+(?P<who>.+?)\s+s\s+birthday(?:\s+is)?$"),
    re.compile(r"^(?:(?:do you know|do you remember|can you tell me|tell me)\s+)?when\s+(?:is|s)\s+the\s+birthday\s+of\s+(?P<who>.+)$"),
    re.compile(r"^(?:(?:do you know|do you remember|can you tell me|tell me)\s+)?when\s+(?:is|s)\s+my\s+birthday(?:\s+is)?$"),
]
_WHEN_LIST_EN = r"(?P<when>today|tomorrow|this week|next week|this month|next month|coming up|soon|in (?:" + _MONTH + r"))"
_BDAY_LIST_EN = [
    re.compile(rf"^(?:are there any|any)\s+(?:upcoming\s+)?birthdays(?:\s+{_WHEN_LIST_EN})?$"),
    re.compile(rf"^whose\s+birthday\s+is\s+(?:it\s+)?{_WHEN_LIST_EN}$"),
    re.compile(rf"^(?:what|which)\s+birthdays\s+(?:are|do i have|are there)(?:\s+{_WHEN_LIST_EN})?$"),
    re.compile(rf"^(?:(?:tell me|list|remind me of)\s+)?(?:the\s+|my\s+)?(?:upcoming|next)\s+birthdays(?:\s+{_WHEN_LIST_EN})?$"),
]


def _bday_arg_it(m, who: str) -> str | None:
    from .intent_plus import _num_it
    d = _num_it("1" if m.group("d") == "primo" else m.group("d"))
    if d is None or not 1 <= d <= 31:
        return None
    month = MESI.index(m.group("m")) + 1
    return f"set|{who}|{month}|{d}|{m.group('y') or ''}"


def _bday_arg_en(m, who: str) -> str | None:
    d = int(m.group("d1") or m.group("d2"))
    mon = m.group("m1") or m.group("m2")
    if not 1 <= d <= 31:
        return None
    return f"set|{who}|{MONTHS.index(mon) + 1}|{d}|{m.group('y') or ''}"


def _who_raw(raw: str, who_norm: str) -> str | None:
    """Il «chi» com'e' stato detto («mia sorella Giulia»); niente frasi lunghe (non e' un nome)."""
    w = who_norm.split()
    if not w or len(w) > 5 or re.search(r"\b(?:che|quando|perche|se|ho|hai|ha|sono|e)\b", who_norm):
        return None
    tk = _toks(raw)
    i = None
    for k in range(len(tk) - len(w) + 1):
        if [x for x, _, _ in tk[k:k + len(w)]] == w:
            i = k
            break
    return _cut(raw, tk, i, i + len(w)) if i is not None else who_norm


def _bday_it(raw: str, t: str) -> ToolCall | None:
    if "compleann" not in t and "anni" not in t and "nat" not in t:
        return None
    for k, rx in enumerate(_BDAY_SET):
        m = rx.match(t)
        if m:
            who = "_me" if k >= 3 else _who_raw(raw, m.group("who"))
            if not who:
                return None
            arg = _bday_arg_it(m, who)
            return ToolCall("COMPLEANNO", arg) if arg else None
    for k, rx in enumerate(_BDAY_GET):
        m = rx.match(t)
        if m:
            if k >= 2:
                return ToolCall("COMPLEANNO", "get|_me")
            who = _who_raw(raw, m.group("who"))
            return ToolCall("COMPLEANNO", f"get|{who}") if who else None
    for rx in _BDAY_LIST:
        m = rx.match(t)
        if m:
            return ToolCall("COMPLEANNO", "list|" + (m.group("when") or ""))
    return None


def _bday_en(raw: str, t: str) -> ToolCall | None:
    if "birthday" not in t and "born" not in t:
        return None
    for k, rx in enumerate(_BDAY_SET_EN):
        m = rx.match(t)
        if m:
            who = "_me" if k >= 3 else _who_raw(raw, m.group("who"))
            if not who:
                return None
            arg = _bday_arg_en(m, who)
            return ToolCall("COMPLEANNO", arg) if arg else None
    for k, rx in enumerate(_BDAY_GET_EN):
        m = rx.match(t)
        if m:
            if k >= 2:
                return ToolCall("COMPLEANNO", "get|_me")
            who = _who_raw(raw, m.group("who"))
            return ToolCall("COMPLEANNO", f"get|{who}") if who else None
    for rx in _BDAY_LIST_EN:
        m = rx.match(t)
        if m:
            return ToolCall("COMPLEANNO", "list|" + (m.group("when") or ""))
    return None


# ------------------------------------------------------------------------------------------- diario
_DIARY_ADD = re.compile(r"^(?:scrivi|scrivimi|aggiungi|annota|annotami|metti|segna|segnami)\s+(?:questo\s+|questa cosa\s+)?(?:nel|sul|al)\s+(?:mio\s+)?diario"
                        r"(?:\s+di\s+oggi)?\b[\s,:;.\-–]*(?:che\s+)?(?P<text>.*)$")
_DIARY_DEAR = re.compile(r"^caro\s+diario\b[\s,:;.\-–]*(?P<text>.+)$")
_DIARY_ASK = re.compile(r"^(?:voglio|vorrei|posso|devo|facciamo|scriviamo)\s+(?:scrivere\s+)?(?:nel|sul|il)\s+(?:mio\s+)?diario$|^(?:apri|aprimi)\s+(?:il\s+)?(?:mio\s+)?diario$")
_DIARY_READ = re.compile(r"^(?:leggimi|leggi|rileggimi|rileggi|fammi sentire|dimmi)\s+(?:cosa c e scritto nel\s+|cosa ho scritto nel\s+|il\s+|la pagina del\s+)?(?:mio\s+)?diario"
                         r"(?:\s+(?:di\s+|del\s+|dell\s+)?(?P<when>.+))?$|^(?:cosa|che cosa)\s+(?:ho|avevo)\s+scritto\s+(?:nel|sul)\s+(?:mio\s+)?diario(?:\s+(?P<when2>.+))?$")
_DIARY_ADD_EN = re.compile(r"^(?:write|add|put|note|jot)(?:\s+(?:this|that|it))?(?:\s+down)?\s+(?:in|to|into)\s+(?:my\s+|the\s+)?(?:diary|journal)\b[\s,:;.\-–]*(?:that\s+)?(?P<text>.*)$")
_DIARY_DEAR_EN = re.compile(r"^dear\s+(?:diary|journal)\b[\s,:;.\-–]*(?P<text>.+)$")
_DIARY_ASK_EN = re.compile(r"^(?:i want to|i d like to|let s)\s+write\s+(?:in|to)\s+(?:my\s+|the\s+)?(?:diary|journal)$|^open\s+(?:my\s+|the\s+)?(?:diary|journal)$")
_DIARY_READ_EN = re.compile(r"^(?:read|read me|play back|read back)\s+(?:back\s+)?(?:my\s+|the\s+)?(?:diary|journal)(?:\s+(?:entry|entries|page))?(?:\s+(?:from|for)\s+(?P<when>.+))?$|"
                            r"^what\s+did\s+i\s+write\s+in\s+(?:my\s+|the\s+)?(?:diary|journal)(?:\s+(?P<when2>.+))?$")


def _diary(raw: str, t: str, en: bool) -> ToolCall | None:
    if ("diari" if not en else "diary") not in t and "journal" not in t:
        return None
    from .intent import _fold
    f = _fold(raw).strip()
    for rx in ((_DIARY_ADD_EN, _DIARY_DEAR_EN) if en else (_DIARY_ADD, _DIARY_DEAR)):
        m = rx.match(f)
        if m:
            text = raw.strip()[m.start("text"):m.end("text")].strip(" ,;:-–")
            return ToolCall("DIARIO", "add|" + text)
    if (_DIARY_ASK_EN if en else _DIARY_ASK).match(t):
        return ToolCall("DIARIO", "add|")
    m = (_DIARY_READ_EN if en else _DIARY_READ).match(t)
    if m:
        return ToolCall("DIARIO", "read|" + (m.group("when") or m.group("when2") or ""))
    return None


# ------------------------------------------------------------------------------------------- «cosa ti avevo detto di…?»
_ABOUT = r"(?:di|del|della|dello|dell|dei|degli|delle|su|sul|sulla|sullo|sull|sui|sugli|sulle|a proposito di|a proposito del|a proposito della|riguardo a|riguardo al|riguardo alla)"
_DAY_WORDS = (r"(?P<when>oggi|ieri|l altro ieri|ieri sera|ieri mattina|stamattina|stamani|stasera|lunedi|martedi|mercoledi|giovedi|venerdi|sabato|domenica|"
              r"la settimana scorsa|questa settimana|(?:lunedi|martedi|mercoledi|giovedi|venerdi|sabato|domenica) scors[oa]|(?:il\s+|l\s+)?(?:" + _DAYW + r")\s+(?:" + _MESE + r"))")
_SAID_Q = [
    re.compile(rf"^(?:quando|che giorno|in che giorno)\s+(?:ti\s+)?(?:ho|avevo|abbiamo|avevamo)\s+(?:parlato|detto|raccontato|accennato)\s+(?:qualcosa\s+)?{_ABOUT}\s+(?P<q>.+)$"),
    re.compile(rf"^(?:(?:ti ricordi|ricordi|sai|mi ricordi)\s+)?(?:cosa|che cosa|che|quello che)\s+ti\s+(?:ho|avevo)\s+(?:detto|raccontato)\s+{_ABOUT}\s+(?P<q>.+)$"),
    re.compile(rf"^ti\s+(?:ho|avevo)\s+(?P<mai>mai\s+|gia\s+)?(?:parlato|detto|raccontato)\s+(?:qualcosa\s+)?{_ABOUT}\s+(?P<q>.+)$"),
    re.compile(r"^cerca\s+(?:nei|tra i|nelle|tra le)\s+(?:nostri\s+|nostre\s+)?(?:discorsi|ricordi|conversazioni|chiacchierate)\s+(?:la parola\s+|di\s+|su\s+)?(?P<q>.+)$"),
]
_SAID_DAY = [
    re.compile(rf"^(?:di cosa|di che cosa|di che|cosa|che cosa)\s+(?:abbiamo|avevamo)\s+parlato\s+{_DAY_WORDS}$"),
    re.compile(rf"^(?:cosa|che cosa)\s+ti\s+(?:ho|avevo)\s+(?:detto|raccontato)\s+{_DAY_WORDS}$"),
]
_ABOUT_EN = r"(?:about|of|regarding)"
_DAY_WORDS_EN = (r"(?P<when>today|yesterday|the day before yesterday|last night|this morning|last week|this week|on (?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)|"
                 r"(?:last\s+)?(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)|on (?:" + _MONTH + r") \d{1,2}(?:st|nd|rd|th)?)")
_SAID_Q_EN = [
    re.compile(rf"^when\s+did\s+(?:i|we)\s+(?:tell you|talk to you|speak to you|talk|speak)\s+{_ABOUT_EN}\s+(?P<q>.+)$"),
    re.compile(r"^when\s+did\s+i\s+mention\s+(?P<q>.+)$"),
    re.compile(rf"^(?:(?:do you remember|remember)\s+)?what\s+(?:did\s+)?i\s+(?:tell you|told you|say|said)\s+{_ABOUT_EN}\s+(?P<q>.+)$"),
    re.compile(rf"^(?:did|have)\s+i\s+(?:ever\s+|already\s+)?(?:tell you|told you|talk to you|talked to you|talk|talked)\s+{_ABOUT_EN}\s+(?P<q>.+)$"),
    re.compile(r"^(?:did|have)\s+i\s+(?:ever\s+|already\s+)?mention(?:ed)?\s+(?P<q>.+)$"),
    re.compile(r"^search\s+(?:our|my)\s+(?:conversations|chats|talks)\s+(?:for|about)\s+(?P<q>.+)$"),
]
_SAID_DAY_EN = [
    re.compile(rf"^what\s+did\s+we\s+(?:talk about|discuss|chat about)\s+{_DAY_WORDS_EN}$"),
    re.compile(rf"^what\s+did\s+i\s+(?:tell you|say)\s+{_DAY_WORDS_EN}$"),
]
_ME_Q = re.compile(r"^(?:me|me stesso|me stessa|di me|myself|me myself)$")


def _said(raw: str, t: str, en: bool) -> ToolCall | None:
    if not re.search(r"\b(?:parlato|detto|raccontato|accennato|discorsi|ricordi|conversazioni|chiacchierate|tell|told|talk|talked|mention|mentioned|said|say|discuss|conversations|chats)\b", t):
        return None
    for rx in (_SAID_DAY_EN if en else _SAID_DAY):
        m = rx.match(t)
        if m:
            return ToolCall("RICORDI", "giorno|" + m.group("when"))
    for k, rx in enumerate(_SAID_Q_EN if en else _SAID_Q):
        m = rx.match(t)
        if m:
            q = m.group("q").strip()
            if _ME_Q.match(q) or len(q.split()) > 10 or (not en and re.match(r"^(?:non\s|[a-z]+(?:are|ere|ire)\b)", q)):
                return None                                                       # «cosa ti ho detto di me?» e' «cosa sai di me?» (MEMORIA)
            if not en and k == 2 and not m.group("mai") and not raw.rstrip().endswith("?"):
                return None                                                       # «ti ho detto di chiamare Marco!» non e' una domanda
            tk = _toks(raw)
            n = len(q.split())
            return ToolCall("RICORDI", "cerca|" + _cut(raw, tk, len(tk) - n))
    return None


# ------------------------------------------------------------------------------------------- modalita' privata
_PRIV_ON = [
    re.compile(r"^(?:attiva|accendi|metti|mettiti in|entra in|entriamo in|passa in|passa alla|vai in|andiamo in|usa|imposta)\s+(?:la\s+)?modalita\s+(?:privata|riservata|incognito|in incognito|anonima)$"),
    re.compile(r"^modalita\s+(?:privata|incognito|riservata)(?:\s+(?:attiva|on|accesa|per favore))?$"),
    re.compile(r"^(?:(?:da (?:ora|adesso|qui)(?: in (?:poi|avanti))?|per (?:ora|adesso|un po)|ok|allora)\s+)?non\s+(?:ricordarti|ricordare|segnarti|salvare|memorizzare|registrare|tenere traccia di)\s+"
               r"(?:niente|nulla)(?:\s+(?:di quello che (?:ti )?(?:dico|diciamo)|di questa conversazione|di cio che dico))?$"),
]
_PRIV_OFF = [
    re.compile(r"^(?:disattiva|spegni|esci dalla|esci da|togli la|togli|chiudi la|termina la|basta con la|basta|levami la)\s+(?:la\s+)?modalita\s+(?:privata|riservata|incognito|anonima)$"),
    re.compile(r"^modalita\s+(?:privata|incognito)\s+(?:off|spenta|disattivata|disattiva)$"),
    re.compile(r"^(?:(?:ora|adesso|da adesso|da ora)\s+)?(?:puoi\s+)?(?:tornare a|torna a|ricominciare a|ricomincia a)\s+(?:ricordare|ricordarti le cose|ricordarti quello che (?:ti )?dico|memorizzare|segnarti le cose)"
               r"(?:\s+(?:di nuovo|ancora|come prima))?$|^(?:ora|adesso|da adesso|da ora)\s+puoi\s+(?:ricordare|ricordarti le cose|memorizzare|segnarti le cose)(?:\s+(?:di nuovo|ancora|come prima))?$|"
               r"^puoi\s+(?:ricordare|ricordarti le cose|memorizzare|segnarti le cose)\s+(?:di nuovo|ancora|come prima)$"),
]
_PRIV_STATE = re.compile(r"^(?:sei|stai)\s+(?:in\s+)?modalita\s+privata$|^(?:la\s+)?modalita\s+privata\s+e\s+(?:attiva|accesa)$|^(?:ti stai segnando|stai registrando|stai memorizzando)\s+(?:quello che dico|tutto)$")
_PRIV_ON_EN = [
    re.compile(r"^(?:turn on|switch on|enable|start|activate|go into|enter|use|switch to)\s+(?:the\s+)?(?:private|incognito)\s+mode$"),
    re.compile(r"^(?:go\s+)?(?:incognito|private)(?:\s+mode)?(?:\s+on)?(?:\s+please)?$"),
    re.compile(r"^(?:(?:from now on|for now|for a while)\s+)?(?:don t|do not)\s+(?:remember|save|store|record|keep)\s+(?:anything|what i say)(?:\s+i say)?$"),
]
_PRIV_OFF_EN = [
    re.compile(r"^(?:turn off|switch off|disable|stop|end|exit|leave|quit)\s+(?:the\s+)?(?:private|incognito)\s+mode$"),
    re.compile(r"^(?:private|incognito)\s+mode\s+off$"),
    re.compile(r"^(?:you can\s+)?(?:start\s+|go back to\s+)?remember(?:ing)?\s+(?:things\s+)?(?:again|like before)$"),
]
_PRIV_STATE_EN = re.compile(r"^are\s+you\s+in\s+(?:private|incognito)\s+mode$|^is\s+(?:the\s+)?(?:private|incognito)\s+mode\s+on$|^are\s+you\s+(?:recording|remembering|saving)\s+(?:what i say|this|everything)$")


def _private(t: str, en: bool) -> ToolCall | None:
    if not re.search(r"\b(?:modalita|ricordar\w*|segnart\w*|memorizz\w*|registr\w*|salvare|traccia|private|incognito|remember\w*|record\w*|save|store|saving)\b", t):
        return None
    if any(rx.match(t) for rx in (_PRIV_OFF_EN if en else _PRIV_OFF)):
        return ToolCall("PRIVATA", "off")
    if any(rx.match(t) for rx in (_PRIV_ON_EN if en else _PRIV_ON)):
        return ToolCall("PRIVATA", "on")
    if (_PRIV_STATE_EN if en else _PRIV_STATE).match(t):
        return ToolCall("PRIVATA", "stato")
    return None


# ------------------------------------------------------------------------------------------- come vuoi le risposte (MEMO-07)
_PREFS = [
    ("set", "corte", re.compile(r"^(?:(?:da (?:ora|adesso) in poi|per favore)\s+)?(?:rispondimi|rispondi|parlami|rispondere)\s+(?:in modo\s+)?(?:piu\s+)?(?:breve|brevemente|corto|sintetico|sintetica|"
                                r"conciso|concisa|stringato|in breve|con poche parole|in poche parole|con frasi corte)(?:\s+per favore)?$|^(?:sii|stai)\s+(?:piu\s+)?(?:breve|sintetica|concisa|stringata)$|"
                                r"^(?:fai|fammi|dammi|voglio)\s+(?:delle\s+)?(?:risposte|le risposte)\s+(?:piu\s+)?(?:brevi|corte|sintetiche|concise)$|^(?:le\s+)?risposte\s+(?:piu\s+)?(?:brevi|corte)(?:\s+per favore)?$|"
                                r"^vai\s+(?:dritta|dritto|subito)\s+al\s+punto$|^(?:parli|dici)\s+(?:troppo|tantissimo)$|^(?:sei|e)\s+troppo\s+(?:lunga|prolissa)$|^fai\s+(?:dei\s+)?discorsi\s+troppo\s+lunghi$")),
    ("set", "lunghe", re.compile(r"^(?:(?:da (?:ora|adesso) in poi|per favore)\s+)?(?:rispondimi|rispondi)\s+(?:in modo\s+)?(?:piu\s+)?(?:lungo|completo|dettagliato|approfondito|esaustivo)(?:\s+per favore)?$|"
                                 r"^(?:fai|fammi|dammi|voglio)\s+(?:delle\s+)?(?:risposte|le risposte)\s+(?:piu\s+)?(?:lunghe|complete|dettagliate|approfondite)$|^(?:sei|stai)\s+troppo\s+(?:breve|sintetica|stringata)$")),
    ("unset", "niente_nome", re.compile(r"^(?:puoi\s+)?(?:chiamami|chiamarmi)\s+(?:di nuovo\s+)?per\s+nome(?:\s+di nuovo)?$|^puoi\s+(?:usare|dire)\s+(?:di nuovo\s+)?il\s+mio\s+nome$")),
    ("set", "niente_nome", re.compile(r"^(?:per favore\s+)?non\s+(?:chiamarmi|mi chiamare|dire|usare)\s+(?:per nome|col mio nome|il mio nome|con il mio nome)$|^smetti\s+di\s+(?:chiamarmi per nome|dire il mio nome|usare il mio nome)$")),
    ("unset", "niente_domande", re.compile(r"^(?:ora\s+|adesso\s+)?puoi\s+(?:farmi|fare)\s+(?:di nuovo\s+)?(?:delle\s+)?domande(?:\s+di nuovo)?$")),
    ("set", "niente_domande", re.compile(r"^(?:per favore\s+)?non\s+(?:farmi|mi fare|fare)\s+(?:troppe\s+|piu\s+|tante\s+|sempre\s+)?domande$|^smetti\s+di\s+farmi\s+(?:tutte queste\s+)?domande$|"
                                         r"^(?:basta|niente piu)\s+domande$|^fai\s+troppe\s+domande$")),
    ("unset", "lei", re.compile(r"^(?:dammi|dai|mi dai|puoi darmi|torna a darmi)\s+del\s+tu$")),
    ("set", "lei", re.compile(r"^(?:dammi|dai|mi dai|potresti darmi|puoi darmi)\s+del\s+lei$")),
    ("unset", "niente_battute", re.compile(r"^(?:ora\s+|adesso\s+)?puoi\s+(?:di nuovo\s+)?(?:scherzare|fare battute|fare la spiritosa)(?:\s+di nuovo)?$")),
    ("set", "niente_battute", re.compile(r"^(?:per favore\s+)?non\s+(?:fare|farmi|dire)\s+(?:piu\s+)?(?:battute|scherzi|la spiritosa)$|^smetti\s+di\s+(?:fare battute|scherzare|fare la spiritosa)$|"
                                         r"^(?:sii|stai)\s+(?:piu\s+)?seria$|^basta\s+(?:battute|scherzi)$")),
    ("reset", "", re.compile(r"^(?:rispondi|rispondimi|torna a rispondere)\s+(?:come prima|normale|normalmente|come al solito|come sempre)$|"
                             r"^(?:dimentica|cancella|togli)\s+(?:le mie preferenze|come ti ho chiesto di rispondere)$")),
    ("list", "", re.compile(r"^come\s+ti\s+(?:ho chiesto|avevo chiesto|ho detto)\s+di\s+rispondere$|^(?:quali|che)\s+preferenze\s+(?:hai|ti ho dato|ricordi)(?:\s+per le risposte)?$")),
]
_PREFS_EN = [
    ("set", "corte", re.compile(r"^(?:please\s+)?(?:keep|make)\s+(?:your\s+)?(?:answers|replies|it)\s+(?:short|shorter|brief|briefer|concise)(?:\s+please)?$|^(?:please\s+)?be\s+(?:more\s+)?(?:brief|concise|short)$|"
                                r"^(?:answer|reply)\s+(?:more\s+)?(?:briefly|concisely|in short)$|^shorter\s+answers(?:\s+please)?$|^you\s+talk\s+too\s+much$|^get\s+to\s+the\s+point$")),
    ("set", "lunghe", re.compile(r"^(?:give me|i want)\s+(?:longer|more detailed|fuller)\s+(?:answers|replies)$|^(?:answer|reply)\s+(?:in more detail|at more length)$|^(?:please\s+)?be\s+more\s+detailed$")),
    ("unset", "niente_nome", re.compile(r"^(?:you can\s+)?call\s+me\s+by\s+(?:my\s+)?name(?:\s+again)?$|^you\s+can\s+use\s+my\s+name(?:\s+again)?$")),
    ("set", "niente_nome", re.compile(r"^(?:please\s+)?(?:don t|do not|stop)\s+(?:call(?:ing)?\s+me\s+by\s+(?:my\s+)?name|us(?:e|ing)\s+my\s+name|say(?:ing)?\s+my\s+name)$")),
    ("unset", "niente_domande", re.compile(r"^you\s+can\s+ask\s+(?:me\s+)?questions(?:\s+again)?$")),
    ("set", "niente_domande", re.compile(r"^(?:please\s+)?(?:don t|do not|stop)\s+ask(?:ing)?\s+(?:me\s+)?(?:so many\s+|any\s+|more\s+)?questions$|^no\s+more\s+questions$|^you\s+ask\s+too\s+many\s+questions$")),
    ("unset", "lei", re.compile(r"^(?:you can\s+)?be\s+(?:more\s+)?(?:casual|informal)(?:\s+again)?$")),
    ("set", "lei", re.compile(r"^(?:please\s+)?(?:be|speak|talk)\s+(?:more\s+)?formal(?:ly)?$")),
    ("unset", "niente_battute", re.compile(r"^you\s+can\s+(?:joke|make jokes)(?:\s+again)?$")),
    ("set", "niente_battute", re.compile(r"^(?:please\s+)?(?:don t|do not|stop)\s+(?:make|making|tell|telling)\s+jokes$|^no\s+(?:more\s+)?jokes$|^(?:please\s+)?be\s+(?:more\s+)?serious$")),
    ("reset", "", re.compile(r"^(?:answer|reply)\s+(?:normally|like before|as usual)$|^(?:forget|reset|clear)\s+my\s+(?:reply\s+|answer\s+)?preferences$")),
    ("list", "", re.compile(r"^how\s+did\s+i\s+ask\s+you\s+to\s+(?:answer|reply|talk)$|^what\s+are\s+my\s+(?:reply\s+|answer\s+)?preferences$")),
]


def _prefs(t: str, en: bool) -> ToolCall | None:
    for act, key, rx in (_PREFS_EN if en else _PREFS):
        if rx.match(t):
            return ToolCall("PREFERENZE", f"{act}|{key}")
    return None


# ------------------------------------------------------------------------------------------- parole nuove (VOCE-08)
_WORD_LEARN = re.compile(r"^(?:impara|imparati|memorizza|memorizzati)\s+(?:(?:la|questa|una|il|questo|un)\s+(?:nuova\s+)?(?:parola|nome|termine)(?:\s+nuova|\s+nuovo)?|"
                         r"(?:a scrivere|come si scrive))\b[\s,:;.\-–]*(?P<w>.*)$")
_WORD_FORGET = re.compile(r"^(?:dimentica|scordati|togli|cancella|elimina)\s+la\s+parola\s+(?P<w>.+)$")
_WORD_LIST = re.compile(r"^(?:quali|che)\s+parole\s+(?:hai imparato|ti ho insegnato|hai memorizzato|conosci di nuovo)$|^(?:le\s+)?parole\s+(?:che hai imparato|imparate|che ti ho insegnato)$")
_WORD_LEARN_EN = re.compile(r"^(?:learn|memorize|memorise)\s+(?:(?:the|this|a|a new)\s+(?:new\s+)?(?:word|name|term)|how to (?:spell|write))\b[\s,:;.\-–]*(?P<w>.*)$")
_WORD_FORGET_EN = re.compile(r"^(?:forget|delete|remove)\s+the\s+word\s+(?P<w>.+)$")
_WORD_LIST_EN = re.compile(r"^(?:what|which)\s+words\s+(?:have you learned|have you learnt|did i teach you|have i taught you)$")


def _words(raw: str, t: str, en: bool) -> ToolCall | None:
    if not re.search(r"\b(?:parol\w*|nome|termine|scrivere|scrive|word|words|name|term|spell|write)\b", t):
        return None
    from .intent import _fold
    f = _fold(raw).strip()
    m = (_WORD_LEARN_EN if en else _WORD_LEARN).match(f)
    if m:
        w = raw.strip()[m.start("w"):m.end("w")].strip(" ,;:.!?«»\"'")
        if len(w.split()) > 3:
            return None
        return ToolCall("PAROLA", "impara|" + w)
    m = (_WORD_FORGET_EN if en else _WORD_FORGET).match(t)
    if m:
        tk = _toks(raw)
        return ToolCall("PAROLA", "dimentica|" + _cut(raw, tk, len(tk) - len(m.group("w").split())))
    if (_WORD_LIST_EN if en else _WORD_LIST).match(t):
        return ToolCall("PAROLA", "elenco|")
    return None


# ------------------------------------------------------------------------------------------- ingressi
def detect_it(raw: str, t: str) -> ToolCall | None:
    return (_private(t, False) or _prefs(t, False) or _words(raw, t, False) or _diary(raw, t, False) or _bday_it(raw, t)
            or _place_q_it(raw, t) or _place_set_it(raw, t) or _said(raw, t, False))


def detect_en(raw: str, t: str) -> ToolCall | None:
    return (_private(t, True) or _prefs(t, True) or _words(raw, t, True) or _diary(raw, t, True) or _bday_en(raw, t)
            or _place_q_en(raw, t) or _place_set_en(raw, t) or _said(raw, t, True))


def letters(text: str, en: bool = False) -> str | None:
    """Una parola detta lettera per lettera («S O M N I U M», «esse o emme…», «S-O-M»): la parola, o None se non e' compitata."""
    names_it = {"a": "a", "bi": "b", "ci": "c", "di": "d", "e": "e", "effe": "f", "gi": "g", "acca": "h", "i": "i", "ilunga": "j", "cappa": "k", "elle": "l",
                "emme": "m", "enne": "n", "o": "o", "pi": "p", "cu": "q", "erre": "r", "esse": "s", "ti": "t", "u": "u", "vu": "v", "vi": "v", "doppiavu": "w",
                "vudoppia": "w", "ics": "x", "ipsilon": "y", "igreca": "y", "zeta": "z", "kappa": "k"}
    names_en = {"a": "a", "bee": "b", "be": "b", "see": "c", "cee": "c", "dee": "d", "e": "e", "ef": "f", "eff": "f", "gee": "g", "aitch": "h", "i": "i", "jay": "j",
                "kay": "k", "el": "l", "ell": "l", "em": "m", "en": "n", "o": "o", "oh": "o", "pee": "p", "cue": "q", "queue": "q", "ar": "r", "are": "r", "ess": "s",
                "tee": "t", "you": "u", "u": "u", "vee": "v", "doubleu": "w", "doubleyou": "w", "ex": "x", "why": "y", "wye": "y", "zee": "z", "zed": "z"}
    names = names_en if en else names_it
    s = normalize(text)
    s = re.sub(r"\b(?:i lunga)\b", "ilunga", s)
    s = re.sub(r"\b(?:doppia vu|doppia v|vu doppia)\b", "doppiavu", s)
    s = re.sub(r"\b(?:i greca)\b", "igreca", s)
    s = re.sub(r"\bdouble (?:u|you)\b", "doubleu", s)
    s = re.sub(r"^(?:no\s+|si\s+|yes\s+)?(?:(?:e|si scrive|it s|it is|is|si|allora|cioe|ok)\s+)*", "", s)
    toks = s.split()
    if len(toks) < 2:
        return None
    out = []
    for w in toks:
        if len(w) == 1 and w.isalpha():
            out.append(w)
        elif w in names:
            out.append(names[w])
        elif w.isdigit() and len(w) == 1:
            out.append(w)
        else:
            return None
    return "".join(out) if len(out) >= 2 else None
