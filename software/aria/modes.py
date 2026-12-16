"""Blocco 5 (Sapere) — le «modalità» della conversazione. Due tipi:

- di NAVIGAZIONE (cucina passo passo, lettura): prendono solo le loro parole («avanti», «ripeti», «ingredienti»); tutto il resto passa come sempre
  (un timer, la musica, una domanda). Finiscono da sole all'ultimo passo o alla fine del testo, e durano qualche ora al massimo;
- di RISPOSTA (giochi, ripasso, inglese, interprete, accordatore): ogni frase è una risposta, tranne una frase d'uscita rigida («basta», «fine del
  gioco», «smettiamo»). Tra un giro e l'altro («Ne vuoi un altro?») una frase che non è un sì o un no chiude il gioco e passa come sempre.

Le frasi dette in modalità non vanno nella cronologia del chatbot, non insegnano niente alla memoria e non passano mai da intent.detect: nell'interprete
«chiama la mamma» detto da un'altra persona si traduce, non si esegue. Qui solo logica pura: chi parla, chi chiama il chatbot e i timer è la conversazione
(vedi Ctx), così le prove girano senza voce e senza modelli."""
from __future__ import annotations

import random
import re
import time
from dataclasses import dataclass, field
from typing import Awaitable, Callable

from . import i18n
from .textutil import normalize


@dataclass
class Ctx:
    """Quello che una modalità può usare: il chatbot (solo testo semplice, mai i [[COMANDI]]), gli strumenti sicuri (il timer), la cartella."""
    gen: Callable[..., Awaitable[str]] | None = None             # (system, user, max_tokens, temperature) -> testo
    run: Callable[[object], Awaitable[str]] | None = None        # esegue un ToolCall (solo TIMER, vedi Cooking)
    ws: object | None = None                                     # la cartella di Aria (workspace.Workspace) o None
    rng: random.Random = field(default_factory=random.Random)


_CMD = re.compile(r"\[\[.*?\]\]|\[\[.*$", re.S)


async def ask(ctx: Ctx, system: str, user: str, max_tokens: int = 200, temperature: float | None = None) -> str:
    """Il chatbot per le modalità: testo semplice, senza i [[COMANDI]] (una modalità non lancia mai strumenti per conto del chatbot)."""
    if ctx.gen is None:
        return ""
    try:
        out = await ctx.gen(system, user, max_tokens, temperature)
    except Exception:                                                           # noqa: BLE001
        return ""
    return _CMD.sub(" ", out or "").strip()


def _t(text: str) -> str:
    """La frase come si confronta: minuscole, senza accenti né punteggiatura, senza «Aria», «ok», «dai» davanti o «per favore» in fondo."""
    t = re.sub(r"\s+", " ", normalize((text or "").replace("’", "'")))            # («un po' di»: l'apostrofo lasciava due spazi)
    t = re.sub(r"^(?:(?:aria|ok|okay|dai|allora|beh|be|ehm|senti|ascolta|ehi|hey|well|so|um|uh|oh|ah)\s+)+", "", t)
    t = re.sub(r"(?:\s+(?:aria|per favore|grazie|please|thanks|thank you))+$", "", t)
    return t.strip()


def _yes(text: str) -> bool:
    from .confirm import is_yes
    t = _t(text)
    return is_yes(text) or bool(re.fullmatch(r"(?:si|certo|ok|okay|va bene|volentieri|dai|vai|ancora|un altro|un altra|un altro ancora|un altra ancora|ne voglio un altr[oa]|"
                                             r"facciamone un altr[oa]|altr[oa]|yes|yeah|yep|sure|ok sure|another|another one|one more|again|go on|go ahead|why not)", t))


def _no(text: str) -> bool:
    from .confirm import is_no
    t = _t(text)
    return is_no(text) or bool(re.fullmatch(r"(?:no|no grazie|basta|basta cosi|per ora basta|non ora|un altra volta|nope|no thanks|not now|maybe later|that s enough|i m good)", t))


_EXIT_IT = re.compile(
    r"^(?:fine|esci|smettiamo|smettila|smetti|abbiamo finito|chiudiamo|chiudiamo qui|finiamo qui|finiamola qui|lascia stare|lascia perdere|lasciamo stare|lasciamo perdere|"
    r"(?:fine|basta|stop|chiudi|esci)\s+(?:con\s+)?(?:(?:il|lo|la|l|i|gli|le|del|dello|della|dell|dei|degli|delle|al|alla|all|col|con il|con la)\s+)?"
    r"(?:gioco|giochi|giocare|partita|quiz|indovinell[oi]|ricetta|cucina|cucinare|lettura|leggere|libro|articolo|ripasso|ripassare|domande|inglese|interprete|"
    r"traduzion[ei]|tradurre|accordatore|accordare|catena|catena di parole|venti domande|modalita)|"
    r"smettiamo di (?:giocare|cucinare|leggere|ripassare|tradurre|accordare|parlare in inglese|fare pratica)|smetti di (?:tradurre|leggere|fare l interprete|farmi domande)|"
    r"non (?:gioco|voglio giocare|voglio piu giocare) piu|non voglio piu giocare|esci dal(?:la)? (?:gioco|quiz|ricetta|modalita|lettura|ripasso|interprete))$")
_EXIT_EN = re.compile(
    r"^(?:exit|quit|i quit|stop playing|stop the game|end the game|game over|we re done|were done|let s stop|lets stop|that s it|thats it|never mind|forget it|leave it|"
    r"stop (?:cooking|reading|translating|the lesson|the quiz|the review|tuning|the recipe|the book|the article|interpreting)|enough english|no more english|"
    r"end (?:the )?(?:quiz|review|lesson|recipe|translation)|exit (?:the )?(?:game|quiz|recipe|review|mode))$")


def is_exit(text: str) -> bool:
    """La frase d'uscita da una modalità: rigida, tutta la frase («fine del gioco», «smettiamo»), mai un pezzo di una risposta."""
    t = _t(text)
    return bool(t) and bool((_EXIT_EN if i18n.is_en() else _EXIT_IT).match(t))


def _repeat(text: str) -> bool:
    from . import dialog
    t = _t(text)
    return dialog.is_repeat_request(text) or bool(re.fullmatch(r"(?:ripeti|ripetilo|ripetila|ripeti la domanda|ripeti l indovinello|rileggi|rileggimelo|me lo ripeti|"
                                                               r"repeat|repeat that|repeat the question|say it again|read it again)", t))


def _list_it(items: list[str]) -> str:
    items = [x for x in items if x]
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + i18n.pick(" e ", " and ") + items[-1]


# ============================================================================== la modalità
class Mode:
    name = "modalita"
    answer = False                       # True: ogni frase è sua (tranne l'uscita); False: solo le sue parole
    quiet = False                        # True: il testo letto è scritto da altri (pagine web): detto, mai scritto nel registro
    ttl = 180.0                          # secondi di vita dall'ultimo uso (sopravvive alla fine della conversazione)
    wait = None                          # quanto aspettare la risposta (secondi) invece del solito: chi pensa a un indovinello ci mette un po'
    lang = None                          # "en": riconoscimento e voce in inglese (allenamento d'inglese)

    def __init__(self):
        self.t = time.time()
        self.done = False
        self.last: list[str] = []

    def alive(self, now: float | None = None) -> bool:
        return not self.done and ((now if now is not None else time.time()) - self.t) < self.ttl

    def touch(self) -> None:
        self.t = time.time()

    def claims(self, text: str) -> bool:
        """Questa frase è per la modalità? (Sincrono: si decide PRIMA di parlare.) Le modalità di risposta prendono tutto."""
        return self.answer

    def wants_exit(self, text: str) -> bool:
        return is_exit(text)

    def preface(self) -> list[str]:
        """Le frasi fisse da dire subito all'apertura, prima di open() (che puo' aspettare il chatbot): niente silenzio mentre prepara."""
        return []

    async def open(self, ctx: Ctx) -> list[str]:
        return []

    async def turn(self, text: str, ctx: Ctx) -> list[str]:
        return []

    def bye(self) -> list[str]:
        return [i18n.pick("Va bene, chiudiamo qui.", "Okay, let's stop here.")]

    def reminder(self) -> str:
        """La frase fissa all'inizio di una nuova conversazione se la modalità è ancora viva: così «che tempo fa?» non diventa in silenzio una risposta."""
        return i18n.pick("Siamo ancora nel gioco: dimmi la tua risposta, oppure «basta» per smettere.", "We're still in the game: tell me your answer, or say \"stop\" to quit.")

    def note(self) -> str:
        """Il segnaposto per la cronologia del chatbot: sa che c'è stato, non vede le frasi."""
        return i18n.pick("(Abbiamo fatto un gioco a voce.)", "(We played a voice game.)")

    def said(self, lines: list[str]) -> list[str]:
        self.last = [x for x in lines if x]
        return self.last


# ============================================================================== SAPERE-07 — cucina passo passo
@dataclass
class Recipe:
    title: str
    ingredients: list[str]
    steps: list[str]


_ING_H = re.compile(r"(?i)^\s*(?:#{1,6}\s*|\*\*\s*)?(?:gli\s+)?(ingredienti|ingredients)\b[^\n]*$")
_STEP_H = re.compile(r"(?i)^\s*(?:#{1,6}\s*|\*\*\s*)?(preparazione|procedimento|procedura|istruzioni|passaggi|come si prepara|esecuzione|preparation|method|directions|instructions|steps)\b[^\n]*$")
_HEAD = re.compile(r"^\s*(?:#{1,6}\s+\S|\*\*[^*\n]{2,60}\*\*\s*:?\s*$)")
_ITEM = re.compile(r"^\s*(?:[-*•+]|\d{1,2}\s*[.)]|\[[ xX]\])\s+(.*\S)\s*$")
_NUM_ITEM = re.compile(r"^\s*\d{1,2}\s*[.)]\s+(.*\S)\s*$")


def _clean_md(s: str) -> str:
    s = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", s)
    s = re.sub(r"[*_`#>]+", "", s)
    return re.sub(r"\s+", " ", s).strip(" -–:")


def parse_recipe(text: str, title: str = "") -> Recipe | None:
    """Una ricetta scritta in un file (quelle che scrive Aria: «## Ingredienti», «## Preparazione» con i passaggi numerati; ma anche paragrafi):
    il titolo, gli ingredienti e i passi. None se non ha almeno due passi."""
    lines = (text or "").splitlines()
    head = next((_clean_md(ln) for ln in lines if re.match(r"^\s*#\s+\S", ln)), "")
    sec, ings, raw_steps = None, [], []
    for ln in lines:
        if _ING_H.match(ln) and len(ln) < 80:
            sec = "ing"
            continue
        if _STEP_H.match(ln) and len(ln) < 80:
            sec = "steps"
            continue
        if _HEAD.match(ln):
            sec = None
            continue
        if sec == "ing":
            m = _ITEM.match(ln)
            if m:
                ings.append(_clean_md(m.group(1)))
        elif sec == "steps":
            raw_steps.append(ln)
    steps: list[str] = []
    if any(_ITEM.match(ln) for ln in raw_steps):
        for ln in raw_steps:
            m = _ITEM.match(ln)
            if m:
                steps.append(_clean_md(m.group(1)))
            elif ln.strip() and steps:
                steps[-1] = (steps[-1] + " " + _clean_md(ln)).strip()        # (un passo che va a capo)
    else:
        paras = [_clean_md(p) for p in re.split(r"\n\s*\n", "\n".join(raw_steps)) if p.strip()]
        if len(paras) == 1:
            paras = [s for s in re.split(r"(?<=[.!?])\s+(?=[A-ZÀ-Ý])", paras[0]) if s.strip()]
        steps = paras
    if len(steps) < 2:                                                          # senza titoli: i punti numerati di tutto il file
        steps = [_clean_md(m.group(1)) for m in (_NUM_ITEM.match(ln) for ln in lines) if m]
    steps = [s for s in steps if re.search(r"[A-Za-zÀ-ÿ]{3}", s)]
    if len(steps) < 2:
        return None
    return Recipe(title=(head or title).strip() or i18n.pick("la ricetta", "the recipe"), ingredients=[x for x in ings if x][:40], steps=steps[:40])


_NUMW = {"un": 1, "uno": 1, "una": 1, "due": 2, "tre": 3, "quattro": 4, "cinque": 5, "sei": 6, "sette": 7, "otto": 8, "nove": 9, "dieci": 10, "undici": 11, "dodici": 12,
         "quindici": 15, "venti": 20, "venticinque": 25, "trenta": 30, "quaranta": 40, "quarantacinque": 45, "cinquanta": 50, "sessanta": 60, "novanta": 90,
         "a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
         "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "ninety": 90}
_UNIT = {"secondi": 1, "secondo": 1, "sec": 1, "seconds": 1, "second": 1, "minuti": 60, "minuto": 60, "min": 60, "minutes": 60, "minute": 60, "mins": 60,
         "ore": 3600, "ora": 3600, "h": 3600, "hours": 3600, "hour": 3600}
_DUR = re.compile(r"\b(\d+(?:[.,]\d+)?|" + "|".join(sorted((k for k in _NUMW if len(k) > 2), key=len, reverse=True)) + r")"
                  r"(?:\s*(?:-|–|o|a|or|to)\s*(?:\d+(?:[.,]\d+)?|\w+))?\s*(secondi|secondo|sec|seconds|second|minuti|minuto|min|minutes|minute|mins|ore|ora|h|hours|hour)\b")


def step_seconds(step: str) -> int | None:
    """Quanto dura un passo, se lo dice («cuoci 10 minuti», «per 8-10 minuti» = 8, «mezz'ora», «half an hour»). Tra 30 s e 6 ore, altrimenti None."""
    t = (step or "").lower().replace("’", "'")
    sec = None
    if re.search(r"\bun quarto d'ora\b|\ba quarter of an hour\b", t):
        sec = 900
    elif re.search(r"\bun'ora e mezza\b|\ban hour and a half\b", t):
        sec = 5400
    elif re.search(r"\bmezz'ora\b|\bmezzora\b|\bhalf an hour\b", t):
        sec = 1800
    else:
        m = _DUR.search(t)
        if m:
            n = m.group(1).replace(",", ".")
            val = float(n) if re.match(r"\d", n) else float(_NUMW.get(n, 0))
            sec = int(val * _UNIT[m.group(2)]) if val else None
        elif re.search(r"\bun'ora\b|\ban hour\b", t):
            sec = 3600
    return sec if sec and 30 <= sec <= 6 * 3600 else None


def _dur_words(sec: int) -> str:
    if sec % 3600 == 0:
        h = sec // 3600
        return i18n.pick("un'ora" if h == 1 else f"{h} ore", "an hour" if h == 1 else f"{h} hours")
    if sec % 60 == 0:
        m = sec // 60
        return i18n.pick("un minuto" if m == 1 else f"{m} minuti", "a minute" if m == 1 else f"{m} minutes")
    return i18n.pick(f"{sec} secondi", f"{sec} seconds")


_C_NEXT = re.compile(r"^(?:avanti|vai avanti|andiamo avanti|prossimo|il prossimo|prossimo passo|passo successivo|il passo dopo|successivo|e poi|poi|dopo|e adesso|e ora|"
                     r"fatto|ok fatto|ho fatto|ho finito|finito|fatto anche questo|continua|next|next step|go on|done|ok done|i m done|what s next|and then|then what|"
                     r"what now|carry on|continue|keep going|move on)$")
_C_BACK = re.compile(r"^(?:indietro|torna indietro|vai indietro|il passo prima|passo precedente|quello prima|torna al passo prima|il precedente|"
                     r"back|go back|previous|previous step|the step before|last step)$")
_C_ING = re.compile(r"^(?:(?:dimmi |ripeti |rileggi |ripetimi )?(?:gli )?ingredienti|quali sono gli ingredienti|cosa mi serve|che cosa mi serve|che ingredienti servono|cosa serve|"
                    r"cosa ci vuole|(?:what are the |the |read the |repeat the )?ingredients|what do i need|what s needed)$")
_C_WHERE = re.compile(r"^(?:a che passo siamo|dove siamo|a che punto siamo|quanti passi mancano|quanti passi sono|quanto manca alla fine|"
                      r"which step are we on|where are we|how many steps are left|how many steps)$")
_C_GOTO = re.compile(r"^(?:vai al |torna al |leggimi il |dimmi il |go to |read )?(?:passo|step)\s+(?:numero\s+|number\s+)?(\d{1,2}|\w+)$")
_C_TIMER = re.compile(r"^(?:via|vai col timer|parti|pronti|partito|ok via|metti il timer|fai partire il timer|avvia il timer|timer|go|start|start the timer|set the timer|"
                      r"start it|timer please|ok go)$")
_ORD = {"primo": 1, "secondo": 2, "terzo": 3, "quarto": 4, "quinto": 5, "sesto": 6, "settimo": 7, "ottavo": 8, "nono": 9, "decimo": 10,
        "first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7, "eighth": 8, "ninth": 9, "tenth": 10}


class Cooking(Mode):
    """SAPERE-07: la ricetta un passo alla volta («avanti», «ripeti», «indietro», «ingredienti», «passo 3»); se un passo ha una durata, a «via» parte
    un timer con il nome del passo. Finisce da sola dopo l'ultimo passo."""
    name = "cucina"
    ttl = 3 * 3600.0

    def __init__(self, recipe: Recipe):
        super().__init__()
        self.r = recipe
        self.i = -1                                                             # il passo a cui siamo (-1: non ancora cominciato)
        self.timers: set[int] = set()

    def claims(self, text: str) -> bool:
        t = _t(text)
        return bool(t) and (any(rx.match(t) for rx in (_C_NEXT, _C_BACK, _C_ING, _C_WHERE, _C_TIMER)) or _repeat(text) or bool(_C_GOTO.match(t) and self._goto(t)))

    def wants_exit(self, text: str) -> bool:
        return is_exit(text) or _t(text) in ("abbiamo finito di cucinare", "ho finito di cucinare", "basta ricetta", "we re done cooking", "i m done cooking")

    def _goto(self, t: str) -> int | None:
        m = _C_GOTO.match(t)
        if not m:
            return None
        w = m.group(1)
        n = int(w) if w.isdigit() else (_NUMW.get(w) or _ORD.get(w))
        return n if n and 1 <= n <= len(self.r.steps) else None

    async def open(self, ctx: Ctx) -> list[str]:
        n, ings = len(self.r.steps), self.r.ingredients
        lines = [i18n.pick(f"Facciamo «{self.r.title}»: sono {n} passi.", f"Let's make \"{self.r.title}\": there are {n} steps.")]
        if 0 < len(ings) <= 10:
            lines.append(i18n.pick("Ti servono: ", "You'll need: ") + _list_it(ings) + ".")
        elif ings:
            lines.append(i18n.pick(f"Gli ingredienti sono {len(ings)}: se vuoi te li leggo, dimmi «ingredienti».",
                                   f"There are {len(ings)} ingredients: say \"ingredients\" and I'll read them out."))
        lines.append(i18n.pick("Quando sei pronto, dimmi «avanti» e cominciamo.", "When you're ready, say \"next\" and we'll start."))
        return self.said(lines)

    def _step(self, i: int) -> list[str]:
        n = len(self.r.steps)
        if i >= n:
            self.done = True
            return self.said([i18n.pick("Era l'ultimo passo. Buon appetito!", "That was the last step. Enjoy your meal!")])
        self.i = max(0, i)
        step = self.r.steps[self.i]
        lines = [i18n.pick(f"Passo {self.i + 1}: ", f"Step {self.i + 1}: ") + step.rstrip(".") + "."]
        sec = step_seconds(step)
        if sec:
            lines.append(i18n.pick(f"Quando cominci, dimmi «via» e metto un timer di {_dur_words(sec)}.", f"When you start, say \"go\" and I'll set a timer for {_dur_words(sec)}."))
        if self.i == n - 1:
            lines.append(i18n.pick("È l'ultimo passo.", "This is the last step."))
        elif self.i == 0:
            lines.append(i18n.pick("Dimmi «avanti» quando hai fatto.", "Say \"next\" when you're done."))
        return self.said(lines)

    async def turn(self, text: str, ctx: Ctx) -> list[str]:
        t = _t(text)
        n = len(self.r.steps)
        if _C_TIMER.match(t):
            if self.i < 0:
                return self._step(0)
            sec = step_seconds(self.r.steps[self.i])
            if not sec:
                return self.said([i18n.pick("In questo passo non c'è un tempo da misurare. Dimmi «avanti» quando hai fatto.",
                                            "There's no time to measure in this step. Say \"next\" when you're done.")])
            if ctx.run is None:
                return self.said([i18n.pick("Adesso non riesco a mettere il timer.", "I can't set the timer right now.")])
            from .textutil import ToolCall
            label = i18n.pick(f"{self.r.title}, passo {self.i + 1}", f"{self.r.title}, step {self.i + 1}")
            dur = _dur_words(sec).replace("un'ora", "1 ora").replace("un minuto", "1 minuto").replace("an hour", "1 hour").replace("a minute", "1 minute")
            res = await ctx.run(ToolCall("TIMER", f"{dur} | {label}"))
            self.timers.add(self.i)
            return self.said([res])
        if _C_NEXT.match(t):
            return self._step(self.i + 1)
        if _C_BACK.match(t):
            if self.i <= 0:
                return self.said([i18n.pick("Siamo al primo passo.", "We're at the first step.")] + self._step(0))
            return self._step(self.i - 1)
        if _C_ING.match(t):
            if not self.r.ingredients:
                return self.said([i18n.pick("Nella ricetta non c'è l'elenco degli ingredienti.", "The recipe doesn't list the ingredients.")])
            return self.said([i18n.pick("Gli ingredienti: ", "The ingredients: ") + _list_it(self.r.ingredients) + "."])
        if _C_WHERE.match(t):
            if self.i < 0:
                return self.said([i18n.pick(f"Non abbiamo ancora cominciato: sono {n} passi. Dimmi «avanti».", f"We haven't started yet: there are {n} steps. Say \"next\".")])
            left = n - self.i - 1
            return self.said([i18n.pick(f"Siamo al passo {self.i + 1} di {n}", f"We're on step {self.i + 1} of {n}") +
                              (i18n.pick(f": ne mancano {left}." if left != 1 else ": ne manca uno.", f", {left} to go." if left != 1 else ", one to go.") if left else
                               i18n.pick(": è l'ultimo.", ": it's the last one."))])
        k = self._goto(t)
        if k:
            return self._step(k - 1)
        if _repeat(text):
            return self._step(self.i) if self.i >= 0 else self.said(list(self.last) or await self.open(ctx))
        return self.said(list(self.last))

    def bye(self) -> list[str]:
        return [i18n.pick("Va bene, chiudo la ricetta.", "Okay, I'll close the recipe.")]

    def note(self) -> str:
        return i18n.pick(f"(Ti sto guidando nella ricetta «{self.r.title}», un passo alla volta.)", f"(I'm walking you through the recipe \"{self.r.title}\", one step at a time.)")


def find_recipe(ws, dish: str | None) -> tuple[str, Recipe] | None:
    """La ricetta nella cartella: quella che somiglia al piatto detto («la carbonara»), oppure la più recente che sia davvero una ricetta."""
    if ws is None:
        return None
    try:
        names = [n for n, _sz in ws.list()]
    except Exception:                                                           # noqa: BLE001
        return None
    order: list[str] = []
    if dish:
        try:
            hit = ws.find(dish)
        except Exception:                                                       # noqa: BLE001
            hit = None
        if hit:
            order.append(hit)
        words = [w for w in normalize(dish).split() if len(w) >= 4]
        order += [n for n in names if words and all(w in normalize(n) for w in words) and n not in order]
    else:
        order += [n for n in names if re.search(r"ricett|recipe", normalize(n))] + names[:12]
    seen = set()
    for n in order:
        if n in seen or not n.lower().endswith((".md", ".txt", ".docx", ".pdf", ".rtf")):
            continue
        seen.add(n)
        try:
            text = ws.read(n, 60_000)
        except Exception:                                                       # noqa: BLE001
            continue
        r = parse_recipe(text, ws.display(n) if hasattr(ws, "display") else n)
        if r is not None and (dish or re.search(r"ricett|recipe", normalize(n)) or re.search(r"(?im)^\s*(?:#+\s*|\*\*)?(?:ingredienti|ingredients)\b", text)):
            return n, r                                                         # (senza un piatto detto: un file che si chiama ricetta, o che ha gli ingredienti)
    return None


# ============================================================================== SAPERE-11 — indovinelli
# (scritti apposta per Aria; le risposte accettate sono parole intere, con le varianti più comuni)
RIDDLES_IT = [
    ("Più ne togli, più diventa grande. Che cos'è?", ["buco", "buca", "buchi", "fosso", "fossa"], "Lo trovi in un muro, o in una calza."),
    ("Ha i denti ma non morde mai. Che cos'è?", ["pettine", "sega", "forchetta", "rastrello", "cerniera", "chiave"], "Lo usi per i capelli."),
    ("Ha un occhio solo, ma non vede niente. Che cos'è?", ["ago", "aghi"], "Serve per cucire."),
    ("Se dici il suo nome, lo rompi. Che cos'è?", ["silenzio"], "C'è quando nessuno parla."),
    ("Ha tanti tasti ma non apre nessuna porta. Che cos'è?", ["pianoforte", "piano", "tastiera", "computer", "fisarmonica"], "Si suona."),
    ("Ha il collo ma non ha la testa. Che cos'è?", ["bottiglia", "bottiglie", "maglia", "maglione", "camicia", "fiasco"], "Ci versi l'acqua o il vino."),
    ("Corre sempre ma non ha gambe, ha un letto ma non dorme mai. Che cos'è?", ["fiume", "fiumi", "torrente"], "Va verso il mare."),
    ("Più si asciuga, più si bagna. Che cos'è?", ["asciugamano", "asciugamani", "accappatoio", "telo"], "Lo usi dopo la doccia."),
    ("Ha una testa e una croce, ma non ha un corpo. Che cos'è?", ["moneta", "monete", "soldo", "euro", "monetina"], "La lanci per decidere."),
    ("Sale e scende, ma resta sempre ferma. Che cos'è?", ["scala", "scale", "scalinata"], "Ha tanti gradini."),
    ("Ti segue tutto il giorno, ma col buio sparisce. Che cos'è?", ["ombra", "ombre"], "La fa il sole."),
    ("Ha le foglie ma non è una pianta. Che cos'è?", ["libro", "libri", "quaderno", "giornale"], "Si legge."),
    ("Più è grande, meno si vede. Che cos'è?", ["buio", "oscurita", "nebbia", "notte"], "C'è quando spegni la luce."),
    ("Si apre quando piove e si chiude quando smette. Che cos'è?", ["ombrello", "ombrelli", "ombrellino"], "Lo porti in mano sotto la pioggia."),
    ("Ha le lancette ma non può applaudire. Che cos'è?", ["orologio", "orologi", "sveglia"], "Ti dice l'ora."),
    ("Gira tutto il mondo, ma resta sempre nel suo angolo. Che cos'è?", ["francobollo", "francobolli"], "Lo attacchi su una lettera."),
    ("Ha i raggi, ma non è il sole. Che cos'è?", ["ruota", "ruote", "bicicletta", "ombrello"], "Gira."),
    ("È tuo, ma gli altri lo usano più di te. Che cos'è?", ["nome", "cognome"], "Te l'hanno dato quando sei nato."),
    ("Ha il cappello ma non ha la testa. Che cos'è?", ["fungo", "funghi", "chiodo"], "Cresce nel bosco."),
    ("Ha le gambe ma non cammina. Che cos'è?", ["tavolo", "tavola", "sedia", "sedie", "tavolino", "sgabello", "letto"], "Ci mangi sopra."),
    ("Ha la barba ma non è un uomo, ha i denti ma non è un cane. Che cos'è?", ["aglio"], "Si mette nel sugo, e non piace ai vampiri."),
    ("Riempie una stanza ma non occupa spazio. Che cos'è?", ["luce", "aria", "buio", "silenzio"], "La accendi con un interruttore."),
    ("Lo puoi aprire, ma nessuno riesce a richiuderlo. Che cos'è?", ["uovo", "uova"], "Lo fa la gallina."),
    ("Ha le ali ma non è un uccello, ha la coda ma non è un cane. Che cos'è?", ["aereo", "aeroplano", "aquilone", "aerei"], "Vola, e ci si sale sopra."),
    ("Ha un letto, una bocca e un ramo, ma non è una persona né un albero. Che cos'è?", ["fiume", "fiumi"], "Ha anche una foce."),
]
RIDDLES_EN = [
    ("The more you take, the more you leave behind. What am I?", ["footsteps", "footstep", "steps", "footprints"], "You make them when you walk."),
    ("What has keys but can't open a single lock?", ["piano", "keyboard", "computer", "typewriter"], "You can play it."),
    ("What has hands but can't clap?", ["clock", "watch", "clocks"], "It tells you the time."),
    ("What gets wetter the more it dries?", ["towel", "towels"], "You use it after a shower."),
    ("What has a neck but no head?", ["bottle", "bottles", "shirt", "sweater", "jumper"], "You pour water from it."),
    ("What can you catch but never throw?", ["cold", "a cold", "flu", "breath"], "You might sneeze."),
    ("What has one eye but can't see?", ["needle", "needles", "storm", "hurricane"], "You sew with it."),
    ("What goes up when the rain comes down?", ["umbrella", "umbrellas"], "You hold it over your head."),
    ("What has a head and a tail but no body?", ["coin", "coins", "penny"], "You can flip it."),
    ("I'm tall when I'm young and short when I'm old. What am I?", ["candle", "candles", "pencil"], "It has a flame."),
    ("What runs but never walks, and has a bed but never sleeps?", ["river", "rivers", "stream"], "It flows to the sea."),
    ("What breaks as soon as you say its name?", ["silence"], "It's there when nobody speaks."),
    ("What has lots of teeth but can't bite?", ["comb", "saw", "zip", "zipper", "fork", "key"], "You use it on your hair."),
    ("What belongs to you, but other people use it more than you do?", ["name", "your name"], "You got it when you were born."),
    ("What can fill a room but takes up no space?", ["light", "air", "darkness", "sound"], "You switch it on."),
    ("What has legs but never walks?", ["table", "chair", "tables", "chairs", "bed", "stool"], "You eat at it."),
    ("What travels around the world but stays in one corner?", ["stamp", "stamps", "postage stamp"], "You stick it on a letter."),
    ("What has to be broken before you can use it?", ["egg", "eggs"], "A hen lays it."),
    ("The more of it there is, the less you see. What is it?", ["darkness", "dark", "fog", "night"], "It comes when you turn off the light."),
    ("What has many leaves but isn't a tree?", ["book", "books", "notebook"], "You read it."),
]

_HINT = re.compile(r"^(?:(?:dammi |mi dai |voglio |posso avere )?(?:un )?(?:indizio|aiutino|aiuto|suggerimento)|aiutami|"
                   r"(?:give me |can i have |i need )?(?:a )?(?:hint|clue|little help)|help me|help)$")
_GIVEUP = re.compile(r"^(?:mi arrendo|mi arrendo dimmelo|non lo so|non so|boh|dimmelo|dimmelo tu|dimmi la (?:soluzione|risposta)|la soluzione|qual e la (?:soluzione|risposta)|"
                     r"cos era|che cos e|ci rinuncio|rinuncio|non ci arrivo|non ci arrivo proprio|passo|"
                     r"i give up|give up|i don t know|dunno|no idea|tell me|just tell me|what is it|what s the answer|tell me the answer|i pass|pass)$")


def _says(answer: str, keys: list[str]) -> bool:
    """La risposta contiene una delle parole giuste (parola intera; plurale e singolare sono già nelle varianti)."""
    words = set(normalize(answer).split())
    t = " " + normalize(answer) + " "
    return any((" " + normalize(k) + " ") in t if " " in k else normalize(k) in words for k in keys)


class Riddles(Mode):
    """SAPERE-11: un indovinello alla volta; «indizio», «mi arrendo», «ripeti»; poi «Ne vuoi un altro?»."""
    name = "indovinelli"
    answer = True
    wait = 15.0
    ttl = 180.0

    def __init__(self, rng: random.Random | None = None):
        super().__init__()
        self.rng = rng or random.Random()
        self.bank = list(RIDDLES_EN if i18n.is_en() else RIDDLES_IT)
        self.used: set[int] = set()
        self.cur: int | None = None
        self.state = "answer"                                                   # "answer": aspetta la risposta; "again": «Ne vuoi un altro?»
        self.tries = self.hinted = 0
        self.score = self.asked = 0

    def claims(self, text: str) -> bool:
        if self.state == "again":                                               # tra un indovinello e l'altro: solo sì, no, «ripeti»
            return _yes(text) or _no(text) or _repeat(text)
        return True

    def _next(self) -> list[str]:
        free = [i for i in range(len(self.bank)) if i not in self.used] or list(range(len(self.bank)))
        if len(free) == len(self.bank):
            self.used.clear()
        self.cur = self.rng.choice(free)
        self.used.add(self.cur)
        self.state, self.tries, self.hinted = "answer", 0, 0
        self.asked += 1
        return [self.bank[self.cur][0]]

    async def open(self, ctx: Ctx) -> list[str]:
        return self.said([i18n.pick("Ecco un indovinello.", "Here's a riddle.")] + self._next())

    def _again(self) -> str:
        return i18n.pick("Ne vuoi un altro?", "Want another one?")

    async def turn(self, text: str, ctx: Ctx) -> list[str]:
        t = _t(text)
        q, keys, hint = self.bank[self.cur] if self.cur is not None else ("", [], "")
        if self.state == "again":
            if _repeat(text):
                return self.said(list(self.last))
            if _no(text):
                self.done = True
                return self.said(self.bye())
            return self.said(self._next())
        if _repeat(text):
            return self.said([q])
        if _says(text, keys) and not _GIVEUP.match(t):
            self.score += 1
            self.state = "again"
            return self.said([self.rng.choice(i18n.pick(["Giusto!", "Esatto!", "Bravo, è proprio così!"], ["Correct!", "That's it!", "Well done, that's right!"])),
                              i18n.pick(f"Era: {keys[0]}.", f"It was: {keys[0]}."), self._again()])
        if _GIVEUP.match(t):
            self.state = "again"
            return self.said([i18n.pick("Te lo dico io.", "I'll tell you."), i18n.pick(f"La risposta era: {keys[0]}.", f"The answer was: {keys[0]}."), self._again()])
        if _HINT.match(t) or (self.tries >= 1 and not self.hinted and _yes(text)):     # («Vuoi un indizio?» «sì»)
            self.hinted += 1
            return self.said([i18n.pick("Un indizio: ", "A hint: ") + hint])
        self.tries += 1
        if self.tries == 1:
            return self.said([i18n.pick("No, non è quello. Vuoi un indizio?", "No, that's not it. Do you want a hint?")])
        if not self.hinted:
            self.hinted += 1
            return self.said([i18n.pick("Ancora no. Ti do un indizio: ", "Still not it. Here's a hint: ") + hint])
        self.state = "again"                                                    # tre risposte sbagliate (con l'indizio): la soluzione
        return self.said([i18n.pick("Niente da fare!", "No luck!"), i18n.pick(f"La risposta era: {keys[0]}.", f"The answer was: {keys[0]}."), self._again()])

    def bye(self) -> list[str]:
        if self.asked and self.score:
            return [i18n.pick(f"Va bene! Ne hai indovinati {self.score} su {self.asked}.", f"Okay! You got {self.score} out of {self.asked}.")]
        return [i18n.pick("Va bene, basta indovinelli.", "Okay, no more riddles.")]

    def reminder(self) -> str:
        if self.state == "again":
            return i18n.pick("Stavamo facendo gli indovinelli: ne vuoi un altro?", "We were doing riddles: want another one?")
        return i18n.pick("Stiamo ancora facendo l'indovinello: dimmi la risposta, oppure «basta» per smettere.",
                         "We're still on the riddle: tell me your answer, or say \"stop\" to quit.")

    def note(self) -> str:
        return i18n.pick("(Abbiamo fatto qualche indovinello.)", "(We did some riddles.)")


# ============================================================================== SAPERE-11 — quiz
# (domanda, [tre risposte], indice di quella giusta): fatti stabili e sicuri, scritti apposta
QUIZ_IT = [
    ("Qual è il fiume più lungo d'Italia?", ["il Po", "il Tevere", "l'Adige"], 0),
    ("Qual è il pianeta più vicino al Sole?", ["Mercurio", "Venere", "Marte"], 0),
    ("Che colore viene mescolando il giallo e il blu?", ["il verde", "il viola", "l'arancione"], 0),
    ("Quante zampe ha un ragno?", ["sei", "otto", "dieci"], 1),
    ("Qual è la capitale della Spagna?", ["Barcellona", "Madrid", "Siviglia"], 1),
    ("Chi ha scritto la Divina Commedia?", ["Petrarca", "Boccaccio", "Dante"], 2),
    ("Qual è la montagna più alta delle Alpi?", ["il Monte Bianco", "il Cervino", "il Monte Rosa"], 0),
    ("In che anno è caduto il muro di Berlino?", ["nel 1989", "nel 1991", "nel 1979"], 0),
    ("Qual è l'oceano più grande?", ["l'Atlantico", "l'Indiano", "il Pacifico"], 2),
    ("Quanti giorni ha un anno bisestile?", ["365", "366", "364"], 1),
    ("Qual è il mammifero più grande del mondo?", ["l'elefante", "la balenottera azzurra", "la giraffa"], 1),
    ("In quale città si trova la torre pendente?", ["Pisa", "Firenze", "Siena"], 0),
    ("Quante corde ha una chitarra classica?", ["quattro", "sei", "otto"], 1),
    ("Che lingua si parla di più in Brasile?", ["lo spagnolo", "il portoghese", "l'inglese"], 1),
    ("Chi ha dipinto la Gioconda?", ["Michelangelo", "Raffaello", "Leonardo da Vinci"], 2),
    ("Qual è la regione italiana più grande?", ["la Sicilia", "il Piemonte", "la Sardegna"], 0),
    ("A quanti gradi bolle l'acqua al livello del mare?", ["90", "100", "120"], 1),
    ("Di quale gas abbiamo bisogno per respirare?", ["l'ossigeno", "l'azoto", "l'elio"], 0),
    ("Qual è il lago più grande d'Italia?", ["il lago di Como", "il lago Maggiore", "il lago di Garda"], 2),
    ("Quanti minuti ci sono in un'ora e mezza?", ["60", "90", "120"], 1),
    ("Quale strumento ha 88 tasti?", ["la fisarmonica", "il pianoforte", "l'organetto"], 1),
    ("Chi ha composto Le quattro stagioni?", ["Vivaldi", "Verdi", "Puccini"], 0),
    ("In quale continente si trova l'Egitto?", ["in Asia", "in Africa", "in Europa"], 1),
    ("Quante sono le regioni italiane?", ["18", "20", "22"], 1),
    ("Qual è il vulcano attivo più alto d'Europa?", ["il Vesuvio", "l'Etna", "lo Stromboli"], 1),
    ("Quale pianeta chiamano il pianeta rosso?", ["Giove", "Marte", "Saturno"], 1),
    ("Qual è la capitale del Giappone?", ["Pechino", "Seul", "Tokyo"], 2),
    ("Chi ha scritto I promessi sposi?", ["Alessandro Manzoni", "Giovanni Verga", "Ugo Foscolo"], 0),
    ("Che animale è Moby Dick?", ["uno squalo", "una balena", "un polpo"], 1),
    ("Quante facce ha un cubo?", ["quattro", "sei", "otto"], 1),
]
QUIZ_EN = [
    ("Which planet is closest to the Sun?", ["Mercury", "Venus", "Mars"], 0),
    ("What colour do you get by mixing yellow and blue?", ["green", "purple", "orange"], 0),
    ("How many legs does a spider have?", ["six", "eight", "ten"], 1),
    ("What is the capital of Spain?", ["Barcelona", "Madrid", "Seville"], 1),
    ("Who painted the Mona Lisa?", ["Michelangelo", "Raphael", "Leonardo da Vinci"], 2),
    ("Which is the largest ocean?", ["the Atlantic", "the Indian Ocean", "the Pacific"], 2),
    ("How many days are there in a leap year?", ["365", "366", "364"], 1),
    ("What is the largest mammal in the world?", ["the elephant", "the blue whale", "the giraffe"], 1),
    ("In which city is the Leaning Tower?", ["Pisa", "Florence", "Siena"], 0),
    ("How many strings does a classical guitar have?", ["four", "six", "eight"], 1),
    ("Which language do most people speak in Brazil?", ["Spanish", "Portuguese", "English"], 1),
    ("At how many degrees Celsius does water boil at sea level?", ["90", "100", "120"], 1),
    ("Which gas do we need to breathe?", ["oxygen", "nitrogen", "helium"], 0),
    ("Which instrument usually has 88 keys?", ["the accordion", "the piano", "the harmonica"], 1),
    ("Who composed The Four Seasons?", ["Vivaldi", "Mozart", "Beethoven"], 0),
    ("On which continent is Egypt?", ["Asia", "Africa", "Europe"], 1),
    ("Which planet is called the Red Planet?", ["Jupiter", "Mars", "Saturn"], 1),
    ("What is the capital of Japan?", ["Beijing", "Seoul", "Tokyo"], 2),
    ("How many minutes are there in an hour and a half?", ["60", "90", "120"], 1),
    ("What is the highest mountain in the world?", ["K2", "Everest", "Kilimanjaro"], 1),
    ("In which year did the Berlin Wall fall?", ["1989", "1991", "1979"], 0),
    ("Who wrote Romeo and Juliet?", ["Charles Dickens", "William Shakespeare", "Jane Austen"], 1),
    ("How many faces does a cube have?", ["four", "six", "eight"], 1),
    ("What do bees make?", ["honey", "milk", "silk"], 0),
    ("Which is the largest planet in the solar system?", ["Saturn", "Jupiter", "Neptune"], 1),
]
_ORDINALS = [r"(?:la |il |the )?(?:prima|primo|uno|1|a|first|one|number one|the first one|letter a)", r"(?:la |il |the )?(?:seconda|secondo|due|2|b|bi|second|two|number two|the second one|letter b)",
             r"(?:la |il |the )?(?:terza|terzo|tre|3|c|ci|third|three|number three|the third one|letter c)"]
_STOP = {"il", "lo", "la", "l", "i", "gli", "le", "un", "una", "uno", "di", "del", "della", "in", "nel", "e", "the", "a", "an", "of", "ocean", "lago", "monte", "letter"}


def _option_keys(opt: str) -> list[set[str]]:
    """Le parole che identificano una risposta («il lago di Garda» -> garda), anche dette a parole («366» -> trecentosessantasei)."""
    from . import speech, speech_en
    forms = {normalize(opt)}
    if re.search(r"\d", opt):
        forms.add(normalize((speech_en if i18n.is_en() else speech).speechify(opt)))
    return [set(w for w in f.split() if w not in _STOP) or set(f.split()) for f in forms]


def quiz_choice(answer: str, options: list[str]) -> int | None:
    """Quale delle tre risposte ha detto: «la seconda», «b», o le parole della risposta. None se non si capisce o se ne dice due."""
    t = _t(answer)
    t = re.sub(r"^(?:e |dico |direi |risposta |rispondo |la risposta e |penso |credo |forse |i think |i say |my answer is |answer )+", "", t).strip()
    for i, rx in enumerate(_ORDINALS):
        if re.fullmatch(rx + r"(?: risposta| one| option)?", t):
            return i
    words = set(t.split())
    hits = [i for i, opt in enumerate(options) if any(k and k <= words for k in _option_keys(opt))]
    return hits[0] if len(hits) == 1 else None


class Quiz(Mode):
    """SAPERE-11: cinque domande con tre risposte dette a voce; «la seconda», «b» o le parole della risposta; punteggio alla fine."""
    name = "quiz"
    answer = True
    wait = 15.0
    ROUND = 5

    def __init__(self, rng: random.Random | None = None):
        super().__init__()
        self.rng = rng or random.Random()
        self.bank = list(QUIZ_EN if i18n.is_en() else QUIZ_IT)
        self.order = self.rng.sample(range(len(self.bank)), len(self.bank))     # l'ordine delle domande si decide all'inizio (mai la stessa due volte)
        self.k = 0
        self.cur: int | None = None
        self.n = self.score = 0
        self.state = "answer"
        self.unclear = 0

    def claims(self, text: str) -> bool:
        if self.state == "again":
            return _yes(text) or _no(text) or _repeat(text)
        return True

    def _ask(self) -> list[str]:
        if self.k >= len(self.order):
            self.order, self.k = self.rng.sample(range(len(self.bank)), len(self.bank)), 0
        self.cur = self.order[self.k]
        self.k += 1
        self.n += 1
        self.unclear = 0
        q, opts, _ok = self.bank[self.cur]
        return [i18n.pick(f"Domanda {self.n}: ", f"Question {self.n}: ") + q, _list_or(opts) + "?"]

    async def open(self, ctx: Ctx) -> list[str]:
        self.n = self.score = 0
        self.state = "answer"
        return self.said([i18n.pick(f"Facciamo un quiz di {self.ROUND} domande: ti do tre risposte, scegli quella giusta.",
                                    f"Let's do a {self.ROUND}-question quiz: I'll give you three answers, pick the right one.")] + self._ask())

    async def turn(self, text: str, ctx: Ctx) -> list[str]:
        if self.state == "again":
            if _repeat(text):
                return self.said(list(self.last))
            if _no(text):
                self.done = True
                return self.said(self.bye())
            return await self.open(ctx)
        q, opts, ok = self.bank[self.cur]
        if _repeat(text):
            return self.said([q, _list_or(opts) + "?"])
        if _GIVEUP.match(_t(text)):
            pick = -1
        else:
            pick = quiz_choice(text, opts)
            if pick is None:
                self.unclear += 1
                if self.unclear <= 2:
                    return self.said([i18n.pick("Non ho capito quale. ", "I didn't get which one. ") + _list_or(opts) + "?"])
                pick = -1
        if pick == ok:
            self.score += 1
            lines = [self.rng.choice(i18n.pick(["Giusto!", "Esatto!", "Brava risposta!"], ["Correct!", "Right!", "Spot on!"]))]
        else:
            lines = [i18n.pick(f"No, era {opts[ok]}.", f"No, it was {opts[ok]}.") if pick != -1 else i18n.pick(f"Era {opts[ok]}.", f"It was {opts[ok]}.")]
        if self.n >= self.ROUND:
            self.state = "again"
            return self.said(lines + [i18n.pick(f"Fine del quiz: hai fatto {self.score} su {self.ROUND}.", f"That's the end of the quiz: you got {self.score} out of {self.ROUND}."),
                                      i18n.pick("Facciamo un'altra partita?", "Shall we play another round?")])
        return self.said(lines + self._ask())

    def bye(self) -> list[str]:
        return [i18n.pick("Va bene, chiudiamo il quiz.", "Okay, let's end the quiz.")]

    def reminder(self) -> str:
        if self.state == "again":
            return i18n.pick("Stavamo facendo il quiz: facciamo un'altra partita?", "We were doing the quiz: another round?")
        return i18n.pick("Siamo ancora nel quiz: dimmi la tua risposta, oppure «basta» per smettere.", "We're still in the quiz: tell me your answer, or say \"stop\" to quit.")

    def note(self) -> str:
        return i18n.pick("(Abbiamo fatto un quiz.)", "(We did a quiz.)")


def _list_or(items: list[str]) -> str:
    items = [x for x in items if x]
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + i18n.pick(" o ", " or ") + items[-1]


# ============================================================================== SAPERE-11 — venti domande
THINGS_IT = [("il gatto", ["gatto", "gatta", "micio"], "È un animale."), ("il cane", ["cane"], "È un animale."), ("l'elefante", ["elefante"], "È un animale."),
             ("la giraffa", ["giraffa"], "È un animale."), ("il pinguino", ["pinguino"], "È un animale."), ("il delfino", ["delfino"], "È un animale."),
             ("la farfalla", ["farfalla"], "È un animale."), ("il cavallo", ["cavallo"], "È un animale."), ("l'ape", ["ape"], "È un animale."), ("il leone", ["leone"], "È un animale."),
             ("la bicicletta", ["bicicletta", "bici"], "È un oggetto."), ("l'ombrello", ["ombrello"], "È un oggetto."), ("il frigorifero", ["frigorifero", "frigo"], "È un oggetto."),
             ("la chitarra", ["chitarra"], "È un oggetto."), ("il telefono", ["telefono", "cellulare", "telefonino", "smartphone"], "È un oggetto."),
             ("la lavatrice", ["lavatrice"], "È un oggetto."), ("il pianoforte", ["pianoforte"], "È un oggetto."), ("la sedia", ["sedia"], "È un oggetto."),
             ("lo spazzolino", ["spazzolino"], "È un oggetto."), ("la candela", ["candela"], "È un oggetto."), ("l'orologio", ["orologio"], "È un oggetto."),
             ("il libro", ["libro"], "È un oggetto."), ("lo specchio", ["specchio"], "È un oggetto."), ("le forbici", ["forbici", "forbice"], "È un oggetto."),
             ("il cuscino", ["cuscino"], "È un oggetto."), ("la lampadina", ["lampadina"], "È un oggetto."), ("la pizza", ["pizza"], "Si mangia."),
             ("la mela", ["mela"], "Si mangia."), ("il gelato", ["gelato"], "Si mangia."), ("la banana", ["banana"], "Si mangia."), ("il formaggio", ["formaggio"], "Si mangia."),
             ("il mare", ["mare"], "È una cosa della natura."), ("la luna", ["luna"], "È una cosa della natura."), ("il sole", ["sole"], "È una cosa della natura."),
             ("l'arcobaleno", ["arcobaleno"], "È una cosa della natura."), ("il vulcano", ["vulcano"], "È una cosa della natura."),
             ("l'aereo", ["aereo", "aeroplano"], "È un mezzo di trasporto."), ("il treno", ["treno"], "È un mezzo di trasporto."), ("la nave", ["nave"], "È un mezzo di trasporto."),
             ("il pallone", ["pallone", "palla"], "È un oggetto per giocare.")]
THINGS_EN = [("a cat", ["cat", "kitten"], "It's an animal."), ("a dog", ["dog", "puppy"], "It's an animal."), ("an elephant", ["elephant"], "It's an animal."),
             ("a giraffe", ["giraffe"], "It's an animal."), ("a penguin", ["penguin"], "It's an animal."), ("a dolphin", ["dolphin"], "It's an animal."),
             ("a butterfly", ["butterfly"], "It's an animal."), ("a horse", ["horse"], "It's an animal."), ("a bee", ["bee"], "It's an animal."),
             ("a bicycle", ["bicycle", "bike"], "It's an object."), ("an umbrella", ["umbrella"], "It's an object."), ("a fridge", ["fridge", "refrigerator"], "It's an object."),
             ("a guitar", ["guitar"], "It's an object."), ("a phone", ["phone", "telephone", "smartphone", "mobile"], "It's an object."), ("a chair", ["chair"], "It's an object."),
             ("a toothbrush", ["toothbrush"], "It's an object."), ("a candle", ["candle"], "It's an object."), ("a clock", ["clock", "watch"], "It's an object."),
             ("a book", ["book"], "It's an object."), ("a mirror", ["mirror"], "It's an object."), ("scissors", ["scissors"], "It's an object."),
             ("a pillow", ["pillow", "cushion"], "It's an object."), ("a pizza", ["pizza"], "You can eat it."), ("an apple", ["apple"], "You can eat it."),
             ("ice cream", ["ice cream", "icecream"], "You can eat it."), ("a banana", ["banana"], "You can eat it."), ("the sea", ["sea", "ocean"], "It's part of nature."),
             ("the moon", ["moon"], "It's part of nature."), ("the sun", ["sun"], "It's part of nature."), ("a rainbow", ["rainbow"], "It's part of nature."),
             ("a plane", ["plane", "airplane", "aeroplane"], "It's a way to travel."), ("a train", ["train"], "It's a way to travel."), ("a ball", ["ball", "football"], "It's something to play with.")]


class TwentyQuestions(Mode):
    """SAPERE-11: Aria pensa a una cosa (da un elenco), tu fai domande da sì o no; risponde il chatbot, che conosce la cosa, con UNA parola."""
    name = "venti domande"
    answer = True
    wait = 20.0
    MAX = 20

    def __init__(self, rng: random.Random | None = None):
        super().__init__()
        self.rng = rng or random.Random()
        bank = THINGS_EN if i18n.is_en() else THINGS_IT
        self.thing, self.keys, self.hint = bank[self.rng.randrange(len(bank))]
        self.n = 0
        self.state = "answer"

    def claims(self, text: str) -> bool:
        if self.state == "again":
            return _yes(text) or _no(text)
        return True

    async def open(self, ctx: Ctx) -> list[str]:
        return self.said([i18n.pick("Ho pensato a una cosa. Hai venti domande per indovinarla: io rispondo solo sì o no.",
                                    "I'm thinking of something. You have twenty questions to guess it: I'll only answer yes or no.")])

    async def turn(self, text: str, ctx: Ctx) -> list[str]:
        if self.state == "again":
            if _no(text):
                self.done = True
                return self.said(self.bye())
            fresh = TwentyQuestions(self.rng)
            self.thing, self.keys, self.hint, self.n, self.state = fresh.thing, fresh.keys, fresh.hint, 0, "answer"
            return await self.open(ctx)
        t = _t(text)
        if _GIVEUP.match(t):
            self.state = "again"
            return self.said([i18n.pick(f"Era {self.thing}!", f"It was {self.thing}!"), i18n.pick("Facciamo un'altra partita?", "Another round?")])
        if _HINT.match(t):
            return self.said([self.hint])
        if _repeat(text):
            return self.said(list(self.last) or [i18n.pick(f"Hai fatto {self.n} domande.", f"You've asked {self.n} questions.")])
        if _says(text, self.keys):
            self.state = "again"
            return self.said([i18n.pick(f"Sì! Era proprio {self.thing}.", f"Yes! It was {self.thing}."),
                              i18n.pick(f"Ce l'hai fatta in {self.n + 1} domande.", f"You got it in {self.n + 1} questions."), i18n.pick("Facciamo un'altra partita?", "Another round?")])
        self.n += 1
        system = i18n.pick(f"Stai giocando a «venti domande». La cosa segreta è: {self.thing}. Il giocatore fa una domanda per indovinarla. "
                           "Rispondi con UNA sola di queste parole: Sì, No, Dipende, Non lo so. Niente altro, mai il nome della cosa.",
                           f"You are playing twenty questions. The secret thing is: {self.thing}. The player asks a question to guess it. "
                           "Answer with ONE of these words only: Yes, No, Sometimes, Don't know. Nothing else, never the name of the thing.")
        out = normalize(await ask(ctx, system, text.strip()[:200], max_tokens=6, temperature=0.0))
        if not out:
            self.done = True
            return self.said([i18n.pick(f"Scusa, adesso non riesco a pensare. Comunque era {self.thing}.", f"Sorry, I can't think right now. Anyway, it was {self.thing}.")])
        first = out.split()[0]
        word = (i18n.pick("Sì.", "Yes.") if first in ("si", "yes", "yeah") else i18n.pick("No.", "No.") if first in ("no", "nope") else
                i18n.pick("Dipende.", "Sometimes.") if first in ("dipende", "sometimes", "depends", "a", "in", "piu", "partly") else i18n.pick("Non saprei.", "I'm not sure."))
        if self.n >= self.MAX:
            self.state = "again"
            return self.said([word, i18n.pick(f"Erano le venti domande: era {self.thing}!", f"That was question twenty: it was {self.thing}!"), i18n.pick("Facciamo un'altra partita?", "Another round?")])
        more = [i18n.pick(f"Hai fatto {self.n} domande.", f"That's {self.n} questions.")] if self.n in (10, 15) else []
        return self.said([word] + more)

    def bye(self) -> list[str]:
        return [i18n.pick("Va bene, chiudiamo le venti domande.", "Okay, that's the end of twenty questions.")]

    def reminder(self) -> str:
        return i18n.pick(f"Stiamo ancora giocando a venti domande: ne hai fatte {self.n}. Continua, oppure dimmi «basta».",
                         f"We're still playing twenty questions: you've asked {self.n}. Go on, or say \"stop\".")

    def note(self) -> str:
        return i18n.pick("(Abbiamo giocato a venti domande.)", "(We played twenty questions.)")


# ============================================================================== SAPERE-11 — catena di parole
_V = "aeiou"


def _fold(w: str) -> str:
    return normalize(w).replace(" ", "")


def last_syllable(word: str) -> str:
    """L'ultima sillaba di una parola italiana (scritta): «casa» -> sa, «gatto» -> to, «capra» -> pra, «pasta» -> sta, «bagno» -> gno, «famiglia» -> glia,
    «occhio» -> chio, «acqua» -> qua, «idea» -> a (due vocali forti si separano). Le parole straniere finite in consonante: «computer» -> ter."""
    w = _fold(word)
    if not w:
        return ""
    i = len(w)
    while i > 0 and w[i - 1] not in _V:                                        # consonanti finali («bar», «computer»)
        i -= 1
    end_v = i
    while i > 0 and w[i - 1] in _V:
        i -= 1
    vowels = w[i:end_v]
    if len(vowels) >= 2 and vowels[-1] in "aeo" and vowels[-2] in "aeo":      # iato: «idea» -> i-de-a
        return w[end_v - 1:]
    j = i
    while j > 0 and w[j - 1] not in _V:
        j -= 1
    cons = w[j:i]
    if vowels.startswith("u") and cons.endswith("q"):
        cons_on = "q"
    elif not cons:
        cons_on = ""
    elif len(cons) == 1:
        cons_on = cons
    elif cons.endswith(("ch", "gh")):
        cons_on = cons[-2:] if not (len(cons) >= 3 and cons[-3] == "s") else cons[-3:]
    elif cons.endswith(("gn", "gl")) or (len(cons) >= 2 and cons[-1] in "lr" and cons[-2] in "bcdfgptv"):
        cons_on = cons[-2:] if not (len(cons) >= 3 and cons[-3] == "s") else cons[-3:]
    elif cons[-2] == cons[-1]:
        cons_on = cons[-1]
    elif cons[-2] == "s":
        cons_on = cons[-2:]
    else:
        cons_on = cons[-1]
    return cons_on + w[i:]


WORDS_IT = ("casa sale leone neve vela lago gola lana nave vento torta tavolo lupo poltrona nastro trono notte tetto topo pozzo zoccolo lombrico conchiglia gelato "
            "tomba balena nano noce cena naso sole letto toro rosa sasso sogno gnomo mostro tromba bambola latte tegame mela lavagna gnocco cono nodo dono "
            "nonna nanna nastro strada dama mare rete tela lampone nebbia biscotto torre regalo lodo dottore remo moto torta tappeto tondo dolce cesto stoffa "
            "fata talpa panino nido dote telefono nocciola lattuga gatto tomaia mappa pane neve venerdi dito torrone nero roccia ciabatta tacco cocco colla "
            "lampada dado domino nota tamburo rospo posta tazza zaino nonno nuvola lavatrice cestino nome melone nemo moneta tasca scala lago gomma mano "
            "noto tovaglia gladiolo lotto topolino nocepesca scarpa pasta stalla lacca castagna gnu nuoto torcia ciliegia gialla lama mattone necessita "
            "tazzina naso sopra pratica casale lettera rami miele lepre premio miniera ramo motore regina navata tasto stomaco cometa tartaruga gabbia bianco "
            "copertina nave veleno nocciolo lodola laccio cioccolata tatuaggio gioco coda dalia lince cerchio chiodo dote tela lavagna gnomone "
            "nebulosa sacco cognome mestolo lontra trapano nobile lepre pregio giostra trave verdura rana nastro strumento torace cera rapa pagina naso").split()
WORDS_EN = ("apple egg goat tiger rabbit tree eagle elephant tomato orange engine envelope eye yacht table lemon nest train night tent turtle "
            "kite echo owl lamp pear river rose snake ear radio ocean north hat tower rain nut tea ant tunnel lion nose earth house sun "
            "door rope road dog garden net trumpet tulip piano octopus seal letter rock kettle error rainbow window wolf fish horse elbow "
            "water ring glove bread desk key yogurt toast tray yard drum moon nail lake egg giraffe ice island duck kangaroo onion nurse "
            "umbrella apron nap pencil leaf frog garlic candle eel lantern needle mirror rug guitar rocket teapot tooth hand dragon "
            "zebra arrow wheel lizard dinosaur raft tub bus sock kiwi iron nose bottle belt tap pan spoon nest bell lock cake").split()


class WordChain(Mode):
    """SAPERE-11: la catena di parole. In italiano ogni parola comincia con l'ultima sillaba di quella prima (casa -> sale -> leone); in inglese con
    l'ultima lettera. Mai la stessa parola due volte. Le parole di Aria vengono da un elenco suo (il chatbot solo se l'elenco non ne ha)."""
    name = "catena"
    answer = True
    wait = 15.0

    def __init__(self, rng: random.Random | None = None):
        super().__init__()
        self.rng = rng or random.Random()
        self.en = i18n.is_en()
        self.words = list(dict.fromkeys(WORDS_EN if self.en else WORDS_IT))
        self.used: set[str] = set()
        self.cur = ""
        self.n = 0
        self.state = "answer"

    def _need(self, word: str) -> str:
        w = _fold(word)
        return w[-1:] if self.en else last_syllable(w)

    def claims(self, text: str) -> bool:
        if self.state == "again":
            return _yes(text) or _no(text)
        return True

    async def open(self, ctx: Ctx) -> list[str]:
        self.used.clear()
        self.n = 0
        self.state = "answer"
        start = [w for w in self.words if len(w) >= 4]
        self.cur = self.rng.choice(start)
        self.used.add(self.cur)
        rule = i18n.pick("ogni parola comincia con l'ultima sillaba di quella prima, e non si ripete.", "each word starts with the last letter of the one before, no repeats.")
        return self.said([i18n.pick("Catena di parole: ", "Word chain: ") + rule, i18n.pick(f"Comincio io: {self.cur}.", f"I'll start: {self.cur}."),
                          i18n.pick(f"Tocca a te, con «{self._need(self.cur)}».", f"Your turn, with \"{self._need(self.cur)}\".")])

    def _user_word(self, text: str) -> str:
        words = [w for w in _t(text).split() if w not in {"allora", "dunque", "ehm", "dico", "direi", "la", "il", "lo", "le", "gli", "i", "un", "una", "uno", "parola", "e",
                                                         "the", "a", "an", "word", "is", "my", "i", "say", "um", "uh", "so", "ok", "okay"}]
        return words[0] if words else ""

    async def _mine(self, need: str, ctx: Ctx) -> str | None:
        cands = [w for w in self.words if _fold(w).startswith(need) and _fold(w) not in self.used and self._need(w)]
        if not cands and ctx.gen is not None:
            out = await ask(ctx, i18n.pick("Scrivi soltanto parole, separate da virgole.", "Write only words, separated by commas."),
                            i18n.pick(f"Scrivi 12 nomi comuni italiani che cominciano con «{need}».", f"Write 12 common English nouns starting with \"{need}\"."), max_tokens=80, temperature=0.7)
            cands = [w for w in (_fold(x) for x in re.split(r"[,\n;]+", out)) if w.isalpha() and len(w) >= 3 and w.startswith(need) and w not in self.used]
        return self.rng.choice(cands) if cands else None

    async def turn(self, text: str, ctx: Ctx) -> list[str]:
        if self.state == "again":
            if _no(text):
                self.done = True
                return self.said(self.bye())
            return await self.open(ctx)
        if _repeat(text):
            return self.said([i18n.pick(f"La parola era {self.cur}: tocca a te, con «{self._need(self.cur)}».", f"The word was {self.cur}: your turn, with \"{self._need(self.cur)}\".")])
        if _GIVEUP.match(_t(text)):
            self.state = "again"
            return self.said([i18n.pick(f"Ho vinto io! Abbiamo fatto {self.n} parole.", f"I win! We made {self.n} words."), i18n.pick("Un'altra partita?", "Another round?")])
        need = self._need(self.cur)
        w = _fold(self._user_word(text))
        if not w or not w.startswith(need):
            self.state = "again"
            return self.said([i18n.pick(f"Eh no: doveva cominciare con «{need}». Ho vinto io!", f"Oh no: it had to start with \"{need}\". I win!"),
                              i18n.pick(f"Abbiamo fatto {self.n} parole. Un'altra partita?", f"We made {self.n} words. Another round?")])
        if w in self.used:
            self.state = "again"
            return self.said([i18n.pick(f"«{w}» l'abbiamo già detta: ho vinto io!", f"We already said \"{w}\": I win!"), i18n.pick("Un'altra partita?", "Another round?")])
        self.used.add(w)
        self.n += 1
        mine = await self._mine(self._need(w), ctx)
        if mine is None:
            self.state = "again"
            return self.said([i18n.pick(f"Uffa, con «{self._need(w)}» non mi viene niente: hai vinto tu!", f"Oh, I can't think of anything with \"{self._need(w)}\": you win!"),
                              i18n.pick("Un'altra partita?", "Another round?")])
        self.used.add(mine)
        self.cur = mine
        self.n += 1
        return self.said([f"{mine.capitalize()}.", i18n.pick(f"Tocca a te, con «{self._need(mine)}».", f"Your turn, with \"{self._need(mine)}\".")])

    def bye(self) -> list[str]:
        return [i18n.pick(f"Va bene! Abbiamo fatto una catena di {self.n} parole.", f"Okay! Our chain was {self.n} words long.")] if self.n else [i18n.pick("Va bene, basta così.", "Okay, that's enough.")]

    def reminder(self) -> str:
        return i18n.pick(f"Stiamo ancora facendo la catena di parole: tocca a te, con «{self._need(self.cur)}».", f"We're still playing word chain: your turn, with \"{self._need(self.cur)}\".")

    def note(self) -> str:
        return i18n.pick("(Abbiamo giocato alla catena di parole.)", "(We played word chain.)")


# ============================================================================== SAPERE-11 — «facciamo un gioco»: quale?
class GameChooser(Mode):
    name = "giochi"
    answer = True
    wait = 12.0

    def __init__(self, rng: random.Random | None = None):
        super().__init__()
        self.rng = rng or random.Random()
        self.handoff: Mode | None = None
        self.tries = 0

    async def open(self, ctx: Ctx) -> list[str]:
        return self.said([i18n.pick("Facciamo un gioco! Posso farti un indovinello, un quiz, giocare a venti domande o alla catena di parole. Cosa scegli?",
                                    "Let's play! I can tell you a riddle, do a quiz, play twenty questions or word chain. Which one?")])

    async def turn(self, text: str, ctx: Ctx) -> list[str]:
        t = _t(text)
        kind = ("indovinelli" if re.search(r"\bindovinell|\briddle", t) else "quiz" if re.search(r"\bquiz|\btrivia|cultura generale", t) else
                "venti" if re.search(r"\bvent[io]\b|\b20\b|\btwenty\b", t) else "catena" if re.search(r"\bcatena|\bparole\b|\bchain\b|\bwords?\b", t) else
                self.rng.choice(["indovinelli", "quiz", "venti", "catena"]) if re.search(r"\b(?:scegli tu|decidi tu|fai tu|quello che vuoi|a caso|uno qualsiasi|"
                                                                                          r"you choose|you pick|surprise me|any|whatever|dont mind|don t mind)\b", t) else None)
        if kind is None:
            self.tries += 1
            if self.tries >= 2:
                self.done = True
                return self.said([i18n.pick("Va bene, sarà per un'altra volta.", "Okay, maybe another time.")])
            return self.said([i18n.pick("Dimmi: indovinello, quiz, venti domande o catena di parole?", "Tell me: riddle, quiz, twenty questions or word chain?")])
        self.handoff = make_game(kind, self.rng)
        self.done = True
        return self.said(await self.handoff.open(ctx))

    def note(self) -> str:
        return i18n.pick("(Abbiamo scelto un gioco a voce.)", "(We picked a voice game.)")


# ============================================================================== SAPERE-09 — l'accordatore
class Tuner(Mode):
    """Suoni una nota, Aria dice che nota e' e se e' calante o crescente. Il suono lo analizza la conversazione PRIMA del riconoscimento vocale
    (musicale.detect_pitch): se c'e' una nota chiara risponde `heard`, altrimenti la frase passa di qui come testo (uscita, o un aiuto).
    Le registrazioni dell'accordatore non si salvano mai."""
    name = "accordatore"
    answer = True
    hears = True
    ttl = 180.0
    wait = 20.0

    def __init__(self):
        super().__init__()
        self.misses = 0

    async def open(self, ctx: Ctx) -> list[str]:
        return self.said([i18n.pick("Va bene: suona una corda alla volta e lasciala vibrare, ti dico che nota è e se è giusta. Quando hai finito dimmi «basta accordatore».",
                                    "Okay: play one string at a time and let it ring, I'll tell you the note and whether it's in tune. When you're done, say \"stop tuning\".")])

    def heard(self, f0: float) -> list[str]:
        from .musicale import say_tuning
        self.misses = 0
        return self.said([say_tuning(f0)])

    async def turn(self, text: str, ctx: Ctx) -> list[str]:
        self.misses += 1
        if self.misses >= 3:
            self.done = True
            return self.said([i18n.pick("Non sento una nota chiara: chiudo l'accordatore. Riapri quando vuoi.", "I can't hear a clear note: I'm closing the tuner. Open it again whenever you like.")])
        return self.said([i18n.pick("Non ho sentito una nota chiara: suona la corda e lasciala vibrare qualche secondo, senza parlare.",
                                    "I didn't hear a clear note: play the string and let it ring for a few seconds, without talking.")])

    def bye(self) -> list[str]:
        return [i18n.pick("Va bene, accordatore chiuso.", "Okay, tuner closed.")]

    def reminder(self) -> str:
        return i18n.pick("L'accordatore è ancora aperto: suona una corda, oppure dimmi «basta accordatore».", "The tuner is still on: play a string, or say \"stop tuning\".")

    def note(self) -> str:
        return i18n.pick("(Abbiamo accordato uno strumento.)", "(We tuned an instrument.)")


# ============================================================================== SAPERE-10 — la lettura
_READ_GO_IT = re.compile(r"^(?:continua|vai avanti|avanti|prosegui|prosegui pure|vai|vai pure|continua pure|continua a leggere|vai avanti a leggere|riprendi|"
                         r"riprendi a leggere|leggi|leggi ancora|e poi|vai oltre)$")
_READ_AGAIN_IT = re.compile(r"^(?:ripeti|rileggi|ripetilo|rileggilo|rileggimelo|me lo rileggi|ripeti l ultima parte|ripeti l ultimo pezzo|rileggi l ultimo pezzo|"
                            r"rileggi l ultima parte|ripeti quest ultima parte|puoi ripetere|puoi rileggere)$")
_READ_BACK_IT = re.compile(r"^(?:indietro|torna indietro|vai indietro|torna al pezzo prima|il pezzo prima|rileggi il pezzo prima|torna su)$")
_READ_SKIP_IT = re.compile(r"^(?:salta|salta avanti|salta questo pezzo|salta questa parte|passa oltre|vai al pezzo dopo|il pezzo dopo)$")
_READ_WHERE_IT = re.compile(r"^(?:a che punto siamo|quanto manca|quanto ne manca|manca tanto|quanto dura ancora|quanto manca alla fine)$")
_READ_GO_EN = re.compile(r"^(?:continue|go on|keep going|keep reading|go ahead|carry on|resume|read on|continue reading)$")
_READ_AGAIN_EN = re.compile(r"^(?:repeat|repeat that|say that again|read that again|read it again|repeat the last part)$")
_READ_BACK_EN = re.compile(r"^(?:back|go back|go back a bit|the previous part)$")
_READ_SKIP_EN = re.compile(r"^(?:skip|skip ahead|skip this|skip this part|next part)$")
_READ_WHERE_EN = re.compile(r"^(?:how much is left|how long is left|how far are we|how much longer)$")


class Reading(Mode):
    """Un articolo o un libro letto ad alta voce, a blocchi di qualche frase (lettura.py). Il testo e' scritto da altri: solo detto (quiet).
    La conversazione passa da sola al blocco dopo finche' nessuno la interrompe; interrotta, si riparte dalla frase tagliata con «continua».
    Prende solo le sue parole: «continua/avanti», «ripeti», «indietro», «salta», «a che punto siamo»."""
    name = "lettura"
    quiet = True
    reads = True
    ttl = 30 * 60.0
    recent = 120.0                                                             # dopo, le parole che sono anche comandi («salta», «avanti», «quanto manca») tornano ai comandi

    def __init__(self, title: str, bl: list[list[str]], key: str, kind: str, pos: int = 0, sent: int = 0, src: dict | None = None, can_resume: bool = True,
                 voice_stop: bool = True, changed: bool = False):
        super().__init__()
        self.voice_stop = voice_stop                                           # si puo' fermare anche a voce (altrimenti solo col tasto: lo dice cosi')
        self.changed = changed                                                 # «riprendi la lettura» ma il testo non e' piu' quello: si ricomincia, e lo dice
        self.spoke_at = time.time()
        self.title, self.blocks, self.key, self.kind, self.src = title, bl, key, kind, dict(src or {})
        self.pos = max(0, min(int(pos), len(bl)))
        self.sent = int(sent) if self.pos < len(bl) and 0 <= int(sent) < len(bl[self.pos]) else 0
        if self.pos >= len(bl):
            self.pos, self.sent = 0, 0                                         # (era gia' finito, o il testo e' cambiato: si ricomincia)
        self.resumed = self.pos > 0 or self.sent > 0
        self.can_resume = can_resume
        self.cur: tuple[int, int] | None = None                                # (blocco, prima frase) dell'ultimo pezzo dato da leggere
        self.flowing = False                                                   # l'ultimo turno era un pezzo di testo (si puo' andare avanti da soli)

    def _rx(self):
        if i18n.is_en():
            return _READ_GO_EN, _READ_AGAIN_EN, _READ_BACK_EN, _READ_SKIP_EN, _READ_WHERE_EN
        return _READ_GO_IT, _READ_AGAIN_IT, _READ_BACK_IT, _READ_SKIP_IT, _READ_WHERE_IT

    def claims(self, text: str) -> bool:
        t = _t(text)
        mine = any(rx.match(t) for rx in self._rx()) or (start(text) or ("",))[0] == "lettura_riprendi"     # («riprendi la lettura» con la lettura aperta: questa)
        if not mine or time.time() - self.spoke_at <= self.recent:
            return mine
        from . import intent
        return intent.sure(text) is None                                       # (lettura ferma da un po': «salta» e' di nuovo la musica, «quanto manca» il timer)

    async def open(self, ctx: Ctx) -> list[str]:
        from .lettura import minutes
        mins = minutes(self.blocks, self.pos)
        t = self.title
        if self.resumed:
            head = i18n.pick(f"Riprendo «{t}» da dove eravamo rimasti." if t else "Riprendo da dove eravamo rimasti.",
                             f"Picking up \"{t}\" where we left off." if t else "Picking up where we left off.")
        else:
            m = i18n.pick("circa un minuto" if mins == 1 else f"circa {mins} minuti", "about a minute" if mins == 1 else f"about {mins} minutes")
            how = i18n.pick("chiamami o premi il tasto", "call me or press the key") if self.voice_stop else i18n.pick("premi il tasto", "press the key")
            head = (i18n.pick(f"Ti leggo «{t}», {m}.", f"Here's \"{t}\", {m}.") if t else i18n.pick(f"Te lo leggo: {m}.", f"Here it is: {m}.")) + " " + \
                i18n.pick(f"Per fermarmi {how}, poi dimmi «continua».", f"To stop me, {how}, then say \"keep reading\".")
            if self.changed:
                head = i18n.pick("Il testo è cambiato da quando lo leggevamo: ricomincio dall'inizio. ", "The text has changed since we were reading it: I'll start from the top. ") + head
        return self.said([head] + self.next_lines())

    def next_lines(self) -> list[str]:
        """Il prossimo pezzo da leggere (dalla frase giusta) e il punto avanza; a fine testo «Fine.» e la modalita' si chiude da sola."""
        self.touch()
        self.spoke_at = time.time()
        if self.pos >= len(self.blocks):
            self.done, self.flowing = True, False
            return [i18n.pick("Fine.", "The end.")]
        b, s = self.pos, self.sent
        self.cur, self.flowing = (b, s), True
        self.pos, self.sent = b + 1, 0
        return list(self.blocks[b][s:])

    def cut(self, rest: list[str]) -> None:
        """Interrotta mentre leggeva: `rest` sono le frasi non ancora dette (da quella tagliata). Si riprende da li'. (Interrotta su una frase sua,
        «a che punto siamo» o «mi fermo un momento», il punto non cambia: il pezzo prima l'aveva sentito tutto.)"""
        was, self.flowing = self.flowing, False
        if self.cur is None or not was:
            return
        b, s = self.cur
        block = self.blocks[b]
        if not rest:
            return                                                             # (il pezzo l'ha sentito tutto: si va avanti col prossimo)
        first = re.sub(r"\s+", " ", rest[0]).strip()
        for j in range(s, len(block)):
            if block[j] == first or (first[:40] and block[j].startswith(first[:40])):
                self.pos, self.sent = b, j
                return
        self.pos, self.sent = b, s                                             # (interrotta prima del testo, sull'annuncio: il pezzo da capo)

    def pause(self) -> None:
        self.flowing = False

    def percent(self) -> int:
        """Quanto testo e' gia' stato letto (in caratteri, come i minuti), fino al punto da cui si riprende."""
        size = [[len(s) + 1 for s in b] for b in self.blocks]
        total = sum(map(sum, size))
        done = sum(map(sum, size[:self.pos])) + (sum(size[self.pos][:self.sent]) if self.pos < len(size) else 0)
        return int(round(100 * done / max(1, total)))

    def anchor(self) -> str:
        """L'impronta della frase da cui si riprende (per ritrovarla se la pagina e' cambiata): mai il testo."""
        from .lettura import anchor_of
        return anchor_of(self.blocks[self.pos][self.sent]) if self.pos < len(self.blocks) and self.sent < len(self.blocks[self.pos]) else ""

    async def turn(self, text: str, ctx: Ctx) -> list[str]:
        go, again, back, skip, where = self._rx()
        t = _t(text)
        if where.match(t):
            from .lettura import minutes
            self.flowing, self.spoke_at = False, time.time()
            pct = self.percent()
            mins = minutes(self.blocks, self.pos)
            return self.said([i18n.pick(f"Siamo al {pct} per cento: mancano circa {mins} minut{'o' if mins == 1 else 'i'}. Dimmi «continua» per andare avanti.",
                                         f"We're {pct} percent through: about {mins} minute{'' if mins == 1 else 's'} left. Say \"keep reading\" to go on.")])
        b = self.cur[0] if self.cur else max(0, self.pos - 1)
        if again.match(t):
            self.pos, self.sent = b, 0
        elif back.match(t):
            self.pos, self.sent = max(0, b - 1), 0
        elif skip.match(t):
            self.pos, self.sent = min(len(self.blocks), b + 1), 0
        return self.said(self.next_lines())

    def bye(self) -> list[str]:
        return [i18n.pick("Va bene, smetto di leggere." + (" Quando vuoi, dimmi «riprendi la lettura»." if self.can_resume else ""),
                          "Okay, I'll stop reading." + (" Whenever you like, say \"resume reading\"." if self.can_resume else ""))]

    def reminder(self) -> str:
        return i18n.pick("C'è una lettura a metà: dimmi «continua» per andare avanti.", "There's a reading half done: say \"keep reading\" to go on.")

    def note(self) -> str:
        return i18n.pick("(Ti ho letto ad alta voce un testo scritto da altri.)", "(I read you a text written by someone else, out loud.)")


def make_game(kind: str, rng: random.Random | None = None) -> Mode:
    return {"indovinelli": Riddles, "quiz": Quiz, "venti": TwentyQuestions, "catena": WordChain, "giochi": GameChooser}[kind](rng)


# ============================================================================== l'avvio
_TOPIC = r"(?P<x>[a-z0-9][a-z0-9 ]{1,70}?)"
_SU_IT = (r"(?:su|sul|sullo|sulla|sull|sui|sugli|sulle|di|del|dello|della|dell|dei|degli|delle|riguardo a|riguardo al|riguardo alla|riguardo ai|"
          r"riguardo agli|riguardo alle)")
_DISH = r"(?:(?:il|lo|la|l|i|gli|le|un|una|uno|del|dello|della|dell|dei|degli|delle|di|per|the|a|an|some|for|of)\s+)?(?P<x>[a-z0-9]+(?: [a-z0-9]+){0,4})"
_LVL = r"(?:(?:per|da|a|di)\s+)?(?:livello\s+)?(?P<{g}>principiant[ei]|base|facile|intermedio|avanzat[oi]|espert[oi])"
_LVL_IT = r"(?:\s+" + _LVL.format(g="l") + r")?"                       # SAPERE-05: «per principianti», «livello intermedio»
_LVL_IT2 = r"(?:\s+" + _LVL.format(g="l2") + r")?"                     # (anche dopo l'argomento: «di viaggi per principianti»)
_NOW_IT = r"(?:\s+(?:adesso|ora|insieme|con me|un po|un pochino|stasera|oggi))?"
_WHO_IT = (r"(?:una persona|questa persona|un turista|una turista|uno straniero|una straniera|questo signore|questa signora|un signore|una signora|lui|lei|loro|"
           r"un cliente|una cliente|un collega|una collega|un amico|un amica|il mio amico|la mia amica|questo ragazzo|questa ragazza|qualcuno)")
_PAIR_IT = (r"(?:\s+(?:(?:tra|fra)\s+(?:l\s+)?italiano\s+e\s+(?:l\s+)?inglese|(?:tra|fra)\s+(?:l\s+)?inglese\s+e\s+(?:l\s+)?italiano|"
            r"(?:dall|dal|da)\s+(?:italiano|inglese)\s+(?:all|al|a|in)\s+(?:inglese|italiano)|italiano\s+inglese|inglese\s+italiano|(?:in|per l|per|con l|con)\s+inglese|"
            r"(?:tra|fra)\s+(?:me|noi)(?:\s+e\s+(?:" + _WHO_IT[3:-1] + r"|[a-z]+))?|con\s+" + _WHO_IT + r"))?")      # SAPERE-06: «tra italiano e inglese», «tra me e lui»
_START_IT = [
    ("cucina", re.compile(r"^(?:cuciniamo|cucina con me|cuciniamo insieme)(?:\s+insieme)?(?:\s+" + _DISH + r")?$")),
    ("cucina", re.compile(r"^aiutami a cucinare\s+" + _DISH + r"$")),
    ("cucina", re.compile(r"^(?:guidami|accompagnami|seguimi)\s+(?:passo passo\s+)?(?:nella|con la|per la)\s+ricetta(?:\s+(?:della|del|dello|dei|degli|delle|di|per)\s+(?P<x>[a-z0-9 ]{2,60}))?$")),
    ("cucina", re.compile(r"^(?:(?:leggimi|dimmi|fammi|facciamo|seguiamo)\s+)?(?:la\s+)?ricetta(?:\s+(?:della|del|dello|dei|degli|delle|di|per)\s+(?P<x>[a-z0-9 ]{2,60}?))?\s+passo\s+(?:a\s+|per\s+)?passo$")),
    ("cucina", re.compile(r"^(?:(?:leggimi|dimmi|fammi)\s+)?(?:la\s+)?ricetta\s+passo\s+(?:a\s+|per\s+)?passo(?:\s+(?:della|del|dello|dei|degli|delle|di|per)\s+(?P<x>[a-z0-9 ]{2,60}))?$")),
    ("indovinelli", re.compile(r"^(?:(?:fammi|dimmi|raccontami|mi fai|mi dici|mi racconti|proponimi|fammene|dimmene|facciamo|conosci|sai|ti va di fare|vuoi fare)\s+)?"
                               r"(?:un|qualche|degli|un altro|altri)?\s*indovinell[oi](?:\s+(?:per me|nuovo))?$")),
    ("indovinelli", re.compile(r"^(?:giochiamo|facciamo un gioco|gioco)\s+(?:con\s+)?(?:gli|agli|a|degli)\s+indovinelli$")),
    ("quiz", re.compile(r"^(?:(?:facciamo|fammi|mi fai|giochiamo a|giochiamo con|proponimi|fai|vuoi fare|ti va di fare)\s+)?(?:un\s+|il\s+|al\s+)?quiz(?:\s+di cultura generale)?$")),
    ("quiz", re.compile(r"^(?:fammi|fammi qualche|fammi delle|facciamo delle)\s+domande di cultura generale$")),
    ("venti", re.compile(r"^(?:(?:giochiamo|facciamo|gioco|ti va di giocare)\s+(?:a\s+|alle\s+)?)?(?:le\s+)?(?:venti|20) domande$")),
    ("venti", re.compile(r"^pensa a (?:qualcosa|una cosa) e io (?:indovino|provo a indovinare|cerco di indovinare)$")),
    ("catena", re.compile(r"^(?:(?:giochiamo|facciamo|gioco)\s+(?:a\s+|alla\s+|con la\s+)?)?(?:la\s+)?catena di parole$")),
    ("giochi", re.compile(r"^(?:facciamo|vuoi fare|ti va di fare|faccio)\s+un gioco(?:\s+(?:a voce|insieme|con me))?$")),
    ("giochi", re.compile(r"^(?:giochiamo(?:\s+(?:a qualcosa|insieme|un po|un pochino))?|che giochi conosci|a cosa possiamo giocare|che giochi sai fare)$")),
    ("accordatore", re.compile(r"^(?:(?:apri|accendi|fammi da|fai da|usa)\s+(?:l\s+)?)?accordatore$")),
    ("accordatore", re.compile(r"^(?:(?:aiutami|mi aiuti)\s+(?:ad?\s+)?)?(?:accordiamo|accordare|accorda|accordo)\s+(?:la\s+|il\s+|l\s+|lo\s+)?(?:mia\s+|mio\s+)?"
                               r"(?:chitarra|basso|ukulele|violino|viola|violoncello|mandolino|banjo|strumento)$")),
    ("lettura", re.compile(r"^(?:mi\s+)?(?:leggi|leggimi|puoi leggermi|mi puoi leggere|leggeresti|me lo leggi)\s+(?:(?:questo|quest|l|lo|il)\s+)?articolo"
                           r"(?:\s+(?:aperto|che ho aperto|che sto leggendo|che sto guardando|su safari|in safari|di safari|su chrome|in chrome))?$")),
    ("lettura", re.compile(r"^(?:mi\s+)?(?:leggi|leggimi|puoi leggermi|mi puoi leggere)\s+(?:la\s+)?pagina\s+(?:web|che ho aperto|aperta|di safari|su safari|in safari|"
                           r"di chrome|in chrome|che sto leggendo)$")),
    ("lettura_notizia", re.compile(r"^(?:mi\s+)?(?:leggi|leggimi|puoi leggermi|mi puoi leggere)\s+(?:l\s+articolo\s+(?:della|dell)\s+|la\s+|l\s+)?"
                                   r"(?P<x>prima|seconda|terza|quarta|quinta|ultima)\s+notizia$")),
    ("lettura_notizia", re.compile(r"^(?:mi\s+)?(?:leggi|leggimi)\s+(?:la\s+)?notizia\s+(?:numero\s+)?(?P<x>uno|due|tre|quattro|cinque|1|2|3|4|5)$")),
    ("lettura_libro", re.compile(r"^(?:mi\s+)?(?:leggi|leggimi|puoi leggermi|mi puoi leggere|leggiamo)\s+(?:il|un)\s+libro(?:\s+(?P<x>[a-z0-9][a-z0-9 ]{1,60}))?$")),
    ("lettura_riprendi", re.compile(r"^(?:riprendi|continua|riprendiamo|continuiamo)\s+(?:la\s+)?lettura$|^(?:riprendi|torna|continua|vai avanti)\s+a\s+leggere(?:\s+(?:il libro|l articolo))?$"
                                    r"|^(?:riprendi|continua|riprendiamo|continuiamo)\s+(?:il|col|con il)\s+libro$|^dove eravamo rimasti (?:con|col) (?:il libro|la lettura|l articolo)$")),
    # SAPERE-04: il ripasso. «interrogami sulla storia» apre il ripasso solo se nella cartella c'e' un file che si chiama cosi' (parole intere):
    # altrimenti la frase passa al chatbot come prima. «gli appunti di…», «il pdf di…», «le flashcard di…»: si parla di un file, e se non c'e' Aria lo dice.
    ("ripasso", re.compile(r"^(?:interrogami|mi interroghi|puoi interrogarmi|mi puoi interrogare|fammi (?:delle |qualche |un po di |alcune )?domande|"
                           r"mi fai (?:delle |qualche |alcune )?domande|facciamo (?:delle |qualche )?domande)\s+" + _SU_IT + r"\s+" + _TOPIC + r"$")),
    ("ripasso", re.compile(r"^(?:ripassiamo(?: insieme)?|facciamo (?:un )?ripasso (?:di|del|dello|della|dell|dei|degli|delle|su|sul|sulla|sull|sugli|sui|sulle)|"
                           r"(?:aiutami|mi aiuti|puoi aiutarmi) a ripassare|fammi ripassare|voglio ripassare)\s+" + _TOPIC + r"(?:\s+insieme)?$")),
    ("ripasso_file", re.compile(r"^(?:fai|fammi|prepara|preparami|crea|creami|facciamo)\s+(?:le |delle |qualche )?(?:flashcard|flash card|schede(?: di ripasso)?)"
                                r"(?:\s+(?:di|del|dello|della|dell|dei|degli|delle|su|sul|sulla|sull|sugli|sui|sulle|da|dal|dalla|dall|dagli|dai|dalle)\s+" + _TOPIC + r")?$")),
    ("ripasso_file", re.compile(r"^(?:ripassiamo|facciamo (?:un )?ripasso|facciamo un po di ripasso)$")),
    ("ripasso_oggi", re.compile(r"^(?:(?:che )?cosa|che) (?:devo|dovrei|ho da|c e da) ripassare(?: oggi)?$|^(?:ho|c e) (?:qualcosa|qualche scheda|qualche domanda) da ripassare(?: oggi)?$"
                                r"|^cosa (?:ripasso|ripassiamo) oggi$")),
    # SAPERE-05: la pratica d'inglese (solo con Aria in italiano: in inglese sarebbe una chiacchierata qualsiasi). «di viaggi»: l'argomento; «per principianti»: il livello.
    ("inglese", re.compile(r"^(?:facciamo|fare|voglio fare|vorrei fare|possiamo fare|ti va di fare|fammi fare|mi fai fare)\s+(?:un po di |un po |qualche minuto di |due minuti di )?"
                           r"(?:pratica|esercizio|allenamento|conversazione|una conversazione|due chiacchiere|quattro chiacchiere)\s+(?:di|d|in|con l|con|col)\s+inglese" + _LVL_IT +
                           r"(?:\s+(?:su|sul|sullo|sulla|sui|sugli|sulle|di|del|dello|della|dei|degli|delle|parlando di)\s+" + _TOPIC + _LVL_IT2 + r")?" + _NOW_IT + r"$")),
    ("inglese", re.compile(r"^(?:esercitiamoci|alleniamoci|voglio esercitarmi|vorrei esercitarmi|voglio allenarmi|vorrei allenarmi|allenami|fammi esercitare|"
                           r"(?:aiutami|mi aiuti|puoi aiutarmi) a (?:esercitarmi|allenarmi))\s+(?:con l|con|in|nell|col|a parlare(?: in| l)?)\s*inglese" + _LVL_IT + _NOW_IT + r"$")),
    ("inglese", re.compile(r"^(?:voglio|vorrei|fammi|(?:aiutami|mi aiuti|puoi aiutarmi) a)\s+(?:praticare|esercitare|allenare|migliorare)\s+(?:l\s+|il mio\s+)?inglese" + _LVL_IT + _NOW_IT + r"$")),
    ("inglese", re.compile(r"^(?:parliamo|parliamo un po|parliamo un pochino|chiacchieriamo|chiacchieriamo un po|parlami|parla|parla con me)\s+(?:in\s+)?inglese" + _LVL_IT +
                           r"(?:\s+(?:di|del|dello|della|dei|degli|delle|su|sul|sullo|sulla|sui|sugli|sulle)\s+" + _TOPIC + _LVL_IT2 + r")?" + _NOW_IT + r"$")),
    # SAPERE-06: l'interprete (italiano <-> inglese; si chiude solo con «basta interprete» o simili, vedi interprete.py)
    ("interprete", re.compile(r"^(?:mi\s+)?(?:fai|fammi|puoi fare|puoi farmi|potresti fare|potresti farmi|mi puoi fare|vuoi fare|faresti|mi faresti)\s+"
                              r"(?:da\s+|l\s+|un po da\s+)interprete(?:\s+(?:per me|per noi))?" + _PAIR_IT + _NOW_IT + r"$")),
    ("interprete", re.compile(r"^(?:(?:attiva|apri|avvia|accendi|usa)\s+(?:la\s+)?)?modalita interprete" + _PAIR_IT + r"$|^(?:mi serve|ho bisogno di) (?:un|una) interprete" +
                              _PAIR_IT + r"$|^interprete\s+(?:italiano\s+inglese|inglese\s+italiano)$")),
    ("interprete", re.compile(r"^(?:traduci|traducimi|puoi tradurre|mi traduci|mi puoi tradurre|potresti tradurre)\s+(?:tutto\s+)?(?:quello|cio|quel)\s+che\s+"
                              r"(?:dico|diciamo|dice|dicono|ci diciamo)(?:\s+(?:io|noi|" + _WHO_IT[3:-1] + r"))?" + _PAIR_IT + _NOW_IT + r"$")),
    ("interprete", re.compile(r"^(?:aiutami|mi aiuti|puoi aiutarmi|mi puoi aiutare)\s+a\s+(?:parlare|comunicare|capirmi|capire)\s+(?:con\s+)?" + _WHO_IT +
                              r"\s+che\s+parla\s+(?:solo\s+)?inglese$")),
]
_WHO_EN = (r"(?:someone|somebody|a person|this person|a tourist|this tourist|him|her|them|a friend|my friend|a colleague|my colleague|a customer|a client|"
           r"this man|this woman|this gentleman|this lady|this guy|a guest|my guest)")
_PAIR_EN = (r"(?:\s+(?:between\s+(?:english\s+and\s+italian|italian\s+and\s+english|us|me\s+and\s+(?:" + _WHO_EN[3:-1] + r"|[a-z]+))|"
            r"from\s+(?:english|italian)\s+(?:to|into)\s+(?:italian|english)|(?:into|in|to|for)\s+italian|english\s+italian|italian\s+english|"
            r"with\s+" + _WHO_EN + r"))?")
_NOW_EN = r"(?:\s+(?:now|for a while|for a bit|for me|for us|today))?"
_START_EN = [
    ("cucina", re.compile(r"^(?:let s cook|lets cook|cook with me|cook together|let s cook together)(?:\s+" + _DISH + r")?$")),
    ("cucina", re.compile(r"^help me cook\s+" + _DISH + r"$")),
    ("cucina", re.compile(r"^(?:walk|guide|take|talk) me through\s+(?:the\s+|a\s+)?recipe(?:\s+(?:for|of)\s+(?P<x>[a-z0-9 ]{2,60}))?$")),
    ("cucina", re.compile(r"^(?:walk|guide|take|talk) me through\s+(?:making|cooking)\s+" + _DISH + r"$")),
    ("cucina", re.compile(r"^(?:(?:read me|give me|tell me|read)\s+)?(?:the\s+|a\s+)?recipe(?:\s+(?:for|of)\s+(?P<x>[a-z0-9 ]{2,60}?))?\s+step by step$")),
    ("indovinelli", re.compile(r"^(?:(?:tell me|give me|ask me|do you know|let s do|lets do|i want|how about|got)\s+)?(?:a|another|some|any)?\s*riddles?(?:\s+for me)?$")),
    ("indovinelli", re.compile(r"^(?:riddle me|riddle me this|let s play riddles|play riddles)$")),
    ("quiz", re.compile(r"^(?:(?:let s do|lets do|give me|do|start|play|let s play|lets play)\s+)?(?:a\s+)?(?:quiz|trivia)(?: game| quiz)?$")),
    ("quiz", re.compile(r"^(?:quiz me|trivia time)$")),
    ("venti", re.compile(r"^(?:(?:let s play|lets play|play)\s+)?(?:twenty|20) questions$")),
    ("venti", re.compile(r"^think of something and i ll (?:guess|try to guess)(?: it)?$")),
    ("catena", re.compile(r"^(?:(?:let s play|lets play|play)\s+)?(?:the\s+|a\s+)?word chain(?: game)?$")),
    ("giochi", re.compile(r"^(?:let s play|lets play)(?:\s+(?:a game|something|a word game|a voice game))?$")),
    ("giochi", re.compile(r"^(?:play a game with me|what games do you know|what games can we play|let s play a game together)$")),
    ("accordatore", re.compile(r"^(?:(?:open|start|use|be)\s+(?:the\s+|a\s+|my\s+)?)?(?:guitar\s+)?tuner$")),
    ("accordatore", re.compile(r"^(?:(?:help me|let s|lets|can you help me)\s+)?tune\s+(?:my|the|a)\s+(?:guitar|bass|ukulele|violin|viola|cello|mandolin|banjo|instrument)$")),
    ("lettura", re.compile(r"^(?:(?:can you|could you|would you|please)\s+)?read\s+(?:me\s+|out\s+)?(?:this|the)\s+article(?:\s+(?:i have open|i m reading|i am reading|"
                           r"in safari|in chrome))?(?:\s+to me)?$")),
    ("lettura", re.compile(r"^(?:(?:can you|could you|please)\s+)?read\s+(?:me\s+)?the\s+(?:web\s+)?page\s+(?:i have open|i m reading|in safari|in chrome)$")),
    ("lettura_notizia", re.compile(r"^(?:(?:can you|could you|please)\s+)?read\s+(?:me\s+)?the\s+(?P<x>first|second|third|fourth|fifth|last)\s+(?:news\s+)?(?:story|article|headline)$")),
    ("lettura_libro", re.compile(r"^(?:(?:can you|could you|please)\s+)?read\s+(?:me\s+)?(?:the|a)\s+book(?:\s+(?P<x>[a-z0-9][a-z0-9 ]{1,60}))?$")),
    ("lettura_riprendi", re.compile(r"^(?:resume|continue)\s+(?:the\s+)?(?:reading|book|article)$|^(?:pick up|carry on with)\s+(?:the book|the reading|where we left off)$"
                                    r"|^(?:keep|go on|carry on)\s+reading(?:\s+(?:the book|the article))?$")),
    ("ripasso", re.compile(r"^(?:quiz me|test me|question me|ask me (?:some |a few )?questions|can you quiz me|can you test me)\s+(?:on|about)\s+" + _TOPIC + r"$")),
    ("ripasso", re.compile(r"^(?:let s|lets)\s+(?:review|revise|go over)\s+" + _TOPIC + r"(?:\s+together)?$")),
    ("ripasso", re.compile(r"^(?:help me|can you help me)\s+(?:review|revise|go over)\s+" + _TOPIC + r"$")),
    ("ripasso_file", re.compile(r"^(?:make|create|prepare|give)\s+(?:me\s+)?(?:some\s+)?(?:flash ?cards|review cards)(?:\s+(?:from|for|of|on|about)\s+" + _TOPIC + r")?$")),
    ("ripasso_oggi", re.compile(r"^(?:what (?:should|do) i (?:need to |have to )?(?:review|revise)|what s (?:there )?to review|is there anything to review|anything to review|"
                                r"what do i have to review)(?: today)?$")),
    # SAPERE-06: the interpreter (English <-> Italian)
    ("interprete", re.compile(r"^(?:(?:(?:can you|could you|would you|will you)\s+)?(?:be|act as)\s+(?:my|our|an|a|the)|my|our)\s+interpreter" + _PAIR_EN + _NOW_EN + r"$")),
    #                                                                                     («be my interpreter»: _t toglie il «be» davanti, come il «beh» italiano)
    ("interprete", re.compile(r"^(?:(?:can you|could you|would you|will you)\s+)?interpret\s+for\s+(?:me|us)" + _PAIR_EN + _NOW_EN + r"$|^(?:start\s+|turn on\s+)?"
                              r"interpreter mode$|^i need an interpreter" + _PAIR_EN + r"$")),
    ("interprete", re.compile(r"^(?:(?:can you|could you|would you)\s+)?translate\s+(?:everything\s+|all\s+)?(?:(?:that|what)\s+)?(?:i|we|he|she|they|this person|my friend)\s+"
                              r"(?:say|says)" + _PAIR_EN + _NOW_EN + r"$")),
    ("interprete", re.compile(r"^(?:help me|can you help me|could you help me)\s+(?:talk|speak|communicate)\s+(?:to|with)\s+" + _WHO_EN +
                              r"\s+who\s+(?:only\s+)?speaks\s+italian$")),
]


def start(text: str) -> tuple[str, str | None] | None:
    """La frase che apre una modalità: (tipo, argomento) o None. Rigida: tutta la frase (vedi la prova sui corpora: nessuna frase d'altro tipo la apre)."""
    t = _t(text)
    if not t or len(t.split()) > 14:
        return None
    for kind, rx in (_START_EN if i18n.is_en() else _START_IT):
        m = rx.match(t)
        if m:
            x = (m.groupdict().get("x") or "").strip() or None
            if kind == "inglese":                                               # SAPERE-05: «argomento|livello» (vedi inglese.split_arg)
                if x and re.fullmatch(r"(?:qualcosa|qualsiasi cosa|quello che vuoi|tutto|niente di particolare)", x):
                    x = None
                lv = m.groupdict().get("l") or m.groupdict().get("l2")
                return kind, (f"{x or ''}|{lv}" if lv else x)
            if x and re.fullmatch(r"(?:qualcosa|qualcosa di buono|something|something nice|anything)", x):
                return None                                                     # («cuciniamo qualcosa?»: una chiacchierata, non una ricetta)
            if x and re.fullmatch(r"(?:insieme|together|adesso|ora|now|stasera|tonight|oggi|today)", x):
                x = None
            if kind == "ripasso" and x:
                from .ripasso import explicit                                   # («gli appunti di storia»: un file, se non c'e' lo dice)
                if explicit(x):
                    kind = "ripasso_file"
            return kind, x
    return None
