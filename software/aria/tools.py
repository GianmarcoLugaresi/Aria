"""Strumenti gratuiti, senza chiavi API: ora, meteo (Open-Meteo), Wikipedia, ricerca web, timer, calcolo, memoria.

Il modello li chiama scrivendo una riga [[NOME: argomento]]; qui la eseguiamo e restituiamo UNA stringa breve
che il modello poi trasforma in risposta a voce.
"""
from __future__ import annotations

import ast
import asyncio
import datetime as dt
import json
import logging
import math
import operator
import os
import re
import time
import traceback
from typing import Awaitable, Callable

import httpx

from . import i18n, speech_en, timeparse_en
from .filetools import FILE_TOOLS, FileTools
from .giorno import DAILY_TOOLS, DailyTools
from .memoria import MEMO_TOOLS, MemoryTools
from .macos import MacError
from .powers import ASK, POWER_TOOLS, PowerTools
from .screen import ScreenTools
from .macplus import MAC_TOOLS, MacTools
from .mani import HandsTools
from .sapere import SAPERE_TOOLS, KnowTools
from .musicale import MUSIC_TOOLS, MusicTools
from .canzoni import SONG_TOOLS, SongTools
from .estensioni import ExtTools
from .timeparse import parse_when, say_when
from .workspace import WorkspaceError
from .textutil import ToolCall, normalize, pick

log = logging.getLogger("aria.tools")

GIORNI = ["lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "sabato", "domenica"]
MESI = ["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre", "ottobre", "novembre", "dicembre"]
OFFLINE = "Non riesco a collegarmi a internet in questo momento."

WMO = {0: "sereno", 1: "quasi sereno", 2: "poco nuvoloso", 3: "coperto", 45: "nebbia", 48: "nebbia con brina",
       51: "pioggerella", 53: "pioggerella", 55: "pioggerella intensa", 56: "pioggerella gelata", 57: "pioggerella gelata",
       61: "pioggia debole", 63: "pioggia", 65: "pioggia forte", 66: "pioggia gelata", 67: "pioggia gelata forte",
       71: "neve debole", 73: "neve", 75: "neve forte", 77: "nevischio", 80: "rovesci deboli", 81: "rovesci", 82: "rovesci violenti",
       85: "rovesci di neve", 86: "rovesci di neve forti", 95: "temporale", 96: "temporale con grandine", 99: "temporale con grandine forte"}


# ------------------------------------------------------------------------------- numeri e durate
_UNITS = {"zero": 0, "un": 1, "uno": 1, "una": 1, "due": 2, "tre": 3, "tré": 3, "quattro": 4, "cinque": 5, "sei": 6, "sette": 7,
          "otto": 8, "nove": 9, "dieci": 10, "undici": 11, "dodici": 12, "tredici": 13, "quattordici": 14, "quindici": 15,
          "sedici": 16, "diciassette": 17, "diciotto": 18, "diciannove": 19, "cento": 100}
_TENS = {"vent": 20, "trent": 30, "quarant": 40, "cinquant": 50, "sessant": 60, "settant": 70, "ottant": 80, "novant": 90}


def it_number(word: str) -> int | None:
    w = word.lower().replace("é", "e").replace("è", "e")
    if w.isdigit():
        return int(w)
    if w in _UNITS:
        return _UNITS[w]
    if w == "tre":
        return 3
    for stem, val in _TENS.items():
        if w.startswith(stem):
            rem = w[len(stem):]
            if rem in ("i", "a"):
                return val
            for cand in (rem, rem[1:]):
                u = _UNITS.get(cand)
                if u is not None and 1 <= u <= 9:
                    return val + u
    return None


def parse_duration(text: str) -> int | None:
    """'dieci minuti' -> 600, 'un'ora e mezza' -> 5400, 'mezz'ora' -> 1800, '2 ore e 30 minuti' -> 9000."""
    if i18n.is_en():
        return timeparse_en.parse_duration(text)
    raw = text.lower().replace("’", "'")
    raw = re.sub(r"(\d+)[,.](\d+)\s*(?:ore|ora|h|hr|hrs)\b", lambda m: f"{round(float(m.group(1) + '.' + m.group(2)) * 60)} minuti", raw)           # «1,5 ore» -> 90 minuti
    raw = re.sub(r"(\d+)\s*(?:h|hr|hrs)\s*(\d+)\b(?!\s*(?:ore|ora|h))", r"\1 ore \2 minuti", raw)                                                   # «1h30»
    raw = re.sub(r"(\d+)\s*(?:h|hr|hrs)\b", r"\1 ore", raw)                                                                                        # «2h»
    raw = re.sub(r"(\d+)\s*(?:mins?|m|')(?![a-z])", r"\1 minuti", raw)                                                                             # «30 min», «30m», «10'»
    raw = re.sub(r"(\d+)\s*(?:secs?|s)\b", r"\1 secondi", raw)                                                                                    # «45 sec»
    t = normalize(raw).replace("mezzora", "mezz ora")
    t = re.sub(r"\b(?:tre|3) quarti d ora\b", "45 minuti", t)
    tokens = t.split()
    total, found = 0, False
    if "quarto d ora" in t:
        total, found = total + 900, True
        tokens = " ".join(tokens).replace("quarto d ora", "").split()
    if "mezz ora" in " ".join(tokens):
        total, found = total + 1800, True
        tokens = " ".join(tokens).replace("mezz ora", "").split()
    mult = {"secondo": 1, "secondi": 1, "minuto": 60, "minuti": 60, "ora": 3600, "ore": 3600}
    last_unit = 0
    i = 0
    while i < len(tokens):
        n = it_number(tokens[i])
        if n is not None and i + 1 < len(tokens):
            nxt = tokens[i + 1]
            if nxt in mult:
                total += n * mult[nxt]
                last_unit, found, i = mult[nxt], True, i + 2
                continue
        if (tokens[i] == "e" and i + 1 < len(tokens) and last_unit == 3600 and (i + 2 >= len(tokens) or tokens[i + 2] not in mult and tokens[i + 2] != "quarto")
                and (tokens[i + 1].isdigit() or tokens[i + 1] not in ("un", "uno", "una", "mezza", "mezzo")) and it_number(tokens[i + 1]) is not None):
            total += it_number(tokens[i + 1]) * 60                # «un'ora e 30», «un'ora e venti» = un'ora e trenta / venti minuti
            found, i = True, i + 2
            continue
        if tokens[i] == "e" and i + 1 < len(tokens) and tokens[i + 1] in ("mezza", "mezzo") and last_unit:
            total += last_unit // 2
            found, i = True, i + 2
            continue
        if tokens[i] == "e" and i + 2 < len(tokens) and tokens[i + 1] in ("un", "uno") and tokens[i + 2] == "quarto" and last_unit == 3600:
            total += 900
            found, i = True, i + 3
            continue
        i += 1
    return total if found and total > 0 else None


def fmt_duration(sec: int) -> str:
    if i18n.is_en():
        return speech_en.fmt_duration(sec)
    h, rest = divmod(int(sec), 3600)
    m, s = divmod(rest, 60)
    parts = []
    if h:
        parts.append(f"{h} {'ora' if h == 1 else 'ore'}")
    if m:
        parts.append(f"{m} {'minuto' if m == 1 else 'minuti'}")
    if s and not h:
        parts.append(f"{s} {'secondo' if s == 1 else 'secondi'}")
    return " e ".join(parts) or "0 secondi"


# ------------------------------------------------------------------------------- calcolo sicuro
_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: operator.pow}
_FUN = {"sqrt": math.sqrt, "abs": abs, "round": round}


def safe_eval(expr: str) -> float:
    expr = expr.lower().replace("x", "*").replace("×", "*").replace("÷", "/").replace("^", "**").replace(",", ".").replace("%", "/100")

    def ev(n):
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
            return n.value
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.UAdd, ast.USub)):
            v = ev(n.operand)
            return v if isinstance(n.op, ast.UAdd) else -v
        if isinstance(n, ast.BinOp) and type(n.op) in _OPS:
            a, b = ev(n.left), ev(n.right)
            if isinstance(n.op, ast.Pow) and abs(b) > 100:
                raise ValueError("esponente troppo grande")
            return _OPS[type(n.op)](a, b)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in _FUN and len(n.args) == 1:
            return _FUN[n.func.id](ev(n.args[0]))
        raise ValueError("espressione non valida")

    return ev(ast.parse(expr.strip(), mode="eval").body)


def speak_number(x: float) -> str:
    if i18n.is_en():
        return speech_en.speak_number(x)
    if float(x).is_integer():
        return str(int(x))
    return f"{x:.4f}".rstrip("0").rstrip(".").replace(".", " virgola ")


# ------------------------------------------------------------------------------- ora
def now_it(now: dt.datetime | None = None) -> str:
    n = now or dt.datetime.now()
    if i18n.is_en():
        return speech_en.now_en(n)
    return f"{GIORNI[n.weekday()]} {n.day} {MESI[n.month - 1]} {n.year}, ore {n.hour}:{n.minute:02d}"


_U = ["zero", "uno", "due", "tre", "quattro", "cinque", "sei", "sette", "otto", "nove", "dieci", "undici", "dodici", "tredici",
      "quattordici", "quindici", "sedici", "diciassette", "diciotto", "diciannove"]
_T = {2: "venti", 3: "trenta", 4: "quaranta", 5: "cinquanta"}


def words_it(n: int) -> str:
    """0-59 e 2000-2099 in parole ("ventitré", "duemilaventisei"): il TTS legge le cifre in modo imprevedibile."""
    if i18n.is_en():
        return speech_en.words(n)
    if n >= 2000:
        return "duemila" + (words_it(n - 2000) if n > 2000 else "")
    if n < 20:
        return _U[n]
    t, u = divmod(n, 10)
    base = _T[t]
    if u in (1, 8):
        base = base[:-1]                                     # ventuno, ventotto
    return base + (("tré" if u == 3 else _U[u]) if u else "")


def speak_clock(t: dt.datetime) -> str:
    """18:42 -> «diciotto e quarantadue»"""
    if i18n.is_en():
        return speech_en.speak_clock(t)
    return f"{words_it(t.hour)} e {words_it(t.minute)}" if t.minute else f"{words_it(t.hour)}"


def speak_time(now: dt.datetime | None = None) -> str:
    n = now or dt.datetime.now()
    if i18n.is_en():
        return speech_en.speak_time(n)
    h, m = n.hour, n.minute
    if m == 45:                                             # "l'una meno un quarto"
        h, tail = (h + 1) % 24, " meno un quarto"
    else:
        tail = "" if m == 0 else " e un quarto" if m == 15 else " e mezza" if m == 30 else f" e {words_it(m)}"
    if h == 0:
        return f"È mezzanotte{tail}."
    if h == 12:
        return f"È mezzogiorno{tail}."
    h12 = h % 12 or 12
    return ("È l'una" if h12 == 1 else f"Sono le {words_it(h12)}") + tail + ("." if m else " in punto.")


def speak_date(now: dt.datetime | None = None) -> str:
    n = now or dt.datetime.now()
    if i18n.is_en():
        return speech_en.speak_date(n)
    day = "primo" if n.day == 1 else words_it(n.day)
    return f"Oggi è {GIORNI[n.weekday()]} {day} {MESI[n.month - 1]} {words_it(n.year)}."


def day_part(now: dt.datetime | None = None) -> str:
    h = (now or dt.datetime.now()).hour
    if i18n.is_en():
        return speech_en.day_part(now)
    return "mattina" if 5 <= h < 12 else "pomeriggio" if 12 <= h < 18 else "sera" if 18 <= h < 23 else "notte"


# ------------------------------------------------------------------------------- Tools
# strumenti la cui risposta e' gia' una frase pronta da dire: si legge direttamente, senza passare dal modello
SPEAK_VERBATIM = {"METEO", "TIMER", "TIMER_STATO", "TIMER_ANNULLA", "CALCOLA", "CONVERTI", "DATA", "CASO", "AIUTO", "TRADUCI", "RICORDA", "DIMENTICA", "ORA", "MEMORIA", "SCHERMO"} | FILE_TOOLS | POWER_TOOLS | DAILY_TOOLS | MEMO_TOOLS | MAC_TOOLS | SAPERE_TOOLS | MUSIC_TOOLS | SONG_TOOLS
LONG_OUTPUT = {"BRIEFING"}                              # risposte che possono superare i 900 caratteri
# Gli UNICI strumenti che il chatbot puo' lanciare da solo con [[NOME: ...]]. Tutto il resto (file, Mac) parte solo da una richiesta dell'utente
# riconosciuta a monte: un testo trovato sul web non puo' far fare niente ad Aria.
MODEL_TOOLS = {"CERCA", "WIKI", "METEO", "TIMER", "CALCOLA", "RICORDA", "ORA", "MEMORIA"}
REFUSED = "Questa cosa la faccio solo quando me la chiedi tu a voce."
REFUSED_EN = "I only do that when you ask me yourself, out loud."
OFFLINE_EN = "I can't connect to the internet right now."
WMO_EN = {0: "clear", 1: "mostly clear", 2: "partly cloudy", 3: "overcast", 45: "fog", 48: "freezing fog", 51: "light drizzle", 53: "drizzle", 55: "heavy drizzle", 56: "freezing drizzle",
          57: "freezing drizzle", 61: "light rain", 63: "rain", 65: "heavy rain", 66: "freezing rain", 67: "heavy freezing rain", 71: "light snow", 73: "snow", 75: "heavy snow", 77: "snow grains",
          80: "light showers", 81: "showers", 82: "violent showers", 85: "snow showers", 86: "heavy snow showers", 95: "thunderstorm", 96: "thunderstorm with hail", 99: "thunderstorm with heavy hail"}
NEED_CITY = "@CITTA"                                   # il meteo non sa dove abiti l'utente: chi chiama deve chiederglielo
FAILURES = ("Non ", "Su Wikipedia non", "Nessun ", "Strumento")


class Tools(DailyTools, MemoryTools, FileTools, PowerTools, ScreenTools, MacTools, KnowTools, MusicTools, SongTools, ExtTools, HandsTools):
    def __init__(self, cfg: dict, memory=None, on_timer: Callable[[str], Awaitable[None]] | None = None,
                 client: httpx.AsyncClient | None = None):
        self.cfg, self.memory, self.on_timer = cfg, memory, on_timer
        self.http = client or httpx.AsyncClient(timeout=8.0, headers={"User-Agent": "Aria/0.2 (personal voice assistant; local use) python-httpx"})
        self.timers: dict[int, asyncio.Task] = {}
        self.timer_meta: dict[int, tuple[float, str]] = {}      # id -> (quando scatta, etichetta): per «quanto manca?» e «annulla il timer»
        self.events: dict[int, dict] = {}                      # id -> {"id", "kind", "label", "payload", "due"}: cose pianificate che NON sono timer (pomodoro, abitudini, sveglia gentile, avvisi)
        self._eid: dict[int, str] = {}                         # id interno -> id su disco (per togliere proprio quella voce da timers.json)
        self.on_event: Callable[[str, str, dict], Awaitable[None]] | None = None   # (tipo, frase da dire, dati): lo imposta Aria (main.py)
        self._tid = 0

    async def run(self, call: ToolCall) -> str:
        fn = {"CERCA": self._search, "WIKI": self._wiki, "METEO": self._weather, "TIMER": self._timer, "TIMER_STATO": self._timer_stato, "TIMER_ANNULLA": self._timer_annulla, "CALCOLA": self._calc,
              "CONVERTI": self._converti, "TRADUCI": self._traduci, "DATA": self._data, "CASO": self._caso, "AIUTO": self._aiuto,
              "RICORDA": self._remember, "DIMENTICA": self._forget, "ORA": self._now, "MEMORIA": self._memoria,
              "SCRIVI": self._scrivi, "SALVA": self._salva, "RICERCA": self._ricerca, "LISTA": self._lista, "NOTA": self._nota, "ELENCO": self._elenco,
              "LEGGI": self._leggi, "RIASSUMI": self._riassumi, "APRI": self._apri,
              "PROMEMORIA": self._promemoria, "PROMEMORIA_LISTA": self._promemoria_lista, "EVENTO": self._evento, "AGENDA": self._agenda,
              "MUSICA": self._musica, "VOLUME": self._volume, "APRI_APP": self._apri_app, "WEB": self._web, "MAPPA": self._mappa,
              "SCORCIATOIA": self._scorciatoia, "SCORCIATOIA_OK": self._scorciatoia_ok, "SCORCIATOIE": self._scorciatoie,
              "DOCUMENTO": self._documento, "BRIEFING": self._briefing, "NON_SO": self._non_so, "SCHERMO": self._schermo, "SISTEMA": self._sistema}.get(call.name)
        if fn is None:
            fn = self._extra_tools().get(call.name)                # le funzioni nuove (giorno.py, …): ogni modulo ha la sua tabella TOOLS
        if fn is None:
            return i18n.pick(f"Strumento '{call.name}' sconosciuto.", f"Unknown tool '{call.name}'.")
        try:
            out = await fn(call.arg)
        except PermissionError:
            log.warning("strumento %s: permesso negato", call.name)
            return i18n.pick("Non ho il permesso di scrivere in quella cartella: controlla i permessi di Aria in Impostazioni di Sistema, sotto Privacy e sicurezza.",
                             "I don't have permission to write in that folder: check Aria's permissions in System Settings, under Privacy & Security.")
        except (WorkspaceError, MacError) as e:                  # problemi spiegabili: il messaggio e' gia' in italiano
            return str(e)
        except (httpx.HTTPError, asyncio.TimeoutError, OSError) as e:
            log.warning("strumento %s: errore di rete %s", call.name, e)
            return i18n.pick(OFFLINE, OFFLINE_EN)
        except Exception as e:                                  # noqa: BLE001
            # Il messaggio dell'errore non si dice e non si registra: potrebbe contenere testo di altri (una pagina, un feed, un libro) o dettagli
            # tecnici senza senso a voce («module 'os' has no attribute…»). Nel registro: il tipo e le righe del programma, che bastano per capire.
            log.error("strumento %s fallito: %s\n%s", call.name, type(e).__name__, "".join(traceback.format_tb(e.__traceback__))[-3000:])
            return i18n.pick("Non ci sono riuscita, scusa: qualcosa è andato storto.", "I couldn't do it, sorry: something went wrong.")
        return out[:1500 if call.name in LONG_OUTPUT else 900]

    def _extra_tools(self) -> dict:
        """Nome -> metodo per le funzioni dei moduli aggiunti come mixin: ognuno dichiara `TOOLS = {"NOME": "_metodo"}`."""
        out = {}
        for klass in type(self).__mro__:
            for name, meth in (klass.__dict__.get("TOOLS") or {}).items():
                out.setdefault(name, getattr(self, meth))
        return out

    # --- semplici
    async def _now(self, arg: str) -> str:
        a = arg.strip().lower()
        if a.startswith("citta:"):                                  # «che ora e' a Tokyo?»: l'ora di la', non la nostra
            from . import worldclock
            hit = worldclock.find_zone(a[6:])
            if not hit:
                return i18n.pick("Non so che fuso orario abbia quel posto.", "I don't know which time zone that place is in.")
            zone, name = hit
            try:
                when = worldclock.time_in(zone)
            except Exception:                                       # noqa: BLE001  (Windows senza il pacchetto tzdata: i fusi orari non ci sono)
                return i18n.pick("Non ho i dati dei fusi orari su questo computer, quindi non so dirti l'ora di là.", "I don't have time zone data on this computer, so I can't tell you the time there.")
            if i18n.is_en():
                said = speak_time(when)[:-1]
                h = when.hour
                part = "at night" if h < 5 else "in the morning" if h < 12 else "in the afternoon" if h < 18 else "in the evening"
                if h not in (0, 12):
                    said += f" {part}"
                today = dt.date.today()
                extra = " It's already tomorrow there." if when.date() > today else " It's still yesterday there." if when.date() < today else ""
                return f"In {name}, {said[0].lower() + said[1:]}.{extra}"
            said = speak_time(when)
            h = when.hour
            if said.startswith(("Sono", "È l'una")) and h not in (0, 12):                 # a 12 ore ci si confonde: si aggiunge «di sera», «di mattina»…
                part = "di notte" if h < 5 else "di mattina" if h < 12 else "del pomeriggio" if h < 18 else "di sera"
                said = said.rstrip(".") + f" {part}."
            said = said[0].lower() + said[1:]                         # «Sono le tre e dieci.» -> «sono le tre e dieci.»
            where = name if name.startswith(("in ", "a ", "nel", "negli", "alle")) else f"a {name}"
            today = dt.date.today()
            extra = " Là è già domani." if when.date() > today else " Là è ancora ieri." if when.date() < today else ""
            return f"{where[0].upper() + where[1:]} {said}{extra}"
        if a.startswith(("data", "giorno", "date", "day")):
            return speak_date()
        return speak_time() if a.startswith(("ora", "time")) else speak_time() + " " + speak_date()

    async def _calc(self, arg: str) -> str:
        try:
            return i18n.pick(f"Fa {speak_number(safe_eval(arg))}.", f"That's {speak_number(safe_eval(arg))}.")
        except Exception:                                       # noqa: BLE001
            return i18n.pick("Non riesco a fare questo calcolo.", "I can't work that out.")

    async def _converti(self, arg: str) -> str:
        from . import everyday
        return everyday.convert(arg)

    async def _data(self, arg: str) -> str:
        from . import everyday
        return everyday.date_answer(arg, self.now_fn())

    TRANSLATE_SYSTEM = ("Sei un traduttore. Traduci la frase nella lingua richiesta. Rispondi SOLO con la traduzione, senza spiegazioni, senza virgolette e senza note. "
                        "Se la lingua richiesta e' l'italiano, traduci in italiano.")

    TRANSLATE_SYSTEM_EN = ("You are a translator. Translate the sentence into the requested language. Reply ONLY with the translation, with no explanations, no quotation marks and no notes. "
                           "If the requested language is English, translate into English.")

    async def _traduci(self, arg: str) -> str:
        """arg = «inglese|buongiorno a tutti». Un prompt a parte, a temperatura zero: il chatbot libero, su questo, scrive «bene morning»."""
        lang, _, body = arg.partition("|")
        lang, body = lang.strip().lower(), body.strip()
        en = i18n.is_en()
        if not body:
            return i18n.pick("Dimmi cosa devo tradurre e in che lingua, per esempio: traduci buongiorno in inglese.", "Tell me what to translate and into which language, for example: translate good morning to Spanish.")
        if lang in ("cinese", "giapponese", "russo", "arabo", "coreano", "greco", "turco", "hindi", "ebraico", "thailandese", "vietnamita", "ucraino",
                    "chinese", "japanese", "russian", "arabic", "korean", "greek", "turkish", "hebrew", "thai", "vietnamese", "ukrainian"):
            return i18n.pick(f"In {lang} non so scrivere né pronunciare bene. Posso tradurre in inglese, francese, spagnolo, tedesco, portoghese e in altre lingue europee.",
                             f"I can't write or pronounce {lang.capitalize()} well. I can translate into Spanish, French, German, Italian, Portuguese and other European languages.")
        if self.generate is None:
            return i18n.pick("Per ora non riesco a tradurre.", "I can't translate right now.")
        system = self.TRANSLATE_SYSTEM_EN if en else self.TRANSLATE_SYSTEM
        out = (await self.generate(system, f"{'Language' if en else 'Lingua'}: {lang}\n{'Sentence' if en else 'Frase'}: {body}", 120, 0.0)).strip()
        out = out.splitlines()[0].strip().strip("\"'«»“” ") if out else ""
        if not out:
            return i18n.pick("Non sono riuscita a tradurlo, riprova.", "I couldn't translate it, try again.")
        return i18n.pick(f"In {lang}: {out}.", f"In {lang.capitalize()}: {out}.")

    async def _caso(self, arg: str) -> str:
        from . import everyday
        return everyday.chance_answer(arg)

    async def _aiuto(self, _arg: str) -> str:
        from . import everyday
        from . import profiles as P
        return everyday.help_text({k: self._on(k) for k in P.POWERS})          # (self._on: vale anche `powers:` nel file di configurazione, come su Windows)

    async def _remember(self, arg: str) -> str:
        if not self.memory:
            return i18n.pick("Memoria disattivata.", "Memory is turned off.")
        if self.memory.private:                                                 # modalita' privata: lo dice, non finge di ricordare
            return self.private_refusal()
        if self.memory.add_fact(arg):
            return i18n.pick("Va bene, me lo ricordo.", "Okay, I'll remember that.")
        return i18n.pick("Lo sapevo già.", "I already knew that.")

    async def _memoria(self, _arg: str) -> str:
        return self.memory.describe() if self.memory else i18n.pick("Memoria disattivata.", "Memory is turned off.")

    async def _forget(self, arg: str) -> str:
        if not self.memory:
            return i18n.pick("Memoria disattivata.", "Memory is turned off.")
        n = self.memory.forget(arg)
        if n:
            return i18n.pick("Fatto, l'ho dimenticato.", "Done, I've forgotten it.")
        return i18n.pick("Non ricordavo niente del genere.", "I didn't remember anything like that.")

    # --- timer
    async def _timer(self, arg: str, at: dt.datetime | None = None) -> str:
        """arg = «dieci minuti | pasta» (una durata) oppure «metti una sveglia alle 7:30 | » (un orario). I timer si salvano su disco e si riarmano
        al prossimo avvio: una sveglia del mattino non si perde se Aria viene riaperta. `at`: l'orario e' gia' deciso (i promemoria di Windows)."""
        dur_txt, _, label = arg.partition("|")
        label = label.strip()
        now = self.now_fn()
        sec = parse_duration(dur_txt) if at is None else max(1, int((at - now).total_seconds()))
        if not sec:
            w = parse_when(dur_txt, now) if dur_txt.strip() else None
            if w and w.has_time:
                at = w.dt
                if re.search(r"\b(?:sveglia|svegliami|wake|alarm)\b", normalize(dur_txt)):
                    from .giorno import morning_alarm
                    at = morning_alarm(at, dur_txt, now)                         # «sveglia alle 6» e' di mattina (le regole degli orari direbbero le 18)
                sec = max(1, int((at - now).total_seconds()))
            else:
                return f"{ASK}|TIMER||" + i18n.pick("Per quanto tempo, o a che ora?", "For how long, or at what time?")
        self.schedule(time.time() + sec, "timer", label)
        if i18n.is_en():
            todo = label.startswith(("to ", "that "))
            if at is not None:
                when = say_when(at, True, now)
                if todo:
                    return pick([f"Okay, {when} I'll remind you {label}.", f"Sure, {when} I'll tell you {label}."])
                return pick([f"Alarm set for {when}", f"Okay, I'll wake you {when}", f"Sure, alarm {when}"]) + (f", for {label}." if label else ".")
            d = fmt_duration(sec)
            if todo:                                                          # «remind me in ten minutes to turn off the oven»
                return pick([f"Okay, in {d} I'll remind you {label}.", f"Sure, in {d} I'll tell you {label}."])
            return pick([f"Timer set: {d}", f"Okay, {d}", f"Sure, I'll let you know in {d}"]) + (f", for {label}." if label else ".")
        if at is not None:
            when = say_when(at, True, now)
            if label.startswith("di "):
                return pick([f"Va bene, {when} ti ricordo {label}.", f"Ok, {when} ti dico {label}."])
            return pick([f"Sveglia impostata {when}", f"Va bene, ti sveglio {when}", f"Ok, sveglia {when}"]) + (f", per {label}." if label else ".")
        d = fmt_duration(sec)
        if label.startswith("di "):                                           # «ricordami tra dieci minuti di spegnere il forno»
            return pick([f"Va bene, tra {d} ti ricordo {label}.", f"Ok, tra {d} ti dico {label}."])
        return pick([f"Timer impostato: {d}", f"Ok, {d}", f"Va bene, ti avviso tra {d}"]) + (f", per {label}." if label else ".")

    def _live_timers(self) -> list[tuple[int, float, str]]:
        now = time.time()
        return sorted([(tid, due, label) for tid, (due, label) in self.timer_meta.items() if tid in self.timers and due > now - 1], key=lambda x: x[1])

    def _drop_timer(self, tid: int) -> None:
        """Annulla un timer SUBITO (anche se il suo compito non e' ancora partito) e lo toglie dal disco: altrimenti ripartirebbe alla prossima apertura."""
        task = self.timers.pop(tid, None)
        due, _label = self.timer_meta.pop(tid, (None, ""))
        ev = self.events.pop(tid, None)
        eid = self._eid.pop(tid, None)
        if task:
            task.cancel()
        if ev is not None and due is None:
            due = ev["due"]
        if due is not None or eid:
            self._save_timers(remove=due, remove_id=eid)

    # ---- pianificatore: timer, sveglie e tutto quello che deve succedere a un'ora precisa
    def schedule(self, due: float, kind: str = "timer", label: str = "", payload: dict | None = None, persist: bool = True) -> int:
        """Arma qualcosa per l'ora `due` (time.time()). kind «timer» = il timer di sempre (si annuncia con on_timer); gli altri tipi (pomodoro, abitudine,
        sveglia_gentile, avviso…) passano da `_ev_<tipo>` e poi da on_event. `persist`: sta anche su disco (timers.json) e si riarma al riavvio."""
        import uuid
        self._tid += 1
        tid = self._tid
        eid = uuid.uuid4().hex[:12]
        self._eid[tid] = eid
        if kind == "timer":
            self.timer_meta[tid] = (due, label)
        else:
            self.events[tid] = {"id": eid, "kind": kind, "label": label, "payload": dict(payload or {}), "due": due}
        self.timers[tid] = asyncio.create_task(self._fire(tid, max(0.0, due - time.time()), label, due))
        if persist:
            entry = {"id": eid, "due": due, "label": label}
            if kind != "timer":
                entry.update(kind=kind, payload=dict(payload or {}))
            self._save_timers(add=entry)
        return tid

    def events_of(self, kind: str) -> list[tuple[int, dict]]:
        """Le cose armate di un certo tipo, dalla prima che scatta."""
        return sorted(((tid, ev) for tid, ev in self.events.items() if ev["kind"] == kind and tid in self.timers), key=lambda x: x[1]["due"])

    def cancel_events(self, kind: str, match=None) -> int:
        n = 0
        for tid, ev in self.events_of(kind):
            if match is None or match(ev):
                self._drop_timer(tid)
                n += 1
        return n

    async def _run_event(self, ev: dict) -> None:
        """È arrivata l'ora di qualcosa che non è un timer: il suo modulo decide cosa dire (e se armare il passo dopo), poi Aria lo dice."""
        handler = getattr(self, f"_ev_{ev['kind']}", None)
        text = ""
        if handler is not None:
            try:
                text = await handler(ev["label"], ev["payload"]) or ""
            except Exception:                                                  # noqa: BLE001
                log.exception("evento %s non riuscito", ev["kind"])
                return
        if self.on_event is not None:
            await self.on_event(ev["kind"], text, ev["payload"])

    async def _timer_stato(self, arg: str) -> str:
        """«quanto manca al timer?», «che timer ho?»"""
        live = self._live_timers()
        if not live and self.events_of("pomodoro"):
            return await self._pomodoro("stato")                                    # «quanto manca?» col pomodoro in corso
        if not live:
            gentle = self.events_of("sveglia_gentile")
            if gentle:                                                              # «che sveglie ho?»: anche la sveglia gentile
                from .timeparse import say_when
                when = dt.datetime.fromtimestamp(gentle[0][1]["due"])
                return i18n.pick(f"Hai la sveglia gentile {say_when(when, True, dt.datetime.now())}.", f"You have the gentle alarm {say_when(when, True, dt.datetime.now())}.")
            return i18n.pick("Non hai nessun timer attivo.", "You don't have any active timers.")
        now = time.time()
        want = normalize(arg)
        if want:
            hit = [t for t in live if want in normalize(t[2])] or live
            live = hit
        if len(live) == 1:
            _tid, due, label = live[0]
            if i18n.is_en():
                return f"{fmt_duration(max(1, int(due - now)))} left" + (f" on the timer for {label}." if label else " on the timer.")
            return f"Mancano {fmt_duration(max(1, int(due - now)))}" + (f" al timer per {label}." if label else " al timer.")
        parts = [f"{fmt_duration(max(1, int(due - now)))}" + ((f" for {label}" if i18n.is_en() else f" per {label}") if label else "") for _t, due, label in live[:4]]
        return (f"You have {words_it(len(live))} timers: " if i18n.is_en() else f"Hai {words_it(len(live))} timer: ") + "; ".join(parts) + "."

    async def _timer_annulla(self, arg: str) -> str:
        """«annulla il timer», «ferma la sveglia della pasta», «cancella tutti i timer»"""
        live = self._live_timers()
        if not live and self.events_of("pomodoro") and not re.search(r"\bsveglia|alarm\b", normalize(arg)):
            return await self._pomodoro("stop")                                     # «ferma il timer» col pomodoro in corso
        if not live:
            if self.cancel_events("sveglia_gentile"):                               # «togli la sveglia»: c'era solo quella gentile
                return i18n.pick("Fatto, ho tolto la sveglia.", "Done, I've removed the alarm.")
            return i18n.pick("Non c'è nessun timer attivo.", "There's no active timer.")
        want = normalize(arg)
        if re.search(r"\b(?:tutti|tutte|all|every)\b", want):
            for tid, _d, _l in live:
                self._drop_timer(tid)
            if len(live) > 1:
                return i18n.pick("Fatto, ho annullato tutti i timer.", "Done, I've cancelled all the timers.")
            return i18n.pick("Fatto, timer annullato.", "Done, timer cancelled.")
        pick_ = [t for t in live if want and (want in normalize(t[2]) or normalize(t[2]) in want and t[2])] if want else []
        if not pick_ and len(live) == 1:
            pick_ = live
        if not pick_:
            names = i18n.pick(" e ", " and ").join(f"{fmt_duration(max(1, int(d - time.time())))}" + ((f" for {l}" if i18n.is_en() else f" per {l}") if l else "") for _t, d, l in live[:4])
            return f"{ASK}|TIMER_ANNULLA||" + i18n.pick(f"Hai più di un timer: {names}. Quale annullo?", f"You have more than one timer: {names}. Which one should I cancel?")
        for tid, _d, label in pick_:
            self._drop_timer(tid)
        return i18n.pick("Fatto, ho annullato il timer", "Done, I've cancelled the timer") + ((i18n.pick(f" per {pick_[0][2]}.", f" for {pick_[0][2]}.")) if len(pick_) == 1 and pick_[0][2] else ".")

    async def _fire(self, tid: int, sec: float, label: str, due: float | None = None) -> None:
        due = time.time() + sec if due is None else due
        fired = False
        try:
            while (left := due - time.time()) > 0:
                await asyncio.sleep(min(left, 30.0))                         # a pezzi, sull'orologio vero: asyncio conta solo il tempo da sveglio, cosi' dopo uno stop del Mac scatta subito
            fired = True
            self.timers.pop(tid, None)                                       # (scattato: non e' piu' «attivo» mentre lo si annuncia)
            ev = self.events.get(tid)
            if ev is not None:
                await self._run_event(ev)
            elif self.on_timer:
                await self.on_timer(label or i18n.pick("il tempo che avevi chiesto", "the time you asked for"))
        finally:
            self.timers.pop(tid, None)
            self.timer_meta.pop(tid, None)
            self.events.pop(tid, None)
            eid = self._eid.pop(tid, None)
            if fired:                                                        # chiusura di Aria (compito annullato): resta su disco e si riarma alla prossima apertura
                self._save_timers(remove=due, remove_id=eid)

    # ---- timer che sopravvivono al riavvio
    def _timers_path(self) -> str | None:
        d = self.cfg.get("data_dir")
        return os.path.join(d, "timers.json") if d else None

    def _save_timers(self, add: tuple | dict | None = None, remove: float | None = None, remove_id: str | None = None) -> None:
        path = self._timers_path()
        if not path:
            return
        try:
            items = []
            if os.path.exists(path):
                with open(path, encoding="utf-8") as f:
                    items = json.load(f)
            items = [i for i in items if isinstance(i, dict) and isinstance(i.get("due"), (int, float))] if isinstance(items, list) else []
        except (OSError, ValueError):
            items = []
        if add:
            items.append(add if isinstance(add, dict) else {"due": add[1], "label": add[2]})
        if remove_id and any(i.get("id") == remove_id for i in items):
            items = [i for i in items if i.get("id") != remove_id]                  # (due sveglie alla stessa ora: si toglie solo quella giusta)
        elif remove is not None:
            items = [i for i in items if i.get("id") or abs(i["due"] - remove) > 0.5]
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            tmp = path + ".tmp"
            with open(tmp, "w") as f:                                       # (file nuovo e poi scambio: se Aria si chiude a meta' scrittura le sveglie non si perdono)
                json.dump([i for i in items if i["due"] > time.time() - 600], f)
            os.replace(tmp, path)
        except OSError as e:
            log.debug("timer non salvati: %s", e)

    async def restore_timers(self) -> int:
        """Riarma i timer rimasti (chiamato all'avvio). Uno scaduto da poco viene annunciato subito, uno molto vecchio si butta.
        I file di prima (solo «due» e «label») valgono ancora: sono timer."""
        path = self._timers_path()
        n = 0
        items = []
        if path and os.path.exists(path):
            try:
                with open(path, encoding="utf-8") as f:
                    items = json.load(f)
            except (OSError, ValueError):
                items = []
        for i in items if isinstance(items, list) else []:
            if not isinstance(i, dict) or not isinstance(i.get("due"), (int, float)):
                continue
            left = i["due"] - time.time()
            if left < -600:
                continue
            self._tid += 1
            tid = self._tid
            kind = i.get("kind") or "timer"
            if i.get("id"):
                self._eid[tid] = i["id"]
            if kind == "timer":
                self.timer_meta[tid] = (i["due"], i.get("label", ""))
            else:
                self.events[tid] = {"id": i.get("id") or "", "kind": kind, "label": i.get("label", ""), "payload": i.get("payload") or {}, "due": i["due"]}
            self.timers[tid] = asyncio.create_task(self._fire(tid, max(1.0, left), i.get("label", ""), i["due"]))
            n += 1
        for klass in type(self).__mro__:                                   # i moduli che ricalcolano da soli il prossimo appuntamento (abitudini, avvisi del calendario)
            rearm = klass.__dict__.get("_rearm")
            if rearm is not None:
                try:
                    n += rearm(self) or 0
                except Exception:                                          # noqa: BLE001
                    log.exception("riarmo di %s non riuscito", klass.__name__)
        return n

    # --- meteo (Open-Meteo: gratuito, senza chiave)
    async def _weather(self, arg: str) -> str:
        from . import everyday
        loc = self.cfg.get("location") or {}
        sun = arg.startswith("@sole")                                      # «a che ora tramonta il sole?»: alba e tramonto di Open-Meteo
        arg = arg[len("@sole"):].strip() if sun else arg
        offs, label, rest = everyday.forecast_when(arg, self.now_fn().date())
        if offs is None:
            return label                                                   # oltre i 15 giorni le previsioni non ci sono: lo dice invece di dare quelle di oggi
        if i18n.is_en():
            city = re.sub(r"\b(?:in|at|for|the|weather|forecast|what|what's|whats|how's|hows|how|is|it|like|will|be|going|to|outside|there|now|temperature|raining|rain|sunny|snow|snowing|cold|hot|warm|check|tell|me|about|of|a|an|and|then|please)\b", " ", rest, flags=re.I).strip(" ,.?")
        else:
            city = re.sub(r"\b(a|di|meteo|tempo|previsioni|per|il|la|in)\b", " ", rest, flags=re.I).strip(" ,.")
        city = re.sub(r"\s+", " ", city)
        home = (self.memory.get_profile("city") if self.memory else None) or loc.get("city")      # la citta' detta dall'utente vale piu' di quella in config
        target = city or home
        if not target:
            return NEED_CITY
        if loc.get("city") and loc.get("lat") is not None and normalize(target) == normalize(loc["city"]):
            lat, lon, name = loc["lat"], loc["lon"], loc["city"]
        else:
            g = await self.http.get("https://geocoding-api.open-meteo.com/v1/search", params={"name": target, "count": 1, "language": i18n.language()})
            res = (g.json().get("results") or [])
            if not res:
                return i18n.pick(f"Non trovo la città '{target}'.", f"I can't find the city '{target}'.")
            lat, lon, name = res[0]["latitude"], res[0]["longitude"], res[0]["name"]
        days = max(offs) + 1
        en = i18n.is_en()
        if sun:
            r = await self.http.get("https://api.open-meteo.com/v1/forecast", params={"latitude": lat, "longitude": lon, "timezone": "auto", "forecast_days": days, "daily": "sunrise,sunset"})
            d = r.json()["daily"]
            day = offs[0]
            rise, setting = dt.datetime.fromisoformat(d["sunrise"][day]), dt.datetime.fromisoformat(d["sunset"][day])
            if en:
                return f"{label} in {name} the sun rises at {speak_clock(rise)} and sets at {speak_clock(setting)}."
            return f"{label} a {name} il sole sorge alle {speak_clock(rise)} e tramonta alle {speak_clock(setting)}."
        imperial = en and i18n.units(self.cfg) == "imperial"
        params = {"latitude": lat, "longitude": lon, "timezone": "auto", "forecast_days": days,
                  "current": "temperature_2m,weather_code,wind_speed_10m",
                  "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max"}
        if imperial:
            params["temperature_unit"] = "fahrenheit"
        r = await self.http.get("https://api.open-meteo.com/v1/forecast", params=params)
        d = r.json()
        daily = d["daily"]
        wmo = WMO_EN if en else WMO
        parts = []
        for k, day in enumerate(offs):
            rain = round(daily['precipitation_probability_max'][day] or 0)
            wd = (self.now_fn().date() + dt.timedelta(days=day)).weekday()
            lead = label if len(offs) == 1 else (speech_en.DAYS[wd] if en else GIORNI[wd].capitalize())
            if en:
                head = f"{lead} in {name}" if k == 0 or len(offs) == 1 else lead
                parts.append(f"{head}: {wmo.get(daily['weather_code'][day], 'variable')}, "
                             f"between {round(daily['temperature_2m_min'][day])} and {round(daily['temperature_2m_max'][day])} degrees, "
                             f"{rain} percent chance of rain.")
                continue
            head = f"{lead} a {name}" if k == 0 or len(offs) == 1 else lead
            parts.append(f"{head}: {wmo.get(daily['weather_code'][day], 'variabile')}, "
                         f"tra {round(daily['temperature_2m_min'][day])} e {round(daily['temperature_2m_max'][day])} gradi, "
                         f"probabilità di pioggia {rain} per cento.")
        txt = " ".join(parts)
        if offs == [0]:
            c = d["current"]
            if en:
                txt += f" Right now it's {round(c['temperature_2m'])} degrees, {wmo.get(c['weather_code'], 'variable')}."
            else:
                txt += f" Adesso ci sono {round(c['temperature_2m'])} gradi, {wmo.get(c['weather_code'], 'variabile')}."
        return txt

    # --- Wikipedia
    async def _get_json(self, url: str, params: dict | None = None, tries: int = 2):
        """GET con un secondo tentativo: Wikipedia ogni tanto risponde 429/vuoto se le richieste sono ravvicinate."""
        for k in range(tries):
            r = await self.http.get(url, params=params)
            if r.status_code == 200:
                try:
                    return r.json()
                except ValueError:
                    pass
            await asyncio.sleep(0.6 * (k + 1))
        return None

    async def _wiki(self, arg: str) -> str:
        wiki = i18n.language()
        s = await self._get_json(f"https://{wiki}.wikipedia.org/w/api.php",
                                 {"action": "opensearch", "search": arg, "limit": 1, "format": "json", "namespace": 0})
        if not s or not s[1]:
            return i18n.pick(f"Su Wikipedia non trovo niente su '{arg}'.", f"I can't find anything about '{arg}' on Wikipedia.")
        d = await self._get_json(f"https://{wiki}.wikipedia.org/api/rest_v1/page/summary/" + s[1][0].replace(" ", "_"))
        ex = ((d or {}).get("extract") or "").strip()
        return (f"{s[1][0]}: " + ex[:520]) if ex else i18n.pick(f"Nessun riassunto per '{s[1][0]}'.", f"No summary for '{s[1][0]}'.")

    # --- ricerca web gratuita: SearXNG (tuo) oppure DuckDuckGo via libreria ddgs
    async def _web_results(self, arg: str, n: int | None = None) -> list[tuple[str, str, str]]:
        """[(titolo, testo, indirizzo)] dalla ricerca web (SearXNG tuo, oppure DuckDuckGo via ddgs)."""
        cfg = self.cfg["tools"]["web_search"]
        n = n or cfg.get("max_results", 4)
        if cfg.get("searxng_url"):
            r = await self.http.get(cfg["searxng_url"].rstrip("/") + "/search",
                                    params={"q": arg, "format": "json", "language": "en-US" if i18n.is_en() else "it-IT", "safesearch": 1})
            return [(x.get("title", ""), x.get("content", ""), x.get("url", "")) for x in r.json().get("results", [])[:n]]

        def blocking():
            from ddgs import DDGS                          # pip install ddgs
            return [(x.get("title", ""), x.get("body", ""), x.get("href", "")) for x in DDGS().text(arg, region="us-en" if i18n.is_en() else "it-it", max_results=n)]
        return await asyncio.get_running_loop().run_in_executor(None, blocking)

    async def _search(self, arg: str) -> str:
        results = await self._web_results(arg)
        if not results:
            return i18n.pick(f"Nessun risultato per '{arg}'.", f"No results for '{arg}'.")
        return i18n.pick("Risultati: ", "Results: ") + " | ".join(f"{t}: {b[:160]}" for t, b, _u in results)
