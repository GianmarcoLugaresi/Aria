"""Trovare quello che l'utente ha nominato (0.5, correzione 4): dall'elenco degli elementi dell'app davanti (aria_ax.swift, «elenco») al pulsante, al campo o
alla riga giusti. Qui ci sono solo funzioni sui dati, niente Mac.

Un elemento: {"i": indice, "r": ruolo, "t": [nomi], "f": [x, y, larghezza, altezza] in punti, "m": [menu di cui fa parte], "off": spento, "pw": password,
"web": in una pagina, "fuori": non si vede (va fatto scorrere), "dock", "h": un titolo che e' un link, "s": in un foglio o menu aperto sopra, "w": in
un'altra finestra dell'app, "u": dove porta il link (un numero)}. Le parole dell'elemento le ha scritte qualcun altro: servono a confrontare, non si dicono
e non si scrivono nel registro."""
from __future__ import annotations

import difflib
import re

from .screen import _PHRASES, _eq_syn, _syns
from .textutil import normalize

SOGLIA = 0.70                                              # sotto, non e' quello che ha detto: meglio dire che non si vede
PARI = 0.025                                               # due elementi cosi' vicini di punteggio sono «due uguali»: si chiede quale

_VUOTE = {"il", "lo", "la", "l", "i", "gli", "le", "un", "una", "uno", "di", "del", "della", "dello", "dell", "dei", "degli", "delle", "su", "sul", "sulla", "per", "con", "a", "al", "alla", "in", "nel",
          "nella", "da", "dal", "dalla", "e", "the", "an", "of", "to", "on", "for", "and", "with", "my"}
# le icone si chiamano per come sono fatte («la stellina»), ma nell'app hanno il nome di quello che fanno
_ICONE = {
    "stellina": "preferiti|speciale|star|favorite|favourite|bookmark|aggiungi ai preferiti", "stella": "preferiti|speciale|star|favorite|bookmark", "star": "favorite|bookmark|preferiti",
    "cuore": "mi piace|like|favorite|preferiti|heart", "cuoricino": "mi piace|like|favorite|preferiti|heart", "heart": "like|favorite|mi piace", "campanella": "notifiche|notifications|bell|avvisi",
    "bell": "notifications|notifiche", "cestino": "elimina|sposta nel cestino|delete|trash|move to trash|rimuovi", "trash": "delete|elimina|cestino", "trash can": "delete|elimina|cestino",
    "matita": "modifica|edit|scrivi|componi|compose|nuovo messaggio|crea", "pencil": "edit|compose|modifica", "tre puntini": "altro|altre azioni|altre opzioni|menu|more|more actions|more options|opzioni",
    "puntini": "altro|altre azioni|altre opzioni|more|more actions|more options|opzioni", "three dots": "more|more actions|more options|menu|altro", "graffetta": "allega|allega file|attach|attach file|attach files|allegato",
    "paperclip": "attach|attach file|attach files|allega", "aeroplanino": "invia|send", "paper plane": "send|invia", "microfono": "messaggio vocale|registra|voice message|microphone|mic|dettatura",
    "lente": "cerca|ricerca|search|find", "lente di ingrandimento": "cerca|ricerca|search", "lente d ingrandimento": "cerca|ricerca|search", "magnifying glass": "search|cerca|find",
    "rotella": "impostazioni|settings|preferenze|preferences", "rotellina": "impostazioni|settings|preferenze|preferences", "ingranaggio": "impostazioni|settings|preferenze|preferences", "gear": "settings|impostazioni|preferences",
    "casetta": "home|pagina iniziale", "casa": "home|pagina iniziale", "freccia indietro": "indietro|back|precedente|previous", "back arrow": "back|indietro|previous", "freccia avanti": "avanti|forward|successivo|next",
    "forward arrow": "forward|avanti|next", "x": "chiudi|close", "crocetta": "chiudi|close", "croce": "chiudi|close", "piu": "aggiungi|nuovo|nuova|add|new|crea", "plus": "add|new|aggiungi|nuovo",
    "carrello": "cart|basket|shopping cart|vai al carrello", "cart": "shopping cart|basket|carrello", "omino": "account|profilo|profile|accedi", "dischetto": "salva|save", "faccina": "emoji|smile|emoticon|faccine",
    "smiley": "emoji|smile|emoticon", "macchina fotografica": "fotocamera|camera|foto", "fotocamera": "camera|foto", "cornetta": "chiama|chiamata|call|audio call|chiamata vocale", "telefono": "chiama|chiamata|call",
    "videocamera": "videochiamata|video|video call|start video", "lucchetto": "blocca|lock|sicurezza", "stampante": "stampa|print", "freccetta": "espandi|mostra altro|expand|more|apri",
    "triangolino": "riproduci|play", "play": "riproduci|avvia", "pausa": "pause", "quadratino": "stop|ferma",
}
_CAMPI = {                                                 # come si chiama un campo per l'utente -> come puo' chiamarsi nell'app
    "destinatario": "a|to|destinatari|recipients|recipient|aggiungi destinatari|aggiungi persone", "destinatari": "a|to|destinatario|recipients", "recipient": "to|recipients|a|destinatari", "recipients": "to|a|destinatari",
    "a": "to|destinatari", "to": "recipients|a|destinatari", "oggetto": "subject", "subject": "oggetto", "testo": "corpo|corpo del messaggio|message body|messaggio|body|message|scrivi un messaggio|content",
    "messaggio": "corpo del messaggio|message body|scrivi un messaggio|scrivi messaggio|message|type a message|write a message|testo|imessage|messaggio di testo", "corpo": "corpo del messaggio|message body|body|messaggio",
    "message": "type a message|write a message|message body|messaggio|imessage|text message|corpo del messaggio", "body": "message body|corpo del messaggio", "utente": "nome utente|username|user name|user|email|account|login",
    "nome utente": "username|user name|utente|user", "user": "username|nome utente|user name", "username": "user name|nome utente|utente", "email": "e mail|mail|posta elettronica|indirizzo email|email address|e mail address",
    "mail": "email|e mail|indirizzo email|email address", "posta": "email|e mail", "telefono": "numero di telefono|cellulare|phone|phone number|mobile", "phone": "phone number|telefono|mobile", "numero": "numero di telefono|number|phone",
    "nome": "name|first name|nome e cognome|full name|il tuo nome", "name": "full name|first name|nome|your name", "cognome": "last name|surname|family name", "surname": "last name|cognome|family name", "last name": "surname|cognome",
    "indirizzo": "address|via|street|indirizzo di casa|street address", "address": "street address|indirizzo|street", "citta": "city|town|comune|localita", "city": "citta|town", "cap": "codice postale|zip|postal code|zip code",
    "data": "date|giorno|data di nascita", "date": "data|day", "importo": "amount|somma|euro|quantita", "amount": "importo|sum|value", "codice": "code|codice di verifica|verification code|codice promozionale", "code": "codice|verification code|promo code",
    "note": "notes|commenti|commento|annotazioni", "notes": "note|comments|comment", "commento": "comment|commenti|aggiungi un commento|add a comment|scrivi un commento", "comment": "commento|add a comment|comments",
    "titolo": "title|intestazione", "title": "titolo|heading", "partenza": "from|da|origine|where from", "destinazione": "to|a|where to|arrivo",
}
_CERCA = re.compile(r"\b(?:cerca|ricerca|ricerche|search|find|trova)\b")

RUOLI_CAMPO = {"AXTextField", "AXTextArea", "AXSearchField", "AXComboBox"}
_INTERATTIVI = {"AXButton", "AXMenuButton", "AXPopUpButton", "AXLink", "AXCheckBox", "AXRadioButton", "AXTab", "AXSwitch", "AXToggle", "AXMenuItem", "AXMenuBarItem", "AXDisclosureTriangle", "AXSegmentedControl",
                "AXDockItem", "AXSlider", "AXIncrementor", "AXColorWell"} | RUOLI_CAMPO
_RUOLI = {"pulsante": {"AXButton", "AXMenuButton", "AXPopUpButton", "AXRadioButton", "AXSwitch", "AXToggle", "AXSegmentedControl", "AXDisclosureTriangle", "AXTab"}, "link": {"AXLink"},
          "scheda": {"AXTab", "AXRadioButton", "AXTabGroup"}, "casella": {"AXCheckBox", "AXSwitch", "AXToggle", "AXRadioButton"}, "campo": RUOLI_CAMPO, "menu": {"AXMenuBarItem", "AXPopUpButton", "AXMenuButton"},
          "voce": {"AXMenuItem", "AXRow", "AXCell", "AXRadioButton", "AXLink", "AXTab"}, "icona": {"AXImage", "AXButton", "AXMenuButton", "AXLink", "AXDockItem", "AXPopUpButton", "AXCheckBox"}}
_TESTI = {"AXStaticText", "AXGroup", "AXHeading", "AXImage", "AXTabGroup", "AXValueIndicator"}
RIGHE = {"AXRow", "AXCell"}


# ------------------------------------------------------------------------------------------------ quanto un nome somiglia a quello detto
def _piene(t: str) -> list[str]:
    w = t.split()
    return [x for x in w if x not in _VUOTE] or w


def _parola(a: str, b: str) -> float:
    """Due parole: uguali 1, la stessa cosa in un'altra lingua 0,95, quasi uguali (singolare/plurale, una lettera capita male) 0,88."""
    if a == b:
        return 1.0
    if any(_eq_syn(s, b) for s in _syns(a)):
        return 0.95
    if len(a) >= 5 and len(b) >= 5 and not (a.isdigit() or b.isdigit()):
        if a[:-1] == b[:-1] or (min(len(a), len(b)) >= 7 and a[:6] == b[:6] and abs(len(a) - len(b)) <= 3):
            return 0.9
        if difflib.SequenceMatcher(None, a, b).ratio() >= 0.86:
            return 0.86
    return 0.0


def _confronta(cosa: list[str], nome: list[str]) -> float:
    """Tutte le parole dette ci devono essere; quelle in piu' nel nome abbassano il punteggio (di poco, se il nome comincia cosi')."""
    if not cosa or not nome or len(cosa) > len(nome):
        return 0.0
    libere, voti, posti = list(range(len(nome))), [], []
    for w in cosa:
        meglio = max(((_parola(w, nome[k]), -k) for k in libere), default=(0.0, 0))
        if meglio[0] <= 0:
            return 0.0
        voti.append(meglio[0])
        posti.append(-meglio[1])
        libere.remove(-meglio[1])
    q, extra = sum(voti) / len(voti), len(nome) - len(cosa)
    if extra == 0:
        return q * (0.98 if posti == sorted(posti) else 0.92)
    if posti == list(range(len(cosa))):
        return q * 0.93 - 0.012 * min(extra, 9)
    return q * 0.87 - 0.015 * min(extra, 10)


def somiglia(cosa: str, nome: str, altri: dict[str, str] | None = None) -> float:
    """Da 0 a 1: quanto il nome di un elemento e' quello che l'utente ha detto. «Salva con nome» e «Save As…» sono la stessa cosa."""
    a, b = normalize(cosa), normalize(nome)
    if not a or not b:
        return 1.0 if cosa.strip() and cosa.strip() == nome.strip() else 0.0                                    # «+», «×»
    if a == b:
        return 1.0
    ca, cb = _piene(a), _piene(b)
    if ca == cb:
        return 0.99
    s = _confronta(ca, cb)
    frasi = list(_PHRASES.get(a, ()))
    for t in (altri, _ICONE):
        k = next((x for x in (a, " ".join(ca)) if t and x in t), None)
        frasi += t[k].split("|") if t and k else []
    for j, alt in enumerate(frasi):
        if normalize(alt) == b:
            s = max(s, 0.955 - 0.002 * j)
        else:
            s = max(s, _confronta(_piene(normalize(alt)), cb) - 0.06)
    return s


def voto(e: dict, cosa: str, altri: dict[str, str] | None = None) -> float:
    return max((somiglia(cosa, t, altri) - 0.01 * j for j, t in enumerate(e.get("t", [])[:5])), default=0.0)


# ------------------------------------------------------------------------------------------------ dove sta
def centro(e: dict) -> tuple[float, float]:
    x, y, w, h = e["f"]
    return x + w / 2, y + h / 2


def _dentro(p: tuple[float, float], f: list[float]) -> bool:
    return f[0] - 1 <= p[0] <= f[0] + f[2] + 1 and f[1] - 1 <= p[1] <= f[1] + f[3] + 1


def _stesso_posto(a: dict, b: dict) -> bool:
    return bool(a.get("dock")) == bool(b.get("dock")) and (a.get("m") or []) == (b.get("m") or []) and (_dentro(centro(a), b["f"]) or _dentro(centro(b), a["f"])) and a.get("w", 0) == b.get("w", 0)


def _verso(p: str, e: dict, finestra: list[float] | None) -> float:
    """Quanto e' lontano dall'angolo detto («in alto a destra»): piu' piccolo = meglio."""
    if not finestra or finestra[2] < 1 or finestra[3] < 1:
        return 0.0
    x, y = centro(e)
    x, y = (x - finestra[0]) / finestra[2], (y - finestra[1]) / finestra[3]
    d = 0.0
    if re.search(r"\balto\b|\btop\b", p):
        d += y
    if re.search(r"\bbasso\b|\bbottom\b", p):
        d += 1 - y
    if re.search(r"\bdestra\b|\bright\b", p):
        d += 1 - x
    if re.search(r"\bsinistra\b|\bleft\b", p):
        d += x
    if re.search(r"\bcentro\b|\bmezzo\b|\bmiddle\b|\bcent(?:er|re)\b", p):
        d += abs(x - 0.5) + abs(y - 0.5)
    return d


def lettura(el: list[dict]) -> list[dict]:
    """Nell'ordine in cui si leggono: dall'alto in basso e, sulla stessa riga, da sinistra a destra."""
    righe: list[list[dict]] = []
    for e in sorted(el, key=lambda e: e["f"][1] + e["f"][3] / 2):
        y = e["f"][1] + e["f"][3] / 2
        if righe and abs(y - sum(centro(r)[1] for r in righe[-1]) / len(righe[-1])) < max(12.0, min(e["f"][3], righe[-1][0]["f"][3]) / 2):
            righe[-1].append(e)
        else:
            righe.append([e])
    return [e for r in righe for e in sorted(r, key=lambda e: e["f"][0])]


# ------------------------------------------------------------------------------------------------ «il primo risultato», «il terzo video», «l'ultimo file»
_POSTI = {"primo": 1, "prima": 1, "primi": 1, "prime": 1, "secondo": 2, "seconda": 2, "terzo": 3, "terza": 3, "quarto": 4, "quarta": 4, "quinto": 5, "quinta": 5, "sesto": 6, "sesta": 6, "settimo": 7, "settima": 7,
          "ottavo": 8, "ottava": 8, "nono": 9, "nona": 9, "decimo": 10, "decima": 10, "ultimo": -1, "ultima": -1, "ultimi": -1, "ultime": -1, "penultimo": -2, "penultima": -2,
          "first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7, "eighth": 8, "ninth": 9, "tenth": 10, "last": -1}
_DI_CHE = {"pulsante": r"pulsant[ei]|botton[ei]|buttons?", "scheda": r"sched[ae]|tabs?", "campo": r"camp[oi]|casell[ae]|fields?|box(?:es)?", "casella": r"spunt[ae]|checkbox(?:es)?",
           "riga": r"file|files|cartell[ae]|folders?|document[oi]|documents?|messagg[io]o?|messages?|mail|email|emails|not[ae]|notes?|chat|chats|conversazion[ei]|conversations?|rig[ah]e?|rows?|voc[ei]|contatt[oi]|contacts?|"
                   r"event[oi]|events?|promemoria|reminders?|nom[ei]|names?|element[oi]|items?"}


# parole che non dicono come si chiama: «il primo risultato», «il terzo video», «l'ultima foto»
_GENERICI = re.compile(r"risultat[oi]|results?|video|videos|filmat[oi]|links?|articol[oi]|articles?|notizi[ae]|news|stor(?:y|ies)|posts?|cos[ae]|things?|ones?|immagin[ei]|images?|pictures?|foto|photos?|prodott[oi]|products?|"
                       r"canzon[ei]|bran[oi]|songs?|tracks?|tracc[ei]a?|album|playlists?|episodi?o?|episodes?|comment[oi]|comments?|pagin[ae]|pages?|rispost[ae]|answers?|annunci?o?|offert[ae]|sit[oi]|sites?|opzion[ei]|options?|"
                       r"scelt[ae]|choices?|icon[ae]|icons?|film|movies?|giorn[oi]|days?|suggeriment[oi]|suggestions?")
# …e parole che dicono solo dove: «il primo risultato di Google», «il primo file della lista»
_LUOGO = re.compile(r"(?:(?:d\w*|in|nel\w*|su\w*|of|on|from|in the|on the)\s+)*(?:list[ae]|elenco|pagina|finestra|cartella|ricerca|google|youtube|amazon|alto|basso|cima|fondo|destra|sinistra|page|window|folder|search|top|bottom|left|right|"
                    r"che\s+(?:trovi|vedi|compare|c)|you\s+(?:find|see))\b.*")


def ordinale(x: str) -> tuple[int, str, str]:
    """«primo risultato» -> (1, "", "") · «ultimo file» -> (-1, "riga", "") · «terzo pulsante» -> (3, "pulsante", "") · «secondo OK» -> (2, "", "ok") ·
    «primo messaggio di Sara» -> (1, "riga", "sara"). 0 = non e' un ordinale."""
    w = [t for t in normalize(x).split() if t not in ("il", "la", "lo", "l", "i", "gli", "le", "the", "very")]
    if not w or w[0] not in _POSTI:
        return 0, "", ""
    n, resto = _POSTI[w[0]], w[1:]

    def nome(parole: list[str]) -> str:
        t = " ".join(parole)
        return " ".join(_piene(t)) if t and not _LUOGO.fullmatch(t) else ""

    if not resto or re.match(r"(?:d\w*|in|nel\w*|su\w*|of|on|from|che|you)$", resto[0]) and _LUOGO.fullmatch(" ".join(resto)):     # «il primo in alto», «il primo della lista»
        return n, "", ""
    for k, rx in (("", _GENERICI), *_DI_CHE.items()):
        if re.fullmatch(rx, resto[0]):
            return n, k, nome(resto[1:])
        if len(resto) > 1 and re.fullmatch(rx, resto[-1]):                                                       # («first search result», «second OK button»)
            return n, k, nome(resto[:-1])
    return n, "", " ".join(resto)


def _vicini_uguali(el: list[dict]) -> list[dict]:
    """Toglie i doppioni (la miniatura e il titolo dello stesso video portano allo stesso posto)."""
    out: list[dict] = []
    for e in el:
        if any((e.get("u") and e.get("u") == o.get("u")) or _stesso_posto(e, o) for o in out):
            continue
        out.append(e)
    return out


def in_ordine(elementi: list[dict], di_che: str = "") -> list[dict]:
    """Gli elementi da contare per «il primo», «il secondo»…: i risultati di una pagina, le righe di un elenco, oppure i pulsanti, se lo ha detto."""
    vivi = [e for e in elementi if not e.get("off") and not e.get("m") and not e.get("dock") and not e.get("w") and e["r"] not in ("AXMenuBarItem", "AXMenuItem") and e["f"][2] > 8 and e["f"][3] > 6]
    sopra = [e for e in vivi if e.get("s")]
    vivi = sopra if len(sopra) >= 2 else vivi
    if di_che in ("pulsante", "scheda", "campo", "casella"):
        ruoli = {"AXCheckBox", "AXSwitch", "AXToggle"} if di_che == "casella" else {"AXTab", "AXRadioButton"} if di_che == "scheda" else {"AXButton", "AXMenuButton", "AXPopUpButton"} if di_che == "pulsante" else RUOLI_CAMPO
        return lettura([e for e in vivi if e["r"] in ruoli])
    web = [e for e in vivi if e.get("web")]
    gruppi: dict[tuple, list[dict]] = {}
    for e in (x for x in vivi if x["r"] in RIGHE and x.get("t")):
        gruppi.setdefault((e["r"], round(e["f"][0] / 6), round(e["f"][2] / 12)), []).append(e)
    righe = max(gruppi.values(), key=lambda g: sum(e["f"][2] * e["f"][3] for e in g), default=[])          # l'elenco grande, non la barra laterale
    righe = [e for e in righe if not any(o is not e and o["r"] == e["r"] and _dentro(centro(e), o["f"]) and o["f"][2] * o["f"][3] > 2 * e["f"][2] * e["f"][3] for o in righe)]
    titoli = _vicini_uguali([e for e in lettura([e for e in web if e["r"] == "AXLink" and e.get("h")])])
    if di_che == "riga" and righe and (not web or len(righe) >= 2 or not titoli):
        return lettura(righe)
    if len(titoli) >= 2 or (titoli and di_che != "riga"):
        return titoli
    if righe:
        return lettura(righe)
    lunghi = _vicini_uguali([e for e in lettura([e for e in web if e["r"] == "AXLink" and max((len(t) for t in e.get("t", [])), default=0) >= 18])])
    if lunghi:
        return lunghi
    return _vicini_uguali(lettura([e for e in (web or vivi) if e["r"] == "AXLink"] or [e for e in vivi if e["r"] in ("AXImage", "AXStaticText") and e.get("t")]))


# ------------------------------------------------------------------------------------------------ la scelta
def trova(elementi: list[dict], m: dict, finestra: list[float] | None = None) -> tuple[list[dict], bool]:
    """(i candidati, spento). Uno solo = trovato. Piu' d'uno = si chiamano uguali: si chiede quale. Nessuno e spento=True: c'e', ma adesso non si puo' premere."""
    x, k, d, p = str(m.get("x", "")), m.get("k", ""), m.get("d", ""), m.get("p", "")
    if m.get("o") and not any(voto(e, x) >= 0.97 for e in elementi if not e.get("pw")):                       # («Prima pagina» puo' essere un pulsante che si chiama proprio cosi')
        n, di_che, nome = ordinale(x)
        di_che = di_che or (k if k in ("pulsante", "scheda", "campo", "casella") else "")
        if n and nome:                                         # «il secondo OK»: tra quelli che si chiamano cosi'
            tra, spento = trova([e for e in elementi if di_che != "riga" or e["r"] in RIGHE or e.get("web")], {"x": nome, "d": d, **({"k": di_che} if di_che and di_che != "riga" else {})}, finestra)
            if len(tra) >= abs(n):
                return [tra[n - 1 if n > 0 else n]], False
            if spento:
                return [], True
        fila = in_ordine(elementi, di_che) if n and not nome else []
        if n and len(fila) >= abs(n):
            return [fila[n - 1 if n > 0 else n]], False
        if not re.search(r"\w+\s+\w+", normalize(x)):
            return [], False
    if k == "campo":
        c = campi(elementi, x)
        return (c, False)
    voti: list[tuple[float, dict]] = []
    nel_menu = d[5:] if d.startswith("menu:") else ""
    for e in elementi:
        menu = e["r"] in ("AXMenuItem", "AXMenuBarItem")
        if (d == "dock") != bool(e.get("dock")) or (d.startswith("menu") and not menu) or e.get("pw"):
            continue
        if nel_menu and not (e.get("m") and somiglia(nel_menu, e["m"][0]) >= 0.85):
            continue
        v = voto(e, x)
        if v < SOGLIA:
            continue
        r = e["r"]
        if k and k in _RUOLI:
            v += 0.06 if r in _RUOLI[k] else -0.10 if r in _TESTI and k != "icona" else -0.04
        else:
            v += 0.03 if r in _INTERATTIVI else 0.01 if r in RIGHE else -0.04
        if r in RUOLI_CAMPO:
            v -= 0.03                                          # «clicca su Cerca»: prima il pulsante, poi il campo che si chiama cosi'
        if e.get("m") and not d.startswith("menu") and k not in ("voce", "menu") and not e.get("s"):
            v -= 0.08                                          # una voce chiusa dentro un menu viene dopo quello che si vede
        v += (0.05 if e.get("s") else 0) - (0.05 if e.get("w") else 0) - (0.015 if e.get("fuori") else 0)
        voti.append((v, e))
    voti.sort(key=lambda t: (-t[0], t[1]["f"][2] * t[1]["f"][3]))
    unici: list[tuple[float, dict]] = []
    for v, e in voti:                                          # il testo dentro il pulsante, la riga che contiene il nome: e' sempre lo stesso posto
        if not any(_stesso_posto(e, o) for _v, o in unici):
            unici.append((v, e))
    if not unici:
        return [], False
    accesi = [(v, e) for v, e in unici if not e.get("off")]
    if not accesi or (unici[0][1].get("off") and accesi[0][0] < unici[0][0] - 0.06):
        return [], True
    cima = accesi[0][0]
    pari = [e for v, e in accesi if v >= cima - PARI]
    if p:
        migliori = [e for v, e in accesi if v >= cima - 0.15]
        return [min(migliori, key=lambda e: _verso(p, e, finestra))], False
    for prova in (lambda e: e.get("s"), lambda e: not e.get("w"), lambda e: not e.get("fuori")):
        resto = [e for e in pari if prova(e)]
        pari = resto or pari
    dove = {e.get("u") for e in pari}
    if len(dove) == 1 and None not in dove:
        pari = pari[:1]                                        # due link uguali che portano nello stesso posto: uno vale l'altro
    return lettura(pari), False


def campi(elementi: list[dict], nome: str) -> list[dict]:
    """I campi di testo con quel nome («nome», «oggetto», «@cerca»), il migliore per primo; con nome vuoto, quello grande (il corpo del documento o del messaggio)."""
    tutti = [e for e in elementi if e["r"] in RUOLI_CAMPO and not e.get("pw") and not e.get("off")]
    davanti = [e for e in tutti if not e.get("w")]
    tutti = [e for e in davanti if e.get("s")] or davanti or tutti
    if nome == "@cerca":
        c = [(1.0 if e["r"] == "AXSearchField" else 0.9 if any(_CERCA.search(normalize(t)) for t in e.get("t", [])) else 0.0, e) for e in tutti]
        c = [(v + (0.2 if e.get("web") else 0) - (0.1 if e.get("fuori") else 0), e) for v, e in c if v]
        return [e for _v, e in sorted(c, key=lambda t: -t[0])]
    if nome == "@url":
        return [e for e in tutti if not e.get("web") and any(re.search(r"\b(?:indirizz[oi]|address|url)\b", normalize(t)) for t in e.get("t", []))]
    if not nome:
        c = sorted(tutti, key=lambda e: (-(e["r"] == "AXTextArea"), bool(e.get("fuori")), -e["f"][2] * e["f"][3]))
        c = [e for e in c if not any(_CERCA.search(normalize(t)) for t in e.get("t", [])) and e["r"] != "AXSearchField"] or c
        return c[:1] if len([e for e in c if e["r"] == "AXTextArea"]) == 1 or len(c) == 1 else []
    voti = []
    for e in tutti:
        v = voto(e, nome, _CAMPI)
        if v >= SOGLIA:
            voti.append((v - (0.02 if e.get("fuori") else 0), e))
    voti.sort(key=lambda t: -t[0])
    if voti:
        return [e for v, e in voti if v >= voti[0][0] - PARI]
    soli = [e for e in tutti if e["r"] != "AXSearchField" and not any(_CERCA.search(normalize(t)) for t in e.get("t", [])) and not e.get("fuori")]
    return soli if len(soli) == 1 and not soli[0].get("t") else []                                            # un campo solo e senza nome: non puo' essere che quello


def da_numerare(elementi: list[dict], massimo: int = 99) -> list[dict]:
    """«mostra i numeri»: tutto quello che si puo' cliccare e che si vede, nell'ordine di lettura."""
    vivi = [e for e in elementi if e["r"] in (_INTERATTIVI | RIGHE) - {"AXMenuItem", "AXMenuBarItem"} and not e.get("off") and not e.get("pw") and not e.get("fuori") and not e.get("dock") and not e.get("w")
            and e["f"][2] >= 8 and e["f"][3] >= 8]
    sopra = [e for e in vivi if e.get("s")]
    vivi = sorted(sopra or vivi, key=lambda e: (e["r"] in RIGHE, e["f"][2] * e["f"][3]))
    out: list[dict] = []
    for e in vivi:                                              # una riga con dei pulsanti dentro resta: ha senso sia lei sia loro; due cose nello stesso punto no
        x, y = centro(e)
        if all(abs(x - centro(o)[0]) > 14 or abs(y - centro(o)[1]) > 10 for o in out):
            out.append(e)
    return lettura(out)[:massimo]


def lo_stesso(elementi: list[dict], prima: dict) -> dict | None:
    """Lo stesso elemento in un elenco rifatto poco dopo: stesso ruolo, stesso nome, stesso posto (o quasi)."""
    x, y = centro(prima)
    c = [e for e in elementi if e["r"] == prima["r"] and (e.get("t") or [""])[0] == (prima.get("t") or [""])[0] and abs(centro(e)[0] - x) < 30 and abs(centro(e)[1] - y) < 30]
    return min(c, key=lambda e: abs(centro(e)[0] - x) + abs(centro(e)[1] - y)) if c else None
