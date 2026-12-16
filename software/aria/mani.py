"""Le mani di Aria (0.5, correzione 4): clicca, scrive, preme tasti, scorre, e fa piu' cose in fila nelle app del Mac. La frase l'ha gia' divisa in mosse
intent_mani.py; qui si fanno una dopo l'altra, con mouse e tastiera veri (software/helpers/aria_ax.swift).

Regole:
  - parte solo da una frase detta dall'utente (mai dal chatbot, mai da un testo letto sullo schermo) e fa solo quello che c'e' nella frase;
  - prima di ogni mossa ricontrolla che davanti ci sia ancora l'app giusta; alla prima cosa che non torna si ferma e dice quale;
  - se l'utente riprende il mouse o la tastiera (o preme Esc, o dice «stop»), si ferma subito;
  - mai nei campi delle password, nel Terminale, nelle app delle password, nelle finestre di sistema e nei pannelli della privacy (lo impedisce anche il
    programma che muove il mouse, non solo questo file);
  - quello che non si puo' riprendere (inviare, comprare, pagare, eliminare, pubblicare) parte solo dopo un «sì» pieno (confirm.py);
  - i nomi letti nelle app servono solo a confrontare: non si dicono, non finiscono nella conversazione ne' nel registro. Nel registro va «clicca, scrive»,
    non cosa.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import sys
import time
from dataclasses import dataclass, field

from . import bersagli as B
from . import confirm as C
from . import i18n
from . import intent_mani as IM
from .macos import MacError, helper_blocked, is_folder, search_url, site_url
from .screen import AX_HELPER, POINTER_HELPER, _reset_permission
from .textutil import ToolCall, normalize, strip_think

log = logging.getLogger("aria.mani")

PASS = "@PASSA"                                            # (gli stessi di powers.py e macplus.py)
CONFIRM = "@CONFERMA"
ASK = "@CHIEDI"
STRUMENTI = {"MANI", "MANI_OK", "MANI_SCELTA", "MANI_TESTO"}
LIMITE_S = 240.0                                           # un lavoro intero, al massimo
STREAM_LIMIT = 64 * 1024 * 1024
PANNELLO = "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility"

_BROWSER = ["Safari", "Google Chrome", "Firefox", "Microsoft Edge", "Arc", "Brave Browser", "Opera", "Vivaldi", "Orion", "DuckDuckGo", "Zen", "Chromium", "Comet", "Dia", "ChatGPT Atlas", "Safari Technology Preview"]
_BID_BROWSER = re.compile(r"safari|chrom|firefox|edgemac|thebrowser|brave|opera|vivaldi|orion|duckduckgo|zen-browser|comet|atlas", re.I)
_CHAT = re.compile(r"whatsapp|mobilesms|com\.apple\.ichat|telegram|slack|com\.microsoft\.teams|discord|com\.facebook\.archon|signal|skype|zoom\.xos|naver\.line|viber|beeper|wechat|xinwechat", re.I)
_POSTA = re.compile(r"com\.apple\.mail$|microsoft\.outlook|smartemail|sparkdesktop|superhuman|airmail|mimestream|thunderbird", re.I)
_CHAT_WEB = re.compile(r"whatsapp|telegram|messenger|instagram|slack|discord|microsoft teams|google chat|facebook|linkedin|\bchat\b", re.I)
_NON_CHAT = re.compile(r"chatgpt|claude|gemini|copilot|perplexity|mistral", re.I)
_FOGLI = {"notes", "textedit", "pages", "microsoft word", "word", "bear", "obsidian", "ulysses", "ia writer", "reminders", "stickies", "craft", "numbers", "microsoft excel", "keynote", "microsoft powerpoint", "libreoffice"}
_MODELLI = {"pages", "numbers", "keynote"}                 # all'inizio chiedono un modello: Invio prende quello vuoto
# etichette che fanno qualcosa che non si riprende: prima un «sì»
_DELICATI = re.compile(r"\b(?:invia|inoltra|spedisci|manda|send|submit|elimina|eliminare|delete|cancella|erase|svuota|empty|acquista|compra|ordina(?! per)|effettua l ordine|buy|purchase|place (?:your )?order|checkout|"
                       r"paga|pagamento|pay|pubblica|publish|post|tweet|twitta|disinstalla|uninstall|formatta|inizializza|abbonati|subscribe|firma|sign(?! in| up)|bonifico|trasferisci|transfer|disdici|reset|ripristina)\b")
_CARTELLE = {"downloads": "~/Downloads", "desktop": "~/Desktop", "documents": "~/Documents", "pictures": "~/Pictures", "movies": "~/Movies", "applications": "/Applications", "home": "~"}


# =================================================================================================== il programma che muove mouse e tastiera
class Hands:
    """aria_ax.swift in un processo suo: una riga JSON, una riga di risposta. Se il lavoro viene annullato («stop») il comando in corso si interrompe con una riga
    «!» e si aspetta che abbia lasciato tasti e mouse; solo se non risponde si chiude il processo."""

    def __init__(self, helper: str | None = None):
        self.helper = helper or os.environ.get("ARIA_AX") or AX_HELPER
        self.proc: asyncio.subprocess.Process | None = None
        self.lock = asyncio.Lock()

    def available(self) -> bool:
        return os.path.exists(self.helper)

    async def _start(self) -> None:
        if self.proc and self.proc.returncode is None:
            return
        if helper_blocked([self.helper]):
            raise RuntimeError("(prova) programma vero bloccato")
        self.proc = await asyncio.create_subprocess_exec(self.helper, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL, limit=STREAM_LIMIT)
        line = await asyncio.wait_for(self.proc.stdout.readline(), 15)
        if line.decode("utf-8", "ignore").strip() != "READY":
            self.close()
            raise RuntimeError("il programma delle mani non parte")

    async def ask(self, fai: str, entro: float = 12.0, **q) -> dict:
        async with self.lock:
            await self._start()
            p = self.proc
            p.stdin.write((json.dumps({"fai": fai, **q}, ensure_ascii=False) + "\n").encode())
            risposta = asyncio.ensure_future(p.stdout.readline())
            try:
                await p.stdin.drain()
                line = await asyncio.wait_for(asyncio.shield(risposta), entro)
            except BaseException as e:                                         # anche CancelledError: prima si lasciano mouse e tasti, poi si esce
                molla = asyncio.ensure_future(self._molla(p, risposta))
                try:
                    await asyncio.shield(molla)
                except asyncio.CancelledError:
                    self.close()
                    raise
                if isinstance(e, (asyncio.TimeoutError, ConnectionError)):
                    return {"ok": False, "why": "fallito"}
                raise
        if not line:
            self.close()
            return {"ok": False, "why": "fallito"}
        try:
            return json.loads(line.decode("utf-8", "ignore"))
        except ValueError:
            return {"ok": False, "why": "fallito"}

    async def _molla(self, p, risposta) -> None:
        try:
            p.stdin.write(b"!\n")
            await p.stdin.drain()
            await asyncio.wait_for(asyncio.shield(risposta), 2.5)
        except Exception:                                                      # noqa: BLE001
            self.close()

    def close(self) -> None:
        if self.proc and self.proc.returncode is None:
            self.proc.kill()
        self.proc = None


class Basta(Exception):
    """Il lavoro finisce qui. `frase` = cosa dice Aria: il motivo, oppure una domanda gia' pronta (@CONFERMA|… / @CHIEDI|…)."""

    def __init__(self, frase: str, domanda: bool = False):
        super().__init__("basta")
        self.frase, self.domanda = frase, domanda


@dataclass
class Giro:
    """Un lavoro in corso."""
    mosse: list[dict]
    debole: bool = False                                   # una frase che poteva anche non essere un comando («scrivi ciao»): se non c'e' niente da fare, ne parla il chatbot
    k: int = 0                                             # la mossa che sta facendo
    ora: dict = field(default_factory=dict)                # l'app davanti (davanti)
    aperta: str = ""                                       # l'app appena aperta da questo lavoro: prima di scrivere serve un foglio nuovo
    cercato: str = ""                                      # «cerca Anna e scrivi…»: prima di scrivere si apre il risultato
    scritto: str = ""                                      # l'ultimo testo scritto (parole dell'utente), per la domanda prima di inviare
    cartella: str = ""                                     # la cartella aperta nel Finder da questo lavoro
    navigato: bool = False                                 # la mossa di prima ha aperto o cambiato pagina: quello che serve puo' metterci un attimo a comparire
    scelto: dict | None = None                             # la risposta a «quale?»
    si: bool = False                                       # questa mossa ha gia' avuto il «sì»
    detti: list[str] = field(default_factory=list)         # le risposte degli altri strumenti («Metto la musica.»)
    avvisi: list[str] = field(default_factory=list)
    pid: int = 0                                           # l'app che c'era quando ha fatto la domanda

    @property
    def mossa(self) -> dict:
        return self.mosse[self.k] if self.k < len(self.mosse) else {}

    @property
    def alla_lettera(self) -> bool:
        """«scrivi ciao sono Luca»: parole da copiare, non una richiesta al chatbot. Se non c'e' dove scriverle, va detto."""
        return bool(self.mossa.get("l"))

    @property
    def dopo(self) -> dict:
        return self.mosse[self.k + 1] if self.k + 1 < len(self.mosse) else {}

    @property
    def bid(self) -> str:
        return str(self.ora.get("bid", ""))

    @property
    def browser(self) -> bool:
        return bool(_BID_BROWSER.search(self.bid))


def _pick(*coppie: tuple[str, str]) -> str:
    import random
    return i18n.pick(*random.choice(coppie))


def _cit(x: str, n: int = 60) -> str:
    """Le parole dell'utente tra virgolette (mai quelle lette nell'app)."""
    x = " ".join(str(x).split())
    x = x if len(x) <= n else x[:n].rsplit(" ", 1)[0] + "…"
    return f"\"{x}\"" if i18n.is_en() else f"«{x}»"


def _indirizzo(x: str) -> str:
    """«mario punto rossi chiocciola gmail punto com» -> «mario.rossi@gmail.com»; un numero detto a pezzi -> tutto attaccato."""
    t = re.sub(r"\s*\b(?:chiocciola|at)\b\s*", "@", x.strip(), flags=re.I)
    if "@" in t:
        t = re.sub(r"\s*\b(?:punto|dot)\b\s*", ".", t, flags=re.I)
        t = re.sub(r"\s*\b(?:trattino basso|underscore)\b\s*", "_", t, flags=re.I)
        t = re.sub(r"\s*\b(?:trattino|dash)\b\s*", "-", t, flags=re.I)
        return re.sub(r"\s+", "", t).strip(".,").lower()
    return re.sub(r"\s+", "", x) if re.fullmatch(r"[\d\s+]{5,}", x.strip()) else x


# =================================================================================================== lo strumento
class HandsTools:
    """Mixin di Tools: usa self.cfg, self._on, self._mac, self._blocking, self._prog, self.confirms, self.generate, self.run (vedi tools.py, powers.py, macplus.py)."""

    TOOLS = {"MANI": "_mani", "MANI_OK": "_mani_ok", "MANI_SCELTA": "_mani_scelta", "MANI_TESTO": "_mani_testo"}
    hands = None                                                              # Hands (si crea alla prima richiesta)
    _mani_chiesto = -1e9                                                      # quando ha chiesto l'ultima volta il permesso
    _mani_numeri: tuple[float, int, list[dict]] | None = None                 # (quando, app, elementi) dopo «mostra i numeri»
    _mani_segni = None                                                        # il programma che li disegna
    mani_ultime: list[dict] | None = None                                     # le mosse dell'ultimo lavoro, se e' partito: «ancora», «più giù»… (conversation.py)
    mani_attesa = 1.0                                                         # le prove la abbassano: moltiplica le attese

    def _hands(self) -> Hands:
        if self.hands is None:
            self.hands = Hands((self.cfg.get("screen") or {}).get("ax_helper"))
        return self.hands

    async def hands_hello(self) -> dict | None:
        """Alla partenza: ha il permesso? e come si accorge che l'utente riprende il mouse? (una riga nel registro, senza chiedere niente a nessuno)"""
        if sys.platform != "darwin" or not self._on("press_type") or not self._hands().available():
            return None
        try:
            c = await self._hands().ask("ciao", 8)
        except Exception as e:                                                # noqa: BLE001
            log.info("mani: il programma non risponde (%s)", str(e)[:80])
            return None
        log.info("mani: permesso Accessibilita' %s, si accorge dell'utente: %s", "si" if c.get("ax") else "NO", c.get("ascolto"))
        if not c.get("ax"):
            self._hands().close()                                             # un permesso dato dopo lo vede solo un processo nuovo
        return c

    # ------------------------------------------------------------------------------------------ da dove si entra
    async def _mani(self, arg: str) -> str:
        mosse = IM.mosse_di(arg)
        se = mosse[0].get("se") if len(mosse) == 1 else None                  # «torna indietro»: se davanti non c'e' una pagina, vale il comando di prima (la canzone)
        out = await self._mani_entra(mosse, IM.debole(arg))
        return await self.run(ToolCall(*se)) if se and out == PASS else out

    async def _mani_entra(self, mosse: list[dict], debole: bool) -> str:
        self.mani_ultime = None
        if not mosse:
            return PASS
        if sys.platform != "darwin":
            return PASS if debole else i18n.pick("Cliccare e scrivere al posto tuo lo so fare solo sul Mac.", "I can only click and type for you on the Mac.")
        if not self._on("press_type"):
            return PASS if debole else i18n.pick("Cliccare e scrivere nelle app è spento: puoi accenderlo nelle Impostazioni di Aria, sotto «Poteri».",
                                                 "Clicking and typing in apps is off: you can switch it on in Aria's Settings, under \"Powers\".")
        if mosse[0].get("q") == "scrivi":                                     # un comando di sicuro, ma non si capisce quale (intent_mani.quasi)
            return i18n.pick("Non ho capito bene cosa scrivere, o dove: non ho scritto niente. Clicca nel campo e dimmi «scrivi qui», seguito dal testo.",
                             "I didn't quite get what to type, or where: I haven't typed anything. Click in the field and say \"type here\", followed by the text.")
        if mosse[0].get("q") == "clicca":
            return i18n.pick("Non ho capito cosa devo cliccare, quindi non ho cliccato niente. Dimmi il nome che vedi, per esempio «clicca su Salva», oppure «mostra i numeri».",
                             "I didn't get what to click, so I haven't clicked anything. Tell me the name you see, for example \"click Save\", or \"show the numbers\".")
        ignoto = next((m.get("x", "") for m in mosse if m["f"] == "?"), None)
        if ignoto is not None:                                                # meta' lavoro e' peggio di niente: non comincia
            return i18n.pick(f"Ho capito quasi tutto, ma non {_cit(ignoto)}: dimmelo in un altro modo e lo faccio. Per ora non ho toccato niente.",
                             f"I got most of it, but not {_cit(ignoto)}: say it another way and I'll do it. I haven't touched anything yet.")
        return await self._mani_vai(Giro(mosse, debole))

    async def _mani_ok(self, token: str) -> str:
        g = self.confirms.take("MANI_OK", token)
        if g is None:
            return C.expired()
        g.si = True
        return await self._mani_vai(g)

    async def _mani_scelta(self, arg: str) -> str:
        """La risposta a «Quale?»: «il due», «il secondo», «quello in alto», «l'ultimo»."""
        token, _, detto = arg.partition("|")
        self._segni_via()
        dati = self.confirms.take("MANI_SCELTA", token)
        if dati is None:
            return C.expired()
        g, tra = dati
        e = self._quale(detto, tra, g.ora.get("f"))
        if e is None:
            altro = IM.parse(detto, None)
            if altro is not None and not re.search(r"\b(?:quello|quella|that|one)\b", normalize(detto)):
                return await self._mani_vai(Giro(altro[0]))                   # ha cambiato idea: un altro comando
            return i18n.pick("Non ho capito quale, quindi non ho cliccato niente. Se vuoi, ridimmelo e poi scegli con il numero.",
                             "I didn't get which one, so I didn't click anything. Ask me again and pick it by number.")
        g.scelto = e
        return await self._mani_vai(g)

    async def _mani_testo(self, arg: str) -> str:
        """«inserisci la mia email nel campo email» -> «Qual è?» -> la risposta."""
        token, _, detto = arg.partition("|")
        g = self.confirms.take("MANI_TESTO", token)
        if g is None:
            return C.expired()
        detto, mio = detto.strip(), str(g.mossa.get("mio", ""))
        if mio:
            g.mosse[g.k] = {**g.mossa, "x": _indirizzo(detto) if re.search(r"mail|telefono|cellulare|numero|phone|number|cap\b|zip", mio) else detto, "mio": ""}
            return await self._mani_vai(g)
        nuove = IM.risposta(detto, g.mossa)
        if nuove is None:
            return i18n.pick("Non ho capito su cosa, quindi non ho cliccato niente. Dimmi il nome che vedi, per esempio «clicca su Salva», oppure «mostra i numeri».",
                             "I didn't get what to click, so I haven't clicked anything. Tell me the name you see, for example \"click Save\", or \"show the numbers\".")
        g.mosse[g.k:g.k + 1] = nuove                                           # («… e premi invio»: la risposta puo' portare altre mosse)
        return await self._mani_vai(g)

    @staticmethod
    def _quale(detto: str, tra: list[dict], finestra: list[float] | None) -> dict | None:
        t = normalize(re.sub(r"(?i)\b(?:clicca(?:mi)?|premi|apri|scegli|click|press|open|pick|choose|su|sul|sulla|on|il|lo|la|the|numero|number|quello|quella|one)\b", " ", detto))
        n = B.ordinale(t)[0]
        if n and abs(n) <= len(tra):
            return tra[n - 1 if n > 0 else n]
        for lg in ("it", "en"):
            w = [x for x in t.split() if x.isdigit() or x in IM._NUM[lg]]
            if len(w) == 1 and len(t.split()) <= 2:
                k = int(w[0]) if w[0].isdigit() else IM._NUM[lg][w[0]]
                return tra[k - 1] if 1 <= k <= len(tra) else None
        if re.search(r"\b(?:alto|basso|destra|sinistra|centro|mezzo|top|bottom|left|right|middle|center)\b", t):
            return min(tra, key=lambda e: B._verso(t, e, finestra))
        return None

    # ------------------------------------------------------------------------------------------ il lavoro
    async def _mani_vai(self, g: Giro) -> str:
        h = self._hands()
        if not h.available():
            return i18n.pick("Manca il programma che usa l'Accessibilità: rilancia l'installazione di Aria.", "The Accessibility helper is missing: reinstall Aria.")
        t0 = time.monotonic()
        d = await h.ask("inizio", attento=len(g.mosse) - g.k > 1)
        if not d.get("ok"):
            if d.get("why") == "perm":
                return await self._mani_permesso(g)
            return PASS if g.debole and not g.alla_lettera else self._perche(d, g)
        if g.pid and d.get("pid") != g.pid:                                   # tra la domanda e il «sì» davanti e' comparsa un'altra app
            await h.ask("fine", 4)
            return i18n.pick("Nel frattempo è cambiata l'app davanti, quindi mi fermo: se ti serve ancora, ridimmelo.", "The app in front changed in the meantime, so I'm stopping: ask me again if you still need it.")
        g.ora, g.pid = d, 0
        self.mani_ultime = g.mosse
        if len(g.mosse) - g.k > 1 and d.get("ascolto") == "no":               # piu' mosse di fila solo se, quando tocchi il mouse, se ne accorge e si ferma
            await h.ask("fine", 4)
            return i18n.pick("Più cose di fila non le faccio, perché adesso non riesco ad accorgermi se riprendi il mouse: chiedimele una alla volta.", "I won't do several steps in a row, because right now I can't tell if you take the mouse back: ask me for them one at a time.")
        basta: Basta | None = None
        fatte = 0
        try:
            while g.k < len(g.mosse):
                if time.monotonic() - t0 > LIMITE_S:
                    raise Basta(i18n.pick("Ci sto mettendo troppo: mi fermo qui.", "This is taking too long: I'm stopping here."))
                m = g.mossa
                if len(g.mosse) > 1:
                    self._prog(IM.dillo(m), g.k / len(g.mosse), (g.k + 1) / len(g.mosse), 4)
                t1 = time.monotonic()
                await getattr(self, "_m_" + m["f"])(h, g, m)
                log.info("mani: %d/%d %s fatto in %.1f s", g.k + 1, len(g.mosse), m["f"], time.monotonic() - t1)
                g.si, g.scelto = False, None
                g.k += 1
                fatte += 1
        except (Basta, MacError) as e:
            basta = e if isinstance(e, Basta) else Basta(str(e))
            log.info("mani: %d/%d %s %s", g.k + 1, len(g.mosse), g.mossa.get("f"), "chiede" if basta.domanda else "si ferma")
        finally:
            fine = asyncio.ensure_future(h.ask("fine", 4))                    # anche se e' stato annullato: si smette sempre di ascoltare mouse e tastiera
            try:
                f = await asyncio.shield(fine)
            except asyncio.CancelledError:
                raise
            except Exception:                                                 # noqa: BLE001
                f = {}
        if basta is not None and basta.domanda:
            g.pid = int(g.ora.get("pid") or 0)
            return basta.frase
        if f.get("preso"):
            return self._preso(g)
        if basta is not None:
            if basta.frase == PASS:
                return PASS
            prima = ""
            if g.k > 0:
                prima = i18n.pick("Ho fatto il primo passo, poi mi sono fermata. " if g.k == 1 else f"Ho fatto i primi {g.k} passi, poi mi sono fermata. ",
                                  "I did the first step, then stopped. " if g.k == 1 else f"I did the first {g.k} steps, then stopped. ")
            return " ".join([*g.detti, prima + basta.frase]).strip()
        return " ".join([*g.detti, *(g.avvisi or [self._fatto(g, fatte)])]).strip()

    def _fatto(self, g: Giro, fatte: int) -> str:
        if g.detti and all(m["f"] in ("fai", "apri", "sito") for m in g.mosse):
            return ""
        if len(g.mosse) > 1:
            return _pick(("Fatto.", "Done."), ("Ecco fatto.", "All done."), ("Fatto tutto.", "That's all done."))
        f = g.mosse[0]["f"] if g.mosse else ""
        if f in ("scrivi", "componi"):
            return _pick(("Scritto.", "Typed."), ("Ecco, l'ho scritto.", "There, I typed it."))
        if f == "clicca":
            return _pick(("Cliccato.", "Clicked."), ("Fatto.", "Done."))
        if f == "web" or f == "sito":
            return i18n.pick("Ecco la pagina.", "Here's the page.")
        return _pick(("Fatto.", "Done."), ("Ecco.", "There."))

    def _preso(self, g: Giro) -> str:
        return i18n.pick("Hai ripreso tu il comando, quindi mi fermo qui." + (f" Ero al passo {g.k + 1} di {len(g.mosse)}." if len(g.mosse) > 1 and g.k < len(g.mosse) else ""),
                         "You took over, so I'm stopping here." + (f" I was at step {g.k + 1} of {len(g.mosse)}." if len(g.mosse) > 1 and g.k < len(g.mosse) else ""))

    def _perche(self, d: dict, g: Giro) -> str:
        """Perche' una mossa non e' riuscita, detto con parole normali (solo parole dell'utente)."""
        why, m = d.get("why"), g.mossa
        x = _cit(m.get("x", ""), 40) if m.get("x") and str(m["x"])[:1] not in "@#" and m["f"] in ("clicca", "apri_el", "trascina") else ""
        it, en = {
            "vietata": ("Qui non clicco e non scrivo: è una delle finestre protette, come il Terminale, le password o i permessi del Mac. Fallo tu.",
                        "I don't click or type here: this is one of the protected windows, like the Terminal, passwords or the Mac's permissions. Please do it yourself."),
            "password": ("È un campo per password: quello compilalo tu.", "That's a password field: please fill it in yourself."),
            "cambiata": ("Davanti è comparsa un'altra app, quindi non vado avanti.", "Another app came to the front, so I'm not going on."),
            "utente": ("Hai ripreso tu il comando, quindi mi fermo qui.", "You took over, so I'm stopping here."),
            "coperto": (f"{x or 'Quello che devo cliccare'} è coperto da un'altra finestra: spostala e ridimmelo.", f"{x or 'What I need to click'} is covered by another window: move it and ask me again."),
            "sparito": (f"{x or 'Quello che devo cliccare'} è cambiato proprio mentre lo cliccavo: ridimmelo.", f"{x or 'What I need to click'} changed just as I was clicking it: ask me again."),
            "spento": (f"{x or 'Quel pulsante'} adesso è disattivato: non si può premere.", f"{x or 'That button'} is disabled right now: it can't be pressed."),
            "fuori": (f"{x or 'Quello che devo cliccare'} è fuori dallo schermo e non riesco a raggiungerlo.", f"{x or 'What I need to click'} is off the screen and I can't reach it."),
            "nocampo": ("Non vedo un campo di testo attivo: clicca dove vuoi scrivere, oppure dimmi il campo, per esempio «scrivi ciao nel campo nome».",
                        "I don't see an active text field: click where you want to type, or tell me the field, for example \"type hello in the name field\"."),
            "fermo": ("Mi sono fermata.", "I stopped."),
        }.get(why, ("Non ci sono riuscita: riprova tra un momento.", "I couldn't do it: try again in a moment."))
        return i18n.pick(it, en)

    async def _si(self, risposta, g: Giro) -> dict:
        """Aspetta una risposta del programma: se non e' «ok», il lavoro finisce li'."""
        d = await risposta
        if not d.get("ok"):
            raise Basta(self._perche(d, g))
        return d

    async def _pausa(self, s: float) -> None:
        await asyncio.sleep(s * self.mani_attesa)

    # ------------------------------------------------------------------------------------------ il permesso
    async def _mani_permesso(self, g: Giro) -> str:
        """Senza «Accessibilità» non si puo' fare niente: lo chiede (per una frase che poteva anche essere una chiacchiera, al massimo una volta)."""
        ora = time.monotonic()
        ancora = ora - self._mani_chiesto < 3600
        self._hands().close()                                                 # (il permesso dato nel frattempo lo vede solo un processo nuovo)
        if g.debole and ancora and g.alla_lettera:                            # gia' chiesto: il pannello non si riapre ogni volta
            return i18n.pick("Per scriverlo mi serve il permesso «Accessibilità», che adesso manca: lo trovi nelle mie Impostazioni, sotto «Poteri».", "To type it I need the \"Accessibility\" permission, which is missing: you'll find it in my Settings, under \"Powers\".")
        if g.debole and (ancora or g.mossa.get("se")):
            return PASS
        tolta = False if ancora else await self._reset_stale_entry("Accessibilita'", ".permesso-accessibilita", "_ax_reset_stamp", lambda bid: _reset_permission("Accessibility", bid))
        self._mani_chiesto = ora
        probe = self._ax_probe()
        try:
            await probe.permission(ask=True)                                  # macOS mostra la sua finestra e mette Aria nell'elenco
        except Exception as e:                                                # noqa: BLE001
            log.info("mani: non riesco a chiedere il permesso (%s)", str(e)[:80])
        probe.close()
        await self._apri_pannello()
        log.info("mani: manca il permesso Accessibilita' (voce vecchia %s)", "tolta" if tolta else "lasciata")
        if ancora:
            return i18n.pick("macOS dice che il permesso «Accessibilità» manca ancora. Nell'elenco che ti ho aperto seleziona Aria, toglila con il meno, poi ridimmi cosa devo fare: comparirà di nuovo e potrai accenderla.",
                             "macOS says the \"Accessibility\" permission is still missing. In the list I opened, select Aria, remove it with the minus button, then ask me again: it will show up again and you can switch it on.")
        return i18n.pick("Per cliccare e scrivere al posto tuo mi serve il permesso «Accessibilità»: ti ho aperto il pannello. Accendi Aria nell'elenco, torna alla tua app e ridimmelo.",
                         "To click and type for you I need the \"Accessibility\" permission: I've opened the panel. Switch Aria on in the list, go back to your app and ask me again.")

    async def _apri_pannello(self) -> None:
        try:
            if not helper_blocked(["/usr/bin/open", PANNELLO]):
                await asyncio.create_subprocess_exec("/usr/bin/open", PANNELLO, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
        except Exception as e:                                                # noqa: BLE001
            log.info("mani: non riesco ad aprire le Impostazioni di Sistema (%s)", str(e)[:80])

    # ------------------------------------------------------------------------------------------ app, siti, cartelle
    async def _segui(self, h: Hands, g: Giro, nomi: list[str], ms: int = 10000) -> dict:
        d = await h.ask("segui", ms / 1000 + 4, nomi=nomi, ms=ms)
        if d.get("ok"):
            g.ora = d
        return d

    async def _m_apri(self, h: Hands, g: Giro, m: dict) -> None:
        if not self._on("apps"):
            raise Basta(i18n.pick("Aprire le app è spento: puoi accenderlo nelle Impostazioni di Aria, sotto «Poteri».", "Opening apps is off: you can switch it on in Aria's Settings, under \"Powers\"."))
        x = m["x"]
        mac = self._mac()
        app = await self._blocking(mac.resolve_app, x)
        if app is None and m.get("boh") and g.k > 0:                          # «apri WhatsApp e apri Famiglia»: non e' un'app, e' una cosa dentro l'app
            return await self._m_apri_el(h, g, {"f": "apri_el", "x": x})
        if app is None and site_url(x):
            return await self._m_sito(h, g, {"f": "sito", "x": x})
        if app is None:
            raise Basta(i18n.pick(f"Non trovo un'app che si chiami {_cit(x)}.", f"I can't find an app called {_cit(x)}."))
        await self._blocking(mac.open_app, app)
        d = await self._segui(h, g, [app, x], 12000)
        if d.get("why") == "cambiata":
            raise Basta(i18n.pick(f"Ho aperto {app}, ma non è ancora pronta: quando la vedi, ridimmi il resto.", f"I opened {app}, but it isn't ready yet: once you see it, tell me the rest again."))
        await self._si(_gia(d), g)
        g.aperta, g.cercato, g.cartella, g.navigato = app, "", "", True

    async def _m_sito(self, h: Hands, g: Giro, m: dict) -> None:
        url = site_url(m["x"]) or search_url("google", m["x"] + i18n.pick(" sito ufficiale", " official website"))
        await self._vai_url(h, g, url, m.get("a", ""))

    async def _m_web(self, h: Hands, g: Giro, m: dict) -> None:
        url = search_url(m.get("e", "google"), m["x"])
        if not url:
            raise Basta(i18n.pick("Non so cercare lì.", "I can't search there."))
        await self._vai_url(h, g, url, m.get("a", ""))

    async def _vai_url(self, h: Hands, g: Giro, url: str, app: str) -> None:
        if not self._on("apps"):
            raise Basta(i18n.pick("Aprire i siti è spento: puoi accenderlo nelle Impostazioni di Aria, sotto «Poteri».", "Opening websites is off: you can switch it on in Aria's Settings, under \"Powers\"."))
        mac = self._mac()
        nome = await self._blocking(mac.resolve_app, app) if app and normalize(app) not in ("browser", "internet", "web browser") else None
        await self._blocking(*((mac.open_url_in, url, nome) if nome else (mac.open_url, url)))
        d = await self._segui(h, g, [nome] if nome else _BROWSER, 10000)
        if not d.get("ok") and d.get("why") == "cambiata":
            d = await self._segui(h, g, [], 1500)                             # un browser che non conosco: va bene quello che si e' aperto
        await self._si(_gia(d), g)
        if len(g.mosse) > 1:
            await self._si(h.ask("pagina", 20, ms=14000), g)
        g.aperta, g.cercato, g.cartella, g.navigato = "", "", "", True

    async def _m_cartella(self, h: Hands, g: Giro, m: dict) -> None:
        path = os.path.expanduser(_CARTELLE.get(m["x"], "~"))
        await self._blocking(self._mac().open_folder, path)
        await self._si(self._segui(h, g, ["Finder"], 8000), g)
        g.aperta, g.cartella, g.navigato = "", path, True

    # ------------------------------------------------------------------------------------------ trovare e cliccare
    async def _elementi(self, h: Hands, g: Giro, menu: bool = True, dock: bool = False, solo_menu: bool = False) -> list[dict]:
        """Quello che c'e' adesso nell'app davanti (nella finestra, e se serve nei menu in alto e nel Dock)."""
        r = await self._si(h.ask("elenco", 10, menu=menu, dock=dock, scrivania=g.bid == "com.apple.finder", ms=2500, **({"soltanto": "menu"} if solo_menu else {})), g)
        return r.get("elementi", [])

    async def _per(self, h: Hands, g: Giro, m: dict) -> list[dict]:
        d = str(m.get("d", ""))
        return await self._elementi(h, g, menu=d != "dock", dock=d == "dock", solo_menu=d.startswith("menu"))

    async def _trova(self, h: Hands, g: Giro, m: dict, attesa: float | None = None) -> dict:
        """L'elemento da cliccare, aspettandolo un po' se la pagina o la finestra si sta ancora aprendo. Se sono in due con lo stesso nome chiede quale."""
        if g.scelto is not None:
            if "xy" in g.scelto:                                               # una scritta letta con l'OCR: vale se la finestra e' rimasta dov'era
                e = g.scelto if g.scelto.get("fin") == g.ora.get("f") else None
            else:
                e = B.lo_stesso(await self._per(h, g, m), g.scelto)
            if e is None:
                raise Basta(i18n.pick("Nel frattempo la finestra è cambiata e non lo trovo più: ridimmelo.", "The window changed in the meantime and I can't find it any more: ask me again."))
            return e
        x = str(m["x"])
        if x.startswith("#"):
            return await self._numero(h, g, m, int(x[1:] or 0))
        fine = time.monotonic() + (attesa if attesa is not None else 7.0 if g.navigato else 2.5 if g.k > 0 else 0.8) * self.mani_attesa
        while True:
            c, spento = B.trova(await self._per(h, g, m), m, g.ora.get("f"))
            if c or time.monotonic() > fine:
                break
            await self._pausa(0.4)
        if len(c) == 1:
            return c[0]
        if len(c) > 1:
            await self._chiedi_quale(g, c[:9])
        if spento:
            raise Basta(self._perche({"why": "spento"}, g))
        e = await self._a_occhio(h, g, m)
        if e is not None:
            return e
        raise Basta(self._non_vedo(g, m))

    def _non_vedo(self, g: Giro, m: dict) -> str:
        x = str(m["x"])
        if m.get("o"):
            return i18n.pick(f"Non trovo {_cit(x)} in quello che c'è davanti. Dimmi il nome, oppure «mostra i numeri» e scegli tu.",
                             f"I can't find {_cit(x)} in what's in front. Tell me its name, or say \"show the numbers\" and pick one.")
        s = i18n.pick(f"Non vedo {_cit(x)} nella finestra davanti.", f"I don't see {_cit(x)} in the front window.")
        return s + i18n.pick(" Se è un'icona senza nome, dimmi «mostra i numeri» e scegli il numero.", " If it's an icon without a name, say \"show the numbers\" and pick its number.")

    async def _chiedi_quale(self, g: Giro, c: list[dict]) -> None:
        g.pid = int(g.ora.get("pid") or 0)
        await self._segna(c, 25)
        tok = self.confirms.issue("MANI_SCELTA", (g, c))
        n = i18n.pick({2: "due", 3: "tre", 4: "quattro", 5: "cinque"}.get(len(c), str(len(c))), {2: "two", 3: "three", 4: "four", 5: "five"}.get(len(c), str(len(c))))
        raise Basta(f"{ASK}|MANI_SCELTA|{tok}|" + i18n.pick(f"Ne vedo {n} uguali e ci ho messo i numeri: quale?", f"I see {n} that match and I've numbered them: which one?"), domanda=True)

    async def _m_clicca(self, h: Hands, g: Giro, m: dict) -> None:
        if not m["x"] and not (m.get("o") or m.get("k") or m.get("d")):        # «clicca su…», e poi una pausa troppo lunga
            raise Basta(f"{ASK}|MANI_TESTO|{self.confirms.issue('MANI_TESTO', g)}|" + i18n.pick("Su cosa clicco?", "What should I click?"), domanda=True)
        if m["x"] == "@qui":
            await self._si(h.ask("clic", 8, qui=True, n=int(m.get("n", 1)), **({"b": "destro"} if m.get("b") else {})), g)
            return await self._assesta(h, g, None)
        if m.get("k") == "campo" and m["x"] == "@url":
            await self._si(h.ask("tasti", 6, combo="cmd+l"), g)
            return
        try:
            e = await self._trova(h, g, m)
        except Basta as b:
            if b.domanda or not await self._forse_app(h, g, m):
                if m.get("forse") and g.debole and not b.domanda:              # «scegli rosso»: se non c'e' niente che si chiama cosi', non era un comando
                    raise Basta(PASS) from None
                raise
            return
        await self._premi_questo(h, g, m, e)

    async def _forse_app(self, h: Hands, g: Giro, m: dict) -> bool:
        """«clicca sull'icona di WhatsApp»: se nella finestra non c'e' ma e' un'app installata, la apre."""
        if m.get("o") or str(m["x"])[:1] in "@#" or m.get("k") not in (None, "", "icona") or int(m.get("n", 1)) > 2 or m.get("b"):
            return False
        if m.get("k") != "icona" and m.get("d") != "dock" and IM._noto(m["x"]) != "app":
            return False
        if await self._blocking(self._mac().resolve_app, m["x"]) is None:
            return False
        await self._m_apri(h, g, {"f": "apri", "x": m["x"]})
        return True

    async def _premi_questo(self, h: Hands, g: Giro, m: dict, e: dict) -> None:
        detto = normalize(m["x"])
        lungo = 26 if e["r"] == "AXStaticText" else 60                         # (una scritta corta in una pagina e' spesso un pulsante: «Compra ora»)
        delicato = any(_DELICATI.search(normalize(t)) for t in e.get("t", [])[:3] if len(t) <= lungo) and e["r"] not in B.RUOLI_CAMPO | B.RIGHE | {"AXHeading", "AXDockItem"} and m.get("b") != "destro"
        if delicato and not g.si:
            self._chiedi_si(g, i18n.pick(f"Clicco {_cit(m['x'], 40)}?" if _DELICATI.search(detto) else f"Clicco {_cit(m['x'], 40)}? Poi non si torna indietro.",
                                         f"Shall I click {_cit(m['x'], 40)}?" if _DELICATI.search(detto) else f"Shall I click {_cit(m['x'], 40)}? There's no going back after that one."))
        if m.get("k") == "casella" and m.get("forse") and e.get("v") == 1:     # «spunta Ricordami»: e' gia' spuntata
            g.avvisi.append(i18n.pick("Era già spuntata.", "It was already ticked."))
            return
        q = {"n": int(m.get("n", 1)), **({"b": "destro"} if m.get("b") else {})}
        prima = g.ora
        d = await (h.ask("clic", 8, x=e["xy"][0], y=e["xy"][1], **q) if "xy" in e else h.ask("clic", 8, i=e["i"], **q))
        if not d.get("ok") and d.get("why") in ("sparito", "fuori") and "xy" not in e and g.scelto is None:             # la finestra si e' mossa proprio adesso: una volta si riprova
            e = await self._trova(h, g, m, 1.5)
            d = await h.ask("clic", 8, **({"x": e["xy"][0], "y": e["xy"][1]} if "xy" in e else {"i": e["i"]}), **q)
        await self._si(_gia(d), g)
        g.cercato, g.aperta = "", ""                                           # ha scelto lui dove andare
        await self._assesta(h, g, e, prima)

    async def _assesta(self, h: Hands, g: Giro, e: dict | None, prima: dict | None = None) -> None:
        """Dopo un clic: se c'e' altro da fare, aspetta che finestra e pagina siano ferme."""
        if g.k + 1 >= len(g.mosse):
            return
        await self._pausa(0.25)
        d = await self._segui(h, g, [], 3000)
        if d.get("why") == "utente":
            raise Basta(self._perche(d, g))
        if e is not None and e.get("web") and (e["r"] == "AXLink" or (prima or {}).get("win") != g.ora.get("win")):
            await self._si(h.ask("pagina", 14, ms=9000), g)
            g.navigato = True

    async def _m_apri_el(self, h: Hands, g: Giro, m: dict) -> None:
        """«apri la cartella Foto», «apri la chat di Sara», «apri il primo file»."""
        finder = g.bid == "com.apple.finder"
        if finder and not m.get("o"):
            cartella = g.cartella or _da_file(str(g.ora.get("doc", "")))
            p = await self._blocking(_nel_disco, cartella, m["x"], m.get("t", "")) if cartella else None
            if p is not None:
                mac = self._mac()
                g.cartella = p if is_folder(p) else ""
                await self._blocking(*((mac.open_folder, p) if g.cartella else (mac.open_file, p)))
                await self._segui(h, g, ["Finder"] if g.cartella else [], 5000)
                g.navigato = True
                return
        e = await self._trova(h, g, m)
        await self._premi_questo(h, g, {**m, **({"n": 2} if finder else {})}, e)

    async def _m_trascina(self, h: Hands, g: Giro, m: dict) -> None:
        da = await self._trova(h, g, {"f": "clicca", "x": m["x"]})
        g.scelto = None
        el = await self._elementi(h, g, menu=False)
        a, _ = B.trova(el, {"x": m["y"]}, g.ora.get("f"))
        qui = B.lo_stesso(el, da)
        if not a or qui is None:
            raise Basta(self._non_vedo(g, {"x": m["y"]}))
        await self._si(h.ask("trascina", 10, i=qui["i"], j=a[0]["i"]), g)

    # ---------------------------------------------------------------- i numeri sullo schermo
    async def _m_numeri(self, h: Hands, g: Giro, m: dict) -> None:
        self._segni_via()
        if m["x"] == "no":
            self._mani_numeri = None
            return
        c = B.da_numerare(await self._elementi(h, g, menu=False))
        if not c:
            raise Basta(i18n.pick("Nella finestra davanti non vedo niente da numerare.", "I can't see anything to number in the front window."))
        if not await self._segna(c, 60):
            raise Basta(i18n.pick("Non riesco a disegnare i numeri sullo schermo.", "I can't draw the numbers on the screen."))
        self._mani_numeri = (time.monotonic(), int(g.ora.get("pid") or 0), c)
        g.avvisi.append(i18n.pick("Ecco i numeri: dimmi «clicca il sette», per esempio.", "Here are the numbers: say \"click number seven\", for example."))

    async def _numero(self, h: Hands, g: Giro, m: dict, n: int) -> dict:
        noti = self._mani_numeri
        if noti and time.monotonic() - noti[0] < 120 and noti[1] == int(g.ora.get("pid") or 0):
            if not 1 <= n <= len(noti[2]):
                raise Basta(i18n.pick(f"Il numero {n} non c'è: arrivano a {len(noti[2])}.", f"There's no number {n}: they go up to {len(noti[2])}."))
            self._segni_via()
            self._mani_numeri = None
            e = B.lo_stesso(await self._elementi(h, g, menu=False), noti[2][n - 1])
            if e is None:
                raise Basta(i18n.pick("La finestra è cambiata da quando ho messo i numeri: dimmi di nuovo «mostra i numeri».", "The window changed since I numbered it: say \"show the numbers\" again."))
            return {**e, "t": e.get("t") or []}
        el = await self._elementi(h, g, menu=False)                            # senza numeri sullo schermo: un pulsante che si chiama «7» (la calcolatrice, la pagina 2), o «sette»
        for nome in (str(n), *(w for lg in ("it", "en") for w, k in IM._NUM[lg].items() if k == n and w not in ("un", "una", "a", "an"))):
            c, _ = B.trova(el, {"x": nome}, g.ora.get("f"))
            if c:
                return c[0]
        raise Basta(i18n.pick(f"Non vedo un {n} da cliccare. Se vuoi i numeri sui pulsanti, dimmi «mostra i numeri».", f"I don't see a {n} to click. If you want numbers on the buttons, say \"show the numbers\"."))

    async def _segna(self, c: list[dict], secondi: int) -> bool:
        """Un numero accanto a ogni elemento (aria_pointer.swift): finestre che lasciano passare i clic."""
        self._segni_via()
        path = os.environ.get("ARIA_POINTER") or POINTER_HELPER
        if not os.path.exists(path) or helper_blocked([path]):
            return False
        try:
            self._mani_segni = await asyncio.create_subprocess_exec(path, "--seconds", str(secondi), "--numeri", *[",".join(f"{v:.1f}" for v in e["f"]) for e in c],
                                                                    stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
            asyncio.ensure_future(self._mani_segni.wait())
            return True
        except OSError as e:
            log.info("mani: non riesco a disegnare i numeri (%s)", str(e)[:80])
            return False

    def mani_lascia(self) -> None:
        """«Lascia stare» alla domanda «quale?»: via i numeri."""
        self._segni_via()

    def _segni_via(self) -> None:
        p, self._mani_segni = self._mani_segni, None
        if p is not None and p.returncode is None:
            try:
                p.terminate()
            except ProcessLookupError:
                pass

    # ---------------------------------------------------------------- quando l'app non dice come si chiamano le cose: si legge la finestra
    async def _a_occhio(self, h: Hands, g: Giro, m: dict) -> dict | None:
        """L'ultima possibilita': una foto della sola finestra davanti, letta con l'OCR del Mac (solo se «guardare lo schermo» e' acceso, in uno dei due modi; mai in modalita' privata)."""
        if self._screen_engine() is None or m.get("o") or m.get("d") or str(m["x"])[:1] in "@#" or (self.memory is not None and getattr(self.memory, "private", False)):
            return None
        from .screen import capture_window, locate
        ocr = self._ocr_helper()
        try:
            if not ocr.available() or not await ocr.permission():
                return None
            f = await h.ask("finestre", 4)
            w = next((w for w in f.get("finestre", []) if w["f"][2] > 120 and w["f"][3] > 80), None)
            if w is None:
                return None
            path = await capture_window(int(w["id"]))
            try:
                righe = await ocr.read(path)
            finally:
                try:
                    os.remove(path)
                except OSError:
                    pass
        except Exception as e:                                                # noqa: BLE001
            log.info("mani: lettura della finestra non riuscita (%s)", str(e)[:80])
            return None
        trovate = [(s, ln) for s, ln in locate(righe, m["x"]) if s >= 0.84]
        log.info("mani: a occhio, %d righe, %d corrispondenze", len(righe), len(trovate))
        if not trovate:
            return None
        pari = [ln for s, ln in trovate if s >= trovate[0][0] - 0.02]
        fx, fy, fw, fh = w["f"]
        c = [{"i": -1, "r": "AXStaticText", "t": [ln.t], "f": [fx + (ln.x - ln.w / 2) * fw, fy + (ln.y - ln.h / 2) * fh, ln.w * fw, ln.h * fh], "xy": [fx + ln.x * fw, fy + ln.y * fh]} for ln in pari]
        if len(c) > 1 and m.get("p"):
            return min(c, key=lambda e: B._verso(m["p"], e, g.ora.get("f")))
        if len(c) > 1:                                                        # due scritte uguali: non si clicca a caso, si chiede quale
            await self._chiedi_quale(g, [{**e, "fin": g.ora.get("f")} for e in c[:9]])
        delicato = _DELICATI.search(normalize(c[0]["t"][0]))
        if delicato and not g.si:
            self._chiedi_si(g, i18n.pick(f"Clicco {_cit(m['x'], 40)}?", f"Shall I click {_cit(m['x'], 40)}?"))
        return c[0]

    # ------------------------------------------------------------------------------------------ scrivere
    def _chiedi_si(self, g: Giro, domanda: str) -> None:
        raise Basta(f"{CONFIRM}|MANI_OK|{self.confirms.issue('MANI_OK', g)}|{domanda}", domanda=True)

    async def _pronta(self, h: Hands, g: Giro) -> None:
        """Prima di scrivere senza dire dove: se l'app l'ha appena aperta lei, serve un foglio nuovo; se ha appena cercato qualcuno, serve la sua chat."""
        if g.cercato:
            cosa, g.cercato = g.cercato, ""
            await self._apri_cercato(h, g, cosa)
        app = normalize(g.aperta)
        if not app:
            return
        g.aperta = ""
        if g.browser:
            await self._si(h.ask("tasti", 6, combo="cmd+l"), g)
            await self._pausa(0.15)
        elif app in _FOGLI:
            await self._foglio(h, g, app)

    async def _foglio(self, h: Hands, g: Giro, app: str) -> None:
        await self._si(h.ask("tasti", 6, combo="cmd+n"), g)
        await self._pausa(0.7)
        await self._segui(h, g, [], 3500)
        if app in _MODELLI and not (g.ora.get("campo") or {}).get("testo"):
            await self._si(h.ask("tasti", 6, combo="return"), g)
            await self._pausa(1.2)
            await self._segui(h, g, [], 4000)

    async def _apri_cercato(self, h: Hands, g: Giro, cosa: str) -> None:
        """«cerca Anna e scrivi…»: apre il primo risultato che si chiama cosi' (non il campo in cui l'ha appena cercata)."""
        fine = time.monotonic() + 3.5 * self.mani_attesa
        while True:
            el = [e for e in await self._elementi(h, g, menu=False) if e["r"] not in B.RUOLI_CAMPO]
            c = B.lettura([e for e in el if B.voto(e, cosa) >= 0.8 and not e.get("fuori")])
            c = [e for e in c if e["r"] in B.RIGHE | {"AXButton", "AXLink"}] or c
            if c or time.monotonic() > fine:
                break
            await self._pausa(0.4)
        await self._si(h.ask("clic", 8, i=c[0]["i"]) if c else h.ask("tasti", 6, combo="return"), g)
        await self._pausa(0.5)
        await self._segui(h, g, [], 2500)

    async def _nel_campo(self, h: Hands, g: Giro, campo: str) -> dict | None:
        """Il campo con quel nome (aspettandolo un attimo se la pagina si sta aprendo). Se e' una barra del browser ci va con la scorciatoia e torna None."""
        if campo == "@url":
            await self._si(h.ask("tasti", 6, combo="cmd+l"), g)
            await self._pausa(0.15)
            return None
        fine = time.monotonic() + (6.0 if g.navigato else 1.5 if g.k else 0.5) * self.mani_attesa
        while True:
            el = await self._elementi(h, g, menu=False)
            c = B.campi(el, campo)
            if c or time.monotonic() > fine:
                break
            await self._pausa(0.4)
        if c:
            return c[0]
        if campo == "@cerca":
            await self._si(h.ask("tasti", 6, combo="cmd+l" if g.browser else "cmd+f"), g)
            await self._pausa(0.4)
            return None
        if any(e.get("pw") and B.voto(e, campo) >= B.SOGLIA for e in el):
            raise Basta(self._perche({"why": "password"}, g))
        raise Basta(i18n.pick(f"Non vedo un campo che si chiami {_cit(campo)}: cliccaci tu e dimmi «scrivi qui…».", f"I don't see a field called {_cit(campo)}: click it yourself and say \"type here…\"."))

    async def _m_scrivi(self, h: Hands, g: Giro, m: dict) -> None:
        x, campo = str(m.get("x", "")), m.get("c", "")
        if m.get("mio"):
            x = self._mio(g, m)
        if m.get("cx"):
            x, campo = await self._nome_e_testo(h, g, m)
            g.mosse[g.k] = m = {**{k: v for k, v in m.items() if k != "cx"}, "x": x, "c": campo}
        if not x:
            raise Basta(f"{ASK}|MANI_TESTO|{self.confirms.issue('MANI_TESTO', g)}|" + i18n.pick("Cosa scrivo?", "What should I type?"), domanda=True)
        if m.get("tt") and not B.campi(await self._elementi(h, g, menu=False), campo):
            x, campo = m["tt"], ""                                             # «scrivi grazie nel messaggio»: un campo cosi' non c'e', quindi era tutto testo
        await self._digita(h, g, x, campo)

    async def _nome_e_testo(self, h: Hands, g: Giro, m: dict) -> tuple[str, str]:
        """«scrivi nel campo targa AB123CD», detto senza una pausa: il nome del campo e' il pezzo piu' lungo che nella finestra c'e' davvero; il resto e' il testo."""
        parole, x = str(m["cx"]).split(), str(m.get("x", "")).strip()
        await self._pronta(h, g)
        el = await self._elementi(h, g, menu=False)
        for n in range(min(len(parole), 5), 0, -1):
            nome = IM.nome_campo(" ".join(parole[:n]))
            if nome and any(B.voto(e, nome) >= B.SOGLIA for e in B.campi(el, nome)):
                resto = " ".join(parole[n:])                                   # («nel campo libero ciao, come va»: la virgola era del testo)
                return (f"{resto}, {x}" if resto and x else resto or x), nome
        return (x, m.get("c", "")) if x or len(parole) == 1 else (" ".join(parole), "")        # nessun campo si chiama cosi': con «nel campo» voleva dire quello dove sta il cursore

    def _mio(self, g: Giro, m: dict) -> str:
        """«la mia email»: Aria non la tira a indovinare. Il nome lo sa, il resto lo chiede; le password no."""
        k = m["mio"]
        if re.search(r"\bpassword\b|\biban\b|\bcarta\b|\bcard\b", k):
            raise Basta(i18n.pick("Password, carte e conti non li scrivo io: quello compilalo tu.", "I don't type passwords, cards or bank details: please fill that in yourself."))
        if re.fullmatch(r"nome|first name|name", k):
            nome = self.memory.get_profile("name") if self.memory is not None else None
            if nome:
                return str(nome)
        raise Basta(f"{ASK}|MANI_TESTO|{self.confirms.issue('MANI_TESTO', g)}|" + i18n.pick("Dimmi cosa ci scrivo, lettera per lettera se serve.", "Tell me what to put there, spelling it out if needed."), domanda=True)

    async def _digita(self, h: Hands, g: Giro, testo: str, campo: str = "") -> None:
        e = None
        if campo:
            e = await self._nel_campo(h, g, campo)
        else:
            await self._pronta(h, g)
        q = {"i": e["i"], "modo": "aggiungi" if e["r"] == "AXTextArea" else "sostituisci"} if e else {}
        d = await h.ask("scrivi", 30, testo=testo, **q)
        if not d.get("ok") and d.get("why") == "nocampo" and not e:
            d = await self._cerca_dove(h, g, testo, d)
        await self._si(_gia(d), g)
        g.scritto = testo
        if d.get("letto") == "no":
            g.avvisi.append(i18n.pick("Ho provato a scriverlo, ma nel campo non lo vedo: controlla che il cursore sia nel posto giusto.", "I tried to type it, but I can't see it in the field: check the cursor is in the right place."))

    async def _cerca_dove(self, h: Hands, g: Giro, testo: str, d: dict) -> dict:
        """Il cursore non e' in un campo di testo. Se la finestra ne ha uno solo grande ci si mette; altrimenti non si scrive a caso."""
        if d.get("cieco") and not g.debole and (g.k > 0 or not _BID_BROWSER.search(g.bid)):
            return await h.ask("scrivi", 30, testo=testo, cieco=True)         # l'app non dice dov'e' il cursore, ma l'utente ha chiesto proprio di scrivere li'
        c = B.campi(await self._elementi(h, g, menu=False), "")
        if c and not (g.debole and g.browser):
            return await h.ask("scrivi", 30, testo=testo, i=c[0]["i"], modo="aggiungi")
        if g.debole and not g.alla_lettera:
            raise Basta(PASS)
        if d.get("cieco") or g.debole:                                        # (un'app che non dice dov'e' il cursore, oppure nessun campo)
            raise Basta(i18n.pick("Non vedo un campo di testo attivo: clicca dove vuoi scrivere e dimmi «scrivi qui», seguito dal testo.", "I don't see an active text field: click where you want to type and say \"type here\", followed by the text."))
        return d

    async def _m_componi(self, h: Hands, g: Giro, m: dict) -> None:
        if self.generate is None:
            raise Basta(i18n.pick("Per inventare il testo mi serve il modello, che adesso non c'è.", "To make up the text I need the model, which isn't available right now."))
        system = i18n.pick("Scrivi il testo che ti viene chiesto, in italiano, pronto da incollare. Rispondi SOLO con il testo: niente premesse, niente virgolette, niente commenti, niente markdown.",
                           "Write the text you are asked for, in English, ready to paste. Reply ONLY with the text: no preamble, no quotes, no comments, no markdown.")
        testo = strip_think(await self.generate(system, i18n.pick("Scrivi ", "Write ") + m["x"], 700) or "").strip().strip("\"«»")
        testo = re.sub(r"\*\*|__|^#+\s*", "", testo, flags=re.M)
        if not testo:
            raise Basta(i18n.pick("Il testo non mi è venuto: riprova.", "The text didn't come out: try again."))
        await self._digita(h, g, testo[:3800], m.get("c", ""))

    async def _m_incolla(self, h: Hands, g: Giro, m: dict) -> None:
        if m.get("c"):
            e = await self._nel_campo(h, g, m["c"])
            if e is not None:
                await self._si(h.ask("clic", 8, i=e["i"]), g)
                await self._pausa(0.2)
        else:
            await self._pronta(h, g)
        await self._si(h.ask("tasti", 6, combo="cmd+v"), g)
        await self._pausa(0.3)
        g.scritto = ""

    def _in_un_testo(self, d: dict) -> bool:
        return bool((d.get("campo") or {}).get("testo"))

    async def _m_svuota(self, h: Hands, g: Giro, m: dict) -> None:
        d = await self._si(h.ask("davanti", 5), g)
        if not self._in_un_testo(d):                                           # cmd+a e cancella fuori da un testo butta via file, mail, celle
            raise Basta(PASS if g.debole else i18n.pick("Il cursore non è in un campo di testo: non cancello niente.", "The cursor isn't in a text field: I'm not deleting anything."))
        if g.debole and not g.si:                                              # «cancella tutto», detto cosi', poteva voler dire altro
            self._chiedi_si(g, i18n.pick("Cancello tutto il testo del campo in cui c'è il cursore?", "Shall I clear all the text in the field with the cursor?"))
        await self._si(h.ask("tasti", 6, combo="cmd+a"), g)
        await self._si(h.ask("tasti", 6, combo="delete"), g)

    async def _m_togli(self, h: Hands, g: Giro, m: dict) -> None:
        d = await self._si(h.ask("davanti", 5), g)
        if not self._in_un_testo(d):
            raise Basta(PASS if g.debole else i18n.pick("Il cursore non è in un testo: non cancello niente.", "The cursor isn't in any text: I'm not deleting anything."))
        await self._si(h.ask("tasti", 6, combo=m["x"], n=int(m.get("n", 1))), g)

    async def _m_capo(self, h: Hands, g: Giro, m: dict) -> None:
        chat = self._chat(g, await self._si(h.ask("davanti", 5), g))
        await self._si(h.ask("tasti", 6, combo="shift+return" if chat else "return"), g)

    # ------------------------------------------------------------------------------------------ tasti, menu, scorrere, cercare
    def _chat(self, g: Giro, d: dict) -> bool:
        """Davanti c'e' una chat e il cursore e' nel campo del messaggio (non in quello per cercare): li' Invio spedisce."""
        campo = d.get("campo") or {}
        if campo.get("r") == "AXSearchField" or any(B._CERCA.search(normalize(t)) for t in campo.get("t", [])):
            return False
        bid, win = str(d.get("bid", "")), str(d.get("win", ""))
        if _CHAT.search(bid):
            return True
        return bool(_BID_BROWSER.search(bid)) and bool(_CHAT_WEB.search(win)) and not _NON_CHAT.search(win) and bool(campo.get("testo", True))

    async def _m_tasti(self, h: Hands, g: Giro, m: dict) -> None:
        combo = _ordina(m["x"])
        if combo == "cmd+v":
            return await self._m_incolla(h, g, {"c": ""})
        if combo in ("cmd+shift+q", "cmd+shift+alt+q") and not g.si:
            self._chiedi_si(g, i18n.pick("Così esci dal tuo account sul Mac: lo faccio?", "That logs you out of your Mac: shall I do it?"))
        if combo in ("return", "enter", "cmd+return", "cmd+shift+d") and not g.si:
            d = await self._si(h.ask("davanti", 5), g)
            if g.cercato and combo in ("return", "enter"):
                g.cercato = ""
            elif self._chat(g, d) or (combo not in ("return", "enter") and (_POSTA.search(g.bid) or g.browser)):
                self._chiedi_si(g, self._domanda_invio(g))
        if combo in ("cmd+shift+delete", "cmd+shift+alt+delete") and g.bid == "com.apple.finder" and not g.si:
            self._chiedi_si(g, i18n.pick("Vuoto il Cestino?", "Empty the Trash?"))
        await self._si(h.ask("tasti", 8, combo=combo, n=int(m.get("n", 1))), g)
        if combo in ("return", "cmd+t", "cmd+n", "cmd+w", "cmd+r", "cmd+o", "cmd+tab", "cmd+space"):
            g.navigato = combo in ("return", "cmd+r")
            g.aperta = g.aperta if combo not in ("cmd+t", "cmd+n") else ""
            if g.k + 1 < len(g.mosse):
                await self._pausa(0.45 if combo != "cmd+tab" else 0.8)
                await self._segui(h, g, [], 3500)
                if combo == "return" and g.browser:
                    await h.ask("pagina", 12, ms=7000)
        elif g.k + 1 < len(g.mosse):
            await self._pausa(0.15)

    def _domanda_invio(self, g: Giro) -> str:
        if g.scritto:
            return i18n.pick(f"Ho scritto {_cit(g.scritto, 120)}: lo invio?", f"I typed {_cit(g.scritto, 120)}: shall I send it?")
        return i18n.pick("Così il messaggio parte: lo invio?", "That sends the message: shall I send it?")

    async def _m_invia(self, h: Hands, g: Giro, m: dict) -> None:
        """«…e invia»: il pulsante per inviare se c'e', altrimenti il tasto giusto per quell'app. Sempre dopo un «sì»."""
        if not g.si:
            self._chiedi_si(g, self._domanda_invio(g))
        d = await self._si(h.ask("davanti", 5), g)
        if _CHAT.search(str(d.get("bid", ""))):
            await self._si(h.ask("tasti", 6, combo="return"), g)
            return
        if str(d.get("bid", "")) == "com.apple.mail":
            await self._si(h.ask("tasti", 6, combo="cmd+shift+d"), g)
            return
        el = await self._elementi(h, g, menu=False)
        for nome in ("Invia", "Send", "Submit", "Conferma", "Confirm"):
            c, _ = B.trova(el, {"x": nome, "k": "pulsante"}, g.ora.get("f"))
            if c:
                await self._si(h.ask("clic", 8, i=c[0]["i"]), g)
                return
        await self._si(h.ask("tasti", 6, combo="return"), g)

    async def _m_voce(self, h: Hands, g: Giro, m: dict) -> None:
        """Comandi che in ogni app hanno una scorciatoia diversa (e «cmd+[» sulla tastiera italiana non c'e'): si usa la voce del menu, o il pulsante."""
        x = m["x"]
        if x in ("indietro", "avanti"):
            pagine = g.browser or g.bid == "com.apple.finder"
            if m.get("se") and not g.browser:                                 # («torna indietro» da sola vale per la pagina solo se davanti c'e' un browser)
                raise Basta(PASS)
            el = await self._elementi(h, g, menu=pagine, solo_menu=pagine)
            nomi = ("Indietro", "Back") if x == "indietro" else ("Avanti", "Forward", "Next")
            esiti = [B.trova(el, {"x": n, **({"d": "menu", "k": "voce"} if pagine else {})}, g.ora.get("f")) for n in nomi]
            c = next((c for c, _s in esiti if c), None)
            if c:
                await self._si(h.ask("premi" if pagine else "clic", 8, i=c[0]["i"]), g)
            elif any(s for _c, s in esiti):
                raise Basta(PASS if m.get("se") else i18n.pick("Non c'è una pagina prima di questa." if x == "indietro" else "Non c'è una pagina dopo questa.", "There's no page before this one." if x == "indietro" else "There's no page after this one."))
            elif g.browser:
                await self._si(h.ask("tasti", 6, combo="cmd+left" if x == "indietro" else "cmd+right"), g)
            else:
                raise Basta(PASS if g.debole else i18n.pick("Qui non vedo un pulsante per tornare indietro." if x == "indietro" else "Qui non vedo un pulsante per andare avanti.",
                                                            f"I don't see a {'back' if x == 'indietro' else 'forward'} button here."))
            await self._pausa(0.4)
            g.navigato = True
            return
        el = await self._elementi(h, g, solo_menu=True)
        c, _ = B.trova(el, {"x": "salva con nome", "d": "menu", "k": "voce"}, g.ora.get("f"))
        if c:
            await self._si(h.ask("premi", 8, i=c[0]["i"]), g)
        else:
            await self._si(h.ask("tasti", 6, combo="cmd+shift+s"), g)
        if g.k + 1 < len(g.mosse):
            await self._pausa(0.8)
            await self._segui(h, g, [], 3000)

    async def _m_scorri(self, h: Hands, g: Giro, m: dict) -> None:
        await self._si(h.ask("scorri", 14, dove=m["x"], quanto=int(m.get("n", 7))), g)

    async def _m_trova(self, h: Hands, g: Giro, m: dict) -> None:
        await self._si(h.ask("tasti", 6, combo="cmd+f"), g)
        await self._pausa(0.5)
        await self._si(h.ask("scrivi", 15, testo=m["x"], modo="sostituisci", cieco=True), g)
        await self._si(h.ask("tasti", 6, combo="return"), g)

    async def _m_cerca(self, h: Hands, g: Giro, m: dict) -> None:
        """Cercare «dentro» l'app davanti: il campo della pagina o dell'app, altrimenti la barra del browser o cmd+F."""
        x = m["x"]
        if g.browser and g.aperta:
            g.aperta = ""
            return await self._vai_url(h, g, search_url("google", x), g.ora.get("file") or "")
        g.aperta = ""
        d = await self._si(h.ask("davanti", 5), g)
        campo = d.get("campo") or {}
        gia = g.k > 0 and g.mosse[g.k - 1].get("f") == "clicca" and campo.get("testo")                          # «clicca sul campo di ricerca, cerca gatti»
        e = None if gia else await self._nel_campo(h, g, "@cerca")
        await self._si(h.ask("scrivi", 20, testo=x, modo="sostituisci", **({"i": e["i"]} if e else {"cieco": True})), g)
        if g.dopo.get("f") == "tasti" and g.dopo.get("x") in ("return", "enter"):                                # «cerca gatti e premi invio»: l'invio lo preme il passo dopo, una volta sola
            g.cercato = x
            return
        if g.browser:
            await self._si(h.ask("tasti", 6, combo="return"), g)
            await self._pausa(0.6)
            await self._segui(h, g, [], 2500)
            await h.ask("pagina", 16, ms=11000)
            g.navigato = True
            return
        g.cercato = x
        await self._pausa(0.9)                                                # i risultati compaiono mentre si scrive
        if g.k + 1 >= len(g.mosse):
            return
        if g.dopo.get("f") not in ("scrivi", "componi", "incolla", "invia") and not (g.dopo.get("f") in ("clicca", "apri_el")):
            await self._si(h.ask("tasti", 6, combo="return"), g)
            g.cercato = ""
        g.navigato = True

    async def _m_nuovo(self, h: Hands, g: Giro, m: dict) -> None:
        g.aperta = ""
        await self._foglio(h, g, normalize(str(g.ora.get("file") or g.ora.get("app") or "")))

    async def _m_aspetta(self, h: Hands, g: Giro, m: dict) -> None:
        fine = time.monotonic() + min(20, int(m.get("n", 2))) * self.mani_attesa
        while time.monotonic() < fine:                                        # a pezzetti: se l'utente riprende il mouse, si ferma subito
            await self._si(h.ask("davanti", 5), g)
            await asyncio.sleep(min(0.5, max(0.01, fine - time.monotonic())))

    async def _m_fai(self, h: Hands, g: Giro, m: dict) -> None:
        """Un comando di sempre in mezzo agli altri («…e metti in pausa la musica»): solo quelli innocui."""
        from .chains import DOUBLE_SAFE
        if m.get("t") not in DOUBLE_SAFE:
            raise Basta(i18n.pick("Quel passo non lo faccio in automatico: chiedimelo da solo.", "I don't do that step automatically: ask me for it on its own."))
        out = await self.run(ToolCall(m["t"], m.get("a", "")))
        if out.startswith("@"):
            raise Basta(i18n.pick("Quel passo non l'ho capito bene: chiedimelo da solo.", "I didn't quite get that step: ask me for it on its own."))
        g.detti.append(out)


async def _gia(d: dict) -> dict:
    return d


def _ordina(combo: str) -> str:
    """«shift+cmd+d» e «cmd+shift+d» sono la stessa cosa: i tasti speciali sempre nello stesso ordine."""
    *mods, tasto = combo.split("+") if not combo.endswith("+") else [*[x for x in combo.split("+") if x], "+"]
    return "+".join([x for x in ("cmd", "shift", "alt", "ctrl", "fn") if x in mods] + [tasto])


def _da_file(url: str) -> str:
    from urllib.parse import unquote, urlparse
    u = urlparse(url)
    return unquote(u.path) if u.scheme == "file" else ""


def _nel_disco(cartella: str, nome: str, tipo: str) -> str | None:
    """Nella cartella aperta davanti: il file o la cartella con quel nome (uno solo, altrimenti None: ci pensa l'elenco a schermo)."""
    voti = []
    try:
        for n in os.listdir(cartella)[:3000]:
            if n.startswith("."):
                continue
            p = os.path.join(cartella, n)
            dir_ = is_folder(p)
            if os.path.isdir(p) and not dir_:
                continue                                                      # un'app, una libreria di foto: il doppio clic lo fa sullo schermo, se c'e'
            if tipo in ("cartella", "folder") and not dir_:
                continue
            v = max(B.somiglia(nome, n), B.somiglia(nome, os.path.splitext(n)[0]))
            if v >= 0.8:
                voti.append((v, dir_, p))
    except OSError:
        return None
    voti.sort(key=lambda t: (-t[0], not t[1]))
    if not voti or (len(voti) > 1 and voti[1][0] > voti[0][0] - 0.02 and voti[1][1] == voti[0][1]):
        return None
    return voti[0][2]
