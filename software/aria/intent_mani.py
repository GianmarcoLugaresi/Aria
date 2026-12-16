"""Le mani di Aria, la parte che capisce (0.5, correzione 4): «clicca su Salva», «scrivi Mario nel campo nome», «premi invio», «scorri giù», e piu' cose in
fila: «apri Note, scrivi comprare il latte e premi invio».

Qui ci sono solo regole sul testo (niente Mac): la frase diventa una lista di «mosse», che mani.py fa una dopo l'altra. Una mossa e' un dizionario:
  {"f":"apri","x":"Note"}  {"f":"sito","x":"YouTube","a":"Safari"}  {"f":"web","e":"youtube","x":"gatti","a":"Safari"}  {"f":"cartella","x":"downloads"}
  {"f":"clicca","x":"Salva","k":"pulsante","n":2,"b":"destro","d":"dock"}   x = «#7» il numero 7, «@qui» dove sta il mouse; {"f":"apri_el",…} = lo apre (doppio clic nel Finder)
  {"f":"scrivi","x":"ciao","c":"nome"}  {"f":"componi","x":"una poesia sul mare"}  {"f":"incolla","c":"cerca"}  {"f":"capo"}  {"f":"svuota"}  {"f":"togli","x":"cmd+c"}
  {"f":"tasti","x":"cmd+s","n":1}  {"f":"voce","x":"indietro"}  {"f":"scorri","x":"giu","n":7}  {"f":"cerca","x":"Anna"}  {"f":"trova","x":"prezzo"}  {"f":"nuovo"}
  {"f":"trascina","x":"Pacco","y":"Scatola"}  {"f":"numeri","x":"si"}  {"f":"aspetta","n":2}  {"f":"invia"}  {"f":"fai","t":"MUSICA","a":"play"}  {"f":"?","x":"pezzo non capito"}

Il punto difficile e' dove finisce il testo da scrivere: «scrivi pane, latte e uova e premi invio» e' un testo solo e poi un tasto. Regola: dentro un testo
dettato, una virgola o una «e» contano come fine solo se quello che segue e' TUTTO un comando riconosciuto (premi invio, clicca su…, salva, apri Note…).
"""
from __future__ import annotations

import json
import re
from typing import Callable

from . import i18n
from .textutil import ToolCall, normalize

Base = Callable[[str], "ToolCall | None"]
MAX_MOSSE = 14
MAX_TESTO = 600

_ACC = str.maketrans("àáâäãèéêëìíîïòóôöõùúûüçñ’‘“”«»`´", "aaaaaeeeeiiiiooooouuuucn''\"\"\"\"''")


def piega(s: str) -> str:
    """Minuscolo e senza accenti, ma lungo uguale: i pezzi trovati si ritagliano dal testo com'e' stato detto."""
    return "".join(c.lower() if len(c.lower()) == 1 else c for c in s).translate(_ACC)


def _n(s: str) -> str:
    return re.sub(r"\s+", " ", normalize(s)).strip()


# =================================================================================================== le parole delle due lingue
_NUM = {"it": {"un": 1, "una": 1, "uno": 1, "due": 2, "tre": 3, "quattro": 4, "cinque": 5, "sei": 6, "sette": 7, "otto": 8, "nove": 9, "dieci": 10, "undici": 11, "dodici": 12,
               "quindici": 15, "venti": 20, "trenta": 30},
        "en": {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
               "fifteen": 15, "twenty": 20, "thirty": 30}}


def _numeri_interi() -> None:
    """«ventitré», «trentotto», «twenty one»: servono per «clicca il ventitré» dopo «mostra i numeri»."""
    it = "uno due tre quattro cinque sei sette otto nove dieci undici dodici tredici quattordici quindici sedici diciassette diciotto diciannove".split()
    en = "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
    _NUM["it"].update({w: i + 1 for i, w in enumerate(it)})
    _NUM["en"].update({w: i + 1 for i, w in enumerate(en)})
    for k, (a, b) in enumerate(zip("venti trenta quaranta cinquanta sessanta settanta ottanta novanta".split(), "twenty thirty forty fifty sixty seventy eighty ninety".split())):
        _NUM["it"][a] = _NUM["en"][b] = (k + 2) * 10
        for u in range(1, 10):
            _NUM["it"][(a[:-1] if u in (1, 8) else a) + it[u - 1]] = (k + 2) * 10 + u
            _NUM["en"][f"{b} {en[u - 1]}"] = (k + 2) * 10 + u


_numeri_interi()
_MOD = {"comando": "cmd", "command": "cmd", "cmd": "cmd", "mela": "cmd", "commando": "cmd", "opzione": "alt", "option": "alt", "alt": "alt", "controllo": "ctrl", "control": "ctrl",
        "ctrl": "ctrl", "shift": "shift", "maiusc": "shift", "maiuscole": "shift", "maiuscolo": "shift", "fn": "fn"}
_TASTI = {
    "it": {"invio": "return", "enter": "return", "return": "return", "esc": "esc", "escape": "esc", "tab": "tab", "tabulazione": "tab", "tabulatore": "tab", "spazio": "space",
           "barra spaziatrice": "space", "barra spazio": "space", "la barra spaziatrice": "space", "backspace": "delete", "cancella": "delete", "canc": "delete", "freccia su": "up",
           "freccia giu": "down", "freccia in su": "up", "freccia in giu": "down", "freccia in alto": "up", "freccia in basso": "down", "freccia alto": "up", "freccia basso": "down",
           "freccia destra": "right", "freccia sinistra": "left", "freccia a destra": "right", "freccia a sinistra": "left", "pagina su": "pageup", "pagina giu": "pagedown",
           "inizio": "home", "fine": "end"},
    "en": {"enter": "return", "return": "return", "esc": "esc", "escape": "esc", "tab": "tab", "space": "space", "space bar": "space", "spacebar": "space", "backspace": "delete",
           "delete": "delete", "up arrow": "up", "down arrow": "down", "left arrow": "left", "right arrow": "right", "arrow up": "up", "arrow down": "down", "arrow left": "left",
           "arrow right": "right", "up": "up", "down": "down", "left": "left", "right": "right", "page up": "pageup", "page down": "pagedown", "home": "home", "end": "end"}}
_SEGNI_TASTO = {"piu": "+", "plus": "+", "meno": "-", "minus": "-", "virgola": ",", "comma": ",", "punto": ".", "period": "."}
_FRECCE = {"su": "up", "giu": "down", "destra": "right", "sinistra": "left"}

# cortesie e attacchi: «Aria, per favore, ora clicca…», «mi puoi scrivere…»
_AVVIO = {"it": re.compile(r"^(?:(?:(?:ehi|hey|ok|okay|aria|allora|ora|adesso|poi|e|ecco|si|bene|dai|senti|ascolta|quindi|dopo|infine|subito|per favore|per piacere|perfavore)\b|"
                           r"(?:forza|perfetto|benissimo|ottimo|brava|ciao|no|scusa)\b(?=\s*[,.!]+\s)|vai\b(?=\s*[,.!]+\s+(?:clicca|premi|scrivi|digita|apri|cerca|seleziona|trascina|chiudi|metti)\b))[\s,.!]*)+"),
          "en": re.compile(r"^(?:(?:(?:hey|ok|okay|aria|so|now|then|and|yes|well|please|next|after that|finally)\b|(?:great|perfect|good|hi|hello|no|sorry)\b(?=\s*[,.!]+\s))[\s,.!]*)+")}
_PUOI = {"it": re.compile(r"^(?:(?:mi\s+)?(?:puoi|potresti|riesci a|sai|devi|dovresti)|vorrei che|voglio che|prova a|provi a|mi)\s+"),
         "en": re.compile(r"^(?:(?:can|could|would|will)\s+you\s+(?:please\s+)?|i want you to\s+|i need you to\s+|try to\s+|go ahead and\s+)")}
_CODA = {"it": re.compile(r"[\s,.]*\b(?:per favore|per piacere|perfavore|grazie(?: mille| tante)?|aria|subito|adesso|ora)\s*$"),
         "en": re.compile(r"[\s,.]*\b(?:please|thanks(?: a lot)?|thank you(?: very much| so much)?|aria|now)\s*$")}
# «Compra ora», «Iscriviti adesso», «Buy now»: li' «ora» fa parte del nome del pulsante, non vuol dire «fallo ora»
_PROPRIO_ORA = re.compile(r"\b(?:compra|acquista|ordina|prenota|paga|iscriviti|abbonati|registrati|scarica|installa|aggiorna|riavvia|prova|inizia|partecipa|accedi|guarda|ascolta|leggi|dona|"
                          r"buy|shop|order|book|pay|subscribe|sign up|register|join|download|install|update|upgrade|restart|try|start|watch|listen|read|donate|apply|get it)\s+(?:ora|adesso|subito|now)\s*$")


def _coda(f: str, lg: str) -> re.Match | None:
    """«…per favore», «…adesso» in fondo alla frase: parole di cortesia, da togliere."""
    f = f.rstrip(" .!?")
    c = _CODA[lg].search(f)
    return None if c is None or c.start() == 0 or _PROPRIO_ORA.search(f) else c


# gli stacchi: virgole, punti, «e», «poi»…
_STACCO = {"it": re.compile(r"(?P<p>[.!?;,]*)\s+(?P<c>(?:e\s+poi|poi|e\s+dopo|dopo|quindi|e\s+quindi|infine|e\s+infine|dopodiche|e\s+anche|e|ed)[.;,]*\s+(?:(?:poi|infine|dopo|quindi)[.;,]*\s+)?)|(?P<q>[.!?;,]+)\s+"),
           "en": re.compile(r"(?P<p>[.!?;,]*)\s+(?P<c>(?:and\s+then|then|and\s+after\s+that|after\s+that|and\s+finally|finally|and\s+also|and)[.;,]*\s+(?:(?:then|finally)[.;,]*\s+)?)|(?P<q>[.!?;,]+)\s+")}
_FORTE = re.compile(r"poi|dopo|quindi|infine|dopodiche|then|after|finally")

_ART = {"it": r"(?:(?:il|lo|la|i|gli|le|un|uno|una|quel|quello|quella|questo|questa|mio|mia)\s+|l'\s*|un'\s*|quell'\s*|quest'\s*)",
        "en": r"(?:(?:the|a|an|that|this|my)\s+)"}
_SU = {"it": r"(?:(?:su|sopra|sul|sullo|sulla|sui|sugli|sulle|in|nel|nella|al|alla|allo)\s+|sull'\s*|nell'\s*|all'\s*)", "en": r"(?:(?:on|onto|at|in)\s+)"}
_TESTA = {k: re.compile(rf"^(?:{_SU[k]})?(?:{_ART[k]})*") for k in ("it", "en")}

# il tipo di elemento detto insieme al nome: «il pulsante Invia», «la scheda Cronologia», «il campo nome»
_TIPO = {"it": {"pulsante": "pulsante", "bottone": "pulsante", "tasto": "pulsante", "icona": "icona", "iconcina": "icona", "link": "link", "collegamento": "link", "scheda": "scheda",
                "linguetta": "scheda", "voce": "voce", "opzione": "voce", "menu": "menu", "casella": "casella", "checkbox": "casella", "spunta": "casella", "campo": "campo", "barra": "campo",
                "riquadro": "campo", "scritta": "", "parola": "", "testo": ""},
         "en": {"button": "pulsante", "key": "pulsante", "icon": "icona", "link": "link", "tab": "scheda", "item": "voce", "option": "voce", "menu": "menu", "checkbox": "casella",
                "box": "casella", "field": "campo", "bar": "campo", "word": "", "text": ""}}

_CLIC = {"it": re.compile(r"^(?:(?P<dop>(?:(?:fai|fare|fammi)\s+)?(?:un\s+)?doppio\s+(?:clic|click|tocco))|"
                          r"(?P<des>(?:(?:fai|fare|fammi|usa)\s+)?(?:(?:clic|click)\s+(?:con\s+il\s+|col\s+|con\s+)?(?:tasto\s+)?destro|(?:il\s+)?tasto\s+destro))|"
                          r"(?P<cli>(?:fai|fare|fammi)\s+(?:un\s+)?(?:clic|click)|clicca(?:mi|re|ci)?|clicchi|cliccami|clic|click)|"
                          r"(?P<pre>premi(?:mi)?|premere|schiaccia(?:mi|re)?|pigia(?:mi|re)?|spingi)|"
                          r"(?P<sce>seleziona(?:mi|re)?|scegli(?:mi)?|scegliere|tocca(?:mi|re)?|spunta(?:mi|re)?|attiva\s+la\s+casella|metti\s+la\s+spunta))"
                          r"(?:\s+(?P<x>.+))?$"),
         "en": re.compile(r"^(?:(?P<dop>(?:do\s+a\s+)?double[\s-]click(?:\s+on)?)|(?P<des>(?:do\s+a\s+)?right[\s-]click(?:\s+on)?)|(?P<cli>click|clicking)|(?P<pre>press|hit|push)|"
                          r"(?P<sce>select|choose|tap|check|tick))(?:\s+(?P<x>.+))?$")}
_VOLTE = {"it": re.compile(r"^(?P<a>.*?)\s*\b(?:per\s+)?(?P<n>[a-z]+|\d{1,2})\s+volt[ae]\b\s*(?P<b>.*)$"), "en": re.compile(r"^(?P<a>.*?)\s*\b(?:for\s+)?(?P<n>twice|once|[a-z]+\s+times|\d{1,2}\s+times)\b\s*(?P<b>.*)$")}
_NON_CLIC = {"it": re.compile(r"^(?:niente|nulla|nobel|oscar|grammy|letterari|produzione|a\s+(?:me|te|lui|lei|noi|voi|loro|tutti|chi)\b|ferro|tu|te|me|noi|un\s|uno\s|una\s|tra\s|fra\s|chi\s|cosa|quando|forte|troppo|per\s)"),
             "en": re.compile(r"^(?:nothing|anything|.*\bout$|a\s|an\s|between\s|who\s|what\s|some\s|one\s+of|it\s+off|me\b|you\b|if\s|whether\s|for\s|out\b|in\s+with|by\s|up\s+on)")}
_DOCK = {"it": re.compile(r"\s+(?:nel|sul|dal|del)\s+dock$"), "en": re.compile(r"\s+(?:in|on|from)\s+the\s+dock$")}
_DALMENU = {"it": re.compile(r"\s+(?:dal|nel|del)\s+menu(?:\s+(?P<m>[a-z][a-z ]{1,24}))?$"), "en": re.compile(r"\s+(?:from|in|on)\s+the\s+(?:(?P<m>[a-z][a-z ]{1,24}?)\s+)?menu$")}
_DOVE = {"it": re.compile(r"\s+(?:che\s+(?:e|sta)\s+)?(?P<d>in\s+(?:alto|basso)(?:\s+a\s+(?:destra|sinistra))?|a\s+(?:destra|sinistra)|al\s+centro|in\s+mezzo)$"),
         "en": re.compile(r"\s+(?:that\s+s\s+)?(?:at\s+the\s+|on\s+the\s+|in\s+the\s+)(?P<d>(?:top|bottom)(?:\s+(?:left|right))?|left|right|middle|center|centre)$")}

# parole che fanno di «scrivi…» una richiesta di comporre, non un testo da copiare
_GENERI = {"it": (r"poesia|poesiola|lettera|letterina|mail|email|e-mail|tema|temino|storia|storiella|racconto|articolo|riassunto|canzone|filastrocca|discorso|saggio|relazione|ricetta|post|"
                  r"risposta|introduzione|presentazione|biglietto|paragrafo|commento|recensione|curriculum|barzelletta|testo|messaggio|messaggino|descrizione|favola|sceneggiatura|dialogo|rima|haiku|"
                  r"didascalia|bozza|conclusione|battuta|augurio|ringraziamento|programma|piano|elenco|scaletta|traccia|sonetto|tesina|verbale|annuncio|promemoria|nota|appunto|verso|strofa|"
                  r"ritornello|file|documento|lista"),
           "en": (r"poem|letter|email|e-mail|mail|essay|story|article|summary|song|speech|report|recipe|post|reply|response|introduction|note|paragraph|comment|review|resume|joke|text|message|"
                  r"description|tale|script|dialogue|rhyme|haiku|caption|draft|conclusion|greeting|plan|outline|list|announcement|thank you note|blurb|bio|reminder|verse|chorus|file|document")}
_COMPONI = {"it": re.compile(rf"^(?:un|una|uno|la|il|lo|le|dei|delle|qualche|due|tre|quattro|cinque|dieci|un po' di)\s*'?\s*(?:(?:bel|bella|bello|breve|piccola|piccolo|nuova|nuovo|corta|corto|lunga|lungo|simpatica|simpatico|"
                             rf"prima|seconda|altra|altro)\s+)*(?P<g>{_GENERI['it']}|righe|frasi|parole|idee|consigli)\b"),
            "en": re.compile(rf"^(?:me\s+)?(?:a|an|the|some|two|three|four|five|ten|a few)\s+(?:(?:nice|short|little|new|long|funny|quick|brief|polite|friendly|formal|kind)\s+)*(?P<g>{_GENERI['en']}|lines|sentences|words|ideas|tips)\b")}
_MESSAGGIO = {"it": re.compile(r"^(?:(?:a|ad)\s+(?!che\b|presto|domani|dopo|quest|quel|breve|volte|quanto|casa|lavoro|scuola|chi\b|capo|me\b|te\b|tutti\b|tra\b|fra\b|proposito|posto|partire)[a-z']+|"
                                  r"(?:al|allo|alla|ai|agli|alle|all')\s*(?:mi[oa]\s+|tu[oa]\s+)?[a-z]+\s+(?:che\b|di\b|:|per\b))"),
              "en": re.compile(r"^(?:to\s+(?!be\b|do\b|go\b|all\b|whom)[a-z']+|(?:an?\s+)?(?:email|message|text)\s+to\b|[a-z]+\s+(?:that|saying)\s)")}

_VERBO_SCRIVI = {"it": re.compile(r"^(?P<v>scrivi(?:mi|ci|lo)?|scrivere|digita(?:mi|re|ci)?|inserisci|inserire|detta(?:mi|re)?|immetti)\b\s*(?P<due>:)?\s*(?P<x>.*)$", re.S),
                 "en": re.compile(r"^(?P<v>type|write|enter|dictate|input|put|insert)\b(?:\s+in\b(?!\s+(?:the|this|my)\b))?\s*(?P<due>:)?\s*(?P<x>.*)$", re.S)}
_CAMPO = {"it": r"(?:campo|casella|barra|riquadro|box|spazio|area|finestrella)", "en": r"(?:field|box|bar|area|textbox|text box)"}
# dove si scrive: «in questo campo», «nella chat», «sullo schermo»…
_IN = {"it": r"(?:(?:dentro\s+(?:(?:a|al|alla|allo|nel|nella)\s+)?|in\s+|su\s+)(?:(?:quest[oa]|quel|quell[oa]|il|la|lo)\s+|quest'\s*)?|(?:nel|nella|nello|sul|sulla|sullo)\s+|(?:nell|sull)'\s*)",
       "en": r"(?:(?:in|into|inside|on|onto)\s+(?:(?:the|this|that|my)\s+)?)"}
# …e il campo dove sta il cursore, detto in generale: il nome del campo non c'e'
_GENERICO = {"it": r"(?:(?:(?:mio|tuo)\s+)?(?:schermo|computer|pc|mac)|chat|conversazione|finestra|(?:campo|casella|area|riquadro|spazio|barra)\s+(?:di\s+testo|del\s+testo|per\s+scrivere|attiv[oa]|giust[oa]|selezionat[oa]|vuot[oa]|apert[oa]))",
             "en": r"(?:screen|computer|pc|mac|chat|conversation|window|text\s+(?:field|box|area|bar)|textbox|(?:active|empty|selected|right|current)\s+(?:field|box))"}
# «nel campo nome scrivi Mario» / «scrivi Mario nel campo nome» / «scrivi qui che arrivo»
_PRIMA = {"it": re.compile(rf"^(?:{_IN['it']}|come\s+)(?P<c>{_GENERICO['it']}|{_CAMPO['it']}\b.*?|nome|cognome|e-?mail|mail|oggetto|destinatario|titolo|messaggio|indirizzo|telefono|citta|ricerca|a|cc)\s*,?\s+(?:mi\s+)?(?:scrivi(?:mi|ci)?|digita|inserisci|metti(?:ci)?|detta)\b\s*[:,]?\s*(?P<x>.+)$", re.S),
          "en": re.compile(rf"^(?:{_IN['en']}|as\s+(?:the\s+)?)(?P<c>{_GENERICO['en']}|.*?\b{_CAMPO['en']}|(?:first|last|full)?\s*name|surname|e-?mail|title|message|address|phone|city|subject|recipient)\s*,?\s+(?:type|write|enter|put|insert)\b\s*[:,]?\s*(?P<x>.+)$", re.S)}
_DOPO = {"it": re.compile(rf"\s+(?:in\s+|nel\s+|nella\s+|nello\s+|nell'\s*|sul\s+|sulla\s+|sullo\s+|dentro\s+(?:il\s+|la\s+)?)(?:quest[oa]\s+|quel(?:la)?\s+)?(?P<c>{_CAMPO['it']}\b[^,;:.!?]{{0,40}})$"),
         "en": re.compile(rf"\s+(?:in|into|on)\s+(?:the\s+|this\s+|that\s+)(?P<c>(?:[a-z]+\s+){{0,3}}{_CAMPO['en']})$")}
_DOPO_GEN = {"it": re.compile(r"(?P<v>[.,;:])?\s+(?:(?:qui\s+)?(?:su|in|dentro)\s+(?:quest[oa]\s+|quel(?:la)?\s+|il\s+|la\s+)?|(?:qui\s+)?(?:nel|nella|nello|sul|sulla|sullo)\s+)(?P<c>(?P<s>(?:mio\s+|tuo\s+)?schermo)|(?:mio\s+|tuo\s+)?(?:computer|pc|mac)|chat|conversazione|finestra)$"),
             "en": re.compile(r"(?P<v>[.,;:])?\s+(?:in|into|on|onto)\s+(?:the\s+|this\s+|my\s+)?(?P<c>(?P<s>screen)|computer|pc|mac|chat|conversation|window)$")}
# i campi che tutti chiamano per nome: «scrivi Luca nel nome e Rossi nel cognome», «come oggetto metti Preventivo»
_NOTI = {"it": (r"(?:nome(?:\s+utente|\s+completo|\s+e\s+cognome)?|cognome|e-?mail|mail|posta|indirizzo(?:\s+(?:e-?mail|di\s+casa))?|oggetto|destinatari[oi]|(?:numero\s+di\s+)?telefono|cellulare|citta|cap|"
                r"codice(?:\s+(?:postale|fiscale|sconto|promozionale|cliente|prodotto|articolo|ordine|utente|coupon|amico|azienda))?|provincia|paese|azienda|data(?:\s+di\s+nascita)?|titolo|messaggio|comment[oi]|note|descrizione|username|utente|password|cc|ccn|quantita|"
                r"importo|corpo(?:\s+del\s+messaggio)?)"),
         "en": (r"(?:(?:first|last|full|user|middle)\s*name|name|surname|e-?mail(?:\s+address)?|address|subject|recipient|phone(?:\s+number)?|city|zip(?:\s+code)?|post(?:al\s+)?code|title|message|comments?|notes|"
                r"description|code|username|company|cc|bcc|password|date(?:\s+of\s+birth)?|quantity|amount|body)")}
_FORTI = {"it": re.compile(r"^(?:nome\b.*|cognome|oggetto|destinatari[oi]|titolo|username|cap|codice\s+\w+|cc|ccn|data\s+di\s+nascita|numero\s+di\s+telefono|indirizzo\s+e-?mail)$"),
          "en": re.compile(r"^(?:.*name|subject|recipient|title|zip(?:\s+code)?|post(?:al\s+)?code|cc|bcc|date\s+of\s+birth|phone\s+number|e-?mail\s+address)$")}
_DOPO_NOTI = {"it": re.compile(rf"\s+(?:(?:nel|nella|nello|nei|nelle|come)\s+|nell'\s*)(?P<c>{_NOTI['it']})$"), "en": re.compile(rf"\s+(?:(?:in|into|under)\s+(?:the\s+)?|as\s+(?:the\s+|my\s+)?)(?P<c>{_NOTI['en']})$")}
# «nel cognome: Rossi», «email luca@example.com», «il cognome con Rossi»: il campo prima del testo, senza un altro verbo
_PRIMA_NOTI = {"it": re.compile(rf"^(?:(?:e\s+)?(?:nel|nella|nello|nei|nelle|come|il|la|lo|al|alla)\s+|nell'\s*|all'\s*|l'\s*)?(?:(?P<k>campo|casella)\s+)?(?P<c>{_NOTI['it']})(?:\s*[:=,]\s*|\s+(?:con|scrivi|metti(?:ci)?|inserisci|uguale)\s+|\s+)(?P<x>\S.*)$", re.S),
               "en": re.compile(rf"^(?:(?:in|into|for|as|under|the)\s+)*(?P<c>{_NOTI['en']})(?:\s+(?P<k>field|box))?(?:\s*[:=,]\s*|\s+(?:with|type|write|enter|put|as|is)\s+|\s+)(?P<x>\S.*)$", re.S)}
# il posto detto subito dopo «scrivi»: «nella chat …», «nel campo nome Luca», «nella barra di ricerca gatti», «nel campo codice sconto: SALE20» (un nome qualunque finisce dove c'e' un segno)
_LUOGO = {"it": re.compile(rf"^(?:(?:dentro\s+(?:a\s+)?|in\s+)quest(?:[oa]\s+|')(?P<q>{_CAMPO['it']}(?:\s+(?:di|del)\s+testo)?)\b|{_IN['it']}(?:(?P<w>{_CAMPO['it']}\s+(?!di\s+testo\b|del\s+testo\b)[^,.;:!?]{{2,40}}?)(?=\s*:)|(?P<g>(?:campo|casella|area|riquadro|spazio|barra)\s+(?:di|del)\s+testo\b|{_GENERICO['it']}\b(?!\s+(?:di|del|della|dei|con)\b|\s+dell')|{_CAMPO['it']}(?=\s*(?:[,.;:]|$)))|"
                           rf"(?P<n>(?:{_CAMPO['it']}\s+)?(?:di\s+|della\s+)?ricerca|barra\s+degli\s+indirizzi|(?:(?:campo|casella)\s+)?(?:del(?:la|l')?\s*|di\s+|per\s+(?:il\s+|la\s+|l'\s*)?)?{_NOTI['it']})\b|"
                           rf"(?P<c>{_CAMPO['it']}\s+[^,.;:!?]{{2,40}}?)(?=\s*(?:[,.;:]|$))))"),
          "en": re.compile(rf"^(?:in(?:to|side)?\s+(?P<q>this\s+(?:text\s+)?{_CAMPO['en']})\b|{_IN['en']}(?:(?P<w>(?!text\b)[^,.;:!?]{{2,30}}?\s+{_CAMPO['en']})(?=\s*:)|(?P<g>{_GENERICO['en']}\b(?!\s+(?:of|with|that|for)\b)|{_CAMPO['en']}(?=\s*(?:[,.;:]|$)))|"
                           rf"(?P<n>search(?:\s+(?:bar|box|field))?|address\s+bar|{_NOTI['en']}(?:\s+(?:field|box))?)\b|(?P<c>[^,.;:!?]{{2,30}}?\s+{_CAMPO['en']})\b))")}
_CAMPO_IGNOTO = {"it": re.compile(rf"^{_IN['it']}(?P<c>(?:campo|casella|riquadro)\s+(?P<y>\S.*))$", re.S), "en": re.compile(r"^(?!)(?P<c>(?P<y>))")}
# dopo il posto: il segno della pausa e il «che» di «scrivi qui che arrivo» (ma non «che bella giornata», «che ore sono»)
_ATTACCO = {"it": re.compile(r"^[\s,;:]*(?:\.+(?=\s|$)[\s,;:]*)*(?:che\s+(?!(?:bell|brutt|buon|schif|brav|fortun|peccat|stran|cald|fredd|noia|bomb|figat|gioia|cos|or[ae]\b|giorn|fai\b|fate\b|succed|dici\b|dite\b|temp|pall|vogli|stress|disast|spettacol|rider|sonn|fam|set[ei]|ne\b|tip|gener|film|lavor)))?"),
            "en": re.compile(r"^[\s,;:]*(?:\.+(?=\s|$)[\s,;:]*)*(?:that\s+(?!(?:s\b|is\b|was\b|one\b|would\b)))?")}
# «scrivi per favore…», «scrivi per me…»: cortesie, non testo
_GARBO = {"it": re.compile(r"^(?:per\s+(?:favore|piacere|me|cortesia)|perfavore|al\s+(?:posto\s+mio|mio\s+posto)|da\s+parte\s+mia)\b[\s,;:.]*"), "en": re.compile(r"^(?:please|for\s+me)\b[\s,;:.]*")}
# «scrivi questa frase: …», «scrivi quello che ti dico, …»: annuncia il testo, non ne fa parte
_ANN = {"it": (r"(?:(?:esattamente|precisamente|proprio|solo|letteralmente|testualmente)\s+)?(?:(?:quest[oa]|(?:la|il)\s+seguente)(?:\s+(?:frase|testo|messaggio|cosa|parola|roba|riga))?(?:\s+qui)?|queste\s+(?:parole|righe|cose|frasi)|"
               r"(?:la|il)\s+(?:frase|testo|messaggio|parola)(?:\s+(?:seguente|che\s+(?:ti\s+)?(?:dico|sto\s+per\s+dir(?:e|ti))))?|(?:tutto\s+)?quello\s+che\s+(?:(?:ti|adesso|ora|sto|per)\s+)*(?:dico|dir[eo]|dirti|detto)|cosi|testuali\s+parole)"),
        "en": (r"(?:(?:exactly|just|only|literally)\s+)?(?:this(?:\s+(?:sentence|text|message|phrase|word|line))?|these\s+words|the\s+following(?:\s+(?:sentence|text|message|words))?|the\s+(?:sentence|text|phrase|word)|what\s+i\s+(?:say|tell\s+you|am\s+about\s+to\s+say))")}
_ANNUNCIO = {"it": re.compile(rf"^{_ANN['it']}\s*[:,]\s*(?=\S)|^quest[oa]\s+(?:frase|testo|messaggio|parola)\s+(?!e'?\b|non\b|mi\b|ti\b|ci\b|ha\b|sembra|va\b|che\b|era\b|sara\b|di\b|del|in\b|nel|su|qui\b|per\b)(?=\S)|"
                              r"^la\s+parola\s+(?=[a-z0-9'-]+$)|^la\s+frase\s+(?!piu|miglior|famos|bell|di\b|del|che\b|con\b|per\b|in\b|sul|giusta|seguente)(?=\S)"),
             "en": re.compile(rf"^{_ANN['en']}\s*[:,]\s*(?=\S)|^this\s+(?:sentence|text|phrase|word)\s+(?!is\b|was\b|does|has\b|that\b|in\b|for\b|to\b)(?=\S)|^the\s+word\s+(?=[a-z0-9'-]+$)")}
_ANNUNCIO_POI = {k: re.compile(rf"^{v}\s*,?\s+") for k, v in _ANN.items()}
_ANNUNCIO_SOLO = {k: re.compile(rf"^{v}$") for k, v in _ANN.items()}
# un testo che comincia cosi' e' piuttosto una cosa da chiedere a lei («scrivi il nome di tre città», «scrivi come si fa…»), non da copiare
_RICHIESTA = {"it": re.compile(r"^(?:(?:il|lo|la|i|gli|le|un|uno|una|dei|delle|degli|due|tre|quattro|cinque|sei|sette|otto|nove|dieci|qualche|alcun[ie]|tutt[oaie]|altr[oaie]|ogni|qual[ei]?|quant[oaie]|come|perche|cosa|che\s+cosa|chi|dove|quando|se|in|con|senza|"
                               r"per|piu|meno|meglio|bene|su|sul|sulla|sullo|di|del|della|quell[oaie]|quest[oaie]|a|ad|al|alla)\b|l'|un'|cos'|com'|dov'|quell'|quest')|\bin\s+(?:italiano|inglese|francese|spagnolo|tedesco|corsivo|maiuscolo|stampatello)\b"),
              "en": re.compile(r"^(?:the|an?|some|any|every|all|two|three|four|five|six|seven|eight|nine|ten|few|what|how|why|who|where|when|which|if|in|with|without|for|more|less|better|well|on|of|to|about|that|this|these|those|it|down|up)\b|\bin\s+(?:english|italian|french|spanish|german|capitals|bold)\b")}
# altri modi di dire «scrivi»: se non e' una richiesta a lei («mi scriveresti tutta la ricetta?») / sempre / se dopo (o in fondo) c'e' un posto qualunque / solo se c'e' un campo di testo («aggiungi Luca alla chat» e' un'altra cosa)
_ALTRO_SCRIVI = {"it": re.compile(r"^(?:(?P<forse>scriver(?:esti|ebbe|mi|ci))|(?P<sempre>digiti|digiteresti|digitar(?:mi|ci)|inserir(?:mi|ci)|inseriresti)|(?P<posto>(?:m'\s*)?iscriv(?:i|imi|ici|ere|eresti)|riscriv(?:i|imi|ici|ilo|ere)|trascriv(?:i|imi|ere)|ricopia(?:mi|lo)?|ricopiare)|"
                                  r"(?P<campo>scriv(?:ete|a|e)|batti(?:mi)?|battere|componi(?:mi)?|comporre|riporta(?:mi)?|aggiungi(?:mi|ci)?|aggiungere|metti(?:mi|ci)?|mettere|inserisc[ae]|inserite))\b"),
                 "en": re.compile(r"^(?:(?P<forse>(?!))|(?P<sempre>type\s+(?:up|out))|(?P<posto>write\s+down|key\s+in|jot(?:\s+down)?|rewrite|retype)|(?P<campo>add|set|place|compose|types|writes|typing|writing))\b")}
_TESTO_CAMPO = {"it": rf"(?:{_CAMPO['it']}\s+(?:di\s+testo|del\s+testo|per\s+scrivere|attiv[oa]|selezionat[oa]|vuot[oa]|apert[oa]))", "en": r"(?:text\s+(?:field|box|area|bar)|textbox|(?:active|empty|selected|current)\s+(?:field|box))"}
_CAMPO_CHIARO = {k: re.compile(rf"^(?:{_IN[k]}{_TESTO_CAMPO[k]}|{'in quest(?:[oa] |.)' if k == 'it' else 'in(?:to)? this '}{_CAMPO[k]})\b") for k in ("it", "en")}
_CAMPO_CHIARO_FINE = {k: re.compile(rf"\s(?:{_IN[k]}{_TESTO_CAMPO[k]}|{'in quest(?:[oa] |.)' if k == 'it' else 'in(?:to)? this '}{_CAMPO[k]})$") for k in ("it", "en")}
# …e queste sono cose che inventa lei («scrivi barzellette»), anche senza l'articolo
_DA_INVENTARE = {"it": re.compile(r"^(?:codice|codici|programm\w*|script|funzion\w*|html|css|python|javascript|sql|swift|barzellett\w*|battut\w*|poesi\w*|fras[ie]|ricett\w*|parol[ae]|esempi\w*|ide[ae]|domand\w*|rispost\w*|stori[ae]|favol\w*|canzon\w*|rim[ae]|titol\w*|"
                                  r"nomi|slogan|indovinell\w*|sinonim\w*|contrari|sintesi|riassunt\w*|appunti|email|mail|lettere|auguri\s+(?:di|per|originali)|testi|temi|articol\w*|post|consigli\w*|list[ae]|elench\w*|numeri|verbi|curiosita|citazion\w*|qualcos\w*)\b"),
                 "en": re.compile(r"^(?:code|programs?|scripts?|functions?|html|css|python|javascript|sql|swift|jokes?|poems?|poetry|sentences?|recipes?|words?|examples?|ideas?|questions?|answers?|stor(?:y|ies)|songs?|lyrics|rhymes?|titles?|names?|slogans?|riddles?|"
                                  r"synonyms?|summar(?:y|ies)|notes|emails?|letters?|essays?|articles?|posts?|tips?|lists?|numbers?|verbs?|quotes?|something)\b")}
# «compila il modulo con nome Luca e cognome Rossi», «compila il campo nome con Luca»
_COMPILA = {"it": re.compile(r"^(?:compila(?:mi|re)?|riempi(?:mi)?|completa)\s+(?:(?:il|i|la|questo|questa|quel|quella)\s+)?(?:modulo|form|formulario|questionario|scheda|campi|dati|tutto|iscrizione|registrazione)(?:\s+qui)?\s*(?:[:,]\s*|(?:con|cosi|in\s+questo\s+modo|mettendo)\b\s*[:,]?\s*)+(?P<x>\S.*)$", re.S),
            "en": re.compile(r"^(?:fill(?:\s+(?:in|out))?|complete)\s+(?:(?:the|this|that)\s+)?(?:form|fields|questionnaire|details)(?:\s+(?:in|out))?\s*(?:[:,]\s*|(?:with|like\s+this|using)\b\s*[:,]?\s*)+(?P<x>\S.*)$", re.S)}
_VAI_CAMPO = {"it": re.compile(r"^(?:vai|spostati|mettiti|posizionati|entra|passa)\s+(?:su|sul|sullo|sulla|nel|nello|nella|in|al|alla|allo)\s+(?P<x>(?:campo|casella|barra|riquadro)\b.*)$"),
              "en": re.compile(r"^(?:go|move|jump)\s+to\s+(?:the\s+)?(?P<x>(?:[a-z-]+\s+){0,3}(?:field|box|bar))$")}
_CAMPO_FAMOSO = {"it": re.compile(rf"\b(?:{_NOTI['it']}|ricerca|indirizzi|testo|successiv[oa]|seguente|prossim[oa]|precedente)$"), "en": re.compile(rf"^(?:{_NOTI['en']}|search|address|text|next|previous)\s+(?:field|box|bar)$")}
_COMPILA_UNO = {"it": re.compile(r"^(?:compila(?:mi|re)?|riempi(?:mi)?|completa)\s+(?:(?:il|la|lo)\s+|l'\s*)?(?:(?:campo|casella)\s+)?(?P<c>[^,;:]{2,40}?)\s+con\s+(?P<x>\S.*)$", re.S),
                "en": re.compile(r"^(?:fill(?:\s+(?:in|out))?|complete)\s+(?:the\s+)?(?P<c>[^,;:]{2,40}?)(?:\s+(?:field|box))?\s+with\s+(?P<x>\S.*)$", re.S)}
_METTI = {"it": re.compile(r"^(?:metti(?:mi|ci)?|imposta)\s+(?=\S)"), "en": re.compile(r"^(?:put|set)\s+(?=\S)")}
_QUI = {"it": re.compile(r"^(?:(?:proprio\s+)?(?:qui|qua|li)(?:\s+(?:dentro|sopra|sotto|davanti))?|dove\s+(?:c'e|c\s+e|sta|lampeggia|si\s+trova|ho\s+messo)\s+il\s+cursore|dove\s+sono)\b(?P<d>)"),
        "en": re.compile(r"^(?:(?:right\s+|in\s+|over\s+)?(?:here|there)|where\s+(?:the|my)\s+cursor\s+is|where\s+i\s+am)\b(?P<d>)")}
_QUI_FINE = {"it": re.compile(r"\s+(?:qui|qua|dove\s+c'e\s+il\s+cursore)$"), "en": re.compile(r"\s+(?:here|where\s+the\s+cursor\s+is)$")}
_PERSONALE = {"it": re.compile(r"^(?:la\s+mia|il\s+mio|i\s+miei|le\s+mie|la\s+tua|il\s+tuo)\s+(?P<k>(?:e-?mail|mail|posta|indirizzo(?:\s+(?:e-?mail|di\s+casa))?|numero(?:\s+di\s+telefono)?|telefono|cellulare|password|"
                                  r"codice\s+fiscale|cognome|nome(?:\s+utente)?|utente|username|data\s+di\s+nascita|iban|carta))$"),
              "en": re.compile(r"^my\s+(?P<k>e-?mail(?:\s+address)?|address|(?:phone\s+)?number|phone|password|last\s+name|surname|first\s+name|name|user\s?name|birthday|date\s+of\s+birth|card|iban)$")}

_APRI = {"it": re.compile(r"^(?P<v>apri(?:mi|re)?|lancia|avvia|vai\s+(?:su|in|a|al|alla|allo|sul|sullo|sulla|nel|nella|nei|sull'|nell'|all')|passa\s+(?:a|ad|al|alla)|torna\s+(?:su|in|a|al|alla|nel|nella)|entra\s+(?:in|su|nel|nella)|portami\s+(?:su|in|a|al|alla))\s*(?P<x>.+)$"),
         "en": re.compile(r"^(?P<v>open(?:\s+up)?|launch|start|go\s+(?:back\s+)?(?:to|into|on)|switch\s+(?:back\s+)?to|take\s+me\s+to)\s+(?P<x>.+)$")}
_COSE = {"it": re.compile(r"^(?:(?:la|il|lo|l'|quella|quel|quell')\s*)(?P<k>cartella|chat|conversazione|messaggio|mail|email|e-mail|nota|file|documento|foto|immagine|video|link|articolo|scheda|menu|voce|playlist|canale|pagina|gruppo|progetto)\s+(?:(?:di|con|del|della|dello|da|dal|dei|delle|su|sul|sulla|chiamat[oa])\s+|dell'\s*)?(?P<x>.+)$"),
         "en": re.compile(r"^(?:the|that|my)\s+(?:(?P<k2>folder|chat|conversation|message|email|mail|note|file|document|photo|picture|video|link|article|tab|menu|playlist|channel|page|group|project)\s+(?:(?:with|from|of|called|named|about)\s+)?(?P<x2>.+)|(?P<x>.+?)\s+(?P<k>folder|chat|conversation|message|email|note|file|document|photo|picture|video|link|article|tab|menu|playlist|channel|page|group|project))$")}
# «dal menu File scegli Salva con nome»
_MENU_PRIMA = {"it": re.compile(r"^(?:dal|nel|sul)\s+menu\s+(?P<m>[a-z][a-z ]{1,24}?)\s*,?\s+(?:scegli|seleziona|clicca|premi|apri|prendi|vai)\s+(?:su\s+|sul\s+|sulla\s+)?(?P<x>.+)$"),
               "en": re.compile(r"^(?:from|in|on)\s+the\s+(?P<m>[a-z][a-z ]{1,24}?)\s+menu\s*,?\s+(?:choose|select|click|pick|press|open|hit)\s+(?:on\s+)?(?P<x>.+)$")}
_SCHEDA = {"it": re.compile(r"^(?:apri|aprimi|vai\s+(?:al|alla|sul|sulla|nel|nella)|passa\s+(?:al|alla)|mostrami)\s+(?:la\s+|il\s+)?(?:(?:scheda|linguetta)\s+(?:di\s+|del\s+|della\s+|con\s+)?(?P<x>(?!nuova\b|chiusa\b|precedente\b|successiva\b|dopo\b|prima\b)[^,;]{2,40})|menu\s+(?P<y>(?!principale\b|del\b|di\b)[^,;]{2,30}))$"),
           "en": re.compile(r"^(?:open|go\s+to|switch\s+to|show(?:\s+me)?)\s+(?:the\s+)(?:(?P<x>(?!new\b|next\b|previous\b|last\b|closed\b)[^,;]{2,40})\s+tab|(?P<y>[^,;]{2,30})\s+menu)$")}
_ORDINE = {"it": (r"prim[oaie]|second[oa]|terz[oa]|quart[oa]|quint[oa]|sest[oa]|settim[oa]|ottav[oa]|non[oa]|decim[oa]|ultim[oaie]|penultim[oa]"),
           "en": r"first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|last"}
_ORD = {"it": re.compile(rf"^(?:{_ART['it']})?(?:{_ORDINE['it']})\b(?:\s+(?!volta\b|di\s+tutto\b|che\b|poi\b|l'|(?:il|lo|la|i|gli|le|un|uno|una|e|o)\b)[a-z0-9']+){{0,3}}(?:\s+(?:della\s+(?:lista|pagina)|in\s+(?:alto|lista|elenco)|che\s+(?:trovi|vedi|compare)))?$"),
        "en": re.compile(rf"^(?:the\s+)?(?:(?:very\s+)?(?:{_ORDINE['en']}))\b(?:\s+(?!time\b|of\s+all\b|you\b)[a-z0-9']+){{0,3}}(?:\s+(?:on\s+the\s+(?:page|list)|in\s+the\s+list|you\s+(?:find|see)))?$")}
_CARTELLE = {"download": "downloads", "downloads": "downloads", "scaricati": "downloads", "gli scaricati": "downloads", "scrivania": "desktop", "desktop": "desktop", "documenti": "documents",
             "documents": "documents", "immagini": "pictures", "pictures": "pictures", "filmati": "movies", "movies": "movies", "applicazioni": "applications", "applications": "applications",
             "inizio": "home", "home": "home"}
_BROWSER = {"safari", "chrome", "google chrome", "firefox", "edge", "microsoft edge", "arc", "brave", "brave browser", "opera", "vivaldi", "browser", "internet", "web browser"}
_MOTORI = {"youtube": "youtube", "google": "google", "wikipedia": "wikipedia", "amazon": "amazon", "github": "github", "google maps": "maps", "mappe": "maps", "maps": "maps"}

_CERCA = {"it": re.compile(r"^(?:cerca(?:mi|re)?|ricerca|fai\s+una\s+ricerca\s+(?:di|su|per)|trova(?:mi)?)\s+(?P<x>.+)$"), "en": re.compile(r"^(?:search\s+(?:for\s+|up\s+)?|look\s+(?:up|for)\s+|find\s+)(?P<x>.+)$")}
_CERCA_SU = {"it": re.compile(r"\s+(?:su|in|sul|nel)\s+(?P<e>youtube|google|wikipedia|amazon|github|google\s+maps|mappe)$"), "en": re.compile(r"\s+(?:on|in)\s+(?P<e>youtube|google|wikipedia|amazon|github|google\s+maps|maps)$")}
_CERCA_SU_PRIMA = {"it": re.compile(r"^(?:su|in|sul|nel)\s+(?P<e>youtube|google\s+maps|google|wikipedia|amazon|github|mappe|internet|web)\b\s*[:,]?\s+(?P<x>\S.*)$"), "en": re.compile(r"^(?:on|in)\s+(?:the\s+)?(?P<e>youtube|google\s+maps|google|wikipedia|amazon|github|maps|internet|web)\b\s*[:,]?\s+(?:for\s+)?(?P<x>\S.*)$")}
_NELLAPAGINA = {"it": re.compile(r"^(?:nella\s+pagina|nel\s+(?:testo|documento|file))\s+(?P<x>.+)$|^(?P<y>.+?)\s+(?:nella\s+pagina|in\s+questa\s+pagina|nel\s+(?:testo|documento))$"),
                "en": re.compile(r"^(?:on|in)\s+(?:the|this)\s+(?:page|document|text)\s+(?P<x>.+)$|^(?P<y>.+?)\s+(?:on|in)\s+(?:the|this)\s+(?:page|document|text)$")}
_TRASCINA = {"it": re.compile(r"^trascina(?:mi|re)?\s+(?P<x>.+?)\s+(?:in|su|sopra|dentro|nel|nella|nello|sul|sulla|sullo|verso|fino\s+a|nell'|sull')\s*(?P<y>.+)$"),
             "en": re.compile(r"^(?:drag(?:\s+and\s+drop)?)\s+(?P<x>.+?)\s+(?:to|into|onto|on|in|over)\s+(?P<y>.+)$")}
_NUMERI = {"it": re.compile(r"^(?:(?:mostra(?:mi)?|metti(?:mi)?|fammi\s+vedere|fai\s+vedere|accendi|scrivi)\s+(?:i\s+)?numeri(?:\s+(?:sui\s+pulsanti|sullo\s+schermo|dei\s+pulsanti))?|numeri)$"),
           "en": re.compile(r"^(?:(?:show(?:\s+me)?|put|display)\s+(?:the\s+)?numbers(?:\s+on\s+(?:the\s+)?(?:buttons|screen))?|numbers)$")}
_NUMERI_NO = {"it": re.compile(r"^(?:nascondi|togli|leva|spegni)\s+i\s+numeri$"), "en": re.compile(r"^(?:hide|remove|clear)\s+the\s+numbers$")}
_ASPETTA = {"it": re.compile(r"^(?:aspetta(?:re)?|attendi)(?:\s+(?:un\s+(?:attimo|momento|po'?|secondo)|(?P<n>[a-z]+|\d{1,2})\s+second[oi]|che\s+(?:si\s+)?(?:carichi|apra|finisca)(?:\s+la\s+pagina)?))?$"),
            "en": re.compile(r"^wait(?:\s+(?:a\s+(?:moment|second|bit|sec)|(?:for\s+)?(?P<n>[a-z]+|\d{1,2})\s+seconds?|for\s+(?:it|the\s+page)\s+to\s+(?:load|open)))?$")}
_NIENTE = {"it": re.compile(r"^(?:fermati|basta|e\s+basta|ecco|fatto|stop)$"), "en": re.compile(r"^(?:stop|that\s+is\s+all|that's\s+all|done)$")}

# i comandi della tastiera detti per nome: (regola sul testo normalizzato, mosse, sicuro). «sicuro» = anche da solo non vuol dire altro; None = da solo
# vuol dire altro («annulla», «cancella»: chissa' cosa): vale solo in fila con altri comandi, oppure subito dopo una mossa (_SEGUE)
_T = lambda x, n=1: {"f": "tasti", "x": x, "n": n}                                            # noqa: E731
_QUELLO = r"(?: (?:il testo|il testo selezionato|la selezione|quello selezionato|questo|questa|questo testo|quel testo|il link|l indirizzo|la parola|la frase|la riga|tutta la riga|l immagine|il file))"
_AZIONI = {
    "it": [(rf"copia(?:lo|la|li|le|re)?{_QUELLO}?", [_T("cmd+c")], False), (r"copia tutto(?: il testo)?", [_T("cmd+a"), _T("cmd+c")], True),
           (r"incolla(?:lo|la|li|le|re)?(?: il testo| qui| li)?", [_T("cmd+v")], False), (rf"taglia(?:lo|la|li|le|re)?{_QUELLO}?", [_T("cmd+x")], False),
           (r"annulla", [_T("cmd+z")], None), (r"(?:annulla|disfa) (?:l ultima (?:cosa|modifica|azione|operazione|mossa)|quello che hai (?:scritto|fatto)|tutto)|fai annulla|torna (?:come|a) prima", [_T("cmd+z")], True),
           (r"rifai|ripristina|rimetti come prima", [_T("cmd+shift+z")], None), (r"ripeti l ultima (?:azione|modifica)", [_T("cmd+shift+z")], True), (r"seleziona(?:re)? tutto(?: il testo)?", [_T("cmd+a")], True),
           (r"(?:vai|manda) a capo|a capo|nuova riga|vai a una nuova riga|metti un a capo", [{"f": "capo"}], True),
           (r"(?:cancella|svuota|elimina) (?:tutto|tutto il testo|il testo|il campo|quello che c e scritto|quello che hai scritto)", [{"f": "svuota"}], False),
           (r"(?:cancella|elimina|togli) l ultima parola", [{"f": "togli", "x": "alt+delete", "n": 1}], True), (r"(?:cancella|elimina|togli) (?:l ultima|la|questa) riga", [{"f": "togli", "x": "cmd+delete", "n": 1}], True),
           (r"(?:cancella|elimina|togli) (?:l ultima lettera|l ultimo carattere)", [{"f": "togli", "x": "delete", "n": 1}], True),
           (r"cancella(?:lo|la|li|le)?(?: tutta)?", [{"f": "togli", "x": "delete", "n": 1}], None), (r"cancella (?:la selezione|quello selezionato|il testo selezionato)", [{"f": "togli", "x": "delete", "n": 1}], True),
           (r"salva(?:lo|la|li|le|re)?(?: tutto| il documento| il file| la nota| le modifiche| il lavoro| la pagina)?", [_T("cmd+s")], False), (r"salva(?:lo|la)? con (?:nome|un altro nome)", [{"f": "voce", "x": "salva con nome"}], True),
           (r"(?:(?:apri|crea|fai)(?:mi)? )?(?:una |un )?(?:nuova|altra) scheda(?: nuova)?", [_T("cmd+t")], True), (r"chiudi(?:mi)? (?:la |questa |quella )?(?:scheda|finestra|pagina)", [_T("cmd+w")], True),
           (r"riapri (?:la |l ultima )?scheda(?: chiusa)?", [_T("cmd+shift+t")], True), (r"(?:(?:apri|crea)(?:mi)? )?(?:una |un )?(?:nuova|altra) finestra", [_T("cmd+n")], True),
           (r"(?:apri|crea|fai)(?:mi)? (?:una |un )?(?:nuov[oa] |altr[oa] )?(?:documento|nota|foglio|presentazione)(?: nuov[oa]| vuot[oa])?|nuov[oa] (?:documento|nota|foglio|presentazione)", [{"f": "nuovo"}], False),
           (r"crea(?:mi)? (?:una |un )?(?:nuova )?cartella(?: nuova)?", [_T("cmd+shift+n")], False),
           (r"(?:ricarica|aggiorna)(?:mi)? (?:la |questa )?(?:pagina|scheda)", [_T("cmd+r")], True), (r"ricarica", [_T("cmd+r")], False),
           (r"(?:torna|vai) (?:indietro )?(?:di una pagina|alla pagina (?:precedente|prima|di prima))|pagina (?:precedente|prima)", [{"f": "voce", "x": "indietro"}], True),
           (r"(?:torna |vai )?indietro", [{"f": "voce", "x": "indietro"}], False), (r"(?:vai )?(?:alla )?pagina (?:successiva|dopo|seguente)", [{"f": "voce", "x": "avanti"}], True),
           (r"(?:(?:metti(?:lo|la)?|vai|passa|apri) )?(?:a |in )?(?:a )?(?:tutto schermo|schermo intero)|esci da(?:llo)? (?:schermo intero|tutto schermo)", [_T("ctrl+cmd+f")], True),
           (r"(?:ingrandisci|zoom avanti|fai zoom|aumenta lo zoom)(?: la pagina| il testo| i caratteri)?", [_T("cmd++", 2)], False), (r"(?:rimpicciolisci|zoom indietro|diminuisci lo zoom|riduci lo zoom)(?: la pagina| il testo| i caratteri)?", [_T("cmd+-", 2)], False),
           (r"(?:riduci (?:a icona|la finestra)|minimizza)(?: la finestra)?", [_T("cmd+m")], True), (r"nascondi (?:la finestra|l app|questa app)", [_T("cmd+h")], True),
           (r"apri spotlight", [_T("cmd+space")], True), (r"(?:cambia|passa all altra) app|torna all app di prima", [_T("cmd+tab")], True), (r"(?:mostra|vai alla|fammi vedere la) scrivania", [_T("fn+f11")], True),
           (r"seleziona(?:mi)? l ultima parola", [_T("alt+shift+left")], True), (r"seleziona(?:mi)? l ultima riga", [_T("cmd+down"), _T("cmd+shift+left")], True), (r"seleziona(?:mi)? (?:la|questa) riga", [_T("cmd+left"), _T("cmd+shift+right")], True),
           (r"seleziona(?:mi)? (?:il|questo) paragrafo", [_T("alt+up"), _T("alt+shift+down")], True), (r"seleziona(?:mi)? fino alla fine", [_T("cmd+shift+down")], True), (r"seleziona(?:mi)? fino all inizio", [_T("cmd+shift+up")], True)],
    "en": [(r"copy(?: (?:it|that|this|them|the text|the selection|this text|the link|the selected text))?", [_T("cmd+c")], False), (r"copy (?:everything|all(?: the text)?)", [_T("cmd+a"), _T("cmd+c")], True),
           (r"paste(?: (?:it|that|this|them|here|the text|it here))?", [_T("cmd+v")], False), (r"cut(?: (?:it|that|this|them|the text|the selection))?", [_T("cmd+x")], False),
           (r"undo", [_T("cmd+z")], None), (r"undo (?:the last (?:thing|change|action|edit)|that|it|what you (?:did|wrote|typed))", [_T("cmd+z")], True), (r"redo(?: (?:it|that))?", [_T("cmd+shift+z")], None), (r"redo the last change", [_T("cmd+shift+z")], True),
           (r"select (?:all|everything)(?: the text)?", [_T("cmd+a")], True), (r"(?:go to|start) a new line|new line|line break|add a new line", [{"f": "capo"}], True),
           (r"(?:clear|delete|erase) (?:everything|all(?: the text)?|the text|the field|what you (?:wrote|typed))", [{"f": "svuota"}], False), (r"(?:delete|erase|remove) the last word", [{"f": "togli", "x": "alt+delete", "n": 1}], True),
           (r"(?:delete|erase|remove) (?:the last|this|the) line", [{"f": "togli", "x": "cmd+delete", "n": 1}], True), (r"(?:delete|erase|remove) the last (?:letter|character)", [{"f": "togli", "x": "delete", "n": 1}], True),
           (r"delete(?: (?:it|that|this))?", [{"f": "togli", "x": "delete", "n": 1}], None), (r"delete the (?:selection|selected text)", [{"f": "togli", "x": "delete", "n": 1}], True), (r"save(?: (?:it|that|this|the (?:file|document|note|page|changes)|everything))?", [_T("cmd+s")], False),
           (r"save (?:it |this )?as", [{"f": "voce", "x": "salva con nome"}], True), (r"(?:open|create) (?:a |another )?(?:new )?tab|(?:a |another )?new tab", [_T("cmd+t")], True),
           (r"close (?:the |this |that )?(?:tab|window|page)", [_T("cmd+w")], True), (r"reopen (?:the |the last )?(?:closed )?tab", [_T("cmd+shift+t")], True), (r"(?:(?:open|create) )?(?:a |another )?new window", [_T("cmd+n")], True),
           (r"(?:open|create|make|start) (?:a )?(?:new |blank )?(?:document|note|sheet|presentation)|new (?:document|note|sheet|presentation)", [{"f": "nuovo"}], False), (r"(?:create|make) (?:a )?(?:new )?folder", [_T("cmd+shift+n")], False),
           (r"(?:reload|refresh)(?: (?:the |this )?(?:page|tab))", [_T("cmd+r")], True), (r"reload|refresh", [_T("cmd+r")], False), (r"(?:go )?back (?:a|one) page|(?:go (?:back )?to )?(?:the )?previous page", [{"f": "voce", "x": "indietro"}], True),
           (r"(?:go )?back", [{"f": "voce", "x": "indietro"}], False), (r"(?:go (?:forward )?to )?(?:the )?next page|go forward", [{"f": "voce", "x": "avanti"}], True),
           (r"(?:go |enter |make it |switch to )?full ?screen|exit full ?screen", [_T("ctrl+cmd+f")], True), (r"zoom in(?: on the page)?|make (?:it|the text) bigger", [_T("cmd++", 2)], False), (r"zoom out|make (?:it|the text) smaller", [_T("cmd+-", 2)], False),
           (r"minimi[sz]e(?: the window)?", [_T("cmd+m")], True), (r"hide (?:the window|the app|this app)", [_T("cmd+h")], True), (r"open spotlight", [_T("cmd+space")], True), (r"switch apps?|go back to the (?:previous|last) app", [_T("cmd+tab")], True),
           (r"show (?:me )?the desktop", [_T("fn+f11")], True), (r"select the last word", [_T("alt+shift+left")], True), (r"select the last line", [_T("cmd+down"), _T("cmd+shift+left")], True),
           (r"select (?:the|this) line", [_T("cmd+left"), _T("cmd+shift+right")], True), (r"select (?:the|this) paragraph", [_T("alt+up"), _T("alt+shift+down")], True)]}
_AZ = {k: [(re.compile(rf"^(?:{rx})$"), m, s) for rx, m, s in v] for k, v in _AZIONI.items()}
_INCOLLA_IN = {"it": re.compile(r"^incolla(?:lo|la|li|le|re)?\s+(?P<in>in\s+|nel\s+|nella\s+|nello\s+|nell'\s*|su\s+|sul\s+|sulla\s+)(?P<x>.+)$"), "en": re.compile(r"^paste(?:\s+(?:it|that|this|them))?\s+(?P<in>in(?:to)?\s+|on\s+)(?P<x>.+)$")}

# scorrere: il verbo, la direzione, quanto; se resta una parola che non c'entra non e' questo
_SC_VERBI = {"it": {"scorri": "giu", "scorrere": "giu", "scrolla": "giu", "scrollare": "giu", "scendi": "giu", "sali": "su", "risali": "su", "pagina": "", "vai": "", "torna": "", "portami": "", "spostati": ""},
             "en": {"scroll": "giu", "scrolling": "giu", "page": "", "go": "", "back": "", "take": "", "jump": "", "keep": ""}}
_SC_DIR = {"it": {"giu": "giu", "basso": "giu", "sotto": "giu", "su": "su", "alto": "su", "sopra": "su", "destra": "destra", "sinistra": "sinistra", "fondo": "fondo", "fine": "fondo", "cima": "cima", "inizio": "cima"},
           "en": {"down": "giu", "lower": "giu", "up": "su", "higher": "su", "right": "destra", "left": "sinistra", "bottom": "fondo", "end": "fondo", "top": "cima", "beginning": "cima", "start": "cima"}}
_SC_PIENE = {"it": {"un", "po", "poco", "di", "in", "verso", "il", "la", "alla", "all", "nella", "della", "pagina", "ancora", "fino", "a", "al", "piu", "tanto", "molto", "parecchio", "qualche", "riga", "righe", "una", "leggermente",
                    "piano", "veloce", "velocemente", "schermata", "lista", "documento", "finestra", "sito", "lo", "schermo", "del", "nel", "ad", "sempre", "tutto", "lentamente", "appena"},
             "en": {"a", "bit", "little", "more", "the", "of", "to", "page", "further", "all", "way", "some", "notch", "notches", "lines", "line", "one", "lot", "slowly", "quickly", "me", "scrolling", "on", "list", "this", "very", "again", "just"}}


def _quanto(words: list[str], lg: str) -> int:
    if lg == "it":
        poco, pagina, tanto = {"po", "poco", "qualche", "leggermente", "appena"}, {"pagina", "schermata"}, {"tanto", "molto", "parecchio"}
    else:
        poco, pagina, tanto = {"bit", "little", "notch"}, {"page"}, {"lot"}
    for w in words:
        n = int(w) if w.isdigit() else _NUM[lg].get(w) if w not in ("un", "una", "a", "an", "one") else None
        if n and ({"righe", "riga", "lines", "line", "notches"} & set(words)):
            return max(1, min(30, round(n * (0.25 if "notches" not in words else 2))))
    if tanto & set(words):
        return 22
    if poco & set(words):
        return 3
    return 13 if pagina & set(words) and ({"una", "one", "a"} & set(words) or words[0] in ("pagina", "page")) else 7


def _scorri(f: str, lg: str) -> list[dict] | None:
    words = _n(f).split()
    if not words or words[0] not in _SC_VERBI[lg] or len(words) > 12:
        return None
    verbo, resto = words[0], words[1:]
    libero = _SC_VERBI[lg][verbo] != ""                                       # «scorri», «scendi», «scroll»: bastano loro; «vai», «torna», «go»: serve dire dove
    dirs = [w for w in resto if w in _SC_DIR[lg]]
    altro = [w for w in resto if w not in _SC_DIR[lg] and w not in _SC_PIENE[lg] and not w.isdigit() and w not in _NUM[lg]]
    if altro or (not dirs and not libero and not (lg == "en" and verbo == "keep" and "scrolling" in resto)):
        return None
    if verbo in ("vai", "torna", "portami", "spostati", "go", "back", "take", "jump") and dirs and dirs[-1] in ("destra", "sinistra", "right", "left", "sotto", "sopra"):
        return None
    d = _SC_DIR[lg][dirs[-1]] if dirs else (_SC_VERBI[lg][verbo] or "giu")
    if verbo in ("sali", "risali") and d == "giu":
        return None
    if d in ("giu", "su") and {"fino", "way"} & set(resto):
        d = {"giu": "fondo", "su": "cima"}[d]
    if verbo in ("page", "pagina") and not dirs:
        return None
    return [{"f": "scorri", "x": d, "n": 1 if d in ("fondo", "cima") else _quanto(words, lg)}]


# =================================================================================================== i tasti
def combo(f: str, lg: str, nudo: bool = False) -> dict | None:
    """«comando shift t», «cmd+v», «invio», «freccia giù tre volte» -> {"f":"tasti",…}. nudo = senza il verbo davanti: allora servono parole che non vogliono dire altro."""
    s = f.strip(" .,!?;\"")
    n = 1
    m = _VOLTE[lg].match(s)
    if m and not m.group("b").strip():
        w = re.sub(r"\s*times$", "", m.group("n")).strip()
        n = {"twice": 2, "once": 1}.get(w) or (int(w) if w.isdigit() else _NUM[lg].get(w, 0))
        if not n:
            return None
        s = m.group("a").strip()
    s = re.sub(r"^(?:(?:il|la|lo|i|the|le)\s+)?(?:(?:tasto|tasti|combinazione|scorciatoia|key|keys|shortcut|lettera|letter)\s+)?", "", s) if not nudo else s
    s = re.sub(r"^(?:il|la|lo|the)\s+|^l'\s*", "", s)
    s = s.replace("⌘", " cmd ").replace("⇧", " shift ").replace("⌥", " alt ").replace("⌃", " ctrl ")
    segno = re.search(r"(?<=[\s+])([+\-.,])$", s)                             # «cmd +», «cmd -»
    coda = segno.group(1) if segno else ""
    words = _n(re.sub(r"[+\-]", " ", s)).split()
    mods: list[str] = []
    i = 0
    while i < len(words) and (words[i] in _MOD or (mods and words[i] in ("piu", "plus", "e", "and", "con", "with") and i + 1 < len(words))):
        if words[i] in _MOD and _MOD[words[i]] not in mods:
            mods.append(_MOD[words[i]])
        i += 1
    resto = " ".join(w for w in words[i:] if w not in ("tasto", "key")) if mods else " ".join(words)
    nomi = _TASTI[lg]
    tasto = (nomi.get(resto) or (_TASTI["en"].get(resto) if mods or not nudo else None)) if resto else None
    if tasto is None and resto.startswith("freccia ") and resto.split()[-1] in _FRECCE:
        tasto = _FRECCE[resto.split()[-1]]
    if tasto is None and re.fullmatch(r"f(?:1[0-2]|[1-9])", resto):
        tasto = resto
    if tasto is None and mods:
        if re.fullmatch(r"[a-z0-9]", resto):
            tasto = resto
        elif resto in _SEGNI_TASTO or coda:
            tasto = coda or _SEGNI_TASTO[resto]
    if tasto is None and not nudo and re.search(r"^(?:il\s+|la\s+|the\s+)?(?:tasto|lettera|key|letter)\s+[a-z0-9]$", f.strip(" .")):
        tasto = f.strip(" .")[-1]
    if tasto is None:
        return None
    if nudo and not mods and lg == "en" and resto in ("up", "down", "left", "right", "home", "end", "delete", "return", "space"):
        return None
    if nudo and not mods and lg == "it" and resto in ("cancella", "fine", "inizio", "spazio"):
        return None
    return {"f": "tasti", "x": "+".join(mods + [tasto]), "n": max(1, min(50, n))}


# =================================================================================================== il testo dettato
_PAUSA_EMAIL = {"it": re.compile(r"(?<=\w)[,;.]+\s+(?=chiocciola\b|(?:punto|trattino)\s+\w+(?:\s+punto\s+\w+)?\s*(?:$|[,;.]|chiocciola\b|punto\b|nel|e\s|e$))|(?<=\bchiocciola)[,;.]+\s+|(?<=\bpunto)[,;.]+\s+(?=(?:com|it|net|org|eu|info|gov|edu|io)\b)", re.I),
                "en": re.compile(r"(?<=\w)[,;.]+\s+(?=(?:at|dot)\s+[\w-]+(?:\s+dot\b|\.(?:com|it|net|org|eu|co)\b|\s*$))|(?<=\bdot)[,;.]+\s+(?=(?:com|it|net|org|eu|co|gov|edu|io)\b)", re.I)}


def _segni(x: str, lg: str) -> str:
    """I segni detti a parole: «ciao virgola come stai punto interrogativo» -> «ciao, come stai?». «Punto» da solo si cambia solo in fondo, e non in «a che punto»."""
    if re.search(r"\bchiocciola\b|@|\bdot\s+(?:com|it|net|org|eu|co)\b", x, re.I):
        x = _PAUSA_EMAIL[lg].sub(" ", x)                                     # «luca, chiocciola example. Punto com»
    e_poi = r"(?:,?\s+(?:e\s+)?poi)?" if lg == "it" else r"(?:,?\s+(?:and\s+)?then)?"
    if lg == "it":
        x = re.sub(e_poi + r"(?=\s+(?:(?:un\s+)?punto(?:\s+(?:interrogativo|esclamativo))?|virgola|due\s+punti)\s*$)", "", x, flags=re.I)
        for rx, s in ((r"\s+punto\s+interrogativo\b", "?"), (r"\s+punto\s+esclamativo\b", "!"), (r"\s+punto\s+e\s+virgola\b", ";"), (r"\s+due\s+punti\b", ":"), (r"\s+(?:puntini|tre\s+puntini)\b", "…"),
                      (r"\s+virgola\b", ","), (r"\s*\bchiocciola\b\s*", "@"), (r"(?<=[\w@])\s+punto\s+(?=(?:com|it|net|org|eu|info|gov|edu|io)\b)", ".")):
            x = re.sub(rx, s, x, flags=re.I)
        x = re.sub(r"(?<!\bil)(?<!\bun)(?<!\bal)(?<!\bdel)(?<!\bche)(?<!\bsul)(?<!\bquel)(?<!\bdal)(?<!\bdi)(?<!\bin)(?<!\ba)(?<!\bsu)(?<!\bquesto)(?<!\bogni)(?<!\bprimo)(?<!\bmezzo)(?<!\bbuon)\s+punto\s*$", ".", x, flags=re.I)
    else:
        x = re.sub(e_poi + r"(?:\s+(?:a|an))?(?=\s+(?:period|full\s+stop|comma|question\s+mark|exclamation\s+(?:mark|point))\s*$)", "", x, flags=re.I)
        for rx, s in ((r"\s+question\s+mark\b", "?"), (r"\s+exclamation\s+(?:mark|point)\b", "!"), (r"\s+semicolon\b", ";"), (r"\s+colon\b", ":"), (r"\s+comma\b", ","), (r"(?<=[\w@.])\s+dot\s+(?=(?:com|it|net|org|eu|co|gov|edu|io)\b)", "."),
                      (r"(?<=\w)\s+at\s+(?=[\w-]+\.(?:com|it|net|org|eu|co|gov|edu|io)\b)", "@"), (r"\s+(?:full\s+stop|period)\s*$", ".")):
            x = re.sub(rx, s, x, flags=re.I)
    punto = r"punto" if lg == "it" else r"dot"
    while "@" in x and (y := re.sub(rf"([\w-]+)\s+{punto}\s+(?=[\w.-]+@)", r"\1.", x, flags=re.I)) != x:                       # «mario punto rossi@…»
        x = y
    return x


_SEGNO_SOLO = {"it": {"punto": ".", "virgola": ",", "punto interrogativo": "?", "punto esclamativo": "!", "due punti": ":"}, "en": {"period": ".", "a period": ".", "full stop": ".", "comma": ",", "a comma": ",", "question mark": "?", "a question mark": "?", "an exclamation mark": "!"}}


def _campo(c: str, lg: str) -> str:
    """«campo nome» -> «nome»; «barra di ricerca» -> «@cerca»; «barra degli indirizzi» -> «@url»; «campo di testo» -> «»."""
    c = _n(c)
    if re.search(r"\b(?:ricerca|cerca|search)\b", c):
        return "@cerca"
    if re.search(r"^barra (?:degli |dell |dei )?(?:indirizz[oi]|url|sit[oi])$|^(?:address|url|location) bar$", c):
        return "@url"
    if re.fullmatch(_GENERICO[lg], c):
        return ""
    c = re.sub(r"^(?:campo|casella|barra|riquadro|box|spazio|area|finestrella)\s*|\s*(?:text box|textbox|field|box|bar|area)$", "", c).strip()
    c = re.sub(r"^(?:(?:di|del|della|dello|dell|dei|per|con|chiamat[oa]|the|called)\s+)+(?:(?:il|lo|la|l|i|gli|le)\s+)?", "", c).strip()
    return "" if c in ("testo", "attivo", "vuoto", "text", "active", "di testo", "qui", "giusto", "") else c


def _annuncio_e_posto(fx: str, lg: str) -> int:
    """«questa frase nel campo di testo, ciao…»: quanto e' lungo l'annuncio, se subito dopo viene il posto (0 = non e' cosi')."""
    m = _ANNUNCIO_POI[lg].match(fx)
    return m.end() if m and _posto(fx[m.end():], lg) is not None else 0


def nome_campo(c: str) -> str:
    """Il nome di un campo detto a voce, come lo cerca nella finestra."""
    return _campo(piega(c), "en" if i18n.is_en() else "it")


def _posto(fx: str, lg: str) -> tuple[str, int, str] | None:
    """Dove scrivere, detto prima del testo: (campo, dove comincia il testo, che posto e'): «qui» = dove sta il cursore, «g» = detto in generale («nella chat»), «n» = un
    campo che tutti chiamano cosi' («nel nome»), «c» = un nome qualunque («nel campo targa», che finisce dove c'e' un segno)."""
    k = "qui"
    m = _QUI[lg].match(fx)
    if m is None:
        m = _LUOGO[lg].match(fx)
        if m is None:
            return None
        k = next(g for g in "qwgnc" if m.group(g) is not None)
    return "" if k in ("qui", "q", "g") else _campo(m.group(k), lg), m.end() + _ATTACCO[lg].match(fx[m.end():]).end(), {"q": "g", "w": "c"}.get(k, k)


_VUOTO = re.compile(r"^[\s.,;:!?…]*$")
_PARLA_DI_CHAT = re.compile(r"\b(?:vediamo|sentiamo|parliamo|scriviamo|trovi|leggi|scritto|mandat[oaie]|post\w+|mess[oaie]|entra(?:to|ta)?|sei|sono|e'|e|c'e|guarda|see\s+you|talk|posted|sent|is|are|was)\s*$")      # «scrivi ci vediamo nella chat»: e' il testo


def _scrivi(r: str, f: str, lg: str, fila: bool) -> tuple[list[dict], bool] | None:
    """Una mossa di scrittura da un pezzo intero (senza altri comandi dentro): (mosse, sicuro)."""
    m = _PRIMA[lg].match(f)
    if m:
        x = r[m.start("x"):m.end("x")]
        an = _ANNUNCIO[lg].match(piega(x))
        return _testo(x[an.end():] if an else x, _campo(f[m.start("c"):m.end("c")], lg), lg, True, f)
    m = _VERBO_SCRIVI[lg].match(f)
    if not m:
        return None
    v, a = m.group("v"), m.start("x")
    x, fx = r[a:], f[a:]
    certo = v not in ("scrivi", "scrivere", "write", "put", "insert", "enter", "inserisci", "inserire", "input")          # «digita», «type»: si dicono solo per questo
    if v in ("scrivilo", "detta", "dettare") and not x.strip():
        return None
    campo, qui, nome = None, False, ""
    if v == "scrivici" and fx.startswith("dentro "):                          # «scrivici dentro ciao»
        x, fx = "qui " + x, "qui " + fx
    if (g := _GARBO[lg].match(fx)) is not None:                              # «scrivi per favore…», «scrivi per me…»
        x, fx = x[g.end():], fx[g.end():]
    if (n := _annuncio_e_posto(fx, lg)):
        x, fx = x[n:], fx[n:]
    p = _posto(fx, lg)
    if p is not None:
        if p[2] in ("qui", "g"):
            qui = True
        else:
            campo = p[0]
        if p[2] == "c":                                                      # «nel campo targa AB123CD», senza una pausa: dove finisce il nome lo si vede dai campi della finestra
            nome = re.sub(rf"(?i)^.*?\b{_CAMPO[lg]}\s+", "", x[:_LUOGO[lg].match(fx).end()], count=1) if lg == "it" else ""
        x, fx = x[p[1]:], fx[p[1]:]
        if (g := _GARBO[lg].match(fx)) is not None:
            x, fx = x[g.end():], fx[g.end():]
    elif m.group("due"):                                                     # «scrivi: non ci sono»
        certo = True
    elif (ig := _CAMPO_IGNOTO[lg].match(fx)) is not None and not _DOPO[lg].search(fx.rstrip(" .!?")):
        return [{"f": "scrivi", "x": "", "c": _campo(ig.group("c"), lg), "cx": x[ig.start("y"):].strip(" ,;")}], True
    if (an := _ANNUNCIO[lg].match(fx)) is not None:                          # «questa frase: …»
        x, fx, certo = x[an.end():], fx[an.end():], True
    solo = bool(_ANNUNCIO_SOLO[lg].match(fx.strip(" .,;:!?")))
    if _VUOTO.match(x) or solo:                                              # «scrivi nel campo nome.», «scrivi questa frase»: il testo lo chiede
        if not (qui or campo is not None or (certo and v != "scrivilo") or v in ("scrivi", "scrivere", "write") or (solo and v == "type")):
            return None
        return [{"f": "scrivi", "x": "", "c": campo or "", **({"cx": nome} if len(nome.split()) > 1 else {})}], not solo or qui or campo is not None or fx.startswith(("quest", "cosi", "this"))
    intero, lieve = x, False
    d = _DOPO[lg].search(fx.rstrip(" .!?")) if campo is None else None
    if d is None and campo is None and not qui and not m.group("due") and (d := _DOPO_NOTI[lg].search(fx.rstrip(" .!?"))) is not None:
        if d.start() == 0 or not (_FORTI[lg].match(d.group("c")) or len(fx[:d.start()].split()) <= 3 or ("mail" in d.group("c") and re.search(r"@|\bchiocciola\b", fx[:d.start()]))):  # «scrivi ti ho mandato tutto quello che serve nella mail»: e' il testo
            d = None
        else:
            lieve = True                                                     # se poi nella finestra un campo cosi' non c'e', «nel nome» faceva parte del testo
    if d:
        campo = _campo(d.group("c"), lg)
        x, fx = x[:d.start()], fx[:d.start()]
    elif not qui and campo is None and (dg := _DOPO_GEN[lg].search(fx.rstrip(" .!?"))) is not None and (dg.group("c") in ("chat", "conversazione", "conversation") or not _RICHIESTA[lg].match(fx)) \
            and (dg.group("s") or dg.group("v") or len(fx[:dg.start()].split()) <= 4 or (dg.group("c") in ("chat", "conversazione", "conversation") and not _PARLA_DI_CHAT.search(fx[:dg.start()]))):                   # «scrivi ciao nella chat», «scrivi … sullo schermo»
        x, qui = x[:dg.start()] + ("?" if x.rstrip().endswith("?") and _DOMANDA[lg].search(f) else ""), True
    if not qui and not d and campo is None:
        colon = re.match(r"^(?P<k>[^:\"]{1,40}?)\s+(?:qui|qua|here)\s*:\s*(?P<y>.+)$", fx, re.S)          # «digita il tuo nome qui: Luca»
        if colon:
            x, qui = x[colon.start("y"):], True
        else:
            e = _QUI_FINE[lg].search(fx.rstrip(" .!?"))
            if e and (certo or len(fx.split()) <= 6 or fx[:e.start()].endswith((",", ".", ";"))):
                x, qui = x[:e.start()], True
    fx = piega(x)
    if v in ("inserisci", "inserire", "enter", "put", "insert", "input", "immetti") and campo is None and not qui and not m.group("due"):
        if not fila or v in ("put", "insert"):
            return None                                                      # «inserisci un promemoria», «enter»: senza dire dove, non e' questo
    if v in ("scrivimi", "dettami") and campo is None and not qui:
        return None                                                          # «scrivimi la ricetta…»: la vuole da lei
    dove = campo if campo is not None else ""
    if not m.group("due") and not fx.lstrip().startswith('"'):
        if re.match(r"^(?:un|a|an)\s+(?:messaggio|message|text)\b[^:]{0,40}:\s*\S", fx):                # «digita un messaggio per Sara: ci vediamo alle 9»
            x = x[fx.index(":") + 1:]
            return _testo(x, dove, lg, True, f)
        if _COMPONI[lg].match(fx) and len(fx.split()) >= 2:
            if not (fila or qui or campo is not None):
                return None                                                  # «scrivi una poesia sul mare»: la scrive nella sua cartella, come sempre
            return [{"f": "componi", "x": x.strip(" .,;"), "c": dove}], True
        if not qui and campo is None and v not in ("digita", "digitare", "type") and _MESSAGGIO[lg].match(fx):
            return None                                                      # «scrivi a Luca che arrivo tardi»: un messaggio
        if not qui and campo is None and not certo and re.match(r"^(?:su|via|tramite|on|via)\s+(?:whatsapp|telegram|sms|messenger|imessage|instagram)\b", fx):
            return None
        if not qui and campo is None and not certo and re.search(r"\b(?:in|nel|su|dentro|sul|to|into)\s+(?:un|il|quel|questo|a|the|that|this)?\s*(?:file|documento|document)\b", fx):
            return None                                                      # «scrivi tutto in un file»: nella sua cartella, come sempre
        if lg == "en" and not certo and not qui and campo is None and re.match(r"^(?:me|down|about|back|loudly|something)\b", fx):
            return None
        if lg == "it" and not certo and not qui and campo is None and re.match(r"^(?:qualcosa|qualcos'altro|tu|pure|forte|meglio|bene|male|di\s+nuovo|quello\s+che|tutto\s+quello|cosa\s+(?:ne\s+pensi|pensi))\b", fx):
            return None
    out = _testo(x, dove, lg, (certo or qui or campo is not None) and not (lieve and not certo), f)
    if out and lieve:
        out[0][0]["tt"] = _segni(intero, lg).strip(" ,;")
    if out and len(nome.split()) > 1:
        out[0][0]["cx"] = nome
    if out and not out[1] and not _RICHIESTA[lg].search(fx) and not _DA_INVENTARE[lg].match(fx):                 # «scrivi ciao sono Luca»: parole da copiare. Se non c'e' un campo lo dice, invece di rispondere come a una chiacchiera
        out[0][0]["l"] = 1
    return out


def _col_campo(t: str, lg: str) -> bool:
    """«Luca nel campo nome», «Rossi nel cognome»: il testo ha gia' in fondo la sua destinazione, quindi finisce li'."""
    f = piega(_pulisci(t, lg)).rstrip(" .!?")
    v = _VERBO_SCRIVI[lg].match(f)
    if v:
        f = f[v.start("x"):]
        if _posto(f, lg) is not None or _CAMPO_IGNOTO[lg].match(f):          # «scrivi nel campo di testo ciao sono Luca»: il posto e' all'inizio, il testo va avanti
            return False
    if _DOPO[lg].search(f):
        return True
    m = _DOPO_NOTI[lg].search(f)
    return bool(m and _FORTI[lg].match(m.group("c")))


def _altri_campi(r: str, pezzi: list, i: int, lg: str) -> tuple[list[dict], int] | None:
    """Dopo «scrivi Luca nel campo nome»: «Rossi nel campo cognome», «nel cognome Rossi», «email luca@example.com». Torna (mosse, pezzo da cui continuare)."""
    def comando(j: int) -> bool:
        p = piega(_pulisci(r[pezzi[j][2]:pezzi[j][3]], lg))
        return bool(_CHIUSO_V[lg].match(p)) and not _PRIMA_NOTI[lg].match(p) and not _POSTO_SOLO[lg].match(p.rstrip(" .,;!?"))

    primo = r[pezzi[i][2]:pezzi[i][3]].rstrip()
    f = piega(primo)
    m = _PRIMA_NOTI[lg].match(f)
    if m and not _col_campo(primo, lg):
        j = i + 1
        while j < len(pezzi) and not comando(j) and not _PRIMA_NOTI[lg].match(piega(r[pezzi[j][2]:pezzi[j][3]])) and not _col_campo(r[pezzi[j][2]:pezzi[j][3]], lg):
            j += 1
        got = _testo(r[pezzi[i][2] + m.start("x"):pezzi[j - 1][3]], _campo(m.group("c"), lg), lg, True, "")
        return (got[0], j) if got else None
    if comando(i):
        return None
    for j in range(i + 1, min(i + 4, len(pezzi)) + 1):
        if j - 1 > i and comando(j - 1):
            return None
        t = r[pezzi[i][2]:pezzi[j - 1][3]]
        noto = _DOPO_NOTI[lg].search(piega(t).rstrip(" .!?"))
        if _col_campo(t, lg) or noto:
            v = "scrivi " if lg == "it" else "type "
            if noto and not _DOPO[lg].search(piega(t).rstrip(" .!?")):       # «…nell'email», in una fila di campi, e' il campo email: detto per esteso non ci sono dubbi
                t = t[:noto.start()] + (f" nel campo {noto.group('c')}" if lg == "it" else f" in the {noto.group('c')} field")
            got = _scrivi(v + t, piega(v + t), lg, True)
            if not got:
                return None
            for x in got[0]:
                x.pop("tt", None)                                            # in una fila di campi «nel cognome» e' un campo
            return got[0], j
    return None


def _testo(x: str, campo: str, lg: str, certo: bool, _f: str) -> tuple[list[dict], bool] | None:
    x = re.sub(r"[ \t]+", " ", x).strip(" ,;")
    if re.search(r"(?<![.\s])\.$", x) and (campo or len(x.split()) <= 4) and not re.search(r"(?:^|\s)(?:\w{1,2}\.)+$", x):           # il punto in fondo lo mette il riconoscimento: «Luca.» nel campo nome no
        x = x[:-1]
    q = re.match(r'^(["“«])(.+?)(["”»])[.]?$', x, re.S)
    if q:
        x = q.group(2)
    if campo and campo[:1] != "@":                                           # «inserisci il codice 4521 nel campo codice» -> 4521
        y = re.match(rf"^(?:il|lo|la|l'|the)\s*{re.escape(campo)}[,.;:]?\s+(?=\S)", piega(x))
        if y and len(x) > y.end():
            x = x[y.end():]
    capo = re.search(r"\s+(?:e\s+)?(?:vai\s+a\s+capo|a\s+capo|nuova\s+riga|and\s+a\s+new\s+line|new\s+line)[.]?$", piega(x))
    if capo:
        x = x[:capo.start()]
    x = _segni(x, lg).strip()
    if not x or len(x) > MAX_TESTO:
        return None
    p = _PERSONALE[lg].match(re.sub(r"[,;.](?=\s)", "", piega(x).strip(" .")))
    mossa = {"f": "scrivi", "x": x, "c": campo}
    if p:
        mossa["mio"] = _n(p.group("k"))
    return [mossa] + ([{"f": "capo"}] if capo else []), certo


# =================================================================================================== un pezzo = un comando
def _pulisci(r: str, lg: str) -> str:
    """Via «Aria», «per favore», «ora»… davanti, e «puoi…»: quello che resta comincia col verbo."""
    for _ in range(3):
        f = piega(r)
        m = _AVVIO[lg].match(f) or _PUOI[lg].match(f)
        if not m or m.end() >= len(r):
            break
        r = r[m.end():].lstrip(" ,")
    return _come_scrivi(r.strip(), lg)


# parole che il riconoscimento confonde (misurato con le voci del Mac): «campo di tetto» = «campo di testo», «scrivi … e premi in giro» = «e premi invio»
_SENTITO_MALE = [(re.compile(r"\b((?:campo|casella|area|riquadro)\s+(?:di|del))\s+(?:tetto|testa|testi|test|teso|te)\b(?!\s+che\b)", re.I), r"\1 testo"),
                 (re.compile(r"(\b(?:scriv|digit|inseris|cerca)\w*\b.*\b(?:e|poi|,|\.)\s*(?:e\s+)?(?:poi\s+)?(?:premi|prendi|batti|schiaccia))\s+(?:in\s+giro|in\s+via|il\s+via|in\s+vio|inviò|inviato|invito|l'invito|in\s+video|il\s+mio|il\s+vio)(?=\s*[.!]?\s*$)", re.I | re.S), r"\1 invio")]


def _rimedia(r: str, lg: str) -> str:
    if lg != "it":
        return r
    for rx, al_posto in _SENTITO_MALE:
        r = rx.sub(al_posto, r)
    return re.sub(r"(?i)\bprendi invio(?=\s*[.!]?\s*$)", "premi invio", r)


def _come_scrivi(r: str, lg: str) -> str:
    """«riscrivi…», «mi scriveresti…», «aggiungi nel campo di testo…» vogliono dire «scrivi…»; e «mi iscrivi nel campo di testo» e' come a volte lo sente il riconoscimento."""
    f = piega(r)
    m = _ALTRO_SCRIVI[lg].match(f)
    if m is None:
        return r
    x = f[m.end():].lstrip(" ,.;:")
    fine = x.rstrip(" ,.;:!?")
    if m.group("sempre") or (m.group("forse") and x and not _RICHIESTA[lg].match(x) and not _DA_INVENTARE[lg].match(x) and not re.search(r"\b(?:file|documento|cartella|nota)\b", x)) or _CAMPO_CHIARO[lg].match(x) or _CAMPO_CHIARO_FINE[lg].search(fine) or ((m.group("posto") or m.group("forse")) and (_posto(x, lg) is not None or _DOPO[lg].search(fine) or _DOPO_GEN[lg].search(fine))):
        return ("scrivi" if lg == "it" else "type") + r[m.end():]
    return r


def _bersaglio(x: str, lg: str) -> dict | None:
    """«sul pulsante Invia», «sull'icona di Finder nel Dock», «il secondo», «il 7» -> cosa cliccare."""
    r = re.sub(r"(?<=\w)[,;.]+(?=\s)", "", x.strip(" .,;!\""))              # «sul secondo, pulsante OK»: la pausa non fa parte del nome
    f = piega(r)
    out: dict = {"f": "clicca"}
    m = _DOCK[lg].search(f)
    if m:
        out["d"], r = "dock", r[:m.start()]
        f = piega(r)
    m = _DALMENU[lg].search(f)
    if m:
        out["d"] = "menu" + (":" + m.group("m").strip() if m.group("m") else "")
        r = r[:m.start()]
        f = piega(r)
    m = _DOVE[lg].search(f)
    if m:
        out["p"] = _n(m.group("d"))
        r = r[:m.start()]
        f = piega(r)
    m = _TESTA[lg].match(f)
    r, f = r[m.end():], f[m.end():]
    m = re.match(r"^(?:numero\s+|number\s+)?(?P<n>\d{1,3})$", f)
    w = re.sub(r"^(?:numero|number)\s+", "", _n(f))
    if m or (w in _NUM[lg] and (w not in ("un", "una", "a", "an", "one") or w != _n(f))):                              # «il 7», «il numero sette», «il ventitré»
        return {**out, "x": f"#{int(m.group('n')) if m else _NUM[lg][w]}"}
    if re.fullmatch(r"(?:qui|qua|li|la|lì|sopra|qui\s+sopra|questo|questa|quello|quella|here|there|it|this|that|right\s+here)", f.strip()):
        return {**out, "x": "@qui"}
    tipi = _TIPO[lg]
    parole = f.split()
    if parole and lg == "it" and parole[0] in tipi and len(parole) > 1:
        if tipi[parole[0]] == "campo" or (parole[0] == "casella" and re.match(r"^casella\s+(?:di\s+(?:testo|ricerca)|email|mail|oggetto)", f)):
            return {**out, "k": "campo", "x": _campo(f, lg)}
        k, a = tipi[parole[0]], len(parole[0])
        r, f = r[a:].lstrip(), f[a:].lstrip()
        m = re.match(r"^(?:(?:di|del|della|dello|con\s+scritto|con\s+la\s+scritta|chiamat[oa]|che\s+dice|che\s+si\s+chiama)\s+|dell'\s*)(?:il\s+|la\s+|lo\s+|l'\s*)?", f)
        if m and k != "":
            r, f = r[m.end():], f[m.end():]
        if k:
            out["k"] = k
    elif parole and lg == "it" and parole[0] in tipi and tipi[parole[0]] == "campo":
        return {**out, "k": "campo", "x": ""}
    elif parole and lg == "en":
        m = re.match(r"^(?P<k>button|link|tab|icon|checkbox|box|field|menu|option)\s+(?:that\s+says|called|named|labeled|labelled|with)\s+(?P<y>.+)$", f)
        if m:
            out["k"] = tipi[m.group("k")]
            r, f = r[m.start("y"):], f[m.start("y"):]
        elif parole[-1] in tipi and len(parole) > 1:
            k = tipi[parole[-1]]
            if k == "campo" or (parole[-1] == "box" and parole[-2] in ("search", "text", "email", "message", "subject")):
                return {**out, "k": "campo", "x": _campo(f, lg)}
            if k:
                out["k"] = k
            if k != "menu" or len(parole) > 1:
                r, f = r[:len(r.rstrip()) - len(parole[-1])].rstrip(), f[:len(f.rstrip()) - len(parole[-1])].rstrip()
        elif parole[0] in ("file", "folder") and len(parole) > 1:
            r, f = r[len(parole[0]):].lstrip(), f[len(parole[0]):].lstrip()
    r = r.strip(" .,;!\"'“”«»")
    if not r or len(r.split()) > 9 or not re.search(r"\w", r):
        return None
    if _ORD[lg].match(f.strip(" .,;!\"'")):
        out["o"] = 1
    return {**out, "x": r}


_SENZA_COSA = {"it": re.compile(r"^(?:(?:su|sul|sullo|sulla|sui|sulle|il|lo|la|l'|un|una|nel|nella|quel|quello|quella)\b'?\s*)*(?:(?:pulsante|bottone|tasto|link|icona|voce|scritta|pulsanti|collegamento)(?:\s+(?:con\s+scritto|che\s+dice|chiamato|di|del|della))?)?$"),
               "en": re.compile(r"^(?:(?:on|the|a|an|that|this)\b\s*)*(?:(?:button|link|icon|item)(?:\s+(?:that\s+says|called|named))?)?$")}


def _clic(r: str, f: str, lg: str) -> tuple[list[dict], bool] | None:
    m = _CLIC[lg].match(f)
    if not m:
        return None
    sce = m.group("sce")
    if not m.group("x"):
        return ([{"f": "clicca", "x": "@qui"} | ({"n": 2} if m.group("dop") else {}) | ({"b": "destro"} if m.group("des") else {})], bool(m.group("dop") or m.group("des"))) if (m.group("cli") or m.group("dop") or m.group("des")) else None
    x, fx = r[m.start("x"):].strip(), f[m.start("x"):].strip()
    extra: dict = {}
    if m.group("dop"):
        extra["n"] = 2
    if m.group("des"):
        extra["b"] = "destro"
    v = re.match(r"^(?:(?P<n>due|tre|2|3)\s+volte|(?P<t>twice|three\s+times))\s+(?=\S)", fx) or re.search(r"\s+(?:(?P<n>due|tre|2|3)\s+volte|(?P<t>twice|three\s+times))$", fx)
    if v:
        extra["n"] = 3 if (v.group("n") in ("tre", "3") or (v.group("t") or "").startswith("three")) else 2
        x = (x[v.end():] if v.start() == 0 else x[:v.start()]).strip()
        fx = piega(x)
    v = re.search(r"\s*\b(?:con\s+il|col|with\s+the)\s+(?:tasto\s+)?(?:destro|right\s+(?:mouse\s+)?button)\b\s*", fx)
    if v:
        extra["b"] = "destro"
        x = (x[:v.start()] + " " + x[v.end():]).strip()
        fx = piega(x)
    if _NON_CLIC[lg].match(fx) or (sce and re.match(r"^(?:un|uno|una|a|an)\s", fx)):
        return None
    if sce and lg == "en" and re.match(r"^(?:my|your|if|on|in|with|whether|the\s+(?:weather|time|news|mail|email|calendar))\b", fx):
        return None
    if not sce and _SENZA_COSA[lg].match(fx.strip(" .,;:!?")):               # «clicca su», «clicca sul pulsante»: su cosa, lo chiede
        return [{"f": "clicca", "x": "", **extra}], True
    b = _bersaglio(x, lg)
    if b is None:
        return None
    if sce and sce.startswith(("spunta", "attiva", "metti", "check", "tick")):
        b.setdefault("k", "casella")
    if sce:
        if len(b["x"].split()) > 6:
            return None
        b["forse"] = 1
    return [{**b, **extra}], not sce


def _noto(x: str) -> str:
    """Un nome che di sicuro e' un'app («app») o un sito («sito»), altrimenti vuoto."""
    from .intent_mac import _KNOWN_APPS, _KNOWN_APPS_EN
    from .macos import APP_ALIASES, SITES, SITES_EN
    n = _n(x)
    if n in APP_ALIASES or n in _BROWSER or re.fullmatch(_KNOWN_APPS, n) or re.fullmatch(_KNOWN_APPS_EN, n) or n in {_n(v) for v in APP_ALIASES.values()} or n in ("finder", "whatsapp", "telegram"):
        return "app"
    if n in SITES or n in SITES_EN or re.fullmatch(r"(?:www\.)?[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:com|it|net|org|eu|io|info|gov|edu|tv|app|dev)(?:/\S*)?", piega(x).strip()):
        return "sito"
    return ""


def _apri(r: str, f: str, lg: str, prima: list[dict]) -> tuple[list[dict], bool] | None:
    m = _APRI[lg].match(f)
    if not m:
        return None
    v, x, fx = m.group("v"), r[m.start("x"):].strip(" .,;!"), f[m.start("x"):].strip(" .,;!")
    fx = re.sub(r"\s+", " ", fx)
    vai = v.startswith(("vai", "torna", "entra", "portami", "passa", "go", "switch", "take"))
    e = re.match(r"^(?:l'app(?:licazione)?|il\s+programma|the\s+app|the\s+program)\s+(?:di\s+)?", fx)
    s = re.match(r"^(?:il\s+sito|the\s+(?:website|site))\s+(?:(?:di|del|della|web|of)\s+)*", fx) or re.search(r"\s+(?:website|site)$", fx)
    if e:
        return [{"f": "apri", "x": x[e.end():].strip()}], False
    if s:
        y = x[s.end():] if s.start() == 0 else x[:s.start()]
        return ([{"f": "sito", "x": y.strip()}], False) if y.strip() else None
    if _ORD[lg].match(fx):
        b = _bersaglio(x, lg)
        return ([{**b, "f": "apri_el"}], False) if b else None
    cart = _CARTELLE.get(re.sub(r"^(?:la |the |my |cartella |nella |the )+", "", _n(x)))
    nel_finder = any(p.get("f") == "apri" and _n(p.get("x", "")) == "finder" or p.get("f") == "cartella" for p in prima)
    if cart and (nel_finder or re.match(r"^(?:la\s+)?cartella\b|.*\bfolder$", fx)):
        return [{"f": "cartella", "x": cart}], False
    k = _COSE[lg].match(fx)
    if k and not vai or (k and nel_finder):
        g = k.groupdict()
        y = (k.start("x"), k.end("x")) if g.get("x") else (k.start("x2"), k.end("x2"))
        tipo = g.get("k") or g.get("k2")
        if tipo == "menu":
            return [{"f": "clicca", "x": x[y[0]:y[1]].strip(), "k": "menu"}], False
        return [{"f": "apri_el", "x": x[y[0]:y[1]].strip(), "t": tipo}], False
    nome = re.sub(rf"^{_ART[lg]}", "", fx)
    y = x[len(fx) - len(nome):] if nome != fx and len(x) >= len(fx) else x
    noto = _noto(y)
    if noto == "app":
        return [{"f": "apri", "x": y}], False
    if noto == "sito":
        return [{"f": "sito", "x": y}], False
    if y == x and x[:1].isupper() and len(x.split()) <= 3 and not re.search(r"[,;:?]", x):            # un nome proprio che non conosco: forse un'app, lo si vede sul Mac
        return [{"f": "apri", "x": x, "boh": 1}], False
    if nel_finder and len(x.split()) <= 4:
        return [{"f": "apri_el", "x": y}], False
    return None


def _pezzo(r: str, lg: str, base: Base | None, prima: list[dict], fila: bool) -> tuple[list[dict], bool] | None:
    """Un pezzo di frase -> (mosse, sicuro), oppure None. `prima` = le mosse gia' trovate nella stessa frase; `fila` = fa parte di una fila di comandi."""
    r = _pulisci(r, lg)
    if not r:
        return [], True
    f = piega(r)
    c = _coda(f, lg)
    scrivi = _VERBO_SCRIVI[lg].match(f) or _PRIMA[lg].match(f)
    if c and not scrivi:
        r = r[:c.start()].rstrip(" ,")
        f = piega(r)
    nudo = f.strip(" .,;!?")
    t = _n(r)
    if _NIENTE[lg].match(nudo):
        return ([], True) if fila else None
    m = _ASPETTA[lg].match(nudo)
    if m:
        w = m.groupdict().get("n")
        return ([{"f": "aspetta", "n": min(20, int(w) if w and w.isdigit() else _NUM[lg].get(w or "", 2))}], True) if fila else None
    if _NUMERI[lg].match(nudo):
        return ([{"f": "numeri", "x": "si"}], True) if not (nudo in ("numeri", "numbers") and not fila) else None
    if _NUMERI_NO[lg].match(nudo):
        return [{"f": "numeri", "x": "no"}], True
    for rx, mosse, certo in _AZ[lg]:
        if rx.match(t) and (certo is not None or fila):
            return [dict(x) for x in mosse], bool(certo)
    m = _INCOLLA_IN[lg].match(nudo)
    if m:
        x = r[m.start("x"):m.end("x")]
        if re.match(r"^(?:fondo|fine|the\s+(?:end|bottom))", m.group("x")):
            return [_T("cmd+down"), _T("cmd+v")], True
        if re.search(rf"\b{_CAMPO[lg]}\b|\bricerca\b|\bsearch\b", m.group("x")):
            return [{"f": "incolla", "c": _campo(m.group("x"), lg)}], True
        if _noto(x) == "app":
            return [{"f": "apri", "x": x}, {"f": "incolla", "c": ""}], True
        return None
    m = re.match(r"^(?:premi|premere|batti|battere|dai|schiaccia|pigia|clicca|digita|usa|fai|press|hit|push|use|type)\s+(?:su\s+|sul\s+|sulla\s+|the\s+)?(?P<x>.+)$", nudo)
    if m:
        k = combo(m.group("x"), lg)
        if k and not (nudo.startswith(("digita", "type", "fai")) and "+" not in k["x"] and k["x"] not in ("return", "tab", "esc")):
            return [k], True
    k = combo(nudo, lg, nudo=True)
    if k:
        return [k], True
    s = _scorri(nudo, lg)
    if s:
        return s, True
    m = re.match(r"^(?:premi|metti|fai|press|hit)\s+(?:play|pausa|pause|stop)$", nudo)
    if m and base is not None:
        b = base(r)
        b = b if b is not None and b.name == "MUSICA" else base("metti in pausa" if "paus" in nudo and lg == "it" else "riprendi la musica" if lg == "it" else "pause the music" if "paus" in nudo else "resume the music")
        return ([{"f": "fai", "t": b.name, "a": b.arg, "mia": 1}], False) if b is not None and b.name == "MUSICA" else None
    m = _METTI[lg].match(f)
    if m and (_DOPO[lg].search(nudo) or (fila and _DOPO_NOTI[lg].search(nudo))):                          # «metti Luca nel campo nome» = scrivi
        v = "inserisci " if lg == "it" else "type "
        r = v + r[m.end():]
        f = piega(r)
        scrivi = True
    m = _COMPILA_UNO[lg].match(f)
    if m and not _COMPILA[lg].match(f):
        return _testo(r[m.start("x"):m.end("x")], _campo(m.group("c"), lg), lg, True, f)
    w = _scrivi(r, f, lg, fila)
    if w is not None:
        return w
    if scrivi:
        return None
    m = _VAI_CAMPO[lg].match(nudo)
    if m and (fila or _CAMPO_FAMOSO[lg].search(m.group("x"))):               # «vai sul campo di ricerca», «spostati nel campo nome»: ci clicca
        v = re.match(r"^(?:campo|casella)\s+(?:(?P<d>successiv[oa]|seguente|prossim[oa]|dopo)|precedente|prima)$|^(?:(?P<e>next)|previous)\s+(?:field|box)$", m.group("x"))
        if v:
            return [{"f": "tasti", "x": "tab" if v.group("d") or v.group("e") else "shift+tab", "n": 1}], True
        x = ("clicca sul " if lg == "it" else "click the ") + r[m.start("x"):m.end("x")]
        return _clic(x, piega(x), lg)
    cl = _clic(r, f, lg)
    if cl is not None:
        return cl
    m = _MENU_PRIMA[lg].match(nudo)
    if m:
        return [{"f": "clicca", "x": r[m.start("x"):m.end("x")].strip(" .\""), "d": "menu:" + m.group("m").strip()}], True
    m = _SCHEDA[lg].match(nudo)
    if m:
        g = "x" if m.group("x") else "y"
        return [{"f": "clicca", "x": r[m.start(g):m.end(g)].strip(), "k": "scheda" if re.search(r"\b(?:scheda|linguetta|tab)\b", nudo) else "menu"}], True
    m = _TRASCINA[lg].match(nudo)
    if m:
        a, b = _bersaglio(r[m.start("x"):m.end("x")], lg), _bersaglio(r[m.start("y"):m.end("y")], lg)
        return ([{"f": "trascina", "x": a["x"], "y": b["x"]}], True) if a and b else None
    m = _CERCA[lg].match(nudo)
    if m:
        x = r[m.start("x"):m.end("x")]
        p = _NELLAPAGINA[lg].match(m.group("x"))
        if p:
            g = "x" if p.group("x") else "y"
            return [{"f": "trova", "x": x[p.start(g):p.end(g)].strip(" \"«»")}], True
        d = _DOPO[lg].search(piega(x))
        if d and _campo(d.group("c"), lg) == "@cerca":
            return [{"f": "cerca", "x": x[:d.start()].strip()}], True
        if fila:
            e = _CERCA_SU_PRIMA[lg].match(piega(x))                             # «cerca su YouTube gatti neri»
            if e:
                return [{"f": "web", "e": _MOTORI.get(re.sub(r"\s+", " ", e.group("e")), "google"), "x": x[e.start("x"):].strip()}], False
            e = _CERCA_SU[lg].search(piega(x))
            if e:
                return [{"f": "web", "e": _MOTORI[re.sub(r"\s+", " ", e.group("e"))], "x": x[:e.start()].strip(" ,;")}], False
            return [{"f": "cerca", "x": x.strip(" \"«»")}], False
        return None
    m = re.match(r"^(?:apri|aprimi|open)\s+(?P<x>.+)$", nudo)
    if m and not fila and _ORD[lg].match(m.group("x")):                         # «apri il primo risultato»: anche da sola
        return _apri(r, f, lg, prima)
    if fila:
        m = re.match(r"^(?:invia(?:lo|la|re)?|manda(?:lo|la)?|spedisci(?:lo|la)?|send(?:\s+(?:it|that))?)$", nudo)
        if m:
            return [{"f": "invia"}], True
        ap = _apri(r, f, lg, prima)
        if ap is not None:
            return ap
        m = re.match(r"^(?:aggiungi(?:lo|la|li)\s+al\s+carrello|add\s+(?:it|them)\s+to\s+(?:the\s+)?cart)$", nudo)
        if m:
            return [{"f": "clicca", "x": "Aggiungi al carrello" if lg == "it" else "Add to cart"}], True
        m = re.match(r"^(?:rispondi(?:gli|le)?(?:\s+a\s+tutti)?|reply(?:\s+(?:to\s+)?all)?)$", nudo)
        if m:
            return [{"f": "clicca", "x": r}], True
        if base is not None:
            from .chains import DOUBLE_SAFE
            b = base(r)
            if b is not None and b.name in DOUBLE_SAFE and b.name not in ("APRI_APP", "WEB", "MAPPA"):
                return [{"f": "fai", "t": b.name, "a": b.arg}], False
    return None


# =================================================================================================== le pause
# Il riconoscimento vocale mette da solo una virgola o un punto dove chi parla si ferma a pensare: «scrivi nel campo di testo, ciao», «clicca su. Salva». Un segno e' uno
# stacco vero solo se quello che c'e' prima e' un comando finito: altrimenti si ricuce. Le parole di un testo dettato restano com'erano.
_PICCOLE = {"it": frozenset("su sul sullo sulla sui sugli sulle in nel nello nella nei negli nelle il lo la i gli le un uno una di del dello della dei degli delle ad al allo alla ai agli alle a da dal dallo "
                            "dalla dai dalle con per tra fra dentro sopra verso quel l' un' sull' nell' dell' all' dall' quell' quest'".split()),
            "en": frozenset("the a an on onto in into to for of with from at by my".split())}
_VERBO_SOLO = {"it": re.compile(r"^(?:(?P<clic>(?:(?:fai|fare|fammi)\s+)?(?:un\s+)?(?:doppio\s+)?(?:clic|click)|(?:(?:fai|fare|fammi)\s+)?(?:un\s+)?doppio|(?:(?:fai|fare|usa)\s+)?(?:il\s+)?tasto\s+destro|clicca(?:mi|re|ci)?|clicchi|premi(?:mi)?|premere|schiaccia(?:mi|re)?|pigia(?:mi|re)?|spingi|"
                                r"seleziona(?:mi|re)?|scegli(?:mi)?|tocca(?:mi|re)?|spunta(?:mi|re)?|fai|fammi)|(?P<apri>apri(?:mi|re)?|lancia|avvia|vai|torna|passa|entra|portami)|(?P<cerca>cerca(?:mi|re)?|trova(?:mi)?)|(?P<tras>trascina(?:mi|re)?)|"
                                r"(?P<comp>compila(?:mi|re)?|riempi(?:mi)?|completa))\b"),
               "en": re.compile(r"^(?:(?P<clic>(?:do\s+a\s+)?(?:double|right)[\s-]click|click(?:ing)?|press|hit|push|select|choose|tap|check|tick)|(?P<apri>open(?:\s+up)?|launch|go(?:\s+back)?|switch|take\s+me)|(?P<cerca>search|look(?:\s+up)?|find)|(?P<tras>drag)|"
                                r"(?P<comp>fill(?:\s+(?:in|out))?|complete))\b")}
_RIEMPI = {"it": {"clic": frozenset("pulsante bottone tasto icona iconcina link collegamento scheda linguetta voce opzione menu casella checkbox spunta campo barra riquadro scritta parola numero due tre volte doppio clic click destro comando cmd command "
                                    "commando shift maiusc opzione option alt controllo control ctrl piu combinazione".split()),
                  "apri": frozenset("cartella chat conversazione messaggio mail email nota file documento foto immagine video link articolo scheda menu voce playlist canale pagina gruppo progetto app applicazione programma sito".split()),
                  "cerca": frozenset("pagina testo documento internet web google youtube wikipedia amazon".split()), "tras": frozenset("file cartella foto immagine icona finestra elemento documento".split()),
                  "comp": frozenset("modulo form formulario questionario scheda campi campo casella dati iscrizione registrazione questo questa".split())},
           "en": {"clic": frozenset("button link tab icon menu option checkbox box field key number word twice command cmd shift option alt control ctrl plus".split()),
                  "apri": frozenset("folder chat conversation message email mail note file document photo picture video link article tab menu page app application program site website".split()),
                  "cerca": frozenset("page text document internet web google youtube wikipedia amazon".split()), "tras": frozenset("file folder photo picture icon window".split()),
                  "comp": frozenset("form fields field questionnaire details this".split())}}
_SENZA_NOME = {"it": frozenset("pulsante bottone tasto link collegamento voce opzione scritta parola linguetta comando cmd command shift maiusc alt ctrl control controllo piu numero".split()),
               "en": frozenset("button link option word key command cmd shift alt ctrl control plus number".split())}      # «premi il pulsante, Apri file»: da solo non vuol dire niente
_ALTRO_ORDINE = {"it": re.compile(r"^(?:(?:clicca|premi|scrivi|digita|inserisci|scorri|apri|cerca|vai|torna|seleziona|trascina|aspetta|chiudi|metti|fai|compila|(?P<nome>incolla|copia|salva|crea|mostra|annulla|cancella|aggiungi))(?:mi|ci|lo|la)?\s+\S|(?:doppio\s+clic|tasto\s+destro)\b)"),
                 "en": re.compile(r"^(?:(?:click|press|type|write|enter|scroll|open|search|go|select|drag|wait|close|put|fill|(?P<nome>paste|copy|save|create|show|undo|delete|add))\s+\S|(?:double|right)[\s-]click\b)")}      # (nome = puo' essere anche il nome di un pulsante: «premi, Salva con nome»)
_A_VUOTO = re.compile(r"^(?:double|right|fai|fare|fammi|usa|(?:fai\s+|fare\s+|fammi\s+)?(?:un\s+)?doppio|.*\bfreccia|do\s+a|.*\barrow)$")
_MENU_SOLO = {"it": re.compile(r"^(?:dal|nel|sul)\s+menu(?:\s+(?P<m>[a-z][a-z ]{1,24}))?$"), "en": re.compile(r"^(?:from|in|on)\s+the\s+(?P<m>[a-z][a-z ]{1,24}?)\s+menu$")}
_POSTO_SOLO = {"it": re.compile(rf"^(?:{_IN['it']}|come\s+)(?:{_GENERICO['it']}|{_CAMPO['it']}\b.*|{_NOTI['it']}|a)$"), "en": re.compile(rf"^(?:{_IN['en']}|as\s+(?:the\s+)?)(?:{_GENERICO['en']}|[^,.;:]*?\b{_CAMPO['en']}|{_NOTI['en']})$")}
_VERBO_DOPO = {"it": re.compile(r"^(?:mi\s+)?(?:scrivi(?:mi|ci)?|digita|inserisci|metti(?:ci)?|detta)\b"), "en": re.compile(r"^(?:type|write|enter|put|insert)\b")}
_CAMPO_A_META = {"it": re.compile(rf"(?:^|\s){_IN['it']}(?:campo|casella|barra|riquadro)(?:\s+(?:di|del|della|dell'|per|degli))?$"), "en": re.compile(r"(?!)")}
_NOME_CAMPO = {"it": re.compile(rf"^(?:(?:di|del|della|per|degli)\s+)?(?:testo|ricerca|indirizzi|{_NOTI['it']})\b"), "en": re.compile(r"(?!)")}
_CAMPO_NOTO_SOLO = {"it": re.compile(rf"^(?:(?:nel|nella|nello|come|il|la|al|alla)\s+|nell'\s*|l'\s*)?(?:(?:campo|casella)\s+)?{_NOTI['it']}$"), "en": re.compile(rf"^(?:(?:in|as|the|for)\s+)*{_NOTI['en']}(?:\s+(?:field|box))?$")}


_COMPILA_CON = {"it": re.compile(rf"^(?:compila(?:mi|re)?|riempi(?:mi)?|completa)\s.*\s(?:con|cosi|mettendo)\s+(?:(?:il|la)\s+|l')?{_NOTI['it']}$"), "en": re.compile(rf"^(?:fill|complete)\s.*\s(?:with|using)\s+(?:the\s+)?{_NOTI['en']}$")}


def _a_che_punto(s: str, lg: str) -> str | None:
    """Un pezzo che scrive, fin dove e' arrivato: "" = c'e' solo il verbo, "posto" = anche dove («scrivi nella chat»), "campo" = il posto e' a meta' («scrivi nel campo»), "testo" = il testo e' cominciato. None = non scrive."""
    m = _VERBO_SCRIVI[lg].match(s)
    if m is None and (mm := _METTI[lg].match(s)) is not None and _posto(s[mm.end():], lg) is not None:
        x = s[mm.end():]
    elif m is None:
        if _PRIMA[lg].match(s):
            return "testo"
        w = re.search(r"\s+(?:scrivi(?:mi|ci)?|digita|inserisci|metti(?:ci)?|detta|type|write|enter|put|insert)$", s)                   # «nel campo nome scrivi»
        return "" if w and _POSTO_SOLO[lg].match(s[:w.start()].rstrip(" ,")) else None
    else:
        x = s[m.start("x"):]
    x = x.strip(" ,.;:")
    if (g := _GARBO[lg].match(x + " ")) is not None:
        x = x[g.end():]
    if all(w in _PICCOLE[lg] for w in re.findall(r"[a-z0-9]+'?", x)):
        return ""
    x = x[_annuncio_e_posto(x, lg):]
    if _CAMPO_A_META[lg].fullmatch(x):
        return "campo"
    p = _posto(x, lg)
    if p is not None:
        x = x[p[1]:].strip(" ,.;:")
        return "posto" if not x or _ANNUNCIO_SOLO[lg].match(x) else "testo"
    return "posto" if _ANNUNCIO_SOLO[lg].match(x) else "testo"


def _ha_nome(s: str, lg: str) -> bool:
    """Questo pezzo scrive in un campo detto per nome («nel nome scrivi Luca», «scrivi nel campo nome Luca»)?"""
    m = _PRIMA[lg].match(s)
    if m:
        return bool(_campo(m.group("c"), lg))
    m = _VERBO_SCRIVI[lg].match(s)
    po = _posto(s[m.start("x"):], lg) if m else None
    return bool(po and po[0])


def _a_meta(s: str, d: str, lg: str) -> bool:
    """«…nel campo, nome» e «…nel, campo nome»: il posto in fondo al testo e' spezzato a meta'."""
    return bool(_CAMPO_A_META[lg].search(s) and len(d.split()) <= 4) or bool(re.search(r"\s(?:nel|nella|nello|in|in\s+quest[oa]|in\s+the|into\s+the)$", s) and re.match(rf"^(?:{_CAMPO[lg]}|chat|subject)\b|^(?:the\s+)?(?:[a-z]+\s+){{1,3}}{_CAMPO['en']}$", d) and len(d.split()) <= 5) \
        or bool(lg == "en" and re.search(r"\s(?:in|into)\s+the(?:\s+[a-z]+){1,2}$", s) and re.match(rf"^(?:[a-z]+\s+)?{_CAMPO['en']}$", d))


def _pausa(sx: str, dx: str, testo: bool, campi: bool, forte: bool, lg: str, base: Base | None) -> str | None:
    """Il segno tra sx e dx e' solo una pausa? None = no, e' uno stacco vero; altrimenti quello che va al suo posto (uno spazio, oppure i due punti quando comincia un testo)."""
    prossimo = _STACCO[lg].search(piega(dx))
    primo = dx[:prossimo.start()] if prossimo else dx
    s, d = piega(_pulisci(sx, lg)).strip(" .,;:!?"), piega(_pulisci(primo, lg)).strip(" .,;:!?")
    if not re.search(r"[a-z0-9]", s) or not re.search(r"[a-z0-9]", d):
        return None
    mo = _ALTRO_ORDINE[lg].match(d)
    ordine = mo is not None
    if _A_VUOTO.match(s):                                                                                 # «fai, doppio clic su…», «premi la freccia, su»
        return " "
    if s.endswith(" at") and re.match(r"^[\w-]+(?:\s+dot\s+\w+|\.\w+)+(?:\s|$)", d) or (s.endswith(" dot") and re.match(r"^(?:com|it|net|org|eu|co)\b", d)):
        return " "
    if re.search(r"\bchiocciola(?:\s+[\w-]+)?(?:\s+punto)?$|\bat\s+[\w-]+$", s) and re.match(r"^(?:punto\s+\w+|dot\s+\w+|(?:com|it|net|org|eu|info)\b)", d) or d.startswith("chiocciola"):
        return " "                                                                                        # «luca chiocciola example, punto com»
    punto = _a_che_punto(s, lg)
    if punto is not None:
        if punto == "":
            return " " if not (ordine and s.split()[-1] not in _PICCOLE[lg]) else None
        if punto == "campo":
            return " " if _NOME_CAMPO[lg].match(d) else ": "
        if punto == "posto":
            return None if ordine and _chiude(primo, lg, True, prossimo is None, base, []) else ": "
        return " " if _a_meta(s, d, lg) and not ordine else None                                           # «scrivi Luca nel campo, nome»
    v = _VERBO_SOLO[lg].match(s)
    solo = v is not None and v.end() == len(s)                                                            # «…e clicca, su Invia»
    if testo and (solo or not _chiude(sx, lg, forte, False, base, [])):                                   # dentro un testo: solo un comando spezzato («…e premi, invio»)
        if campi and _CAMPO_NOTO_SOLO[lg].match(s) and not ordine and not _CAMPO_NOTO_SOLO[lg].match(d):  # «…, cognome, Rossi»
            return ": "
        if _a_meta(s, d, lg) and not ordine:
            return " "
        return " " if _CHIUSO_V[lg].match(s) and _chiude(f"{sx.rstrip()} {primo}", lg, solo or forte, prossimo is None, base, []) else None
    if _POSTO_SOLO[lg].match(s) and _VERBO_DOPO[lg].match(d):                                             # «nel campo nome, scrivi Luca»
        return " "
    mn = _MENU_SOLO[lg].match(s)
    if mn and (not mn.group("m") or re.match(r"^(?:scegli|seleziona|clicca|premi|apri|prendi|vai|choose|select|click|pick|press|open|hit)\b", d)):
        return " "
    if _COMPILA_CON[lg].match(s):                                                                         # «compila il modulo con nome, Luca»
        return ": "
    if not ordine and _scorri(f"{s} {d}", lg) is not None:                                                  # «scorri, giù»: non e' «giù» il volume
        return " "
    parole = re.findall(r"[a-z0-9]+'?", s)
    ultima = parole[-1]
    intero = _pezzo(sx, lg, base, [], True)
    finito = bool(intero and intero[0] and intero[0][0]["f"] in ("scorri", "tasti", "voce", "nuovo"))      # «scorri su», «freccia su»: «su» qui e' una direzione
    if v and not finito and all(w in _PICCOLE[lg] or w in _RIEMPI[lg][v.lastgroup] for w in re.findall(r"[a-z0-9]+'?", s[v.end():])):
        if ultima in _PICCOLE[lg] or (ultima in _SENZA_NOME[lg] and len(parole) > 1):
            return " "
        if intero and intero[0] and intero[0][0]["f"] in ("apri", "sito"):                                # «apri Mail, rispondi a tutti»: Mail qui e' l'app
            return None
        if ordine and not (mo.group("nome") and v.lastgroup == "clic"):
            return None
        return None if not solo and v.lastgroup != "clic" and len(d.split()) > 1 and _pezzo(primo, lg, base, [], True) is not None else " "
    if ultima in _PICCOLE[lg] and not finito:
        return None if ordine else " "
    if ordine or (_ANCORA_SU[lg].match(d) and v):                                                        # «clicca su Salva, su Annulla»: un altro clic
        return None
    if _pezzo(primo, lg, base, [], True) is None and (u := _pezzo(f"{sx.rstrip()} {primo}", lg, base, [], True)) is not None and u[0]:
        f = u[0][0]["f"]                                                                                 # insieme fanno un comando solo, e il secondo pezzo da solo non e' niente
        if f in ("apri", "sito", "cartella", "apri_el"):
            return " " if intero is None or (f == "apri_el" and u[0][0].get("o") and intero[0][0].get("o")) else None      # «apri il primo, risultato»
        if f in ("cerca", "web", "trova"):
            return " " if re.match(r"^(?:su|in|sul|nel|nella|on|in)\b", d) else None
        return " "
    return None


def _ricuci(r: str, lg: str, base: Base | None) -> str:
    """La frase senza le pause: «clicca su, Salva» -> «clicca su Salva»; «scrivi nella chat. Ciao» -> «scrivi nella chat: Ciao»."""
    a = da = 0
    testo = campi = clic = forte = False
    for _ in range(60):
        m = _STACCO[lg].search(piega(r), da)
        if m is None:
            break
        if r[:m.start()].count('"') % 2:
            da = m.end()
            continue
        sx = r[a:m.start()]
        if clic and _ANCORA_SU[lg].match(piega(sx) + " "):                       # «clicca su File e poi su Salva, con nome»
            sx = ("clicca " if lg == "it" else "click ") + sx
        al_posto = _pausa(sx, r[m.end():], testo, campi, forte, lg, base) if m.group("q") else None
        if al_posto is not None:
            r = r[:m.start()] + al_posto + r[m.end():]
            da = m.start() + len(al_posto)
            continue
        s = piega(_pulisci(sx, lg)).strip(" .,;:!?")
        testo = _a_che_punto(s, lg) is not None or bool(_COMPILA[lg].match(s)) or (testo and not _CHIUSO_V[lg].match(s))
        campi = campi or (testo and (_col_campo(sx, lg) or bool(_COMPILA[lg].match(s)) or _ha_nome(s, lg)))
        v = _VERBO_SOLO[lg].match(s)
        clic = not testo and v is not None and v.lastgroup == "clic"
        forte = bool(m.group("c") and _FORTE.search(m.group("c"))) or bool(re.match(r"[.;]", m.group("p") or m.group("q") or ""))
        a = da = m.end()
    return r


# =================================================================================================== la frase intera
_CHIUSO_V = {"it": re.compile(r"^(?:premi|premere|batti|dai\s+(?:un\s+)?invio|schiaccia|pigia|clicca|fai\s+(?:doppio\s+)?(?:clic|click)|doppio\s+clic|tasto\s+destro|tocca\s+(?:su|sul|sulla|il|la)|apri|chiudi|salva|copia|incolla|taglia|cancella|"
                              r"seleziona|vai|torna|scorri|nuova\s+(?:scheda|finestra|nota|riga)|nuovo\s+documento|a\s+capo|invio|tab|esc|comando|cmd|command|invia|mandalo|mandala|nel\s+campo|nella\s+casella|nella\s+barra|aspetta|attendi|cerca|"
                              r"scrivi|digita|inserisci|annulla|fermati|ricarica|trascina|crea|aggiungi(?:lo|la)|rispondi|metti|lancia|avvia|passa|punto|virgola|due\s+punti)\b"),
             "en": re.compile(r"^(?:press|hit|push|click|double[\s-]click|right[\s-]click|tap\s+(?:on|the)|open|close|save|copy|paste|cut|delete|select|go|scroll|new\s+(?:tab|window|note|line|document)|enter$|return$|tab$|esc|cmd|command|send|in\s+the|"
                              r"wait|search|look\s+(?:up|for)|type|write|undo|stop|reload|refresh|drag|create|add\s+it|reply|launch|switch|(?:a\s+)?period|(?:a\s+)?comma|(?:a\s+)?question\s+mark)\b")}


_ANCORA_SU = {"it": re.compile(r"^(?:su|sul|sullo|sulla|sui|sulle)\s+|^sull'"), "en": re.compile(r"^on\s+(?!and\b|top\b)")}


def _chiude(p: str, lg: str, forte: bool, ultimo: bool, base: Base | None, prima: list[dict]) -> bool:
    """Dentro un testo dettato: questo pezzo e' di sicuro un altro comando? Severo: nel dubbio fa parte del testo."""
    r = _pulisci(p, lg)
    f = piega(r).strip(" .,;!?")
    if not _CHIUSO_V[lg].match(f):
        return False
    if _SEGNO_SOLO[lg].get(_n(f)):
        return forte
    got = _pezzo(r, lg, base, prima, True)
    if not got or not got[0]:
        return bool(got) and forte
    mosse, certo = got
    m = mosse[0]
    parole = len(f.split())
    if m["f"] in ("tasti", "capo", "svuota", "voce", "incolla", "trascina", "numeri", "scorri", "togli"):
        if re.match(r"^(?:salva|copia|incolla|taglia|cancella|annulla|ricarica|save|copy|paste|cut|delete|undo|reload|refresh)$", f):
            return forte or ultimo                                           # «…e salva» in fondo; in mezzo a una frase no
        if re.match(r"^(?:tab|invio|esc|enter|return)$", f):
            return forte or ultimo
        return True
    if m["f"] == "clicca":
        if m.get("forse"):
            return forte or bool(re.match(r"^(?:seleziona|tocca|select|tap)\s+(?:su|sul|sulla|il|la|on|the)\b", f))
        if re.match(r"^(?:clicca|fai|doppio|tasto|click|double|right)", f):
            return True
        return bool(re.match(r"^\w+\s+(?:su\b|sul|il\s+(?:pulsante|bottone|tasto)|on\b|the\b)", f)) or parole <= 4
    if m["f"] in ("apri", "sito"):
        return (not m.get("boh") and bool(_noto(m["x"]))) or (forte and parole <= 5)
    if m["f"] in ("apri_el", "cartella", "nuovo", "cerca", "web", "trova", "fai", "invia"):
        return forte or (m["f"] == "invia" and ultimo) or (m["f"] == "nuovo")
    if m["f"] in ("scrivi", "componi"):
        return bool(_PRIMA[lg].match(f)) or forte or bool(m.get("c"))
    return forte


# «puoi scrivere ciao?»: il punto di domanda e' della richiesta; in «puoi scrivere come stai?» e' del testo
_CHIESTO = {"it": re.compile(r"^(?:(?:aria|ehi|hey|ok|per\s+favore|scusa)\b[\s,.!]*)*(?:mi\s+)?(?:puoi|potresti|riesci\s+a|sai|riusciresti\s+a)\b"), "en": re.compile(r"^(?:(?:aria|hey|ok|please)\b[\s,.!]*)*(?:can|could|would|will)\s+you\b")}
_DOMANDA = {"it": re.compile(r"\b(?:scriver\w*|scrivi|digitar\w*)\b.*\b(?:come|dove|quando|chi|cosa|perche|quanto|quant[iae]|quale|quali|hai|sei|vuoi|avete|siete|volete|ci\s+(?:sei|vediamo|sentiamo)|puoi|potete|va\s+bene|tutto\s+bene|che\s+(?:fai|ore|ne))\b"),
            "en": re.compile(r"\b(?:type|write|enter)\b.*\b(?:how|where|when|who|what|why|which|are\s+you|do\s+you|did\s+you|can\s+you|is\s+it|shall)\b")}


def dettato(text: str) -> bool:
    """Parole da scrivere, senza dubbi («scrivi sullo schermo ciao», «scrivi questa frase: …»): non e' una domanda su quello che si vede sullo schermo."""
    lg = "en" if i18n.is_en() else "it"
    if not text or len(text) > 1200:
        return False
    r = _ricuci(_pulisci(_rimedia(re.sub(r"\s+", " ", text).strip(), lg), lg), lg, None)
    f = piega(r)
    m = _VERBO_SCRIVI[lg].match(f)
    if m is None:
        return bool(_PRIMA[lg].match(f))
    fx = f[m.start("x"):]
    fx = fx[_annuncio_e_posto(fx, lg):]
    po = _posto(fx, lg)
    resto = fx[po[1]:] if po else fx
    if _RICHIESTA[lg].match(resto) and not _ANNUNCIO[lg].match(resto):           # «scrivi quello che vedi sullo schermo»
        return False
    return bool(po or _ANNUNCIO[lg].match(resto) or _ANNUNCIO_SOLO[lg].match(resto.strip(" .,;:!?")) or _DOPO_GEN[lg].search(fx.rstrip(" .!?")))


# un comando per le mani di sicuro, ma detto in un modo che non capisce: meglio dirlo che lasciar rispondere il chatbot («Ok, fatto!», e non e' vero)
_QUASI = {"it": re.compile(r"^(?:(?P<s>scriv(?:i|imi|ici|ilo|ere)|digit(?:a|ami|are)|inserisci|detta(?:mi)?)\b(?=.*\b(?:(?:nel|nella|in\s+quest[oa]|dentro\s+(?:il|la)|sul)\s+(?:campo|casella|riquadro|barra)|dove\s+c'e\s+il\s+cursore)\b)|(?P<c>clicca(?:mi|ci|lo|la|re)?|fai\s+(?:un\s+)?(?:doppio\s+)?(?:clic|click)|doppio\s+(?:clic|click))\b)"),
          "en": re.compile(r"^(?:(?P<s>type|write|enter|dictate)\b(?=.*\b(?:in|into|inside)\s+(?:the|this|that)\s+(?:[a-z]+\s+){0,2}(?:field|box|bar)\b)|(?P<c>(?:double[\s-]?|right[\s-]?)?click)\b(?!\s*bait))")}


def quasi(text: str) -> ToolCall | None:
    """«scrivi … nel campo …» e «clicca …» che parse() non ha capito. Da chiamare solo quando nessun altro comando ha preso la frase."""
    lg = "en" if i18n.is_en() else "it"
    if not text or len(text) > 1200:
        return None
    m = _QUASI[lg].match(piega(_pulisci(re.sub(r"\s+", " ", text).strip(), lg)))
    return call([{"f": "?", "x": "", "q": "scrivi" if m.group("s") else "clicca"}]) if m else None


def _fila(text: str, lg: str, base: Base | None) -> tuple[list[dict], bool, int] | None:
    """Tutta la frase in mosse: (mosse, sicuro, pezzi)."""
    r = _rimedia(re.sub(r"\s+", " ", text).strip(), lg)
    if r.endswith("?") and _CHIESTO[lg].match(piega(r)) and not _DOMANDA[lg].search(piega(r)):
        r = r.rstrip("? ")
    r = _ricuci(_pulisci(r, lg).rstrip(" ;,"), lg, base)
    if not r:
        return None
    f = piega(r)
    c = _coda(f, lg)
    if c and not re.search(r"\b(?:scriv|digit|inseris|dett|typ|writ|enter|put)", f):      # «…per favore» in fondo non e' un altro comando
        r = r[:c.start()].rstrip(" ,")
        f = piega(r)
    pezzi: list[tuple[bool, str, int, int]] = []                                # (stacco forte, segno prima dello stacco, inizio, fine)
    a, forte = 0, False
    for m in _STACCO[lg].finditer(f):
        if f[:m.start()].count('"') % 2:                                        # dentro le virgolette non si taglia
            continue
        segno = m.group("p") or m.group("q") or ""
        pezzi.append((forte, "", a, m.start() + len(re.match(r"[?!]*", segno).group(0))))
        a, forte = m.end(), bool(m.group("c") and _FORTE.search(m.group("c"))) or (bool(re.search(r"[.!?;]", segno)) and len(segno) > 0 and bool(re.match(r"[.;]", segno)))
    pezzi.append((forte, "", a, len(r)))
    mosse: list[dict] = []
    tutte_certe, conta = True, 0
    i = 0
    while i < len(pezzi):
        if len(mosse) >= MAX_MOSSE:
            return None
        ini = pezzi[i][2]
        primo = r[ini:pezzi[i][3]]
        if mosse and mosse[-1]["f"] in ("clicca", "apri_el") and _ANCORA_SU[lg].match(piega(primo)):
            got = _pezzo(("clicca " if lg == "it" else "click ") + primo, lg, base, mosse, True)
            if got is not None:
                mosse += got[0]
                conta, i = conta + 1, i + 1
                continue
        fp = piega(_pulisci(primo, lg))
        cm = _COMPILA[lg].match(fp)
        if cm:                                                                  # «compila il modulo con nome Luca e cognome Rossi»
            pezzi[i] = (pezzi[i][0], "", pezzi[i][3] - (len(primo) - len(primo.rstrip())) - len(cm.group("x")), pezzi[i][3])
        if cm or (mosse and mosse[-1]["f"] == "scrivi" and (mosse[-1].get("c") or "@")[:1] != "@"):
            if mosse and mosse[-1].get("c") == "nome" and _n(fp) in ("cognome", "il cognome", "last name", "surname"):             # «…nel campo nome e cognome»
                mosse[-1]["c"], i = ("nome e cognome" if lg == "it" else "full name"), i + 1
                continue
            altri = _altri_campi(r, pezzi, i, lg)
            if altri is not None:
                if mosse and mosse[-1].get("tt"):
                    mosse[-1].pop("tt")
                mosse += altri[0]
                conta, i = conta + 1, altri[1]
                continue
            if cm:
                return None
        if mosse and mosse[-1]["f"] in ("apri", "sito") and _noto(primo.strip(" .,;!\"")) and not _CHIUSO_V[lg].match(fp):                # «apri Safari e poi Spotify»
            got = _apri(("apri " if lg == "it" else "open ") + primo, ("apri " if lg == "it" else "open ") + piega(primo), lg, mosse)
            if got is not None:
                mosse.append({**got[0][0], "mia": 1})
                tutte_certe, conta, i = False, conta + 1, i + 1
                continue
        s = _SEGNO_SOLO[lg].get(_n(fp))
        if s and mosse and mosse[-1]["f"] == "scrivi":                          # «…e poi punto»: il segno va in coda al testo
            mosse[-1]["x"] = mosse[-1]["x"].rstrip(" .,") + s
            i += 1
            continue
        j = i + 1
        vs, pr = _VERBO_SCRIVI[lg].match(fp), _PRIMA[lg].match(fp)
        if vs or pr:                                                            # un testo: va avanti finche' non comincia un altro comando
            po = _posto(fp[vs.start("x"):][_annuncio_e_posto(fp[vs.start("x"):], lg):], lg) if vs else None
            dove = _campo(pr.group("c"), lg) if pr else po[0] if po else None   # il campo detto prima del testo («» = dove sta il cursore)
            while j < len(pezzi) and not _col_campo(r[ini:pezzi[j - 1][3]], lg) and not _chiude(r[pezzi[j][2]:pezzi[j][3]], lg, pezzi[j][0], j == len(pezzi) - 1, base, mosse):
                if dove is not None:                                            # «nel nome scrivi Luca e nel cognome Rossi»: il testo finisce dove comincia un altro campo
                    p = _PRIMA_NOTI[lg].match(piega(r[pezzi[j][2]:pezzi[j][3]]))
                    if p and (p.group("k") or (dove and _FORTI[lg].match(p.group("c"))) or re.match(r"^(?:nel|come|in|as)", piega(r[pezzi[j][2]:]))):
                        break
                j += 1
            got = _pezzo(r[ini:pezzi[j - 1][3]], lg, base, mosse, len(pezzi) > 1 and (i > 0 or j < len(pezzi)))
            if got is None and j > i + 1:                                       # «scrivi, …» oppure il primo pezzo da solo vuol dire altro
                return None
        else:
            got = _pezzo(primo, lg, base, mosse, len(pezzi) > 1)
            k = i + 1
            while got is not None and got[0] and got[0][0]["f"] in ("clicca", "apri_el", "cerca", "web", "trova") and k < len(pezzi) and _pezzo(r[pezzi[k][2]:pezzi[k][3]], lg, base, mosse, True) is None \
                    and not _ANCORA_SU[lg].match(piega(r[pezzi[k][2]:pezzi[k][3]])) and not _VERBO_SCRIVI[lg].match(piega(_pulisci(r[pezzi[k][2]:pezzi[k][3]], lg))) and not _CHIUSO_V[lg].match(piega(_pulisci(r[pezzi[k][2]:pezzi[k][3]], lg))):      # «clicca su Termini e condizioni»: il nome continua dopo la «e»
                k += 1
                g2 = _pezzo(r[ini:pezzi[k - 1][3]], lg, base, mosse, True)
                if g2 is None:
                    k -= 1
                    break
                got, j = g2, k
        conta += got is None or bool(got[0])
        if got is None:
            mosse.append({"f": "?", "x": r[ini:pezzi[j - 1][3]].strip(" ,.;")})
            tutte_certe = False
        else:
            mosse += got[0]
            tutte_certe = tutte_certe and got[1]
        i = j
    if conta == 1 and len(pezzi) > 1:                                           # alla fine era un comando solo («cerca pane, burro e latte»): vale se vale anche da solo
        got = _pezzo(r, lg, base, [], False)
        return (got[0], got[1], 1) if got and got[0] else None
    return (mosse, tutte_certe, conta) if mosse else None


_MANI = {"clicca", "scrivi", "componi", "incolla", "capo", "svuota", "togli", "tasti", "voce", "scorri", "cerca", "trova", "trascina", "numeri", "nuovo", "invia", "apri_el"}


def _unisci(mosse: list[dict], lg: str) -> list[dict]:
    """Le coppie che insieme vogliono dire una cosa sola: «apri Safari, vai su YouTube, cerca gatti» = la ricerca di YouTube in Safari."""
    out: list[dict] = []
    for m in mosse:
        p = out[-1] if out else None
        if p and m["f"] == "sito" and p["f"] == "apri" and _n(p["x"]) in _BROWSER:
            out[-1] = {**m, "a": p["x"]}
        elif p and m["f"] == "cerca" and p["f"] == "sito" and _n(p["x"]) in _MOTORI:
            out[-1] = {"f": "web", "e": _MOTORI[_n(p["x"])], "x": m["x"], **({"a": p["a"]} if p.get("a") else {})}
        elif p and m["f"] in ("cerca", "web") and p["f"] == "apri" and _n(p["x"]) in _BROWSER:
            out[-1] = {"f": "web", "e": m.get("e", "google"), "x": m["x"], "a": p["x"]}
        elif p and m["f"] == "web" and p["f"] == "sito" and p.get("a"):
            out[-1] = {**m, "a": p["a"]}
        elif p and p["f"] == "web" and m["f"] == "tasti" and m["x"] == "return":
            continue                                                            # «cerca gatti e premi invio»: la ricerca e' gia' partita
        elif p and p["f"] == "scrivi" and m["f"] == "scrivi" and p.get("c") == "@url" and False:
            out.append(m)
        else:
            out.append(m)
    del lg
    return out


def parse(text: str, base: Base | None = None, lg: str | None = None) -> tuple[list[dict], bool] | None:
    """(mosse, sicuro) se la frase e' roba per le mani, altrimenti None. `base` = il riconoscimento di sempre (senza le mani), per i pezzi come «metti la musica»."""
    lg = lg or ("en" if i18n.is_en() else "it")
    if not text or len(text) > 1200:
        return None
    got = _fila(text, lg, base)
    if got is None:
        return None
    mosse, certe, pezzi = got
    capite = [m for m in mosse if m["f"] != "?"]
    ignote = len(mosse) - len(capite)
    if not capite:
        return None
    fuse = _unisci(mosse, lg)
    mie = [m for m in fuse if m["f"] in _MANI or m.get("mia")]
    if pezzi == 1:
        return (fuse, certe) if mie and not ignote else None
    if mosse[0]["f"] == "cerca" and not any(m["f"] in ("clicca", "apri_el", "trascina", "scorri") or m.get("x") == "return" for m in mosse[1:]):
        return None                                                             # «cerca i ristoranti di Roma e salvali»: una ricerca sua, non nell'app davanti
    if not mie:
        # solo app e siti: due cose le fa gia' la divisione dei comandi doppi; qui restano le ricerche «dentro» un sito o un browser
        return (fuse, False) if not ignote and any(m["f"] == "web" for m in fuse) and (len(fuse) < len(mosse) or pezzi >= 3) else None
    if ignote:
        prima = mosse[0]["f"]
        forti = sum(1 for m in mie if not m.get("forse"))
        if ignote > 1 or prima == "?" or not (forti >= 1 and (prima in _MANI or prima in ("apri", "sito")) and len(capite) >= 2):
            return None
    return fuse, not ignote


def a_meta(text: str) -> bool:
    """«scrivi nel campo di testo», «clicca su»: manca ancora il pezzo che conta. Chi parla ha fatto una pausa: conviene aspettare il resto prima di chiederglielo."""
    if not text or len(text) > 160 or text.rstrip().endswith("?"):
        return False
    got = parse(text)
    m = got[0][-1] if got else {}
    return m.get("f") in ("scrivi", "clicca") and not m.get("x") and not any(m.get(k) for k in ("mio", "cx", "o", "k", "d"))


def risposta(detto: str, mossa: dict) -> list[dict] | None:
    """La risposta a «Cosa scrivo?» e a «Su cosa clicco?», come mosse. Il testo vale com'e' stato detto («no, non posso venire» e' un testo, non un no), anche con un comando in fondo
    («… e premi invio») e anche se ripete «scrivi…»."""
    lg = "en" if i18n.is_en() else "it"
    detto = detto.strip()
    if mossa.get("f") == "clicca":
        got = parse(detto, None, lg)
        if got is None or got[0][0]["f"] not in _MANI or not _VERBO_SOLO[lg].match(piega(_pulisci(detto, lg))):
            got = parse(("clicca su " if lg == "it" else "click on ") + re.sub(r"(?i)^(?:(?:su|sul|sullo|sulla|sui|sulle|on)\s+|sull')", "", detto), None, lg)
        if got is None or (got[0][0]["f"] == "clicca" and not got[0][0].get("x") and not got[0][0].get("o")):
            return None
        return [{**{k: v for k, v in mossa.items() if k in ("n", "b")}, **got[0][0]}, *got[0][1:]]
    campo = mossa.get("c", "")
    prove = [detto] if _VERBO_SCRIVI[lg].match(piega(_pulisci(detto, lg))) else []
    for t in [*prove, ("scrivi qui " if lg == "it" else "type here ") + detto]:
        got = parse(t, None, lg)
        if got is not None and got[0][0]["f"] in ("scrivi", "componi") and got[0][0].get("x") and not got[0][0].get("cx"):
            return [{**got[0][0], "c": got[0][0].get("c") or campo}, *got[0][1:]]
    return [{"f": "scrivi", "x": detto, "c": campo}] if detto else None


def cambia_idea(c: ToolCall | None) -> bool:
    """A «Cosa scrivo?» ha risposto con un altro comando per le mani («clicca su Annulla», «premi invio», «mostra i numeri»): non e' il testo."""
    if c is None or c.name != "MANI" or debole(c.arg):
        return False
    m = (mosse_di(c.arg) or [{}])[0]
    return m.get("f") in ("clicca", "tasti", "numeri") and not m.get("forse")


# tra i comandi di sempre, quelli che cedono il passo alle mani quando la frase potrebbe essere dell'uno o dell'altro
_CEDE = {"NON_SO", "CERCA", "WIKI"}


def call(mosse: list[dict], debole: bool = False) -> ToolCall:
    return ToolCall("MANI", json.dumps({"m": mosse, **({"d": 1} if debole else {})}, ensure_ascii=False, separators=(",", ":")))


def mosse_di(arg: str) -> list[dict]:
    try:
        d = json.loads(arg or "{}")
        return [m for m in d.get("m", []) if isinstance(m, dict) and isinstance(m.get("f"), str)][:MAX_MOSSE + 6]
    except (ValueError, AttributeError):
        return []


def debole(arg: str) -> bool:
    """La frase poteva anche non essere un comando («scrivi ciao», «scegli rosso», «copia»): se non c'e' niente da fare, ne parla il chatbot."""
    try:
        return bool(json.loads(arg or "{}").get("d"))
    except (ValueError, AttributeError):
        return False


def detect(text: str, base: Base) -> ToolCall | None:
    got = parse(text, base)
    if got is None:
        return None
    mosse, sicuro = got
    if not sicuro:
        b = base(text)
        posto = len(mosse) == 1 and mosse[0]["f"] == "apri_el" and mosse[0].get("o")                    # «apri il primo risultato»: non e' il nome di un'app
        if b is not None and b.name == "WEB" and len(mosse) == 1 and mosse[0]["f"] == "web":                 # «cerca X su YouTube, poi premi invio»: «premi invio» non fa parte di quello che si cerca
            dove, _, q = b.arg.partition("|")
            if len(mosse[0]["x"]) < len(q) and piega(q).startswith(piega(mosse[0]["x"])):
                return ToolCall("WEB", f"{dove}|{mosse[0]['x']}")
        if b is not None and b.name == "MUSICA" and len(mosse) == 1 and mosse[0] == {"f": "voce", "x": "indietro"}:            # «torna indietro»: nel browser e' la pagina, altrimenti la canzone di prima
            return call([{**mosse[0], "se": [b.name, b.arg]}], True)
        if b is not None and b.name not in _CEDE and not (posto and b.name == "APRI_APP"):
            return None
    una = [m for m in mosse if m["f"] != "capo"]
    return call(mosse, not sicuro and len(una) <= 1 and not any(m["f"] in ("clicca", "apri_el") and (m.get("k") or m.get("d") or m.get("o")) and not m.get("forse") for m in una))


# =================================================================================================== subito dopo: «ancora», «più giù», «invio», «annulla»
_SEGUE = {
    "it": [(r"(?:ancora un po|un altro po|continua|vai avanti cosi)", "@avanti"), (r"(?:(?:fallo|falla|ancora|di nuovo|rifallo|riprova|un altra volta|ancora una volta)\s?)+", "@ancora"),
           (r"(?:un po )?(?:piu |ancora |ancora piu )?(?:giu|in basso|sotto)(?: ancora| un po)?", "giu"), (r"(?:torna |un po )?(?:piu |ancora |ancora piu )?(?:su|in alto|sopra)(?: ancora| un po)?", "su"),
           (r"(?:no )?(?:annulla|torna come prima|non cosi|disfa)(?: tutto)?", {"f": "tasti", "x": "cmd+z", "n": 1}), (r"rifai|ripristina", {"f": "tasti", "x": "cmd+shift+z", "n": 1}), (r"(?:aspetta |no )?(?:torna )?indietro", {"f": "voce", "x": "indietro"}), (r"(?:vai )?avanti", {"f": "voce", "x": "avanti"}),
           (r"(?:chiudila|chiudilo|chiudi)", {"f": "tasti", "x": "cmd+w", "n": 1}), (r"(?:invia|invialo|inviala|manda|mandalo|mandala|spedisci|spediscilo)", {"f": "invia"}), (r"(?:cancella|cancellalo|cancellala|toglilo)", {"f": "togli", "x": "delete", "n": 1}),
           (r"(?:e )?(?:incolla|incollalo|incollala)", {"f": "incolla", "c": ""}), (r"spazio", {"f": "tasti", "x": "space", "n": 1})],
    "en": [(r"(?:a (?:bit|little) more|keep going|continue)", "@avanti"), (r"(?:(?:again|do it again|once more|one more time|try again)\s?)+", "@ancora"), (r"(?:a (?:bit|little) )?(?:further |more )?(?:lower|down)(?: more| a bit)?", "giu"), (r"(?:a (?:bit|little) )?(?:further |more )?(?:higher|up|higher up)(?: more| a bit)?", "su"),
           (r"(?:no )?(?:undo|undo it|undo that|not like that)", {"f": "tasti", "x": "cmd+z", "n": 1}), (r"redo", {"f": "tasti", "x": "cmd+shift+z", "n": 1}), (r"(?:wait |no )?(?:go )?back", {"f": "voce", "x": "indietro"}), (r"(?:go )?forward", {"f": "voce", "x": "avanti"}), (r"close it", {"f": "tasti", "x": "cmd+w", "n": 1}),
           (r"(?:send|send it|send that)", {"f": "invia"}), (r"(?:delete|delete it|erase it)", {"f": "togli", "x": "delete", "n": 1}), (r"(?:and )?paste(?: it)?", {"f": "incolla", "c": ""}), (r"space", {"f": "tasti", "x": "space", "n": 1})]}
_SEG = {k: [(re.compile(rf"^(?:{rx})$"), v) for rx, v in vs] for k, vs in _SEGUE.items()}


def followup(text: str, ultime: list[dict], base: Base | None = None) -> ToolCall | None:
    """La frase detta subito dopo un turno «di mani»: qui anche due parole bastano («ancora», «più giù», «invio», «annulla»)."""
    lg = "en" if i18n.is_en() else "it"
    r = _pulisci(text, lg)
    t = _n(r)
    t = re.sub(r"\s+(?:per favore|grazie|please|thanks)$", "", t)
    if not t or len(t) > 900:
        return None
    for rx, v in _SEG[lg]:
        if not rx.match(t):
            continue
        if isinstance(v, str) and v[:1] == "@":
            coda = [m for m in ultime if m["f"] != "?"][-1:]
            return call(coda) if coda and coda[0]["f"] in (("scorri",) if v == "@avanti" else ("scorri", "tasti", "clicca", "voce", "togli", "capo", "incolla")) else None
        if isinstance(v, str):
            return call([{"f": "scorri", "x": v, "n": 7}])
        return call([v])
    got = parse(r, base)
    if got is None:
        return None
    if not got[1] and base is not None and (b := base(r)) is not None and b.name not in _CEDE:
        return None
    return call(got[0])


# =================================================================================================== a parole, e per il registro
def anon(arg: str) -> str:
    """Le mosse senza i testi: nel registro si scrive cosa ha fatto, non cosa le hai dettato."""
    out = []
    for m in mosse_di(arg):
        x = str(m.get("x", ""))
        out.append(m["f"] + (f"({x})" if m["f"] in ("tasti", "voce", "scorri", "numeri", "togli") else f"(…{len(x)})" if x else "") + (f" in {'…' if m.get('c') and m['c'][:1] != '@' else m['c']}" if m.get("c") else ""))
    return " + ".join(out) or "-"


def dillo(m: dict) -> str:
    """Una mossa detta in due parole, con le parole dell'utente: per la barra in basso e per dire dove si e' fermata."""
    x, f = " ".join(str(m.get("x", "")).split()), m["f"]
    x = x if len(x) <= 40 else x[:40].rstrip() + "…"
    it = {"apri": f"Apro {x}", "sito": f"Apro {x}", "web": f"Cerco «{x}»", "cartella": "Apro la cartella", "clicca": f"Clicco «{x}»" if x and x[:1] not in "@#" else "Clicco", "apri_el": f"Apro «{x}»", "scrivi": "Scrivo", "componi": "Preparo il testo",
          "incolla": "Incollo", "capo": "Vado a capo", "svuota": "Svuoto il campo", "togli": "Cancello", "tasti": "Premo i tasti", "voce": "Uso il menu", "scorri": "Scorro", "cerca": f"Cerco «{x}»", "trova": f"Cerco «{x}»", "nuovo": "Apro un foglio nuovo",
          "trascina": f"Trascino «{x}»", "numeri": "Metto i numeri", "aspetta": "Aspetto", "invia": "Invio", "fai": "Faccio il resto"}.get(f, "Faccio")
    en = {"apri": f"Opening {x}", "sito": f"Opening {x}", "web": f"Searching \"{x}\"", "cartella": "Opening the folder", "clicca": f"Clicking \"{x}\"" if x and x[:1] not in "@#" else "Clicking", "apri_el": f"Opening \"{x}\"", "scrivi": "Typing", "componi": "Writing the text",
          "incolla": "Pasting", "capo": "New line", "svuota": "Clearing the field", "togli": "Deleting", "tasti": "Pressing keys", "voce": "Using the menu", "scorri": "Scrolling", "cerca": f"Searching \"{x}\"", "trova": f"Searching \"{x}\"", "nuovo": "Opening a blank page",
          "trascina": f"Dragging \"{x}\"", "numeri": "Adding the numbers", "aspetta": "Waiting", "invia": "Sending", "fai": "Doing the rest"}.get(f, "Working")
    return i18n.pick(it, en)
