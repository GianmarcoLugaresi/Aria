"""Le frasi del blocco 5 che vanno in rete (notizie, radio, podcast), in italiano e in inglese.

Schemi ancorati (inizio e fine frase) e, nel dubbio, None. Le chiama intent_plus.detect_it/detect_en dopo quelle del Mac e prima delle regole di
sempre, che mandavano «notizie su X» alla ricerca web e «metti Radio 2» o «metti l'ultima puntata di X» alla musica. Restano alla ricerca web
le frasi con «cerca» («cerca notizie di oggi», «cerca su internet le ultime notizie sul clima»): l'utente ha chiesto una ricerca.
`t` e' il testo normalizzato (minuscolo, senza accenti e punteggiatura); `raw` quello detto (con maiuscole e cifre): i nomi si prendono da li'.
"""
from __future__ import annotations

import re

from .intent_mac import _span
from .textutil import ToolCall, normalize

# ======================================================================================= ITALIANO
_PREP_IT = r"(?:su|sul|sulla|sullo|sui|sugli|sulle|sull|riguardo a|riguardo al|riguardo alla|riguardo allo|riguardo all|riguardo ai|riguardo agli|riguardo alle|di|del|della|dello|dei|degli|delle|dell)"
_ASK_IT = r"(?:(?:dammi|dimmi|leggimi|fammi sentire|raccontami|mi dici|mi dai|mi leggi|quali sono|ecco|ci sono|che)\s+)?"
_NEWS_GEN_IT = re.compile(r"^(?:(?:dammi|dimmi|leggimi|fammi sentire|raccontami|mi dici|mi dai|mi leggi|quali sono)\s+)?(?:le\s+)?(?:ultime\s+)?(?:notizie|news)"
                          r"(?:\s+(?:di oggi|del giorno|di stamattina|di stamani|di stasera|di adesso|principali|piu importanti|in breve))?$"
                          r"|^(?:che|quali)\s+notizie\s+ci\s+sono(?:\s+oggi)?$"
                          r"|^(?:cosa|che cosa)\s+(?:dicono\s+i\s+giornali|dice\s+il\s+telegiornale|c\s+e\s+(?:nei\s+giornali|sui\s+giornali|nelle\s+notizie|al\s+telegiornale))(?:\s+oggi)?$")
_NEWS_TOP_IT = re.compile(rf"^{_ASK_IT}(?:le\s+)?(?:ultime\s+)?(?:notizie|news|novita)\s+(?:ci\s+sono\s+)?{_PREP_IT}\s+(?P<q>.+)$"
                          rf"|^(?:cosa|che cosa)\s+c\s+e\s+di\s+nuovo\s+{_PREP_IT}\s+(?P<q2>.+)$"
                          r"|^(?:aggiornami|tienimi aggiornato|tienimi aggiornata)\s+(?:su|sul|sulla|sullo|sui|sugli|sulle|sull)\s+(?P<q3>.+)$")
_WHEN_IT = re.compile(r"^(?:oggi|ieri|stamattina|stamani|stasera|adesso|ora|questa settimana|settimana|giornata|giorno|mattina|sera|mondo|nel mondo|italia|in italia)$")
_PERSONAL_IT = re.compile(r"^(?:di\s+)?(?:me|te|noi|voi|lui|lei|loro|mio|mia|miei|mie|tuo|tua|tuoi|tue|nostro|nostra|nostri|nostre|vostro|vostra|suo|sua|suoi|sue|questo|questa|quello|quella|cio|niente|nulla)\b")

_RADIO_VERB_IT = (r"(?:metti|mettimi|mi metti|puoi mettere|metteresti|accendi|accendimi|fammi sentire|fammi ascoltare|ascoltiamo|sintonizzati su|vai su|fai partire|"
                  r"voglio sentire|voglio ascoltare|vorrei sentire|vorrei ascoltare)")
_RADIO_IT = re.compile(rf"^{_RADIO_VERB_IT}\s+(?:la\s+|una\s+|un\s+po\s+di\s+)?(?P<s>(?:rai\s+)?radio(?:\s+\S+){{0,3}}|radio(?:uno|due|tre)|\S+(?:\s+\S+)?\s+radio"
                       r"|rtl(?:\s+102(?:\s+5)?)?|m2o|r101|isoradio|radiofreccia|radio24|kiss kiss|deejay)$")
_RADIO_STOP_IT = re.compile(r"^(?:ferma|fermami|spegni|spegnimi|togli|stoppa|chiudi|metti in pausa|pausa|basta con)\s+(?:la\s+)?radio$|^(?:la\s+)?radio\s+(?:in pausa|spenta)$")

_POD_VERB_IT = (r"(?:metti|mettimi|mi metti|puoi mettere|metteresti|fammi sentire|fammi ascoltare|ascoltiamo|fai partire|riproduci|"
                r"voglio sentire|voglio ascoltare|vorrei sentire|vorrei ascoltare)")
_PREP_DI = r"(?P<p>di|del|della|dello|dei|degli|delle|dell)"
_POD_LAST_IT = re.compile(rf"^{_POD_VERB_IT}\s+(?:l\s+)?(?:ultima|ultimo|nuova|nuovo)\s+(?:puntata|episodio)\s+{_PREP_DI}\s+(?P<q>.+)$")
_POD_SHOW_IT = re.compile(rf"^{_POD_VERB_IT}\s+(?:il\s+|un\s+)?podcast(?:\s+{_PREP_DI})?\s+(?P<q>.+)$")
_POD_RESUME_IT = re.compile(r"^(?:riprendi|continua|fai ripartire|rimetti|riparti con)\s+(?:a\s+sentire\s+|ad\s+ascoltare\s+)?(?:il\s+|l\s+|la\s+)?(?:podcast|puntata|episodio)"
                            r"(?:\s+(?P<p>di|del|della|dello|dei|degli|delle|dell)\s+(?P<q>.+))?$")
_POD_STOP_IT = re.compile(r"^(?:ferma|fermami|spegni|togli|stoppa|metti in pausa|pausa|basta con)\s+(?:il\s+|la\s+|l\s+)?(?:podcast|puntata|episodio)$|^(?:il\s+)?podcast\s+in\s+pausa$")
_ART_OF = {"di": "", "del": "il ", "della": "la ", "dello": "lo ", "dei": "i ", "degli": "gli ", "delle": "le ", "dell": "l'"}


# ---- metronomo e nota (SAPERE-09)
_BEATS = {"due": "2", "tre": "3", "quattro": "4", "sei": "6", "2": "2", "3": "3", "4": "4", "6": "6", "two": "2", "three": "3", "four": "4", "six": "6"}
_METRO_IT = re.compile(r"^(?:(?:metti|mettimi|accendi|avvia|fai partire|fammi|dammi|voglio|vorrei|mi metti|puoi mettere|attiva)\s+)?(?:il\s+|un\s+)?metronomo"
                       r"(?:\s+(?:a|al|da|di|con)\s+(?P<n>\d{2,3}|[a-z]+))?(?:\s+(?:battiti|bpm|battute)(?:\s+al\s+minuto)?)?"
                       r"(?:\s+in\s+(?P<b>due|tre|quattro|sei|2|3|4|6)(?:\s+(?:quarti|ottavi))?)?$")
_METRO_STOP_IT = re.compile(r"^(?:ferma|fermami|spegni|togli|stoppa|basta con|chiudi|metti in pausa)\s+(?:il\s+)?metronomo$|^(?:il\s+)?metronomo\s+(?:stop|spento|basta)$")
_METRO_RESUME_IT = re.compile(r"^(?:riprendi|rimetti|riaccendi|fai ripartire|riavvia)\s+(?:il\s+)?metronomo$")
_METRO_FASTER_IT = re.compile(r"^(?:(?:metti|fai)\s+)?(?:il\s+)?metronomo\s+(?:(?:un\s+po|un\s+pochino)\s+)?piu\s+(?P<d>veloce|svelto|rapido|lento)$"
                              r"|^(?:(?:un\s+po|un\s+pochino)\s+)?piu\s+(?P<d2>veloce|svelto|rapido|lento)\s+(?:il\s+)?metronomo$")
_NOTE_IT = re.compile(r"^(?:dammi|suonami|suona|fammi sentire|fammi|mi dai|mi fai sentire|puoi darmi|puoi suonarmi)\s+(?:il|lo|un|una|l)\s+"
                      r"(?P<n>(?:do|re|mi|fa|sol|la|si)(?:\s+(?:diesis|bemolle))?(?:\s+(?:basso|grave|alto|acuto|cantino|centrale))?)"
                      r"(?:\s+(?:per accordare|per accordarmi|di riferimento|per accordare la chitarra|a 440))?$")
_METRO_EN = re.compile(r"^(?:(?:start|put on|turn on|give me|set|play|i need)\s+)?(?:a\s+|the\s+)?metronome(?:\s+(?:at|to|on)\s+(?P<n>\d{2,3}|[a-z]+(?:\s+[a-z]+)?))?"
                       r"(?:\s+(?:bpm|beats per minute|beats a minute|beats))?(?:\s+in\s+(?P<b>two|three|four|six|2|3|4|6)(?:\s+four)?)?$")
_METRO_STOP_EN = re.compile(r"^(?:turn off|switch off|pause|kill)\s+(?:the\s+)?metronome$|^(?:the\s+)?metronome\s+off$")
_METRO_RESUME_EN = re.compile(r"^(?:resume|restart|turn on again)\s+(?:the\s+)?metronome$")
_NOTE_EN = re.compile(r"^(?:give me|play|play me|sound|i need)\s+(?:an?\s+|the\s+)?(?P<n>(?:(?:low|high|middle)\s+)?[a-g](?:\s+(?:sharp|flat))?)(?:\s+note)?(?:\s+to tune(?:\s+to)?)?$")
# subito dopo che una conversazione ha fermato il metronomo (90 s): «più veloce», «a 100», «riprendi» sono per lui (altrimenti «più veloce» e' la voce)
_FOLLOW_IT = re.compile(r"^(?:(?:un\s+po|un\s+pochino|ancora|ancora un po)\s+)?piu\s+(?P<f>veloce|svelto|rapido)$|^(?P<f2>accelera)$"
                        r"|^(?:(?:un\s+po|un\s+pochino|ancora|ancora un po)\s+)?piu\s+(?P<s>lento)$|^(?P<s2>rallenta)$"
                        r"|^(?P<r>riprendi|continua|vai|riparti|rimettilo|ok vai|vai pure|rimetti il metronomo)$"
                        r"|^(?:(?:mettilo|portalo|fallo)\s+)?(?:a\s+)?(?P<n>\d{2,3})(?:\s+(?:battiti|bpm))?$")
_FOLLOW_EN = re.compile(r"^(?:(?:a\s+bit|a\s+little|bit)\s+)?(?P<f>faster)$|^(?P<f2>speed up)$|^(?:(?:a\s+bit|a\s+little|bit)\s+)?(?P<s>slower)$|^(?P<s2>slow down)$"
                        r"|^(?P<r>resume|continue|go on|go ahead|start again|keep going)$|^(?:(?:set it|make it|put it)\s+)?(?:at\s+|to\s+)?(?P<n>\d{2,3})(?:\s+(?:bpm|beats))?$")


def is_complete(text: str) -> bool:
    """«dammi il la», «give me an A» finiscono con una nota che sembra un articolo lasciato a meta': sono gia' frasi intere (non si aspetta il seguito)."""
    from .i18n import is_en
    from .textutil import normalize
    return bool((_NOTE_EN if is_en() else _NOTE_IT).match(normalize(text)))


def metro_followup(text: str) -> ToolCall | None:
    """Le frasi per il metronomo appena fermato da una conversazione: «più veloce», «più lento», «riprendi», «a 100» (EN «faster», «resume»…)."""
    from .i18n import is_en
    from .textutil import normalize
    t = normalize(text)
    m = (_FOLLOW_EN if is_en() else _FOLLOW_IT).match(t)
    if not m:
        return None
    if m.group("f") or m.group("f2"):
        return ToolCall("METRONOMO", "piu|")
    if m.group("s") or m.group("s2"):
        return ToolCall("METRONOMO", "meno|")
    if m.group("r"):
        return ToolCall("METRONOMO", "riprendi|")
    if not 30 <= int(m.group("n")) <= 240:
        return None                                                    # («400», «999»: un numero fuori dal metronomo non e' per lui)
    return ToolCall("METRONOMO", f"start|{m.group('n')}|")


def _said(raw: str, words: str) -> str:
    s = _span(raw, words).strip(" .,;:!?«»\"'")
    return re.sub(r"^(?:sull|dell|nell|all|dall|coll|sul|l|un|d)['’]\s*", "", s, flags=re.I)   # «sull'intelligenza artificiale» -> «intelligenza artificiale»


def _with_article(p: str | None, name: str) -> str:
    """«del Post» -> «il Post», «della Zanzara» -> «la Zanzara» (cosi' Aria potra' dire «l'ultima puntata del Post»)."""
    art = _ART_OF.get(p or "di", "")
    if art == "l'":
        return "l'" + name
    return art + name

# ======================================================================================= laboratorio canzoni (SAPERE-08)
# Il verso, la parola o il titolo si prendono dal testo DETTO (orig): canonical() toglie in fondo «grazie», «per favore» e anche «aria», e
# «il tuo profumo nell'aria» perderebbe l'ultima parola; i dettagli (accenti, apostrofi) contano per le sillabe e le rime.
_SONG_HINT = re.compile(r"\b(?:sillab\w*|rim[ae]|ritornello|canzone|verso|strofa|version[ei]|syllables?|rhym\w*|chorus|song|line|verse|versions?)\b")
_QTY_IT = r"(?:(?:qualche|delle|alcune|le|una|un paio di|due|tre|cinque|dieci|altre)\s+)?"
_ASKV_IT = (r"(?:(?:dammi|dimmi|trovami|cercami|suggeriscimi|elencami|mi dai|mi dici|mi trovi|mi suggerisci|puoi darmi|puoi dirmi|puoi trovarmi|"
            r"sai dirmi|mi sai dire|conosci|fammi|vorrei|mi servono|mi serve|cerco|cerca|trova)\s+)?")
_SYL_IT = re.compile(r"^(?:(?:dimmi|sai dirmi|mi dici|mi sai dire|puoi dirmi)\s+)?quante\s+sillabe\s+(?:ha|fa|sono|conta|ci sono in|ci sono nel|ci sono nella)\s+(?P<v>.+)$"
                     r"|^(?:conta|contami|mi conti|puoi contare|potresti contare|riesci a contare)\s+(?:le\s+)?sillabe\s+"
                     r"(?:di|del|della|dello|dell|dei|delle|in|nel|nella|nell|per)\s+(?P<v2>.+)$"
                     r"|^(?:misura|misurami|mi misuri|puoi misurare)\s+(?:il\s+|questo\s+)?verso\s+(?P<v3>.+)$")
_SYL_ASK_IT = re.compile(r"^(?:conta|contami|mi conti|puoi contare)\s+(?:le\s+)?sillabe$"
                         r"|^(?:(?:dimmi|sai dirmi|mi dici|mi sai dire|puoi dirmi)\s+)?quante\s+sillabe\s+(?:ha|fa)\s+(?:questo|il mio|un|il|questa|la mia|la)\s+(?:verso|frase|riga)$")
_SPLIT_IT = re.compile(r"^(?:dividi|dividimi|mi dividi|puoi dividere|separa|separami|scomponi|come\s+si\s+divide|come\s+si\s+dividono)\s+"
                       r"(?:in\s+sillabe\s+(?P<w>.+)|(?P<w2>.+?)\s+in\s+sillabe)$")
_LEADV_IT = re.compile(r"^(?:il\s+verso|questo\s+verso|la\s+frase|questa\s+frase|la\s+parola|questa\s+parola|il\s+titolo|il\s+testo|la\s+riga|questa\s+riga)\s+")
_RHYME_IT = re.compile(rf"^{_ASKV_IT}{_QTY_IT}(?:rime|rima)\s+(?:con|per)\s+(?:la\s+parola\s+)?(?P<w>[a-z]+)$"
                       rf"|^{_ASKV_IT}{_QTY_IT}(?:parole|parola|qualcosa)\s+che\s+(?:fanno|facciano|fa|faccia|vanno|va)\s+(?:in\s+)?rima\s+con\s+(?:la\s+parola\s+)?(?P<w2>[a-z]+)$"
                       r"|^(?:cosa|che cosa|che|quali|quale|che parole|quali parole|quale parola|che parola)\s+(?:mi\s+)?(?:fa|fanno|puo fare|possono fare|va|vanno)\s+"
                       r"(?:in\s+)?rima\s+con\s+(?:la\s+parola\s+)?(?P<w3>[a-z]+)$"
                       rf"|^{_ASKV_IT}(?:delle\s+|qualche\s+|le\s+)?rime\s+in\s+(?P<e>[a-z]{{2,6}})$")
_CRIT_VERB_IT = (r"(?:(?:cosa|che cosa|che)\s+(?:ne\s+)?pensi|come\s+ti\s+sembra|ti\s+piace|com\s+e|dammi\s+un\s+parere\s+su(?:l)?|dimmi\s+(?:cosa|che cosa)\s+ne\s+pensi|"
                 r"critica(?:mi)?|giudica(?:mi)?|valuta(?:mi)?|commenta(?:mi)?|analizza(?:mi)?|mi\s+critichi|mi\s+commenti)")
_CRIT_IT = re.compile(rf"^{_CRIT_VERB_IT}\s+(?:del\s+|di\s+questo\s+|di\s+quel\s+|il\s+|questo\s+|quel\s+|sul\s+|al\s+)?(?P<mine>mio\s+|nostro\s+)?ritornello"
                      r"(?:\s+(?:della|di|nella|dalla)\s+(?:(?P<c>canzone|mia canzone|nostra canzone|questa canzone)(?:\s+(?P<t>.+))?|(?P<t2>.+)))?$")
_CRIT_TEXT_IT = re.compile(rf"^{_CRIT_VERB_IT}\s+(?:di\s+)?questo\s+ritornello\s+(?!(?:della|di|nella|dalla)\s)(?P<x>(?:\S+\s+){{3,}}\S+)$")
_NEW_IT = re.compile(r"^(?:(?:crea|creami|inizia|iniziamo|comincia|cominciamo|apri|aprimi)\s+)?(?:una\s+)?(?:nuova\s+canzone|canzone\s+nuova)\s+"
                     r"(?:che\s+si\s+chiama|che\s+si\s+intitola|intitolata|dal\s+titolo|col\s+titolo|con\s+il\s+titolo|chiamata|di\s+nome)\s+(?P<t>.+)$")
_ADD_VERB_IT = r"(?:aggiungi|aggiungimi|scrivi|scrivimi|metti|mettimi)\s+(?:alla|nella)\s+canzone"
_ADD_IT = re.compile(rf"^{_ADD_VERB_IT}\s+(?:(?P<t>.+?)\s+)?(?:il\s+verso|questo\s+verso|la\s+riga|questa\s+riga)\s+(?P<v>.+)$"
                     rf"|^{_ADD_VERB_IT}\s+(?P<v2>.+)$"
                     r"|^(?:aggiungi|aggiungimi)\s+(?:il|questo)\s+verso\s+(?P<v3>.+)$")
_ADD_ASK_IT = re.compile(r"^(?:aggiungi|aggiungimi)\s+(?:alla|nella)\s+(?:mia\s+)?canzone$"
                         r"|^(?:aggiungi|aggiungimi)\s+(?:un|un altro|il)\s+verso\s+(?:alla|nella)\s+(?:mia\s+)?canzone$")
_ADD_BAD_IT = re.compile(r"^(?:un|una|uno|un altra|un altro|qualche|altri|altre|altro|altra|dei|degli|delle|ancora|piu|il ritornello|la strofa|il bridge|"
                         r"lo special|un po|questa|questo|quella|quello|niente|nulla)\b")
_SECT_IT = re.compile(r"^(?P<k>(?:(?:e\s+)?(?:adesso|ora|poi)\s+)?(?:(?:una\s+)?nuova\s+strofa|(?:la\s+)?strofa\s+nuova)"
                      r"|(?:inizia|comincia|apri)\s+(?:una\s+(?:nuova\s+)?strofa|il\s+ritornello)|(?:e\s+)?(?:adesso|ora|poi)\s+(?:il\s+)?ritornello)"
                      r"(?:\s+(?:della|nella)\s+(?P<c>canzone|mia canzone)(?:\s+(?P<t>.+))?)?$")
_SONG_OF_IT = r"(?:\s+(?:della|di)\s+(?P<c{n}>canzone|mia canzone|questa canzone)(?:\s+(?P<t{n}>.+))?)?"
_NUMW_IT = r"(?:\d+|uno|una|due|tre|quattro|cinque|sei|sette|otto|nove|dieci)"
_SONG_OF_REQ_IT = r"\s+(?:della|di)\s+(?P<c{n}>canzone|mia canzone|questa canzone)(?:\s+(?P<t{n}>.+))?"
_VER_IT = re.compile(r"^(?:salva|salvami|tieni)\s+(?:una|la)\s+(?:nuova\s+)?versione(?:\s+(?:nuova|" + _NUMW_IT[3:-1] + r"))?"
                     + _SONG_OF_IT.format(n=1) + r"$"
                     + r"|^(?:fai|fammi|crea|creami)\s+(?:una|la)\s+(?:nuova\s+)?versione(?:\s+(?:nuova|" + _NUMW_IT[3:-1] + r"))?"
                     + _SONG_OF_REQ_IT.format(n=2) + r"$|^nuova\s+versione" + _SONG_OF_REQ_IT.format(n=3) + r"$")
_CMP_IT = re.compile(r"^(?:confronta|confrontami|paragona|paragonami|metti a confronto|mettimi a confronto)\s+(?:le\s+)?(?:(?:due|ultime due)\s+)?versioni"
                     + _SONG_OF_IT.format(n=1) + r"$"
                     + rf"|^(?:confronta|paragona)\s+(?:la\s+)?versione\s+(?P<a>{_NUMW_IT})\s+(?:con|e|alla|coi|col)\s+(?:la\s+)?(?:versione\s+)?(?P<b>{_NUMW_IT})"
                     + _SONG_OF_IT.format(n=2) + r"$"
                     + r"|^(?:cosa|che cosa|che)\s+(?:e|ho|hai|abbiamo)\s+cambiat[oa]\s+(?:nella|della)\s+(?P<c3>canzone|mia canzone)(?:\s+(?P<t3>.+))?$"
                     + rf"|^(?:cosa|che cosa|che)\s+(?:e|ho|hai|abbiamo)\s+cambiat[oa]\s+(?:rispetto\s+)?(?:alla|dalla)\s+versione\s+(?:precedente|prima|di prima|(?P<a2>{_NUMW_IT}))$"
                     + rf"|^(?:cosa|che cosa|che)\s+(?:e|ho|hai|abbiamo)\s+cambiat[oa]\s+(?:tra|fra)\s+(?:la\s+)?versione\s+(?P<a3>{_NUMW_IT})\s+e\s+(?:la\s+)?(?:versione\s+)?(?P<b3>{_NUMW_IT})"
                     + _SONG_OF_IT.format(n=4) + r"$")

_SYL_EN = re.compile(r"^(?:(?:tell me|can you tell me|do you know)\s+)?how\s+many\s+syllables\s+(?:are\s+there\s+in|are\s+in|in|does|has|is\s+in)\s+(?P<v>.+?)(?:\s+(?:have|has))?$"
                     r"|^(?:count|can you count|could you count)\s+(?:the\s+)?syllables\s+(?:in|of|for)\s+(?P<v2>.+)$")
_SYL_ASK_EN = re.compile(r"^(?:count|can you count)\s+(?:the\s+)?syllables$|^how\s+many\s+syllables\s+(?:does|has)\s+(?:this|my)\s+line(?:\s+have)?$")
_SPLIT_EN = re.compile(r"^(?:split|break|divide)\s+(?P<w>.+?)\s+into\s+syllables$|^(?:split|break|divide)\s+into\s+syllables\s+(?P<w2>.+)$")
_LEADV_EN = re.compile(r"^(?:the\s+line|this\s+line|the\s+word|this\s+word|the\s+sentence|this\s+sentence|the\s+title)\s+")
_RHYME_EN = re.compile(r"^(?:(?:give me|tell me|find me|find|suggest|list|i need|what are)\s+)?(?:some\s+|a\s+few\s+|the\s+|a\s+)?"
                       r"(?:rhymes?\s+(?:for|with)|words?\s+that\s+rhymes?\s+with)\s+(?:the\s+word\s+)?(?P<w>[a-z]+)$"
                       r"|^what\s+(?:rhymes|words?\s+rhymes?|can\s+rhyme|rhymes\s+well)\s+with\s+(?:the\s+word\s+)?(?P<w2>[a-z]+)$"
                       r"|^(?:what\s+s|what\s+is)\s+a\s+rhyme\s+(?:for|with)\s+(?P<w3>[a-z]+)$")
_CRIT_VERB_EN = (r"(?:what\s+do\s+you\s+think\s+(?:of|about)|how\s+do\s+you\s+like|do\s+you\s+like|how\s+is|how\s+s|critique|review|judge|rate|"
                 r"comment\s+on|give\s+me\s+feedback\s+on|give\s+me\s+your\s+opinion\s+on)")
_CRIT_EN = re.compile(rf"^{_CRIT_VERB_EN}\s+(?:the\s+|(?P<mine>my\s+|our\s+))?chorus(?:\s+(?:of|in)\s+(?:(?P<c>the\s+song|my\s+song|our\s+song|this\s+song)(?:\s+(?P<t>.+))?|(?P<t2>.+)))?$")
_CRIT_TEXT_EN = re.compile(rf"^{_CRIT_VERB_EN}\s+this\s+chorus\s+(?!(?:of|in)\s)(?P<x>(?:\S+\s+){{3,}}\S+)$")
_NEW_EN = re.compile(r"^(?:(?:start|create|begin|open)\s+)?(?:a\s+)?new\s+song\s+(?:called|titled|named)\s+(?P<t>.+)$")
_ADD_VERB_EN = r"add\s+to\s+(?:the|my)\s+song"
_ADD_EN = re.compile(rf"^{_ADD_VERB_EN}\s+(?:(?P<t>.+?)\s+)?(?:the\s+line|this\s+line)\s+(?P<v>.+)$|^{_ADD_VERB_EN}\s+(?P<v2>.+)$|^add\s+(?:the|this)\s+line\s+(?P<v3>.+)$")
_ADD_ASK_EN = re.compile(rf"^{_ADD_VERB_EN}$|^add\s+(?:a|another|one\s+more)\s+line\s+to\s+(?:the|my)\s+song$")
_ADD_BAD_EN = re.compile(r"^(?:a|an|another|some|more|the chorus|a chorus|a verse|the verse|the bridge|something|nothing|this|that)\b")
_SECT_EN = re.compile(r"^(?P<k>(?:(?:and\s+)?(?:now|then|next)\s+)?(?:a\s+)?new\s+verse|(?:start|begin)\s+(?:a\s+new\s+verse|the\s+chorus)"
                      r"|(?:and\s+)?(?:now|then|next)\s+(?:the\s+)?chorus)(?:\s+(?:of|in)\s+(?P<c>the\s+song|my\s+song)(?:\s+(?P<t>.+))?)?$")
_SONG_OF_EN = r"(?:\s+of\s+(?P<c{n}>the\s+song|my\s+song|this\s+song)(?:\s+(?P<t{n}>.+))?)?"
_NUMW_EN = r"(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten)"
_SONG_OF_REQ_EN = r"\s+of\s+(?P<c{n}>the\s+song|my\s+song|this\s+song)(?:\s+(?P<t{n}>.+))?"
_VER_EN = re.compile(r"^(?:save|keep)\s+(?:a|the)\s+new\s+version" + _SONG_OF_EN.format(n=1) + r"$"
                     + r"|^(?:make|create)\s+(?:a|the)\s+new\s+version" + _SONG_OF_REQ_EN.format(n=2) + r"$|^new\s+version" + _SONG_OF_REQ_EN.format(n=3) + r"$")
_CMP_EN = re.compile(r"^compare\s+(?:the\s+)?(?:(?:two|last\s+two)\s+)?versions" + _SONG_OF_EN.format(n=1) + r"$"
                     + rf"|^compare\s+version\s+(?P<a>{_NUMW_EN})\s+(?:with|and|to)\s+(?:version\s+)?(?P<b>{_NUMW_EN})" + _SONG_OF_EN.format(n=2) + r"$"
                     + r"|^what\s+(?:s|has|have\s+i|did\s+i)\s+changed?\s+in\s+(?P<c3>the\s+song|my\s+song)(?:\s+(?P<t3>.+))?$"
                     + r"|^what\s+(?:s|has)\s+changed\s+since\s+(?:the\s+)?(?:last|previous)\s+version$")
_COURTESY_TAIL = re.compile(r",\s*(?:grazie(?:\s+mille)?|per\s+favore|per\s+piacere|thanks|thank\s+you|please)(?:[\s,]+aria)?[\s.!?]*$"
                            r"|,\s*aria[\s.!?]*$|\s+(?:grazie|thanks|thank\s+you)[\s,]+aria[\s.!?]*$", re.I)    # «…, grazie Aria»; «grazie aria» anche senza virgola


def strip_courtesy(s: str) -> str:
    """«il mare d'inverno, grazie Aria» -> «il mare d'inverno» (anche per la risposta a «Che verso aggiungo?»)."""
    return _COURTESY_TAIL.sub("", s or "").strip()


def _flat(s: str) -> list[tuple[str, int]]:
    """Le parole normalizzate di `s` con il punto (carattere) da cui comincia il loro pezzo («l'amore» -> («l», 0), («amore», 2))."""
    out = []
    for m in re.finditer(r"[^\s'’\-–—]+", s or ""):
        for w in normalize(m.group(0)).split():
            out.append((w, m.start()))
    return out


def _content(orig: str, raw: str, t: str, start: int) -> str:
    """Il pezzo detto che nel testo normalizzato `t` comincia al carattere `start`, preso com'e' stato detto (prima dal testo originale, poi da
    `raw`): parte dalle stesse parole subito dopo le stesse parole di comando, cosi' non si attacca a una parola uguale detta prima."""
    before, want = t[:start].split(), t[start:].split()
    if not want:
        return ""
    k = min(3, len(want))
    anchor = before[-2:]
    for src in (orig, raw):
        if not src:
            continue
        fl = _flat(src)
        words = [w for w, _ in fl]
        for i in range(len(words) - k + 1):
            if words[i:i + k] != want[:k] or (anchor and words[max(0, i - len(anchor)):i] != anchor):
                continue
            out = _COURTESY_TAIL.sub("", src[fl[i][1]:])
            out = re.sub(r"[|\x00-\x1f]+", " ", out).strip()
            out = out.strip(" \"«»“”:;,-–")
            return re.sub(r"\.+$", "", out).strip()
    return " ".join(want)


def _lead_cut(t: str, start: int, rx: re.Pattern) -> int:
    m = rx.match(t[start:])
    return start + m.end() if m else start


def _one_word(s: str) -> str:
    w = re.findall(r"[^\s.,;:!?\"«»“”()]+", s or "")
    return w[0] if w else ""


def songs_it(raw: str, t: str, orig: str = "") -> ToolCall | None:
    if not _SONG_HINT.search(t):
        return None
    if _SYL_ASK_IT.match(t):
        return ToolCall("CANZONE", "sillabe|")
    m = _SYL_IT.match(t)
    if m:
        g = "v" if m.group("v") else "v2" if m.group("v2") else "v3"
        start = _lead_cut(t, m.start(g), _LEADV_IT)
        return ToolCall("CANZONE", "sillabe|" + _content(orig, raw, t, start))
    m = _SPLIT_IT.match(t)
    if m:
        g = "w" if m.group("w") else "w2"
        start = _lead_cut(t, m.start(g), _LEADV_IT)
        text = _content(orig, raw, t, start) if g == "w" else _content(orig, raw, t, start).rsplit(" in sillabe", 1)[0]
        if g == "w2":
            text = re.sub(r"\s+in\s+sillabe\s*$", "", text, flags=re.I)
        return ToolCall("CANZONE", "dividi|" + text)
    m = _RHYME_IT.match(t)
    if m:
        if m.group("e"):
            return ToolCall("CANZONE", "rimein|" + m.group("e"))
        g = "w" if m.group("w") else "w2" if m.group("w2") else "w3"
        return ToolCall("CANZONE", "rime|" + _one_word(_content(orig, raw, t, m.start(g))))
    m = _CRIT_TEXT_IT.match(t)
    if m:
        return ToolCall("CANZONE", "criticatesto|" + _content(orig, raw, t, m.start("x")))
    m = _CRIT_IT.match(t)
    if m:
        title = _content(orig, raw, t, m.start("t")) if m.group("t") else _content(orig, raw, t, m.start("t2")) if m.group("t2") else ""
        explicit = m.group("c") in ("canzone", "mia canzone", "nostra canzone") or bool(m.group("mine"))
        return ToolCall("CANZONE", f"critica|{title}|{'1' if explicit else ''}")
    m = _NEW_IT.match(t)
    if m:
        return ToolCall("CANZONE", "nuova|" + _content(orig, raw, t, m.start("t")))
    if _ADD_ASK_IT.match(t):
        return ToolCall("CANZONE", "aggiungi|")
    m = _ADD_IT.match(t)
    if m:
        g = "v" if m.group("v") else "v2" if m.group("v2") else "v3"
        if _ADD_BAD_IT.match(m.group(g)):
            return None                                                         # «aggiungi alla canzone un'altra strofa»: lo chiede al chatbot
        title = _content(orig, raw, t, m.start("t")) if m.group("t") else ""
        if title:
            title = re.split(r"\s+(?:il|questo)\s+verso\b|\s+(?:la|questa)\s+riga\b", title, maxsplit=1, flags=re.I)[0]
        generic = "|g" if g == "v3" else ""                                    # «aggiungi il verso …» (senza «canzone»; «verso» e' anche quello del gatto)
        return ToolCall("CANZONE", f"aggiungi|{_content(orig, raw, t, m.start(g))}|{title}{generic}")
    m = _SECT_IT.match(t)
    if m:
        kind = "ritornello" if "ritornello" in m.group("k") else "strofa"
        title = _content(orig, raw, t, m.start("t")) if m.group("t") else ""
        return ToolCall("CANZONE", f"sezione|{kind}|{title}|{'1' if m.group('c') else ''}")
    m = _VER_IT.match(t)
    if m:
        c, tt = next(((m.group("c" + n), "t" + n) for n in ("1", "2", "3") if m.group("c" + n)), (None, None))
        title = _content(orig, raw, t, m.start(tt)) if tt and m.group(tt) else ""
        return ToolCall("CANZONE", f"versione|{title}|{'1' if c in ('canzone', 'mia canzone') else ''}")
    m = _CMP_IT.match(t)
    if m:
        for n in ("1", "2", "3", "4"):
            if m.group("c" + n):
                c, tt = m.group("c" + n), "t" + n
                break
        else:
            c, tt = None, None
        title = _content(orig, raw, t, m.start(tt)) if tt and m.group(tt) else ""
        a, b = m.group("a") or m.group("a2") or m.group("a3") or "", m.group("b") or m.group("b3") or ""
        if m.group("a2") is None and "versione" in t and "cambiat" in t and not a:
            a = ""                                                             # «rispetto alla versione precedente»: le ultime due
        return ToolCall("CANZONE", f"confronta|{title}|{a}|{b}|{'1' if c in ('canzone', 'mia canzone') else ''}")
    return None


def songs_en(raw: str, t: str, orig: str = "") -> ToolCall | None:
    if not _SONG_HINT.search(t):
        return None
    if _SYL_ASK_EN.match(t):
        return ToolCall("CANZONE", "sillabe|")
    m = _SYL_EN.match(t)
    if m:
        g = "v" if m.group("v") else "v2"
        start = _lead_cut(t, m.start(g), _LEADV_EN)
        text = _content(orig, raw, t, start)
        text = re.sub(r"\s+(?:have|has)\s*\??$", "", text, flags=re.I) if g == "v" and re.search(r"\b(?:have|has)\s*\??$", text, re.I) else text
        return ToolCall("CANZONE", "sillabe|" + text)
    m = _SPLIT_EN.match(t)
    if m:
        g = "w" if m.group("w") else "w2"
        text = _content(orig, raw, t, _lead_cut(t, m.start(g), _LEADV_EN))
        text = re.sub(r"\s+into\s+syllables\s*$", "", text, flags=re.I)
        return ToolCall("CANZONE", "dividi|" + text)
    m = _RHYME_EN.match(t)
    if m:
        g = "w" if m.group("w") else "w2" if m.group("w2") else "w3"
        return ToolCall("CANZONE", "rime|" + _one_word(_content(orig, raw, t, m.start(g))))
    m = _CRIT_TEXT_EN.match(t)
    if m:
        return ToolCall("CANZONE", "criticatesto|" + _content(orig, raw, t, m.start("x")))
    m = _CRIT_EN.match(t)
    if m:
        title = _content(orig, raw, t, m.start("t")) if m.group("t") else _content(orig, raw, t, m.start("t2")) if m.group("t2") else ""
        explicit = (bool(m.group("c")) and not m.group("c").startswith("this")) or bool(m.group("mine"))
        return ToolCall("CANZONE", f"critica|{title}|{'1' if explicit else ''}")
    m = _NEW_EN.match(t)
    if m:
        return ToolCall("CANZONE", "nuova|" + _content(orig, raw, t, m.start("t")))
    if _ADD_ASK_EN.match(t):
        return ToolCall("CANZONE", "aggiungi|")
    m = _ADD_EN.match(t)
    if m:
        g = "v" if m.group("v") else "v2" if m.group("v2") else "v3"
        if _ADD_BAD_EN.match(m.group(g)):
            return None
        title = _content(orig, raw, t, m.start("t")) if m.group("t") else ""
        if title:
            title = re.split(r"\s+(?:the|this)\s+line\b", title, maxsplit=1, flags=re.I)[0]
        generic = "|g" if g == "v3" else ""
        return ToolCall("CANZONE", f"aggiungi|{_content(orig, raw, t, m.start(g))}|{title}{generic}")
    tt = t
    m = _SECT_EN.match(t)
    if m is None and orig:                                                     # canonical() toglie «now» in testa: «now the chorus» -> «the chorus»
        tt = normalize(orig).strip()
        m = _SECT_EN.match(tt)
    if m:
        kind = "ritornello" if "chorus" in m.group("k") else "strofa"
        title = _content(orig, raw, tt, m.start("t")) if m.group("t") else ""
        return ToolCall("CANZONE", f"sezione|{kind}|{title}|{'1' if m.group('c') else ''}")
    m = _VER_EN.match(t)
    if m:
        c, tt = next(((m.group("c" + n), "t" + n) for n in ("1", "2", "3") if m.group("c" + n)), (None, None))
        title = _content(orig, raw, t, m.start(tt)) if tt and m.group(tt) else ""
        return ToolCall("CANZONE", f"versione|{title}|{'1' if c and not c.startswith('this') else ''}")
    m = _CMP_EN.match(t)
    if m:
        for n in ("1", "2", "3"):
            if m.group("c" + n):
                c, tt = m.group("c" + n), "t" + n
                break
        else:
            c, tt = None, None
        title = _content(orig, raw, t, m.start(tt)) if tt and m.group(tt) else ""
        return ToolCall("CANZONE", f"confronta|{title}|{m.group('a') or ''}|{m.group('b') or ''}|{'1' if c and not c.startswith('this') else ''}")
    return None


def early_it(raw: str, t: str, orig: str = "") -> ToolCall | None:
    hit = songs_it(raw, t, orig)                                               # SAPERE-08: prima di tutto (frasi con «sillabe», «rima», «canzone»…)
    if hit is not None:
        return hit
    # ---- podcast (prima della radio: «metti il podcast di Radio 24» e' un podcast)
    if "podcast" in t or "puntata" in t or "episodio" in t:
        if _POD_STOP_IT.match(t):
            return ToolCall("PODCAST", "pausa|")
        m = _POD_RESUME_IT.match(t)
        if m:
            return ToolCall("PODCAST", "riprendi|" + (_with_article(m.group("p"), _said(raw, m.group("q"))) if m.group("q") else ""))
        m = _POD_LAST_IT.match(t) or _POD_SHOW_IT.match(t)
        if m and len(m.group("q").split()) <= 8 and not _PERSONAL_IT.match(m.group("q")):
            return ToolCall("PODCAST", "ultima|" + _with_article(m.group("p"), _said(raw, m.group("q"))))
    # ---- radio
    if "radio" in t or re.search(r"\b(?:rtl|m2o|r101|deejay|kiss kiss)\b", t):
        if _RADIO_STOP_IT.match(t):
            return ToolCall("RADIO", "stop|")
        m = _RADIO_IT.match(t)
        if m and not _PERSONAL_IT.match(m.group("s")):
            return ToolCall("RADIO", "play|" + _said(raw, m.group("s")))
    # ---- metronomo e nota (SAPERE-09)
    if "metronomo" in t:
        if _METRO_STOP_IT.match(t):
            return ToolCall("METRONOMO", "stop|")
        if _METRO_RESUME_IT.match(t):
            return ToolCall("METRONOMO", "riprendi|")
        m = _METRO_FASTER_IT.match(t)
        if m:
            return ToolCall("METRONOMO", ("meno" if (m.group("d") or m.group("d2")) == "lento" else "piu") + "|")
        m = _METRO_IT.match(t)
        if m:
            return ToolCall("METRONOMO", f"start|{m.group('n') or ''}|{_BEATS.get(m.group('b') or '', '')}")
    m = _NOTE_IT.match(t)
    if m:
        return ToolCall("DIAPASON", m.group("n"))
    # ---- notizie (SAPERE-03)
    if re.search(r"\b(?:notizie|news|novita|nuovo|giornali|telegiornale|aggiornami|aggiornato|aggiornata)\b", t):
        if _NEWS_GEN_IT.match(t):
            return ToolCall("NOTIZIE", "")
        m = _NEWS_TOP_IT.match(t)
        if m:
            q = m.group("q") or m.group("q2") or m.group("q3")
            if _WHEN_IT.match(q):
                return ToolCall("NOTIZIE", "")
            if len(q.split()) <= 8 and not _PERSONAL_IT.match(q):
                return ToolCall("NOTIZIE", _said(raw, q))
    return None


# ======================================================================================= INGLESE
_NEWS_GEN_EN = re.compile(r"^(?:(?:give me|tell me|read me|what s|what is|what are)\s+)?(?:the\s+)?(?:latest\s+|top\s+|today s\s+)?(?:news|headlines)"
                          r"(?:\s+(?:today|for today|this morning|tonight|right now))?$"
                          r"|^what s (?:in|on) the news(?:\s+today)?$|^(?:any|anything)\s+(?:new\s+)?in\s+the\s+news(?:\s+today)?$|^what s happening in the world(?:\s+today)?$")
_NEWS_TOP_EN = re.compile(r"^(?:(?:give me|tell me|read me|what s|what is|what are|is there|are there|any)\s+)?(?:the\s+)?(?:latest\s+|recent\s+|any\s+)?(?:news|headlines)\s+(?:about|on|regarding|concerning)\s+(?P<q>.+)$"
                          r"|^what s (?:new|the latest|the latest news)\s+(?:with|on|about)\s+(?P<q2>.+)$"
                          r"|^(?:any|anything)\s+new\s+(?:on|about|with)\s+(?P<q3>.+)$")
_WHEN_EN = re.compile(r"^(?:today|tonight|now|right now|this morning|this week|the world|the day)$")
_PERSONAL_EN = re.compile(r"^(?:you|u|ya|yourself|me|myself|us|him|her|them|it|this|that|those|these|my|your|our|his|their|its|nothing|anything)\b")

_RADIO_EN = re.compile(r"^(?:play|put on|turn on|switch on|tune in to|tune into|tune to|listen to|let s listen to|i want to listen to|can you put on|can you play)\s+"
                       r"(?:the\s+|some\s+)?(?P<s>(?:bbc\s+)?radio(?:\s+\S+){0,3}|\S+(?:\s+\S+)?\s+radio)$")
_RADIO_STOP_EN = re.compile(r"^(?:turn off|switch off|pause|kill)\s+(?:the\s+)?radio$|^(?:the\s+)?radio\s+off$")
_POD_VERB_EN = r"(?:play|put on|start|listen to|let s listen to|i want to listen to|can you play|can you put on)"
_POD_LAST_EN = re.compile(rf"^{_POD_VERB_EN}\s+(?:the\s+)?(?:latest|last|newest|new|most recent)\s+episode\s+of\s+(?P<q>.+)$"
                          r"|^(?:play|put on|start)\s+(?:the\s+)?(?:latest|newest|new)\s+(?P<q2>.+?)\s+episode$")
_POD_SHOW_EN = re.compile(rf"^{_POD_VERB_EN}\s+(?:the\s+)?podcast\s+(?P<q>.+)$|^(?:play|put on|start)\s+(?:the\s+)?(?P<q2>.+?)\s+podcast$")
_POD_RESUME_EN = re.compile(r"^(?:resume|continue|restart|unpause)\s+(?:the\s+|my\s+)?(?:podcast|episode)(?:\s+of\s+(?P<q>.+))?$")
_POD_STOP_EN = re.compile(r"^(?:pause|turn off|switch off)\s+(?:the\s+)?(?:podcast|episode)$")


def early_en(raw: str, t: str, orig: str = "") -> ToolCall | None:
    hit = songs_en(raw, t, orig)
    if hit is not None:
        return hit
    if "podcast" in t or "episode" in t:
        if _POD_STOP_EN.match(t):
            return ToolCall("PODCAST", "pausa|")
        m = _POD_RESUME_EN.match(t)
        if m:
            return ToolCall("PODCAST", "riprendi|" + (_said(raw, m.group("q")) if m.group("q") else ""))
        m = _POD_LAST_EN.match(t) or _POD_SHOW_EN.match(t)
        if m:
            q = m.group("q") or m.group("q2")
            if q and len(q.split()) <= 8 and not _PERSONAL_EN.match(q):
                return ToolCall("PODCAST", "ultima|" + _said(raw, q))
    if "radio" in t:
        if _RADIO_STOP_EN.match(t):
            return ToolCall("RADIO", "stop|")
        m = _RADIO_EN.match(t)
        if m and not _PERSONAL_EN.match(m.group("s")):
            return ToolCall("RADIO", "play|" + _said(raw, m.group("s")))
    if "metronome" in t:
        if _METRO_STOP_EN.match(t):
            return ToolCall("METRONOMO", "stop|")
        if _METRO_RESUME_EN.match(t):
            return ToolCall("METRONOMO", "riprendi|")
        m = _METRO_EN.match(t)
        if m:
            return ToolCall("METRONOMO", f"start|{m.group('n') or ''}|{_BEATS.get(m.group('b') or '', '')}")
    m = _NOTE_EN.match(t)
    if m:
        return ToolCall("DIAPASON", m.group("n"))
    if re.search(r"\b(?:news|headlines|new|latest|happening)\b", t):
        if _NEWS_GEN_EN.match(t):
            return ToolCall("NOTIZIE", "")
        m = _NEWS_TOP_EN.match(t)
        if m:
            q = m.group("q") or m.group("q2") or m.group("q3")
            if _WHEN_EN.match(q):
                return ToolCall("NOTIZIE", "")
            if len(q.split()) <= 8 and not _PERSONAL_EN.match(q):
                return ToolCall("NOTIZIE", _said(raw, q))
    return None
