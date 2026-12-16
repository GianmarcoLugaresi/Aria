"""La «regia» di ogni risposta (blocco 3 della 0.5): decide UNA volta per turno cosa puo' fare la risposta, cosi' le regole non si pestano i piedi.

    domande     CONV-06  al massimo una ogni 3 turni (un registro solo: le risposte, «come ti chiami?», le proposte); mai dopo un comando o uno strumento
    attacco     CONV-02/03/10  UN solo attacco per risposta: una reazione detta subito («Ma dai!»), oppure il riempitivo se la risposta tarda, oppure
                         una parola del parlato in testa alla prima frase («guarda,», «mah,»); mai due insieme, mai quella delle ultime risposte
    pareri      CONV-09  tra due cose, la stessa scelta dell'altra volta (si ricordano solo le due cose, con le parole dell'utente, e quale); sulle sue
                         opinioni (gusti: non fatti, salute o scelte di vita) puo' non essere d'accordo, con garbo
    argomenti   CONV-07  se non sai di cosa parlare ne propone uno: una cosa tua rimasta in sospeso, una cosa che ti piace, o una qualunque
    carattere   CONV-17  ironica o pacata, diretta o morbida, curiosa (Impostazioni, chiave «character»): sposta questi numeri; il carattere neutro non cambia niente

La lunghezza della chiacchiera (CONV-05) e' una mossa di rhythm.py («chiacchiera»): qui si decide solo se la domanda e' ammessa.
Le dosi delle parole del parlato sono provvisorie: le tarera' KIParla (CONV-16).
"""
from __future__ import annotations

import random
import re
import sys
import unicodedata
import zlib
from dataclasses import dataclass, field

from . import arbiter_en, i18n
from .textutil import normalize

DECORATE = True                     # reazioni e parole del parlato (casuali): i test le spengono, come textutil.VARIETY, e le riaccendono quando le provano

# ------------------------------------------------------------------ CONV-17: il carattere
CHARACTER_KEYS = ("ironica", "diretta", "curiosa")
TONES_IRONIC = (0, 4, 6)            # indici in style.TONES (e style_en.TONES, stesso ordine): giocherellona, ironica, vivace
TONES_CALM = (1, 3, 5)              # pacata, tenera, serena


def character(raw) -> dict[str, float]:
    """Dalle Impostazioni: {"ironica": -1..1, "diretta": -1..1, "curiosa": -1..1}; -1 = pacata / morbida / riservata, 0 = come sempre (anche se manca)."""
    out = dict.fromkeys(CHARACTER_KEYS, 0.0)
    if isinstance(raw, dict):
        for k in CHARACTER_KEYS:
            try:
                out[k] = max(-1.0, min(1.0, float(raw.get(k) or 0)))
            except (TypeError, ValueError):
                pass
    return out


def question_gap(ch: dict) -> int:
    """Ogni quanti turni al massimo una domanda: 3 (curiosa: 2, riservata: 4)."""
    c = ch.get("curiosa", 0.0)
    return 2 if c >= 0.5 else 4 if c <= -0.5 else 3


def session_tone(now, ch: dict) -> str:
    """L'umore del giorno (style.session_tone), scelto tra quelli del carattere: ironica -> giocherellona/ironica/vivace, pacata -> pacata/tenera/serena."""
    from . import style, style_en
    ir = ch.get("ironica", 0.0)
    if -0.5 < ir < 0.5:
        return style.session_tone(now)
    tones = style_en.TONES if i18n.is_en() else style.TONES
    idx = TONES_IRONIC if ir >= 0.5 else TONES_CALM
    return tones[idx[zlib.crc32(now.date().isoformat().encode()) % len(idx)]]


# ------------------------------------------------------------------ CONV-03: la reazione breve, detta subito (sulle chiacchiere con una polarita' chiara)
REACTIONS = {
    "sorpresa": ["Davvero?", "Ma dai!", "No, dai!", "Ah sì?"],
    "positiva": ["Che bello!", "Ah, bello!", "Ma che bello."],
    "negativa": ["Mannaggia.", "Eh, che peccato.", "Ahi."],
    "accordo": ["Eh sì.", "Eh, già.", "Eh sì, vero."],
}
POLARITY = [
    ("negativa", re.compile(r"\b(?:ho perso|si e rott\w*|e rott\w*|non (?:funziona|parte|andava|partiva)|e saltat\w*|ho bucato|piove|ha piovuto|diluvia|traffico|in ritardo|"
                            r"una multa|cancellat\w*|bocciat\w*|che palle|uffa|mannaggia|accidenti|purtroppo|peccato|incidente|sono cadut\w*|bloccat\w*|sfortuna)\b")),
    ("sorpresa", re.compile(r"\b(?:sai che|indovina|non ci crederai|non ci crederesti|ho scoperto|incredibile|pazzesc\w*|assurd\w*|mai vist\w*|per la prima volta|finalmente)\b")),
    ("positiva", re.compile(r"\b(?:bell\w*|buonissim\w*|ottim\w*|mi e piaciut\w*|mi sono divertit\w*|divertent\w*|ho comprato|mi hanno regalato|regalo|vacanz\w*|ferie|festa|"
                            r"cena con|pizza|gelato|c e il sole|che sole)\b")),
    ("accordo", re.compile(r"\b(?:fa (?:un )?(?:caldo|freddo)|che caldo|che freddo|si gela|si muore di caldo|il lunedi|sempre (?:cosi|la stessa)|ogni volta|tutti gli anni|"
                           r"come sempre)\b")),
]
_REACTION_LEAD = re.compile(r"^(?:(?:ma dai|no,? dai|davvero|che bell[oa]|ah,? bell[oa]|bell[oa]|wow|caspita|accidenti|mannaggia|che peccato|peccato|ahi|uffa|eh,? s[iì]|"
                            r"eh,? gi[aà]|gi[aà]|ah,? s[iì]|addirittura|sul serio|really|no way|oh,? no|oh,? nice|nice|how lovely|seriously|tell me about it|oh,? yes|"
                            r"yeah,? right|what a shame|ugh|oh,? really)(?:,\s*(?:che|what a|how)\s+\w+)?\s*[!?.…]+\s*)+", re.I)


def _R():
    return arbiter_en if i18n.is_en() else sys.modules[__name__]


def polarity(text: str) -> str | None:
    t = normalize(text)
    for name, rx in _R().POLARITY:
        if rx.search(t):
            return name
    return None


def reaction(text: str, rng: random.Random, recent: list[str], ch: dict) -> str | None:
    """«Ma dai!», «Mannaggia.», «Eh sì.»: circa una chiacchiera su due, se e' chiaro di che segno e' (niente reazione a caso su un fatto neutro)."""
    pol = polarity(text)
    if pol is None:
        return None
    if rng.random() >= 0.5 + 0.15 * ch.get("curiosa", 0.0) + 0.1 * ch.get("ironica", 0.0):
        return None
    seen = [normalize(r) for r in recent]
    pool = [r for r in _R().REACTIONS[pol] if not any(x.startswith(normalize(r)) for x in seen)]
    return rng.choice(pool) if pool else None


def strip_reaction(sentence: str) -> str:
    """La prima frase del chatbot dopo una reazione gia' detta: via la sua esclamazione in testa («Che bello! E dove?» -> «E dove?»)."""
    out = _REACTION_LEAD.sub("", sentence.strip(), count=1)
    if out == sentence.strip():
        return sentence
    return out[:1].upper() + out[1:] if out else ""


# ------------------------------------------------------------------ CONV-10: le parole del parlato in testa alla risposta (una al massimo, mai uguale alle ultime)
MARKERS = {"parere": ["Guarda,", "Mah,", "Beh,"], "posizione": ["Mah,", "Guarda,", "Beh,"], "spiega": ["Allora,", "Guarda,"], "traino": ["Boh,", "Mah,", "Beh,"],
           "attrito": ["Dai,", "Vabbè,", "Ma dai,"], "chiacchiera": ["Beh,", "Eh,", "Mah,"], None: ["Beh,", "Guarda,"]}
# («Allora,» solo per spiegare: in risposta a «e tu?» o a una domanda su di lei suonava strano: «Allora, io sto bene» — misura del 6/12)
def dose_parlato(path=None, default: float = 0.4) -> float:
    """CONV-16: la dose di parole del parlato in testa alla risposta, dai numeri di KIParla (aria/data/parlato.json: quota dei turni lunghi che ne aprono con una),
    tenuta tra 0.1 e 0.6. Senza il file, o col file rotto, resta quella provvisoria (0.4). Non solleva mai."""
    try:
        import json
        from pathlib import Path
        p = Path(path) if path else Path(__file__).parent / "data" / "parlato.json"
        v = json.loads(p.read_text(encoding="utf-8")).get("apertura_marcatore_lunghi_quota")
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v:
            return default
        return min(0.6, max(0.1, float(v)))
    except Exception:
        return default


MARKER_DOSE = dose_parlato()        # 0.4 (una risposta su tre o quattro) finche' non c'e' la taratura su KIParla (scripts/taratura_kiparla.py --scrivi)
EXTRA_MARKERS = ("allora", "senti", "insomma", "cioe", "ecco", "dunque", "boh", "vabbe")     # («bene» no: e' una risposta, «Bene, grazie.»)
# «e tu?», «tu invece?»: ha appena detto come sta e chiede di lei. Si risponde e basta («E tu come stai oggi?» glielo richiedeva: misura del 6/12)
ASKS_BACK = re.compile(r"(?:\b(?:e tu|e a te|tu invece|e invece tu|e te)\s*$|\be tu (?:come stai|come va|che (?:fai|dici|ne pensi|mi racconti))\s*$)")
OPENED = re.compile(r"^(?:ah|eh|beh|be|mah|ma|allora|guarda|boh|dai|ecco|oh|mh+|mmh+|cioe|insomma|vabbe|si|no|certo|ok|okay|senti|dunque|bene|sai|davvero|wow|caspita|"
                    r"accidenti|uh|ehi|ciao|buongiorno|buonasera|grazie|scusa|che bello|mannaggia|ahi|uffa|figurati|esatto|giusto|vero|infatti)\b")
SAFE_START = {"il", "lo", "la", "i", "gli", "le", "l", "un", "uno", "una", "io", "tu", "lui", "lei", "noi", "voi", "loro", "mi", "ti", "ci", "vi", "si", "ne", "non", "e",
              "secondo", "per", "a", "in", "con", "da", "di", "su", "al", "allo", "alla", "ai", "agli", "alle", "nel", "nella", "nei", "nelle", "del", "della", "dei", "delle",
              "sul", "sulla", "dal", "dalla", "quello", "questo", "quella", "questa", "quelli", "questi", "quelle", "queste", "che", "chi", "come", "dove", "quando", "perche",
              "poi", "anche", "pero", "forse", "magari", "sempre", "mai", "gia", "ancora", "tutto", "tutti", "tutte", "niente", "nessuno", "qualcosa", "qualcuno", "c",
              "dipende", "credo", "penso", "direi", "sceglierei", "preferirei", "meglio", "peggio", "fai", "immagina", "pensa", "conta", "prova", "hai", "sei", "sono", "ho",
              "ha", "abbiamo", "era", "sarebbe", "potrebbe", "puo", "puoi", "devi", "basta", "ogni", "molti", "molte", "tanti", "tante", "alcuni", "alcune", "oggi", "domani",
              "ieri", "adesso", "ora", "qui", "li", "cosi", "tanto", "molto", "poco", "piu", "meno", "bello", "bella", "buono", "buona", "spesso", "se", "quindi", "proprio",
              "tipo", "va", "fa", "sta", "stai", "vedi", "certe", "certi", "una", "nessuna", "capita", "succede", "funziona", "serve", "conviene", "vale"}
KEEP_CASE: set[str] = set()


def marker(mode: str | None, rng: random.Random, recent_openers: set[str], ch: dict) -> str | None:
    R = _R()
    if rng.random() >= R.MARKER_DOSE + 0.1 * ch.get("ironica", 0.0):
        return None
    pool = [m for m in R.MARKERS.get(mode, R.MARKERS[None]) if normalize(m).split()[0] not in recent_openers]
    return rng.choice(pool) if pool else None


def marker_words() -> set[str]:
    """Le parole del parlato che possono aprire una risposta («allora», «guarda», «beh»…), da tutte le tabelle della lingua."""
    R = _R()
    words = {normalize(m).split()[0] for pool in R.MARKERS.values() for m in pool if normalize(m)}
    words |= {normalize(f).split()[0] for pool in R.FILLER_KINDS.values() for f in pool if normalize(f)}
    return {w for w in words | set(R.EXTRA_MARKERS) if len(w) > 1}


def openers(recent: list[str]) -> frozenset[str]:
    """Con quale parola del parlato sono cominciate queste frasi (le ultime risposte, il riempitivo appena detto)."""
    mw = marker_words()
    return frozenset(t[0] for t in (normalize(r).split() for r in recent if r) if t and t[0] in mw)


def strip_repeat(sentence: str, avoid) -> str:
    """CONV-10, «mai uguale alle ultime», anche per quelle che mette il chatbot di suo: «Allora, non pensarci.» quando anche la risposta prima cominciava
    con «Allora,» -> «Non pensarci.». Solo se dopo c'e' la virgola (o i puntini): «Allora ci vediamo domani» resta com'e'."""
    if not avoid:
        return sentence
    s = sentence.lstrip()
    m = re.match(r"([^\W\d_]+)\s*(?:,|…|\.\.\.)\s*", s)
    if not m or normalize(m.group(1)) not in avoid:
        return sentence
    rest = s[m.end():]
    if not rest or not rest[0].isalpha():
        return sentence
    return rest[:1].upper() + rest[1:]


def asks_back(text: str) -> bool:
    """«Bene, e tu?»: chiede di lei dopo aver detto come sta. La risposta non deve rifargli la stessa domanda."""
    return bool(_R().ASKS_BACK.search(normalize(text)))


def apply_marker(m: str, sentence: str) -> str | None:
    """«Guarda,» + «Il mare è più bello.» -> «Guarda, il mare è più bello.». None se non si puo' fare bene: comincia gia' con un «beh», «ah», «allora»…,
    oppure con una parola che potrebbe essere un nome («Roma», «Netflix»: abbassarla sarebbe un errore)."""
    s = sentence.lstrip()
    t = normalize(s)
    R = _R()
    if not t or R.OPENED.match(t):
        return None
    first = t.split()[0]
    if first in R.KEEP_CASE or (" ".join(t.split()[:2]) in R.KEEP_CASE):
        return f"{m} {s}"
    if first not in R.SAFE_START:
        return None
    return f"{m} {s[:1].lower()}{s[1:]}"


# ------------------------------------------------------------------ CONV-02: il riempitivo, se la risposta tarda, adatto a cosa si e' detto
FILLER_KINDS = {"domanda": ["Mh, vediamo.", "Dunque…", "Vediamo un po'."], "parere": ["Mmh, fammi pensare.", "Mah… vediamo.", "Uhm, bella questione."],
                "racconto": ["Eh…", "Mmh…"], "spiega": ["Allora…", "Dunque, vediamo.", "Allora, vediamo."]}
ASKS = re.compile(r"^(?:(?:ok|e|ma|allora|senti|dai|scusa|ciao|aria|ehi)\s+)*(?:come|cosa|che cosa|cos|chi|dove|quando|quanto|quanti|quante|quale|quali|perche|come mai|"
                  r"mi dici|sai|secondo te|ti piace|ti piacciono|hai|sei|puoi|potresti|ce l hai|c e|e vero)\b|"
                  r"\b(?:come stai|come va|tutto bene|che fai|che mi racconti|che si dice|come ti senti|che ne pensi|cosa ne pensi)\b")
REQUEST = re.compile(r"^(?:(?:ok|e|ma|allora|senti|dai|aria|adesso|ora|per favore)\s+)*(?:\w+mi|\w+ci|metti|apri|chiudi|accendi|spegni|alza|abbassa|cerca|trova|scrivi|leggi|"
                     r"manda|chiama|ricorda|aggiungi|togli|cancella|ferma|vai|torna|ripeti|continua|basta|fai|fammi|dammi|prova|imposta|avvia|suona|canta)\b")


def filler_kinds() -> dict[str, list[str]]:
    return _R().FILLER_KINDS


def is_question(text: str) -> bool:
    return (text or "").strip().endswith("?") or bool(_R().ASKS.search(normalize(text)))


def is_request(text: str) -> bool:
    return bool(_R().REQUEST.match(normalize(text)))


def filler_kind(user_text: str, mode: str | None, long: str | None) -> str:
    if mode in ("parere", "posizione"):
        return "parere"
    if mode == "spiega" or long == "explain":
        return "spiega"
    return "domanda" if is_question(user_text) or is_request(user_text) else "racconto"


# ------------------------------------------------------------------ CONV-07: «non so di cosa parlare»
TOPIC_ASK = re.compile(r"\b(?:non so (?:di )?(?:cosa|che) (?:parlare|dire|raccontarti)|non so che dire|non ho niente da dire|di (?:cosa|che) (?:parliamo|potremmo parlare)|"
                       r"dimmi tu|decidi tu|scegli tu|proponi tu|fai tu|mi annoio|chiacchieriamo|facciamo (?:due|quattro) chiacchiere)\b")
TOPIC_TELL = re.compile(r"\b(?:raccontami qualcosa|raccontami tu|parla tu|parlami tu|dimmi qualcosa|fammi compagnia|intrattienimi)\b(?!\s+(?:di|su|sul|sulla|sui|sugli|sulle|a proposito))")
GENERIC_TOPICS = ["una cosa buona che ha mangiato ultimamente", "un film o una serie che gli è piaciuta", "un posto dove gli piacerebbe andare",
                  "cosa farebbe con una giornata tutta libera", "una canzone che lo mette di buonumore", "il piatto che gli riesce meglio", "un bel ricordo dell'estate"]


def topic_request(text: str) -> str | None:
    """«proponi» (non sa di cosa parlare: lei propone un argomento) o «racconta» (vuole che parli lei), altrimenti None."""
    t = normalize(text)
    R = _R()
    if R.TOPIC_TELL.search(t):
        return "racconta"
    if R.TOPIC_ASK.search(t):
        return "proponi"
    return None


def pick_topic(open_items: list[str], likes: list[str], done: set[str], rng: random.Random) -> tuple[str, str]:
    """(tipo, argomento): prima una cosa rimasta in sospeso («Colloquio: giovedì»), poi una cosa che gli piace, poi una leggera qualunque. Mai la stessa due volte."""
    for t in open_items:
        if t not in done:
            return "open", t
    fresh = [t for t in likes if t not in done]
    if fresh:
        return "like", rng.choice(fresh[:4])
    R = _R()
    pool = [t for t in R.GENERIC_TOPICS if t not in done] or list(R.GENERIC_TOPICS)
    return "any", rng.choice(pool)


def topic_note(req: str, kind: str, topic: str) -> str:
    return _R().TEXT[("propose_" if req == "proponi" else "tell_") + kind].format(t=topic)


# CONV-07 (banco del blocco 7): a «Boh, dimmi tu.» il 4B a volte non propone niente («io sono qui, pronta ad ascoltare…»). Allora la domanda la fa
# Aria, con la frase fissa dell'argomento leggero scelto; per le cose in sospeso o che gli piacciono non c'e' una frase fissa: la proposta non conta.
TOPIC_QUESTIONS = {
    "una cosa buona che ha mangiato ultimamente": "Qual è la cosa più buona che hai mangiato ultimamente?",
    "un film o una serie che gli è piaciuta": "C'è un film o una serie che ti è piaciuta di recente?",
    "un posto dove gli piacerebbe andare": "C'è un posto dove ti piacerebbe andare?",
    "cosa farebbe con una giornata tutta libera": "Cosa faresti con una giornata tutta libera?",
    "una canzone che lo mette di buonumore": "C'è una canzone che ti mette di buonumore?",
    "il piatto che gli riesce meglio": "Qual è il piatto che ti riesce meglio?",
    "un bel ricordo dell'estate": "Hai un bel ricordo di quest'estate?",
}
TOPIC_WORDS = {                                      # (sul testo normalizzato) ne parla gia': l'argomento c'e' anche senza domanda
    "una cosa buona che ha mangiato ultimamente": r"\b(?:mangiat\w*|cibo|piatt[oi]|cucin\w*|assaggi\w*)",
    "un film o una serie che gli è piaciuta": r"\b(?:film|serie|telefilm|cinema)\b",
    "un posto dove gli piacerebbe andare": r"\b(?:post[oi]|viagg\w*|visitare|meta)\b",
    "cosa farebbe con una giornata tutta libera": r"\b(?:giornata|giorno) (?:tutta |tutto )?liber[ao]\b|\btempo libero\b",
    "una canzone che lo mette di buonumore": r"\b(?:canzon\w*|music\w*|brano)",
    "il piatto che gli riesce meglio": r"\b(?:piatt[oi]|cucin\w*|ricett\w*)",
    "un bel ricordo dell'estate": r"\b(?:estate|estiv\w*|vacanz\w*|ricord\w*)",
}
PROPOSAL = re.compile(r"\b(?:se ti va|ti va|ti andrebbe|potremmo|parliamo|che ne dici|vuoi parlar\w*|raccontami|mi racconti|dimmi (?:un|una|qual|che|cosa))\b")


def proposal_voiced(reply: str, topic: str) -> bool:
    """CONV-07: nella risposta c'e' la proposta (una domanda, «se ti va», «parliamo di…») o almeno l'argomento?"""
    if "?" in reply:
        return True
    R, t = _R(), normalize(reply)
    if R.PROPOSAL.search(t):
        return True
    w = R.TOPIC_WORDS.get(topic)
    return bool(w and re.search(w, t))


def topic_question(topic: str) -> str | None:
    """La domanda fissa di un argomento leggero; None per le cose in sospeso o che gli piacciono (quelle le propone solo il chatbot)."""
    return _R().TOPIC_QUESTIONS.get(topic)


# ------------------------------------------------------------------ CONV-09: pareri coerenti e disaccordo gentile
OPTIONS = [re.compile(r"\bmeglio\s+(?P<a>[\w' ]{1,40}?)\s+o\s+(?P<b>[\w' ]{1,40}?)\s*(?:[?,.!]|$)", re.I),
           re.compile(r"\b(?:preferisci|preferiresti|sceglieresti|scegli)\s+(?P<a>[\w' ]{1,40}?)\s+o\s+(?P<b>[\w' ]{1,40}?)\s*(?:[?,.!]|$)", re.I),
           re.compile(r"\btra\s+(?P<a>[\w' ]{1,40}?)\s+e\s+(?P<b>[\w' ]{1,40}?)\s*,?\s*(?:cosa|che cosa|quale|chi)\s+(?:scegli|preferisci|sceglieresti|preferiresti)\b", re.I)]
PICK_BEFORE = re.compile(r"\b(?:meglio|sceglierei|scelgo|preferisco|preferirei|direi|vado (?:di|per|con|sul|sulla)|andrei (?:di|per|con|sul|sulla)|voto|sono per|io sono per|tifo|"
                         r"punterei su|prenderei|opterei per|mi butterei su|io|per me)\s+(?:\w+\s+){0,3}$")
PICK_AFTER = re.compile(r"^(?:\w+\s+){0,3}?(?:tutta la vita|senza dubbio|senza dubbi|decisamente|sicuramente|assolutamente|di sicuro|vince|stravince|batte|e meglio|e molto meglio|"
                        r"e tutta un altra cosa|per me|tutto il giorno)\b")
NEGATED = re.compile(r"\b(?:non|mai|piuttosto che|anziche|invece di|rispetto a)\b")
CLAUSE = re.compile(r"[.;:!?…]|\b(?:che|ma|pero|mentre|invece|rispetto|piuttosto)\b")
OWN_OPINION = re.compile(r"^(?:(?:ma|e|beh|allora|guarda|io|dai)\s+)*(?:secondo me|per me|io penso che|penso che|io credo che|credo che|io trovo che|trovo che|a me sembra che|"
                         r"mi sembra che|a mio parere|io dico che)\b|\b(?:e sopravvalutat\w*|e sottovalutat\w*|e il migliore|e la migliore|e il peggiore|e la peggiore|"
                         r"e meglio di|e peggio di|non mi piace|non sopporto|odio|adoro)\b")
TASTE = re.compile(r"\b(?:bell\w*|brutt\w*|buon\w*|miglior\w*|peggior\w*|meglio|peggio|sopravvalutat\w*|sottovalutat\w*|noios\w*|divertent\w*|piace|piacciono|odio|adoro|"
                   r"preferisco|simpatic\w*|antipatic\w*|gustos\w*|squisit\w*|orribil\w*|stupend\w*|inutil\w*|genial\w*|rende|conviene)\b")
HEALTH = re.compile(r"\b(?:medic\w*|farmac\w*|medicin\w*|pastigli\w*|terapi\w*|dieta|malatti\w*|cura|vaccin\w*|tumor\w*|cancro|operazione|sintom\w*|incint\w*|psicolog\w*)\b")


def options(text: str) -> tuple[str, str] | None:
    """«meglio il mare o la montagna?» -> («il mare», «la montagna»): le due cose, con le parole dell'utente."""
    for rx in _R().OPTIONS:
        m = rx.search(text or "")
        if m:
            a, b = m.group("a").strip(" '"), m.group("b").strip(" '")
            if a and b and normalize(a) != normalize(b):
                return a, b
    return None


def _distinct(a: str, b: str) -> tuple[set[str], set[str]]:
    from .memory import _ART
    wa = {w for w in normalize(a).split() if w not in _ART and len(w) > 1}
    wb = {w for w in normalize(b).split() if w not in _ART and len(w) > 1}
    return wa - wb, wb - wa


def _plain(text: str) -> str:
    """Come normalize, ma tiene i segni che chiudono una frase o un pezzo di frase (. ; : ! ? …): un «tutta la vita» dopo i due punti non e' piu' della
    parola prima."""
    s = unicodedata.normalize("NFKD", (text or "").lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r"([.;:!?…])", r" \1 ", s)
    s = re.sub(r"[^a-z0-9 .;:!?…]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def detect_pick(reply: str, a: str, b: str) -> str | None:
    """Quale delle due ha scelto Aria nella sua risposta, solo se e' chiaro: un «meglio…», «sceglierei…», «…tutta la vita» vicino a una sola delle due
    (e non dentro un «non…», «piuttosto che…»), oppure la prima frase ne nomina una sola. Altrimenti None (e non si ricorda niente)."""
    t = _plain(reply)
    da, db = _distinct(a, b)
    if not t or not da or not db:
        return None
    R = _R()

    def hits(words: set[str]) -> list[tuple[int, int]]:
        return sorted((m.start(), m.end()) for w in words for m in re.finditer(rf"\b{re.escape(w)}\b", t))

    def cued(spans: list[tuple[int, int]]) -> bool:
        for s, e in spans:
            before = R.CLAUSE.split(t[max(0, s - 40):s])[-1]
            if R.NEGATED.search(before):
                continue                                                   # «non la cambierei mai con la montagna»: questa non e' la scelta
            if R.PICK_BEFORE.search(before):
                return True
            after = R.CLAUSE.split(t[e:e + 40])[0].strip()
            if R.PICK_AFTER.match(after):
                return True
        return False
    ha, hb = hits(da), hits(db)
    ca, cb = cued(ha), cued(hb)
    if ca != cb:
        return a if ca else b
    first = normalize(re.split(r"(?<=[.!?…])\s+", reply.strip(), maxsplit=1)[0])
    in_a = any(re.search(rf"\b{re.escape(w)}\b", first) for w in da)
    in_b = any(re.search(rf"\b{re.escape(w)}\b", first) for w in db)
    if in_a != in_b:
        return a if in_a else b
    return None


def disagree_ok(text: str) -> bool:
    """Un'opinione sua su una questione di gusti (non un fatto, non la salute, non una scelta di vita): si puo' non essere d'accordo, con garbo."""
    from . import rhythm
    t = normalize(text)
    R = _R()
    big = (rhythm_en_big() if i18n.is_en() else rhythm.BIG_DECISION)
    return bool(R.OWN_OPINION.search(t) and R.TASTE.search(t) and not R.HEALTH.search(t) and not big.search(t))


def rhythm_en_big():
    from . import rhythm_en
    return rhythm_en.BIG_DECISION


# ------------------------------------------------------------------ la decisione del turno
TEXT = {
    # (niente nota quando la domanda e' permessa: «puoi chiudere con una domanda» il 4B lo prendeva per un invito — misura del 6/12)
    "q_no":"NIENTE domande in questa risposta: nessun punto interrogativo. Chiudi con un'affermazione o un pensiero tuo.",
    "reacted": "Hai GIÀ reagito a voce dicendo «{r}»: non ripeterlo e non aggiungere un'altra esclamazione, vai avanti con quello che vuoi dire.",
    "kept": "L'altra volta, tra «{a}» e «{b}», avevi scelto «{p}»: resta coerente (cambi idea solo se ti dà un motivo nuovo).",
    "disagree": "Ha detto la sua opinione. Se la pensi diversamente dillo con garbo e con UN motivo («mah, sì, però…»); se sei d'accordo dillo e aggiungi un perché tuo. "
                "Non dargli ragione per forza.",
    "direct": "Sii netta: niente mezze misure.",
    "soft": "Dillo con garbo, lasciando spazio alla sua idea.",
    "propose_open": "Non sa di cosa parlare: l'argomento lo porti tu. Qualche giorno fa ti aveva detto: «{t}». Chiedigli com'è andata, con una frase sola e naturale.",
    "propose_like": "Non sa di cosa parlare: proponi tu UN argomento, partendo da una cosa che gli piace (dai tuoi ricordi: «{t}»). Una frase sola e naturale, al massimo "
                    "una domanda breve.",
    # (misura del 6/12: con «questo: una cosa buona che ha mangiato ultimamente» il 4B si inventava «quella lasagna che hai mangiato l'altra sera»)
    "propose_any": "Non sa di cosa parlare: proponi tu UN argomento leggero chiedendoglielo, questo: {t}. Di lui su questo non sai niente: non dire cose che avrebbe "
                   "fatto, mangiato o visto, non le sai, chiediglielo. Una frase sola, da amica («Senti, …»), con una domanda breve.",
    "tell_open": "Vuole che sia tu a parlare: l'argomento sceglilo tu, una cosa che ti aveva detto qualche giorno fa («{t}»), e parti da lì.",
    "tell_like": "Vuole che sia tu a parlare: l'argomento sceglilo tu, partendo da una cosa che gli piace (dai tuoi ricordi: «{t}»).",
    "tell_any": "Vuole che sia tu a parlare: l'argomento sceglilo tu, questo: {t}. Di' un pensiero o un parere tuo, senza inventare cose successe a te o a lui, "
                "poi lascia a lui la parola.",
    "accepted": "Ha detto di sì all'argomento che gli hai proposto ({t}): entra nel discorso con una cosa concreta, un parere tuo o una domanda precisa su "
                "quello. Non proporre altri argomenti.",
}
ACCEPTS = re.compile(r"^(?:(?:ok|okay|va bene|si|certo|dai|volentieri|perche no|d accordo|ottimo|perfetto|buona idea|bella idea|ci sto|ma si|e va bene|"
                     r"allora|parliamone|parliamo|vai|proviamo)\s*)+$")


@dataclass
class Plan:
    can_ask: bool = True                           # una domanda e' ammessa in questa risposta
    reaction: str | None = None                    # CONV-03: detta subito, prima della risposta
    marker: str | None = None                      # CONV-10: in testa alla prima frase del chatbot (se non c'e' gia' stato un riempitivo)
    filler: str = "domanda"                        # CONV-02: che riempitivo, se la risposta tarda
    notes: list[str] = field(default_factory=list)
    options: tuple[str, str] | None = None         # CONV-09: le due cose tra cui ha chiesto di scegliere
    topic: tuple[str, str] | None = None           # CONV-07: (tipo, argomento) proposto
    topic_req: str | None = None                   # CONV-07: «proponi» (deve chiedere) o «racconta» (parla lei)
    avoid: frozenset[str] = frozenset()            # CONV-10: le parole del parlato con cui sono cominciate le ultime risposte (non si ripetono in testa)


class Arbiter:
    """Lo stato della regia per una conversazione: il registro delle domande, gli argomenti gia' proposti."""

    def __init__(self, rng: random.Random | None = None):
        self.rng = rng or random.Random()
        self.reset()

    def reset(self) -> None:
        self.last_q = -99                          # il turno dell'ultima domanda di Aria
        self.proposed: set[str] = set()
        self.proposal_turn = -99
        self.last_topic: str | None = None         # CONV-07: l'ultimo argomento proposto (se dice «ok, va bene» si entra in quello)
        self.plan = Plan()

    def asked(self, turn_no: int) -> None:
        self.last_q = max(self.last_q, turn_no)

    def unvoiced(self) -> None:
        """CONV-07: il chatbot non ha detto la proposta: non conta (un «ok, va bene» dopo non e' un si', e l'argomento si potra' proporre un'altra volta)."""
        if self.last_topic:
            self.proposed.discard(self.last_topic)
        self.last_topic, self.proposal_turn = None, -99

    def question_ok(self, turn_no: int, ch: dict) -> bool:
        return turn_no - self.last_q >= question_gap(ch)

    def decide(self, *, turn_no: int, text: str, turn, long: str | None, mood: str | None, delicate: bool, prefs: set[str], ch: dict,
               recent: list[str], can_ask: bool, topic: tuple[str, str] | None = None, topic_req: str | None = None, kept: str | None = None) -> Plan:
        """`turn`: la mossa di rhythm (gia' decisa con `can_ask`); `recent`: le ultime risposte di Aria (tre); `topic`: l'argomento scelto se `topic_req`;
        `kept`: la scelta dell'altra volta tra le due cose (CONV-09), se c'e'."""
        R = _R()
        mode = turn.mode if turn is not None else None
        p = Plan(can_ask=can_ask, filler=filler_kind(text, mode, long), avoid=openers(recent))
        if topic_req and topic:                                                  # CONV-07: la proposta e' una domanda per natura
            p.can_ask, p.topic, p.topic_req = True, topic, topic_req
            p.notes.append(topic_note(topic_req, *topic))
            self.proposed.add(topic[1])
            self.proposal_turn, self.last_topic = turn_no, topic[1]
            return p
        if self.last_topic and turn_no - self.proposal_turn == 1 and R.ACCEPTS.match(normalize(text)):
            p.notes.append(R.TEXT["accepted"].format(t=self.last_topic))         # CONV-07: «ok, va bene» subito dopo la proposta: si entra in quella, non in un'altra
        if turn is None and long is None and not can_ask:                        # (le mosse hanno gia' la loro regola; quiz e spiegazioni anche)
            p.notes.append(R.TEXT["q_no"])
        if delicate:
            return p                                                             # CONV-14: niente reazioni, parole del parlato, pareri, carattere
        opts = options(text)
        if opts:
            p.options = opts
            if kept:
                p.notes.append(R.TEXT["kept"].format(a=opts[0], b=opts[1], p=kept))
        if mode in ("parere", "posizione"):
            d = ch.get("diretta", 0.0)
            if d >= 0.5 or d <= -0.5:
                p.notes.append(R.TEXT["direct" if d >= 0.5 else "soft"])
        if mode in (None, "chiacchiera", "posizione") and not mood and disagree_ok(text) and self.rng.random() < 0.6 + 0.2 * ch.get("diretta", 0.0):
            p.notes.append(R.TEXT["disagree"])
        if not DECORATE or mood or long:
            return p
        if mode == "chiacchiera":
            p.reaction = reaction(text, self.rng, recent, ch)
            if p.reaction:
                p.notes.append(R.TEXT["reacted"].format(r=p.reaction))
        if not p.reaction and mode != "risonanza":
            firsts = {normalize(r).split()[0] for r in recent if normalize(r).split()}
            p.marker = marker(mode, self.rng, firsts, ch)
        return p
