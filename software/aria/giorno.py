"""La giornata (blocco «Giorno» della 0.5): cronometro, pomodoro, cambio valute BCE, spese a voce, togliere dalle liste, abitudini e medicine,
sveglia gentile, avvisi prima degli impegni, velocità e volume della voce.

Mixin di `Tools` come powers.PowerTools: ogni funzione sta in TOOLS (nome -> metodo), le frasi le riconosce intent_plus.py.
Le cose che devono succedere a un'ora precisa passano dal pianificatore di tools.py (`schedule`, `_ev_<tipo>`).
Regole: i file si toccano solo nella cartella di Aria; per togliere righe da una lista prima si fa una copia (cartella nascosta «.aria-copie»).
"""
from __future__ import annotations

import asyncio
import datetime as dt
import json
import logging
import os
import random
import re
import sys
import time

from . import i18n
from . import profiles as P
from .macos import MacError
from .powers import ASK, CONFIRM, PASS
from .textutil import normalize, pick
from .workspace import WorkspaceError, safe_stem, stamp

log = logging.getLogger("aria.giorno")

DAILY_TOOLS = {"CRONOMETRO", "POMODORO", "CAMBIO", "SPESE", "LISTA_TOGLI", "ABITUDINE", "SVEGLIA_GENTILE", "VOCE"}
MESI = ["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre", "ottobre", "novembre", "dicembre"]


def _w(n: int) -> str:
    from .tools import words_it
    return words_it(n) if 0 <= n < 60 else str(n)


def _dur(sec: float) -> str:
    """Una durata a voce: «quarantadue secondi», «tre minuti e venti secondi», «un'ora e dodici minuti»."""
    s = int(round(sec))
    if s < 1:
        return i18n.pick("meno di un secondo", "less than a second")
    h, rest = divmod(s, 3600)
    m, s = divmod(rest, 60)
    parts = []
    if i18n.is_en():
        if h:
            parts.append(f"{_w(h)} hour{'s' if h != 1 else ''}" if h != 1 else "one hour")
        if m:
            parts.append(f"{_w(m)} minute{'s' if m != 1 else ''}" if m != 1 else "one minute")
        if s and not h:
            parts.append(f"{_w(s)} second{'s' if s != 1 else ''}" if s != 1 else "one second")
        return " and ".join(parts)
    if h:
        parts.append("un'ora" if h == 1 else f"{_w(h)} ore")
    if m:
        parts.append("un minuto" if m == 1 else f"{_w(m)} minuti")
    if s and not h:
        parts.append("un secondo" if s == 1 else f"{_w(s)} secondi")
    return " e ".join(parts)


def _atomic_json(path: str, data) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def _read_json(path: str | None, default):
    if not path or not os.path.exists(path):
        return default
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, type(default)) else default
    except (OSError, ValueError):
        return default


# ------------------------------------------------------------------------------------------- spese
_CATEGORY = [                                                     # parole dette -> categoria (le altre restano come le dici)
    (r"\b(?:benzina|gasolio|diesel|carburante|pieno|metano|gpl|rifornimento|gas)\b", ("benzina", "fuel")),
    (r"\b(?:spesa|supermercato|alimentari|conad|coop|esselunga|lidl|eurospin|carrefour|groceries|grocery|supermarket)\b", ("spesa", "groceries")),
    (r"\b(?:bar|caffe|caffes|cappuccino|colazione|aperitivo|spritz|coffee|cafe|breakfast)\b", ("bar", "coffee")),
    (r"\b(?:ristorante|pizzeria|pizza|trattoria|osteria|cena fuori|pranzo fuori|sushi|kebab|restaurant|takeout|dinner out|lunch out)\b", ("ristorante", "eating out")),
    (r"\b(?:farmacia|medicine|medicinali|farmaci|pharmacy|medicine)\b", ("farmacia", "pharmacy")),
    (r"\b(?:treno|autobus|bus|metro|metropolitana|biglietto|taxi|parcheggio|autostrada|pedaggio|train|subway|parking|toll)\b", ("trasporti", "transport")),
]
_LINE = re.compile(r"^-\s*(\d{4}-\d{2}-\d{2})(?:\s+\d{1,2}:\d{2})?\s*\|\s*(?:€\s*)?([0-9]+(?:[.,][0-9]{1,2})?)\s*(?:€)?\s*\|\s*(.+?)\s*$")


def expense_category(what: str) -> str:
    t = normalize(what)
    for rx, (it, en) in _CATEGORY:
        if re.search(rx, t):
            return en if i18n.is_en() else it
    t = re.sub(r"^(?:il|lo|la|i|gli|le|l|un|una|uno|del|della|dei|delle|the|a|an|some|my)\s+", "", t).strip()
    return " ".join(t.split()[:4]) or i18n.pick("varie", "other")


def _money(x: float) -> str:
    """12.5 -> «12 euro e 50» (a voce, i numeri li dice speechify)."""
    whole, cents = int(x), int(round((x - int(x)) * 100))
    if cents == 100:
        whole, cents = whole + 1, 0
    if i18n.is_en():
        return f"{whole} euro" + (f" {cents}" if cents else "") if whole else f"{cents} cents"
    return f"{whole} euro" + (f" e {cents}" if cents else "") if whole else f"{cents} centesimi"


def _month_title(y: int, m: int) -> str:
    return i18n.pick(f"Spese {y}-{m:02d}", f"Expenses {y}-{m:02d}")


def _month_name(m: int) -> str:
    if i18n.is_en():
        from .speech_en import MONTHS
        return MONTHS[m - 1]
    return MESI[m - 1]


# ------------------------------------------------------------------------------------------- abitudini
_MEDICINE = re.compile(r"\b(?:pillol\w*|pastigli\w*|compress\w*|medicin\w*|farmac\w*|antibiotic\w*|gocce|goccine|insulina|sciroppo|cortison\w*|antidolorific\w*|tachipirina|"
                       r"aspirina|ibuprofene|antistaminic\w*|pill|pills|tablet\w*|medicine|medication\w*|meds|antibiotics?|drops|insulin|syrup|inhaler|inalatore)\b")
_REPEAT_IT = re.compile(r"\b(?:ogni|tutti i|tutte le)\s+(?:(?P<n>\d+|[a-z]+)\s+)?(?P<u>ore|ora|minuti|minuto|giorno|giorni|mattina|mattine|sera|sere|pomeriggio|pomeriggi|notte|"
                        r"settimana|lunedi|martedi|mercoledi|giovedi|venerdi|sabato|sabati|domenica|domeniche|mezz ora|mezzora|quarto d ora|giorno feriale|giorni feriali)\b|"
                        r"\b(?:dal lunedi al venerdi|nei giorni feriali|i giorni feriali|nei feriali)\b")
_REPEAT_EN = re.compile(r"\b(?:every|each)\s+(?:(?P<n>\d+|[a-z]+)\s+)?(?P<u>hours?|minutes?|day|days|morning|evening|afternoon|night|week|weekday|weekdays|monday|tuesday|wednesday|thursday|friday|saturday|sunday|"
                        r"half hour|half an hour|quarter of an hour)\b|\b(?:daily|hourly|on weekdays|monday to friday|from monday to friday)\b")
_DAYS_IT = {"lunedi": 0, "martedi": 1, "mercoledi": 2, "giovedi": 3, "venerdi": 4, "sabato": 5, "sabati": 5, "domenica": 6, "domeniche": 6}
_DAYS_EN = {"monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3, "friday": 4, "saturday": 5, "sunday": 6}


def parse_habit(raw: str, now: dt.datetime) -> dict | None:
    """«ricordami di bere acqua ogni due ore» -> {what, every_s} ; «ogni sera alle 22 ricordami le gocce» -> {what, at: "22:00"} ;
    «tutti i lunedì alle 9 ricordami la plastica» -> {what, at, days:[0]}. None se non c'e' una ripetizione."""
    from .timeparse import parse_when
    en = i18n.is_en()
    t = normalize(raw)
    m = (_REPEAT_EN if en else _REPEAT_IT).search(t)
    if not m:
        return None
    every, days, default_at = None, None, None
    unit = (m.group("u") or "").strip()
    whole = m.group(0)
    n_txt = m.group("n")
    if en:
        from .everyday_en import number_en
        n = (number_en(n_txt) if n_txt and not n_txt.isdigit() else int(n_txt)) if n_txt else 1
        if n_txt and n is None:                                      # «every other day»: non lo gestiamo (si cerca un numero)
            return None
        if whole in ("hourly",):
            every = 3600
        elif whole in ("daily",):
            default_at = (9, 0)
        elif whole in ("on weekdays", "monday to friday", "from monday to friday") or unit in ("weekday", "weekdays"):
            days, default_at = [0, 1, 2, 3, 4], (9, 0)
        elif unit.startswith("hour"):
            every = 3600 * n
        elif unit.startswith("minute"):
            every = 60 * n
        elif unit in ("half hour", "half an hour"):
            every = 1800
        elif unit == "quarter of an hour":
            every = 900
        elif unit in ("day", "days"):
            default_at = (9, 0)
        elif unit == "morning":
            default_at = (9, 0)
        elif unit == "afternoon":
            default_at = (15, 0)
        elif unit in ("evening", "night"):
            default_at = (21, 0)
        elif unit == "week":
            days, default_at = [now.weekday()], (9, 0)
        elif unit in _DAYS_EN:
            days, default_at = [_DAYS_EN[unit]], (9, 0)
    else:
        from .tools import it_number
        n = (it_number(n_txt) if n_txt and not n_txt.isdigit() else int(n_txt)) if n_txt else 1
        if n_txt and n is None:
            return None
        if whole in ("dal lunedi al venerdi", "nei giorni feriali", "i giorni feriali", "nei feriali") or unit in ("giorno feriale", "giorni feriali"):
            days, default_at = [0, 1, 2, 3, 4], (9, 0)
        elif unit in ("ore", "ora"):
            every = 3600 * n
        elif unit in ("minuti", "minuto"):
            every = 60 * n
        elif unit in ("mezz ora", "mezzora"):
            every = 1800
        elif unit == "quarto d ora":
            every = 900
        elif unit in ("giorno", "giorni"):
            default_at = (9, 0)
        elif unit in ("mattina", "mattine"):
            default_at = (9, 0)
        elif unit in ("pomeriggio", "pomeriggi"):
            default_at = (15, 0)
        elif unit in ("sera", "sere", "notte"):
            default_at = (21, 0)
        elif unit == "settimana":
            days, default_at = [now.weekday()], (9, 0)
        elif unit in _DAYS_IT:
            days, default_at = [_DAYS_IT[unit]], (9, 0)
    if every is not None and not (300 <= every <= 12 * 3600):              # meno di 5 minuti o piu' di 12 ore: non e' un'abitudine sensata
        return None
    at = None
    if every is None:
        w = parse_when(raw, now)
        if w and w.has_time:
            at = (w.dt.hour, w.dt.minute)
            if unit in ("sera", "sere", "notte", "evening", "night") and at[0] < 12:
                at = (at[0] + 12, at[1])
        else:
            at = default_at or (9, 0)
    what = _habit_what(raw)
    if not what:
        return None
    return {"what": what, "every_s": every, "at": f"{at[0]:02d}:{at[1]:02d}" if at else None, "days": days,
            "kind": "medicine" if _MEDICINE.search(normalize(what)) else "habit"}


def _habit_what(raw: str) -> str:
    en = i18n.is_en()
    s = " " + re.sub(r"\s+", " ", raw.strip(" .!?")) + " "
    if en:
        s = re.sub(r"\b(?:please|can you|could you|would you)\b", " ", s, flags=re.I)
        s = re.sub(r"\b(?:remind me|ping me|tell me|nudge me|alert me|let me know)\b", " ", s, flags=re.I)
        s = re.sub(r"(?i)\b(?:every|each)\s+(?:\w+\s+)?(?:hours?|minutes?|day|days|morning|evening|afternoon|night|week|weekdays?|monday|tuesday|wednesday|thursday|friday|saturday|sunday|half (?:an )?hour|quarter of an hour)\b|\b(?:daily|hourly|on weekdays|(?:from )?monday to friday)\b", " ", s)
        s = re.sub(r"(?i)\b(?:at|around|by)\s+\d{1,2}(?:[:.]\d{2})?\s*(?:a\.?\s?m\.?|p\.?\s?m\.?|o ?clock)?\b|\b(?:in the morning|in the evening|in the afternoon|at night|at noon|at midnight)\b", " ", s)
        s = re.sub(r"\s+", " ", s).strip(" ,.;:-")
        s = re.sub(r"(?i)^(?:to|about|that i (?:need|have) to|that)\s+", "", s).strip()
        return s[:120]
    s = re.sub(r"(?i)\b(?:per favore|per piacere|puoi|potresti)\b", " ", s)
    s = re.sub(r"(?i)\b(?:ricordami|ricordarmi|ricordati|ricorda|avvisami|avvertimi|fammi ricordare|dimmi|mi ricordi|ripetimi)\b", " ", s)
    s = re.sub(r"(?i)\b(?:ogni|tutti i|tutte le)\s+(?:\S+\s+)?(?:ore|ora|minuti|minuto|giorno|giorni|mattina|mattine|sera|sere|pomeriggio|pomeriggi|notte|settimana|luned[iì]|marted[iì]|mercoled[iì]|gioved[iì]|venerd[iì]|sabato|sabati|domenica|domeniche|mezz['’ ]?ora|quarto d['’ ]ora|giorni? feriali?)\b"
               r"|\b(?:dal luned[iì] al venerd[iì]|nei giorni feriali|i giorni feriali|nei feriali)\b", " ", s)
    s = re.sub(r"(?i)\b(?:alle|all['’]|verso le|alle ore|ore)\s*\d{1,2}(?:[:.,]\d{2})?(?:\s+e\s+(?:mezza|mezzo|un quarto|\d{1,2}))?\b|\b(?:di|la|alla|della)\s+(?:mattina|sera|notte|pomeriggio)\b|\ba mezzogiorno\b|\ba mezzanotte\b|\ball['’ ]una\b", " ", s)
    s = re.sub(r"\s+", " ", s).strip(" ,.;:-")
    s = re.sub(r"(?i)^(?:di|che devo|che)\s+", "", s).strip()
    return s[:120]


def _next_at(h: dict, now: dt.datetime, after: dt.datetime | None = None, hours: tuple[int, int] = (8, 22)) -> dt.datetime:
    """Il prossimo momento in cui scatta un'abitudine (dopo `after`, o adesso)."""
    base = after or now
    if h.get("every_s"):
        nxt = (after + dt.timedelta(seconds=h["every_s"])) if after else now + dt.timedelta(seconds=h["every_s"])
        start, end = hours
        if nxt.hour < start:
            nxt = nxt.replace(hour=start, minute=0, second=0, microsecond=0)
        elif nxt.hour >= end:
            nxt = (nxt + dt.timedelta(days=1)).replace(hour=start, minute=0, second=0, microsecond=0)
        return nxt
    hh, mm = (int(x) for x in (h.get("at") or "09:00").split(":"))
    cand = base.replace(hour=hh, minute=mm, second=0, microsecond=0)
    if cand <= base:
        cand += dt.timedelta(days=1)
    days = h.get("days")
    for _ in range(8):
        if not days or cand.weekday() in days:
            break
        cand += dt.timedelta(days=1)
    return cand


def _say_rule(h: dict) -> str:
    """Come si dice la ripetizione: «ogni due ore», «ogni giorno alle otto», «ogni lunedì alle nove»."""
    from .powers import _at
    en = i18n.is_en()
    if h.get("every_s"):
        s = h["every_s"]
        if s % 3600 == 0:
            n = s // 3600
            return ("every hour" if n == 1 else f"every {_w(n)} hours") if en else ("ogni ora" if n == 1 else f"ogni {_w(n)} ore")
        n = s // 60
        return f"every {_w(n)} minutes" if en else ("ogni mezz'ora" if n == 30 else f"ogni {_w(n)} minuti")
    hh, mm = (int(x) for x in (h.get("at") or "09:00").split(":"))
    at = _at(hh, mm)
    days = h.get("days")
    if days == [0, 1, 2, 3, 4]:
        return f"on weekdays {at}" if en else f"dal lunedì al venerdì {at}"
    if days and len(days) == 1:
        from .timeparse import GIORNI
        from .speech_en import DAYS
        return f"every {DAYS[days[0]]} {at}" if en else (f"ogni {GIORNI[days[0]]} {at}")
    return f"every day {at}" if en else f"ogni giorno {at}"


def _remind_phrase(what: str) -> str:
    """«bere acqua» -> «Ti ricordo di bere acqua.»; «le gocce» -> «Ti ricordo le gocce.»"""
    w = what.strip()
    if i18n.is_en():
        verbish = bool(re.match(r"(?i)(?:take|drink|do|go|call|check|stretch|stand|walk|look|rest|eat|have|put|water|feed|brush|wash|clean|write|read|move|get|make)\b", w))
        return f"Time to {w}." if verbish else f"A reminder: {w}."
    verb = bool(re.match(r"(?i)[a-zàèéìòù]+(?:are|ere|ire|arsi|ersi|irsi|arti|erti|irti|arla|erla|irla|arlo|erlo|irlo|arle|erle|irle)\b", w))
    return f"Ti ricordo di {w}." if verb else f"Ti ricordo {w}."


_PAST_IT = {"prendere": "preso", "bere": "bevuto", "fare": "fatto", "mettere": "messo", "chiudere": "chiuso", "scrivere": "scritto", "leggere": "letto",
            "spegnere": "spento", "accendere": "acceso", "chiedere": "chiesto", "rispondere": "risposto", "correre": "corso", "vedere": "visto"}


def _done_question(what: str) -> str:
    """Il «l'hai fatto?» del richiamo: «prendere le gocce» -> «hai preso le gocce?», «le gocce» -> «hai preso le gocce?», «misurare la pressione» -> «hai misurato la pressione?»."""
    w = what.strip()
    if i18n.is_en():
        w = re.sub(r"(?i)\bmy\b", "your", w)
        if re.match(r"(?i)(?:take|drink|do|check|measure|call|walk|stretch|eat|use)\b", w):
            return f"did you {w}?"
        return f"have you taken {w}?"
    m = re.match(r"(?i)([a-zàèéìòù]+?)(are|ere|ire)\b\s*(.*)$", w)
    if m:
        verb = (m.group(1) + m.group(2)).lower()
        past = _PAST_IT.get(verb) or m.group(1).lower() + {"are": "ato", "ere": "uto", "ire": "ito"}[m.group(2).lower()]
        return f"hai {past}{' ' + m.group(3) if m.group(3) else ''}?"
    return f"hai preso {w}?"


_SPEED_MIN, _SPEED_MAX, _SPEED_STEP = 0.8, 1.3, 0.1


class DailyTools:
    TOOLS = {"CRONOMETRO": "_cronometro", "POMODORO": "_pomodoro", "CAMBIO": "_cambio", "SPESE": "_spese", "LISTA_TOGLI": "_lista_togli",
             "ABITUDINE": "_abitudine", "SVEGLIA_GENTILE": "_sveglia_gentile", "VOCE": "_voce"}

    # ------------------------------------------------------------------------------------- preferenze (settings.json)
    def _pref(self, key: str, default=None):
        rt = self.cfg.setdefault("_runtime", {})
        if key in rt:
            return rt[key]
        path = self.cfg.get("_config_path")
        if path:
            return P.load_settings(path).get(key, default)
        return default

    def _set_pref(self, key: str, value) -> None:
        self.cfg.setdefault("_runtime", {})[key] = value
        path = self.cfg.get("_config_path")
        if path:
            try:
                P.set_setting(path, key, value)
            except OSError as e:
                log.warning("impostazione %s non salvata: %s", key, e)

    def _data_path(self, name: str) -> str | None:
        d = self.cfg.get("data_dir")
        return os.path.join(d, name) if d else None

    # ===================================================================================== GIORNO-01 cronometro
    def _sw(self) -> dict:
        if getattr(self, "_sw_state", None) is None:
            d = _read_json(self._data_path("cronometro.json"), {})
            self._sw_state = {"running": bool(d.get("running")), "start": float(d.get("start", 0.0)), "acc": float(d.get("acc", 0.0)), "laps": list(d.get("laps") or [])}
        return self._sw_state

    def _sw_save(self) -> None:
        p = self._data_path("cronometro.json")
        if p:
            try:
                _atomic_json(p, self._sw_state)
            except OSError as e:
                log.debug("cronometro non salvato: %s", e)

    def _sw_elapsed(self) -> float:
        sw = self._sw()
        return sw["acc"] + (max(0.0, time.time() - sw["start"]) if sw["running"] else 0.0)

    async def _cronometro(self, arg: str) -> str:
        act = (arg or "start").strip().lower()
        sw = self._sw()
        el = self._sw_elapsed()
        en = i18n.is_en()
        if act == "start":
            if sw["running"]:
                return f"The stopwatch is already running: {_dur(el)} so far." if en else f"Il cronometro è già partito: siamo a {_dur(el)}."
            sw.update(running=True, start=time.time())
            self._sw_save()
            if el > 0:
                return f"Restarting from {_dur(el)}." if en else f"Riparto da {_dur(el)}."
            return pick(["Stopwatch started.", "Go! The stopwatch is running."]) if en else pick(["Cronometro partito.", "Via! Il cronometro è partito."])
        if act == "stop":
            if not sw["running"]:
                if el > 0:
                    return f"It's already stopped, at {_dur(el)}." if en else f"È già fermo, a {_dur(el)}."
                return "There's no stopwatch running." if en else "Non c'è nessun cronometro acceso."
            sw.update(running=False, acc=el, start=0.0)
            self._sw_save()
            return f"Stopped: {_dur(el)}." if en else f"Fermato: {_dur(el)}."
        if act == "stato":
            if not sw["running"] and el == 0:
                pomo = self.events_of("pomodoro")
                if pomo:
                    return await self._pomodoro("stato")
                return f"{CONFIRM}|CRONOMETRO|start|" + i18n.pick("Non c'è nessun cronometro acceso. Lo faccio partire adesso?", "There's no stopwatch running. Shall I start one now?")
            if not sw["running"]:
                return f"The stopwatch is stopped at {_dur(el)}." if en else f"Il cronometro è fermo a {_dur(el)}."
            return f"{_dur(el)[:1].upper()}{_dur(el)[1:]} so far." if en else f"Siamo a {_dur(el)}."
        if act == "azzera":
            had = el > 0
            self._sw_state = {"running": False, "start": 0.0, "acc": 0.0, "laps": []}
            self._sw_save()
            if not had:
                return "It was already at zero." if en else "Era già a zero."
            return "Stopwatch reset." if en else "Cronometro azzerato."
        if act == "giro":
            if not sw["running"]:
                return "There's no stopwatch running." if en else "Non c'è nessun cronometro acceso."
            prev = sw["laps"][-1] if sw["laps"] else 0.0
            sw["laps"].append(el)
            self._sw_save()
            n = len(sw["laps"])
            return f"Lap {_w(n)}: {_dur(el - prev)}." if en else f"Giro {_w(n)}: {_dur(el - prev)}."
        return "I didn't understand what to do with the stopwatch." if en else "Non ho capito cosa fare col cronometro."

    # ===================================================================================== GIORNO-02 pomodoro
    async def _pomodoro(self, arg: str) -> str:
        """arg = «start|25|5|4» (lavoro, pausa, giri), «stop», «stato», «salta»."""
        act, *rest = (arg or "start").split("|")
        act = act.strip().lower()
        en = i18n.is_en()
        cur = self.events_of("pomodoro")
        if act == "start":
            try:
                work = int(rest[0]) if rest and rest[0] else 25
                brk = int(rest[1]) if len(rest) > 1 and rest[1] else 5
                rounds = int(rest[2]) if len(rest) > 2 and rest[2] else 4
            except ValueError:
                work, brk, rounds = 25, 5, 4
            work, brk, rounds = max(5, min(work, 120)), max(1, min(brk, 30)), max(1, min(rounds, 12))
            if cur:
                self.cancel_events("pomodoro")
            self.schedule(time.time() + work * 60, "pomodoro", payload={"phase": "work", "round": 1, "rounds": rounds, "work": work, "brk": brk})
            if en:
                return (f"Go: {_w(work)} minutes of focus, then {_w(brk)} of break" + (f", for {_w(rounds)} rounds" if rounds > 1 else "") + ". I'll let you know.")
            return (f"Via: {_w(work)} minuti di concentrazione, poi {_w(brk)} di pausa" + (f", per {_w(rounds)} giri" if rounds > 1 else "") + ". Ti avviso io.")
        if not cur:
            if act == "stop":
                return "There's no pomodoro running." if en else "Non c'è nessun pomodoro in corso."
            return "There's no pomodoro running: say «start a pomodoro» to begin." if en else "Non c'è nessun pomodoro in corso: dimmi «fai partire un pomodoro» per cominciare."
        _tid, ev = cur[0]
        p = ev["payload"]
        left = max(60, ev["due"] - time.time())
        mins = max(1, int(round(left / 60)))
        if act == "stop":
            self.cancel_events("pomodoro")
            done = p["round"] - (1 if p["phase"] == "work" else 0)
            if en:
                return "Pomodoro stopped." + (f" You completed {_w(done)} round{'s' if done != 1 else ''}." if done else "")
            return "Pomodoro fermato." + (f" Hai fatto {_w(done)} gir{'i' if done != 1 else 'o'}." if done else "")
        if act == "salta":
            if p["phase"] != "break":
                return (f"You're in the middle of a round: the break comes in {_w(mins)} minute{'s' if mins != 1 else ''}." if en
                        else f"Adesso stai lavorando: la pausa arriva tra {_w(mins)} minut{'i' if mins != 1 else 'o'}.")
            self.cancel_events("pomodoro")
            nxt = p["round"] + 1
            self.schedule(time.time() + p["work"] * 60, "pomodoro", payload={**p, "phase": "work", "round": nxt})
            return (f"Okay, no break: round {_w(nxt)} of {_w(p['rounds'])}, {_w(p['work'])} minutes." if en
                    else f"Va bene, niente pausa: giro {_w(nxt)} di {_w(p['rounds'])}, {_w(p['work'])} minuti.")
        # stato
        if p["phase"] == "work":
            return (f"{_w(mins).capitalize()} minute{'s' if mins != 1 else ''} to the break: round {_w(p['round'])} of {_w(p['rounds'])}." if en
                    else f"Mancano {_w(mins)} minut{'i' if mins != 1 else 'o'} alla pausa: giro {_w(p['round'])} di {_w(p['rounds'])}.")
        return (f"You're on a break: back to work in {_w(mins)} minute{'s' if mins != 1 else ''}." if en
                else f"Sei in pausa: si riparte tra {_w(mins)} minut{'i' if mins != 1 else 'o'}.")

    async def _ev_pomodoro(self, _label: str, p: dict) -> str:
        en = i18n.is_en()
        if p.get("phase") == "work":
            if p["round"] >= p["rounds"]:
                n = p["rounds"]
                if en:
                    return f"Pomodoro done: {_w(n)} round{'s' if n != 1 else ''} completed. Now take a long break."
                return f"Pomodoro finito: {_w(n)} gir{'i' if n != 1 else 'o'} completat{'i' if n != 1 else 'o'}. Adesso una pausa lunga."
            self.schedule(time.time() + p["brk"] * 60, "pomodoro", payload={**p, "phase": "break"})
            if en:
                return pick([f"Break time! {_w(p['brk']).capitalize()} minutes: stand up, stretch, drink something.", f"Time for a break: {_w(p['brk'])} minutes. Get away from the screen for a bit."])
            return pick([f"Pausa! {_w(p['brk']).capitalize()} minuti: alzati, sgranchisciti, bevi qualcosa.", f"È l'ora della pausa: {_w(p['brk'])} minuti. Stacca un attimo dallo schermo."])
        nxt = p["round"] + 1
        self.schedule(time.time() + p["work"] * 60, "pomodoro", payload={**p, "phase": "work", "round": nxt})
        if en:
            return f"Back to it: round {_w(nxt)} of {_w(p['rounds'])}, {_w(p['work'])} minutes."
        return f"Si riparte: giro {_w(nxt)} di {_w(p['rounds'])}, {_w(p['work'])} minuti."

    # ===================================================================================== GIORNO-14 cambio valute (BCE)
    async def _cambio(self, arg: str) -> str:
        from . import cambi
        parsed = cambi.parse(arg)
        if parsed is None:
            return i18n.pick("Non ho capito quali valute: dimmi per esempio «quanti dollari sono cinquanta euro».", "I didn't catch which currencies: say, for example, «how many dollars is fifty euros».")
        cache = getattr(self, "_rate_cache", None)
        if cache is None:
            cache = self._rate_cache = cambi.RateCache(self.cfg.get("data_dir"))
        today = self.now_fn().date()
        stale = False
        if not cache.fresh(today):
            try:
                r = await self.http.get(cambi.ECB_URL, timeout=8.0)
                r.raise_for_status()
                day, rates = cambi.parse_rates(r.text)
                cache.save(day, rates)
            except Exception as e:                                       # noqa: BLE001  (offline, BCE giu', XML cambiato)
                log.info("cambi BCE non scaricati: %s", e)
                if cache.load() is None:
                    from .tools import OFFLINE, OFFLINE_EN
                    return i18n.pick(OFFLINE, OFFLINE_EN)
                stale = True
        d = cache.load()
        return cambi.answer(parsed, d["day"], d["rates"], today, stale)

    # ===================================================================================== GIORNO-11 spese a voce
    async def _spese(self, arg: str) -> str:
        """arg = «add;12.5;benzina», «query;<frase>», «undo;»."""
        from .filetools import _no_workspace
        act, _, rest = (arg or "").partition(";")
        ws = self._ws()
        if ws is None:
            return _no_workspace()
        now = self.now_fn()
        en = i18n.is_en()
        if act == "add":
            amt_s, _, what = rest.partition(";")
            what, _, ago = what.partition(";")
            if ago.strip().lstrip("-").isdigit():                               # «ieri ho speso…»: la data della spesa e' ieri (anche nel file del mese giusto)
                now = now - dt.timedelta(days=min(31, abs(int(ago))))
            try:
                amount = round(float(amt_s), 2)
            except ValueError:
                return f"{ASK}|SPESE|add;;{what}|" + i18n.pick("Quanto hai speso?", "How much did you spend?")
            if not (0 < amount < 100000):
                return i18n.pick("Quella cifra non mi torna: ridimmela.", "That amount doesn't look right: tell me again.")
            cat = expense_category(what)
            title = _month_title(now.year, now.month)
            header = i18n.pick(f"Spese di {_month_name(now.month)} {now.year}", f"Expenses for {_month_name(now.month)} {now.year}")
            ws.append(title, f"- {stamp(now)} | {amount:.2f} € | {cat}", header=header)
            tot = self._expense_totals(ws, now.year, now.month)
            same = tot.get(cat, 0.0)
            if en:
                head = pick([f"Noted: {_money(amount)} for {cat}.", f"Got it, {_money(amount)} for {cat}."])
                return head + (f" This month, {cat} comes to {_money(same)}." if same > amount + 0.001 else "")
            head = pick([f"Segnato: {_money(amount)} di {cat}.", f"Fatto, {_money(amount)} di {cat}."])
            return head + (f" A {_month_name(now.month)}, di {cat} sei a {_money(same)}." if same > amount + 0.001 else "")
        if act == "undo":
            name = safe_stem(_month_title(now.year, now.month)) + ".md"
            try:
                text = ws.read(name)
            except WorkspaceError:
                return i18n.pick("Questo mese non hai ancora segnato spese.", "You haven't noted any expenses this month.")
            lines = text.splitlines()
            idx = next((i for i in range(len(lines) - 1, -1, -1) if _LINE.match(lines[i].strip())), None)
            if idx is None:
                return i18n.pick("Questo mese non hai ancora segnato spese.", "You haven't noted any expenses this month.")
            m = _LINE.match(lines[idx].strip())
            ws.replace(name, "\n".join(lines[:idx] + lines[idx + 1:]) + "\n")
            amt = float(m.group(2).replace(",", "."))
            return i18n.pick(f"Tolta l'ultima spesa: {_money(amt)} di {m.group(3)}. Ho tenuto una copia del file di prima.",
                             f"Removed the last expense: {_money(amt)} for {m.group(3)}. I kept a copy of the previous file.")
        # domanda: «quanto ho speso questo mese / a novembre / di benzina»
        y, mth, label = self._expense_period(rest, now)
        tot = self._expense_totals(ws, y, mth)
        when = label
        if not tot:
            return i18n.pick(f"{when[:1].upper() + when[1:]} non hai segnato spese.", f"{when[:1].upper() + when[1:]}, you haven't noted any expenses.")
        cat = self._expense_cat_in(rest, tot)
        if cat:
            v = tot[cat]
            return i18n.pick(f"{when[:1].upper() + when[1:]}, di {cat} hai speso {_money(v)}.", f"{when[:1].upper() + when[1:]}, you spent {_money(v)} on {cat}.")
        total = sum(tot.values())
        top = sorted(tot.items(), key=lambda kv: -kv[1])[:3]
        if en:
            parts = ", ".join(f"{_money(v)} on {k}" for k, v in top)
            return f"{when[:1].upper() + when[1:]}, you spent {_money(total)}" + (f": {parts}." if len(tot) > 1 else ".")
        parts = ", ".join(f"{_money(v)} di {k}" for k, v in top)
        return f"{when[:1].upper() + when[1:]} hai speso {_money(total)}" + (f": {parts}." if len(tot) > 1 else ".")

    def _expense_totals(self, ws, y: int, m: int) -> dict[str, float]:
        tot: dict[str, float] = {}
        for title in (f"Spese {y}-{m:02d}", f"Expenses {y}-{m:02d}"):
            try:
                text = ws.read(safe_stem(title) + ".md")
            except WorkspaceError:
                continue
            for ln in text.splitlines():
                mm = _LINE.match(ln.strip())
                if mm:
                    cat = mm.group(3).strip()
                    tot[cat] = tot.get(cat, 0.0) + float(mm.group(2).replace(",", "."))
        return tot

    def _expense_period(self, text: str, now: dt.datetime) -> tuple[int, int, str]:
        t = normalize(text)
        en = i18n.is_en()
        if re.search(r"\b(?:mese scorso|scorso mese|last month|previous month)\b", t):
            y, m = (now.year, now.month - 1) if now.month > 1 else (now.year - 1, 12)
            return y, m, i18n.pick("il mese scorso", "last month")
        from .speech_en import MONTHS
        names = [n.lower() for n in MONTHS] if en else MESI
        for i, n in enumerate(names):
            if re.search(rf"\b{n}\b", t):
                y = now.year if i + 1 <= now.month else now.year - 1
                return y, i + 1, (f"in {n.capitalize()}" if en else f"a {n}")
        return now.year, now.month, i18n.pick("questo mese", "this month")

    def _expense_cat_in(self, text: str, tot: dict[str, float]) -> str | None:
        t = normalize(text)
        m = re.search(r"\b(?:di|per|in|al|alla|on|for)\s+(?!questo|quest|this|last|il mese|mese)(?:il\s+|la\s+|lo\s+|l\s+|the\s+)?([a-z ]+?)(?:\s+(?:questo mese|il mese scorso|this month|last month|a \w+|in \w+))?$", t)
        if not m:
            return None
        want = expense_category(m.group(1))
        if want in tot:
            return want
        said = normalize(m.group(1)).strip()
        return next((k for k in tot if normalize(k) == said), None)

    # ===================================================================================== GIORNO-05 togliere dalle liste
    def _list_title(self, which: str) -> str:
        from .filetools import _list_title_en
        return _list_title_en(which) if i18n.is_en() else f"Lista {which}"

    async def _lista_togli(self, arg: str) -> str:
        """arg = «togli;della spesa;latte e uova», «spunta;;pane», «svuota;della spesa;», «svuota!;della spesa;» (dopo il sì)."""
        from .filetools import _no_workspace, split_items
        act, which, item = (arg.split(";") + ["", ""])[:3]
        act, which, item = act.strip(), which.strip(), item.strip(" .,;")
        ws = self._ws()
        if ws is None:
            return _no_workspace()
        en = i18n.is_en()
        lists = [n for n, _s in ws.list() if re.match(r"(?i)^lista\s.+\.md$|^.+\slist\.md$", n)]
        name = None
        if which:
            name = safe_stem(self._list_title(which)) + ".md"
            if name not in lists:
                return i18n.pick(f"Non trovo la {self._list_title(which)[0].lower() + self._list_title(which)[1:]}.", f"I can't find the {self._list_title(which).lower()}.")
        items = split_items(item) if item else []
        if name is None:
            if items:                                                       # «spunta il pane»: la lista dove c'e' il pane (o quella della spesa)
                for n in lists:
                    if self._find_items(ws.read(n), items):
                        name = n
                        break
            if name is None:
                default = safe_stem(self._list_title("shopping" if en else "della spesa")) + ".md"
                name = default if default in lists else (lists[0] if len(lists) == 1 else None)
            if name is None:
                return i18n.pick("Non trovo una lista con quella voce.", "I can't find a list with that item.")
        text = ws.read(name)
        spoken = ws.display(name)
        spoken = spoken[0].lower() + spoken[1:]
        first = text.lstrip().splitlines()[0] if text.strip() else ""
        if not first.startswith("# ") or normalize(first[2:]) != normalize(ws.display(name)):
            return i18n.pick(f"La «{ws.display(name)}» non l'ho scritta io: non la modifico. La cambi tu aprendo il file.",
                             f"I didn't write \"{ws.display(name)}\": I won't change it. You can edit the file yourself.")
        lines = text.splitlines()
        if act in ("svuota", "svuota!"):
            n_items = sum(1 for ln in lines if re.match(r"^\s*-\s*\[[ xX]\]\s+", ln))
            if not n_items:
                return i18n.pick(f"La {spoken} è già vuota.", f"The {spoken} is already empty.")
            if act == "svuota":
                return f"{CONFIRM}|LISTA_TOGLI|svuota!;{which or self._which_of(name)};|" + i18n.pick(
                    f"Tolgo tutte le voci dalla {spoken}? Sono {_w(n_items)}.", f"Shall I remove all the items from the {spoken}? There are {_w(n_items)}.")
            keep = [ln for ln in lines if not re.match(r"^\s*-\s*\[[ xX]\]\s+", ln)]
            ws.replace(name, "\n".join(keep).rstrip() + "\n")
            return i18n.pick(f"Fatto, la {spoken} è vuota. Ho tenuto una copia di com'era.", f"Done, the {spoken} is empty. I kept a copy of how it was.")
        if not items:
            return f"{ASK}|LISTA_TOGLI|{act};{which};|" + i18n.pick("Cosa tolgo dalla lista?", "What should I take off the list?")
        found = self._find_items(text, items)
        if not found:
            names = [re.sub(r"^\s*-\s*\[[ xX]\]\s+", "", ln).strip() for ln in lines if re.match(r"^\s*-\s*\[ \]\s+", ln)]
            said = ", ".join(items)
            if en:
                return f"\"{said}\" isn't on the {spoken}." + (f" There's: {', '.join(names[:6])}." if names else "")
            return f"Nella {spoken} non trovo «{said}»." + (f" Ci sono: {', '.join(names[:6])}." if names else "")
        out = []
        for i, ln in enumerate(lines):
            if i not in found:
                out.append(ln)
            elif act == "spunta":
                out.append(re.sub(r"\[\s\]", "[x]", ln, count=1))                   # («togli»: la riga non si ricopia)
        ws.replace(name, "\n".join(out).rstrip() + "\n")
        hit = [re.sub(r"^\s*-\s*\[[ xX]\]\s+", "", lines[i]).strip() for i in sorted(found)]
        said = hit[0] if len(hit) == 1 else (", ".join(hit[:-1]) + i18n.pick(" e ", " and ") + hit[-1])
        missing = [it for it in items if not any(self._same_item(it, h) for h in hit)]
        tail = (i18n.pick(f" «{', '.join(missing)}» non c'era.", f" \"{', '.join(missing)}\" wasn't there.") if missing else "")
        if act == "spunta":
            return i18n.pick(f"Spuntato: {said}.", f"Ticked off: {said}.") + tail
        return i18n.pick(f"Tolto dalla {spoken}: {said}.", f"Taken off the {spoken}: {said}.") + tail

    def _which_of(self, name: str) -> str:
        stem = os.path.splitext(name)[0]
        return re.sub(r"(?i)^lista\s+", "", stem) if not i18n.is_en() else re.sub(r"(?i)\s+list$", "", stem)

    @staticmethod
    def _same_item(a: str, b: str) -> bool:
        def key(s: str) -> str:
            s = normalize(s)
            s = re.sub(r"^(?:il|lo|la|i|gli|le|l|un|una|uno|del|dello|della|dei|degli|delle|the|a|an|some)\s+", "", s).strip()
            return " ".join(w[:-1] if len(w) > 3 and w[-1] in "aeios" else w for w in s.split())          # uovo/uova, mela/mele, egg/eggs
        return bool(key(a)) and key(a) == key(b)

    def _find_items(self, text: str, items: list[str]) -> set[int]:
        found = set()
        for i, ln in enumerate(text.splitlines()):
            m = re.match(r"^\s*-\s*\[[ xX]\]\s+(.+)$", ln)
            if m and any(self._same_item(it, m.group(1)) for it in items):
                found.add(i)
        return found

    # ===================================================================================== GIORNO-12 abitudini e medicine
    def _habits_path(self) -> str | None:
        return self._data_path("abitudini.json")

    def _habits(self) -> list[dict]:
        if getattr(self, "_habit_list", None) is None:
            self._habit_list = [h for h in _read_json(self._habits_path(), []) if isinstance(h, dict) and h.get("what")]
        return self._habit_list

    def _habits_save(self) -> None:
        p = self._habits_path()
        if p:
            try:
                _atomic_json(p, self._habits())
            except OSError as e:
                log.warning("abitudini non salvate: %s", e)

    def _habit_hours(self) -> tuple[int, int]:
        v = self._pref("habit_hours", [8, 22])
        try:
            return int(v[0]), int(v[1])
        except (TypeError, ValueError, IndexError):
            return 8, 22

    def _arm_habit(self, h: dict, after: dt.datetime | None = None) -> None:
        now = dt.datetime.now()
        nxt = _next_at(h, now, after, self._habit_hours())
        self.cancel_events("abitudine", lambda ev: ev["payload"].get("id") == h["id"])
        self.schedule(nxt.timestamp(), "abitudine", label=h["what"], payload={"id": h["id"]}, persist=False)

    def _rearm(self) -> int:
        """All'avvio: ogni abitudine attiva riparte dal prossimo appuntamento (non stanno in timers.json: si ricalcolano)."""
        n = 0
        for h in self._habits():
            if h.get("active", True):
                self._arm_habit(h)
                n += 1
        return n

    async def _abitudine(self, arg: str) -> str:
        """arg = «nuova;<frase>», «lista;», «togli;<cosa>», «fatto;<frase>»."""
        act, _, rest = (arg or "").partition(";")
        en = i18n.is_en()
        if act == "nuova":
            h = parse_habit(rest, self.now_fn())
            if h is None:
                return f"{ASK}|ABITUDINE|nuova;{rest}|" + i18n.pick("Ogni quanto te lo ricordo?", "How often should I remind you?")
            import uuid
            h.update(id=uuid.uuid4().hex[:10], active=True, created=time.time(), done=[])
            same = [x for x in self._habits() if x.get("active", True) and normalize(x["what"]) == normalize(h["what"])]
            for x in same:
                x["active"] = False                                             # «ogni tre ore» dopo «ogni due ore»: vale l'ultima
                self.cancel_events("abitudine", lambda ev, i=x["id"]: ev["payload"].get("id") == i)
            self._habits().append(h)
            self._habits_save()
            self._arm_habit(h)
            rule = _say_rule(h)
            note = ""
            if h.get("every_s"):
                a, b = self._habit_hours()
                note = i18n.pick(f", solo dalle {_w(a)} alle {_w(b)}", f", only from {_w(a)} to {_w(b)}")
            ack = i18n.pick(" Quando l'hai presa, dimmi «fatto».", " When you've taken it, tell me «done».") if h["kind"] == "medicine" else ""
            if en:
                return f"Okay: {rule}{note}, I'll remind you to {h['what']}.{ack}" if not h["what"].lower().startswith(("the ", "my ")) else f"Okay: {rule}{note}, I'll remind you about {h['what']}.{ack}"
            verb = bool(re.match(r"(?i)[a-zàèéìòù]+(?:are|ere|ire|arsi|ersi|irsi)\b", h["what"]))
            return f"Va bene: {rule}{note} ti ricordo {'di ' if verb else ''}{h['what']}.{ack}"
        if act == "lista":
            act_h = [h for h in self._habits() if h.get("active", True)]
            if not act_h:
                return i18n.pick("Non hai promemoria ripetuti.", "You don't have any repeating reminders.")
            parts = [f"{h['what']} {_say_rule(h)}" for h in act_h[:5]]
            return (i18n.pick("Ti ricordo: ", "I remind you: ") + "; ".join(parts) + ".")
        if act == "togli":
            want = normalize(_habit_what(rest) or rest)
            act_h = [h for h in self._habits() if h.get("active", True)]
            hit = [h for h in act_h if want and (want in normalize(h["what"]) or normalize(h["what"]) in want or
                                                 set(w for w in want.split() if len(w) > 3) & set(normalize(h["what"]).split()))]
            if not hit and len(act_h) == 1 and not want:
                hit = act_h
            if not hit:
                return PASS if not act_h else i18n.pick("Non trovo un promemoria ripetuto con quel nome.", "I can't find a repeating reminder like that.")
            for h in hit:
                h["active"] = False
                self.cancel_events("abitudine", lambda ev, i=h["id"]: ev["payload"].get("id") == i)
            self._habits_save()
            return i18n.pick(f"Va bene, non ti ricordo più {hit[0]['what']}.", f"Okay, I won't remind you about {hit[0]['what']} any more.")
        if act == "fatto":
            pend = getattr(self, "_habit_pending", None)
            if not pend or time.time() - pend[1] > 60 * 60:
                return PASS                                                     # «fatto» senza un promemoria appena detto: non e' per me
            hid = pend[0]
            self._habit_pending = None
            self.cancel_events("abitudine_richiamo", lambda ev: ev["payload"].get("id") == hid)
            for h in self._habits():
                if h["id"] == hid:
                    h.setdefault("done", []).append(time.time())
                    h["done"] = h["done"][-60:]
                    self._habits_save()
                    today = sum(1 for x in h["done"] if dt.datetime.fromtimestamp(x).date() == dt.date.today())
                    if h.get("every_s") and today > 1:
                        return i18n.pick(f"Segnato: oggi siamo a {_w(today)}.", f"Noted: that's {_w(today)} today.")
                    return pick(["Segnato.", "Bene, segnato.", "Perfetto."]) if not en else pick(["Noted.", "Good, noted.", "Great."])
            return pick(["Segnato.", "Bene."]) if not en else "Noted."
        return PASS

    async def _ev_abitudine(self, _label: str, p: dict) -> str:
        h = next((x for x in self._habits() if x["id"] == p.get("id") and x.get("active", True)), None)
        if h is None:
            return ""
        h["last"] = time.time()
        self._arm_habit(h, after=dt.datetime.now())
        if h["kind"] == "medicine":                                              # solo qui si aspetta un «fatto» (per un'ora): dopo «bevi acqua» no
            self._habit_pending = (h["id"], time.time())
            self.schedule(time.time() + 15 * 60, "abitudine_richiamo", label=h["what"], payload={"id": h["id"]}, persist=False)
            return _remind_phrase(h["what"]) + i18n.pick(" Dimmi «fatto» quando l'hai presa.", " Tell me «done» when you've taken it.")
        return _remind_phrase(h["what"])

    async def _ev_abitudine_richiamo(self, _label: str, p: dict) -> str:
        pend = getattr(self, "_habit_pending", None)
        if not pend or pend[0] != p.get("id"):
            return ""                                                           # ha gia' detto «fatto»
        h = next((x for x in self._habits() if x["id"] == p.get("id")), None)
        if h is None:
            return ""
        return i18n.pick(f"Te lo richiedo una volta sola: {_done_question(h['what'])}", f"Asking just once more: {_done_question(h['what'])}")

    # ===================================================================================== GIORNO-13 sveglia gentile
    async def _sveglia_gentile(self, arg: str) -> str:
        from .timeparse import parse_when, say_when
        now = self.now_fn()
        t = normalize(arg)
        if re.match(r"^(?:annulla|cancella|togli|elimina|cancel|remove|delete)\b", t):
            n = self.cancel_events("sveglia_gentile")
            return (i18n.pick("Fatto, ho tolto la sveglia.", "Done, I've removed the alarm.") if n else i18n.pick("Non c'è nessuna sveglia gentile.", "There's no gentle alarm set."))
        w = parse_when(arg, now)
        if not w or not w.has_time:
            return f"{ASK}|SVEGLIA_GENTILE|{arg.replace('|', ' ')}|" + i18n.pick("A che ora ti sveglio?", "What time should I wake you?")
        when = morning_alarm(w.dt, arg, now)
        music = not re.search(r"\b(?:senza musica|without music|no music)\b", t)
        self.cancel_events("sveglia_gentile", lambda ev: abs(ev["due"] - when.timestamp()) < 60)
        self.schedule(when.timestamp(), "sveglia_gentile", payload={"music": music})
        said = say_when(when, True, now)
        if i18n.is_en():
            return f"Okay, {said} I'll wake you gently" + (", with music slowly getting louder." if music else ".")
        return f"Va bene, {said} ti sveglio piano" + (", con la musica che sale piano piano." if music else ".")

    async def _ev_sveglia_gentile(self, _label: str, _p: dict) -> str:
        return ""                                                                # la fa Aria (conversation.gentle_alarm): musica, voce, briefing

    async def music_ramp(self, stop: asyncio.Event | None = None, seconds: float = 75.0, start: int = 6, target: int | None = None, steps: int = 8) -> bool:
        """Fa partire Musica piano e alza il volume a poco a poco (sveglia gentile). False se non si puo' (Windows, Musica spenta, errore)."""
        if not self._on("music"):
            return False
        mac = self._mac()
        if getattr(mac, "is_windows", False):
            return False
        stop = stop or asyncio.Event()
        try:
            before = await self._blocking(mac.volume_get)
        except MacError as e:
            log.info("sveglia gentile: volume non leggibile (%s)", e)
            return False
        self._ramp_before = before
        target = target or max(25, min(60, int(before or 40)))
        try:
            await self._blocking(mac.volume_set, start)
            from .powers import MUSIC_SCRIPT
            await self._osa(MUSIC_SCRIPT, "play", app="Musica")
        except MacError as e:
            log.info("sveglia gentile: musica non partita (%s)", e)
            await self.volume_restore()                                          # il volume non resta al 6%: il suono di riserva si deve sentire
            return False
        for i in range(1, steps + 1):
            try:
                await asyncio.wait_for(stop.wait(), timeout=seconds / steps)
                return True                                                      # tasto, «hey Aria» o stop: la salita finisce subito
            except asyncio.TimeoutError:
                pass
            try:
                await self._blocking(mac.volume_set, int(start + (target - start) * i / steps))
            except MacError as e:
                log.info("sveglia gentile: volume non alzato (%s)", e)
                return True
        return True

    async def music_ramp_end(self) -> None:
        """Fine della salita: la musica si mette in pausa (ora parla Aria)."""
        try:
            from .powers import MUSIC_SCRIPT
            await self._osa(MUSIC_SCRIPT, "pause", app="Musica")
        except MacError as e:
            log.info("sveglia gentile: pausa della musica non riuscita (%s)", e)

    async def volume_for_briefing(self) -> None:
        """Prima del buongiorno: il volume di prima, ma non sotto il 25% (se la salita si e' fermata presto, la voce si deve sentire)."""
        before = getattr(self, "_ramp_before", None)
        if before is None:
            return
        try:
            await self._blocking(self._mac().volume_set, max(int(before), 25))
        except MacError as e:
            log.info("sveglia gentile: volume per il buongiorno non impostato (%s)", e)

    async def volume_restore(self) -> None:
        """Dopo il buongiorno il volume torna quello di prima della sveglia."""
        before = getattr(self, "_ramp_before", None)
        self._ramp_before = None
        if before is None:
            return
        try:
            await self._blocking(self._mac().volume_set, int(before))
        except MacError as e:
            log.info("sveglia gentile: volume non ripristinato (%s)", e)

    async def wake_briefing(self) -> str:
        """Dopo la sveglia: buongiorno, l'ora, il meteo e gli impegni di oggi (senza le notizie: appena svegli bastano queste)."""
        from .tools import NEED_CITY, speak_time
        now = self.now_fn()
        name = self.memory.get_profile("name") if self.memory else None
        en = i18n.is_en()
        hello = ("Good morning" if now.hour < 12 else "Hello") if en else ("Buongiorno" if now.hour < 12 else "Ciao")
        parts = [f"{hello}{', ' + name if name else ''}! {speak_time(now)}"]
        bday = self.birthday_note() if hasattr(self, "birthday_note") else ""      # compleanni di oggi e domani (MEMO-02)
        if bday:
            parts.append(bday)
        try:
            w = await self._weather(i18n.pick("oggi", "today"))
            if w and w != NEED_CITY and not w.startswith(("Non ", "I can")):
                parts.append(w)
        except Exception as e:                                                   # noqa: BLE001
            log.info("sveglia: meteo non disponibile (%s)", e)
        if self._on("calendar") and sys.platform == "darwin":
            try:
                ag = await self._agenda(i18n.pick("oggi", "today"))
                parts.append(ag)
            except (MacError, Exception) as e:                                   # noqa: BLE001
                log.info("sveglia: calendario non disponibile (%s)", e)
        return " ".join(parts)

    # ===================================================================================== GIORNO-07 avvisi prima degli impegni
    def _alert_lead(self) -> int:
        try:
            return max(1, min(60, int(self._pref("event_alert_min", 10))))
        except (TypeError, ValueError):
            return 10

    def calendar_known(self) -> bool:
        """Il calendario ha gia' risposto almeno una volta (permesso dato): solo allora lo si guarda da soli, cosi' macOS non chiede permessi a sorpresa."""
        return bool(getattr(self, "_calendar_ok", False)) or bool(self._data_path("calendario_ok") and os.path.exists(self._data_path("calendario_ok")))

    async def calendar_alerts_tick(self) -> int:
        """Legge gli impegni di oggi e arma un avviso `event_alert_min` minuti prima di ognuno (una volta sola per impegno). Restituisce quanti ne ha armati."""
        if sys.platform != "darwin" or not self._on("calendar") or not self._on("event_alerts") or not self.calendar_known():
            return 0
        try:
            running = (await self._osa('return application "Calendar" is running', timeout=6.0)).strip().lower() == "true"
        except MacError:
            running = False
        if not running:
            return 0                                                             # «tell application Calendar» la riaprirebbe ogni mezz'ora: si guarda solo se e' gia' aperta
        return self.arm_alerts(await self._events_of(self.now_fn().date()))

    def arm_alerts(self, events: list[tuple[str, bool, int, int]]) -> int:
        """Arma gli avvisi per gli impegni di OGGI (anche quando l'utente chiede «cosa ho oggi?»). Una volta sola per impegno."""
        if not self._on("event_alerts"):
            return 0
        now = self.now_fn()
        lead = self._alert_lead()
        seen = self.__dict__.setdefault("_alerted", set())
        n = 0
        for title, allday, h, m in events:
            if allday:
                continue
            start = now.replace(hour=h, minute=m, second=0, microsecond=0)
            key = f"{start:%Y-%m-%d %H:%M}|{title}"
            if key in seen or start <= now:
                continue
            at = start - dt.timedelta(minutes=lead)
            if at <= now:
                if (start - now).total_seconds() < 60:
                    continue
                at = now + dt.timedelta(seconds=2)
            self.schedule(at.timestamp(), "avviso", label=title, payload={"start": start.isoformat()}, persist=False)
            seen.add(key)
            n += 1
        return n

    async def _ev_avviso(self, label: str, p: dict) -> str:
        try:
            start = dt.datetime.fromisoformat(p.get("start", ""))
        except ValueError:
            return ""
        mins = int(round((start - self.now_fn()).total_seconds() / 60))
        if mins <= 0:
            return i18n.pick(f"È ora: «{label}».", f"It's time: \"{label}\".")
        if i18n.is_en():
            return f"In {_w(mins)} minute{'s' if mins != 1 else ''} you have \"{label}\"."
        return f"Tra {_w(mins)} minut{'i' if mins != 1 else 'o'} hai «{label}»."

    # ===================================================================================== VOCE-03 / VOCE-04 velocità e volume della voce
    def voice_speed(self) -> float:
        try:
            return max(_SPEED_MIN, min(_SPEED_MAX, float(self._pref("voice_speed", 1.0))))
        except (TypeError, ValueError):
            return 1.0

    def voice_gain(self, now: dt.datetime | None = None, soft_user: bool = False, quiet_room: bool = False) -> float:
        """Quanto forte parla: la scelta dell'utente («parla sottovoce» 0,6), e di notte (22:30-7), se tu parli piano o se la stanza e' silenziosa un po' meno."""
        now = now or self.now_fn()
        try:
            g = float(self._pref("voice_gain", 1.0))
        except (TypeError, ValueError):
            g = 1.0
        loud_until = self._pref("voice_loud_until", 0) or 0
        if self._on("night_voice") and now.timestamp() > float(loud_until):
            hm = now.hour * 60 + now.minute
            if hm >= 22 * 60 + 30 or hm < 7 * 60:
                g *= 0.55
            elif soft_user or quiet_room:
                g *= 0.75
        return max(0.25, min(1.0, g))

    def voice_loud(self) -> bool:
        """«Parla piu' forte» / «alza il volume»: la voce di Aria torna piena e stanotte niente voce bassa automatica. True se era piu' bassa."""
        was = self.voice_gain(self.now_fn()) < 0.99
        self._set_pref("voice_gain", 1.0)
        now = self.now_fn()
        nxt7 = now.replace(hour=7, minute=0, second=0, microsecond=0)
        if nxt7 <= now:
            nxt7 += dt.timedelta(days=1)
        self._set_pref("voice_loud_until", nxt7.timestamp())
        return was

    async def _voce(self, arg: str) -> str:
        """arg = lento | veloce | normale | piano (volume) | forte | volume_normale."""
        act = (arg or "").strip()
        en = i18n.is_en()
        if self.cfg.get("speaks") is False:                                      # solo testo: non promette una voce che non c'e' (solotesto.py)
            return ("I'm answering in writing only right now. To hear my voice again, open Settings and pick \"Yes\" under \"Can Aria speak?\"." if en
                    else "Adesso rispondo solo per iscritto. Se vuoi risentire la mia voce, apri le Impostazioni e scegli «Sì» dove c'è scritto «Aria può parlare?».")
        sp = self.voice_speed()
        hint = ""
        if act == "lento?":                                                      # «parla piu' piano»: si fa piu' lenta, e una volta si dice come averla piu' bassa
            act = "lento"
            if not getattr(self, "_piano_hint_done", False):
                self._piano_hint_done = True
                hint = " Se invece la volevi più bassa, dimmi «parla sottovoce»."
        if act in ("lento", "veloce"):
            new = round(sp + (_SPEED_STEP if act == "veloce" else -_SPEED_STEP), 2)
            if new < _SPEED_MIN - 1e-6:
                return "I can't go any slower than this, it would sound like a dirge." if en else "Più piano di così non vado, diventerebbe una cantilena."
            if new > _SPEED_MAX + 1e-6:
                return "I can't go any faster than this, you wouldn't understand me." if en else "Più veloce di così no, non mi capiresti più."
            self._set_pref("voice_speed", new)
            if act == "lento":
                return pick(["Okay, I'll talk more slowly.", "Sure, slower."]) if en else pick(["Va bene, parlo più lentamente.", "Ok, rallento."]) + hint
            return pick(["Okay, I'll talk faster.", "Sure, a bit quicker."]) if en else pick(["Va bene, parlo più veloce.", "Ok, accelero un po'."])
        if act == "normale":
            self._set_pref("voice_speed", 1.0)
            self._set_pref("voice_gain", 1.0)
            return "Okay, back to my normal voice." if en else "Va bene, torno alla voce di sempre."
        if act == "piano":
            self._set_pref("voice_gain", 0.6)
            return "Okay, I'll talk quietly." if en else "Va bene, parlo sottovoce."
        if act == "forte":
            self.voice_loud()
            return "Okay, I'll speak up." if en else "Va bene, parlo più forte."
        if act == "volume_normale":
            self._set_pref("voice_gain", 1.0)
            return "Okay, normal volume." if en else "Va bene, volume normale."
        return PASS


def morning_alarm(when: dt.datetime, text: str, now: dt.datetime) -> dt.datetime:
    """Una sveglia «alle 6» e' alle 6 del mattino, non del pomeriggio (le regole generali degli orari dicono «alle 5» = pomeriggio)."""
    t = normalize(text)
    m = re.search(r"\b(?:alle|ore|per le|verso le|at|for|by)\s+(\d{1,2}|[a-z]+)\b", t)
    if not m:
        return when                                                                  # «tra venti minuti», «a mezzogiorno»: niente da spostare
    w = m.group(1)
    if w.isdigit():
        hour = int(w)
    else:
        from .tools import it_number
        from .everyday_en import number_en
        hour = it_number(w) if not i18n.is_en() else number_en(w)
    if hour is None or hour > 12:
        return when                                                                  # «sveglia alle 19»: l'ha detto lui, e' sera
    if when.hour >= 13 and not re.search(r"\b(?:pomeriggio|sera|stasera|notte|stanotte|pm|p m|afternoon|evening|tonight)\b", t):
        cand = when - dt.timedelta(hours=12)
        if cand <= now:
            cand += dt.timedelta(days=1)
        return cand
    return when
