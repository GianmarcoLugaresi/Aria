"""Le frasi delle funzioni nuove della 0.5 (italiano e inglese), riconosciute PRIMA delle regole di sempre (intent._detect / intent_en._detect).

Regole per non rubare frasi alla chiacchiera: ogni schema e' ancorato (inizio e fine frase) e specifico; nel dubbio si lascia passare
(la frase va alle regole di prima o al chatbot). Chi aggiunge uno schema aggiunge anche i «negativi» nei test (test_giorno.py).
`t` e' il testo normalizzato (minuscolo, senza accenti e punteggiatura); `raw` quello detto (con maiuscole, virgole e cifre).
"""
from __future__ import annotations

import re

from .textutil import ToolCall, normalize

# --------------------------------------------------------------------------------------- italiano
_N = r"(?:\d+|un|uno|una|due|tre|quattro|cinque|sei|sette|otto|nove|dieci|undici|dodici|quindici|venti|venticinque|trenta|trentacinque|quaranta|quarantacinque|cinquanta|cinquantacinque|sessanta|novanta|centoventi)"

_SW_START = re.compile(r"^(?:(?:fai|fammi|fate)\s+(?:partire|ripartire|andare)|avvia|avviami|metti|mettimi|attiva|parti con|riparti con|usa|accendi|inizia|comincia|apri|lancia|riprendi|fai ripartire)\s+"
                       r"(?:il\s+|un\s+|lo\s+|col\s+)?cronometro$|^cronometro$|^(?:cronometrami|cronometra|cronometra il tempo|inizia a cronometrare|comincia a cronometrare|misura il tempo|misurami il tempo|conta il tempo)$")
_SW_STOP = re.compile(r"^(?:ferma|fermami|stoppa|stop|blocca|metti in pausa|pausa|spegni|interrompi|chiudi)\s+(?:il\s+)?cronometro$|^cronometro\s+(?:stop|fermo)$")
_SW_STATUS = re.compile(r"^(?:quanto (?:segna|fa|dice) il cronometro|a quanto (?:sta|e) il cronometro|a quanto siamo (?:col|con il) cronometro|quanto tempo (?:e passato|e trascorso) (?:col|con il|sul|dal) cronometro|"
                        r"che tempo (?:segna|fa) il cronometro|tempo del cronometro|quanto tempo e passato|quanto e passato|quanto tempo e trascorso)$")
_SW_RESET = re.compile(r"^(?:azzera|azzerami|resetta|reimposta|rimetti a zero|riporta a zero)\s+(?:il\s+)?cronometro$")
_SW_LAP = re.compile(r"^(?:segna\s+(?:un\s+|il\s+)?(?:giro|parziale)|nuovo giro|tempo parziale|dammi il parziale|parziale|giro)$")

_POMO_WORD = r"(?:pomodoro|timer pomodoro|pomodoro timer|ciclo pomodoro|metodo pomodoro|tecnica del pomodoro|tecnica pomodoro)"
_POMO_DUR = rf"(?:\s+(?:da|di)\s+(?P<w>{_N})(?:\s+minuti)?)?(?:\s+(?:e|con)\s+(?:(?:una\s+)?pausa\s+(?:da|di)\s+)?(?P<b>{_N})(?:\s+minuti)?(?:\s+di\s+pausa)?)?"
_POMO_START = [
    re.compile(rf"^(?:fai partire|fammi partire|avvia|inizia|comincia|attiva|imposta|cominciamo|iniziamo|partiamo con|facciamo|usiamo|usa|metti|mettimi|fai|fammi)\s+(?:un\s+|il\s+|la\s+|lo\s+)?{_POMO_WORD}{_POMO_DUR}$"),
    re.compile(rf"^(?:fai partire|avvia|inizia|attiva|metti|comincia)\s+(?:la\s+|una\s+)?(?:modalita|sessione)\s+(?:di\s+)?(?:concentrazione|studio|focus){_POMO_DUR}$|^(?:modalita|sessione)\s+(?:di\s+)?(?:concentrazione|studio|focus)$"),
    re.compile(rf"^(?:facciamo|fai partire|avvia|inizia|comincia)\s+(?P<r>{_N})\s+(?:pomodori|giri di pomodoro|cicli di pomodoro)$"),
]
_POMO_STOP = re.compile(r"^(?:ferma|fermami|stoppa|interrompi|annulla|basta(?:\s+con)?|chiudi|termina|smetti)\s+(?:il\s+|col\s+|con il\s+)?pomodoro$|"
                        r"^(?:esci dalla|chiudi la|termina la|ferma la|disattiva la|basta con la)\s+(?:modalita|sessione)\s+(?:di\s+)?(?:concentrazione|studio|focus)$")
_POMO_STATUS = re.compile(r"^(?:quanto manca (?:al|alla fine del|per il)\s+pomodoro|a che giro (?:sono|siamo)|che giro e|quanto manca alla pausa|quando (?:arriva|e|c e) la pausa|"
                          r"a che punto e il pomodoro|quanto manca alla fine della pausa|quando si riparte|quanto dura ancora la pausa)$")
_POMO_SKIP = re.compile(r"^(?:salta|saltiamo|niente|senza)\s+(?:la\s+)?pausa$|^ripartiamo subito$")

_AMT = r"(?P<amt>\d+(?:[.,]\d{1,2})?|[a-z]+(?: e [a-z]+)?)"
_WHEN_W = r"(?:oggi|ieri|stamattina|stamani|stasera|stanotte)"
_EXP_PREP = r"(?:di|per|in|al|alla|allo|all|ai|alle|agli|dal|dalla|dallo|dai|dalle|da|a|nel|nella|sul|sulla|del|della|dei|delle)"
_EXP_ADD = [
    re.compile(rf"^(?:{_WHEN_W}\s+)?(?:ho speso|ho pagato|spesi|pagati|spesa di|spesa da)\s+{_AMT}\s*(?:euro|eur)\s+{_EXP_PREP}\s+(?P<cat>[a-z]+(?: [a-z]+){{0,3}}?)(?:\s+{_WHEN_W})?$"),
    re.compile(rf"^(?:segna|segnami|aggiungi|aggiungimi|registra|annota|metti|mettimi)\s+(?:una\s+|la\s+)?spesa\s+(?:di\s+|da\s+)?{_AMT}\s*(?:euro|eur)?\s+{_EXP_PREP}\s+(?P<cat>[a-z]+(?: [a-z]+){{0,3}}?)$"),
    re.compile(rf"^(?:segna|segnami|annota|registra)\s+(?:che\s+)?(?:ho speso|ho pagato)\s+{_AMT}\s*(?:euro|eur)?\s+{_EXP_PREP}\s+(?P<cat>[a-z]+(?: [a-z]+){{0,3}}?)$"),
    re.compile(rf"^(?:{_WHEN_W}\s+)?ho fatto\s+(?P<cat>benzina|il pieno|la spesa|gasolio|carburante|rifornimento)\s+(?:per|da|di)\s+{_AMT}\s*(?:euro|eur)?(?:\s+{_WHEN_W})?$"),
    re.compile(rf"^(?:{_WHEN_W}\s+)?ho fatto\s+{_AMT}\s*(?:euro|eur)\s+di\s+(?P<cat>benzina|spesa|gasolio|carburante)(?:\s+{_WHEN_W})?$"),
]
_EXP_QUERY = re.compile(r"^(?:quanto ho speso|quanto abbiamo speso|quanti soldi ho speso|a quanto sono (?:le|arrivate le) (?:mie )?spese|riepilogo (?:delle )?spese|le mie spese|(?:fammi|dimmi) (?:il riepilogo delle|le) (?:mie )?spese|"
                        r"spese del mese|spese di questo mese|spese del mese scorso)\b(?:.{0,40})$")
_RATE_Q = re.compile(r"^(?:a quanto (?:sta|e|si cambia|e arrivato|e arrivata)|quanto (?:vale|sta|e)|com e (?:messo|messa|il cambio)|qual e il (?:cambio|tasso)|(?:il\s+)?(?:tasso di\s+)?cambio|dimmi il cambio|mi dici il cambio)\b")
_EXP_UNDO = re.compile(r"^(?:cancella|togli|elimina|rimuovi|annulla)\s+(?:l\s+)?ultima spesa$")

_LIST_REMOVE = re.compile(r"^(?P<v>togli|toglimi|rimuovi|rimuovimi|cancella|cancellami|elimina|eliminami|depenna|leva|levami|spunta|spuntami|barra|segna come preso|segna come presi|segna come fatto)\s+"
                          r"(?P<item>.+?)(?:\s+(?:dalla|dal|nella|sulla|dall|dalle|dai|alla)\s+(?:mia\s+)?(?:lista|elenco)(?:\s+(?P<which>della spesa|delle cose da fare|dei regali|delle cose|[a-z]+(?: [a-z]+){0,2}))?|\s+dalla spesa)?$")
_LIST_EMPTY = re.compile(r"^(?:svuota|svuotami|cancella tutta|azzera|pulisci)\s+(?:la\s+)?(?:mia\s+)?(?:lista|elenco)(?:\s+(?P<which>della spesa|delle cose da fare|dei regali|[a-z]+(?: [a-z]+){0,2}))?$")
_LIST_TICK_ONLY = re.compile(r"^(?:spunta|spuntami|segna come preso|segna come presi|barra)\s+(?P<item>(?:il|lo|la|i|gli|le|l|del|della|dei|delle)\s+[a-z]+(?:\s+(?:e|ed)\s+(?:il|lo|la|i|gli|le|l)?\s*[a-z]+)*)$")

_HABIT_VERB = r"(?:ricordami|ricordarmi|avvisami|avvertimi|fammi ricordare|mi ricordi|ripetimi)"
_HABIT_REPEAT = r"(?:ogni|tutti i|tutte le)\s+(?:\S+\s+)?(?:ore|ora|minuti|minuto|giorno|giorni|mattina|mattine|sera|sere|pomeriggio|pomeriggi|notte|settimana|lunedi|martedi|mercoledi|giovedi|venerdi|sabato|sabati|domenica|domeniche|mezz ora|mezzora|quarto d ora|giorni feriali|giorno feriale)\b|\b(?:dal lunedi al venerdi|nei giorni feriali|i giorni feriali)"
_HABIT_NEW = re.compile(rf"(?:^|\b){_HABIT_VERB}\b.*\b(?:{_HABIT_REPEAT})|^(?:{_HABIT_REPEAT})\b.*\b{_HABIT_VERB}\b")
_HABIT_LIST = re.compile(r"^(?:quali|che)\s+(?:abitudini|promemoria (?:ripetuti|fissi|quotidiani|che si ripetono))\s+(?:ho|mi hai messo|hai)$|^(?:le mie abitudini|cosa mi ricordi ogni giorno|cosa mi ricordi tutti i giorni)$")
_HABIT_STOP = re.compile(r"^(?:smetti di ricordarmi|non ricordarmi piu|non mi ricordare piu|basta ricordarmi|non ricordarmelo piu)\b\s*(?P<what>.*)$|"
                         r"^(?:togli|cancella|elimina|rimuovi|ferma|disattiva)\s+(?:l\s+)?(?:abitudine|il promemoria (?:ripetuto|fisso|quotidiano|di tutti i giorni))\s*(?P<what2>.*)$")
_HABIT_DONE = re.compile(r"^(?:ok\s+|ecco\s+|si\s+|gia\s+)?(?:fatto|fatta|l ho fatto|l ho fatta|l ho presa|l ho preso|le ho prese|li ho presi|presa|preso|prese|presi|ho bevuto|bevuto|bevuta|"
                         r"ho preso (?:la|il|le|i|l)\s+\w+(?:\s+\w+)?|ho fatto la pausa|fatta la pausa|ho fatto)$")

_GENTLE = re.compile(r"^(?:svegliami|sveglia|metti(?:mi)?\s+(?:una|la)\s+sveglia|imposta(?:mi)?\s+(?:una|la)\s+sveglia|programma\s+(?:una|la)\s+sveglia)\b.*\b(?:dolcemente|piano piano|pian piano|con calma|gentile|delicata|delicatamente|"
                     r"con la musica|con musica|con una canzone|con della musica|in modo dolce|senza fretta|soft|graduale|gradualmente)\b|^sveglia\s+(?:gentile|dolce|con la musica)\b")
_GENTLE_CANCEL = re.compile(r"^(?:annulla|cancella|togli|elimina)\s+(?:la\s+)?sveglia\s+(?:gentile|dolce|con la musica)$")

_VOICE = [
    (re.compile(r"^(?:parla|parlami)\s+(?:un po\s+|un pochino\s+|un filo\s+)?piu piano(?:\s+per favore)?$"), "lento?"),           # «piu' piano»: piu' lenta o piu' bassa? (si fa lenta, e lo si dice)
    (re.compile(r"^(?:parla|parlami|parlare|leggi|leggimi|dimmelo|dillo|di|rispondi|vai|sii)\s+(?:un po\s+|un pochino\s+|un filo\s+)?(?:piu\s+)?(?:lentamente|lento|lenta|piano|adagio|con calma)(?:\s+per favore)?$"
                r"|^(?:rallenta|rallenta un po|piu lentamente|parli troppo veloce|parli troppo in fretta)$|^(?:rallenta|parla)\s+.*\b(?:piu piano|piu lentamente)$"), "lento"),
    (re.compile(r"^(?:parla|parlami|parlare|leggi|leggimi|dimmelo|dillo|di|rispondi|vai|sii)\s+(?:un po\s+|un pochino\s+|un filo\s+)?(?:piu\s+)?(?:veloce|velocemente|in fretta|rapidamente|rapida|spedita)(?:\s+per favore)?$"
                r"|^(?:accelera|velocizzati|sbrigati a parlare|piu veloce|parli troppo piano|parli troppo lentamente|vai troppo piano|vai troppo lenta)$"), "veloce"),
    (re.compile(r"^(?:parla|parlami|rispondi)\s+(?:a voce bassa|sottovoce|piu sottovoce|piano piano|con la voce bassa|a bassa voce)$|^(?:abbassa la voce|abbassa la tua voce|sottovoce|parla piu basso|voce piu bassa|parli troppo forte)$"), "piano"),
    (re.compile(r"^(?:parla|torna a parlare)\s+(?:normale|normalmente|come prima|come sempre)$|^(?:velocita normale|voce normale|torna alla voce normale|torna normale)$"), "normale"),
]


def _num_it(s: str | None) -> int | None:
    if not s:
        return None
    from .tools import it_number
    return int(s) if s.isdigit() else it_number(s)


def _light(raw: str) -> str:
    """Come normalize ma tiene i decimali («12,50» -> «12.50») e i simboli delle valute diventano parole."""
    s = raw.replace("€", " euro ").replace("’", "'")
    s = re.sub(r"(?<=\d)[.,](?=\d{1,2}\b)", "§", s)
    return re.sub(r"\s+", " ", normalize(s.replace("§", "SEPDOT")).replace("sepdot", ".")).strip()


def _amount_it(a: str) -> float | None:
    if re.fullmatch(r"\d+(?:\.\d{1,2})?", a):
        return float(a)
    from .everyday import num
    if " e " in a:                                                                   # «dodici e cinquanta»
        x, _, y = a.partition(" e ")
        nx, ny = num(x), num(y)
        if nx is not None and ny is not None and ny < 100:
            return nx + ny / 100
        return None
    return num(a)


def detect_it(raw: str, t: str, orig: str = "") -> ToolCall | None:
    t = re.sub(r"\s+", " ", t).strip()
    if not t:
        return None
    from . import intent_memo                                                       # memoria (blocco 2): posti, compleanni, diario, ricordi, privata, preferenze, parole
    hit = intent_memo.detect_it(raw, t)
    if hit is not None:
        return hit
    from . import intent_mac                                                        # il Mac (blocco 4): Impostazioni, posta, appunti, «premi X», «sposta…», «fammelo vedere»…
    hit = intent_mac.early_it(raw, t)
    if hit is not None:
        return hit
    from . import intent_sapere                                                     # blocco 5: notizie per argomento, radio, podcast
    hit = intent_sapere.early_it(raw, t, orig)
    if hit is not None:
        return hit
    # ---- cronometro (GIORNO-01): con una durata e' un timer, e lo decidono le regole di sempre
    if "cronometr" in t or t in ("giro", "parziale", "nuovo giro", "tempo parziale", "quanto tempo e passato", "quanto e passato", "quanto tempo e trascorso") or t.startswith(("segna un giro", "segna il giro", "segna un parziale", "segna il parziale", "dammi il parziale", "conta il tempo", "misura il tempo", "misurami il tempo")):
        from .tools import parse_duration
        if "cronometr" in t and parse_duration(t):
            return None
        for rx, act in ((_SW_STOP, "stop"), (_SW_RESET, "azzera"), (_SW_STATUS, "stato"), (_SW_LAP, "giro"), (_SW_START, "start")):
            if rx.match(t):
                return ToolCall("CRONOMETRO", act)
    # ---- pomodoro (GIORNO-02): mai «metti il pomodoro nel sugo»
    if re.search(r"\b(?:pomodor[oi]|concentrazione|focus|pausa|giro|sessione di studio|si riparte)\b", t):
        m = next((x for x in (rx.match(t) for rx in _POMO_START) if x), None)
        if m:
            gd = m.groupdict()
            if re.match(r"^(?:metti|mettimi|fai|fammi)\s+(?:un\s+|il\s+|la\s+|lo\s+)?pomodoro\b", t) and not (gd.get("w") or "timer" in t):
                return None                                                          # «metti il pomodoro»: in cucina
            w, b, r = _num_it(gd.get("w")), _num_it(gd.get("b")), _num_it(gd.get("r"))
            return ToolCall("POMODORO", f"start|{w or ''}|{b or ''}|{r or ''}")
        if _POMO_STOP.match(t):
            return ToolCall("POMODORO", "stop")
        if _POMO_STATUS.match(t):
            return ToolCall("POMODORO", "stato")
        if _POMO_SKIP.match(t):
            return ToolCall("POMODORO", "salta")
    # ---- spese (GIORNO-11)
    if re.search(r"\b(?:speso|spesi|pagato|pagati|spesa|spese|benzina|pieno)\b", t):
        lt = _light(raw)
        for rx in _EXP_ADD:
            m = rx.match(lt)
            if m:
                amt = _amount_it(m.group("amt"))
                cat = m.group("cat")
                if amt is None or re.match(r"^(?:cui|che|quello|quella|questo|questa|niente|nulla|tutto|troppo)\b", cat):
                    return None
                ago = 2 if re.search(r"\b(?:l altro ieri|altroieri)\b", lt) else 1 if re.search(r"\bieri\b", lt) else 0
                return ToolCall("SPESE", f"add;{amt:.2f};{cat}" + (f";{ago}" if ago else ""))
        if _EXP_UNDO.match(t):
            return ToolCall("SPESE", "undo;")
        if _EXP_QUERY.match(t):
            return ToolCall("SPESE", f"query;{t}")
    # ---- «a quanto sta il dollaro?» (GIORNO-14): senza importo, le regole di prima lo lasciavano al chatbot (che inventerebbe il cambio)
    if _RATE_Q.match(t):
        from . import cambi
        if cambi.supported(raw):
            return ToolCall("CAMBIO", raw) if cambi.parse(raw) is not None else ToolCall("CERCA", t)    # «quanto vale l'oro in euro»: un prezzo di oggi si cerca
    # ---- togliere dalle liste (GIORNO-05)
    m = _LIST_EMPTY.match(t)
    if m:
        return ToolCall("LISTA_TOGLI", f"svuota;{m.group('which') or ''};")
    if re.search(r"\b(?:lista|elenco|spesa)\b", t) or _LIST_TICK_ONLY.match(t):
        m = _LIST_REMOVE.match(t)
        if m and (re.search(r"\b(?:lista|elenco|spesa)\b", t) or m.group("v").startswith(("spunta", "barra", "segna"))):
            item = m.group("item").strip()
            if not re.search(r"\b(?:file|cartella|documento|promemoria|evento|calendario|timer|sveglia|abitudine)\b", item):
                which = (m.group("which") or "").strip()
                if not which and re.search(r"\bdalla spesa$", t):
                    which = "della spesa"
                act = "spunta" if m.group("v").startswith(("spunta", "barra", "segna")) else "togli"
                item = _raw_span(raw, item)
                return ToolCall("LISTA_TOGLI", f"{act};{which};{item.replace(';', ',')}")
    # ---- abitudini e medicine (GIORNO-12)
    if _HABIT_LIST.match(t):
        return ToolCall("ABITUDINE", "lista;")
    m = _HABIT_STOP.match(t)
    if m:
        return ToolCall("ABITUDINE", f"togli;{(m.group('what') or m.group('what2') or '').strip()}")
    if _HABIT_NEW.search(t) and not re.search(r"\b(?:ogni tanto|ogni volta|ogni cosa|ogni giorno che passa|tutti i giorni che)\b", t):
        return ToolCall("ABITUDINE", "nuova;" + raw.replace(";", ","))
    if _HABIT_DONE.match(t):
        return ToolCall("ABITUDINE", "fatto;" + t)
    # ---- sveglia gentile (GIORNO-13)
    if _GENTLE_CANCEL.match(t):
        return ToolCall("SVEGLIA_GENTILE", "annulla")
    if _GENTLE.match(t):
        return ToolCall("SVEGLIA_GENTILE", raw.replace("|", " "))
    # ---- velocità e volume della voce (VOCE-03, VOCE-04)
    for rx, act in _VOICE:
        if rx.match(t):
            return ToolCall("VOCE", act)
    return None


def _raw_span(raw: str, norm_piece: str) -> str:
    """Il pezzo com'era detto (con maiuscole e accenti), se lo si ritrova; altrimenti quello normalizzato."""
    words = norm_piece.split()
    if not words:
        return norm_piece
    toks = re.findall(r"[\wÀ-ÿ']+", raw)
    nt = [normalize(x) for x in toks]
    for i in range(len(nt)):
        if nt[i:i + len(words)] == words:
            return " ".join(toks[i:i + len(words)])
    return norm_piece


# --------------------------------------------------------------------------------------- inglese
_N_EN = r"(?:\d+|a|an|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|fifteen|twenty|twenty five|thirty|forty|forty five|fifty|sixty|ninety)"
_SW_START_EN = re.compile(r"^(?:start|begin|run|use|set|turn on|launch|resume|restart)\s+(?:a\s+|the\s+|my\s+)?stopwatch$|^stopwatch$|^(?:time me|start timing|start timing me|time this|start the clock)$")
_SW_STOP_EN = re.compile(r"^(?:stop|pause|halt|end)\s+(?:the\s+|my\s+)?stopwatch$|^stopwatch\s+stop$|^stop timing(?: me)?$|^stop the clock$")
_SW_STATUS_EN = re.compile(r"^(?:what s|what is|how much is)\s+(?:on\s+)?the stopwatch(?: at| on| showing)?$|^how long has it been$|^how much time has passed$|^how long (?:have i been going|has the stopwatch been running)$|^stopwatch time$")
_SW_RESET_EN = re.compile(r"^(?:reset|clear|zero)\s+(?:the\s+|my\s+)?stopwatch$")
_SW_LAP_EN = re.compile(r"^(?:lap|split|mark (?:a |the )?lap|new lap|lap time|split time)$")
_POMO_START_EN = re.compile(rf"^(?:start|begin|set|run|do|let s do|let s start|use)\s+(?:a\s+|the\s+|my\s+)?(?:pomodoro|pomodoro timer|pomodoro session|focus session|pomodoro technique)"
                            rf"(?:\s+(?:of|for)\s+(?P<w>{_N_EN})\s+minutes?)?(?:\s+(?:and|with)\s+(?:a\s+)?(?P<b>{_N_EN})\s+minutes?\s+break)?$|^pomodoro(?: timer)?$|^(?:start|begin|do|let s do)\s+(?P<r>{_N_EN})\s+pomodoros$")
_POMO_STOP_EN = re.compile(r"^(?:stop|end|cancel|quit|finish)\s+(?:the\s+|my\s+)?(?:pomodoro|pomodoro timer|focus session)$")
_POMO_STATUS_EN = re.compile(r"^(?:how long (?:is )?left (?:on|in) (?:the |my )?(?:pomodoro|focus session)|which round am i on|what round is it|how long until (?:the|my) break|when is (?:the|my) break|how long until we start again)$")
_POMO_SKIP_EN = re.compile(r"^(?:skip|no)\s+(?:the\s+)?break$")
_EXP_ADD_EN = [
    re.compile(r"^(?:(?:today|yesterday|this morning)\s+)?i (?:spent|paid)\s+(?:€\s*|euro\s+)?(?P<amt>\d+(?:\.\d{1,2})?|[a-z]+)\s*(?:euros?|eur|bucks)?\s+(?:on|for|at)\s+(?P<cat>[a-z]+(?: [a-z]+){0,3}?)(?:\s+(?:today|yesterday))?$"),
    re.compile(r"^(?:log|add|note|record)\s+(?:an?\s+)?(?:expense|spending)\s+(?:of\s+)?(?:€\s*|euro\s+)?(?P<amt>\d+(?:\.\d{1,2})?|[a-z]+)\s*(?:euros?|eur)?\s+(?:on|for)\s+(?P<cat>[a-z]+(?: [a-z]+){0,3}?)$"),
]
_EXP_QUERY_EN = re.compile(r"^(?:how much (?:have i|did i|i ve) spent|how much money (?:have i|did i) spend|my expenses|expenses (?:this|last) month|(?:give me|tell me) (?:my|the) expenses)\b(?:.{0,40})$")
_RATE_Q_EN = re.compile(r"^(?:what s|what is|how s|how is|how much is)\s+(?:the\s+)?(?:exchange rate|rate|dollar|pound|franc|yen|yuan|euro)\b|^(?:exchange rate|euro to|dollar to)\b"
                        r"|^how much is\s+(?:an?\s+)?\w+(?:\s+\w+)?\s+(?:worth\s+)?in\s+(?:euros?|dollars?|pounds?)$")
_EXP_UNDO_EN = re.compile(r"^(?:delete|remove|undo|cancel)\s+(?:the\s+)?last expense$")
_LIST_REMOVE_EN = re.compile(r"^(?P<v>remove|delete|take|cross|strike|tick|check|scratch)\s+(?P<item>.+?)\s+(?:off|from|out of)\s+(?:the |my )?(?P<which>[a-z]+(?: [a-z]+){0,2}\s+)?(?:list|shopping)$|^(?P<v2>tick off|cross off|check off)\s+(?P<item2>.+?)$")
_LIST_EMPTY_EN = re.compile(r"^(?:empty|clear|wipe)\s+(?:the\s+|my\s+)?(?P<which>[a-z]+(?: [a-z]+){0,2}\s+)?list$")
_HABIT_NEW_EN = re.compile(r"\b(?:remind me|nudge me|ping me)\b.*\b(?:every|each|daily|hourly|on weekdays)\b|^(?:every|each)\s+.*\bremind me\b")
_HABIT_LIST_EN = re.compile(r"^(?:what|which)\s+(?:habits|repeating reminders|daily reminders|recurring reminders)\s+(?:do i have|have i got|are there)$|^my (?:habits|recurring reminders)$")
_HABIT_STOP_EN = re.compile(r"^(?:stop reminding me|don t remind me|do not remind me|no more reminders)\s*(?:to|about|of)?\s*(?P<what>.*)$|^(?:remove|delete|cancel|stop)\s+(?:the\s+)?(?:habit|recurring reminder|daily reminder)\s*(?:to|about|for|of)?\s*(?P<what2>.*)$")
_HABIT_DONE_EN = re.compile(r"^(?:ok\s+|okay\s+|yes\s+)?(?:done|did it|i did it|taken|took it|i took it|i ve taken it|i have taken it|drank it|i drank it|finished|i took (?:my|the)\s+\w+(?:\s+\w+)?)$")
_GENTLE_EN = re.compile(r"^(?:wake me|wake me up|set (?:a|an|my) (?:gentle |soft )?alarm)\b.*\b(?:gently|softly|slowly|with music|with a song|with some music|gentle|soft|gradually)\b|^(?:gentle|soft) alarm\b")
_GENTLE_CANCEL_EN = re.compile(r"^(?:cancel|remove|delete|turn off)\s+(?:the\s+|my\s+)?(?:gentle|soft|music)\s+alarm$")
_VOICE_EN = [
    (re.compile(r"^(?:talk|speak|go|read|say it)\s+(?:a (?:bit|little)\s+|slightly\s+)?(?:more\s+)?(?:slowly|slower)(?:\s+please)?$|^(?:slow down|talk slower|speak slower|you talk too fast|you re talking too fast|you speak too fast)$"), "lento"),
    (re.compile(r"^(?:talk|speak|go|read|say it)\s+(?:a (?:bit|little)\s+|slightly\s+)?(?:more\s+)?(?:quickly|faster|quicker)(?:\s+please)?$|^(?:speed up|talk faster|speak faster|you talk too slowly|you re talking too slowly)$"), "veloce"),
    (re.compile(r"^(?:talk|speak)\s+(?:more\s+)?(?:quietly|softly|in a whisper|lower)$|^(?:whisper|lower your voice|keep your voice down|you re too loud|you are too loud)$"), "piano"),
    (re.compile(r"^(?:talk|speak)\s+(?:normally|like before|as usual)$|^(?:normal (?:speed|voice)|back to (?:your )?normal voice)$"), "normale"),
]


def _num_en(s: str | None) -> int | None:
    if not s:
        return None
    if s.isdigit():
        return int(s)
    from .everyday_en import number_en
    return number_en(s)


def detect_en(raw: str, t: str, orig: str = "") -> ToolCall | None:
    t = re.sub(r"\s+", " ", t).strip()
    if not t:
        return None
    from . import intent_memo
    hit = intent_memo.detect_en(raw, t)
    if hit is not None:
        return hit
    from . import intent_mac
    hit = intent_mac.early_en(raw, t)
    if hit is not None:
        return hit
    from . import intent_sapere
    hit = intent_sapere.early_en(raw, t, orig)
    if hit is not None:
        return hit
    if "stopwatch" in t or t in ("lap", "split", "new lap", "lap time", "split time", "how long has it been", "how much time has passed", "time me", "start timing", "stop timing") or t.startswith(("mark a lap", "mark the lap", "start the clock", "stop the clock")):
        from .tools import parse_duration
        if "stopwatch" in t and parse_duration(t):
            return None
        for rx, act in ((_SW_STOP_EN, "stop"), (_SW_RESET_EN, "azzera"), (_SW_STATUS_EN, "stato"), (_SW_LAP_EN, "giro"), (_SW_START_EN, "start")):
            if rx.match(t):
                return ToolCall("CRONOMETRO", act)
    if re.search(r"\b(?:pomodoros?|focus session|break|round)\b", t):
        m = _POMO_START_EN.match(t)
        if m:
            gd = m.groupdict()
            w, b, r = _num_en(gd.get("w")), _num_en(gd.get("b")), _num_en(gd.get("r"))
            return ToolCall("POMODORO", f"start|{w or ''}|{b or ''}|{r or ''}")
        if _POMO_STOP_EN.match(t):
            return ToolCall("POMODORO", "stop")
        if _POMO_STATUS_EN.match(t):
            return ToolCall("POMODORO", "stato")
        if _POMO_SKIP_EN.match(t):
            return ToolCall("POMODORO", "salta")
    if re.search(r"\b(?:spent|paid|expenses?|spending)\b", t):
        lt = _light(raw)
        for rx in _EXP_ADD_EN:
            m = rx.match(lt)
            if m:
                amt = float(m.group("amt")) if re.fullmatch(r"\d+(?:\.\d{1,2})?", m.group("amt")) else _num_en(m.group("amt"))
                cat = m.group("cat")
                if amt is None or re.match(r"^(?:it|that|this|nothing|everything|too)\b", cat):
                    return None
                ago = 1 if re.search(r"\byesterday\b", lt) else 0
                return ToolCall("SPESE", f"add;{float(amt):.2f};{cat}" + (f";{ago}" if ago else ""))
        if _EXP_UNDO_EN.match(t):
            return ToolCall("SPESE", "undo;")
        if _EXP_QUERY_EN.match(t):
            return ToolCall("SPESE", f"query;{t}")
    if _RATE_Q_EN.match(t):
        from . import cambi
        if cambi.supported(raw):
            return ToolCall("CAMBIO", raw) if cambi.parse(raw) is not None else ToolCall("CERCA", t)
    m = _LIST_EMPTY_EN.match(t)
    if m:
        return ToolCall("LISTA_TOGLI", f"svuota;{(m.group('which') or '').strip()};")
    m = _LIST_REMOVE_EN.match(t)
    if m:
        item = (m.group("item") or m.group("item2") or "").strip()
        verb = m.group("v") or m.group("v2") or ""
        if item and not re.search(r"\b(?:file|folder|document|reminder|event|calendar|timer|alarm|habit)\b", item):
            act = "spunta" if verb.startswith(("tick", "check", "cross", "strike")) else "togli"
            which = (m.group("which") or "").strip() if m.group("which") else ""
            return ToolCall("LISTA_TOGLI", f"{act};{which};{_raw_span(raw, item).replace(';', ',')}")
    if _HABIT_LIST_EN.match(t):
        return ToolCall("ABITUDINE", "lista;")
    m = _HABIT_STOP_EN.match(t)
    if m:
        return ToolCall("ABITUDINE", f"togli;{(m.group('what') or m.group('what2') or '').strip()}")
    if _HABIT_NEW_EN.search(t) and not re.search(r"\b(?:every now and then|every time|every once in a while|everything)\b", t):
        return ToolCall("ABITUDINE", "nuova;" + raw.replace(";", ","))
    if _HABIT_DONE_EN.match(t):
        return ToolCall("ABITUDINE", "fatto;" + t)
    if _GENTLE_CANCEL_EN.match(t):
        return ToolCall("SVEGLIA_GENTILE", "annulla")
    if _GENTLE_EN.match(t):
        return ToolCall("SVEGLIA_GENTILE", raw.replace("|", " "))
    for rx, act in _VOICE_EN:
        if rx.match(t):
            return ToolCall("VOCE", act)
    return None


# --------------------------------------------------------------------------------------- le cose che prima erano «non so farlo»
_SLOW = re.compile(r"\b(?:lent\w*|adagio|piano|con calma|rallenta\w*|slow\w*)\b")


def from_no_so(kind: str, t: str, raw: str, en: bool = False) -> ToolCall | None:
    """Le frasi che le regole di prima riconoscevano come «non lo so fare» e che ora Aria sa fare: cronometro, velocita' della voce, togliere dalle liste,
    e (blocco 4, intent_mac) telefonare, scrivere, la posta, la casa, stampare, le Impostazioni, chiudere le app."""
    from . import intent_mac
    hit = (intent_mac.from_no_so_en if en else intent_mac.from_no_so_it)(kind, t, raw)
    if hit is not None:
        return hit
    if kind == "stopwatch":
        from .tools import parse_duration
        if parse_duration(t):                                                        # «fai partire il cronometro per dieci minuti» e' un timer
            return ToolCall("TIMER", t)
        return ToolCall("CRONOMETRO", "start")
    if kind == "speed":
        return ToolCall("VOCE", "lento" if _SLOW.search(t) else "veloce")
    if kind == "listremove":
        if en:
            m = re.match(r"^(?P<v>\w+)\s+(?P<item>.+?)\s+(?:off|from|out of)\s+(?:the |my )?(?P<which>[a-z]+(?: [a-z]+){0,2}\s+)?(?:list|shopping|groceries)\b", t)
            if not m:
                return None
            act = "spunta" if m.group("v") in ("tick", "check", "cross", "strike") else "togli"
            return ToolCall("LISTA_TOGLI", f"{act};{(m.group('which') or '').strip()};{_raw_span(raw, m.group('item'))}")
        m = re.match(r"^(?P<v>\w+)\s+(?P<item>.+?)\s+(?:dalla|dal|nella|sulla|dall|dalle)\s+(?:mia\s+)?(?P<kind>lista|spesa|elenco)\b(?:\s+(?P<which>.+))?$", t)
        if not m:
            return None
        which = "della spesa" if m.group("kind") == "spesa" else (m.group("which") or "").strip()
        act = "spunta" if m.group("v").startswith(("spunta", "barra")) else "togli"
        return ToolCall("LISTA_TOGLI", f"{act};{which};{_raw_span(raw, m.group('item'))}")
    return None
