"""Le frasi delle funzioni Mac del blocco 4 (italiano e inglese).

Tre ingressi, tutti con schemi ancorati (inizio e fine frase) e, nel dubbio, None:
  - `early_it/early_en` (da intent_plus, PRIMA delle regole di sempre): solo frasi specifiche che non possono essere chiacchiera — domande sulle
    Impostazioni, la posta, gli appunti, «sposta la palestra alle 9», «togli il promemoria di domani», «fammelo vedere»,
    l'etichetta con la fotocamera, i sensori di casa, le scene, «chiudi Keynote»;
  - `find_file_it/find_file_en` (dopo i file della cartella di Aria, prima di «apri <app>»): «apri il PDF della lezione di ieri» (Spotlight);
  - `from_no_so` (dalle frasi che le regole di prima riconoscevano come «non lo so fare»: telefonare, scrivere, posta, casa, stampare, Impostazioni,
    chiudere le app): si decide sulle PAROLE; quello che non e' chiaro (WhatsApp, «digli che…» senza nome, porte e serrature, riavviare il Mac,
    «forza l'uscita») resta «non lo so fare», con un testo che spiega come dirlo.
`t` e' il testo normalizzato (minuscolo, senza accenti e punteggiatura); `raw` quello detto (con maiuscole, due punti e cifre).
"""
from __future__ import annotations

import re

from .textutil import ToolCall, normalize

# --------------------------------------------------------------------------------------- comuni
_ART = r"(?:il|lo|la|l|i|gli|le|un|una|uno)"


def _span(raw: str, words: str) -> str:
    """Il pezzo di `raw` (com'e' stato detto) che corrisponde alle parole normalizzate `words`: «Luca», «Pages», «la ricetta»."""
    target = words.split()
    if not target:
        return ""
    toks = list(re.finditer(r"[^\s]+", raw))
    norm = [normalize(m.group(0)) for m in toks]
    flat: list[tuple[int, str]] = []                                        # (indice del pezzo di raw, parola normalizzata)
    for i, n in enumerate(norm):
        for w in n.split():
            flat.append((i, w))
    for k in range(len(flat) - len(target) + 1):
        if [w for _, w in flat[k:k + len(target)]] == target:
            a, b = flat[k][0], flat[k + len(target) - 1][0]
            return raw[toks[a].start():toks[b].end()].strip(" .,:;!?«»\"'")
    return words


def _after_colon(raw: str) -> str | None:
    """Il testo dopo i due punti di «Scrivi: ci vediamo alle otto» (la virgola no: «manda un messaggio a Luca, per favore»)."""
    m = re.match(r"^[^:]{1,60}?:\s*(.+)$", raw.strip())
    return m.group(1).strip() if m and m.group(1).strip() else None


# ======================================================================================= ITALIANO
# ---- Impostazioni (MAC-06): «come cambio rete Wi-Fi?» apre il pannello giusto e dice i passi
_TOPICS_IT = [
    ("wifi", r"(?:(?:la\s+)?(?:mia\s+)?rete\s+)?wi ?fi|(?:la\s+)?rete(?:\s+wireless)?|internet|(?:la\s+)?connessione(?:\s+wi ?fi)?"),
    ("bluetooth", r"(?:il\s+)?bluetooth|(?:le\s+)?cuffie(?:\s+bluetooth)?|(?:gli\s+)?(?:auricolari|airpods)(?:\s+bluetooth)?"),
    ("focus", r"(?:il\s+|la\s+)?(?:modalita\s+)?non disturbare|(?:la\s+|il\s+)?full immersion"),
    ("display", r"(?:la\s+)?luminosita(?:\s+dello\s+schermo)?|(?:la\s+)?risoluzione(?:\s+dello\s+schermo)?|night shift|(?:il\s+)?monitor"),
    ("sound", r"(?:il\s+)?(?:suono|audio)(?:\s+del mac)?|(?:l\s+)?uscita audio|(?:gli\s+)?altoparlanti"),
    ("battery", r"(?:la\s+)?batteria(?:\s+del mac)?|(?:il\s+)?risparmio energetico"),
    ("appearance", r"(?:la\s+)?modalita scura|(?:il\s+)?tema scuro|dark mode|(?:la\s+)?modalita chiara"),
    ("notifications", r"(?:le\s+)?notifiche"),
    ("printers", r"(?:una\s+|la\s+)?stampante|(?:le\s+)?stampanti"),
    ("keyboard", r"(?:la\s+)?tastiera"),
    ("trackpad", r"(?:il\s+)?trackpad"),
    ("desktop", r"(?:il\s+)?dock"),
    ("update", r"(?:gli\s+)?aggiornamenti(?:\s+del mac|\s+di macos)?"),
]
_VERBS_SET_IT = (r"cambio|cambia|cambiare|attivo|attiva|attivare|disattivo|disattiva|disattivare|metto|mette|mettere|tolgo|toglie|togliere|collego|collega|"
                 r"collegare|connetto|connette|connettere|accendo|accende|accendere|spengo|spegne|spegnere|regolo|regola|regolare|abbasso|abbassa|abbassare|"
                 r"alzo|alza|alzare|imposto|imposta|impostare|aggiungo|aggiunge|aggiungere|scelgo|sceglie|scegliere|abbino|abbina|abbinare|aggiorno|"
                 r"aggiorna|aggiornare|controllo|controlla|controllare|modifico|modifica|modificare|uso|usa|usare|gestisco|gestisce|gestire")
_SET_Q_IT = re.compile(rf"^(?:come|dove)\s+(?:(?:si|posso|devo|faccio a|mi|ti)\s+)*(?:{_VERBS_SET_IT})\s+(?:(?:a|ad|al|alla|all|un|una|un altra|un altro|altra|altro|nuova|nuovo|il|lo|la|l|le|i|gli|di|del|della)\s+)*(?P<obj>.+?)(?:\s+(?:sul|del|nel|dal)\s+(?:mac|computer|portatile))?$")
_SET_OPEN_IT = re.compile(r"^(?:apri|aprimi|mostrami|fammi vedere|portami (?:a|alle|nelle))\s+(?:le\s+)?(?:impostazioni|preferenze)\s+(?:del|della|dello|dell|di|per|delle|dei|degli)\s+(?P<obj>.+)$")
_SET_WHERE_IT = re.compile(r"^dove\s+(?:sono|trovo|si trovano|stanno|si cambiano)\s+le\s+impostazioni\s+(?:del|della|dello|dell|di|per|delle|dei|degli)\s+(?P<obj>.+)$")
_SET_CMD_IT = re.compile(r"^(?:attiva|attivami|disattiva|disattivami|accendi|spegni|metti|togli|alza|abbassa|aumenta|diminuisci)\s+(?:il\s+|la\s+|lo\s+|l\s+)?(?P<obj>.+?)(?:\s+(?:su\s+)?(?:on|off))?$")


def _topic_it(obj: str) -> str | None:
    obj = re.sub(r"^(?:(?:il|lo|la|l|le|i|gli|mio|mia|miei|mie)\s+)+", "", obj.strip())
    for key, rx in _TOPICS_IT:
        if re.fullmatch(rx, obj):
            return key
    return None


# ---- posta (MAC-03)
_MAIL = r"(?:mail|email|e mail|posta)"
_MAIL_NEW_IT = re.compile(rf"^(?:ho|abbiamo|ci sono|c e|mi sono arrivate|sono arrivate|mi e arrivata|e arrivata)\s+(?:(?:delle|nuove|qualche|altre|nuova|della|una)\s+)*{_MAIL}(?:\s+(?:nuove|nuova|da leggere|non lette))?$")
_MAIL_READ_IT = re.compile(rf"^(?:leggimi|leggi|controlla|controllami|dimmi|guarda)\s+(?:le\s+|la\s+)?(?:mie\s+|mia\s+)?(?:nuove\s+)?{_MAIL}(?:\s+(?:nuove|non lette|di oggi|arrivate))?$|^chi mi ha scritto(?:\s+(?:per|una)\s+mail)?$")
_MAIL_REPLY_IT = re.compile(rf"^(?:rispondi|prepara (?:una\s+)?risposta)\s+(?:alla|all)\s+(?:ultima\s+)?{_MAIL}\s+(?:di|del|della|dello|da)\s+(?P<rest>.+)$")

# ---- appunti (MAC-08)
_COPIED = r"(?:quello|cio|quel|il testo|la frase|le cose)\s+che\s+(?:ho|hai)\s+(?:appena\s+)?(?:copiato|copiata|copiate|messo negli appunti)"
_CLIP_IT = re.compile(rf"^(?P<v>leggi|leggimi|rileggimi|traduci|traducimi|riassumi|riassumimi|fammi il riassunto di|fammi un riassunto di|spiegami)\s+(?:{_COPIED}|gli appunti|cosa c e negli appunti)(?:\s+(?:in|in lingua)\s+(?P<lang>[a-z]+))?$|^(?:cosa|che cosa)\s+c e negli appunti$")

# ---- calendario e promemoria (GIORNO-06)
_MOVE_IT = re.compile(r"^(?:sposta|spostami|anticipa|anticipami|posticipa|posticipami|rimanda|rimandami)\s+(?P<rest>.+)$")
_NOT_EVENT_IT = re.compile(r"\b(?:file|cartella|cartelle|documento|documenti|foto|pdf|immagine|immagini|sveglia|sveglie|timer|cronometro|pomodoro|macchina|auto|mobile|divano|tavolo|soldi|euro)\b")
_REM_DONE_IT = re.compile(r"^(?:cancella|cancellami|togli|toglimi|elimina|eliminami|rimuovi|rimuovimi|leva|levami|segna come fatto|spunta)\s+(?:il\s+|lo\s+|quel\s+|un\s+)?promemoria\b\s*(?P<rest>.*)$")

# ---- fammelo vedere (BASE-01)
_SHOW_IT = re.compile(r"^(?:fammelo|fammela|fammeli|fammele)\s+vedere$|^(?:mostramelo|mostramela|mostrameli|aprimelo|aprimela)$|"
                      r"^(?:fammi vedere|mostrami|aprimi)\s+(?:il promemoria|l evento|l appuntamento|il file|la nota|la lista|quello che hai (?:scritto|segnato|fatto|creato))$|"
                      r"^dove l hai (?:messo|messa|segnato|segnata|salvato|salvata|scritto|scritta)$|^fammi vedere dove l hai (?:messo|messa|segnato|segnata|salvato|salvata)$")

# ---- etichetta con la fotocamera dell'iPhone (MAC-12)
_THING = r"(?:etichetta|scatola|confezione|bottiglia|barattolo|flacone|cartello|biglietto|scontrino|targhetta|scritta|insegna|ricetta|bolletta|lettera|foglio|libro|copertina)"
_LABEL_IT = re.compile(rf"^(?:(?:cosa|che cosa)\s+(?:c e scritto|e scritto|dice|ci sta scritto|leggi)\s+(?:su|sul|sulla|sullo|in|nel|nella)\s+(?:questa|questo|quest)\s+(?P<a>{_THING})|"
                       rf"(?:leggimi|leggi|guarda|inquadra)\s+(?:questa|questo|quest)\s+(?P<b>{_THING})|"
                       rf"(?:leggimi|leggi|guarda|inquadra)\s+(?:questa|questo|quest)\s+(?P<c>[a-z]+)\s+con\s+(?:la\s+)?(?:fotocamera|telecamera|camera|l iphone))(?:\s+con\s+(?:la\s+)?(?:fotocamera|telecamera|camera|l iphone))?$")

# ---- casa: scene e sensori (MAC-04/05)
_SCENE_IT = re.compile(r"^(?:attiva|attivami|avvia|metti|mettimi|lancia|accendi)\s+(?:la\s+)?scena\s+(?P<name>[a-z0-9 ]{2,30})$")
_ROOM = r"(?:casa|camera(?: da letto)?|cameretta|salotto|soggiorno|sala|cucina|bagno|studio|ufficio|corridoio|ingresso|taverna|mansarda|garage|cantina)"
_SENSOR_IT = re.compile(rf"^(?:quanti gradi|che temperatura|qual e la temperatura|quanta umidita|che umidita|com e la temperatura)\s+(?:ci sono|c e|fa|ce|e|abbiamo)?\s*(?:in|nel|nella|nello|dentro)\s+(?:la\s+|il\s+)?(?P<room>{_ROOM})$")

# ---- chiudi un'app (MAC-07)
_KNOWN_APPS = (r"safari|chrome|google chrome|firefox|edge|arc|musica|music|spotify|mail|posta|note|calendario|promemoria|word|excel|powerpoint|outlook|teams|zoom|slack|"
               r"discord|whatsapp|telegram|keynote|pages|numbers|anteprima|preview|foto|messaggi|facetime|mappe|podcast|libri|tv|app store|terminale|terminal|"
               r"xcode|visual studio code|vs code|vscode|photoshop|illustrator|lightroom|premiere|final cut|garageband|logic|imovie|vlc|obs|notion|figma|"
               r"steam|minecraft|roblox|whatsapp desktop|signal|skype|webex|canva|blender|unity|android studio|pycharm|intellij|sublime text|bbedit|textedit|"
               r"editor di testo|calcolatrice|contatti|scorciatoie|monitor attivita|impostazioni|impostazioni di sistema|lettore|quicktime|quicktime player")
_QUIT_IT = re.compile(rf"^(?:chiudi|chiudimi|esci da|chiudi l app|chiudi l applicazione|chiudi il programma)\s+(?:l app\s+|l applicazione\s+|il programma\s+)?(?P<app>{_KNOWN_APPS})$")
_QUIT_EXPLICIT_IT = re.compile(r"^(?:chiudi|chiudimi)\s+(?:l app|l applicazione|il programma)\s+(?P<app>[a-z0-9][a-z0-9 ]{1,30})$|^esci da\s+(?P<app2>[a-z0-9][a-z0-9 ]{1,30})$")


def early_it(raw: str, t: str) -> ToolCall | None:
    """Le frasi del blocco 4 riconosciute prima delle regole di sempre (vedi il docstring del modulo)."""
    # Impostazioni: domande («come…», «dove…») e «apri le impostazioni del Bluetooth»
    for rx in (_SET_Q_IT, _SET_OPEN_IT, _SET_WHERE_IT):
        m = rx.match(t)
        if m:
            topic = _topic_it(m.group("obj"))
            if topic:
                return ToolCall("IMPOSTAZIONI", f"{topic}|q")
    # posta
    if _MAIL_NEW_IT.match(t) or _MAIL_READ_IT.match(t):
        return ToolCall("POSTA", "")
    m = _MAIL_REPLY_IT.match(t)
    if m:
        body = _after_colon(raw)
        rest = m.group("rest")
        if body is None:
            mm = re.match(r"^(?P<who>[a-z]+(?:\s+[a-z]+)?)\s+(?:che|dicendo che|dicendogli che|dicendole che|scrivendo)\s+(?P<text>.+)$", rest)
            if not mm:
                return ToolCall("POSTA_RISPOSTA", f"{_span(raw, rest)}|")
            return ToolCall("POSTA_RISPOSTA", f"{_span(raw, mm.group('who'))}|{_span(raw, mm.group('text'))}")
        who = re.sub(r"\s*:.*$", "", re.split(r"\b(?:di|del|della|dello|da)\s+", raw.split(":", 1)[0], maxsplit=1)[-1]).strip()
        return ToolCall("POSTA_RISPOSTA", f"{who}|{body}")
    # appunti
    m = _CLIP_IT.match(t)
    if m:
        v = m.group("v") or "leggi"
        if v.startswith("tradu"):
            return ToolCall("APPUNTI", f"traduci|{m.group('lang') or ''}")
        if v.startswith(("riassum", "fammi")):
            return ToolCall("APPUNTI", "riassumi|")
        if v == "spiegami":
            return ToolCall("APPUNTI", "spiega|")
        return ToolCall("APPUNTI", "leggi|")
    # sposta un impegno
    m = _MOVE_IT.match(t)
    if m:
        rest = m.group("rest")
        if _NOT_EVENT_IT.search(rest):
            return None                                                         # «sposta la sveglia alle 8», «sposta il file…»: lo decidono le regole di sempre
        if re.search(r"\bpromemoria\b", rest):
            return ToolCall("NON_SO", "reminder_move")
        from .timeparse import parse_when
        import datetime as dt
        w = parse_when(rest, dt.datetime.now())
        if w is None or not normalize(w.rest).strip() or not (w.has_time or w.has_date):
            return None
        return ToolCall("SPOSTA_EVENTO", _span(raw, rest))
    # togli un promemoria
    m = _REM_DONE_IT.match(t)
    if m:
        return ToolCall("TOGLI_PROMEMORIA", _span(raw, m.group("rest")) if m.group("rest").strip() else "")
    # fammelo vedere
    if _SHOW_IT.match(t):
        return ToolCall("MOSTRA", "")
    # etichetta con la fotocamera
    m = _LABEL_IT.match(t)
    if m:
        return ToolCall("ETICHETTA", "leggi")
    # casa: scene e sensori
    m = _SCENE_IT.match(t)
    if m:
        return ToolCall("CASA", f"scena|{_span(raw, m.group('name'))}")
    m = _SENSOR_IT.match(t)
    if m:
        kind = "umidita" if "umidita" in t else "temperatura"
        return ToolCall("CASA_STATO", f"{kind}|{m.group('room')}")
    # chiudi un'app
    m = _QUIT_IT.match(t) or _QUIT_EXPLICIT_IT.match(t)
    if m:
        app = m.groupdict().get("app") or m.groupdict().get("app2") or ""
        if app.strip() in ("finestra", "scheda", "tutto", "tutte le finestre", "questa finestra", "questa scheda"):
            return None
        return ToolCall("CHIUDI_APP", _span(raw, app.strip()))
    return None


# ---- trova un file con Spotlight (MAC-09): «apri il PDF della lezione di ieri»
_KIND_IT = {"pdf": "pdf", "documento": "doc", "documenti": "doc", "file": "", "presentazione": "slide", "presentazioni": "slide", "foglio": "sheet", "foglio di calcolo": "sheet",
            "word": "doc", "excel": "sheet", "foto": "img", "immagine": "img", "screenshot": "img", "keynote": "slide", "pages": "doc"}
_FIND_IT = re.compile(r"^(?:apri|aprimi|trova|trovami|cerca|cercami|dov e|mi apri|mi trovi)\s+(?:il|lo|la|l|i|gli|le|quel|quella)?\s*"
                      r"(?P<kind>pdf|documento|file|presentazione|foglio di calcolo|foglio|word|excel|foto|immagine|screenshot|keynote|pages)\s+"
                      r"(?:del|della|dello|dei|delle|degli|di|sul|sulla|sullo|su|con|che si chiama|chiamato|chiamata)\s+(?P<what>.+?)$")
_WHEN_IT = re.compile(r"\s*(?:(?:di|del|da)\s+)?(?P<when>ieri|l altro ieri|altro ieri|oggi|stamattina|stamani|questa settimana|la settimana scorsa|settimana scorsa|questo mese|il mese scorso|mese scorso)$")


def find_file_it(raw: str, t: str) -> ToolCall | None:
    m = _FIND_IT.match(t)
    if not m:
        return None
    what = m.group("what")
    when = ""
    mw = _WHEN_IT.search(what)
    if mw:
        when = mw.group("when").replace("altro ieri", "l altro ieri").replace("l l altro", "l altro").replace("stamani", "oggi").replace("stamattina", "oggi")
        what = what[:mw.start()].strip()
    what = re.sub(r"^(?:(?:di|del|della|la|il|lo|l|le)\s+)+", "", what).strip()
    if not what or len(what.split()) > 5 or re.fullmatch(r"(?:questo|questa|quello|quella|qui|la|mio|mia)", what):
        return None
    return ToolCall("TROVA_FILE", f"{_KIND_IT[m.group('kind')]}|{_span(raw, what)}|{when}")


# ---- dalle frasi «non lo so fare» di prima
_CALL_IT = re.compile(r"^(?P<v>chiama|telefona|telefona a|fai una telefonata a|fai una chiamata a|fammi una chiamata a|videochiama|fai una videochiamata a|fai una videochiamata con|"
                      r"fammi una videochiamata con|avvia una videochiamata con|chiama in videochiamata|fai una chiamata facetime a|chiama su facetime)\s+"
                      r"(?:(?:a|al|alla|allo|ad|il|lo|la|l)\s+)?(?P<who>.+)$")
_CALL_STOP = re.compile(r"\b(?:puoi|potresti|per favore|per piacere|adesso|subito|ora|grazie|un attimo|dopo|piu tardi|stasera|domani|tra|fra|alle)\b")
_MSG_IT = re.compile(r"^(?:manda|mandami|invia|inviami|spedisci|scrivi|scrivimi)\s+(?:un\s+|una\s+)?(?P<kind>messaggio|sms|messaggino|imessage|whatsapp|mail|email|e mail|telegram)\s+"
                     r"(?:a|ad|al|alla|allo|all|ai)\s+(?P<rest>.+)$")
_OTHER_APPS_IT = re.compile(r"\b(?:whatsapp|whats app|telegram|messenger|signal|instagram|facebook|slack|teams|discord)\b"
                            r"|\b(?:su|via|tramite|con|per|in|sul|nel|nella|una|un)\s+(?:la\s+)?(?:mail|email|e mail|pec|posta(?:\s+elettronica)?)\b")
_MSG_SPLIT = re.compile(r"^(?P<who>.+?)\s+(?:dicendo che|dicendogli che|dicendole che|dicendo|per dire che|per dirgli che|per dirle che|con scritto|scrivendo|che)\s+(?P<text>.+)$")
_MSG_TO_IT = re.compile(r"^(?:scrivi|scrivimi)\s+(?:a|ad|al|alla|allo)\s+(?P<who>[a-z]+(?:\s+[a-z]+)?)\s+(?:che|dicendo che)\s+(?P<text>.+)$")
_HOME_ON_IT = re.compile(r"^(?P<v>accendi|accendimi|spegni|spegnimi)\s+(?:la\s+|le\s+|il\s+|lo\s+|l\s+|i\s+|gli\s+)?(?P<what>luce|luci|lampada|lampade|lampadina|lampadine|abat jour|"
                         r"presa|prese|ciabatta|ventilatore|striscia led|led|faretti|faretto|lampione|lucine|luminarie|albero di natale)(?P<rest>(?:\s+.+)?)$")
_PRINT_IT = re.compile(r"^(?:stampa|stampami|stampare)\s+(?P<what>.+)$")
_DEMONSTRATIVE = re.compile(r"^(?:questo|questa|quello|quella|quest|qui|la pagina|questa pagina|lo schermo|la schermata|tutto|una pagina|una copia)\b")


def _call_who(who: str) -> str | None:
    who = re.sub(r"\s+(?:per favore|per piacere|grazie|adesso|subito|ora)$", "", who.strip())
    if not who or _CALL_STOP.search(who) or len(who.split()) > 4 or who in ("me", "mi", "lui", "lei", "loro", "qualcuno", "nessuno", "aiuto"):
        return None
    return who


def from_no_so_it(kind: str, t: str, raw: str) -> ToolCall | None:
    if kind == "call":
        m = _CALL_IT.match(t)
        if not m:
            return None
        who = _call_who(m.group("who"))
        if who is None:
            return None
        who = re.sub(r"^(?:mia|mio|mie|miei)\s+", "", who)
        video = "video" in m.group("v") or "facetime" in m.group("v")
        return ToolCall("CHIAMA", _span(raw, who) + ("|video" if video else ""))
    if kind == "message":
        if _OTHER_APPS_IT.search(normalize(raw.split(":", 1)[0])):              # (si guarda prima dei due punti: dopo c'e' il testo, che puo' parlare di mail)
            return None                                                         # WhatsApp, Telegram, mail…: non li mando, anche se l'app e' detta in fondo («a Giulia su WhatsApp»)
        m = _MSG_TO_IT.match(t)
        if m:
            return ToolCall("MESSAGGIO", f"{_span(raw, m.group('who'))}|{_after_colon(raw) or _span(raw, m.group('text'))}")
        m = _MSG_IT.match(t)
        if not m or m.group("kind") not in ("messaggio", "sms", "messaggino", "imessage"):
            return None                                                         # WhatsApp, Telegram, mail: non li mando (lo dice il «non lo so fare»)
        rest = m.group("rest")
        colon = _after_colon(raw)
        if colon is not None:
            head = normalize(raw.split(":", 1)[0])
            mh = re.search(r"\b(?:a|ad|al|alla|allo|all|ai)\s+(?:mia\s+|mio\s+)?(?P<who>[a-z0-9]+(?:\s+[a-z0-9]+){0,2})$", head)
            return ToolCall("MESSAGGIO", f"{_span(raw, mh.group('who'))}|{colon}") if mh else None
        ms = _MSG_SPLIT.match(rest)
        if ms:
            who = re.sub(r"^(?:mia|mio)\s+", "", ms.group("who"))
            if len(who.split()) > 3:
                return None
            return ToolCall("MESSAGGIO", f"{_span(raw, who)}|{_span(raw, ms.group('text'))}")
        who = re.sub(r"^(?:mia|mio)\s+", "", rest)
        return ToolCall("MESSAGGIO", f"{_span(raw, who)}|") if len(who.split()) <= 3 else ToolCall("MESSAGGIO", f"{_span(raw, who)}|?")
    if kind == "inbox":
        if re.search(r"\b(?:messaggi|messaggio|sms|whatsapp|chat|notifiche)\b", t):
            return None
        return ToolCall("POSTA", "")
    if kind == "home":
        m = _HOME_ON_IT.match(t)
        if not m:
            return None                                                         # porte, cancelli, serrature, tapparelle, riscaldamento: no (lo dice il «non lo so fare»)
        on = m.group("v").startswith("accend")
        what = (m.group("what") + m.group("rest")).strip()
        return ToolCall("CASA", f"{'on' if on else 'off'}|{_span(raw, what)}")
    if kind == "print":
        m = _PRINT_IT.match(t)
        if not m:
            return None
        what = re.sub(r"\s+(?:per favore|per piacere|grazie)$", "", m.group("what")).strip()
        if _DEMONSTRATIVE.match(what) or len(what.split()) > 6:
            return None                                                         # «stampa questa pagina»: si fa con Cmd+P (lo dice il «non lo so fare»)
        return ToolCall("STAMPA", _span(raw, what))
    if kind == "system":
        m = _SET_CMD_IT.match(t)
        if m:
            topic = _topic_it(m.group("obj"))
            if topic in ("wifi", "bluetooth", "focus", "display", "appearance"):
                return ToolCall("IMPOSTAZIONI", f"{topic}|cmd")
        return None                                                             # riavviare, spegnere, bloccare il Mac: no
    if kind == "app":
        m = _QUIT_IT.match(t)
        if m and not re.match(r"^(?:forza|killa|termina)", t):
            return ToolCall("CHIUDI_APP", _span(raw, m.group("app")))
        return None
    return None


# ======================================================================================= ENGLISH
_TOPICS_EN = [
    ("wifi", r"(?:the\s+|my\s+)?(?:wi ?fi(?:\s+network)?|network|internet(?:\s+connection)?)"),
    ("bluetooth", r"(?:the\s+|my\s+)?(?:bluetooth|headphones|earbuds|airpods)(?:\s+bluetooth)?"),
    ("focus", r"(?:the\s+)?(?:do not disturb|dnd|focus(?:\s+mode)?)"),
    ("display", r"(?:the\s+)?(?:screen\s+)?(?:brightness|resolution)|night shift|(?:the\s+)?display"),
    ("sound", r"(?:the\s+)?(?:sound|audio|audio output|speakers)"),
    ("battery", r"(?:the\s+)?(?:battery|low power mode)"),
    ("appearance", r"(?:the\s+)?(?:dark mode|light mode|dark theme)"),
    ("notifications", r"(?:the\s+|my\s+)?notifications"),
    ("printers", r"(?:a\s+|the\s+)?printers?"),
    ("keyboard", r"(?:the\s+)?keyboard"),
    ("trackpad", r"(?:the\s+)?trackpad"),
    ("desktop", r"(?:the\s+)?dock"),
    ("update", r"(?:mac ?os|the mac|my mac)\s+update|software update|(?:the\s+)?updates"),
]
_SET_Q_EN = re.compile(r"^(?:how|where)\s+(?:do|can|should)\s+(?:i|you|we)\s+(?:change|switch|turn on|turn off|enable|disable|connect to|connect|set up|adjust|lower|raise|"
                       r"pair|add|update|use|find|manage|put on|choose|join|select)\s+(?:a\s+|an\s+|another\s+|a different\s+|my\s+|the\s+|to\s+)*(?P<obj>.+?)(?:\s+on\s+(?:the|my)\s+mac)?$")
_SET_OPEN_EN = re.compile(r"^(?:open|show me|take me to)\s+(?:the\s+)?(?P<obj>.+?)\s+settings$|^(?:open|show me)\s+(?:the\s+)?settings\s+for\s+(?P<obj2>.+)$")
_SET_CMD_EN = re.compile(r"^(?:turn on|turn off|switch on|switch off|enable|disable|increase|decrease|raise|lower|turn up|turn down|dim)\s+(?:the\s+)?(?P<obj>.+)$")


def _topic_en(obj: str) -> str | None:
    obj = obj.strip()
    for key, rx in _TOPICS_EN:
        if re.fullmatch(rx, obj):
            return key
    return None


_MAIL_EN = r"(?:e ?mails?|mail|inbox)"
_MAIL_NEW_EN = re.compile(rf"^(?:do i have|have i got|did i get|are there|any)\s+(?:any\s+)?(?:new\s+|unread\s+)*{_MAIL_EN}(?:\s+(?:today))?$|^(?:read|check|show)\s+(?:me\s+)?(?:my\s+)?(?:new\s+|unread\s+)*{_MAIL_EN}$|^who emailed me(?:\s+today)?$")
_MAIL_REPLY_EN = re.compile(rf"^(?:reply|draft a reply|write a reply)\s+to\s+(?:the\s+)?(?:latest\s+|last\s+)?(?:e ?mail|mail)\s+from\s+(?P<rest>.+)$")
_CLIP_EN = re.compile(r"^(?P<v>read|read me|read out|translate|summarize|summarise|explain)\s+(?:what i (?:just\s+)?copied|the clipboard|my clipboard|what s on the clipboard|what i put on the clipboard)"
                      r"(?:\s+(?:into|to|in)\s+(?P<lang>[a-z]+))?$|^what s (?:on|in) (?:the|my) clipboard$")
_MOVE_EN = re.compile(r"^(?:move|reschedule|push back|bring forward|postpone)\s+(?P<rest>.+)$")
_NOT_EVENT_EN = re.compile(r"\b(?:file|folder|document|photo|pdf|image|alarm|timer|stopwatch|car|furniture|sofa|table|money)\b")
_REM_DONE_EN = re.compile(r"^(?:delete|remove|cancel|clear|tick off|mark as done|check off)\s+(?:the\s+|my\s+|that\s+)?(?P<rest>(?:[a-z]+\s+)?reminder\b.*)$")
_SHOW_EN = re.compile(r"^(?:show (?:it|them) to me|show me|let me see|let me see it|open it|where did you put it|where did you save it|show me the (?:reminder|event|file|note|list)|show me what you (?:wrote|made|added))$")
_THING_EN = r"(?:label|box|package|bottle|jar|sign|ticket|receipt|tag|note|recipe|bill|letter|sheet|book|cover)"
_LABEL_EN = re.compile(rf"^(?:what does this {_THING_EN} say|what s written on this {_THING_EN}|read (?:me\s+)?this {_THING_EN}|read this with the camera|look at this {_THING_EN})(?:\s+with the (?:camera|iphone))?$")
_SCENE_EN = re.compile(r"^(?:activate|start|turn on|run|set)\s+(?:the\s+)?(?P<name>[a-z0-9 ]{2,30}?)\s+scene$|^(?:activate|start|run)\s+(?:the\s+)?scene\s+(?P<name2>[a-z0-9 ]{2,30})$")
_ROOM_EN = r"(?:the house|home|the bedroom|bedroom|the living room|living room|the kitchen|kitchen|the bathroom|bathroom|the study|study|the office|office|the hallway|hallway|the garage|garage|the basement|basement)"
_SENSOR_EN = re.compile(rf"^(?:what s the|what is the|how s the)\s+(?P<k>temperature|humidity)\s+(?:in|inside)\s+(?P<room>{_ROOM_EN})$|^how (?P<k2>warm|hot|cold|humid) is (?:it in\s+)?(?P<room2>{_ROOM_EN})$")
_KNOWN_APPS_EN = (r"safari|chrome|google chrome|firefox|edge|arc|music|spotify|mail|notes|calendar|reminders|word|excel|powerpoint|outlook|teams|zoom|slack|discord|whatsapp|"
                  r"telegram|keynote|pages|numbers|preview|photos|messages|facetime|maps|podcasts|books|tv|app store|terminal|xcode|visual studio code|vs code|vscode|"
                  r"photoshop|illustrator|lightroom|final cut|garageband|logic|imovie|vlc|obs|notion|figma|steam|minecraft|roblox|signal|skype|webex|canva|blender|"
                  r"textedit|calculator|contacts|shortcuts|activity monitor|system settings|quicktime|quicktime player")
_QUIT_EN = re.compile(rf"^(?:close|quit|exit)\s+(?:the\s+)?(?:app\s+|application\s+)?(?P<app>{_KNOWN_APPS_EN})(?:\s+app)?$")
_FIND_EN = re.compile(r"^(?:open|find|look for|where s|where is)\s+(?:the|my|that)?\s*(?P<what>.+?)\s+(?P<kind>pdf|document|doc|file|presentation|spreadsheet|photo|picture|screenshot)"
                      r"(?:\s+(?:from|of)\s+(?P<when>yesterday|today|this week|last week|this month|last month))?$")
_FIND2_EN = re.compile(r"^(?:open|find|look for)\s+(?:the|my|that)?\s*(?P<kind>pdf|document|doc|file|presentation|spreadsheet|photo|picture|screenshot)\s+(?:about|on|of|for|called|named|with)\s+"
                       r"(?P<what>.+?)(?:\s+from\s+(?P<when>yesterday|today|this week|last week|this month|last month))?$")
_KIND_EN = {"pdf": "pdf", "document": "doc", "doc": "doc", "file": "", "presentation": "slide", "spreadsheet": "sheet", "photo": "img", "picture": "img", "screenshot": "img"}
_WHEN_EN = {"yesterday": "ieri", "today": "oggi", "this week": "questa settimana", "last week": "la settimana scorsa", "this month": "questo mese", "last month": "il mese scorso"}


def early_en(raw: str, t: str) -> ToolCall | None:
    for rx in (_SET_Q_EN, _SET_OPEN_EN):
        m = rx.match(t)
        if m:
            topic = _topic_en(m.groupdict().get("obj") or m.groupdict().get("obj2") or "")
            if topic:
                return ToolCall("IMPOSTAZIONI", f"{topic}|q")
    if _MAIL_NEW_EN.match(t):
        return ToolCall("POSTA", "")
    m = _MAIL_REPLY_EN.match(t)
    if m:
        body = _after_colon(raw)
        rest = m.group("rest")
        if body is None:
            mm = re.match(r"^(?P<who>[a-z]+(?:\s+[a-z]+)?)\s+(?:saying|that|to say)\s+(?P<text>.+)$", rest)
            return ToolCall("POSTA_RISPOSTA", f"{_span(raw, mm.group('who'))}|{_span(raw, mm.group('text'))}" if mm else f"{_span(raw, rest)}|")
        who = re.split(r"\bfrom\s+", raw.split(":", 1)[0], maxsplit=1)[-1].strip()
        return ToolCall("POSTA_RISPOSTA", f"{who}|{body}")
    m = _CLIP_EN.match(t)
    if m:
        v = m.group("v") or "read"
        if v == "translate":
            return ToolCall("APPUNTI", f"traduci|{m.group('lang') or ''}")
        if v.startswith("summar"):
            return ToolCall("APPUNTI", "riassumi|")
        if v == "explain":
            return ToolCall("APPUNTI", "spiega|")
        return ToolCall("APPUNTI", "leggi|")
    m = _MOVE_EN.match(t)
    if m:
        rest = m.group("rest")
        if _NOT_EVENT_EN.search(rest):
            return None
        if re.search(r"\breminders?\b", rest):
            return ToolCall("NON_SO", "reminder_move")
        from .timeparse_en import parse_when as parse_when_en
        import datetime as dt
        w = parse_when_en(rest, dt.datetime.now())
        if w is None or not normalize(w.rest).strip() or not (w.has_time or w.has_date):
            return None
        return ToolCall("SPOSTA_EVENTO", _span(raw, rest))
    m = _REM_DONE_EN.match(t)
    if m:
        return ToolCall("TOGLI_PROMEMORIA", _span(raw, m.group("rest")))
    if _SHOW_EN.match(t):
        return ToolCall("MOSTRA", "")
    if _LABEL_EN.match(t):
        return ToolCall("ETICHETTA", "leggi")
    m = _SCENE_EN.match(t)
    if m:
        return ToolCall("CASA", f"scena|{_span(raw, m.group('name') or m.group('name2'))}")
    m = _SENSOR_EN.match(t)
    if m:
        k = m.group("k") or ("humidity" if m.group("k2") == "humid" else "temperature")
        room = re.sub(r"^the\s+", "", m.group("room") or m.group("room2"))
        return ToolCall("CASA_STATO", f"{'umidita' if k == 'humidity' else 'temperatura'}|{room}")
    m = _QUIT_EN.match(t)
    if m:
        return ToolCall("CHIUDI_APP", _span(raw, m.group("app")))
    return None


def find_file_en(raw: str, t: str) -> ToolCall | None:
    m = _FIND_EN.match(t) or _FIND2_EN.match(t)
    if not m:
        return None
    what = re.sub(r"^(?:the|my|that|a)\s+", "", m.group("what")).strip()
    if not what or len(what.split()) > 5 or what in ("this", "that", "it", "a", "the"):
        return None
    return ToolCall("TROVA_FILE", f"{_KIND_EN[m.group('kind')]}|{_span(raw, what)}|{_WHEN_EN.get(m.group('when') or '', '')}")


_CALL_EN = re.compile(r"^(?P<v>call|phone|ring|dial|facetime|video ?call|give)\s+(?:(?:a call to|a ring to)\s+)?(?P<who>.+?)(?:\s+(?:a call|a ring))?(?:\s+on facetime)?$")
_CALL_STOP_EN = re.compile(r"\b(?:please|now|later|tonight|tomorrow|in|at|me|it|this|that|the timer|the alarm|can you|could you)\b")
_MSG_EN = re.compile(r"^(?:text|message|send (?:a\s+)?(?:message|text|sms|imessage)\s+to|send)\s+(?P<rest>.+)$")
_HOME_EN = re.compile(r"^(?:turn|switch)\s+(?P<v>on|off)\s+(?:the\s+)?(?P<what>.+?(?:lights?|lamps?|plug|fan|led strip|christmas tree))$|^(?:turn|switch)\s+(?:the\s+)?(?P<what2>.+?(?:lights?|lamps?|plug|fan|led strip|christmas tree))\s+(?P<v2>on|off)$")
_PRINT_EN = re.compile(r"^(?:print|print out)\s+(?:me\s+)?(?P<what>.+)$")


def from_no_so_en(kind: str, t: str, raw: str) -> ToolCall | None:
    if kind == "call":
        m = _CALL_EN.match(t)
        if not m or (m.group("v") == "give" and not re.search(r"\ba (?:call|ring)\b", t)):
            return None
        who = re.sub(r"^(?:my\s+)", "", m.group("who").strip())
        if not who or _CALL_STOP_EN.search(who) or len(who.split()) > 4:
            return None
        video = m.group("v") in ("facetime", "videocall", "video call") or "facetime" in t
        return ToolCall("CHIAMA", _span(raw, who) + ("|video" if video else ""))
    if kind == "message":
        if re.search(r"\b(?:whatsapp|whats app|telegram|messenger|signal|instagram|facebook|slack|teams|discord|e ?mail|email|mail|dm|voice note)\b", normalize(raw.split(":", 1)[0])):
            return None
        m = _MSG_EN.match(t)
        if not m:
            return None
        rest = re.sub(r"^(?:to\s+)", "", m.group("rest"))
        colon = _after_colon(raw)
        if colon is not None:
            who = re.sub(r"^(?:text|message|send (?:a\s+)?(?:message|text|sms|imessage)\s+to|send)\s+(?:to\s+)?(?:my\s+)?", "", normalize(raw.split(":", 1)[0]))
            return ToolCall("MESSAGGIO", f"{_span(raw, who)}|{colon}") if who and len(who.split()) <= 3 else None
        ms = re.match(r"^(?P<who>.+?)\s+(?:saying that|saying|that|to say that|to say)\s+(?P<text>.+)$", rest)
        if ms:
            who = re.sub(r"^my\s+", "", ms.group("who"))
            if len(who.split()) > 3 or who in ("him", "her", "them"):
                return None
            return ToolCall("MESSAGGIO", f"{_span(raw, who)}|{_span(raw, ms.group('text'))}")
        who = re.sub(r"^my\s+", "", rest)
        if who in ("him", "her", "them") or len(who.split()) > 3:
            return None
        return ToolCall("MESSAGGIO", f"{_span(raw, who)}|")
    if kind == "inbox":
        if re.search(r"\b(?:messages?|texts?|sms|whatsapp|imessages?|notifications?|voicemails?)\b", t):
            return None
        return ToolCall("POSTA", "")
    if kind == "home":
        m = _HOME_EN.match(t)
        if not m:
            return None
        what = (m.group("what") or m.group("what2") or "").strip()
        if re.search(r"\b(?:door|gate|lock|garage|blinds|shutters|heating|thermostat|oven)\b", what):
            return None
        on = (m.group("v") or m.group("v2")) == "on"
        return ToolCall("CASA", f"{'on' if on else 'off'}|{_span(raw, what)}")
    if kind == "print":
        m = _PRINT_EN.match(t)
        if not m:
            return None
        what = re.sub(r"\s+please$", "", m.group("what")).strip()
        if re.match(r"^(?:this|that|it|the page|this page|the screen|everything|a copy)\b", what) or len(what.split()) > 6:
            return None
        return ToolCall("STAMPA", _span(raw, what))
    if kind == "system":
        m = _SET_CMD_EN.match(t)
        if m:
            topic = _topic_en(m.group("obj"))
            if topic in ("wifi", "bluetooth", "focus", "display", "appearance"):
                return ToolCall("IMPOSTAZIONI", f"{topic}|cmd")
        return None
    if kind == "app":
        m = _QUIT_EN.match(t)
        if m and not re.match(r"^(?:force|kill|terminate)", t):
            return ToolCall("CHIUDI_APP", _span(raw, m.group("app")))
        return None
    return None
