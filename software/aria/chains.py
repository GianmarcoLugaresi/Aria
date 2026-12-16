"""0.5 — Più cose con una frase sola.

- GIORNO-03, routine: «buonanotte» (dalle 19 alle 4) ferma la musica, abbassa il volume e mette la sveglia; «buongiorno» (dalle 4 a mezzogiorno,
  come prima frase) fa il briefing e poi mette la musica. Una volta per notte e una per mattina; i passi si cambiano in cfg["routines"].
- BASE-02, frasi tue: una frase inventata fa partire i suoi passi (cfg["frasi"]: {"serata film": ["abbassa il volume al 30", "apri Netflix"]}).
- GIORNO-04, comandi doppi: «apri Safari e vai su GitHub», «metti un timer di 10 minuti e la musica»: le due cose, in ordine.

Le regole sono le stesse per tutte e tre (le applica conversation._run_chain):
- ogni passo e' una frase normale, capita dallo stesso riconoscimento dei comandi detti a voce (e mai di nuovo da routine, frasi o divisione: niente giri);
- partono da soli SOLO i comandi innocui (CHAIN_SAFE). Telefonare, scrivere, premere, stampare, la casa, i file: li chiedi tu, uno alla volta;
- se un passo chiede qualcosa (a che ora?) la catena si ferma li' e la domanda la fa Aria: la risposta la dai tu, mai un «sì» automatico.
"""
from __future__ import annotations

import datetime as dt
import itertools
import re
from typing import Callable

from . import confirm, i18n
from .textutil import ToolCall, is_stop_command, normalize

# i comandi che una catena puo' far partire da sola: innocui, e la risposta e' gia' una frase da dire (niente testi scritti da altri, niente azioni
# sul Mac o verso altre persone, niente file)
CHAIN_SAFE = frozenset({"MUSICA", "VOLUME", "TIMER", "TIMER_STATO", "TIMER_ANNULLA", "METEO", "ORA", "DATA", "AGENDA", "BRIEFING",
                        "PROMEMORIA", "PROMEMORIA_LISTA", "EVENTO", "LISTA", "NOTA", "APRI_APP", "WEB", "MAPPA",
                        "CALCOLA", "CONVERTI", "CRONOMETRO", "POMODORO", "SVEGLIA_GENTILE"})
# nei comandi doppi, in piu', niente comandi con dentro un testo libero (promemoria, impegni, note, liste, conti): una «e» li' fa parte del testo
DOUBLE_SAFE = CHAIN_SAFE - {"PROMEMORIA", "EVENTO", "LISTA", "NOTA", "CALCOLA", "CONVERTI", "SVEGLIA_GENTILE"}
# per il verbo sottinteso («metti un timer e LA MUSICA»): solo comandi senza nomi o testi dentro
_CLOSED = {"VOLUME", "METEO", "ORA", "DATA", "AGENDA", "BRIEFING", "TIMER_STATO", "TIMER_ANNULLA", "PROMEMORIA_LISTA", "CRONOMETRO", "POMODORO"}
MAX_STEPS = 8
MAX_PARTS = 3
ROUTINES_DEFAULT = True          # (le prove le spengono: i «buongiorno» e «buonanotte» delle altre prove non devono dipendere dall'ora in cui girano)

_DEFAULTS = {
    "it": {"buonanotte": ["ferma la musica", "abbassa il volume al 30", "metti la sveglia"],
           "buongiorno": ["fammi il briefing", "metti la musica"]},
    "en": {"buonanotte": ["stop the music", "turn the volume down to 30", "set the alarm"],
           "buongiorno": ["give me the briefing", "play some music"]},
}


def _t(text: str) -> str:
    return re.sub(r"\s+", " ", normalize(text)).strip()


# ------------------------------------------------------------------------------------------------ GIORNO-03 routine
_NIGHT_IT = re.compile(r"^(?:(?:aria|ok|okay|allora|bene|dai|ciao|beh|e|io)\s+)*"
                       r"(?:buonanotte|buona notte|notte notte|(?:me ne )?vado a (?:letto|dormire|nanna)|a nanna)"
                       r"(?:\s+(?:aria|a tutti|a te|anche a te|allora|cara))*$")
_MORNING_IT = re.compile(r"^(?:(?:aria|ok|ciao|allora|bene|e|ehi|hey)\s+)*(?:buongiorno|buon giorno|buondi)(?:\s+(?:aria|a te|anche a te|cara))*$")
_NIGHT_EN = re.compile(r"^(?:(?:aria|ok|okay|alright|well|so|hey)\s+)*"
                       r"(?:good ?night|night night|nighty night|(?:i m|im|i am) (?:off|going) to (?:bed|sleep)|off to bed|time for bed|bedtime)"
                       r"(?:\s+(?:aria|everyone|all|then))*$")
_MORNING_EN = re.compile(r"^(?:(?:aria|ok|okay|hey|hi|well|so)\s+)*(?:good morning|morning)(?:\s+(?:aria|everyone|all))*$")


def routine_kind(text: str, now: dt.datetime) -> str | None:
    """«buonanotte» la sera (19-4) o «buongiorno» la mattina (4-12), detti da soli (con «Aria», «ok», «allora» intorno): quale routine. Fuori
    orario restano un saluto e basta."""
    t = _t(text)
    if not t or len(t.split()) > 8:
        return None
    night, morning = (_NIGHT_EN, _MORNING_EN) if i18n.is_en() else (_NIGHT_IT, _MORNING_IT)
    if night.match(t) and (now.hour >= 19 or now.hour < 4):
        return "buonanotte"
    if morning.match(t) and 4 <= now.hour < 12:
        return "buongiorno"
    return None


def day_key(kind: str, now: dt.datetime) -> dt.date:
    """Una volta per notte (le 23:50 e l'una e mezza sono la stessa notte) e una volta per mattina."""
    return (now - dt.timedelta(hours=4)).date() if kind == "buonanotte" else now.date()


def routines_on(cfg: dict) -> bool:
    r = cfg.get("routines")
    return bool(r.get("attive", ROUTINES_DEFAULT)) if isinstance(r, dict) else ROUTINES_DEFAULT


def _steps(v) -> list[str] | None:
    """I passi scritti nelle Impostazioni: una lista di frasi, oppure un testo con una frase per riga (o separate da «;»)."""
    if v is None:
        return None
    if isinstance(v, str):
        v = re.split(r"[;\n]+", v)
    if not isinstance(v, (list, tuple)):
        return None
    return [str(s).strip() for s in v if str(s).strip()][:MAX_STEPS]


def routine_steps(cfg: dict, kind: str) -> list[str]:
    """I passi della routine: quelli scelti nelle Impostazioni, altrimenti quelli di fabbrica (nella lingua di Aria). Una lista vuota la spegne."""
    r = cfg.get("routines") if isinstance(cfg.get("routines"), dict) else {}
    mine = _steps(r.get(kind))
    return mine if mine is not None else list(_DEFAULTS["en" if i18n.is_en() else "it"][kind])


def is_alarm_step(said: str) -> bool:
    """«metti la sveglia» senza orario, in una routine: la sveglia di domattina (se c'e' gia' lo dice, se no chiede a che ora)."""
    return bool(re.search(r"\b(?:sveglia|svegliami|alarm|wake me)\b", _t(said)))


def is_lowering(said: str) -> bool:
    """«abbassa il volume al 30»: abbassa e basta (se il volume e' gia' piu' basso, non lo alza)."""
    return bool(re.match(r"^(?:abbassa|abbassami|lower|turn (?:the )?volume down|turn down|turn it down)\b", _t(said)))


# ------------------------------------------------------------------------------------------------ BASE-02 frasi tue
_CALL = re.compile(r"^(?:(?:ehi|hey|ok|okay|ciao|hi)\s+)?(?:aria\s+)?(.*?)(?:\s+(?:aria|per favore|grazie|please|thanks|thank you))*$")


def _bare(t: str) -> str:
    m = _CALL.match(t)
    return (m.group(1) if m else t).strip()


def macro_key_ok(key: str) -> bool:
    """Una frase tua vale se ha almeno due parole e non si confonde con un «sì», un «no», uno «stop» o un «lascia stare» (servono ad altro:
    rispondere a una domanda, fermare Aria)."""
    from . import intent
    k = _bare(_t(key))
    if len(k.split()) < 2:
        return False
    return not (confirm.is_yes(k) or confirm.is_no(k) or confirm.half_yes(k) or is_stop_command(k) or intent.slot_cancelled(k))


def macro_steps(cfg: dict, text: str) -> list[str] | None:
    """Se la frase e' una delle frasi tue (tutta, a parte «Aria» e «per favore»), i suoi passi."""
    frasi = cfg.get("frasi")
    if not isinstance(frasi, dict) or not frasi:
        return None
    t = _bare(_t(text))
    if not t:
        return None
    for key, steps in frasi.items():
        if isinstance(key, str) and _bare(_t(key)) == t and macro_key_ok(key):
            return _steps(steps) or None
    return None


# ------------------------------------------------------------------------------------------------ GIORNO-04 comandi doppi
_JOIN = {"it": re.compile(r"(?:\s*,\s*|\s+)(?:e poi|e anche|e|poi)\s+", re.I),
         "en": re.compile(r"(?:\s*,\s*|\s+)(?:and then|and also|and|then)\s+", re.I)}
_VERBS = {
    "it": {"apri", "aprimi", "chiudi", "metti", "mettimi", "rimetti", "vai", "accendi", "spegni", "alza", "abbassa", "ferma", "riprendi", "imposta",
           "fai", "fammi", "dimmi", "leggi", "leggimi", "cerca", "cercami", "avvia", "controlla", "suona", "togli", "riproduci", "passa", "salta",
           "lancia", "mostra", "mostrami", "attiva", "disattiva", "segna", "aggiungi", "ricordami", "crea", "scrivi", "programma", "svegliami",
           "portami", "trova", "trovami", "annulla", "cancella", "sposta", "manda", "chiama", "pausa", "stoppa", "silenzia", "azzera"},
    "en": {"open", "close", "put", "play", "pause", "stop", "resume", "set", "turn", "start", "go", "show", "tell", "give", "read", "search",
           "look", "find", "launch", "skip", "mute", "unmute", "check", "add", "remind", "create", "make", "write", "wake", "cancel", "call", "text",
           "send", "lower", "raise", "navigate", "take", "switch"},
}
_QUESTIONS = {"it": {"che", "quanto", "quanta", "quanti", "quante", "quando", "come", "com", "dove", "qual", "quale", "chi"},
              "en": {"what", "whats", "how", "when", "where", "which", "who", "is", "are", "do", "does", "will"}}
_ARTICLE = {"it": re.compile(r"^(?:il|lo|la|i|gli|le|l|un|uno|una|del|dello|della|dei|degli|delle|un po)\b"),
            "en": re.compile(r"^(?:the|a|an|some|my)\b")}
# «alle 7 e mezza», «un'ora e un quarto», «e 30»: la «e» di un orario o di una durata, non un secondo comando
_NUMBERISH = {"it": re.compile(r"^(?:mezz[ao]|un quarto|tre quarti|\d|uno|due|tre|quattro|cinque|sei|sette|otto|nove|dieci|undici|dodici|tredici|"
                               r"quattordici|quindici|sedici|venti\w*|trenta\w*|quaranta\w*|cinquanta\w*|un (?:minuto|secondo|ora)|una (?:ora|mezz))\b"),
              "en": re.compile(r"^(?:a half|half|a quarter|quarter|\d|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|fifteen|twenty\w*|"
                               r"thirty\w*|forty\w*|fifty\w*|a (?:minute|second)|an hour)\b")}


def _lang() -> str:
    return "en" if i18n.is_en() else "it"


def _lead(part: str) -> str | None:
    """Il verbo (all'imperativo) con cui comincia un pezzo, com'e' scritto: «metti», «turn on». None se comincia in un altro modo."""
    words = part.split()
    if not words:
        return None
    first = _t(words[0])
    if first not in _VERBS[_lang()]:
        return None
    if _lang() == "en" and len(words) > 1 and _t(words[1]) in ("on", "up", "down", "off", "me"):
        return " ".join(words[:2])
    return words[0]


def _starts_command(part: str) -> bool:
    words = _t(part).split()
    return bool(words) and (words[0] in _VERBS[_lang()] or words[0] in _QUESTIONS[_lang()])


def _closed(call: ToolCall) -> bool:
    """Un comando senza nomi o testi dentro: va bene anche col verbo sottinteso («e la musica» -> MUSICA play; «e il sugo» no)."""
    if call.name in _CLOSED:
        return True
    if call.name == "MUSICA":
        return ":" not in call.arg.split("|")[0]
    if call.name == "TIMER":
        dur, _, label = call.arg.partition("|")
        return bool(dur.strip()) and not label.strip()
    return False


def split_double(text: str, detect: Callable[[str], ToolCall | None]) -> list[tuple[str, ToolCall]] | None:
    """«apri Safari e vai su GitHub» -> [(«apri Safari», APRI_APP), («vai su GitHub», APRI_APP)]. Al massimo tre pezzi; ogni pezzo deve essere un
    comando innocuo e senza testo libero (DOUBLE_SAFE). Un pezzo senza verbo prende quello di prima solo se diventa un comando diverso e «chiuso»
    («metti un timer di 10 minuti e la musica»); i numeri («alle 7 e mezza») non si dividono mai. Se le divisioni possibili sono due, nessuna."""
    lang = _lang()
    raw = re.sub(r"\s+", " ", text.strip().strip(" .!?;"))
    raw = re.sub(r"^(?:(?:ehi|hey|ok|okay|ciao)\s*,?\s+)?(?:aria\s*,?\s+)?(?:per favore|please)?\s*,?\s*", "", raw, flags=re.I)
    if not raw or len(raw.split()) > 24 or not _starts_command(raw):
        return None
    joins = list(_JOIN[lang].finditer(raw))
    if not joins or len(joins) > 4:
        return None
    best: list[list[tuple[str, ToolCall]]] = []
    for k in range(1, min(MAX_PARTS - 1, len(joins)) + 1):
        for cut in itertools.combinations(joins, k):
            bounds = [0] + [x for m in cut for x in (m.start(), m.end())] + [len(raw)]
            parts = [raw[bounds[i]:bounds[i + 1]].strip(" ,") for i in range(0, len(bounds), 2)]
            steps = _parse_parts(parts, detect, lang)
            if steps is not None:
                best.append(steps)
    if not best:
        return None
    most = max(len(s) for s in best)
    top = [s for s in best if len(s) == most]
    return top[0] if len(top) == 1 else None


def _parse_parts(parts: list[str], detect: Callable[[str], ToolCall | None], lang: str) -> list[tuple[str, ToolCall]] | None:
    out: list[tuple[str, ToolCall]] = []
    for i, part in enumerate(parts):
        if not part:
            return None
        said, inherited = part, False
        if i > 0 and not _starts_command(part):
            verb = _lead(out[-1][0])
            p = _t(part)
            if verb is None or not _ARTICLE[lang].match(p) or _NUMBERISH[lang].match(p):
                return None
            said, inherited = f"{verb} {part}", True
        elif i > 0 and _NUMBERISH[lang].match(_t(part)):
            return None
        call = detect(said)
        if call is None or call.name not in DOUBLE_SAFE:
            return None
        if inherited and (call.name == out[-1][1].name or not _closed(call)):
            return None
        out.append((said, call))
    return out


# ------------------------------------------------------------------------------------------------ le frasi che dice Aria
def not_auto(said: str) -> str:
    return i18n.pick(f"«{said}» non lo faccio in automatico: se ti serve, chiedimelo tu.", f"\"{said}\" isn't something I do automatically: ask me yourself if you need it.")


def not_understood(said: str) -> str:
    return i18n.pick(f"«{said}» non l'ho capito: controlla la frase nelle Impostazioni.", f"I didn't understand \"{said}\": check the phrase in Settings.")


def left_out(rest: list[str]) -> str:
    items = ", ".join((f"«{s}»" if not i18n.is_en() else f"\"{s}\"") for s in rest)
    return i18n.pick(f"Mi fermo un attimo: {items} dimmelo dopo, se ti serve ancora.", f"I'll stop there for now: tell me {items} afterwards if you still want it.")


def need_city() -> str:
    return i18n.pick("Il meteo non te lo so dire: non so ancora in che città sei.", "I can't tell you the weather: I don't know which city you're in yet.")


def alarm_question() -> str:
    return i18n.pick("A che ora ti sveglio domani?", "What time should I wake you tomorrow?")


def alarm_already(when: str) -> str:
    return i18n.pick(f"La sveglia c'è già: {when}.", f"Your alarm is already set: {when}.")


def alarm_partial() -> str:
    return i18n.pick("sveglia", "alarm")
