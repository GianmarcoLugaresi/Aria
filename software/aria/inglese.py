"""SAPERE-05 — la pratica d'inglese a voce: una conversazione in inglese con un'insegnante paziente, e solo alla fine qualche correzione gentile.

Durante la pratica Aria ascolta e parla in inglese SOLO per queste frasi: la lingua di Aria non cambia (il riconoscimento e la voce ricevono la lingua
frase per frase, vedi lingua.py e Router.transcribe/synthesize). Le frasi della pratica non vanno nella cronologia del chatbot, non insegnano niente
alla memoria e non passano mai dai comandi: «call my mom» detto in pratica e' una frase da conversazione, non un ordine. Niente si salva su disco.

Uscita: «stop practice» (o «let's stop», «I'm done», «basta inglese»…) chiude con le correzioni; «stop» o «basta» da soli chiudono in silenzio, come
in ogni modalita'. Le correzioni: una sola richiesta al chatbot, al massimo tre, e ognuna deve citare parole dette davvero (si controlla)."""
from __future__ import annotations

import re

from .lingua import Line
from .modes import Ctx, Mode, _t, ask
from .textutil import normalize

LANG = "en"
KEEP = 8                                  # gli scambi che il chatbot vede (gli ultimi)
MAX_SAID = 40                             # le frasi dell'utente tenute per le correzioni finali
MAX_WORDS = 45                            # una risposta dell'insegnante, al massimo (si taglia alla fine di una frase)
MAX_FIXES = 3

_LEVELS = {"principiante": "beginner", "principianti": "beginner", "base": "beginner", "facile": "beginner", "intermedio": "intermediate",
           "avanzato": "advanced", "avanzati": "advanced", "esperto": "advanced", "esperti": "advanced"}


def split_arg(arg: str | None) -> tuple[str | None, str | None]:
    """L'argomento di modes.start: «viaggi», «viaggi|intermedio» o «|principiante» -> (argomento, livello in inglese)."""
    topic, _sep, lvl = (arg or "").partition("|")
    return (topic.strip() or None), _LEVELS.get(lvl.strip())


# ---------------------------------------------------------------- le frasi d'uscita (anche dette in italiano: il riconoscimento in inglese le scrive com'erano o le traduce)
_END = [re.compile(p) for p in (
    r"^(?:stop|end|finish|quit|exit)\s+(?:the\s+|our\s+|this\s+)?(?:english\s+)?(?:practice|practicing|practising|lesson|conversation|session)(?:\s+(?:now|here|for today))?$",
    r"^(?:let s|lets|let us|can we|could we|i want to|i d like to|i would like to|i wanna)\s+(?:stop|finish|end|quit)(?:\s+(?:the|our|this))?"
    r"(?:\s+(?:english\s+)?(?:practice|practicing|practising|lesson|conversation|session))?(?:\s+(?:now|here|for today|for now))?$",
    r"^(?:i m|i am|we re|we are|were)\s+(?:done|finished)(?:\s+(?:for today|for now|now|with english))?$",
    r"^(?:that s|thats|that is)\s+(?:enough|all)(?:\s+(?:for today|for now))?$",
    r"^(?:enough|no more)\s+english(?:\s+(?:for today|for now|now))?$",
    r"^(?:(?:let s|lets|let us|can we|i want to)\s+)?(?:go\s+)?back\s+to\s+italian$",
    r"^(?:(?:let s|lets|can we|i want to)\s+)?(?:speak|talk)\s+(?:in\s+)?italian(?:\s+now)?$",
    r"^in\s+italian$",
    r"^(?:good ?bye|bye|bye bye|see you|see you later|see you next time)$",
    r"^(?:basta|stop)\s+(?:con\s+)?(?:l\s+)?(?:inglese|english)$",
    r"^(?:torniamo|passiamo)\s+(?:all\s+)?italiano$|^parliamo\s+(?:in\s+)?italiano$",
    r"^(?:fine|basta)\s+(?:della|con la)\s+pratica$|^(?:smettiamo|finiamo|chiudiamo)(?:\s+qui)?$|^(?:ho|abbiamo)\s+finito$",
)]


def is_end(text: str) -> bool:
    t = _t(text)
    return bool(t) and any(rx.match(t) for rx in _END)


# ---------------------------------------------------------------- il chatbot
TUTOR = ("You are Aria, a warm and patient English conversation partner. The person you are talking to is Italian and is practising spoken English{level}. "
         "Always answer in English only, never in Italian. Reply in one or two short, natural sentences (30 words at most), then ask one simple question "
         "to keep the conversation going. Do not correct mistakes and do not explain grammar during the conversation: if a sentence is wrong, just answer "
         "what they meant. If you don't understand, ask them to say it in another way. No lists, no emoji, no stage directions.{topic}")
LEVEL_TXT = {"beginner": " (a beginner: use very simple words and short sentences)", "intermediate": " (intermediate level)",
             "advanced": " (advanced level: talk naturally, with richer vocabulary)"}
OPEN_TOPIC = "Start the conversation: greet them in a few words and ask one simple question about the topic."
NEXT = "Write only Aria's next reply."

CORRECT = ("You check the spoken English of an Italian learner. Below are the sentences they said, one per line, as written down by speech recognition: "
           "ignore punctuation, capital letters and obvious recognition slips. Pick at most 3 real mistakes in grammar or word choice, the most useful ones. "
           "For each one write a line exactly like this:\nWRONG => RIGHT\nWRONG is a short piece copied exactly from one of their sentences (2 to 8 words); "
           "RIGHT is the same piece, corrected. Nothing else: no explanations, no numbering. If there are no real mistakes, write only: NONE")

OPENERS = ("Let's chat! How has your day been so far?", "Hi! What did you do last weekend?", "Hello! What are your plans for this week?",
           "Hi there! What's something nice that happened to you recently?")
SORRY = ("Sorry, I didn't catch that. Could you say it again?", "Sorry, could you say that again, a bit more slowly?")
LOST = "Sorry, I lost my train of thought. Could you say that again?"
INTRO = ("Va bene, facciamo pratica di inglese! Io ti rispondo solo in inglese e non ti correggo mentre parli. "
         "Quando vuoi finire, dimmi in inglese «stop practice», e ti dico cosa sistemare.")
_EN_W = {"the", "you", "is", "are", "what", "do", "to", "and", "it", "your", "that", "of", "how", "did", "have", "was", "were", "with", "would", "like", "about", "this"}
_IT_W = {"il", "che", "non", "sono", "per", "una", "della", "del", "di", "ciao", "anche", "molto", "questo", "cosa", "hai", "ho", "sei", "mi", "ti", "lo", "gli"}


def sorry(i: int) -> str:
    return SORRY[min(i, len(SORRY) - 1)]


def looks_english(s: str) -> bool:
    words = re.findall(r"[a-z']+", (s or "").lower())
    return sum(w in _EN_W for w in words) >= sum(w in _IT_W for w in words)


def tidy(raw: str) -> str:
    """La risposta del chatbot come si dice: una battuta sola (niente «Learner:» inventati dopo), senza etichette, azioni tra asterischi o note,
    al massimo MAX_WORDS parole tagliando alla fine di una frase."""
    s = (raw or "").strip()
    s = re.split(r"\n\s*\n|\n\s*(?:learner|student|user|you|me|person)\s*:", s, maxsplit=1, flags=re.I)[0]
    s = s.strip().strip('"“”«»').strip()
    s = re.sub(r"^\s*(?:aria|tutor|teacher|assistant)\s*:\s*", "", s, flags=re.I)
    s = re.sub(r"\*[^*\n]{1,60}\*|\([^)\n]{0,120}\)|\[[^\]\n]{0,80}\]", " ", s)
    s = re.sub(r"[*_#`<>|]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip().strip('"“”«»').strip()
    sentences = re.findall(r"[^.!?…]+[.!?…]+[\"”»']?|[^.!?…]+$", s)
    out, n = [], 0
    for x in sentences:
        k = len(x.split())
        if out and n + k > MAX_WORDS:
            break
        out.append(x.strip())
        n += k
    s = " ".join(out).strip()
    if len(s.split()) > MAX_WORDS:
        s = " ".join(s.split()[:MAX_WORDS]).rstrip(",;:") + "…"
    return s


def parse_fixes(raw: str, said: list[str]) -> list[tuple[str, str]] | None:
    """Le correzioni del chatbot: [(sbagliato, giusto)] (al massimo MAX_FIXES); [] se ha detto NONE (nessun errore: si puo' dire «bravo»); None se non
    ha risposto o se nessuna correzione regge (allora non si dice niente: ne' correzioni inventate, ne' un «nessun errore» non vero).
    Ogni «sbagliato» deve essere un pezzo di una frase detta davvero (parole intere): niente correzioni di cose mai dette."""
    raw = (raw or "").strip()
    if not raw:
        return None
    heard = [f" {normalize(x)} " for x in said if normalize(x)]
    out: list[tuple[str, str]] = []
    for line in raw.splitlines():
        m = re.match(r"^\s*(?:[-*•]|\d{1,2}[.)])?\s*(.+?)\s*(?:=>|->|→)\s*(.+?)\s*$", line)
        if not m:
            continue
        wrong, right = (re.sub(r"\s+", " ", g).strip().rstrip(".,;:!?").strip('"“”«»\'').rstrip(".,;:!?").strip() for g in m.groups())
        nw, nr = normalize(wrong), normalize(right)
        if not nw or not nr or nw == nr or len(nw.split()) > 10 or len(nr.split()) > 12:
            continue
        if not any(f" {nw} " in h for h in heard) or any(normalize(w) == nw for w, _r in out):
            continue
        out.append((wrong, right))
        if len(out) >= MAX_FIXES:
            break
    if out:
        return out
    return [] if re.fullmatch(r"\W*none\W*", raw, re.I) else None


class Practice(Mode):
    name = "inglese"
    answer = True
    lang = LANG
    wait = 20.0                                                          # chi parla in un'altra lingua ci pensa un po' prima di rispondere

    def __init__(self, topic: str | None = None, level: str | None = None):
        super().__init__()
        self.topic, self.level = topic, level
        self.turns: list[tuple[str, str]] = []                            # ("aria" | "learner", frase): quello che il chatbot vede (gli ultimi KEEP scambi)
        self.mine: list[str] = []                                         # le frasi dell'utente, per le correzioni finali
        self.fails = 0

    # -- le parole
    def wants_exit(self, text: str) -> bool:
        return False                                                     # (l'uscita e' un turno: le correzioni si chiedono al chatbot, e lo stop le interrompe)

    def is_end(self, text: str) -> bool:
        return is_end(text)

    def unclear(self, i: int) -> list[str]:
        return [Line(sorry(i), LANG)]

    # -- il chatbot
    def _system(self) -> str:
        topic = f" The topic the learner chose (they said it in Italian): {self.topic}." if self.topic else ""
        return TUTOR.format(level=LEVEL_TXT.get(self.level or "", ""), topic=topic)

    def _transcript(self) -> str:
        rows = self.turns[-2 * KEEP:]
        return "Conversation so far:\n" + "\n".join(f"{'Aria' if who == 'aria' else 'Learner'}: {s}" for who, s in rows) + "\n\n" + NEXT

    async def _ask(self, ctx: Ctx, user: str) -> str:
        r = tidy(await ask(ctx, self._system(), user, max_tokens=90, temperature=0.7))
        return r if r and looks_english(r) else ""

    # -- i turni
    def preface(self) -> list[str]:
        """L'introduzione in italiano parte subito (con un argomento, la prima domanda la scrive il chatbot: ci mette un attimo)."""
        return [INTRO]

    async def open(self, ctx: Ctx) -> list[str]:
        first = (await self._ask(ctx, OPEN_TOPIC) if self.topic else "") or (ctx.rng.choice(OPENERS) if not self.topic else "Let's talk about it! What would you like to tell me?")
        self.turns.append(("aria", first))
        return self.said([Line(first, LANG)])

    async def turn(self, text: str, ctx: Ctx) -> list[str]:
        if self.is_end(text):
            return self.said(await self._finish(ctx))
        said = re.sub(r"\s+", " ", text).strip()
        self.turns.append(("learner", said))
        self.mine = (self.mine + [said])[-MAX_SAID:]
        reply = await self._ask(ctx, self._transcript())
        if not reply:
            self.fails += 1
            self.turns.pop()                                             # (la frase si ripete: non resta due volte)
            if self.fails >= 2:
                self.done = True
                return self.said(["Scusa, non riesco a pensare adesso: chiudiamo la pratica d'inglese. Riprova tra un po'."])
            return self.said([Line(LOST, LANG)])
        self.fails = 0
        self.turns.append(("aria", reply))
        return self.said([Line(reply, LANG)])

    async def _finish(self, ctx: Ctx) -> list[str]:
        self.done = True                                                 # (anche se lo stop interrompe le correzioni: la pratica e' finita)
        lines: list[str] = []
        if self.mine:
            fixes = parse_fixes(await ask(ctx, CORRECT, "\n".join(self.mine), max_tokens=160, temperature=0.2), self.mine)
            if fixes:
                lines.append(Line("Before we stop, a few things to polish.", LANG))
                lines += [Line(f"You said: \"{w}\". Better: \"{r}\".", LANG) for w, r in fixes]
            elif fixes is not None:
                lines.append(Line("You did really well: I didn't hear any real mistakes.", LANG))
        lines.append(Line("Thanks for practising with me!", LANG))
        lines.append("Torniamo all'italiano.")
        return lines

    def bye(self) -> list[str]:
        return ["Va bene, chiudiamo la pratica d'inglese."]

    def reminder(self) -> str:
        return "Stiamo facendo pratica d'inglese: parlami pure in inglese, oppure dimmi «stop practice» per finire."

    def note(self) -> str:
        return "(Abbiamo fatto pratica di inglese a voce.)"
