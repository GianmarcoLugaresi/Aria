"""Le funzioni di memoria della 0.5 (blocco 2), come mixin di Tools: le risposte sono frasi fisse, mai del chatbot.

  POSTO       «ho messo le chiavi nel cassetto» / «dove ho messo le chiavi?» (MEMO-01): vale l'ultima volta, detta con la data.
  COMPLEANNO  «il compleanno di Marco e' il 12 marzo» / «quando compie gli anni Marco?» / «chi compie gli anni questa settimana?» (MEMO-02).
  DIARIO      «scrivi nel diario che…» / «leggimi il diario di ieri» (MEMO-03): un file al mese nella cartella di Aria («Diario 2026-12»).
  RICORDI     «quando ti ho parlato di Marco?» / «di cosa abbiamo parlato ieri?» (MEMO-04): cita le TUE parole, con la data. Se non trova, lo dice.
  PRIVATA     «attiva / esci dalla modalita' privata» (MEMO-06): niente viene scritto (vedi memory.py); liste, timer e promemoria funzionano.
  PREFERENZE  «rispondimi piu' breve», «non chiamarmi per nome», «dammi del lei»… (MEMO-07): voci di un elenco fisso, applicate nel codice
              dove si puo' (lunghezza, nome, domande) e con frasi fisse nel prompt per il resto. Mai testo libero dell'utente nel prompt.
  PAROLA      «impara la parola Somnium» (VOCE-08): Aria ripete cosa ha capito e la compita; se e' sbagliata la fai compitare a te.
              Le forme sentite male diventano «alias» corretti a ogni frase (anche con il riconoscimento senza suggerimenti).

Le frasi che decidono quale funzione parte sono in intent_memo.py.
"""
from __future__ import annotations

import datetime as dt
import logging
import os
import re

from . import i18n
from .textutil import normalize
from .textutil import pick as _vary

log = logging.getLogger("aria.memoria")

MEMO_TOOLS = {"POSTO", "COMPLEANNO", "DIARIO", "RICORDI", "PRIVATA", "PREFERENZE", "PAROLA"}
PREF_KEYS = ("corte", "lunghe", "niente_nome", "niente_domande", "lei", "niente_battute")
MESI = ["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre", "ottobre", "novembre", "dicembre"]
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
GIORNI = ["lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "sabato", "domenica"]
DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
_PLURAL_IT = {"i", "gli", "le", "miei", "mie", "nostri", "nostre", "quei", "quegli", "quelle", "questi", "queste", "tutti", "tutte"}
_YES_IT = re.compile(r"^(?:si|esatto|giusto|esattamente|certo|perfetto|corretto|ok|okay|va bene|proprio cosi|e giusto|e corretto|e quella|bravissima|brava)\b")
_NO_IT = re.compile(r"^(?:no|non|sbagliato|nemmeno|neanche)\b")
_YES_EN = re.compile(r"^(?:yes|yeah|yep|right|correct|exactly|that s right|that s it|perfect|ok|okay|sure)\b")
_NO_EN = re.compile(r"^(?:no|nope|wrong|not quite|that s wrong|not right)\b")
_LET_IT = {"a": "a", "b": "bi", "c": "ci", "d": "di", "e": "e", "f": "effe", "g": "gi", "h": "acca", "i": "i", "j": "i lunga", "k": "cappa", "l": "elle", "m": "emme",
           "n": "enne", "o": "o", "p": "pi", "q": "cu", "r": "erre", "s": "esse", "t": "ti", "u": "u", "v": "vu", "w": "doppia vu", "x": "ics", "y": "ipsilon", "z": "zeta"}


# ----------------------------------------------------------------------------------- frasi
def day_it(day: int, month: int, year: int | None = None) -> str:
    """«il 12 marzo», «l'8 marzo», «il primo maggio» (come si dice, non come si scrive)."""
    d = "primo" if day == 1 else str(day)
    art = "l'" if day in (8, 11) else "il "
    return f"{art}{d} {MESI[month - 1]}" + (f" {year}" if year else "")


def day_en(day: int, month: int, year: int | None = None) -> str:
    return f"{MONTHS[month - 1]} {day}" + (f", {year}" if year else "")


def said_when(ts: float, now: dt.datetime) -> str:
    """Quando l'ha detto, come lo direbbe una persona: «Oggi», «Ieri», «Lunedì», «Il 3 dicembre»."""
    d = dt.datetime.fromtimestamp(ts)
    days = (now.date() - d.date()).days
    if i18n.is_en():
        if days <= 0:
            return "Today"
        if days == 1:
            return "Yesterday"
        if days == 2:
            return "The day before yesterday"
        if days < 7:
            return f"On {DAYS[d.weekday()]}"
        return "On " + day_en(d.day, d.month, d.year if d.year != now.year else None)
    if days <= 0:
        return "Oggi"
    if days == 1:
        return "Ieri"
    if days == 2:
        return "L'altro ieri"
    if days < 7:
        return GIORNI[d.weekday()].capitalize()
    s = day_it(d.day, d.month, d.year if d.year != now.year else None)
    return s[:1].upper() + s[1:]


def to_you(text: str) -> str:
    """«le mie chiavi» -> «le tue chiavi», «da mia mamma» -> «da tua mamma», «my keys» -> «your keys» (la maiuscola resta dov'era)."""
    pairs = ({"my": "your", "mine": "yours", "me": "you", "myself": "yourself", "our": "your", "i": "you"} if i18n.is_en()
             else {"mio": "tuo", "mia": "tua", "miei": "tuoi", "mie": "tue", "me": "te"})

    def rep(m):
        w = m.group(0)
        r = pairs[w.lower()]
        return r[:1].upper() + r[1:] if w[:1].isupper() and w.lower() != "i" else r
    rx = r"\b(?:" + "|".join(pairs) + r")\b"
    return re.sub(rx, rep, text, flags=re.I)


def _lower_first(s: str) -> str:
    """«Le chiavi» detto a inizio frase -> «le chiavi» (ma «Marco» resta «Marco»)."""
    w = s.split(" ", 1)[0]
    if w.lower() in {"il", "lo", "la", "l'", "i", "gli", "le", "un", "uno", "una", "mio", "mia", "miei", "mie", "the", "my", "a", "an", "our"} or w.lower().startswith("l'"):
        return s[:1].lower() + s[1:]
    return s


def _quote(text: str, n: int = 170) -> str:
    text = re.sub(r"\s+", " ", text).strip().strip("«»\"")
    if len(text) > n:
        text = text[:n].rsplit(" ", 1)[0].rstrip(",;:") + "…"
    return text


def spell(word: str) -> str:
    """La parola lettera per lettera, da dire a voce: «esse, o, emme…» (in inglese le lettere maiuscole: le voci le leggono bene)."""
    out = []
    for ch in word:
        c = normalize(ch) or ch.lower()
        if not c.strip():
            out.append(i18n.pick("spazio", "space"))
        elif i18n.is_en():
            out.append(c.upper() if c.isalpha() else c)
        else:
            out.append(_LET_IT.get(c, c) + (" accentata" if ch.lower() in "àèéìòù" else ""))
    return ", ".join(out)


def _day_range(when: str, now: dt.datetime) -> tuple[dt.datetime, dt.datetime, str] | None:
    """«ieri», «lunedì», «il 3 dicembre», «la settimana scorsa» -> (inizio, fine, come dirlo)."""
    w = normalize(when or "")
    today = dt.datetime(now.year, now.month, now.day)
    en = i18n.is_en()

    def day(d: dt.datetime, label: str):
        return d, d + dt.timedelta(days=1), label
    if w in ("", "oggi", "today", "stamattina", "stamani", "stasera", "this morning", "tonight"):
        return day(today, "Oggi" if not en else "Today")
    if w in ("ieri", "yesterday", "ieri sera", "ieri mattina", "last night"):
        return day(today - dt.timedelta(days=1), "Ieri" if not en else "Yesterday")
    if w in ("l altro ieri", "the day before yesterday"):
        return day(today - dt.timedelta(days=2), "L'altro ieri" if not en else "The day before yesterday")
    if w in ("la settimana scorsa", "last week"):
        start = today - dt.timedelta(days=today.weekday() + 7)
        return start, start + dt.timedelta(days=7), "La settimana scorsa" if not en else "Last week"
    if w in ("questa settimana", "this week"):
        start = today - dt.timedelta(days=today.weekday())
        return start, today + dt.timedelta(days=1), "Questa settimana" if not en else "This week"
    names = [normalize(g) for g in GIORNI] if not en else [d.lower() for d in DAYS]
    for i, g in enumerate(names):
        if re.search(rf"\b{g}\b", w):
            back = (today.weekday() - i) % 7 or (7 if re.search(r"\b(?:scors[oa]|last)\b", w) else 0)
            d = today - dt.timedelta(days=back)
            return day(d, (GIORNI[i].capitalize() if not en else f"On {DAYS[i]}"))
    m = re.search(r"\b(\d{1,2}|primo)\s+(?:di\s+)?(" + "|".join(MESI) + r")\b", w) if not en else \
        re.search(r"\b(" + "|".join(x.lower() for x in MONTHS) + r")\s+(\d{1,2})", w)
    if m:
        if en:
            month, d_ = [x.lower() for x in MONTHS].index(m.group(1)) + 1, int(m.group(2))
        else:
            d_, month = (1 if m.group(1) == "primo" else int(m.group(1))), MESI.index(m.group(2)) + 1
        try:
            d = dt.datetime(now.year, month, d_)
        except ValueError:
            return None
        if d > today:
            d = d.replace(year=now.year - 1)
        s = day_it(d_, month) if not en else "On " + day_en(d_, month)
        return day(d, s[:1].upper() + s[1:])
    return None


# ----------------------------------------------------------------------------------- il mixin
class MemoryTools:
    TOOLS = {"POSTO": "_posto", "COMPLEANNO": "_compleanno", "DIARIO": "_diario", "RICORDI": "_ricordi", "PRIVATA": "_privata",
             "PREFERENZE": "_preferenze", "PAROLA": "_parola"}

    # --- in comune
    def _mem_off(self) -> str:
        return i18n.pick("La memoria è spenta: non mi segno niente.", "Memory is turned off: I'm not keeping anything.")

    @staticmethod
    def private_refusal() -> str:
        return i18n.pick("Sono in modalità privata, quindi non mi segno niente. Se vuoi che me lo ricordi, prima dimmi «esci dalla modalità privata».",
                         "I'm in private mode, so I'm not keeping anything. If you want me to remember it, first say \"turn off private mode\".")

    def _is_private(self) -> bool:
        return bool(self.memory is not None and self.memory.private)

    def _now_ts(self) -> float:
        return self.now_fn().timestamp()

    # --- MEMO-01 dove ho messo
    async def _posto(self, arg: str) -> str:
        from . import intent_memo
        from .memory import PARKING, item_key
        from .powers import ASK
        en = i18n.is_en()
        parts = (arg or "").split("|")
        act = parts[0]
        mem = self.memory
        if mem is None:
            return self._mem_off()
        if act == "set":
            item, place, verb = (parts + ["", "", "", ""])[1:4]
            flags = set(parts[4:])
            if mem.private:
                return self.private_refusal()
            key = PARKING if "park" in flags else None
            item = _lower_first(item.strip())
            if not mem.set_place(item, place, verb, now=self._now_ts(), key=key):
                return i18n.pick("Non ho capito dove: dimmelo di nuovo, per esempio «ho messo le chiavi nel cassetto».",
                                 "I didn't catch where: tell me again, for example \"I put my keys in the drawer\".")
            intent_memo.KNOWN.update({k for k in (key, item_key(item)) if k})
            if "fact" in flags:                                                   # «ricordati che…»: e' anche una cosa da sapere in chiacchiera
                if en:
                    mem.add_fact(f"{item} {verb} {place}" if verb in ("is", "are") else f"I {verb} {item} {place}", importance=3)
                else:
                    mem.add_fact(f"{item} {verb} {place}" if not verb.startswith("hai ") else f"ho {verb[4:]} {item} {place}", importance=3)
            what = to_you(item)
            if en:
                return f"Got it: {what}, {to_you(place)}." if what else f"Got it: you parked {to_you(place)}."
            return _vary([f"Segnato: {what}, {to_you(place)}." if what else f"Segnato: hai parcheggiato {to_you(place)}.",
                          f"Me lo ricordo: {what}, {to_you(place)}." if what else f"Me lo ricordo: hai parcheggiato {to_you(place)}."])
        if act == "get":
            item = (parts + [""])[1].strip()
            if not item:
                return f"{ASK}|POSTO|get|" + i18n.pick("Che cosa?", "What?")
            vehicle = re.search(r"\b(?:macchina|auto|automobile|moto|motorino|scooter|bici|bicicletta|furgone|car|bike|motorbike|scooter|van)\b", normalize(item))
            row = mem.find_place("", key=PARKING) if item == "park" else (mem.find_place(item) or (mem.find_place("", key=PARKING) if vehicle else None))
            if row is None:
                if item == "park":
                    return i18n.pick("Non mi hai detto dove hai parcheggiato. La prossima volta dimmi, per esempio, «ho parcheggiato in via Roma».",
                                     "You didn't tell me where you parked. Next time say, for example, \"I parked on level 2\".")
                low = normalize(item).split()
                if en:
                    cop = "are" if low and (low[-1].endswith("s") and not low[-1].endswith("ss")) else "is"
                    return f"You haven't told me where {to_you(_lower_first(item))} {cop}. When you put something away, tell me and I'll remember."
                where = "dove sono" if low and low[0] in _PLURAL_IT else "dov'è"
                return f"Non mi hai detto {where} {to_you(_lower_first(item))}. Quando metti via qualcosa, dimmelo e me lo ricordo."
            it, pl, vb, ts = row
            when = said_when(ts, self.now_fn())
            it_y, pl_y = to_you(it), to_you(pl)
            if en:
                if vb in ("is", "are"):
                    return f"{when} you told me that {it_y} {vb} {pl_y}."
                return f"{when} you told me that you {vb} {it_y + ' ' if it_y else ''}{pl_y}."
            if vb.startswith("hai "):
                return f"{when} mi hai detto che {vb} {it_y + ' ' if it_y else ''}{pl_y}."
            return f"{when} mi hai detto che {it_y} {vb} {pl_y}."
        return i18n.pick("Non ho capito.", "I didn't understand.")

    # --- MEMO-02 compleanni
    def birthday_note(self, today: dt.date | None = None, tomorrow: bool = True) -> str:
        """«Oggi è il compleanno di Marco.» / «Oggi è il tuo compleanno: tanti auguri!» (+ «Domani…»): per il saluto e il riepilogo del mattino."""
        from .memory import ME
        if self.memory is None:
            return ""
        today = today or self.now_fn().date()
        try:
            rows = self.memory.next_dates(1 if tomorrow else 0, today)
        except Exception:                                                          # noqa: BLE001
            return ""
        en = i18n.is_en()
        out = []
        for left in (0, 1):
            whos = [w for w, _m, _d, _y, lf in rows if lf == left]
            if not whos:
                continue
            others = [to_you(_lower_first(w)) for w in whos if w != ME]
            if ME in whos and left == 0:
                out.append("Today is your birthday: happy birthday!" if en else "Oggi è il tuo compleanno: tanti auguri!")
            elif ME in whos:
                out.append("Tomorrow is your birthday!" if en else "Domani è il tuo compleanno!")
            if others:
                names = (" and ".join(others) if en else " e di ".join(others))
                if en:
                    out.append(f"{'Today' if left == 0 else 'Tomorrow'} is {names}'s birthday." if len(others) == 1 else
                               f"{'Today' if left == 0 else 'Tomorrow'} it's the birthday of {names}.")
                else:
                    out.append(f"{'Oggi' if left == 0 else 'Domani'} è il compleanno di {names}.")
        return " ".join(out)

    async def _compleanno(self, arg: str) -> str:
        from .memory import ME, next_occurrence
        from .powers import PASS
        en = i18n.is_en()
        parts = (arg or "").split("|")
        act = parts[0]
        mem = self.memory
        if mem is None:
            return self._mem_off()
        today = self.now_fn().date()
        if act == "set":
            who, month, day, year = (parts + ["", "", "", ""])[1:5]
            if mem.private:
                return self.private_refusal()
            who = ME if who == ME else _lower_first(who.strip())
            y = int(year) if year.isdigit() else None
            if not mem.set_date(who, int(month), int(day), y, now=self._now_ts()):
                return i18n.pick("Non ho capito la data: dimmela così, «il compleanno di Marco è il 12 marzo».",
                                 "I didn't get the date: say it like \"Mark's birthday is March 12\".")
            when = day_en(int(day), int(month)) if en else day_it(int(day), int(month))
            left = (next_occurrence(int(month), int(day), today) - today).days
            soon = ""
            if left == 0:
                soon = " It's today!" if en else " È oggi!"
            elif left == 1:
                soon = " That's tomorrow!" if en else " È domani!"
            elif left <= 7:
                soon = f" Not long now: {left} days." if en else f" Manca poco: tra {left} giorni."
            if who == ME:
                return (f"Got it: your birthday is {when}." if en else f"Segnato: il tuo compleanno è {when}.") + soon
            return (f"Got it: {to_you(who)}'s birthday is {when}." if en else f"Segnato: il compleanno di {to_you(who)} è {when}.") + soon
        if act == "get":
            who = (parts + [""])[1].strip()
            row = mem.find_date(ME if who == ME else who)
            if row is None:
                if who == ME:
                    return ("You've never told me. Say, for example, \"my birthday is April 3\"." if en
                            else "Non me l'hai mai detto. Dimmi, per esempio, «il mio compleanno è il 3 aprile».")
                if not re.search(r"\b(?:mio|mia|miei|mie|nostro|nostra|nostri|nostre|my|our)\b", normalize(who)):
                    return PASS                                                       # «quando è il compleanno di Napoleone?»: ne parla il chatbot
                return (f"You haven't told me when {to_you(who)}'s birthday is. Say, for example, \"my mom's birthday is December 6\"." if en
                        else f"Non mi hai detto quando è il compleanno di {to_you(_lower_first(who))}. Dimmi, per esempio, «il compleanno di mia mamma è il 6 dicembre».")
            w, m, d, y = row
            nxt = next_occurrence(m, d, today)
            left = (nxt - today).days
            when = day_en(d, m) if en else day_it(d, m)
            age = (nxt.year - y) if y else None
            if en:
                head = "Your birthday" if w == ME else f"{to_you(_lower_first(w))}'s birthday"
                head = head[:1].upper() + head[1:]
                tail = "it's today!" if left == 0 else "it's tomorrow." if left == 1 else f"{left} days to go."
                agep = f" You'll be {age}." if (age and w == ME and left) else f" They turn {age}." if (age and w != ME) else ""
                return f"{head} is {when}: {tail}{agep}"
            head = "Il tuo compleanno" if w == ME else f"Il compleanno di {to_you(w)}"
            tail = "è oggi!" if left == 0 else "è domani." if left == 1 else f"mancano {left} giorni."
            agep = (f" Compi {age} anni." if left else f" Compi {age} anni: auguri!") if (age and w == ME) else (f" Compie {age} anni." if age else "")
            return f"{head} è {when}: {tail}{agep}"
        if act == "list":
            when = normalize((parts + [""])[1])
            rows_all = mem.all_dates()
            if not rows_all:
                return i18n.pick("Non mi hai ancora detto nessun compleanno. Dimmi, per esempio, «il compleanno di Marco è il 12 marzo».",
                                 "You haven't told me any birthdays yet. Say, for example, \"Mark's birthday is March 12\".")
            month_names = [x.lower() for x in MONTHS] if en else MESI
            mm = re.search(r"\b(" + "|".join(month_names) + r")\b", when)
            if mm or when in ("questo mese", "il mese prossimo", "this month", "next month"):
                month = (month_names.index(mm.group(1)) + 1) if mm else (today.month if when in ("questo mese", "this month") else today.month % 12 + 1)
                rows = sorted([r for r in rows_all if r[1] == month], key=lambda r: r[2])
                label = (f"In {MONTHS[month - 1]}" if en else f"A {MESI[month - 1]}")
                if not rows:
                    return f"{label}, no birthdays." if en else f"{label} nessun compleanno."
                items = [("you" if w == ME else to_you(w)) + f" on the {d}" if en else ("tu" if w == ME else to_you(w)) + f" {day_it(d, m)}" for w, m, d, _y in rows]
                return f"{label}: " + ", ".join(items) + "."
            lo, hi, label = 0, 7, ("This week" if en else "Questa settimana")
            if when in ("oggi", "today"):
                lo, hi, label = 0, 0, ("Today" if en else "Oggi")
            elif when in ("domani", "tomorrow"):
                lo, hi, label = 1, 1, ("Tomorrow" if en else "Domani")
            elif when == "dopodomani":
                lo, hi, label = 2, 2, "Dopodomani"
            elif when in ("la settimana prossima", "next week"):
                lo, hi, label = 7, 14, ("Next week" if en else "La settimana prossima")
            elif when in ("nei prossimi giorni", "coming up", "soon", ""):
                label = "In the next few days" if en else "Nei prossimi giorni"
            rows = [r for r in mem.next_dates(hi, today) if lo <= r[4] <= hi]
            if not rows:
                return f"{label}, no birthdays." if en else f"{label} nessun compleanno."
            items = []
            for w, m, d, _y, left in rows:
                who = ("you" if en else "tu") if w == ME else to_you(w)
                if lo == hi:
                    items.append(who)
                elif left == 0:
                    items.append(f"{who} today" if en else f"{who} oggi")
                elif left == 1:
                    items.append(f"{who} tomorrow" if en else f"{who} domani")
                else:
                    wd = (today + dt.timedelta(days=left)).weekday()
                    items.append(f"{who} on {DAYS[wd]}" if en else f"{who} {GIORNI[wd]} {d}")
            if lo == hi:
                return (f"{label} it's the birthday of " + " and ".join(items) + ".") if en else (f"{label} è il compleanno di " + " e di ".join(items) + ".")
            return f"{label}: " + ", ".join(items) + "."
        return i18n.pick("Non ho capito.", "I didn't understand.")

    # --- MEMO-03 diario
    def _diary_title(self, d: dt.date) -> str:
        return i18n.pick(f"Diario {d.year}-{d.month:02d}", f"Diary {d.year}-{d.month:02d}")

    @staticmethod
    def _diary_heading(d: dt.date) -> str:
        if i18n.is_en():
            return f"{DAYS[d.weekday()]}, {MONTHS[d.month - 1]} {d.day}"
        return f"{GIORNI[d.weekday()].capitalize()} {d.day} {MESI[d.month - 1]}"

    def _diary_write(self, ws, now: dt.datetime, text: str) -> str:
        from .workspace import MAX_FILE, WRITE_EXT, WorkspaceError, safe_stem
        title = self._diary_title(now.date())
        name = safe_stem(title) + ".md"
        path = ws._path(name, WRITE_EXT)
        old = ""
        if os.path.exists(path):
            if os.path.islink(path) or not os.path.isfile(path) or os.path.getsize(path) > MAX_FILE:
                raise WorkspaceError(i18n.pick("Il file del diario non si può aggiornare.", "The diary file can't be updated."))
            with open(path, encoding="utf-8", errors="replace") as f:
                old = f.read()
        heading = self._diary_heading(now.date())
        heads = re.findall(r"^## (.+)$", old, flags=re.M)
        out = ""
        if not old:
            out += "# " + i18n.pick(f"Diario di {MESI[now.month - 1]} {now.year}", f"Diary, {MONTHS[now.month - 1]} {now.year}") + "\n"
        if not heads or heads[-1].strip() != heading:
            out += f"\n## {heading}\n\n"
        out += f"- {now:%H:%M} — {text}\n"
        with open(path, "a", encoding="utf-8") as f:
            f.write(out)
        return name

    def _diary_entries(self, ws, d: dt.date) -> list[tuple[str, str]]:
        """[(ora, testo)] scritti quel giorno."""
        from .workspace import WorkspaceError, safe_stem
        try:
            text = ws.read(safe_stem(self._diary_title(d)) + ".md")
        except WorkspaceError:
            return []
        heading = self._diary_heading(d)
        out, inside = [], False
        for line in text.splitlines():
            if line.startswith("## "):
                inside = line[3:].strip() == heading
                continue
            m = re.match(r"^- (\d{1,2}:\d{2}) — (.+)$", line.strip())
            if inside and m:
                out.append((m.group(1), m.group(2)))
        return out

    async def _diario(self, arg: str) -> str:
        from .filetools import _no_workspace
        from .powers import ASK
        from .workspace import WorkspaceError
        act, _, text = (arg or "").partition("|")
        en = i18n.is_en()
        if act == "add":
            if self._is_private():
                return self.private_refusal()
            ws = self._ws()
            if ws is None:
                return _no_workspace()
            text = re.sub(r"\s+", " ", text).strip(" ,;:-–")
            if not text:
                return f"{ASK}|DIARIO|add|" + i18n.pick("Dimmi pure, scrivo.", "Go ahead, I'm writing.")
            text = text[:1].upper() + text[1:2000]
            if not re.search(r"[.!?…]$", text):
                text += "."
            try:
                self._diary_write(ws, self.now_fn(), text)
            except (WorkspaceError, OSError) as e:
                log.warning("diario non scritto: %s", e)
                return i18n.pick("Non riesco a scrivere nel diario.", "I can't write in the diary.")
            return _vary([i18n.pick("Scritto nel diario.", "Written in your diary."), i18n.pick("Fatto, è nel diario.", "Done, it's in your diary.")])
        if act == "read":
            ws = self._ws()
            if ws is None:
                return _no_workspace()
            now = self.now_fn()
            rng = _day_range(text, now)
            if rng is None:
                return i18n.pick("Di che giorno? Dimmi, per esempio, «leggimi il diario di ieri».", "Which day? Say, for example, \"read me my diary from yesterday\".")
            start, end, label = rng
            if text.strip() == "":                                                    # «leggimi il diario»: l'ultimo giorno in cui hai scritto
                for back in range(0, 40):
                    d = (now - dt.timedelta(days=back)).date()
                    if self._diary_entries(ws, d):
                        start, end = dt.datetime(d.year, d.month, d.day), dt.datetime(d.year, d.month, d.day) + dt.timedelta(days=1)
                        label = said_when(start.timestamp() + 3600, now)
                        break
            entries = []
            d = start
            while d < end and len(entries) < 12:
                entries += [(d, h, t) for h, t in self._diary_entries(ws, d.date())]
                d += dt.timedelta(days=1)
            if not entries:
                return (f"{label} you didn't write anything in your diary." if en else f"{label} non hai scritto niente nel diario.")
            if len(entries) == 1:
                return (f"{label} you wrote: \"{_quote(entries[0][2], 600)}\"" if en else f"{label} hai scritto: «{_quote(entries[0][2], 600)}»")
            out, used = [], 0
            for _d, h, t in entries:
                q = _quote(t, 300)
                used += len(q)
                if used > 900:
                    out.append(i18n.pick("E altro ancora: lo trovi nel file del diario.", "And more: it's in the diary file."))
                    break
                out.append((f"At {h}: \"{q}\"" if en else f"Alle {h}: «{q}»"))
            return (f"{label} you wrote {len(entries)} things. " if en else f"{label} hai scritto {len(entries)} cose. ") + " ".join(out)
        return i18n.pick("Non ho capito.", "I didn't understand.")

    # --- MEMO-04 cosa ti avevo detto
    async def _ricordi(self, arg: str) -> str:
        act, _, q = (arg or "").partition("|")
        mem = self.memory
        en = i18n.is_en()
        if mem is None:
            return self._mem_off()
        now = self.now_fn()
        if mem.said_count() == 0:
            return i18n.pick("Non ho ancora niente da cercare: mi segno quello che mi racconti da quando ho imparato a farlo.",
                             "I don't have anything to search yet: I keep what you tell me since I learned how to.")
        if act == "giorno":
            rng = _day_range(q, now)
            if rng is None:
                return i18n.pick("Di che giorno?", "Which day?")
            start, end, label = rng
            rows = mem.said_between(start.timestamp(), end.timestamp(), k=3)
            if not rows:
                return (f"{label} you didn't tell me anything in particular." if en else f"{label} non mi hai raccontato niente di particolare.")
            first = f"{label} you told me: \"{_quote(rows[0][1])}\"" if en else f"{label} mi hai detto: «{_quote(rows[0][1])}»."
            more = [(f"And: \"{_quote(t)}\"" if en else f"E poi: «{_quote(t)}».") for _ts, t in rows[1:]]
            return " ".join([first] + more)
        rows = mem.search_said(q, k=3, before=now.timestamp() - 30)
        if not rows:
            return (f"I can't find anything about {to_you(q)} in what you've told me." if en else f"Non trovo niente su {to_you(q)} in quello che mi hai detto.")
        out = []
        for i, (ts, t) in enumerate(rows):
            when = said_when(ts, now)
            if en:
                out.append(f"{when} you told me: \"{_quote(t)}\"" if i == 0 else f"And {when[:1].lower() + when[1:]}: \"{_quote(t)}\"")
            else:
                out.append(f"{when} mi hai detto: «{_quote(t)}»." if i == 0 else f"E {when[:1].lower() + when[1:]}: «{_quote(t)}».")
        return " ".join(out)

    # --- MEMO-06 modalita' privata
    async def _privata(self, arg: str) -> str:
        mem = self.memory
        if mem is None:
            return self._mem_off()
        act = (arg or "").strip()
        if act == "on":
            if mem.private:
                return i18n.pick("Sono già in modalità privata: non mi segno niente.", "I'm already in private mode: I'm not keeping anything.")
            mem.set_private(True)
            return i18n.pick("Modalità privata accesa: da adesso non mi segno niente di quello che dici, finché non mi dici «esci dalla modalità privata». "
                             "Liste, timer e promemoria funzionano lo stesso.",
                             "Private mode is on: from now on I won't keep anything you say, until you tell me \"turn off private mode\". "
                             "Lists, timers and reminders still work.")
        if act == "off":
            if not mem.private:
                return i18n.pick("La modalità privata è già spenta: mi ricordo quello che mi dici.", "Private mode is already off: I remember what you tell me.")
            mem.set_private(False)
            return i18n.pick("Modalità privata spenta: torno a ricordare quello che mi dici.", "Private mode is off: I'm back to remembering what you tell me.")
        if mem.private:
            return i18n.pick("Sì, sono in modalità privata: non mi segno niente. Per uscire, dimmi «esci dalla modalità privata».",
                             "Yes, I'm in private mode: I'm not keeping anything. To leave it, say \"turn off private mode\".")
        return i18n.pick("No, la modalità privata è spenta: mi ricordo le cose che mi dici. Se non vuoi, dimmi «attiva la modalità privata».",
                         "No, private mode is off: I remember what you tell me. If you'd rather I didn't, say \"turn on private mode\".")

    # --- MEMO-07 come vuoi le risposte
    def reply_prefs(self) -> set[str]:
        try:
            v = self._pref("reply_prefs", []) or []
        except Exception:                                                          # noqa: BLE001
            return set()
        return {k for k in v if k in PREF_KEYS} if isinstance(v, list) else set()

    def character(self) -> dict[str, float]:
        """CONV-17: il carattere scelto nelle Impostazioni (chiave «character»: {"ironica", "diretta", "curiosa"}, ognuna da -1 a 1; 0 o niente = come sempre)."""
        from . import arbiter
        try:
            return arbiter.character(self._pref("character", None))
        except Exception:                                                          # noqa: BLE001
            return arbiter.character(None)

    def pref_hints(self) -> list[str]:
        """Le note fisse per il prompt (una per preferenza): mai le parole dell'utente."""
        en = i18n.is_en()
        hints = {"corte": ("Keep answers short: one or two sentences.", "Rispondi in modo breve: una o due frasi."),
                 "lunghe": ("When you explain something, you can be more complete than usual.", "Quando spieghi qualcosa, puoi essere più completa del solito."),
                 "niente_nome": ("Never use the user's name.", "Non usare mai il nome dell'utente."),
                 "niente_domande": ("Don't ask the user questions, unless you really need one to understand what they want.",
                                    "Non fare domande all'utente, a meno che ne serva davvero una per capire cosa vuole."),
                 "lei": ("Use a polite, formal register.", "Dai del Lei all'utente: registro cortese e formale."),
                 "niente_battute": ("No jokes or irony: keep a plain tone.", "Niente battute né ironia: tono semplice e sobrio.")}
        return [hints[k][0 if en else 1] for k in PREF_KEYS if k in self.reply_prefs()]

    async def _preferenze(self, arg: str) -> str:
        act, _, key = (arg or "").partition("|")
        prefs = self.reply_prefs()
        en = i18n.is_en()
        said_set = {"corte": ("Okay, from now on I'll keep my answers short.", "Va bene, da adesso rispondo più breve."),
                    "lunghe": ("Okay, when it's useful I'll give you fuller answers.", "Va bene, quando serve ti rispondo in modo più completo."),
                    "niente_nome": ("Okay, I won't call you by your name anymore.", "Va bene, non ti chiamo più per nome."),
                    "niente_domande": ("Okay, no more questions from me.", "Va bene, niente domande da parte mia."),
                    "lei": ("Certainly, I'll keep a more formal tone.", "Va bene, Le darò del Lei."),
                    "niente_battute": ("Okay, no more jokes.", "Va bene, niente battute.")}
        said_unset = {"niente_nome": ("Okay, I'll call you by your name again.", "Va bene, ti chiamo di nuovo per nome."),
                      "niente_domande": ("Okay, I'll ask you a question now and then.", "Va bene, ogni tanto ti farò qualche domanda."),
                      "lei": ("Okay, back to a casual tone.", "Va bene, torno a darti del tu."),
                      "niente_battute": ("Okay, I'll joke now and then again.", "Va bene, ogni tanto torno a scherzare."),
                      "corte": ("Okay, back to normal answers.", "Va bene, torno a rispondere come prima."),
                      "lunghe": ("Okay, back to normal answers.", "Va bene, torno a rispondere come prima.")}
        if act == "set" and key in PREF_KEYS:
            prefs.add(key)
            if key == "corte":
                prefs.discard("lunghe")
            if key == "lunghe":
                prefs.discard("corte")
            self._set_pref("reply_prefs", [k for k in PREF_KEYS if k in prefs])
            return said_set[key][0 if en else 1]
        if act == "unset" and key in PREF_KEYS:
            prefs.discard(key)
            self._set_pref("reply_prefs", [k for k in PREF_KEYS if k in prefs])
            return said_unset[key][0 if en else 1]
        if act == "reset":
            self._set_pref("reply_prefs", [])
            return i18n.pick("Va bene, torno a rispondere come prima.", "Okay, back to answering the way I used to.")
        if act == "list":
            if not prefs:
                return i18n.pick("Non mi hai chiesto niente di particolare su come rispondere.", "You haven't asked me anything special about how to answer.")
            names = {"corte": ("short answers", "risposte brevi"), "lunghe": ("fuller answers", "risposte più complete"),
                     "niente_nome": ("not calling you by name", "non chiamarti per nome"), "niente_domande": ("no questions", "niente domande"),
                     "lei": ("a formal tone", "darti del Lei"), "niente_battute": ("no jokes", "niente battute")}
            items = [names[k][0 if en else 1] for k in PREF_KEYS if k in prefs]
            return ("You asked me for: " if en else "Mi hai chiesto: ") + ", ".join(items) + "."
        return i18n.pick("Non ho capito.", "I didn't understand.")

    # --- VOCE-08 parole nuove
    def learned_words(self) -> list[dict]:
        try:
            v = self._pref("learned_words", []) or []
        except Exception:                                                          # noqa: BLE001
            return []
        return [w for w in v if isinstance(w, dict) and w.get("word")] if isinstance(v, list) else []

    def sync_vocabulary(self) -> None:
        from . import stt
        stt.set_vocabulary([w["word"] for w in self.learned_words()])

    def _save_word(self, word: str, aliases: list[str]) -> None:
        from difflib import SequenceMatcher
        words = [w for w in self.learned_words() if normalize(w["word"]) != normalize(word)]
        w0 = normalize(word)                                                       # una forma sentita male resta come correzione solo se somiglia alla parola:
        al = sorted({a.strip() for a in aliases if a.strip() and normalize(a) != w0 and len(normalize(a)) >= 4     # «Sonnio» per «Somnium» si', «sonno» no
                     and SequenceMatcher(None, normalize(a), w0).ratio() >= 0.6})[:8]                              # (se no ogni «sonno» diventerebbe «Somnium»)
        words.append({"word": word, "aliases": al})
        self._set_pref("learned_words", words[-200:])
        self.sync_vocabulary()

    def _word_question(self, word: str, aliases: list[str], n: int) -> str:
        from .powers import ASK
        q = i18n.pick(f"Ho capito «{word}», che si scrive: {spell(word)}. È giusto?", f"I heard \"{word}\", spelled {spell(word)}. Is that right?")
        return f"{ASK}|PAROLA|conferma;{word};{','.join(aliases)};{n}|{q}"

    async def _parola(self, arg: str) -> str:
        from . import intent_memo
        from .powers import ASK
        en = i18n.is_en()
        head, _, answer = (arg or "").partition("|")
        bits = head.split(";")
        act = bits[0]
        if act in ("impara", "conferma", "compita") and self._is_private():
            return self.private_refusal()                                          # anche una parola insegnata e' una cosa che si segna
        if act == "impara":
            word = re.sub(r"[;|,«»\"]", "", answer).strip(" .!?")
            if not word:
                return f"{ASK}|PAROLA|impara|" + i18n.pick("Quale parola?", "Which word?")
            if len(word.split()) > 3 or len(word) > 40:
                return i18n.pick("È un po' lunga: dimmi una parola sola, o un nome.", "That's a bit long: tell me a single word, or a name.")
            return self._word_question(word, [], 1)
        if act in ("conferma", "compita"):
            word, aliases, n = (bits + ["", "", "1"])[1:4]
            aliases = [a for a in aliases.split(",") if a]
            n = int(n) if n.isdigit() else 1
            t = normalize(answer)
            spelled = intent_memo.letters(answer, en)
            yes, no = (_YES_EN if en else _YES_IT).match(t), (_NO_EN if en else _NO_IT).match(t)
            if act == "compita" and not spelled and (yes or (no and len(t.split()) == 1)):
                if n >= 4:
                    return i18n.pick("Lasciamo stare, non riesco a capirla. Riprova più tardi.", "Let's drop it, I can't get it. Try again later.")
                return f"{ASK}|PAROLA|compita;{word};{','.join(aliases)};{n + 1}|" + i18n.pick("Dimmela lettera per lettera, per esempio: esse, o, emme.",
                                                                                              "Spell it letter by letter, for example: S, O, M.")
            if spelled:
                new = spelled.capitalize() if word[:1].isupper() else spelled
            elif act == "conferma" and yes and not no:
                self._save_word(word, aliases)
                return i18n.pick(f"Imparata: {word}. Se la sento storpiata, da adesso la correggo.", f"Learned: {word}. If I mishear it, I'll fix it from now on.")
            else:
                rest = re.sub(r"^(?:no|non|nope|sbagliato|wrong)\b[\s,.!]*(?:(?:e|è|é|si dice|si scrive|it['’]?s|it is|is)\s+)?", "", answer.strip(),
                              flags=re.I).strip(" .,!?«»\"")
                if not rest or len(rest.split()) > 3:
                    if act == "conferma" and n < 4:
                        return f"{ASK}|PAROLA|compita;{word};{','.join(aliases)};{n}|" + i18n.pick("Allora dimmela lettera per lettera.", "Then spell it for me, letter by letter.")
                    return i18n.pick("Lasciamo stare, non riesco a capirla. Se vuoi riprovare, dimmi «impara la parola» e poi la parola.",
                                     "Let's drop it, I can't get it. To try again, say \"learn the word\" and then the word.")
                new = rest
            new = re.sub(r"[;|,«»\"]", "", new).strip(" .!?")
            if n >= 4 or not new:
                return i18n.pick("Lasciamo stare, non riesco a capirla. Riprova più tardi.", "Let's drop it, I can't get it. Try again later.")
            if normalize(new) != normalize(word):
                aliases = aliases + [word]
            return self._word_question(new, aliases, n + 1)
        if act == "dimentica":
            target = normalize(answer)
            words = self.learned_words()
            keep = [w for w in words if normalize(w["word"]) != target]
            if len(keep) == len(words):
                return i18n.pick(f"Non conoscevo la parola {answer}.", f"I didn't know the word {answer}.")
            self._set_pref("learned_words", keep)
            self.sync_vocabulary()
            return i18n.pick(f"Fatto, ho dimenticato la parola {answer}.", f"Done, I've forgotten the word {answer}.")
        if act == "elenco":
            words = [w["word"] for w in self.learned_words()]
            if not words:
                return i18n.pick("Non mi hai ancora insegnato nessuna parola. Dimmi «impara la parola» e poi la parola.",
                                 "You haven't taught me any words yet. Say \"learn the word\" and then the word.")
            return i18n.pick("Mi hai insegnato: ", "You taught me: ") + ", ".join(words[-20:]) + "."
        return i18n.pick("Non ho capito.", "I didn't understand.")


def apply_aliases(text: str, words: list[dict]) -> str:
    """Le forme sentite male di una parola imparata («Sonnium») tornano la parola giusta («Somnium»): solo parole intere."""
    for w in words:
        for a in w.get("aliases") or []:
            if a and normalize(a) != normalize(w["word"]):
                text = re.sub(rf"(?<![\w'’]){re.escape(a)}(?![\w'’])", w["word"], text, flags=re.I)
    return text
