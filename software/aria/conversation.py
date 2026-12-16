"""Il ciclo di vita di Aria: attesa -> ascolto -> pensiero -> parola, con interruzioni, finestra di follow-up e strumenti."""
from __future__ import annotations

import asyncio
import logging
import random
import re
import time
from collections import deque
from typing import AsyncIterator

import numpy as np

from .audio import CHIME_DONE, CHIME_ERROR, CHIME_TIMER, CHIME_WAKE, bubble, tone
from . import arbiter, chains, confirm, crisis, dialog, estensioni, i18n, intent, intent_en, intent_mani, intent_sapere, learn, modes, musicale, rhythm, solotesto, style
from .state import Hub, State
from .filetools import LONG_TOOLS
from .powers import ASK, CONFIRM, PASS
from .textutil import ToolCall, normalize
from .tools import MODEL_TOOLS, NEED_CITY, REFUSED, REFUSED_EN, SPEAK_VERBATIM
from .macplus import SIDE_EFFECT_TOOLS, UNTRUSTED_TOOLS, untrusted_placeholder
from .mani import STRUMENTI as HANDS_TOOLS
from .textutil import SentenceChunker, TagFilter, is_stop_command, matches_phrase, strip_emoji, strip_think
from .speech import shape_pause, speechify, trim_silence
from .lingua import AUTO, PAIR, Line, foreign as _foreign_lang, guess_lang, lang_of, other_of
from .vad import Endpointer

log = logging.getLogger("aria.conv")
FRAME_MS = 32.0
FRAME_SAMPLES = 512                                                  # 32 ms a 16 kHz
FILLERS = ["Mh, vediamo.", "Allora…", "Un attimo.", "Aspetta che guardo.", "Dunque."]
TOOL_FILLERS = ["Aspetta che controllo.", "Vediamo un attimo.", "Guardo subito."]
ASK_NAME = ["A proposito, non ci siamo ancora presentati: come ti chiami?", "Ah, dimenticavo: come ti chiami? Mi piacerebbe saperlo.",
            "Piuttosto, io non so ancora il tuo nome. Come ti chiami?"]
ASK_CITY = ["E dimmi, di che città sei? Così so che tempo fa dove stai.", "Mi dici in che città abiti? Così ti so dire il meteo giusto."]
SLOW_LABEL = {"SCRIVI": "Scrivo il documento", "SALVA": "Scrivo il documento", "RICERCA": "Faccio la ricerca", "RIASSUMI": "Leggo e riassumo", "DOCUMENTO": "Preparo il documento",
              "BRIEFING": "Preparo il riepilogo", "AGENDA": "Guardo l'agenda", "SCHERMO": "Guardo lo schermo"}
SLOW_TOOLS = LONG_TOOLS | {"DOCUMENTO", "BRIEFING", "AGENDA", "SCHERMO"}          # lavorano qualche secondo: prima Aria dice che ci sta lavorando
NEEDS_FOLDER = {"SCRIVI", "RIASSUMI", "DOCUMENTO"}                      # senza cartella rispondono subito "scegli una cartella": niente "ci lavoro"
_YES = re.compile(r"^(?:si|certo|ok|okay|va bene|esegui|eseguila|fallo|fai pure|confermo|conferma|procedi|vai|sicuro|assolutamente|per favore|volentieri)\b")
_NO = re.compile(r"^(?:no|non|annulla|annullala|lascia stare|lascia perdere|niente|neanche|ferma|aspetta)\b")
WORKING = ["Va bene, ci lavoro un momento.", "Ok, mi metto al lavoro: ci vogliono pochi secondi.", "Certo, dammi qualche secondo."]
WORKING_SCREEN = ["Guardo lo schermo, un attimo.", "Dammi un secondo, ci guardo.", "Ok, do un'occhiata allo schermo."]
WORKING_DOC = ["Va bene, lo scrivo per bene, controllo e lo rileggo: ci vuole circa un minuto.", "Ok, cerco le informazioni giuste, scrivo il documento e lo rivedo: dammi un minutino.", "Certo, lo scrivo con calma e lo ricontrollo: ci metto un po'."]
VOICE_SAMPLE = "Eccomi, sono Aria. Ti piace questa voce?"     # senza "hey Aria": non deve far scattare l'attivazione dal microfono
# ---- inglese (la lingua si sceglie nelle Impostazioni, vedi i18n.py): le stesse frasi, in inglese
FILLERS_EN = ["Hmm, let's see.", "Well…", "One moment.", "Let me look.", "So."]
TOOL_FILLERS_EN = ["Let me check.", "One moment, let's see.", "Looking now."]
ASK_NAME_EN = ["By the way, we haven't really met: what's your name?", "Oh, I forgot: what's your name? I'd like to know.", "Actually, I don't know your name yet. What is it?"]
ASK_CITY_EN = ["And tell me, what city are you in? That way I know the weather where you are.", "Which city do you live in? Then I can give you the right forecast."]
SLOW_LABEL_EN = {"SCRIVI": "Writing the document", "SALVA": "Writing the document", "RICERCA": "Doing the research", "RIASSUMI": "Reading and summarizing", "DOCUMENTO": "Preparing the document",
                 "BRIEFING": "Preparing the summary", "AGENDA": "Checking the agenda", "SCHERMO": "Looking at the screen"}
_YES_EN = re.compile(r"^(?:yes|yeah|yep|yup|sure|of course|ok|okay|alright|go ahead|do it|run it|confirm|confirmed|proceed|go|absolutely|please do|please|sounds good|why not|certainly|definitely|fine)\b")
_NO_EN = re.compile(r"^(?:no|nope|nah|not|don t|do not|cancel|never mind|forget it|leave it|skip it|nothing|neither|stop|wait|hold on)\b")
WORKING_EN = ["Okay, give me a moment on this.", "Sure, getting to work: it only takes a few seconds.", "Of course, give me a few seconds."]
WORKING_SCREEN_EN = ["Looking at the screen, one moment.", "Give me a second, I'm taking a look.", "Okay, let me glance at the screen."]
WORKING_DOC_EN = ["Okay, I'll write it properly, check it and read it over: it takes about a minute.", "Sure, I'll look up the right information, write the document and review it: give me a minute.",
                  "Of course, I'll write it carefully and double-check it: it'll take a little while."]
VOICE_SAMPLE_EN = "Here I am, I'm Aria. Do you like this voice?"


def _fillers() -> list[str]:
    return FILLERS_EN if i18n.is_en() else FILLERS


def _tool_fillers() -> list[str]:
    return TOOL_FILLERS_EN if i18n.is_en() else TOOL_FILLERS


def _voice_sample() -> str:
    return VOICE_SAMPLE_EN if i18n.is_en() else VOICE_SAMPLE


def _working(kind: str = "") -> list[str]:
    if i18n.is_en():
        return WORKING_DOC_EN if kind == "doc" else WORKING_SCREEN_EN if kind == "screen" else WORKING_EN
    return WORKING_DOC if kind == "doc" else WORKING_SCREEN if kind == "screen" else WORKING
ASK_MAX = 3                                      # quante volte, in tutto, chiede la stessa cosa prima di smettere
ASK_EVERY_H = 20                                 # e al massimo una volta al giorno


_END = re.compile(r"[.!?…][\"»)]*$")


def _clip_sentences(chunk: str, cap: int, done: int, open_frag: bool) -> tuple[str, int, bool, bool]:
    """Un pezzo di risposta tagliato in modo da non superare `cap` frasi COMPLETE. Il primo pezzo puo' finire a una virgola (per partire prima):
    quel frammento non conta come frase e la frase si completa col pezzo dopo. Restituisce (testo, frasi_complete, frase_aperta, tetto_raggiunto)."""
    take: list[str] = []
    for part in [p for p in re.split(r"(?<=[.!?…])\s+", chunk.strip()) if p]:
        if done >= cap and not open_frag:
            break
        take.append(part)
        if _END.search(part):
            done += 1
            open_frag = False
        else:
            open_frag = True
    return " ".join(take), done, open_frag, done >= cap and not open_frag


_QEND = re.compile(r"\?[\"»)]*$")


def _drop_questions(chunk: str, first: bool) -> str:
    """CONV-06: un pezzo di una risposta che non deve fare domande, senza le frasi che finiscono con «?». La prima frase della risposta (`first`) resta
    anche se e' una domanda: a volte serve per capire («Che genere ti piace?»), e una risposta muta sarebbe peggio."""
    parts = [p for p in re.split(r"(?<=[.!?…])\s+", chunk.strip()) if p]
    return " ".join(p for i, p in enumerate(parts) if not _QEND.search(p.rstrip()) or (first and i == 0))


PERSON_SLOT_TOOLS = {"CHIAMA", "MESSAGGIO", "COMPLEANNO", "RICORDI", "POSTA_RISPOSTA", "PROMEMORIA"}       # richieste in cui una parola col maiuscolo e' una persona


def _names_a_person(text: str) -> bool:
    """La frase (cosi' come l'ha scritta il riconoscimento) e' una richiesta che nomina una persona? Allora la citta' dell'utente non si mette al
    posto di un nome che le somiglia («scrivi a Luca», non «a Lucca»)."""
    try:
        call = intent.detect(text)
    except Exception:                                                           # noqa: BLE001
        return False
    return call is not None and call.name in PERSON_SLOT_TOOLS


class _Lead:
    """CONV-03/10: l'attacco della prima frase. Una reazione detta da Aria («Ma dai!») prende il posto di quella del chatbot («Che bello! …»);
    se non c'e', a volte una parola del parlato («Guarda,»). Niente dei due se e' gia' partito un riempitivo («Mh, vediamo.»): un attacco solo."""

    def __init__(self, conv: "Aria", plan: arbiter.Plan):
        self.conv, self.plan, self.said = conv, plan, None

    def _on(self) -> bool:
        return not self.conv._filler_said and self.said is None

    def strip(self, s: str) -> str:
        return arbiter.strip_reaction(s) if self.plan.reaction and self._on() else s

    def apply(self, s: str) -> str:
        avoid = set(self.plan.avoid)
        if self.conv._filler_said and getattr(self.conv, "_last_filler", None):
            avoid |= arbiter.openers([self.conv._last_filler])                 # «Allora…» appena detto: il chatbot non riattacca con «Allora, …»
        s = arbiter.strip_repeat(s, avoid)                                     # CONV-10: mai la stessa parola del parlato in testa due volte di fila
        if not self._on():
            return s
        if self.plan.reaction:
            self.said = self.plan.reaction
            return f"{self.plan.reaction} {s}"
        if self.plan.marker and (m := arbiter.apply_marker(self.plan.marker, s)):
            self.said = self.plan.marker
            return m
        return s

    def alone(self) -> str | None:
        if self.plan.reaction and self._on():
            self.said = self.plan.reaction
            return self.plan.reaction
        return None


def alternating(history: list[dict]) -> list[dict]:
    """I template di Gemma pretendono utente/assistente a turni: unisce i messaggi consecutivi dello stesso ruolo (es. risposta + domanda «come ti chiami?»)
    e toglie quelli all'inizio che non sono dell'utente (il saluto di Aria): il chatbot non ne ha bisogno."""
    out: list[dict] = []
    for m in history:
        if out and out[-1]["role"] == m["role"]:
            out[-1] = {"role": m["role"], "content": (out[-1]["content"].rstrip() + " " + m["content"].lstrip()).strip()}
        else:
            out.append({"role": m["role"], "content": m["content"]})
    while out and out[0]["role"] != "user":
        out.pop(0)
    return out


READ_RUN_MAX, READ_RUN_MAX_KEY = 25, 6                    # SAPERE-10: pezzi letti di fila prima di chiedere «vado avanti?» (6 se solo il tasto puo' fermarla)
_ORDINALS = {"prima": 1, "seconda": 2, "terza": 3, "quarta": 4, "quinta": 5, "ultima": -1, "uno": 1, "due": 2, "tre": 3, "quattro": 4, "cinque": 5,
             "first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "last": -1}


def strip_wake(text: str, phrase: str) -> str:
    """Toglie 'hey aria' dall'inizio della trascrizione (anche storpiato: 'ehi aria', 'hey arya').
    Un 'ciao' da solo NON viene tolto: e' un saluto vero."""
    text = re.sub(r"(?<=[A-Za-z])([,.!?;:])(?=[A-Za-z])", r"\1 ", text)        # «Hey Aria,what time is it»: la virgola attaccata non deve mangiare la prima parola del comando
    words = text.split()
    n = len(phrase.split())
    head = " ".join(words[:n])
    thr = 0.6 if len(words) >= n else 0.85
    if words and matches_phrase(head, phrase, thr):
        return " ".join(words[n:]).lstrip(",.!? ")
    return text


def rms_level(frame: np.ndarray, gain: float = 10.0) -> float:
    x = frame.astype(np.float32) / 32768.0
    return float(min(1.0, np.sqrt(np.mean(x * x)) * gain))


class Aria:
    def __init__(self, cfg: dict, hub: Hub, mic, speaker, wake, vad, router, tools, memory, persona_text: str):
        from .persona import build_system
        self.cfg, self.hub, self.mic, self.speaker = cfg, hub, mic, speaker
        self.wake, self.vad, self.router, self.tools, self.memory = wake, vad, router, tools, memory
        self.persona = persona_text
        self._build_system = build_system
        self.ring: deque = deque(maxlen=64)                       # ~2 s di audio recente (per verificare il wake word)
        self.fillers: list[tuple[np.ndarray, int]] = []
        self.history: list[dict] = []
        self.sys_prompt = ""
        self.t = cfg["turn"]
        self.in_session = False
        self.pending_confirm: ToolCall | None = None   # azione che aspetta il si' dell'utente (es. eseguire una scorciatoia)
        self.pending_slot: ToolCall | None = None      # richiesta lasciata a meta' ("ricordami di chiamare Mario" -> "per quando?"): la prossima frase la completa
        self._list_ctx: tuple[str, int] | None = None  # (lista, numero del turno) dell'ultima voce aggiunta: «aggiungi anche le uova» continua la stessa lista
        self._hands_ctx: tuple[list[dict], int] | None = None      # (le mosse appena fatte, numero del turno): «ancora», «più giù», «invio» subito dopo
        self._hands_pre: ToolCall | None = None                    # le mosse da fare in questo turno, gia' decise (vedi _hands_turn)
        self._turn_no = 0
        self._rng = random.Random()                                      # il caso della regia (reazioni, parole del parlato, riempitivi): i test lo fissano
        self._arb = arbiter.Arbiter(self._rng)                           # blocco 3: la «regia» di ogni risposta (domande, attacco, pareri, argomenti)
        self._last_filler: str | None = None                             # CONV-02: l'ultimo riempitivo detto (mai lo stesso due volte di fila)
        self._filler_said = False                                        # in questa risposta e' gia' partito un riempitivo: niente reazione o «guarda,» dopo
        self._voice_mood: str | None = None                              # CONV-13: "giu" (voce piu' lenta e morbida) | "vivace" | None
        self._said_now: list[str] = []                                 # le frasi della risposta in corso (per l'interruzione a voce)
        self._handed: list[str] = []                                     # le frasi gia' passate alle casse, in ordine (VOCE-09, se le casse non dicono a che punto sono)
        self._cut: dict | None = None                                    # VOCE-09: la risposta appena interrotta (il resto da dire, se chiede «continua»)
        self._resume: list[str] | None = None                            # VOCE-09: il resto da riprendere al prossimo respond()
        self._resume_quiet: str | None = None                            # VOCE-09: il resto da riprendere e' testo scritto da altri (lo strumento che l'ha letto)
        self._quiet_now: str | None = None                               # la risposta in corso legge testo scritto da altri (appunti, mail…): lo strumento, o None
        self._offrecord_now = False                                      # la risposta in corso e' di una modalita' (blocco 5): detta, ma fuori dalla cronologia del chatbot
        self._resume_off = False
        self._mode: modes.Mode | None = None                             # blocco 5: la modalita' in corso (cucina passo passo, indovinelli…), vive anche tra una conversazione e l'altra
        self._mode_turn: tuple | None = None                             # (modalita', frase o None, frasi gia' pronte o None): letto da reply_events
        self._reply_lang: str | None = None                              # SAPERE-05: la risposta in corso e' in un'altra lingua (la pratica d'inglese): niente riempitivi in italiano
        self._tts_jobs = 0                                               # SAPERE-05: quante frasi sono andate alla voce (la voce inglese si prepara dopo la prima, non prima)
        self._heard_lang: str | None = None                              # SAPERE-06: la lingua che il riconoscimento ha sentito («auto», l'interprete)
        self._mode_rng = random.Random()                                 # il caso dei giochi (quale indovinello, quale domanda): a parte, i test lo fissano
        self._metro_task: asyncio.Task | None = None                    # SAPERE-09: il metronomo che suona (solo a riposo)
        self._metro_stop_evt: asyncio.Event | None = None
        self._metro_next: tuple[int, int] | None = None                 # da far partire a conversazione finita (bpm, battiti per misura)
        self._metro_was = 0.0                                           # quando l'ha fermato (chiamata o tasto): entro 90 s la PRIMA frase («più veloce», «a 100», «riprendi») e' per lui
        self._end_now = False                                           # la risposta chiude la conversazione (il metronomo parte a riposo)
        self._repair: dict | None = None                                 # CONV-08: aveva chiesto «Scusa, a Corriva?» / «Hai detto «…»?»: {"text": frase sentita, "word": parola incerta o None}
        self._doubt_at = -99                                             # CONV-08: il turno dell'ultima «Scusa, a Corriva?» (non a ogni frase)
        self._bi_stt = None                                             # il riconoscimento usato per l'interruzione (None = da creare, False = non disponibile)
        self._stop_point: tuple[int, str] | None = None                  # SAPERE-10: a che frase era la lettura quando hai premuto il tasto (preso prima di stop())
        self._voice_check = None                                         # il «revisore» della voce (None = da creare, False = non disponibile)
        self._vad_gain = 2.0                                             # volume dato al rilevatore di voce (si adatta a quanto parla piano l'utente)
        self._name_turn = -99                                            # l'ultima volta che ha detto il nome dell'utente (a voce o nella risposta): una persona non lo ripete a ogni frase
        self._last_query: str | None = None             # l'ultima ricerca web (per «fammi una ricerca e salvala»)
        self._last_power: ToolCall | None = None        # l'ultimo promemoria/evento/lista/nota creato (per «no, come promemoria», «cambia X con Y»)
        self._made: tuple[str, str, float] | None = None  # BASE-01: l'ultima cosa creata (tipo, richiesta, quando), per «fammelo vedere»
        self._routine_done: dict[str, object] = {}        # GIORNO-03: «buonanotte»/«buongiorno» -> la notte/mattina in cui la routine e' gia' partita
        self.pending: str | None = None               # domanda fatta da Aria e in attesa di risposta: "name" | "city"
        self._weather_day: str | None = None          # "oggi"/"domani": il meteo chiesto prima di sapere la citta'
        self._preview: asyncio.Future | None = None   # anteprima della voce appena scelta
        self._asked_session = False                   # al massimo una domanda personale per conversazione
        self._pause_why: str | None = None             # perche' il microfono e' chiuso: 'battery' (risparmio) o 'sleep' (il Mac dorme)
        self._paused = False                          # a batteria con lo schermo spento il microfono si chiude (vedi _power_saver): il Mac puo' andare in stop
        self.idle_vad = None                          # rilevatore di voce leggero per l'attesa di «hey aria» (vad.make_idle_vad); None = quello normale
        self._last_active = time.monotonic()          # l'ultima volta che l'utente ha chiamato Aria (serve a non svegliare il Mac inutilmente quando sta ferma)
        self._voice_wake = False                      # chiamata a voce («hey aria»): risponde con un saluto; col tasto no
        self._last_end: float | None = None           # quando e' finita l'ultima conversazione (per «rieccomi»)
        self._last_closing: str | None = None         # l'ultimo saluto/ringraziamento detto: non lo ripete di fila
        self._said_goodbye = False
        self._hint = ""                               # novita' da dire al modello solo per questo turno ("si e' appena presentato")
        self._rhythm_prev: str | None = None
        self._rhythm: rhythm.Turn | None = None        # la «mossa» di questo turno (parere, spiegazione a cipolla, traino…): la decide _refresh_prompt, la usa reply_events
        self.pending_text: str | None = None          # comando detto insieme al wake word (modalità 'stt')
        self.wake_stt = None                          # riconoscitore leggero (Whisper tiny/base) per ascoltare "hey aria"
        self.muted = False                            # microfono "silenziato": il wake word e' spento, il tasto funziona
        self._wake_req = False
        self._stop_evt = asyncio.Event()
        self._callback_done = False                                      # CONV-11: al massimo un «prima mi dicevi che…» per conversazione
        self._private_told = 0.0                                         # quando ha ricordato l'ultima volta che e' in modalita' privata (al saluto)
        self._bday_told = None                                           # il giorno in cui ha gia' detto i compleanni al saluto
        self._announce_lock = asyncio.Lock()                                    # annunci, abitudini, pomodoro, avvisi e sveglia: uno alla volta, mai sovrapposti
        self._alarm_stop: asyncio.Event | None = None                           # c'e' una sveglia gentile in corso: tasto, «hey Aria» o stop la chiudono
        self._floor_db: float | None = None                                     # rumore di fondo della stanza (VOCE-04), misurato mentre aspetta
        self._floor_n = 0
        self._tool_busy = False                       # uno strumento lento (un documento) sta lavorando
        self._delicate = False                        # CONV-14: conversazione delicata (sta molto giu' o ha parlato di farsi del male): niente ironia, intercalari, domande personali
        self._crisis_seen = False                     # CONV-14: in questa conversazione ha detto di volersi fare del male (risposta fissa con chi chiamare)
        self._aec_dbg: list = []
        self.text_only = solotesto.on(cfg)                              # «Aria può parlare?» → No: le frasi si leggono e basta (solotesto.py)
        self._read = solotesto.ReadClock(cfg.get("human", {}).get("read_chars_per_s"))
        self._text_hold = False                                          # solo testo: una lettura lunga: prima del pezzo dopo si aspetta che questo sia letto
        self._sound_at, self._bubbles = 0.0, 0                           # solo testo: l'ultimo suono (din o bollicina), e quante bollicine
        if self.text_only:
            hub.hold = self._read.left
        hub.on_command(self._on_command)
        if getattr(router, "revive", None) is None:
            router.revive = self._revive
        if getattr(tools, "generate", None) is None:
            tools.generate = self._generate_text                                # per scrivere testi e riassunti nella cartella di Aria
        if getattr(tools, "progress", "n/a") is None:
            tools.progress = hub.progress                                       # l'avanzamento dei documenti diventa la barra in basso nell'overlay

    async def _run_tool(self, call: ToolCall) -> str:
        """Esegue uno strumento; se e' lento (un documento, una ricerca) l'overlay mostra una barra di caricamento in basso, che sparisce a lavoro finito."""
        slow = call.name in SLOW_TOOLS
        hands = call.name in HANDS_TOOLS                                       # (la barra la fa mani.py, solo se le mosse sono piu' d'una)
        self._tool_busy = slow or hands
        if slow:
            self.hub.progress((SLOW_LABEL_EN if i18n.is_en() else SLOW_LABEL).get(call.name, i18n.pick("Ci sto lavorando", "Working on it")))                       # senza sapere quanto manca: barra che scorre (i documenti poi la precisano)
        try:
            return await self.tools.run(call)
        finally:
            self._tool_busy = False
            if slow or hands:
                self.hub.progress_done()

    def _after_tool(self, pre: ToolCall, result: str) -> None:
        """Cosa ricordarsi dopo uno strumento: la lista appena usata («aggiungi anche le uova»), l'ultima cosa creata («fammelo vedere», «mettilo come
        promemoria»), l'ultima ricerca. Vale per i comandi singoli e per quelli delle catene (routine, frasi tue, comandi doppi)."""
        if pre.name == "LISTA":
            self._list_ctx = (pre.arg.split("|")[0], self._turn_no)
        if pre.name in ("EVENTO", "PROMEMORIA", "LISTA", "NOTA") and result.startswith(("Fatto", "Va bene", "Ok", "Aggiunto", "Nota", "Done", "All right", "Okay", "Added", "Note")):
            self._last_power = pre                                                           # ricorda cosa ha appena creato
            self._made = (pre.name if pre.name in ("EVENTO", "PROMEMORIA") else "FILE", pre.arg, time.monotonic())
        elif pre.name in ("SCRIVI", "SALVA", "RICERCA", "DIARIO"):
            self._made = ("FILE", "", time.monotonic())                                       # (MOSTRA apre il file della cartella scritto per ultimo, se e' di pochi minuti fa)
        elif (pre.name == "CANZONE" and re.match(r"(?:quale\x1f)?(?:nuova|aggiungi|sezione|versione)\b", pre.arg or "")
              and result.startswith(("Fatto", "Aggiunto", "Ritornello", "Nuova strofa", "Done", "Added", "Chorus", "New verse"))):
            self._made = ("FILE", "", time.monotonic())                                       # SAPERE-08: «dove l'hai messo?» dopo un verso o una versione
        if pre.name == "CERCA":
            self._last_query = pre.arg
        if pre.name in HANDS_TOOLS and (fatte := getattr(self.tools, "mani_ultime", None)) is not None:
            self._hands_ctx = (fatte, self._turn_no)

    async def _hands_turn(self, text: str, call: ToolCall):
        """Correzione 4: un turno fatto solo di mosse (il «sì» a quelle che restano, oppure «ancora», «più giù», «invio» subito dopo). Passa da respond(),
        come una risposta: cosi' «stop», il tasto e la voce le fermano anche a meta'."""
        self._user_said(text, keep=False)
        self._rhythm, self._arb.plan = None, arbiter.Plan()
        self._hands_pre = call
        return await self.respond()

    def _hands_again(self, text: str) -> ToolCall | None:
        """Subito dopo un turno di mosse bastano due parole («ancora», «più giù», «invio», «annulla»), che da sole vorrebbero dire altro."""
        if self._hands_ctx is None or self._hands_ctx[1] != self._turn_no or not self.cfg.get("tools", {}).get("intent", True):
            return None
        return intent_mani.followup(text, self._hands_ctx[0], lambda s: intent.detect_base(s, [], False))

    def _show_made(self) -> ToolCall | None:
        """BASE-01: «fammelo vedere» poco dopo aver creato un promemoria, un impegno o un file -> lo apre (la prova che c'e')."""
        made = getattr(self, "_made", None)
        if not made or time.monotonic() - made[2] > 600:
            return None
        return ToolCall("MOSTRA", f"{made[0]}|{made[1]}")

    def _drop_confirm(self, action: ToolCall | None, everything: bool = False) -> None:
        """Il gettone di un'azione da confermare non vale piu' (risposta diversa da «sì», nuova conversazione, momento delicato)."""
        store = getattr(self.tools, "confirms", None)
        if store is None:
            return
        if everything:
            store.clear()
        elif action is not None and action.name in confirm.STRICT:
            store.drop(action.arg)

    # ---------------------------------------------------------------- comandi (tasto, menu, app)
    def _on_command(self, cmd: dict) -> None:
        name = cmd.get("cmd")
        if name in ("wake", "stop") and self._metro_halt():
            self._metro_was = time.time()                                    # il tasto ferma il metronomo e basta, come la sveglia gentile (chiamandola entro 90 s, «più veloce» vale ancora)
            return
        if self._alarm_stop is not None and name in ("wake", "stop"):
            self._alarm_stop.set()                                           # sveglia gentile: tasto o stop = sono sveglio (niente conversazione, la musica si ferma)
            self.speaker.stop()
            return
        if name == "wake" and self.hub.state in (State.SPEAKING, State.THINKING, State.LISTENING):
            name = "stop"                                                    # l'app puo' avere uno stato vecchio («riposo») mentre Aria parla: il tasto vale lo stesso come stop
        if name == "wake":
            if self._paused:
                self._pause_listening(False)                                 # (a batteria con lo schermo spento: il tasto la risveglia subito)
            self._wake_req = True
        elif name == "stop":
            self._stop_point = None
            if self._offrecord_now and self._quiet_now == "LETTURA":
                try:
                    self._stop_point = self._cut_point()                    # SAPERE-10: la frase che stava leggendo, PRIMA di stop() (che svuota i sottotitoli)
                except Exception as e:                                       # noqa: BLE001
                    log.debug("punto della lettura non preso: %s", e)
            self._stop_evt.set()
            self._read.reset()                                              # (solo testo: hai premuto il tasto, hai finito di leggere)
            self.speaker.stop()
        elif name == "screen_perm":                                         # diagnosi: Aria ha il permesso «Registrazione schermo»? (ask=true lo chiede a macOS)
            self._bg_once(self._screen_perm(bool(cmd.get("ask"))))
        elif name in ("mute", "unmute"):
            self.muted = name == "mute"
            self.hub.set_info(muted=self.muted)
        elif name == "voice" and cmd.get("name"):
            for tts in self.router.objects("tts"):
                if hasattr(tts, "set_voice"):
                    try:
                        tts.set_voice(cmd["name"])
                    except Exception as e:                                  # noqa: BLE001
                        log.warning("voce '%s' non disponibile: %s", cmd["name"], e)
            self.hub.set_info(voice=cmd["name"])
            if self.t.get("filler_after_ms"):
                self._bg_once(self._prepare_fillers())                      # rigenera gli intercalari con la voce nuova
            self._start_voice_preview()                                     # e la fa sentire subito: si capisce se piace

    async def _screen_perm(self, ask: bool) -> None:
        try:
            ok = await self.tools._ocr_helper().permission(ask=ask)
            log.info("permesso Registrazione schermo (%s): %s", "richiesto a macOS" if ask else "controllo", "CONCESSO" if ok else "NEGATO")
        except Exception as e:                                                  # noqa: BLE001
            log.warning("permesso Registrazione schermo: controllo non riuscito (%s)", str(e)[:120])

    # ---------------------------------------------------------------- anteprima della voce
    def _start_voice_preview(self) -> None:
        if self.in_session or self.text_only:                               # sta parlando con l'utente: niente interruzioni (e in solo testo non c'e' niente da sentire)
            return
        if self._preview is not None and not self._preview.done():          # ha cambiato voce di nuovo: la prova precedente si ferma
            self._preview.cancel()
            self.speaker.stop()
        self._preview = asyncio.ensure_future(self._voice_preview())

    async def _voice_preview(self) -> None:
        ticker = None
        try:
            pcm, sr = await self.router.synthesize(_voice_sample())
            if self.in_session:
                return
            log.info("ANTEPRIMA VOCE: %s", self._current_voice())
            self.hub.transcript("aria", _voice_sample(), final=False)
            self.hub.set_state(State.SPEAKING)                              # la schermata compare con la rete che "parla"
            ticker = asyncio.create_task(self._speaking_level())
            self.speaker.play(pcm, sr)
            await self.speaker.wait_done()
        except asyncio.CancelledError:
            self.speaker.stop()
            raise
        except Exception as e:                                              # noqa: BLE001
            log.warning("anteprima della voce non riuscita: %s", e)
        finally:
            if ticker:
                ticker.cancel()
            if not self.in_session and self.hub.state == State.SPEAKING:
                self.hub.set_state(State.IDLE)

    async def _tts(self, text: str, full: bool = False):
        """Il testo diventa voce: numeri e simboli a parole, e il silenzio dopo la frase regolato dalla punteggiatura (il ritmo del parlato).
        `full`: a volume pieno anche di notte (il buongiorno della sveglia)."""
        lang = lang_of(text)                                                    # SAPERE-05: una frase in un'altra lingua (Line): parole, voce e pezzi in quella lingua
        self._tts_jobs += 1
        if self.text_only:
            return np.zeros(0, dtype=np.int16), int(self.cfg["audio"]["output_rate"])     # niente voce: la frase la mostra _consume_text
        spoken = speechify(text, lang)
        if not re.search(r"[A-Za-zÀ-ÿ0-9]", spoken):                           # niente da dire (solo simboli/parentesi): un attimo di silenzio, non un errore della voce
            return np.zeros(int(0.15 * self.cfg["audio"]["output_rate"]), dtype=np.int16), int(self.cfg["audio"]["output_rate"])
        from . import voicecheck
        chunk = self.router.tts_chunk(int(self.cfg.get("human", {}).get("tts_chunk_chars", 30)))
        pcm, sr = await self._synth_parts(voicecheck.split_long(spoken, chunk, lang), lang)     # le frasi lunghe Pocket TTS le taglia: a pezzi no (la voce naturale regge frasi intere)
        if lang is None:                                                        # (il riascolto e' nella lingua di Aria: una frase in inglese non la capirebbe)
            pcm, sr = await self._verify_voice(spoken, pcm, sr)
        if self.cfg.get("human", {}).get("pauses", True):
            pcm = trim_silence(pcm, sr, lead_ms=40.0, tail_ms=60.0)                  # via anche il silenzio davanti (0,4-0,6 s con Pocket TTS): una risposta parte prima e le frasi non si staccano
            pcm = shape_pause(pcm, sr, text, min_gap_ms=self._listen_gap_ms())
        return self._voice_fx(pcm, sr, full), sr

    def _voice_fx(self, pcm: np.ndarray, sr: int, full: bool = False) -> np.ndarray:
        """VOCE-03/04: la velocita' scelta («parla piu' piano») e il volume (sottovoce; di notte, o se parli piano, un po' piu' bassa)."""
        sp, vg = getattr(self.tools, "voice_speed", None), getattr(self.tools, "voice_gain", None)
        if sp is None or vg is None:
            return pcm
        try:
            from . import audiofx
            gain = 1.0 if full else float(vg(soft_user=self._vad_gain >= 3.0, quiet_room=self._quiet_room()))
            speed = float(sp())
            if not full:
                m_speed, m_gain = self._mood_fx()                                 # CONV-13: piu' morbida se e' giu', piu' viva se si scherza
                speed, gain = speed * m_speed, gain * m_gain
            return audiofx.adjust(pcm, sr, speed=speed, gain=gain)
        except Exception as e:                                                  # noqa: BLE001
            log.debug("velocita'/volume della voce non applicati: %s", e)
            return pcm

    def _listen_gap_ms(self) -> int:
        """Con le casse (senza cuffie) l'utente puo' interrompere solo quando Aria e' zitta: tra una frase e l'altra lascia un respiro piu' lungo, come fa una persona."""
        a = self.cfg["audio"]
        if a.get("barge_in") or not a.get("barge_in_gaps", True) or getattr(self.mic, "cleaned", False):
            return 0                                                         # (col filtro eco del Mac l'interruzione non aspetta le pause: ritmo normale)
        return int(self.cfg.get("human", {}).get("listen_gap_ms", 480))

    async def _synth(self, text: str, lang: str | None = None):
        return await (self.router.synthesize(text, lang=lang) if lang else self.router.synthesize(text))

    async def _synth_parts(self, parts: list[str], lang: str | None = None):
        """Sintetizza i pezzi di una frase e li unisce con un respiro (piu' lungo dopo la virgola). `lang`: una frase in un'altra lingua."""
        if len(parts) == 1:
            return await self._synth(parts[0], lang)
        wavs, sr = [], 0
        for i, part in enumerate(parts):
            pcm, psr = await self._synth(part, lang)
            if sr and psr != sr:                                                  # un pezzo da un'altra voce (VOCE-01: ZONOS 44,1 kHz, Pocket 24): alla frequenza del primo,
                from .audio import resample                                       #  altrimenti suonerebbe piu' veloce o piu' lento
                pcm = resample(np.asarray(pcm).reshape(-1), psr, sr)
            sr = sr or psr
            w = trim_silence(np.asarray(pcm).reshape(-1), sr)                 # senza il silenzio che il sintetizzatore lascia: la pausa la decide la punteggiatura (prima ogni pezzo aggiungeva ~1,5 s)
            if i:
                comma = 0.34 if self._listen_gap_ms() else 0.20                     # (con le casse le virgole sono anche i punti dove l'utente puo' inserirsi)
                wavs.append(np.zeros(int(sr * (comma if parts[i - 1][-1:] in ",;:" else 0.07)), dtype=w.dtype))
            wavs.append(w)
        return np.concatenate(wavs), sr

    async def _verify_voice(self, spoken: str, pcm: np.ndarray, sr: int):
        """Riascolta la frase appena sintetizzata (riconoscimento integrato del Mac) e, se la voce ha tagliato la fine, la rifa' (al massimo `voice_retries` volte, tiene la migliore)."""
        h = self.cfg.get("human", {})
        if not h.get("verify_voice", True) or self._voice_check is False or len(spoken.split()) < 3:
            return pcm, sr
        if re.match(r"^In (?:inglese|francese|spagnolo|tedesco|portoghese|olandese|latino|rumeno|polacco|svedese|catalano):", spoken):
            return pcm, sr                                                      # una traduzione: il riascolto e' in italiano e non capirebbe niente
        from . import voicecheck
        from .audio import resample
        if self._voice_check is None:
            from .stt import AppleSTT, apple_helper_path
            import os
            if not os.path.exists(apple_helper_path()):
                self._voice_check = False
                log.info("controllo della voce non attivo: manca il programma di supporto di Apple")
                return pcm, sr
            self._voice_check = AppleSTT({})
        best, best_score = (pcm, sr), -9.0
        t0 = time.monotonic()
        retries = int(h.get("voice_retries", 1))
        for attempt in range(1 + retries):
            try:
                heard = await self._voice_check.transcribe(resample(pcm, sr, 16000), 16000)
            except Exception as e:                                       # noqa: BLE001
                self._vc_fails = getattr(self, "_vc_fails", 0) + 1
                log.warning("controllo della voce non riuscito (%s)", str(e)[:120])
                getattr(self._voice_check, "close", lambda: None)()          # riparte pulito alla prossima frase; dopo 5 errori di fila si spegne
                if self._vc_fails >= 5:
                    self._voice_check = False
                return best[0], best[1]
            self._vc_fails = 0
            ok, sc, missing = voicecheck.score(spoken, heard, self._user_name())
            if sc > best_score:
                best, best_score = (pcm, sr), sc
            if ok:
                return pcm, sr
            log.info("voce: frase tagliata (mancano %s) -> la rifaccio [%r]", missing or "parole", spoken[:50])
            if time.monotonic() - t0 > 3.0 or attempt >= retries:
                break
            fine = max(20, int(self.router.tts_chunk(int(h.get("tts_chunk_chars", 30))) * 0.65))             # rifatta uguale verrebbe tagliata uguale: stavolta a pezzi piu' corti
            pcm, sr = await self._synth_parts(voicecheck.split_long(spoken, fine))
        return best[0], best[1]

    # ---------------------------------------------------------------- ciclo principale
    async def _audio_watchdog(self) -> None:
        """Se colleghi o scolleghi gli AirPods (o il microfono smette di mandare audio) riapre microfono e casse sul dispositivo giusto: prima Aria restava sorda fino al riavvio.

        Con lo schermo spento (Mac chiuso, o uno dei risvegli notturni «DarkWake» di macOS ogni ~15 minuti) il microfono NON manda audio, ed e' normale: riaprirlo non serve a niente,
        anzi (osservato: ~500 riaperture in 53 minuti, una ogni 6 secondi; ognuna accende e spegne l'indicatore del microfono di macOS e lo tiene sveglio con «PreventUserIdleSystemSleep»:
        il Mac non tornava a dormire e la barra dei menu, MenuBarAgent/ControlCenter, restava al 100 % fino al riavvio). Quindi: schermo spento e microfono muto -> si CHIUDE il microfono
        (il Mac puo' dormire) e si riapre quando lo schermo si riaccende (_power_saver); e, se proprio serve riaprire, a intervalli sempre piu' lunghi."""
        from . import audio, power
        if not hasattr(self.mic, "last_frame") or not hasattr(self.speaker, "start"):
            return                                                          # (i test e il collaudo da file non hanno schede audio)
        ids = audio.default_devices()
        a = self.cfg["audio"]
        follow = a.get("input_device") is None and a.get("output_device") is None
        bad = 0                                                             # quante volte di fila ha dovuto riaprire: se il sistema audio e' bloccato non lo si martella ogni 7 secondi
        reopened = time.monotonic()                                         # (dopo una riapertura last_frame vale «adesso» per finta: un microfono ancora muto sembra sano per 4 secondi, e il conteggio si azzerava)
        while True:
            await asyncio.sleep(3.0)
            if self._paused:
                continue                                                    # (microfono chiuso apposta: per la batteria o perche' lo schermo e' spento)
            now = audio.default_devices()
            why = audio.audio_problem(ids, now, time.monotonic() - self.mic.last_frame, self.speaker.playing or self.hub.state == State.SPEAKING, follow)
            if not why:
                if bad and time.monotonic() - reopened > 60.0:
                    bad = 0                                                 # solo dopo un minuto di audio vero ci si dimentica dei guasti
                continue
            if why == "ferma" and not self.in_session and power.display_asleep() is True:
                self._pause_listening(True, "sleep")                        # schermo spento e microfono muto: sta dormendo (o e' un risveglio notturno); chiudo e lascio dormire
                continue
            if bad:
                await asyncio.sleep(min(300.0, 5.0 * 2 ** bad))
            bad += 1
            log.warning("audio: %s -> riapro microfono e casse sul dispositivo predefinito", "il microfono non manda piu' niente" if why == "ferma" else "il dispositivo predefinito e' cambiato")
            try:
                await asyncio.to_thread(audio.reinit_audio, self.mic, self.speaker)
                reopened = time.monotonic()
                if getattr(self, "_aec", None) is not None:
                    self._aec.reset()                                       # un'altra stanza/altre casse: il filtro riparte
                ids = audio.default_devices()
            except Exception as e:                                          # noqa: BLE001
                log.warning("audio: non riesco a riaprire i dispositivi (%s)", str(e)[:120])
                ids = now
                await asyncio.sleep(10)

    async def _open_mic(self) -> None:
        """All'avvio il microfono puo' non aprirsi (al primo avvio macOS non ha ancora avuto il permesso, o la scheda audio e' occupata): si riprova a intervalli invece di cadere e
        ripartire con un errore ogni pochi secondi (osservato: 109 ripartenze di fila finche' il permesso non e' stato dato)."""
        n = 0
        while True:
            try:
                await self.mic.start()
                if n:
                    log.info("microfono aperto dopo %d tentativi", n)
                return
            except Exception as e:                                          # noqa: BLE001
                n += 1
                if n == 1 or n % 12 == 0:
                    log.warning("microfono non disponibile (%s): riprovo ogni pochi secondi. Se e' il primo avvio, dai il permesso Microfono ad Aria in Impostazioni di Sistema > Privacy e sicurezza.", str(e)[:100])
                await asyncio.sleep(min(10.0, 1.0 + n))

    async def run(self) -> None:
        await self._open_mic()
        self.speaker.start()
        self._bg = [asyncio.create_task(c) for c in (self._audio_watchdog(), self._power_saver(), self._prepare_fillers(), self._warm_screen(), self._prime_llm(), self._calendar_watch())]   # (riferimenti tenuti: asyncio tiene i compiti solo con riferimenti deboli)
        if hasattr(self.tools, "restore_timers"):
            try:
                n = await self.tools.restore_timers()                       # timer e sveglie rimasti da prima della chiusura
                if n:
                    log.info("riarmati %d timer", n)
            except Exception as e:                                          # noqa: BLE001
                log.warning("timer non riarmati: %s", e)
        log.info("Aria e' pronta: di' '%s'", self.cfg["wake"]["phrase"])
        try:
            while True:
                self._mic_filter(False)                                      # a riposo il microfono normale (il filtro eco costa batteria)
                await self.wait_for_wake()
                self._last_active = time.monotonic()
                self._mic_filter(True)                                       # in conversazione il filtro eco: si puo' interrompere Aria a voce
                await self.session()
        finally:
            await self.mic.stop()
            self.speaker.close()

    async def _power_saver(self, every: float = 5.0, after: float = 60.0) -> None:
        """A batteria, con lo schermo spento da un minuto e Aria a riposo, chiude il microfono: con il microfono aperto macOS non manda mai il Mac in stop da solo
        (coreaudiod lo tiene sveglio), e un Mac sveglio tutta la notte a batteria e' il consumo piu' grande di tutti. Riapre appena lo schermo si accende, il Mac va
        all'alimentatore o premi il tasto. `audio: sleep_on_battery: false` lo spegne (Aria ascolta sempre).
        Qui si riapre anche il microfono chiuso dal guardiano audio perche' il Mac dormiva (`_pause_why == "sleep"`): appena lo schermo si riaccende."""
        from . import power
        if not hasattr(self.mic, "close_sync") or not hasattr(self.speaker, "start"):
            return
        from . import profiles as P
        battery_rule = bool(self.cfg["audio"].get("sleep_on_battery", True))
        since = None
        while True:
            await asyncio.sleep(every)
            try:
                if self._paused and self._pause_why == "sleep":
                    if power.display_asleep() is not True:
                        self._pause_listening(False)                        # lo schermo e' tornato: si ascolta di nuovo
                    continue
                if not battery_rule:
                    continue
                idle = not self.in_session and self.hub.state == State.IDLE and not self.speaker.playing
                allowed = P.get_powers(self.cfg.get("_config_path")).get("battery_rest", True) if self.cfg.get("_config_path") else True      # (interruttore nelle Impostazioni)
                save = idle and allowed and power.on_battery() is True and power.display_asleep() is True
                if save:
                    since = since or time.monotonic()
                    if not self._paused and time.monotonic() - since >= after:
                        self._pause_listening(True)
                else:
                    since = None
                    if self._paused and (not allowed or power.on_battery() is not True or power.display_asleep() is not True):
                        self._pause_listening(False)
            except Exception as e:                                          # noqa: BLE001
                log.warning("risparmio batteria: %s", str(e)[:100])

    def _pause_listening(self, on: bool, why: str = "battery") -> None:
        if on == self._paused:
            return
        try:
            if on:
                self.mic.close_sync()
                self._pause_why = why
                if why == "sleep":
                    log.info("schermo spento e microfono muto: il Mac dorme -> chiudo il microfono (si riapre con lo schermo)")
                else:
                    log.info("risparmio batteria: schermo spento e Mac a batteria -> smetto di ascoltare (il Mac puo' andare in stop)")
            else:
                self.mic.start_sync()
                self.mic.last_frame = time.monotonic()
                log.info("riprendo ad ascoltare")
                self._pause_why = None
            self._paused = on
            self.hub.set_info(paused=on)
        except Exception as e:                                              # noqa: BLE001
            log.warning("non riesco a %s il microfono (%s)", "chiudere" if on else "riaprire", str(e)[:100])

    def _bg_once(self, coro) -> None:
        """Un lavoro in sottofondo che finisce da solo: il riferimento si tiene finche' non ha finito."""
        tasks = self.__dict__.setdefault("_bg_tasks", set())
        t = asyncio.create_task(coro)
        tasks.add(t)
        t.add_done_callback(tasks.discard)

    def _mic_filter(self, on: bool) -> None:
        fn = getattr(self.mic, "engage" if on else "release", None)
        if fn is not None:
            try:
                fn()
            except Exception as e:                                          # noqa: BLE001
                log.warning("filtro eco del microfono: %s", str(e)[:100])

    async def _warm_screen(self) -> None:
        """Se l'OCR del Mac e' acceso, lo tiene «caldo»: macOS prepara il suo modello alla prima lettura (anche un minuto: misurato 59 s dopo ~10 minuti di pausa, 0,3 s subito dopo) e,
        se non lo si usa per un po', lo butta via. Una lettura minuscola ogni paio di minuti (0,1 s) fa si' che la prima richiesta vera sia veloce."""
        await asyncio.sleep(20)                                                 # dopo che il chatbot si e' caricato
        every = float((self.cfg.get("screen") or {}).get("keep_warm_s", 150))
        while True:
            try:
                from . import power
                if (time.monotonic() - self._last_active < 1800.0 and getattr(self.tools, "_screen_engine", lambda: None)() == "mac"           # (solo se la usi: a riposo non sveglia il Mac ogni due minuti)
                        and power.display_asleep() is not True                       # (mai nei risvegli notturni: il clock monotonico non conta il tempo di sonno, la «mezz'ora» durerebbe tutta la notte)
                        and self.tools._ocr_helper().available() and not self._tool_busy):
                    await self.tools._ocr_helper().warmup()
            except Exception as e:                                              # noqa: BLE001
                log.info("OCR del Mac: riscaldamento saltato (%s)", str(e)[:100])
            await asyncio.sleep(max(30.0, every))

    async def _prime_llm(self) -> None:
        """Se il chatbot e' interno (MLX), tiene gia' in cache il carattere di Aria: la prima risposta non lo rielabora."""
        import datetime as dt
        for _ in range(120):                                         # aspetta che il chatbot sia stato creato e caricato dal riscaldamento
            llms = [o for o in self.router.objects("llm") if hasattr(o, "prime")]
            if llms and getattr(llms[0], "model", None) is not None:
                break
            await asyncio.sleep(1.0)
        else:
            return
        a = self._build_system(self.persona, self.cfg, "", dt.datetime(2000, 1, 3, 4, 5))
        b = self._build_system(self.persona, self.cfg, "", dt.datetime(2031, 12, 29, 21, 47))
        for llm in llms:
            try:
                n = await llm.prime(a, b)
                log.info("chatbot scaldato: %d token del carattere di Aria in cache", n)
            except Exception as e:                                   # noqa: BLE001
                log.warning("scaldamento del chatbot non riuscito: %s", e)

    def _current_voice(self) -> str:
        for tts in self.router.objects("tts"):
            if getattr(tts, "voice", None):
                return str(tts.voice)
        return ""

    async def _prepare_fillers(self) -> None:
        """Intercalari parlati ("Mh, vediamo."): solo se turn.filler_after_ms > 0. Sono legati alla voce con cui sono stati generati."""
        self.fillers = []
        if not self.t.get("filler_after_ms") or self.text_only:
            return
        voice = self._current_voice()
        kinds = [f for fs in arbiter.filler_kinds().values() for f in fs]       # CONV-02: anche quelli adatti a cosa si e' detto (una domanda, un parere, un racconto…)
        for f in dict.fromkeys(_fillers() + kinds + _tool_fillers()):
            try:
                self.fillers.append((f, *await self.router.synthesize(f), voice))
            except Exception as e:                                  # noqa: BLE001
                log.debug("filler non generato (%s)", e)
                return

    def _filler(self, tool: bool = False, kind: str | None = None):
        """Un riempitivo gia' pronto, con la voce di adesso. Per gli strumenti uno dei loro; altrimenti uno adatto a cosa si e' detto (CONV-02: `kind` e'
        «domanda», «parere», «racconto» o «spiega», vedi arbiter.filler_kind), mai lo stesso della volta prima."""
        v = self._current_voice()
        tool_set = set(_tool_fillers())
        pool = [x for x in self.fillers if (x[0] in tool_set) == tool and x[3] == v]      # mai con una voce diversa da quella scelta
        if not tool:
            fit = arbiter.filler_kinds().get(kind or "", []) or _fillers()
            pool = [x for x in pool if x[0] in fit] or pool
        pool = [x for x in pool if x[0] != self._last_filler] or pool
        if not pool:
            return None
        f = self._rng.choice(pool)
        self._last_filler = f[0]
        return f

    # ---------------------------------------------------------------- attesa
    async def wait_for_wake(self) -> None:
        self.hub.set_state(State.IDLE)
        self.hub.set_level(0.0)
        self.ring.clear()
        self.mic.flush()
        if self.cfg["wake"].get("mode") == "stt":
            return await self._wait_wake_stt()
        async for frame in self.mic.frames():
            self.ring.append(frame)
            self._track_floor(frame)
            if self._wake_req:
                self._wake_req = False
                self._voice_wake = False
                self.hub.set_state(State.LISTENING)
                return
            if not self.muted and self.wake.feed(frame) and await self._verify_wake():
                self._voice_wake = True
                return

    def _track_floor(self, frame: np.ndarray) -> None:
        """VOCE-04: il rumore di fondo della stanza, misurato mentre Aria aspetta (un minimo che scende in fretta e risale piano, in circa un minuto:
        le voci e i colpi non lo spostano). Serve a parlare piu' piano in una stanza silenziosa."""
        self._floor_n += 1
        if self._floor_n % 4:
            return
        try:
            x = np.asarray(frame, dtype=np.float32)
            db = 20.0 * float(np.log10(float(np.sqrt(np.mean(x * x))) / 32768.0 + 1e-9))
        except (TypeError, ValueError):
            return
        f = self._floor_db
        self._floor_db = db if f is None else (0.7 * f + 0.3 * db if db < f else 0.998 * f + 0.002 * db)

    def _quiet_room(self) -> bool:
        lim = float(self.cfg["audio"].get("quiet_room_db", -58.0))
        return self._floor_db is not None and self._floor_db < lim

    def _boost(self, frame: np.ndarray) -> np.ndarray:
        """Il fotogramma per il rilevatore di voce: se l'utente parla piano lo si alza (a Whisper l'audio arriva comunque normalizzato). Senza, il rilevatore
        si accorge della voce con 200-300 ms di ritardo e l'inizio della parola va perso."""
        g = self.cfg.get("vad", {}).get("gain", "auto")
        g = self._vad_gain if g == "auto" else float(g)
        if g <= 1.05:
            return frame
        return np.clip(frame.astype(np.float32) * g, -32768, 32767).astype(np.int16)

    def _learn_level(self, audio: np.ndarray) -> None:
        """Dopo ogni frase: quanto parla piano? (rms in dB) -> il volume dato al rilevatore la prossima volta, tra 1x e 4x."""
        x = audio.astype(np.float32) / 32768.0
        if len(x) == 0:
            return
        rms_db = 20 * float(np.log10(float(np.sqrt(np.mean(x * x))) + 1e-9))
        target = max(1.0, min(4.0, 10 ** ((-30.0 - rms_db) / 20)))
        self._vad_gain = 0.5 * self._vad_gain + 0.5 * target

    async def _wait_wake_stt(self) -> None:
        """Senza modello addestrato: segmenta il parlato con il VAD, trascrive ogni frase breve e cerca 'hey aria'.
        Piu' pesante del modello dedicato, ma funziona subito. Il resto della frase diventa il primo comando."""
        phrase = self.cfg["wake"]["phrase"]
        ep = Endpointer(FRAME_MS, 96, 500, 200, 4.0, 0, self.cfg["vad"]["threshold"], 0.35)
        vad = self.idle_vad or self.vad                                  # (quello leggero: qui si aspetta tutto il giorno)
        vad.reset()
        preroll: deque = deque(maxlen=int(self.t["preroll_ms"] / FRAME_MS))
        frames: list[np.ndarray] = []
        speaking = False
        async for frame in self.mic.frames():
            if self._wake_req:
                self._wake_req = False
                self._voice_wake = False
                self.hub.set_state(State.LISTENING)
                return
            if self.muted:
                continue
            ev = ep.push(vad.prob(self._boost(frame)))
            if not speaking:
                preroll.append(frame)
                self._track_floor(frame)
            if ev == "start":
                speaking, frames = True, list(preroll)
            elif speaking:
                frames.append(frame)
            if ev == "end":
                speaking = False
                try:
                    stt = self.wake_stt or self.router
                    text = await stt.transcribe(np.concatenate(frames), self.cfg["audio"]["input_rate"])
                except Exception as e:                                  # noqa: BLE001
                    log.warning("riconoscimento (attesa) fallito: %s", e)
                    ep.reset()                                          # (senza: l'Endpointer restava in «fine frase» e ritentava a OGNI blocco la stessa frase:
                    frames = []                                         #  1157 errori in 47 s, mentre il riconoscimento si stava riavviando)
                    await asyncio.sleep(0.5)
                    continue
                if matches_phrase(text, phrase, 0.72):
                    rest = strip_wake(text, phrase).strip()
                    self.pending_text = rest if rest and rest != text.strip() else None
                    log.info("wake word (stt): %r", text)
                    self._voice_wake = True
                    self.hub.set_state(State.LISTENING)
                    return
                ep.reset()

    async def _verify_wake(self) -> bool:
        w = self.cfg["wake"]
        self.hub.set_state(State.LISTENING)                        # reazione immediata, poi si controlla
        if not w.get("verify_with_stt", True) or not hasattr(self.wake, "last_score"):
            return True
        try:
            audio = np.concatenate(list(self.ring))
            text = await self.router.transcribe(audio, self.cfg["audio"]["input_rate"])
        except Exception as e:                                      # noqa: BLE001
            log.warning("verifica wake word non riuscita (%s): accetto", e)
            return True
        ok = matches_phrase(text, w["phrase"], 0.6)
        log.info("wake word %s (score %.2f, sentito: %r)", "OK" if ok else "RIFIUTATO", getattr(self.wake, "last_score", 0), text)
        if not ok:
            self.hub.set_state(State.IDLE)
        return ok

    # ---------------------------------------------------------------- sessione
    async def session(self) -> None:
        self.in_session = True
        if self._metro_halt():
            self._metro_was = time.time()                                       # SAPERE-09: chiamarla ferma il metronomo (i clic non devono finire nel microfono)
        if self._alarm_stop is not None:
            self._alarm_stop.set()                                              # l'ha chiamata a voce durante la sveglia: e' sveglio
        if self.memory is not None and hasattr(self.memory, "place_keys"):
            from . import intent_memo
            intent_memo.KNOWN.update(self.memory.place_keys())                 # «dov'e' la bici?» e' una domanda di memoria solo se la bici e' tra le cose segnate
        ctx = self.memory.context(None, self.cfg["memory"]["max_facts_in_prompt"], include_last=True, use_name="niente_nome" not in self._prefs()) if self.memory else ""
        self.sys_prompt = self._build_system(self.persona, self.cfg, "\n".join(x for x in (ctx, *self._pref_notes()) if x))
        self._callback_done = False
        self.history = []
        self._rhythm_prev = None                                       # la mossa del turno prima (un parere si difende anche alla frase dopo)
        self._said_goodbye = False
        self.pending, self._weather_day, self._asked_session, self._hint = None, None, False, ""
        self._drop_confirm(None, everything=True)                                # (gettoni di una conversazione di prima: mai validi in questa)
        self.pending_confirm, self.pending_slot, self._list_ctx, self._turn_no = None, None, None, 0
        self._hands_ctx = self._hands_pre = None
        self._last_query, self._last_power, self._made = None, None, None
        self._unclear = 0
        self._delicate = self._crisis_seen = False
        self._cut = self._resume = self._repair = self._resume_quiet = None
        self._doubt_at = -99
        self._arb.reset()                                                       # il registro delle domande e gli argomenti proposti valgono per una conversazione
        self._voice_mood = None
        carry, first, empties = None, True, 0
        self._stop_evt.clear()                                                  # (uno stop di prima non deve chiudere questa conversazione; uno premuto DURANTE si'')
        try:
            if self._mode is not None and not self._mode.alive():
                self._mode = None
            if self._mode is not None and self._mode.answer:                    # blocco 5: un gioco ancora aperto: lo dice subito, cosi' «che tempo fa?» non diventa una risposta in silenzio
                self._play_chime(CHIME_WAKE)
                await self._say(self._mode.reminder(), remember=False)
            elif self._voice_wake and not self.pending_text and self.cfg.get("human", {}).get("greet", True):
                if self.text_only:
                    self._play_chime(CHIME_WAKE)                                # (nessuna voce che risponda: il «din» dice che ti ha sentito)
                await self._greet()                                             # chiamata a voce, senza una richiesta: risponde come una persona
            else:
                self._play_chime(CHIME_WAKE)
            while True:
                audio = None
                hl = self._hear_lang()                                          # SAPERE-05: in pratica d'inglese si ascolta in inglese (la lingua di Aria non cambia)
                self._heard_lang = None                                         # (SAPERE-06: «auto», l'interprete: la lingua la dice il riconoscimento)
                if self.pending_text:
                    text, self.pending_text = self.pending_text, None
                else:
                    audio = await self.listen(self._listen_wait(first), carry)
                    carry = None
                    if audio is None:
                        break
                    if self._mode is not None and getattr(self._mode, "hears", False) and self._mode.alive():
                        f0 = await asyncio.to_thread(musicale.detect_pitch, audio, self.cfg["audio"]["input_rate"])     # SAPERE-09: l'accordatore ascolta il suono, non le parole
                        if f0 is not None:                                       #  (e la registrazione non si salva mai)
                            log.info("(accordatore: %.1f Hz)", f0)
                            first = False
                            self._mode.touch()
                            carry = await self._mode_speak(self._mode, None, self._mode.heard(f0))
                            if self._stop_evt.is_set():
                                break
                            continue
                    self.hub.set_state(State.THINKING)
                    try:
                        text = strip_wake(await self._transcribe(audio, hl), self.cfg["wake"]["phrase"])
                        unfinished = (dialog.looks_unfinished_in(text, self._resolve_heard(hl, text)) if hl is not None      # (SAPERE-05/06: con le regole della sua lingua)
                                      else (dialog.looks_unfinished(text) and not intent_sapere.is_complete(text)) or (self.pending_slot is None and intent_mani.a_meta(text)))     # («scrivi nel campo di testo»… e poi il testo)
                        if text.strip() and unfinished:                         # si e' fermato a meta' frase («e poi…»): gli lascia un attimo per continuare («dammi il la» e' intera)
                            more = await self.listen(float(self.t.get("continue_wait_s", 1.8)))
                            if more is not None:
                                self.hub.set_state(State.THINKING)
                                gap = np.zeros(int(0.2 * self.cfg["audio"]["input_rate"]), dtype=audio.dtype)
                                audio = np.concatenate([audio, gap, more])
                                text = strip_wake(await self._transcribe(audio, hl), self.cfg["wake"]["phrase"])
                    except Exception as e:                              # noqa: BLE001
                        log.error("riconoscimento vocale: %s", e)
                        self._play_chime(CHIME_ERROR)
                        break
                first = False
                self.hub.set_state(State.THINKING)
                if hl is not None:
                    hl = self._resolve_heard(hl, text)                          # SAPERE-06: l'interprete sa adesso in che lingua era la frase
                    if getattr(self._mode, "quiet", False):
                        log.info("TU (%s): (%d caratteri)", hl, len(text))      # (l'interprete: anche parole di altri, nel registro solo quanti caratteri)
                    else:
                        log.info("TU (%s): %s", hl, text)                       # (in pratica d'inglese: niente correzioni dell'italiano, niente registrazioni per la taratura)
                else:
                    text = self._fix_heard(text)
                    if audio is not None and not getattr(self._mode, "hears", False):      # (con l'accordatore aperto le registrazioni non si salvano mai)
                        self._record_utterance(audio, text)
                    else:
                        log.info("TU: %s", text)
                crisis_on = bool(text.strip()) and self.cfg.get("human", {}).get("crisis", True)
                level = (self._crisis_both(text) if hl else crisis.level(text)) if crisis_on else None
                fm = self._mode if hl is not None else None                     # (la modalita' in un'altra lingua: pratica d'inglese o interprete)
                heard, others = hl, bool(getattr(fm, "other_person", False))
                theirs = others and heard not in (None, i18n.language())       # SAPERE-06: detta nell'altra lingua all'interprete: forse dall'altra persona
                left_practice = hl is not None and level is not None and not (level == "giu" and getattr(fm, "stays_on_low", False))
                if left_practice:                                               # un momento delicato in pratica d'inglese: si torna all'italiano (l'interprete traduce
                    log.info("(modalita' %s: chiusa, momento delicato)", getattr(self._mode, "name", "?"))      #  una frase triste: si chiude solo per il pericolo)
                    self._mode, hl = None, None
                if level == "rischio":                                          # CONV-14: prima di tutto il resto (anche del «puoi ripetere?»): un testo fisso con chi chiamare
                    if not getattr(fm, "quiet", False):
                        self.hub.transcript("user", text)
                    self._unclear, empties = 0, 0
                    self._drop_confirm(self.pending_confirm)
                    self.pending_confirm = self.pending_slot = self.pending = None
                    self._mode = None                                           # (niente giochi ne' ricette dopo una frase cosi')
                    if not theirs:
                        self._user_said(text, keep=False)                       # (le parole dell'altra persona non vanno in cronologia)
                    again, self._crisis_seen, self._delicate, self._rhythm = self._crisis_seen, True, True, None
                    self._voice_mood = "giu"                                    # CONV-13: la voce piu' lenta e morbida (e i numeri si capiscono meglio)
                    log.info("(momento delicato: risposta fissa con chi chiamare%s)", ", anche nella lingua di chi l'ha detta" if theirs else "")
                    if theirs:
                        await self._say(Line(crisis.reply(False, heard), heard), remember=False)
                    await self._say(crisis.reply(again))
                    carry = None
                    continue
                if level == "giu":
                    self._delicate = True                                       # sta molto giu': da qui in poi conversazione delicata (niente ironia, niente intercalari)
                    if left_practice:                                           # (detto in inglese: una frase fissa in italiano, non una risposta del chatbot nella lingua sbagliata)
                        self.hub.transcript("user", text)
                        self._unclear, empties = 0, 0
                        self._user_said(text, keep=False)
                        self._voice_mood = "giu"
                        await self._say("Lasciamo stare l'inglese, per adesso. Sono qui: dimmi pure, anche in italiano.")
                        carry = None
                        continue
                if hl is not None:                                              # SAPERE-05: una frase della pratica d'inglese (niente riparazioni, dubbi, conferme, comandi)
                    how, fcarry = await self._foreign_turn(text, audio, hl)
                    if how == "break":
                        break
                    if how == "empty":
                        empties += 1
                        if empties >= 2:
                            break
                        continue
                    empties, carry = 0, fcarry
                    if self._stop_evt.is_set() or self._end_now:
                        break
                    continue
                cut = self._live_cut()
                if cut is not None and self.cfg.get("human", {}).get("resume", True):     # VOCE-09: l'aveva appena interrotta
                    garbled = bool(text.strip()) and audio is not None and not dialog.is_resume(text) and self._low_confidence(text)
                    if not text.strip() or dialog.is_attention(text) or garbled:
                        self._cut = cut                                         # il resto resta da parte: puo' ancora dire «continua»
                        if not cut["asked"]:                                    # «aspetta», «scusa», o niente di chiaro: cede la parola
                            cut["asked"] = True
                            if text.strip():
                                self.hub.transcript("user", text)
                                self._user_said(text, keep=False)
                            self._unclear, empties = 0, 0
                            await self._say(dialog.yield_reply(text, self._last_closing))
                            carry = None
                            continue
                    elif dialog.is_resume(text) and cut["rest"]:              # «continua», «dicevi?»: riprende dalla frase tagliata (senza chatbot)
                        self.hub.transcript("user", text)
                        self._unclear, empties = 0, 0
                        self._user_said(text, keep=False)
                        self._resume, self._rhythm = list(cut["rest"]), None
                        self._resume_quiet = cut.get("quiet")                   # (se era testo di altri, si riprende come tale: detto, mai scritto)
                        self._resume_off = bool(cut.get("off"))                 # (e se era di una modalita', fuori dalla cronologia)
                        log.info("(riprende dalla frase tagliata)")
                        carry = await self.respond()
                        if self._stop_evt.is_set():
                            break
                        continue
                    else:
                        cut["turns"] = cut.get("turns", 0) + 1                  # una richiesta di mezzo («aspetta, alza il volume»): il resto resta da parte ancora un po'
                        self._cut = cut
                rep, self._repair = self._repair, None
                trusted = False
                if rep is not None and text.strip() and (is_stop_command(text) or dialog.is_farewell(text) or dialog.is_dismissal(text) or dialog.is_thanks(text)
                                                         or intent.sure(text) is not None):
                    rep = None                                                  # «basta», «ciao», «alza il volume»: non e' la risposta, si tratta normalmente
                if rep is not None and text.strip():                            # CONV-08: la risposta a «Scusa, a Corriva?» / «Hai detto «…»?»
                    kind, fix = dialog.repair_answer(text, rep.get("prev", ""), rep.get("word") or "")
                    fixed = dialog.splice(rep["text"], rep["word"], fix) if kind == "fix" and rep.get("word") else None
                    if kind == "yes" or fixed:
                        log.info("(riparazione: «%s» → %s)", text.strip(), fixed or "confermata")
                        text, trusted = fixed or rep["text"], True              # si va avanti con la frase giusta, come se l'avesse detta cosi'
                    elif kind == "no":
                        self.hub.transcript("user", text)
                        await self._say(dialog.redo_reply(self._last_closing), remember=False)
                        carry = None
                        continue
                    elif kind == "fix" and not rep.get("word"):
                        text = fix                                              # «no, metti un timer di cinque minuti»: la frase giusta e' il resto
                ask_again = self.cfg.get("human", {}).get("ask_again", True)
                if audio is not None and text.strip() and ask_again and not trusted and self._low_confidence(text):
                    self._unclear += 1                                          # il riconoscimento stesso non e' sicuro: meglio chiedere che rispondere a qualcosa che non hai detto
                    log.info("(poco chiaro: %s) chiede di ripetere", self._stt_conf())
                    if self._unclear <= 2:
                        act = intent.detect(text) if self.pending_slot is None and self.pending_confirm is None and len(text.split()) <= 14 else None
                        if act is not None and act.name != "NON_SO":            # CONV-08: una richiesta capita ma incerta: la ripete e chiede conferma
                            self._repair = {"text": text, "word": None}
                            self.hub.transcript("user", text)
                            await self._say(dialog.echo_question(text, self._last_closing), remember=False)
                        else:
                            await self._say(dialog.unclear_reply(self._unclear - 1, self._last_closing))
                        carry = None
                        continue
                else:
                    self._unclear = 0
                    d = (self._doubt(text) if audio is not None and text.strip() and ask_again and not trusted and self.pending_slot is None
                         and self.pending_confirm is None and self._turn_no - self._doubt_at >= 3 and not self._delicate and not style.detect_mood(text) else None)
                    if d:                                                       # CONV-08: capito tutto tranne una parola: chiede quella («Scusa, a Corriva?»)
                        self._doubt_at = self._turn_no
                        self._repair = {"text": text, "word": d[1], "prev": d[0]}
                        self.hub.transcript("user", text)
                        log.info("(una parola incerta: «%s») la chiede", d[1])
                        await self._say(dialog.doubt_question(d[0], d[1], self._last_closing), remember=False)
                        carry = None
                        continue
                if text.strip():
                    self.hub.transcript("user", text)
                if not text.strip():
                    empties += 1
                    if empties >= 2:
                        break
                    continue
                empties = 0
                if is_stop_command(text):
                    self.speaker.stop()
                    if self._mode is not None:
                        log.info("(modalita' %s: chiusa con lo stop)", self._mode.name)
                    self._mode = None                                           # «basta», «stop»: chiude anche il gioco o la ricetta
                    await self._stop_media(text)                                # «basta musica», «stop the radio»: la musica si ferma davvero (prima finiva solo la conversazione)
                    break
                if self.pending_confirm is not None and self.pending_confirm.name in confirm.STRICT:
                    action, self.pending_confirm = self.pending_confirm, None           # (blocco 4) telefonare, mandare, stampare, chiudere, premere: solo con un «sì» pieno
                    if action.name == "MANI_OK" and confirm.is_yes(text, action.name):
                        carry = await self._hands_turn(text, action)                     # (dopo il «sì» possono restare altre mosse)
                        if self._stop_evt.is_set():
                            break
                        continue
                    if confirm.is_yes(text, action.name):
                        self._user_said(text, keep=False)
                        out = await self.tools.run(action)                               # la risposta dello strumento e' gia' la conferma («Ok, chiamo la mamma.»)
                        await self._say(out, quiet=action.name if action.name in UNTRUSTED_TOOLS else None)   # (BASE-03: quella di un'estensione e' testo di altri)
                        carry = None
                        continue
                    self._drop_confirm(action)                                           # qualunque altra risposta brucia il gettone: l'azione non parte piu'
                    if confirm.is_no(text) or confirm.half_yes(text):
                        self._user_said(text, keep=False)
                        await self._say(confirm.cancelled(action.name) if confirm.is_no(text) else confirm.not_done())
                        carry = None
                        continue                                                         # altrimenti e' un'altra richiesta: si tratta normalmente (l'azione NON e' partita)
                if self.pending_confirm is not None:
                    action, self.pending_confirm = self.pending_confirm, None
                    t = normalize(text)
                    if (_YES_EN if i18n.is_en() else _YES).match(t):
                        self._user_said(text, keep=False)
                        await self._say(i18n.pick("Ok, la eseguo.", "Okay, running it."))
                        await self._say(await self.tools.run(action))
                        carry = None
                        continue
                    if (_NO_EN if i18n.is_en() else _NO).match(t):
                        self._user_said(text, keep=False)
                        await self._say(i18n.pick("Va bene, non la eseguo.", "Alright, I won't run it."))
                        carry = None
                        continue                                                 # altrimenti e' un'altra richiesta: si tratta normalmente
                if self._metro_was and time.time() - self._metro_was < 90 and self.pending_slot is None and self.pending is None and not self._crisis_seen:
                    mcall = intent_sapere.metro_followup(text)                   # SAPERE-09: «più veloce», «a 100», «riprendi» subito dopo aver fermato il metronomo
                    self._metro_was = 0.0                                        # (vale solo la prima frase: dopo, «più veloce» torna la voce e «vai» un sì)
                    if mcall is not None:
                        self._user_said(text, keep=False)
                        log.info("STRUMENTO %s(%s) (metronomo appena fermato)", mcall.name, mcall.arg)
                        res = await self.tools.run(mcall)
                        await self._say(res, remember=False)
                        self._take_sound(mcall.name)
                        if self._end_now:
                            break
                        carry = None
                        continue
                if self.pending_slot is None and self.pending is None and not self._crisis_seen and self._mode is None and (again := self._hands_again(text)) is not None:
                    carry = await self._hands_turn(text, again)
                    if self._stop_evt.is_set():
                        break
                    continue
                if self.pending_slot is None and self.pending is None and not self._crisis_seen:
                    handled, mcarry = await self._mode_act(text)                 # blocco 5: cucina passo passo, indovinelli… (le frasi in modalita' non vanno oltre)
                    if handled:
                        carry = mcarry
                        if self._stop_evt.is_set() or self._end_now:             # (SAPERE-10: un avviso da dare ferma la lettura e chiude la conversazione)
                            break
                        continue
                if self.pending_slot is None and self.pending is None and not self._delicate and not self._crisis_seen:
                    act = await self._chain_act(text)                            # 0.5: frasi tue (BASE-02), «buonanotte»/«buongiorno» (GIORNO-03), due comandi in una frase (GIORNO-04)
                    if act == "end":
                        break
                    if act:
                        carry = None
                        continue
                if self.pending_slot is None and self.pending is None and self.cfg.get("human", {}).get("dialog_acts", True):
                    act = await self._dialog_act(text)                           # saluti, grazie, «ok», risate, «come?»: risposte da persona, senza chatbot
                    if act == "end":
                        break
                    if act:
                        carry = None
                        continue
                ack, rewrite = self._learn(text)
                said = text
                if rewrite:
                    text = rewrite
                self._user_said(text, said=said)
                self._refresh_prompt(text)
                if ack:                                                     # presentazione/risposta alla domanda: risponde Aria, senza modello (niente invenzioni)
                    self._rhythm, self._arb.plan = None, arbiter.Plan()
                    await self._say(ack)
                    carry = None
                    continue
                carry = await self.respond()
                if self._stop_evt.is_set():                                 # "stop" dal tasto/menu: chiude la conversazione
                    break
                if self._end_now:                                           # SAPERE-09: «metronomo a 90»: parte a conversazione finita
                    break
                if carry is None:
                    await self._maybe_ask()
        finally:
            self.in_session = False
            self._voice_wake = False
            self._end_now = False
            self._metro_was = 0.0                                               # (il «più veloce» per il metronomo vale solo in questa conversazione)
            self._last_end = time.time()
            if not self._said_goodbye:                                          # dopo «buonanotte!» un suono di chiusura sarebbe fuori posto
                self._play_chime(CHIME_DONE)
            self.hub.set_state(State.IDLE)
            if self._metro_next is not None:
                bpm, beats = self._metro_next
                self._metro_next, self._metro_was = None, 0.0
                self._metro_start(bpm, beats)
            self._keep_last_topic()
            if self.memory and sum(1 for m in self.history if m["role"] == "user") >= 2 and not self._delicate:
                self._bg_once(self._remember_session(list(self.history)))

    def _stt_conf(self) -> dict | None:
        for o in self.router.objects("stt"):
            c = getattr(o, "last_conf", None)
            if c:
                return c
        return None

    def _low_confidence(self, text: str) -> bool:
        """True se la dettatura e' probabilmente sbagliata: Whisper e' poco sicuro (avg_logprob basso), ripete lo stesso pezzo, o esce spazzatura.
        Soglie tarate sulle frasi vere dell'utente: quelle giuste stanno tra -0.1 e -0.65, gli errori ('Corriva', 'Quella', rumore) sotto -0.8."""
        if "\ufffd" in text or not re.search(r"[A-Za-zÀ-ÿ]{2}", text):
            m = self._mode                                                      # (in un gioco un numero da solo e' una risposta: «366», «90»)
            return not (m is not None and m.answer and re.fullmatch(r"\s*\d{1,4}[.!?]?\s*", text))
        c = self._stt_conf()
        if not c:
            return False
        if "words" in c:                                                        # Apple, parola per parola (CONV-08): incerta su meta' frase
            cs = [x for _w, x in c["words"]]
            return c["mean"] < 0.55 or (len(cs) >= 3 and sum(1 for x in cs if x < 0.5) / len(cs) > 0.4)
        if "avg_logprob" not in c:
            return False
        limit = -0.9 if len(text.split()) <= 12 else -1.1
        return c["avg_logprob"] < limit or c.get("compression", 1.0) > 2.4

    _DOUBT_SKIP = {"il", "lo", "la", "i", "gli", "le", "un", "uno", "una", "di", "da", "in", "con", "su", "per", "tra", "fra", "che", "non", "mi", "ti", "si", "ci", "vi",
                   "the", "an", "of", "to", "on", "and", "or", "but", "you", "is", "it", "was", "are", "and", "eh", "ehm", "uhm", "mmh", "allora", "cioe", "tipo"}

    def _doubt(self, text: str) -> tuple[str, str] | None:
        """CONV-08: una sola parola incerta in una frase capita bene («sono andato a [Corriva] con la bici»): (parola prima, parola incerta). Serve la sicurezza
        parola per parola (il riconoscimento di Apple); niente se la frase e' corta, se le parole incerte sono piu' d'una o se il resto non e' sicuro."""
        c = self._stt_conf()
        if not c or "words" not in c or len(c["words"]) < 4:
            return None
        h = self.cfg.get("human", {})
        thr = float(h.get("repair_word_conf", 0.45))                              # tarate sulle frasi vere: parole comuni giuste anche a 0,6 («prova», «Non»)
        thr_key = float(h.get("repair_name_conf", 0.7))                           # i nomi (maiuscola a meta' frase) e i numeri contano di piu': si chiede prima
        words = c["words"]

        def key(i: int, w: str) -> bool:
            w = w.strip(".,;:!?«»\"'()")
            return bool(re.fullmatch(r"\d+(?:[.,:]\d+)?", w)) or (i > 0 and w[:1].isupper() and not w.isupper())
        doubtful = [i for i, (w, x) in enumerate(words) if x < (thr_key if key(i, w) else thr)]
        if len(doubtful) != 1:
            return None
        i = doubtful[0]
        if i == 0:
            return None                                                         # la prima parola esce spesso incerta (l'attacco della voce) ed e' quasi sempre giusta
        w = words[i][0].strip(".,;:!?«»\"'()")
        names = {"aria", normalize(self._user_name() or "")}
        if len(w) < 3 and not w.isdigit() or normalize(w) in self._DOUBT_SKIP or normalize(w) in names or not re.search(rf"\b{re.escape(w)}\b", text, flags=re.I):
            return None
        others = sorted(x for j, (_w, x) in enumerate(words) if j != i)
        if others[len(others) // 2] < 0.85:
            return None
        return (words[i - 1][0].strip(".,;:!?«»\"'()") if i > 0 else ""), w

    # ---------------------------------------------------------------- memoria della 0.5 (blocco 2)
    def _user_said(self, text: str, keep: bool = True, said: str | None = None) -> None:
        """Ogni frase dell'utente passa da qui: la storia della conversazione e (solo parole sue, mai i comandi, mai in modalita' privata) il
        registro delle cose dette, per «quando ti ho parlato di…?» (MEMO-04) e per riprendere un discorso di giorni fa (CONV-11)."""
        self.history.append({"role": "user", "content": text})
        if not keep or self.memory is None or not hasattr(self.memory, "add_said") or self._private():
            return
        if self.pending_slot is not None:                                       # la risposta a «che cosa?»/«compitala»: un pezzo di comando, non un racconto
            return
        if not self.cfg.get("memory", {}).get("said_log", True):
            return
        t = (said or text).strip()
        if len(t.split()) < 4 or intent.detect(t) is not None or crisis.level(t) is not None:
            return                                                              # (le frasi dei momenti giu' non si ricordano: non devono tornare fuori tra due settimane)
        try:
            self.memory.add_said(t)
        except Exception as e:                                                  # noqa: BLE001
            log.debug("registro delle frasi: %s", e)

    def _private(self) -> bool:
        try:
            return bool(self.memory is not None and getattr(self.memory, "private", False))
        except Exception:                                                       # noqa: BLE001
            return False

    def _prefs(self) -> set[str]:
        fn = getattr(self.tools, "reply_prefs", None)
        try:
            return set(fn()) if fn else set()
        except Exception:                                                       # noqa: BLE001
            return set()

    def _pref_notes(self) -> list[str]:
        fn = getattr(self.tools, "pref_hints", None)
        try:
            return list(fn()) if fn else []
        except Exception:                                                       # noqa: BLE001
            return []

    def _learned_words(self) -> list[dict]:
        fn = getattr(self.tools, "learned_words", None)
        try:
            return list(fn()) if fn else []
        except Exception:                                                       # noqa: BLE001
            return []

    def _spoken_name(self) -> str | None:
        """Il nome da usare nelle frasi fatte (saluti, congedi): nessuno se ti ha chiesto di non chiamarlo per nome."""
        return None if "niente_nome" in self._prefs() else self._user_name()

    def _learn_private(self, text: str) -> tuple[str | None, str | None]:
        """In modalita' privata non si impara niente: se si presenta lo saluta (dicendo che non se lo segna); se rispondeva alla domanda sulla
        citta' per il meteo, il meteo si chiede con la citta' dentro la frase (senza scriverla da nessuna parte)."""
        pending, self.pending = self.pending, None
        if pending and intent.sure(text) is not None:
            pending = None
        name = learn.parse_name(text, expect=(pending == "name"))
        if name and (len(text.split()) <= 7 or pending == "name"):
            return i18n.pick(f"Piacere, {name}! Sono in modalità privata, quindi non me lo segno.", f"Nice to meet you, {name}! I'm in private mode, so I won't keep it."), None
        city = None if name else learn.parse_city(text, expect=(pending == "city"))
        if city and self._weather_day and pending == "city":
            rewrite = i18n.pick(f"che tempo fa a {city} {self._weather_day}", f"what's the weather in {city} {self._weather_day}")
            self._weather_day = None
            return None, rewrite
        if pending == "city":
            self._weather_day = None
        return None, None

    def _callback_note(self, query: str) -> str:
        """CONV-11 «prima mi dicevi che…»: una cosa detta giorni fa (parole sue, dal registro) che c'entra con quella di adesso. Al massimo una
        volta per conversazione; mai per i comandi."""
        if self._callback_done or self.memory is None or not hasattr(self.memory, "callback") or not self.cfg.get("human", {}).get("callbacks", True):
            return ""
        if len(query.split()) < 4 or self.pending_slot is not None or intent.detect(query) is not None or self._delicate or crisis.level(query) is not None:
            return ""
        try:
            hit = self.memory.callback(query)
        except Exception as e:                                                  # noqa: BLE001
            log.debug("richiamo: %s", e)
            return ""
        if not hit:
            return ""
        import datetime as dt
        from .memoria import said_when
        self._callback_done = True
        ts, past = hit
        when = said_when(ts, dt.datetime.now())
        when = when[:1].lower() + when[1:]
        log.info("richiamo a una cosa detta %s", when)
        return i18n.pick(f"Qualche tempo fa ({when}) ti aveva detto: «{past[:220]}». Se c'entra con quello che dice adesso, puoi ricollegarti con naturalezza "
                         "(«prima mi dicevi che…»), una volta sola e senza ripeterlo parola per parola.",
                         f"Some time ago ({when}) they told you: \"{past[:220]}\". If it relates to what they're saying now, you can naturally link back to it "
                         "(\"you were telling me that…\"), only once and without repeating it word for word.")

    def _greet_notes(self) -> str:
        """Al saluto: che e' in modalita' privata (al massimo ogni 12 ore) e i compleanni di oggi (una volta al giorno)."""
        import datetime as dt
        notes = []
        if self._private() and time.time() - self._private_told > 12 * 3600:
            self._private_told = time.time()
            notes.append(i18n.pick("Ti ricordo che sono in modalità privata: non mi segno niente.", "Just so you know, I'm in private mode: I'm not keeping anything."))
        bn = getattr(self.tools, "birthday_note", None)
        today = dt.date.today()
        if bn and self._bday_told != today:
            try:
                b = bn(tomorrow=False)
            except Exception:                                                   # noqa: BLE001
                b = ""
            if b:
                self._bday_told = today
                notes.append(b)
        return " ".join(notes)

    def _keep_last_topic(self) -> None:
        """A fine conversazione ricorda UNA frase detta dall'utente (la piu' lunga tra quelle che non erano domande o comandi): la volta dopo Aria puo'
        riprenderla con un «com'e' andata?». Sono parole sue, mai un riassunto del modello."""
        if not self.memory or self._private() or self._delicate:
            return                                                              # (una conversazione delicata non diventa il «com'e' andata?» della prossima volta)
        best = ""
        for m in self.history:
            if m["role"] != "user":
                continue
            t = m["content"].strip()
            if len(t.split()) >= 6 and not t.endswith("?") and intent.detect(t) is None and len(t) > len(best):
                best = t
        if best:
            self.memory.set_last_topic(best)

    # ---------------------------------------------------------------- come una persona: saluto, congedo, ringraziamenti
    def _user_name(self) -> str | None:
        return self.memory.get_profile("name") if self.memory else None

    def _last_aria(self) -> str:
        return next((m["content"] for m in reversed(self.history) if m["role"] == "assistant"), "")

    async def _greet(self) -> None:
        """«Hey Aria» da solo: risponde con un saluto adatto all'ora (e a quanto e' passato dall'ultima volta). Se c'e' un impegno di cui
        aveva parlato e che e' passato («com'e' andato l'esame?») lo chiede subito, come farebbe un'amica."""
        import datetime as dt
        since = (time.time() - self._last_end) if self._last_end else None
        if self.memory and not self._user_name() and not self._private():      # non sa ancora come ti chiami: si presenta e lo chiede, come con una persona nuova
            n, last = self.memory.times_asked("name")
            if n < ASK_MAX and time.time() - last >= ASK_EVERY_H * 3600:
                self.memory.mark_asked("name")
                self.pending, self._asked_session = "name", True
                self._arb.asked(self._turn_no)                                   # CONV-06: e' una domanda (la prossima puo' aspettare)
                await self._say(dialog.greeting_and_name(dt.datetime.now()))
                return
        fu = asyncio.create_task(self._followup_question()) if "niente_domande" not in self._prefs() else None   # intanto che saluta, prepara la domanda
        hello = dialog.greeting(dt.datetime.now(), self._spoken_name(), since)
        await self._say(hello)
        notes = self._greet_notes()                                          # «sono in modalita' privata», «oggi e' il compleanno di Marco»
        if notes:
            await self._say(notes)
        try:
            q = await asyncio.wait_for(fu, 6.0) if fu else None
        except Exception:                                                   # noqa: BLE001
            q = None
        if q:
            self._arb.asked(self._turn_no)
            await self._say(q)

    async def _followup_question(self) -> str | None:
        if not self.memory or not hasattr(self.memory, "pending_followups"):
            return None
        due = self.memory.pending_followups()
        if not due:
            return None
        fid, text, days = due[0]
        when = ({-1: "yesterday", -2: "the day before yesterday"}.get(days, "a few days ago") if i18n.is_en() else {-1: "ieri", -2: "l'altro ieri"}.get(days, "qualche giorno fa"))
        self.memory.mark_followed(fid)
        try:
            if i18n.is_en():
                out = await self._generate_text(
                    "Write ONE single sentence: a short, warm and natural question in English, to ask a friend how something they had told you about went. "
                    "No greeting, no name, no explanation: just the question.",
                    f"A friend had told you (\"{text}\") {when}. How do you ask them how it went?", 40)
            else:
                out = await self._generate_text(
                    "Scrivi UNA sola frase: una domanda breve, calda e naturale in italiano, per chiedere a un amico come è andata una cosa di cui ti aveva parlato. "
                    "Nessun saluto, nessun nome, nessuna spiegazione: solo la domanda.",
                    f"Un amico ti aveva detto («{text}») {when}. Come gli chiedi com'è andata?", 40)
        except Exception as e:                                              # noqa: BLE001
            log.debug("domanda di follow-up non riuscita: %s", e)
            out = ""
        q = re.split(r"(?<=[?])\s", style.clean_reply(strip_emoji(out)).strip())[0] if out else ""
        if q.endswith("?") and 3 <= len(q.split()) <= 20 and "\n" not in q:
            return q
        return i18n.pick("Com'è andata quella cosa di cui mi avevi parlato?", "How did that thing you told me about go?")

    # ---------------------------------------------------------------- 0.5: piu' cose con una frase sola (chains.py)
    # ---------------------------------------------------------------- blocco 5: le modalita' (cucina passo passo, giochi…)
    def _listen_wait(self, first: bool) -> float:
        """Quanto aspettare che l'utente parli: in un gioco un po' di piu' (chi pensa a un indovinello ci mette qualche secondo)."""
        t = float(self.t["first_turn_timeout_s"] if first else self.t["follow_up_timeout_s"])
        m = self._mode
        if m is not None and m.answer and m.wait and m.alive():
            t = max(t, float(m.wait))
        if self.text_only:
            t += min(solotesto.MAX_LISTEN_S, self._read.left())                  # sta ancora leggendo la risposta: il tempo per rispondere comincia dopo
        return t

    def _mode_ctx(self) -> modes.Ctx:
        ws = None
        try:
            ws = self.tools._ws() if hasattr(self.tools, "_ws") else None
        except Exception:                                                       # noqa: BLE001
            ws = None
        return modes.Ctx(gen=self._generate_text, run=self._mode_tool, ws=ws, rng=self._mode_rng)

    async def _mode_tool(self, call: ToolCall) -> str:
        """Gli strumenti che una modalita' puo' usare: solo il timer (cucina, «via»). Mai una conferma o una domanda a meta'."""
        if call.name != "TIMER":
            return ""
        result = await self._run_tool(call)
        if result.startswith((CONFIRM + "|", ASK + "|")):
            return i18n.pick("Non sono riuscita a mettere il timer.", "I couldn't set the timer.")
        log.info("STRUMENTO (modalita') %s(%s) -> %s", call.name, call.arg, result[:120])
        return result

    async def _mode_act(self, text: str) -> tuple[bool, object]:
        """Blocco 5: se c'e' una modalita' aperta, la frase e' sua? (le modalita' di risposta prendono tutto, tranne la frase d'uscita); altrimenti, la
        frase apre una modalita'? Restituisce (gestita, frame da cui riprendere l'ascolto). Le frasi gestite qui non passano da _learn, dalla memoria,
        da intent.detect ne' dalla cronologia del chatbot."""
        mode = self._mode
        if mode is not None and not mode.alive():
            self._mode = mode = None
        if mode is not None:
            if mode.wants_exit(text):
                self._mode = None
                log.info("(modalita' %s: chiusa)", mode.name)
                return True, await self._mode_speak(mode, None, mode.bye())
            if mode.claims(text):
                mode.touch()
                if getattr(mode, "reads", False):
                    self._cut = None                                            # (SAPERE-10: un'interruzione vecchia non conta per la lettura)
                    return True, await self._read_flow(mode, await self._mode_speak(mode, text))
                return True, await self._mode_speak(mode, text)
            if mode.answer:                                                     # tra un giro e l'altro («Ne vuoi un altro?»): un'altra richiesta chiude il gioco e passa come sempre
                self._mode = None
                log.info("(modalita' %s: chiusa, la frase passa)", mode.name)
        st = modes.start(text)                                                  # (anche durante una ricetta si puo' chiedere un indovinello: prende il suo posto)
        if st is None:
            return False, None
        made, msg = await self._mode_make(*st)
        if made is None and msg is None:
            return False, None                                                  # (SAPERE-04: «interrogami sulla storia» senza un file che si chiami cosi': passa, come prima)
        self._user_said(text, keep=False)
        if made is None:
            if msg:
                await self._say(msg)
            return True, None
        self._mode = made
        log.info("(modalita' %s: aperta)", made.name)
        self.history.append({"role": "assistant", "content": made.note()})    # il chatbot sa che c'e', non vede le frasi
        if getattr(made, "reads", False):
            self._cut = None
            return True, await self._read_flow(made, await self._mode_speak(made, None))
        return True, await self._mode_speak(made, None)

    async def _mode_make(self, kind: str, arg: str | None) -> tuple[modes.Mode | None, str]:
        """La modalita' chiesta, oppure (None, la frase che spiega perche' no)."""
        if kind == "cucina":
            ctx = self._mode_ctx()
            if ctx.ws is None:
                return None, i18n.pick("Per cucinare passo passo mi serve la ricetta in un file, ma non ho ancora una cartella: sceglila nelle Impostazioni.",
                                       "To cook step by step I need the recipe in a file, but I don't have a folder yet: choose one in Settings.")
            found = await asyncio.to_thread(modes.find_recipe, ctx.ws, arg)
            if found is None:
                if arg:
                    return None, i18n.pick(f"Non trovo la ricetta di «{arg}» nella tua cartella. Se vuoi, dimmi «scrivimi la ricetta di {arg} in un file» e poi la facciamo insieme.",
                                           f"I can't find a recipe for \"{arg}\" in your folder. If you like, say \"write me the recipe for {arg} in a file\" and then we'll cook it together.")
                return None, i18n.pick("Non trovo nessuna ricetta nella tua cartella. Dimmi, ad esempio, «scrivimi la ricetta della carbonara in un file» e poi la facciamo insieme.",
                                       "I can't find any recipe in your folder. Say, for example, \"write me the recipe for carbonara in a file\" and then we'll cook it together.")
            return modes.Cooking(found[1]), ""
        if kind in ("indovinelli", "quiz", "venti", "catena", "giochi"):
            return modes.make_game(kind, self._mode_rng), ""
        if kind == "accordatore":
            return modes.Tuner(), ""
        if kind.startswith("lettura") and hasattr(self.tools, "_reader_open"):
            return await self._reading_make(kind, arg)
        if kind.startswith("ripasso"):
            return await self._ripasso_make(kind, arg)
        if kind == "inglese":
            return await self._inglese_make(arg)
        if kind == "interprete":
            return await self._interprete_make()
        return None, i18n.pick("Questa non la so ancora fare.", "I can't do that one yet.")

    async def _inglese_make(self, arg: str | None) -> tuple[modes.Mode | None, str]:
        """SAPERE-05: la pratica d'inglese si apre solo se il riconoscimento che si usa sa ascoltare l'inglese frase per frase (una voce che non sa
        cambiare lingua invece va bene lo stesso: dice l'inglese con la sua voce). La voce e il riconoscimento inglesi si preparano mentre parla."""
        from . import inglese
        if not await self.router.can_hear(inglese.LANG):
            log.info("(pratica d'inglese: il riconoscimento in uso non sa ascoltare l'inglese)")
            return None, ("Per fare pratica d'inglese mi serve un riconoscimento vocale che capisca anche l'inglese, "
                          "e quello che uso adesso non lo fa.")
        if not await self.router.can_speak(inglese.LANG):
            log.info("(pratica d'inglese: la voce in uso non cambia lingua, l'inglese lo dice con la voce di sempre)")
        self._bg_once(self._warm_lang(inglese.LANG, self._tts_jobs))
        topic, level = inglese.split_arg(arg)
        return inglese.Practice(topic, level), ""

    async def _interprete_make(self) -> tuple[modes.Mode | None, str]:
        """SAPERE-06: l'interprete si apre solo se il riconoscimento in uso sa dire da solo se la frase e' italiana o inglese (Whisper sul Mac o su un
        server, faster-whisper, il riconoscimento di Apple con le due lingue insieme). Voce e riconoscimento dell'altra lingua si preparano dopo l'intro."""
        from . import interprete
        if not await self.router.can_hear(AUTO):
            log.info("(interprete: il riconoscimento in uso non sa riconoscere da solo la lingua)")
            return None, i18n.pick("Per fare da interprete mi serve un riconoscimento vocale che capisca da solo se si parla italiano o inglese, "
                                   "e quello che uso adesso non lo fa.",
                                   "To interpret I need speech recognition that can tell English from Italian by itself, and the one I'm using can't.")
        other = other_of(i18n.language())
        if not await self.router.can_speak(other):
            log.info("(interprete: la voce in uso non cambia lingua, l'altra lingua la dice con la voce di sempre)")
        self._bg_once(self._warm_lang(other, self._tts_jobs))
        return interprete.Interpreter(), ""

    async def _warm_lang(self, lang: str, after: int | None = None) -> None:
        """SAPERE-05: prepara voce e riconoscimento in `lang` (e il riconoscimento dell'interruzione a voce) in sottofondo. `after`: aspetta che
        la prima frase (l'introduzione in italiano) sia andata alla voce, al massimo ~3 s: il modello nuovo non le passa davanti."""
        if after is not None:
            for _ in range(30):
                if self._tts_jobs > after:
                    break
                await asyncio.sleep(0.1)
        jobs = [self.router.warm(lang)]
        a = self.cfg["audio"]
        if not a.get("barge_in") and a.get("barge_in_words", True):
            bi = self._barge_stt()
            if bi is not False and hasattr(bi, "warm_lang"):
                jobs.append(bi.warm_lang(lang))
        for r in await asyncio.gather(*jobs, return_exceptions=True):
            if isinstance(r, BaseException):
                log.warning("preparazione della lingua %s non riuscita: %s", lang, str(r)[:120])

    @staticmethod
    def _crisis_both(text: str) -> str | None:
        """SAPERE-05: una frase detta mentre si ascolta un'altra lingua si guarda con le regole dell'inglese E dell'italiano; vince la piu' grave."""
        found = {crisis.level(text, "en"), crisis.level(text, "it")}
        return "rischio" if "rischio" in found else ("giu" if "giu" in found else None)

    def _hear_lang(self) -> str | None:
        """SAPERE-05: la lingua in cui ascoltare la prossima frase se non e' quella di Aria (la modalita' aperta e' la pratica d'inglese), altrimenti None."""
        m = self._mode
        return _foreign_lang(getattr(m, "lang", None)) if m is not None and m.alive() else None

    def _turn_lang(self) -> str | None:
        """SAPERE-05: la lingua della risposta che sta per partire, se e' un'altra (il turno della pratica d'inglese, o il suo «continua»)."""
        mt = self._mode_turn
        if mt is not None:
            return _foreign_lang(getattr(mt[0], "lang", None))
        if self._resume:
            return lang_of(self._resume[-1])
        return None

    async def _transcribe(self, audio, lang: str | None = None) -> str:
        sr = self.cfg["audio"]["input_rate"]
        res = await (self.router.transcribe(audio, sr, lang=lang) if lang else self.router.transcribe(audio, sr))
        self._heard_lang = getattr(res, "lang", None) or None                   # (SAPERE-06: con «auto» il riconoscimento dice in che lingua era)
        return res

    def _resolve_heard(self, hl: str | None, text: str) -> str | None:
        """SAPERE-06: «auto» (l'interprete) diventa la lingua della frase: quella detta dal riconoscimento, altrimenti quella che sembra dalle
        parole, altrimenti quella di Aria. Le altre lingue restano come sono."""
        if hl != AUTO:
            return hl
        return self._heard_lang if self._heard_lang in PAIR else (guess_lang(text) or i18n.language())

    async def _foreign_turn(self, text: str, audio, lang: str) -> tuple[str, object]:
        """SAPERE-05: una frase detta in pratica d'inglese. Non passa dalle riparazioni, dai dubbi, dalle conferme ne' dai comandi: la frase d'uscita
        («stop practice») e ogni altra frase vanno alla modalita' (che risponde in inglese); «basta» o «stop» da soli chiudono in silenzio, come sempre.
        Restituisce ('break' | 'empty' | 'done', frame da cui riprendere l'ascolto)."""
        mode = self._mode
        if not text.strip():
            return "empty", None
        if not getattr(mode, "quiet", False):                                   # (SAPERE-06: le parole sentite dall'interprete non vanno sullo schermo)
            self.hub.transcript("user", text)
        self._cut = None                                                        # (un'interruzione della pratica non si riprende con «continua»: si risponde e basta)
        if hasattr(mode, "src"):
            mode.src = lang                                                     # (l'interprete: la lingua della frase, per tradurla nell'altra)
        ends = bool(getattr(mode, "is_end", lambda _t: False)(text))
        if not ends and (is_stop_command(text, lang, exact=True) or is_stop_command(text, exact=True)):     # («Stop smoking.» e' una frase d'inglese, «stop» da solo no)
            self.speaker.stop()
            log.info("(modalita' %s: chiusa con lo stop)", getattr(mode, "name", "?"))
            self._mode = None
            await self._stop_media(text)
            return "break", None
        if not ends and audio is not None and self.cfg.get("human", {}).get("ask_again", True) and self._low_confidence(text):
            self._unclear += 1
            if self._unclear <= 2:
                log.info("(poco chiaro: %s) chiede di ripetere", self._stt_conf())
                return "done", await self._mode_speak(mode, None, mode.unclear(self._unclear - 1))       # (nella lingua della modalita'; l'interprete in tutte e due)
        self._unclear = 0
        handled, carry = await self._mode_act(text)
        if not handled:
            log.info("(modalita' %s: la frase non e' stata presa)", getattr(mode, "name", "?"))
        return "done", carry

    async def _ripasso_make(self, kind: str, arg: str | None) -> tuple[modes.Mode | None, str | None]:
        """SAPERE-04: il ripasso con le schede di un file della cartella. (None, None): la frase passa, come prima («interrogami sulla storia» e nessun
        file che si chiami cosi'); (None, ""): niente da dire (fermata col tasto mentre preparava le domande). Il file si cerca PRIMA di dire o
        preparare qualunque cosa; le domande nuove si preparano al massimo per GEN_BUDGET secondi, e lo stop le interrompe."""
        import datetime as dt
        from . import ripasso
        from .filetools import NO_WORKSPACE
        from .macplus import _off
        t = self.tools
        generic = kind == "ripasso"
        if not hasattr(t, "_ripasso_store") or not hasattr(t, "_on"):
            return (None, None) if generic else (None, i18n.pick("Questa non la so ancora fare.", "I can't do that one yet."))
        if not t._on("documents"):                                              # (le schede vengono dai documenti: stesso interruttore)
            return (None, None) if generic else (None, _off())
        lang = "en" if i18n.is_en() else "it"
        store = t._ripasso_store()
        now_fn = getattr(t, "now_fn", None) or dt.datetime.now
        today = now_fn().date()
        decks = await asyncio.to_thread(store.all, lang)
        if kind == "ripasso_oggi":
            return None, ripasso.today_summary(decks, today)
        ws = t._ws() if hasattr(t, "_ws") else None
        names = [n for n, _sz in (await asyncio.to_thread(ws.list) if ws is not None else []) if n.lower().endswith(ripasso.DOC_EXT)]
        if not arg:                                                             # «ripassiamo», «fai le flashcard»: il mazzo con piu' domande per oggi
            best = max(decks, key=lambda d: len(ripasso.available(d, today)), default=None)
            if best is None or not ripasso.available(best, today):
                return None, i18n.pick("Su cosa? Dimmi, ad esempio, «ripassiamo gli appunti di storia».", "On what? Say, for example, \"quiz me on my history notes\".")
            name = best.file
        else:
            name = ripasso.find_doc(arg, names) or ripasso.find_doc(arg, [d.file for d in decks if d.file not in names])
        if name is None:
            if generic:
                return None, None
            if ws is None and not decks:
                return None, NO_WORKSPACE
            return None, i18n.pick(f"Non trovo un file che si chiami «{arg}» nella tua cartella.", f"I can't find a file called \"{arg}\" in your folder.")
        deck = store.load(name, lang) or ripasso.Deck(name, lang, made=today.isoformat())
        private = bool(getattr(t, "_is_private", lambda: False)())
        fresh, changed = 0, False
        if ws is not None and name in names:
            try:
                text = await asyncio.to_thread(ws.read, name, 400_000)
            except Exception as e:                                              # noqa: BLE001
                log.info("ripasso: il file non si legge (%s)", type(e).__name__)
                text = ""
            secs = ripasso.sections(text)
            if secs:
                hashes = {h for h, _s in secs}
                words = ripasso._stems(text)
                before = len(deck.cards)
                deck.cards = [c for c in deck.cards if c.c in hashes or ripasso.still_there(c, words)]     # (il file e' cambiato: via le parti tolte)
                changed = len(deck.cards) < before
                deck.used = [h for h in deck.used if h in hashes]
                unused = [(h, s) for h, s in secs if h not in set(deck.used)]
                if unused and len(ripasso.available(deck, today)) < ripasso.ROUND and len(deck.cards) < ripasso.MAX_CARDS:
                    got = await self._ripasso_cards(deck, ripasso.spread(unused, ripasso.GEN_CHUNKS))
                    if got is None:
                        return None, ""                                         # (lo stop: la conversazione finisce)
                    fresh = got
            elif not deck.cards:
                return None, i18n.pick(f"Non riesco a leggere abbastanza testo in «{deck.title}»: forse è una scansione, oppure è troppo corto.",
                                       f"I can't read enough text in \"{deck.title}\": maybe it's a scan, or it's too short.")
        if not deck.cards:
            return None, i18n.pick(f"Non sono riuscita a preparare le domande su «{deck.title}». Riprova tra poco.",
                                   f"I couldn't prepare the questions on \"{deck.title}\". Try again in a moment.")
        store.save(deck)                                                        # (in modalita' privata non scrive niente)
        log.info("ripasso: %d schede (%d nuove)%s", len(deck.cards), fresh, " [privata]" if private else "")
        return ripasso.Review(deck, store, lambda: now_fn().date(), fresh=fresh, private=private, changed=changed), ""

    async def _ripasso_cards(self, deck, picks: list[tuple[str, str]]) -> int | None:
        """Le schede nuove da alcuni pezzi del documento: prima lo dice (ci vuole qualche secondo), poi le prepara finche' c'e' tempo. None se e'
        stato premuto lo stop; altrimenti quante ne ha aggiunte (anche 0: il chatbot puo' non rispondere)."""
        from . import ripasso
        await self._say(i18n.pick(f"Preparo le domande su «{deck.title}»: ci metto qualche secondo.", f"I'm preparing the questions on \"{deck.title}\": it takes a few seconds."),
                        remember=False)
        if self._stop_evt.is_set():
            return None
        out: list = []
        used: list[str] = []
        self.hub.progress(i18n.pick("Preparo le domande", "Preparing the questions"))
        task = asyncio.create_task(ripasso.make_cards(self._mode_ctx(), picks, deck, out, used))
        stop = asyncio.create_task(self._stop_evt.wait())
        try:
            await asyncio.wait({task, stop}, timeout=ripasso.GEN_BUDGET, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for x in (task, stop):
                x.cancel()
            self.hub.progress_done()
        if task.done() and not task.cancelled() and task.exception() is not None:
            log.info("ripasso: schede non preparate (%s)", type(task.exception()).__name__)
        if self._stop_evt.is_set():
            return None
        room = max(ripasso.MAX_CARDS - len(deck.cards), 0)
        deck.cards += out[:room]
        deck.used += used
        return min(len(out), room)

    async def _reading_make(self, kind: str, arg: str | None) -> tuple[modes.Mode | None, str]:
        """SAPERE-10: apre il testo da leggere (la pagina aperta, una notizia appena detta, un libro, la lettura lasciata a meta')."""
        from .sapere import NetBlocked
        what = {"lettura": "web", "lettura_riprendi": "riprendi"}.get(kind, "")
        if kind == "lettura_notizia":
            n = _ORDINALS.get(arg or "", None)
            what = f"notizia|{n if n is not None else (int(arg) if (arg or '').isdigit() else 1)}"
        elif kind == "lettura_libro":
            what = "libro|" + (arg or "")
        self.hub.progress(i18n.pick("Apro il testo", "Opening the text"))
        try:
            src = await asyncio.wait_for(self.tools._reader_open(what), 40)
        except NetBlocked:
            raise
        except Exception as e:                                                  # noqa: BLE001
            log.info("lettura: non si apre (%s)", type(e).__name__)
            src = i18n.pick("Non riesco ad aprire il testo da leggere.", "I can't open the text to read.")
        finally:
            self.hub.progress_done()
        if isinstance(src, str):
            return None, src
        private = getattr(self.tools, "_is_private", lambda: False)()
        return modes.Reading(src["title"], src["blocks"], src["key"], src["kind"], src.get("pos", 0), src.get("sent", 0), src.get("src"), can_resume=not private,
                             voice_stop=self._voice_can_interrupt(), changed=bool(src.get("changed"))), ""

    async def _read_flow(self, mode: modes.Mode, carry):
        """SAPERE-10: un pezzo letto senza interruzioni -> si passa da soli al pezzo dopo. Ci si ferma (e il punto si segna) se l'utente parla o
        preme il tasto, se c'e' un avviso da dare (timer: la conversazione finisce e l'avviso passa), a fine testo, e comunque dopo un po' di
        pezzi di fila (senza interruzione a voce solo il tasto la fermerebbe): «continua» riprende."""
        cap = READ_RUN_MAX if self._voice_can_interrupt() else READ_RUN_MAX_KEY
        n = 0
        while True:
            stopped = self._read_cut(mode, carry) or carry is not None or self._stop_evt.is_set()
            if stopped:
                mode.pause()
            self._read_mark(mode)
            if stopped or mode.done or self._mode is not mode or not mode.flowing or not mode.alive():
                return carry
            if self._announce_lock.locked():
                mode.pause()                                                    # un timer da dire: la lettura si ferma qui, l'avviso passa
                self._end_now = True
                return carry
            n += 1
            if n >= cap:
                mode.pause()
                carry = await self._mode_speak(mode, None, [i18n.pick("Mi fermo un momento. Vado avanti? Dimmi «continua».",
                                                                      "I'll pause here for a moment. Shall I go on? Say \"keep reading\".")])
                self._read_cut(mode, carry)
                return carry
            carry = await self._mode_speak(mode, None, mode.next_lines())

    def _voice_can_interrupt(self) -> bool:
        """Si puo' davvero fermarla a voce mentre parla? Con le cuffie si'; con le casse serve il riconoscimento di Apple (o l'ascolto nelle pause)."""
        import os
        from .stt import apple_helper_path
        audio = self.cfg["audio"]
        if audio.get("barge_in"):
            return True
        if not audio.get("barge_in_words", True):
            return False
        words = self._bi_stt is not False and (self._bi_stt is not None or os.path.exists(apple_helper_path()))
        return bool(words or (audio.get("barge_in_gaps", True) and hasattr(self.speaker, "ref_at")))

    def _read_cut(self, mode: modes.Mode, carry) -> bool:
        """La lettura interrotta (tasto o voce): il punto preciso va alla lettura, non a VOCE-09. Interrotta a voce, resta un segno vuoto: «aspetta»,
        «scusa» cedono la parola come per una risposta, e «continua» (niente da riprendere li') arriva alla lettura."""
        cut, self._cut = self._cut, None
        if cut is None or not (cut.get("off") and cut.get("quiet") == "LETTURA"):
            return False
        mode.cut(list(cut.get("rest") or []))
        if carry is not None:
            self._cut = {"rest": [], "complete": True, "asked": False, "t": time.time(), "turns": 0, "quiet": "LETTURA", "off": True}
        return True

    def _read_mark(self, mode: modes.Mode) -> None:
        """Il punto della lettura in letture.json (mai in modalita' privata); a fine testo si toglie."""
        try:
            if mode.done:
                self.tools._reading_forget(mode.key)
            else:
                self.tools._reading_save(mode.key, mode.kind, mode.pos, mode.sent, len(mode.blocks), mode.src, mode.anchor())
        except Exception as e:                                                  # noqa: BLE001
            log.info("lettura: punto non segnato (%s)", type(e).__name__)

    async def _mode_speak(self, mode: modes.Mode, text: str | None, lines: list[str] | None = None):
        """Le frasi di una modalita' si dicono come una risposta (riempitivo, interruzione a voce, «continua»), ma fuori dalla cronologia."""
        self._mode_turn = (mode, text, lines)
        self._rhythm = None
        return await self.respond()

    async def _mode_events(self):
        mode, text, lines = self._mode_turn
        self._mode_turn = None
        self._offrecord_now = True
        if mode.quiet:
            self._quiet_now = "LETTURA" if getattr(mode, "reads", False) else "MODALITA"     # (i punti della lettura valgono solo per la lettura)
        kind = "quiet" if mode.quiet else "sentence"
        if lines is None:
            if text is None:                                                    # SAPERE-05: le frasi fisse dell'apertura si dicono subito, mentre il chatbot prepara il resto
                for s in mode.preface():
                    yield kind, s
            try:
                lines = await (mode.open(self._mode_ctx()) if text is None else mode.turn(text, self._mode_ctx()))
            except Exception as e:                                              # noqa: BLE001
                log.warning("modalita' %s: %s", mode.name, str(e)[:160])
                lines = [i18n.pick("Scusa, mi sono incartata.", "Sorry, I got tangled up.")]
        handoff = getattr(mode, "handoff", None)
        if handoff is not None and self._mode is mode:                          # «facciamo un gioco» -> «il quiz»: il gioco scelto prende il posto della domanda
            self._mode = handoff
            log.info("(modalita' %s: aperta)", handoff.name)
        elif mode.done and self._mode is mode:
            self._mode = None
            log.info("(modalita' %s: finita)", mode.name)
        self._text_hold = bool(getattr(mode, "flowing", False))                # (solo testo: la lettura va avanti da sola, ma solo quando hai letto)
        for s in lines or []:
            yield kind, s

    async def _chain_act(self, text: str) -> str | bool | None:
        """BASE-02 (una frase tua), GIORNO-03 («buonanotte» / «buongiorno»), GIORNO-04 (due comandi in una frase): i passi, uno dopo l'altro.
        'end' se ha dato la buonanotte (la conversazione finisce), True se ha fatto qualcosa, None se la frase non e' niente di tutto questo."""
        now = self._chain_now()
        seen: dict = {}

        def detect(s: str) -> ToolCall | None:                                  # ogni passo si capisce come un comando detto a voce (mai di nuovo come catena)
            if not seen:                                                        # (la cartella si guarda solo se serve: quasi tutte le frasi non sono catene)
                seen.update(files=self._workspace_files(), screen=bool(getattr(self.tools, "_screen_engine", lambda: None)()))
            return intent.detect(s, seen["files"], screen_on=seen["screen"])

        kind, steps = None, None
        mine = chains.macro_steps(self.cfg, text)
        if mine:
            kind, steps = "frase", [(s, detect(s)) for s in mine]
        else:
            r = chains.routine_kind(text, now) if chains.routines_on(self.cfg) else None
            first = not any(m["role"] == "user" for m in self.history)
            if r and (r == "buonanotte" or first) and self._routine_done.get(r) != chains.day_key(r, now):
                plan = chains.routine_steps(self.cfg, r)
                if plan:
                    kind, steps = r, [(s, detect(s)) for s in plan]
        if steps is None:
            if not self.cfg.get("tools", {}).get("intent", True) or not self.cfg.get("human", {}).get("double_commands", True):
                return None
            if estensioni.match(self.cfg, text) is not None:                    # BASE-03: una frase collegata a un'estensione non si divide in due comandi
                return None
            whole = detect(text)
            if whole is not None and whole.name in HANDS_TOOLS:                 # «apri Note, scrivi ciao e vai a capo»: e' gia' una fila di mosse, la fa mani.py
                return None
            pair = chains.split_double(text, detect)
            if not pair:
                return None
            kind, steps = "doppio", pair
        self._turn_no += 1
        self._user_said(text, keep=False)
        if kind in ("buonanotte", "buongiorno"):
            self._routine_done[kind] = chains.day_key(kind, now)
        log.info("(catena %s: %s)", kind, " | ".join(s for s, _c in steps))
        asked = await self._run_chain(steps, unattended=kind != "doppio")
        if kind == "buonanotte" and not asked:                                  # (se ha chiesto a che ora mettere la sveglia, aspetta la risposta)
            reply = dialog.farewell_reply(now, self._spoken_name(), text, self._last_closing)
            self._last_closing, self._said_goodbye = reply, True
            await self._say(reply)
            return "end"
        return True

    async def _run_chain(self, steps: list[tuple[str, ToolCall | None]], unattended: bool) -> bool:
        """Fa i passi in ordine e dice cosa ha fatto, passo per passo (la musica del buongiorno parte dopo il briefing, non sopra). Partono solo i
        comandi innocui (chains.CHAIN_SAFE). Un passo che chiede qualcosa ferma la catena: la domanda la fa Aria e la risposta la da' l'utente, mai
        un «sì» automatico. True se e' rimasta in attesa di quella risposta."""
        for i, (said, call) in enumerate(steps):
            if call is None or call.name == "NON_SO":
                await self._say(chains.not_understood(said))
                continue
            if call.name not in chains.CHAIN_SAFE or call.name in SIDE_EFFECT_TOOLS or call.name in UNTRUSTED_TOOLS:
                log.info("(catena: %s non parte da solo)", call.name)
                await self._say(chains.not_auto(said))
                continue
            result = await self._chain_special(said, call) if unattended else None
            if result == "":
                log.info("(catena: %s(%s) non serve)", call.name, call.arg)
                continue                                                        # niente da fare: la musica non suonava, il volume era gia' basso
            if result is None:
                result = await self._run_tool(call)
            if result == PASS:
                await self._say(chains.not_understood(said))
                continue
            if result == NEED_CITY:
                await self._say(chains.need_city())
                continue
            if result.startswith((CONFIRM + "|", ASK + "|")):
                head, tool, partial, question = result.split("|", 3)
                if head == CONFIRM:
                    self.pending_confirm = ToolCall(tool, partial)
                else:
                    self.pending_slot = ToolCall(tool, partial)
                rest = [s for s, _c in steps[i + 1:]]
                if rest:
                    await self._say(chains.left_out(rest))
                await self._say(question)
                return True
            self._after_tool(call, result)
            log.info("STRUMENTO (catena) %s(%s) -> %s", call.name, call.arg, result[:120])
            await self._say_parts(result)
        return False

    async def _chain_special(self, said: str, call: ToolCall) -> str | None:
        """I passi delle routine e delle frasi tue partono senza che l'utente guardi: la musica si ferma solo se c'e' un'app della musica accesa (una
        pausa la aprirebbe), il volume si abbassa ma non si alza, e «metti la sveglia» senza orario e' la sveglia di domattina. None = fai il passo
        com'e', "" = non serve, altrimenti la risposta (o la domanda) gia' pronta."""
        if call.name == "MUSICA" and call.arg.split("|")[0].strip() == "pause":
            mac = self.tools._mac() if hasattr(self.tools, "_mac") else None
            if mac is None or getattr(mac, "is_windows", False):
                return ""                                                       # su Windows play e pausa sono lo stesso tasto: se non suonava niente, partirebbe
            return None if await self._music_playing() else ""
        if call.name == "VOLUME" and call.arg.startswith("set:") and chains.is_lowering(said):
            try:
                want = int(call.arg.split(":", 1)[1])
            except ValueError:
                return None
            cur = await self._volume_now()
            return "" if cur is not None and cur <= want else None
        if call.name == "TIMER" and not call.arg.strip() and chains.is_alarm_step(said):
            at = self._morning_alarm()
            if at is not None:
                from .timeparse import say_when
                return chains.alarm_already(say_when(at, True, self._chain_now()))
            return f"{ASK}|TIMER|{chains.alarm_partial()}|{chains.alarm_question()}"
        return None

    def _chain_now(self):
        """L'ora per le routine: quella degli strumenti (le prove la fissano), altrimenti quella del Mac."""
        import datetime as dt
        fn = getattr(self.tools, "now_fn", None)
        try:
            return fn() if callable(fn) else dt.datetime.now()
        except Exception:                                                       # noqa: BLE001
            return dt.datetime.now()

    async def _stop_media(self, text: str) -> None:
        """Uno stop che nomina la musica, la radio o il podcast («basta musica», «stop la radio», «stop the podcast») mette anche in pausa: lo
        stop resta lo stop (la conversazione finisce comunque). Musica non si apre se e' chiusa; su Windows niente (play e pausa sono lo stesso
        tasto: se non suonava niente, partirebbe)."""
        t = normalize(text)
        if re.search(r"\b(?:metronomo|metronome)\b", t):
            self._metro_halt()                                                  # (di solito l'ha gia' fermato la conversazione): e non riparte con «più veloce»
            self._metro_was, self._metro_next = 0.0, None
            return
        if not re.search(r"\b(?:musica|music|canzone|song|radio|podcast|puntata|episodio|episode)\b", t):
            return
        mac = self.tools._mac() if hasattr(self.tools, "_mac") else None
        if mac is None or getattr(mac, "is_windows", False):
            return
        try:
            if re.search(r"\b(?:radio|podcast|puntata|episodio|episode)\b", t):
                call = ToolCall("PODCAST", "pausa|")                            # (non apre Musica: guarda prima se e' accesa)
            elif await self._music_playing():
                call = ToolCall("MUSICA", "pause")
            else:
                return
            log.info("STRUMENTO %s(%s) (con lo stop)", call.name, call.arg)
            await asyncio.wait_for(self.tools.run(call), 8)
        except Exception as e:                                                  # noqa: BLE001
            log.info("stop: la musica non si e' fermata (%s)", e)

    # ---------------------------------------------------------------- SAPERE-09: nota e metronomo
    def _take_sound(self, name: str):
        """Il suono preparato da DIAPASON o METRONOMO: la nota -> (pcm, sr) da suonare dopo la frase; il metronomo -> parte a conversazione finita
        (la risposta chiude la conversazione: i clic non devono finire nel microfono); «ferma il metronomo» -> fermo."""
        if name not in musicale.MUSIC_TOOLS:
            return None
        pop = getattr(self.tools, "pop_sound", None)
        req = pop() if pop is not None else None
        if not req:
            return None
        if req[0] == "tone":
            sr = int(self.cfg["audio"]["output_rate"])
            self._end_now = True                                                # dopo la nota la conversazione finisce: si accorda lo strumento, non si parla
            return musicale.render_note(float(req[1]), sr, float(req[2])), sr
        if req[0] == "metro":
            self._metro_next, self._end_now = (int(req[1]), int(req[2])), True
        elif req[0] == "metro_stop":
            self._metro_halt()
            self._metro_next, self._metro_was = None, 0.0
        return None

    def _metro_halt(self) -> bool:
        """Ferma il metronomo (subito: i clic gia' in coda si buttano). True se stava suonando."""
        ev, task = self._metro_stop_evt, self._metro_task
        running = task is not None and not task.done()
        self._metro_task = self._metro_stop_evt = None
        if ev is not None:
            ev.set()
        if running:
            try:
                self.speaker.stop()
            except Exception:                                               # noqa: BLE001
                pass
            log.info("metronomo fermo")
        return running

    def _metro_start(self, bpm: int, beats: int) -> None:
        self._metro_halt()
        ev = self._metro_stop_evt = asyncio.Event()
        self._metro_task = asyncio.create_task(self._metronome(bpm, beats, ev))

    async def _metronome(self, bpm: int, beats: int, stop: asyncio.Event) -> None:
        """I clic a blocchi di battiti interi (musicale.metro_chunk: precisi al campione, niente deriva); si tiene in coda circa mezzo secondo.
        Si ferma con lo stop (tasto, «hey Aria», un annuncio, «ferma il metronomo») e comunque dopo 30 minuti."""
        sr = int(self.cfg["audio"]["output_rate"])
        sp = self.speaker
        loop = asyncio.get_running_loop()
        t0, k = loop.time(), 0
        log.info("metronomo a %d%s", bpm, f", in {beats}" if beats else "")
        try:
            while not stop.is_set() and loop.time() - t0 < musicale.METRO_MAX_S:
                pcm, k = musicale.metro_chunk(bpm, beats, k, sr)
                sp.play(pcm, sr)
                q, pl, rate = getattr(sp, "queued_samples", None), getattr(sp, "played_samples", None), getattr(sp, "rate", sr) or sr
                ahead = (q - pl) / rate if isinstance(q, (int, float)) and isinstance(pl, (int, float)) else len(pcm) / sr
                try:
                    await asyncio.wait_for(stop.wait(), timeout=max(0.05, ahead - 0.5))
                except asyncio.TimeoutError:
                    pass
        except Exception as e:                                              # noqa: BLE001
            log.info("metronomo: si e' fermato (%s)", e)

    async def _music_playing(self) -> bool:
        """C'e' un'app della musica accesa? Chiederlo non la apre (un «tell application» invece si'): e' l'app che userebbe Aria (Musica o Spotify)."""
        try:
            app = await self.tools._music_app()
            return (await self.tools._osa(f'return application "{app}" is running', timeout=6.0)).strip().lower() == "true"
        except Exception as e:                                                  # noqa: BLE001
            log.info("routine: non so se la musica suona (%s)", e)
            return False

    async def _volume_now(self) -> int | None:
        try:
            return int(await self.tools._blocking(self.tools._mac().volume_get))
        except Exception as e:                                                  # noqa: BLE001
            log.info("routine: volume non leggibile (%s)", e)
            return None

    def _morning_alarm(self):
        """La sveglia di domattina, se c'e' gia': un timer SENZA etichetta («sveglia alle 7»; «ricordami alle 9 di…» non e' una sveglia) o una
        sveglia gentile, che suona tra le 4 e mezzogiorno, entro sedici ore."""
        import datetime as dt
        now, real = self._chain_now(), time.time()
        dues = [due for _tid, due, label in (self.tools._live_timers() if hasattr(self.tools, "_live_timers") else []) if not (label or "").strip()]
        dues += [ev.get("due") for ev in (getattr(self.tools, "events", None) or {}).values() if ev.get("kind") == "sveglia_gentile" and ev.get("due")]
        for due in sorted(d for d in dues if isinstance(d, (int, float))):
            at = now + dt.timedelta(seconds=due - real)                         # (i timer contano col tempo vero, le prove fissano l'ora degli strumenti)
            if 0 < (at - now).total_seconds() <= 16 * 3600 and 4 <= at.hour < 12:
                return at
        return None

    async def _say_parts(self, text: str) -> None:
        """Come _say, ma frase per frase: una risposta lunga (il briefing) comincia subito, invece di aspettare la sintesi di tutto il testo."""
        ch = SentenceChunker(first_min=1, min_len=1)
        parts = [p for p in (strip_emoji(x).strip() for x in list(ch.push(text + " ")) + list(ch.flush())) if p]
        if len(parts) <= 1:
            await self._say(text)
            return
        name = self._user_name()
        if name and re.search(rf"\b{re.escape(name)}\b", text):
            self._name_turn = self._turn_no
        synced = self._captions_synced()
        q: asyncio.Queue = asyncio.Queue()
        for p in parts:
            log.info("ARIA: %s", p)
            if not synced:
                self.hub.transcript("aria", p, final=False)
            await q.put((p, asyncio.create_task(self._tts(p))) if synced else asyncio.create_task(self._tts(p)))
        await q.put(None)
        await self._consume(q)
        if not getattr(self.mic, "cleaned", False) and not self.text_only:
            if not self.cfg["audio"]["barge_in"]:
                await asyncio.sleep(0.3)
            self.mic.flush()
        self.history.append({"role": "assistant", "content": strip_emoji(text)})

    async def _dialog_act(self, text: str) -> str | None:
        """Gli «atti» che una persona gestisce senza pensarci. Restituisce 'end' (ha salutato: la conversazione finisce), True (gestito) o None."""
        import datetime as dt
        name = self._spoken_name()
        users_before = sum(1 for m in self.history if m["role"] == "user")
        if dialog.is_greeting(text) and users_before == 0:                   # un «ciao» come prima frase e' un saluto: risponde al saluto
            self._user_said(text, keep=False)
            await self._say(dialog.greeting(dt.datetime.now(), name))
            return True
        if dialog.is_dismissal(text):                                        # «spegniti», «vai in background»: torna in disparte (prima di qualsiasi strumento: «spegni» e' anche la musica)
            self._user_said(text, keep=False)
            self._last_closing = random.choice([r for r in dialog.dismiss_replies() if r != self._last_closing] or dialog.dismiss_replies())
            self._said_goodbye = True
            await self._say(self._last_closing)
            return "end"
        vr = dialog.voice_request(text)
        if vr:                                                               # «cambia voce», «usa la voce di Marco», «attiva la voce naturale»
            self._user_said(text, keep=False)
            await self._voice_act(*vr)
            return True
        prev = self._last_aria()
        answering = bool(prev) and prev.rstrip().endswith("?") and dialog.farewell_has_time(text)     # «Quando vi vedete?» «ci vediamo domani»: risponde, non saluta
        if dialog.is_farewell(text) and users_before >= 1 and not answering:
            now = dt.datetime.now()
            reply = crisis.farewell(now.hour >= 21 or now.hour < 6) if self._crisis_seen else dialog.farewell_reply(now, name, text, self._last_closing)
            self._user_said(text, keep=False)
            self._last_closing = reply
            self._said_goodbye = True
            await self._say(reply)
            return "end"
        if dialog.is_thanks(text):
            self._user_said(text, keep=False)
            self._last_closing = dialog.thanks_reply(self._last_closing)
            await self._say(self._last_closing)
            return True
        if users_before >= 1 and prev and dialog.is_preclosing(text, prev) and self._arb.proposal_turn != self._turn_no:
            # «ok allora», «vabbè dai»: prepara il saluto. Niente argomenti nuovi, niente domande (ma dopo un argomento proposto da lei, «ok dai» e' un si')
            self._user_said(text, keep=False)
            now = dt.datetime.now()
            if dialog.is_preclosing_reply(prev):                             # la seconda di fila e' un saluto: chiude lei, con calore
                reply = crisis.farewell(now.hour >= 21 or now.hour < 6) if self._crisis_seen else dialog.farewell_reply(now, name, text, self._last_closing)
                self._last_closing, self._said_goodbye = reply, True
                await self._say(reply)
                return "end"
            self._last_closing = dialog.preclosing_reply(now, name, text, self._last_closing, delicate=self._delicate)
            log.info("(pre-chiusura: «%s» → chiude senza aprire altro)", text.strip())
            await self._say(self._last_closing)
            return True
        if dialog.is_laugh(text) and users_before >= 1:
            if self._voice_mood != "giu":
                self._voice_mood = "vivace"                                      # CONV-13: si ride: la risposta alla risata ha la voce un po' piu' viva
            if random.random() < 0.7:
                self._user_said(text, keep=False)
                await self._say(dialog.laugh_reply(self._last_closing))
            return True
        if dialog.is_presence_check(text) and users_before >= 1:
            self._user_said(text, keep=False)
            await self._say(dialog.presence_reply(self._last_closing))
            return True
        if dialog.is_apology(text):
            self._user_said(text, keep=False)
            await self._say(dialog.apology_reply(self._last_closing))
            return True
        kind = dialog.complaint_kind(text)
        if kind:                                                             # «ti mangi le parole», «ti sei bloccata»: lo riconosce e basta, senza far inventare il chatbot
            self._user_said(text, keep=False)
            reply = dialog.complaint_reply(kind, self._last_closing)
            self._last_closing = reply
            await self._say(reply)
            return True
        if prev and dialog.is_repeat_request(text):
            self._user_said(text, keep=False)
            await self._say(dialog.repeat_reply(prev))
            return True
        if dialog.is_ack(text) and prev and not prev.rstrip().endswith("?") and self._arb.proposal_turn != self._turn_no:
            # (dopo un argomento proposto da lei, anche senza punto interrogativo — «…se ti va.» —, «ok, va bene» e' un si': risponde il chatbot)
            log.info("(un «%s» dopo un'affermazione: non serve rispondere)", text.strip())
            return True                                                      # un «ok» dopo un'affermazione: ascolta e basta, come farebbe una persona
        return None

    async def _voice_act(self, kind: str, arg: str) -> None:
        """La voce di Aria a richiesta: accende/spegne la «voce naturale» (Impostazioni → poteri) e passa da una voce all'altra."""
        if self.text_only:
            await self._say(i18n.pick("Adesso rispondo solo per iscritto. Se vuoi che torni a parlare, apri le Impostazioni e scegli «Sì» dove c'è scritto «Aria può parlare?».",
                                      "I'm answering in writing only right now. If you want me to talk again, open Settings and pick \"Yes\" under \"Can Aria speak?\"."))
            return
        if i18n.is_en():
            await self._voice_act_en(kind, arg)
            return
        from . import profiles as P
        from .tts import QwenTTS
        path = self.cfg.get("_config_path")
        auto = next((o for o in self.router.objects("tts") if hasattr(o, "qwen")), None)
        if auto is None or not path:
            await self._say(i18n.pick("Per ora ho una voce sola, mi dispiace.", "For now I only have one voice, sorry."))
            return
        q = auto.qwen
        if kind == "natural_off":
            P.set_power(path, "voice_natural", False)
            q._on_cache = (0.0, False)
            await self._say(i18n.pick("Fatto, torno alla voce di prima.", "Done, I'm going back to the previous voice."))
            return
        if kind == "natural_on" or not q.enabled():
            if q.enabled():
                await self._say(i18n.pick("La voce naturale è già accesa.", "The natural voice is already on."))
                return
            if kind != "natural_on":                                         # «cambia voce» con una voce sola: dice cosa si puo' fare
                await self._say(i18n.pick("Con questa voce non posso cambiare. Se vuoi, dimmi «attiva la voce naturale»: ne ho tante, da donna e anche da uomo: sono quelle che trovi anche nell'elenco delle voci.",
                                      "I can't change this voice. If you like, say \"turn on the natural voice\": I have plenty, female and male, the same ones you find in the voice list."))
                return
            P.set_power(path, "voice_natural", True)
            q._on_cache = (0.0, True)
            first = not q.downloaded()
            q.usable()                                                       # parte subito: scarica il modello o lo carica in memoria
            await self._say(i18n.pick("Va bene, la accendo. La prima volta devo scaricare il modello, ci vuole un po': intanto parlo come prima e poi cambio da sola." if first
                                      else "Va bene, la accendo. Ci metto qualche secondo a caricarla, poi parlo con la voce nuova.",
                                      "Okay, turning it on. The first time I have to download the model, which takes a while: meanwhile I'll talk as before and then switch by myself." if first
                                      else "Okay, turning it on. It takes a few seconds to load, then I'll talk with the new voice."))
            return
        if not q.usable():
            await self._say(i18n.pick("La voce naturale si sta ancora preparando: tra poco potrò cambiarla.", "The natural voice is still getting ready: I'll be able to change it in a moment."))
            return
        name = arg if kind == "set" else QwenTTS.VOICES[(QwenTTS.VOICES.index(q.voice) + 1) % len(QwenTTS.VOICES)]
        self.hub.dispatch_command({"cmd": "voice", "name": name})            # come dal menu: la imposta e la ricorda
        await self._say(i18n.pick(f"Ecco, questa è la voce di {name.capitalize()}. Ti piace?", f"Here it is, this is the voice of {name.capitalize()}. Do you like it?"))

    async def _voice_act_en(self, kind: str, arg: str) -> None:
        """Cambiare voce in inglese: si sceglie tra le voci inglesi di Pocket TTS (per nome, «a male voice», o la prossima dell'elenco). La voce naturale (Qwen3-TTS) c'e' solo in italiano."""
        pocket = any(hasattr(o, "pocket") or hasattr(o, "VOICES_F") for o in self.router.objects("tts"))
        if kind in ("natural_on", "natural_off"):
            await self._say("The natural voice is only available in Italian for now. In English you can pick another voice: say, for example, use the voice of George." if kind == "natural_on"
                            else "I'm already using the standard voice.")
            return
        if not pocket:
            await self._say("With this setup I only have one voice, sorry.")
            return
        voices = i18n.EN_VOICES
        current = (self._current_voice() or "").lower()
        name = arg if kind == "set" else voices[(voices.index(current) + 1) % len(voices) if current in voices else 0]
        self.hub.dispatch_command({"cmd": "voice", "name": name})            # come dal menu: la imposta e la ricorda
        await self._say(f"Here it is, this is the voice of {name.capitalize()}. Do you like it?")

    # ---------------------------------------------------------------- ascolto
    async def _frames(self, carry):
        for f in carry or []:
            yield f
        async for f in self.mic.frames():
            yield f

    def _turn_judge(self):
        """CONV-01: Smart Turn, se il potere e' acceso e il modello e' pronto (scaricato, sessione preparata). Intanto lo scarica/prepara in
        sottofondo e la frase usa i silenzi di sempre. None = la regola di prima, identica."""
        st = self.__dict__.get("_smart")
        if st is None:
            from .smart_turn import SmartTurn
            st = self._smart = SmartTurn(self.cfg)
        if not st.ready():
            return None
        if not st.session_ready():
            st.warm()
            return None
        return st

    async def _judge_turn(self, judge, frames: list) -> bool | None:
        """CONV-01: «ha finito?» sulla frase fin qui (con la breve pausa in coda; il modello guarda gli ultimi 8 s). Al massimo 0,3 s: oltre, o
        con un errore, valgono i silenzi di sempre."""
        audio = np.concatenate(frames[-250:])                                   # 250 x 32 ms = 8 s
        try:
            done = await asyncio.wait_for(asyncio.to_thread(judge.is_complete, audio), 0.3)
        except Exception:                                                       # noqa: BLE001  (TimeoutError compreso)
            return None
        if done is not None:
            log.info("smart turn: %s (%.0f ms)", "finito" if done else "sta pensando", judge.last_ms)
        return done

    def _live_ear(self):
        """VOCE-06: il riconoscimento di Apple che ascolta in diretta, se il potere e' acceso. None: spento, un altro riconoscimento, un'altra
        lingua (la pratica d'inglese, l'interprete), il programma di supporto di prima o non ancora pronto (intanto lo avvia)."""
        from . import profiles as P
        cp = self.cfg.get("_config_path")
        if not cp or self.cfg["audio"]["input_rate"] != 16000 or self._hear_lang() is not None:
            return None
        try:
            if not P.get_powers(cp).get("live_listen", False):
                return None
        except Exception:                                                       # noqa: BLE001
            return None
        for o in self.router.objects("stt"):
            if hasattr(o, "live_begin"):
                if o.live_ready():
                    return o
                o.live_warm()
                return None
        return None

    async def listen(self, timeout: float, carry=None) -> np.ndarray | None:
        self.hub.set_state(State.LISTENING)
        t = self.t
        ep = Endpointer(FRAME_MS, 96, t["end_silence_ms"], t["min_speech_ms"], t["max_utterance_s"], timeout, self.cfg["vad"]["threshold"], 0.35)
        self.vad.reset()
        preroll: deque = deque(maxlen=max(1, int(t["preroll_ms"] / FRAME_MS)))
        frames: list[np.ndarray] = []
        speaking = False
        judge = self._turn_judge()                                              # CONV-01 (None: si chiude coi silenzi di sempre)
        live = self._live_ear()                                                 # VOCE-06 (None: si riconosce col file intero a fine frase)
        base_end = ep.end_frames
        pause = max(2, round(t.get("smart_pause_ms", 256) / FRAME_MS))         # la breve pausa dopo cui si chiede a Smart Turn
        wait = max(base_end, round(min(4000, t.get("smart_wait_ms", 2000)) / FRAME_MS))     # il silenzio massimo se «sta pensando»
        asked = False                                                           # Smart Turn gia' interrogato in questa pausa
        voiced = 0                                                              # frame di voce di fila (un respiro: 1-2; si riprende a parlare: >= start_frames)
        think_left = think_at = None                                            # «sta pensando»: frame che restano (contati dal primo verdetto) e dove era cominciata la pausa
        forced = False                                                          # chiusa da Smart Turn (non dal silenzio di sempre)
        try:
            async for frame in self._frames(carry):
                if self._stop_evt.is_set():                                      # «stop» dal tasto/menu mentre ti ascolta: chiude la conversazione subito (prima non faceva niente)
                    return None
                prob = self.vad.prob(self._boost(frame))
                ev = ep.push(prob)
                self.hub.set_level(rms_level(frame))
                if not speaking:
                    preroll.append(frame)
                if ev == "start":
                    speaking, frames = True, list(preroll)
                    ep.end_frames, asked = base_end, False
                    if live is not None:
                        live.live_begin(frames)
                elif speaking:
                    frames.append(frame)
                    if live is not None:
                        live.live_feed(frame)
                if judge is not None:
                    voiced = voiced + 1 if prob >= ep.on else 0
                if judge is not None and ev is None and ep.in_speech:
                    if asked and voiced >= ep.start_frames:                      # ha ripreso a parlare davvero (non un respiro): la prossima pausa si giudica da capo
                        ep.end_frames, asked, think_left, think_at = base_end, False, None, None
                    elif think_left is not None:
                        think_left -= 1
                        if think_left <= 0:
                            ev, forced = "end", True                             # il silenzio massimo, contato dal primo «sta pensando»: un respiro non lo fa ripartire
                    elif ep.run == pause and not asked and ep.speech_frames >= ep.min_speech_frames:
                        asked = True
                        done = await self._judge_turn(judge, frames)
                        if done:
                            ev, forced = "end", True                             # ha finito: risponde subito, senza aspettare il resto del silenzio
                        elif done is False:
                            ep.end_frames = wait                                 # sta pensando («e poi…»): gli lascia piu' tempo
                            think_left, think_at = wait - pause, len(frames) - pause
                if ev == "end":
                    audio = np.concatenate(frames)
                    self._learn_level(audio)
                    if forced:                                                   # chiusa da Smart Turn: ~250 ms di coda dopo l'ultima voce (senza il respiro)
                        keep = think_at + 8 if think_at is not None else len(frames) - max(0, ep.run - 8)
                        if 0 < keep < len(frames) and keep * len(frames[0]) > 4000:
                            audio = audio[:keep * len(frames[0])]
                    elif ep.run >= ep.end_frames:                                # chiuso dal silenzio: tieni solo ~250 ms di coda
                        cut = (ep.end_frames - 8) * len(frames[0])
                        if 0 < cut < len(audio) - 4000:
                            audio = audio[:-cut]
                    if live is not None:
                        live.live_finish(audio)                                  # il testo lo riprende il riconoscimento con questo stesso audio
                        live = None
                    return audio
                if ev == "timeout":
                    return None
            return None
        finally:
            if live is not None:
                live.live_cancel()

    # ---------------------------------------------------------------- risposta
    @staticmethod
    def _tool_followup(call, result: str) -> list[dict]:
        return [{"role": "assistant", "content": f"[[{call.name}: {call.arg}]]"},
                {"role": "user", "content": (f"(System data, not said by the user: {result})\n"
                                             f"Now answer the user out loud, in one or two sentences, in your own words, as if you knew it yourself. "
                                             f"Don't mention the system, don't say 'searched', no commands.") if i18n.is_en() else
                                            (f"(Dati dal sistema, non detti dall'utente: {result})\n"
                                             f"Rispondi ora all'utente a voce, in una o due frasi, con parole tue, come se lo sapessi tu. "
                                             f"Non nominare il sistema, non dire 'cercato', nessun comando.")}]

    def _llm_temperature(self) -> float:
        """La temperatura di base del chatbot in uso (config): la «mossa» del turno la sposta un po' (piu' ferma per spiegare, piu' libera per i pareri)."""
        for b in self.router.brains:
            if isinstance(b.get("llm"), dict) and b["llm"].get("temperature") is not None:
                return float(b["llm"]["temperature"])
        return 0.7

    def _sentence_cap(self, user_text: str) -> int:
        """Quante frasi al massimo: poche per una chiacchiera, di piu' se chiede di spiegare. Un modello piccolo, lasciato libero, fa dei monologhi."""
        n = int(self.cfg.get("human", {}).get("max_sentences", 3))
        kind = style.long_kind(user_text)
        if kind == "explain":
            return int(self.cfg.get("human", {}).get("max_sentences_long", 20))      # glielo ha chiesto: puo' distendersi
        if kind == "quiz":
            return 4
        t = normalize(user_text)
        if style._QUESTION_WORDS.match(t) or len(user_text.split()) >= 28:
            return n + 2
        return n

    def _thin_name(self, s: str) -> str:
        """Il nome dell'utente in una frase del chatbot: lo si lascia una volta ogni tanto, altrimenti si toglie (e si evita di farlo storpiare alla voce)."""
        name = self._user_name()
        if not name or not re.search(rf"\b{re.escape(name)}\b", s):
            return s
        if "niente_nome" in self._prefs():                                      # gli ha chiesto di non chiamarlo per nome (MEMO-07)
            return style.strip_vocative(s, name)
        if self._turn_no - self._name_turn >= int(self.cfg.get("human", {}).get("name_every", 6)):
            self._name_turn = self._turn_no
            return s
        return style.strip_vocative(s, name)

    async def _llm_intent(self, text: str) -> ToolCall | None:
        """Chiede al chatbot di «decodificare» una richiesta d'azione che le regole non hanno capito. Vedi llmintent.py per le garanzie."""
        from . import llmintent
        system, user = llmintent.prompt(text)
        try:
            out = await self._generate_text(system, user, max_tokens=70, temperature=0.0)
        except Exception as e:                                                  # noqa: BLE001
            log.warning("decodifica con il chatbot non riuscita: %s", e)
            return None
        call = llmintent.parse(out)
        if call and call.name == "SCHERMO" and call.arg.startswith("parere"):
            call = ToolCall("SCHERMO", "parere|" + text.strip(" .!?"))                          # la domanda com'e' stata detta
        if call and call.name in ("CONVERTI", "DATA", "CASO", "AIUTO"):                          # strumenti che leggono la frase intera (se non capiscono, lo dicono: meglio di un chatbot che inventa)
            call = ToolCall(call.name, "" if call.name == "AIUTO" else text)
        ok = bool(call and llmintent.grounded(call, text) and llmintent.plausible(call, text))
        log.info("DECODIFICA (chatbot) %r -> %r (%s)", text, out.strip()[:90], "ok" if ok else "scartata" if call else "nessuno")
        return call if ok else None

    def _ungrounded(self, call: ToolCall, user_text: str) -> str | None:
        """None se quello che il chatbot ha chiesto a uno strumento e' coerente con cio' che l'utente ha detto; altrimenti una risposta onesta.
        I modelli piccoli, davanti a «prova a creare un promemoria», inventano un [[TIMER: 10:00 | caffe']] mai chiesto."""
        t = normalize(user_text)
        if call.name == "TIMER":
            from .timeparse import parse_when
            import datetime as dt
            from .tools import parse_duration
            w = parse_when(user_text, dt.datetime.now())
            if not (parse_duration(t) or (w and w.has_time)):
                return i18n.pick("Non ho capito per quanto tempo o a che ora. Dimmelo, ad esempio: metti un timer di dieci minuti.", "I didn't catch how long or at what time. Tell me, for example: set a timer for ten minutes.")
        if call.name == "CALCOLA":                                              # «controlla se funziona» -> [[CALCOLA: 10 - 0]]: un calcolo che nessuno ha chiesto
            want = {int(n) for n in re.findall(r"\d+", call.arg)}
            said = {int(n) for n in re.findall(r"\d+", t)}
            for w in t.split():
                v = intent.number_it(w) if not i18n.is_en() else intent_en.number_en(w)
                if v is not None:
                    said.add(v)
            if not want or not want <= said:
                return i18n.pick("Che calcolo vuoi che faccia? Dimmi i numeri, ad esempio: quanto fa dodici per sette.", "What should I calculate? Tell me the numbers, for example: what is twelve times seven.")
        if call.name == "RICORDA" and not re.search(r"\b(?:ricord\w*|segnat\w*|tieni a mente|non dimenticare|memorizza\w*|annota\w*|appunta\w*|remember|note|keep in mind|don t forget|memorize|write down|jot down|make a note)\b", t):
            return i18n.pick("Se vuoi che me lo ricordi dimmelo così: ricordati che, e poi quello che vuoi.", "If you want me to remember it, say it like this: remember that, and then whatever you want.")
        return None

    def _workspace_files(self) -> list[str] | None:
        """I nomi dei file nella cartella di Aria (per riconoscere «cosa dice il contratto…»), oppure None se non c'e' una cartella."""
        try:
            ws = self.tools._ws()
            return [n for n, _sz in ws.list()] if ws is not None else None
        except Exception:                                                       # noqa: BLE001
            return None

    def _fix_heard(self, text: str) -> str:
        """Il riconoscimento scrive «a orecchio» i nomi che non conosce («Maria» per «Mario», «Sonnium» per «Somnium»): torna la parola che Aria conosce
        (nome e citta' dell'utente, nomi dei file nella sua cartella). Vedi lexicon.py."""
        if not text.strip():
            return text
        words = self._learned_words()
        if words:                                                               # VOCE-08: le forme sentite male delle parole insegnate
            from .memoria import apply_aliases
            fixed = apply_aliases(text, words)
            if fixed != text:
                log.info("parola corretta: %r -> %r", text, fixed)
                text = fixed
        if not self.cfg.get("human", {}).get("fix_names", True):
            return text
        try:
            from .lexicon import Lexicon
            lex = Lexicon()
            lex.add_all([w["word"] for w in words])
            if self.memory:
                prof = self.memory.profile()
                lex.add_all([prof.get("name", "")], loose=True, person=True)       # il tuo nome: «quasi» uguale solo quando ti presenti (lexicon._SELF_INTRO)
                if not _names_a_person(text):                                        # «manda un messaggio a Luca» con la citta' Lucca: e' una persona
                    lex.add_all([prof.get("city", "")], loose=True, place=True)
            for n in self._workspace_files() or []:
                lex.add_all(re.split(r"[\s_\-.]+", n.rsplit(".", 1)[0]))
            fixed = lex.correct(text)
            if fixed != text:
                log.info("nome corretto: %r -> %r", text, fixed)
            return fixed
        except Exception as e:                                                  # noqa: BLE001
            log.debug("correzione dei nomi non riuscita: %s", e)
            return text

    async def reply_events(self, messages: list[dict]) -> AsyncIterator[tuple[str, object]]:
        """Genera ('sentence', testo) e ('tool_start', ToolCall). Le richieste ovvie (meteo, timer, calcoli...) partono
        subito (intent.detect); per il resto il modello puo' chiedere uno strumento con [[COMANDO: ...]] (fino a 2 giri)."""
        last_user = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")
        turn, self._rhythm = self._rhythm, None                                  # la mossa vale per questa risposta e basta (non per il giro dopo uno strumento)
        plan, self._arb.plan = self._arb.plan, arbiter.Plan()                    # e cosi' la regia (domande, reazione, parola del parlato, parere da ricordare)
        self._turn_no += 1
        if self._resume is not None:                                            # VOCE-09: «continua» dopo un'interruzione: le frasi gia' scritte, dalla frase tagliata in poi
            rest, self._resume = self._resume, None
            quiet, self._resume_quiet = self._resume_quiet, None
            off, self._resume_off = self._resume_off, False
            lines = [dialog.resume_prefix(self._last_closing)] + rest
            if quiet or off:                                                    # appunti, mail, etichette: si riprendono a voce, ma restano fuori da cronologia e registro
                self._quiet_now, self._offrecord_now = quiet, off               # (e le frasi di una modalita' fuori dalla cronologia)
                yield "sentence", lines[0]
                for s in rest:
                    yield ("quiet" if quiet else "sentence"), s
                if not off:
                    self.history.append({"role": "assistant", "content": untrusted_placeholder(quiet)})
                return
            for s in lines:
                yield "sentence", s
            self.history.append({"role": "assistant", "content": " ".join(lines)})
            return
        if self._mode_turn is not None:                                         # blocco 5: il turno di una modalita' (detto come una risposta: riempitivo, interruzione a voce)
            async for ev in self._mode_events():
                yield ev
            return
        files = self._workspace_files()
        pre, self._hands_pre = self._hands_pre, None
        slot, self.pending_slot = self.pending_slot, None
        if slot is not None:                                                    # aveva chiesto un pezzo mancante: questa frase e' la risposta (a meno che cambi discorso)
            cancel = intent.slot_cancelled(last_user)
            if cancel and slot.name == "PAROLA":                                # «no» risponde a «è giusto?» (VOCE-08): non e' un «lascia stare»
                rest = re.sub(r"^(?:no|nope)\b[\s,.!]*", "", normalize(last_user))
                cancel = bool(rest) and intent.slot_cancelled(rest)
            elif cancel and slot.name in ("DIARIO", "CANZONE", "MANI_TESTO") and len(normalize(last_user).split()) > 3:
                cancel = False                                                  # «niente di speciale, giornata tranquilla» e' proprio quello da scrivere (e un verso non e' un «lascia stare»)
            if cancel:
                if slot.name in HANDS_TOOLS:
                    self.tools.mani_lascia()                                    # (via i numeri dallo schermo)
                msg = random.choice(["Va bene, lascio stare.", "Ok, niente.", "Va bene, annullo."])
                self.history.append({"role": "assistant", "content": msg})
                yield "sentence", msg
                return
            other = intent.detect(last_user, files, screen_on=bool(getattr(self.tools, "_screen_engine", lambda: None)()))
            if slot.name == "MANI_TESTO":                                       # «Cosa scrivo?»: il testo e' la risposta, qualunque cosa dica («che ore sono?»), tranne un altro comando per le mani
                pre = None if intent_mani.cambia_idea(other) else intent.merge_slot(slot, last_user)
            elif slot.name == "CANZONE" or other is None or other.name == slot.name or other.name == "NON_SO" or other.name in SIDE_EFFECT_TOOLS:   # «chiama il commercialista alle nove» e' il CONTENUTO del promemoria, non un ordine di telefonare; un verso e' sempre il verso (SAPERE-08)
                pre = intent.merge_slot(slot, last_user)
        convert_note = ""
        if pre is None:
            pre = estensioni.match(self.cfg, last_user)                         # BASE-03: una frase collegata da te a un'estensione (prima delle regole; senza estensioni: None)
        if pre is None and self.cfg.get("tools", {}).get("intent", True):
            pre = intent.detect(last_user, files, screen_on=bool(getattr(self.tools, "_screen_engine", lambda: None)()))
            if pre is None and self._list_ctx and self._list_ctx[1] == self._turn_no - 1:      # «aggiungi anche le uova»
                pre = intent.list_followup(last_user, self._list_ctx[0])
            if pre is None and self._last_query and intent.is_save_last(last_user):               # «mettila nella cartella» dopo una ricerca
                pre = ToolCall("RICERCA", self._last_query)
            if pre is None and self._last_power is not None:                                       # «lo metti come promemoria, non come evento» / «cambia caffè con tabacchi»
                target = intent.convert_target(last_user)
                if target and target != self._last_power.name and self._last_power.name in ("EVENTO", "PROMEMORIA"):
                    pre = ToolCall(target, self._last_power.arg)
                    convert_note = (i18n.pick("L'evento che avevo messo prima resta in calendario: toglilo tu, se non ti serve.", "The event I added before stays in the calendar: remove it yourself if you don't need it.") if target == "PROMEMORIA"
                                    else i18n.pick("Il promemoria di prima resta: toglilo tu, se non ti serve.", "The earlier reminder stays: remove it yourself if you don't need it."))
                rep = intent.replace_words(last_user)
                if pre is None and rep and rep[0].lower() in self._last_power.arg.lower():
                    pre = ToolCall(self._last_power.name, re.sub(re.escape(rep[0]), rep[1], self._last_power.arg, count=1, flags=re.I))
                    convert_note = i18n.pick("Quello di prima non lo so cancellare: resta, toglilo tu dall'app.", "I can't delete the earlier one: it stays, remove it yourself from the app.")
        if pre is None and (kind_save := intent.is_save_reply(last_user)):                    # «scrivimi tutta la ricetta in un file», «mettilo nella cartella»: salva QUELLO DI CUI STATE PARLANDO
            import json as _json
            past = self.history[:-1] if self.history and self.history[-1]["role"] == "user" and self.history[-1]["content"] == last_user else self.history
            earlier = [m for m in past[-9:] if m["content"].strip()]                         # senza la frase di adesso
            last_long = next((m["content"] for m in reversed(earlier) if m["role"] == "assistant" and len(m["content"]) >= 160), None)
            dictated = len(last_user) >= 200                                                  # il testo con cui lavorare e' nella stessa frase («ti leggo questo testo… scrivi le altre strofe e mettile in un file»)
            if last_long or len(earlier) >= 2 or dictated:
                pre = ToolCall("SALVA", _json.dumps({"kind": kind_save, "request": last_user, "source": last_long or "",
                                                    "history": [{"role": m["role"], "content": m["content"][:1800]} for m in earlier[-8:]]}, ensure_ascii=False))
            else:                                                                           # non c'e' niente da salvare: lo dice, non promette
                guard = i18n.pick("Non ho ancora niente da mettere in un file. Dimmi di cosa lo vuoi, ad esempio: scrivimi la ricetta degli gnocchi alla romana in un file.", "I don't have anything to put in a file yet. Tell me what it should be about, for example: write me the recipe for carbonara in a file.")
                log.info("richiesta di file senza argomento: %r", last_user)
                self.history.append({"role": "assistant", "content": guard})
                yield "sentence", guard
                return
        if pre is not None and pre.name == "SCHERMO" and pre.arg == "indica|" and not getattr(self.tools, "recent_found", lambda: False)():
            pre = self._show_made()                                                             # «mostramelo» senza aver appena cercato qualcosa sullo schermo: quello che ha appena creato (BASE-01); se niente, parlava d'altro
        if pre is not None and pre.name == "MOSTRA" and not pre.arg:
            pre = self._show_made() or pre                                                      # «dove l'hai messo?»: l'ultima cosa creata (se non c'e', lo dice)
        if pre is not None and pre.name == "RICERCA" and not pre.arg.strip() and self._last_query:
            pre = ToolCall("RICERCA", self._last_query)                                          # «fammi una ricerca e salvala»: su quello di cui stavate parlando
        if pre is None and self.cfg.get("human", {}).get("action_guard", True) and not self._delicate:          # (in un momento delicato «nessuno mi chiama mai» non e' un comando da decodificare)
            domain = intent.action_like(last_user) or intent.file_attempt(last_user) or intent.screen_attempt(last_user)             # sembra una richiesta d'azione ma le regole non l'hanno capita
            if self.cfg.get("human", {}).get("llm_intent", True) and ((domain and not domain[2]) or (domain is None and intent.request_like(last_user))):
                pre = await self._llm_intent(last_user)                                          # ultima rete: il chatbot la «decodifica» (solo con parole dette dall'utente)
            guard = None
            if pre is None:
                guard = intent.not_understood(domain) if domain else None                       # altrimenti lo dice onestamente, non lascia inventare al chatbot
                if guard is None and self._last_power is not None and intent.replace_words(last_user):
                    guard = i18n.pick("Cambiare quello che ho già creato non so farlo. Dimmelo da capo, completo, e ne creo uno nuovo.", "I can't change what I already created. Tell me again from the start, in full, and I'll create a new one.")
            if guard:
                log.info("richiesta d'azione non capita: %r", last_user)
                self.history.append({"role": "assistant", "content": guard})
                yield "sentence", guard
                return
        if pre is not None:
            if pre.name in SLOW_TOOLS and (pre.name not in NEEDS_FOLDER or self.tools._ws() is not None) and (pre.arg.split("|")[-1].strip() or pre.name in ("BRIEFING", "SCHERMO")) \
                    and (pre.name != "SCHERMO" or getattr(self.tools, "_screen_engine", lambda: None)()):
                yield "tool_start", pre
                yield "sentence", random.choice(_working("doc" if pre.name in ("SCRIVI", "SALVA") else "screen" if pre.name == "SCHERMO" else ""))                # lavora qualche secondo: intanto lo dice
            else:
                yield "tool_start", pre
            result = await self._run_tool(pre)
            if result == PASS:                                                  # non era un comando vero ("apri il tuo cuore"): ne parla il chatbot
                pre = None
        if pre is not None:
            if result.startswith(CONFIRM + "|"):                                # es. una scorciatoia: parte solo dopo il si' a voce
                _c, tool, targ, question = result.split("|", 3)
                self.pending_confirm = ToolCall(tool, targ)
                self.history.append({"role": "assistant", "content": question})
                yield "sentence", question
                return
            if result.startswith(ASK + "|"):                                    # manca un pezzo (quando? cosa?): lo chiede e aspetta la risposta
                _a, tool, partial, question = result.split("|", 3)
                question = dialog.as_repair(question, last_user)                # CONV-08: l'ora l'aveva detta ma si e' persa: «A che ora, scusa?»
                self.pending_slot = ToolCall(tool, partial)
                self.history.append({"role": "assistant", "content": question})
                yield "sentence", question
                return
            self._after_tool(pre, result)
            if pre.name in UNTRUSTED_TOOLS:                                     # appunti, mail, etichette, nomi della casa: nel registro solo quanto e' lungo, mai il testo
                log.info("STRUMENTO (a monte) %s -> (%d caratteri)", pre.name, len(result))
            elif pre.name in HANDS_TOOLS:                                       # il testo da scrivere puo' essere privato: nel registro solo quante mosse e quali
                log.info("STRUMENTO (a monte) %s(%s) -> (%d caratteri)", pre.name, intent_mani.anon(pre.arg), len(result))
            else:
                log.info("STRUMENTO (a monte) %s(%s) -> %s", pre.name, pre.arg, result[:120])
            if result == NEED_CITY:
                async for ev in self._ask_city_for_weather(pre.arg):
                    yield ev
                return
            if pre.name in UNTRUSTED_TOOLS or (pre.name in SPEAK_VERBATIM and self.cfg.get("tools", {}).get("speak_verbatim", True)):     # (testo di altri: sempre detto cosi', mai dato al chatbot)
                ch = SentenceChunker(first_min=1, min_len=1)               # la risposta dello strumento e' gia' una frase: si legge cosi'
                parts = [s for s in ch.push(result + " ")] + list(ch.flush())
                kind = "quiet" if pre.name in UNTRUSTED_TOOLS else "sentence"      # (testo scritto da altri: si dice, ma nel registro non va)
                if kind == "quiet":
                    self._quiet_now = pre.name                                  # (se lo interrompe, anche il pezzo sentito e il resto restano fuori dalla cronologia)
                for s in parts:
                    yield kind, s
                if convert_note:
                    yield "sentence", convert_note
                    result = result + " " + convert_note
                tone = self._take_sound(pre.name)                              # SAPERE-09: «Ecco il La.» e poi la nota
                if tone is not None:
                    yield "tone", tone
                if pre.name in UNTRUSTED_TOOLS:                                 # un testo scritto da altri (appunti, mail, etichette) non resta nella conversazione:
                    result = untrusted_placeholder(pre.name)                      # il chatbot non deve poterci leggere ordini, e la memoria non deve impararlo
                self.history.append({"role": "assistant", "content": result})
                return
            messages = messages + self._tool_followup(pre, result)
        cap = self._sentence_cap(last_user)
        prefs = self._prefs()                                                   # MEMO-07: come vuole le risposte (applicato qui, non solo chiesto al modello)
        if "corte" in prefs:
            cap = min(cap, 2)
        elif "lunghe" in prefs:
            cap = max(cap, int(self.cfg.get("human", {}).get("max_sentences", 3)) + 3)
        no_q = "niente_domande" in prefs or not plan.can_ask or pre is not None   # CONV-06: niente domande se non e' il suo turno di farne, ne' dopo un comando
        for hop in range(3):
            chunker, tf, call = SentenceChunker(first_min=int(self.t.get("first_chunk_min_chars", 30))), TagFilter(), None
            spoken: list[str] = []
            capped, n_sent, open_frag, claimed = False, 0, False, False
            tn = turn if hop == 0 and pre is None else None                      # dopo uno strumento si risponde con i dati, non con la «mossa»
            gov = rhythm.Governor(tn)
            lead = self._lead(plan) if hop == 0 and pre is None else None        # CONV-03/10: la reazione o la parola del parlato in testa alla prima frase
            no_q = no_q or hop > 0
            long_kw = {"max_tokens": int(self.cfg.get("human", {}).get("long_max_tokens", 900))} if style.long_kind(last_user) == "explain" else {}
            cap_h = cap
            if tn:
                long_kw = {"max_tokens": tn.max_tokens, "temperature": rhythm.temperature(tn, self._llm_temperature())}
                cap_h = min(cap, tn.max_sentences)
            async for tok in self.router.llm_stream(messages, **long_kw):
                text, calls = tf.push(tok)
                for s in chunker.push(text):
                    if lead is not None and not spoken:
                        s = lead.strip(s)                                       # CONV-03: la reazione la dice lei («Ma dai!»): via quella del chatbot in testa
                    if self.cfg.get("human", {}).get("clean_replies", True):
                        if not spoken:
                            s = style.clean_reply(s)                            # via «Certamente!», «Aria:» e simili in testa alla risposta
                        if style.has_false_claim(s):
                            claimed = True                                      # «Fatto, ho aggiunto…» senza che sia partito niente: non si dice
                        s = style.drop_fabrications(s, last_user)               # via le esperienze inventate («ho letto che…»)
                        s = self._thin_name(style.strip_markdown(s))
                        s = style.polish(s, prior=bool(spoken))                 # via i connettivi da tema e le chiusure da assistente («sono qui se vuoi parlarne»)
                        if self._delicate:
                            s = crisis.drop_invented_numbers(s)                 # CONV-14: i numeri d'aiuto li dice solo il testo fisso (il chatbot potrebbe sbagliarli)
                        if not s.strip():
                            continue
                    before = n_sent
                    s, n_sent, open_frag, capped = _clip_sentences(s, cap_h, n_sent, open_frag)   # una chiacchiera non e' un discorso: oltre il tetto si ferma (a fine frase)
                    s = gov.take(s) if s else s                                 # la mossa del turno: niente domande dove non vanno, lunghezza nel budget
                    if s and no_q:
                        s = _drop_questions(s, first=before == 0)               # «non farmi domande», o non e' il momento (CONV-06): via le domande, tranne la prima frase
                    if s:
                        if lead is not None and not spoken:
                            s = lead.apply(s)                                   # CONV-03/10: «Ma dai! …» oppure «Guarda, …»
                        spoken.append(s)
                        yield "sentence", s
                    if (capped or gov.done) and not calls:
                        capped = True
                        break
                    capped = False
                if calls:
                    call = calls[0]
                    break
                if (n_sent >= cap_h and not open_frag) or gov.done:
                    capped = True
                    break
            if call is None:
                if not capped:
                    for s in list(chunker.flush()) + [tf.flush().strip()]:
                        if not s:
                            continue
                        if spoken and not re.search(r"[.!?…»\")]$", s.strip()):    # risposta tagliata a meta' dal limite di lunghezza: il pezzo senza fine non si dice
                            continue
                        if lead is not None and not spoken:
                            s = lead.strip(s)
                        if self.cfg.get("human", {}).get("clean_replies", True):
                            if not spoken:
                                s = style.clean_reply(s)
                            claimed = claimed or style.has_false_claim(s)
                            s = style.drop_fabrications(s, last_user)
                            s = self._thin_name(style.strip_markdown(s))
                            s = style.polish(s, prior=bool(spoken))
                            if self._delicate:
                                s = crisis.drop_invented_numbers(s)
                            if not s.strip():
                                continue
                        before = n_sent
                        s, n_sent, open_frag, hit = _clip_sentences(s, cap_h, n_sent, open_frag)
                        s = gov.take(s) if s else s
                        if s and no_q:
                            s = _drop_questions(s, first=before == 0)
                        if s:
                            if lead is not None and not spoken:
                                s = lead.apply(s)
                            spoken.append(s)
                            yield "sentence", s
                        if hit or gov.done:
                            break
                if not spoken and claimed:                                      # aveva solo detto di aver fatto qualcosa che non ha fatto: lo dice onestamente
                    spoken.append(style.not_understood())
                    yield "sentence", style.not_understood()
                if not spoken and lead is not None and (r := lead.alone()):     # il chatbot aveva detto solo «Che bello!»: resta la reazione sua
                    spoken.append(r)
                    yield "sentence", r
                if plan.topic is not None and plan.topic_req == "proponi" and spoken and not arbiter.proposal_voiced(" ".join(spoken), plan.topic[1]):
                    q = arbiter.topic_question(plan.topic[1])                    # CONV-07: il chatbot non ha proposto l'argomento («io sono qui, pronta ad
                    if q:                                                         #  ascoltare…», banco del blocco 7): la domanda la fa lei
                        spoken.append(q)
                        yield "sentence", q
                    else:
                        self._arb.unvoiced()                                     # (senza proposta, un «ok, va bene» dopo non e' un si' all'argomento)
                self._after_reply(" ".join(spoken).strip(), plan, lead.said if lead is not None else None, opinion=hop == 0 and pre is None)
                self.history.append({"role": "assistant", "content": " ".join(spoken).strip()})
                return
            for s in chunker.flush():
                spoken.append(s)
                yield "sentence", s
            yield "tool_start", call
            if call.name not in MODEL_TOOLS:                                    # file e Mac partono solo da una richiesta dell'utente
                log.warning("il chatbot ha provato a lanciare %s: rifiutato", call.name)
                result = i18n.pick(REFUSED, REFUSED_EN)
            elif (why := self._ungrounded(call, last_user)) is not None:         # il chatbot si e' inventato i dati (un timer di 10:00 «per il caffe'» mai chiesto)
                log.warning("il chatbot ha lanciato %s(%s) senza che l'utente l'avesse chiesto: rifiutato", call.name, call.arg)
                self.history.append({"role": "assistant", "content": why})
                yield "sentence", why
                return
            else:
                result = await self._run_tool(call)
            if result.startswith(ASK + "|"):                                    # manca un pezzo (per quanto tempo?): lo chiede, non lo fa dire al modello
                _a, tool, partial, question = result.split("|", 3)
                question = dialog.as_repair(question, last_user)                # CONV-08: l'ora l'aveva detta ma si e' persa: «A che ora, scusa?»
                self.pending_slot = ToolCall(tool, partial)
                self.history.append({"role": "assistant", "content": question})
                yield "sentence", question
                return
            if call.name == "CERCA":
                self._last_query = call.arg
            log.info("STRUMENTO %s(%s) -> %s", call.name, call.arg, result[:120])
            if result == NEED_CITY:
                async for ev in self._ask_city_for_weather(call.arg):
                    yield ev
                return
            messages = messages + self._tool_followup(call, result)
        yield "sentence", i18n.pick("Scusa, mi sono incartata.", "Sorry, I got tangled up.")

    async def respond(self):
        """Parla la risposta. Se l'utente interrompe, ferma tutto e restituisce i frame gia' catturati."""
        messages = [{"role": "system", "content": self.sys_prompt}] + alternating(self.history[-self.cfg["memory"]["history_turns"] * 2:])
        q: asyncio.Queue = asyncio.Queue()
        self._said_now, self._handed = [], []
        self._quiet_now, self._offrecord_now = None, False
        self._text_hold = False
        self._stop_point = None
        self._reply_lang = self._turn_lang()
        self._cap_base = getattr(self.speaker, "queued_samples", None)
        gen = asyncio.create_task(self._produce(messages, q))
        play = asyncio.create_task(self._consume(q))
        self._cap_sent = {}
        if self.cfg["audio"]["barge_in"]:
            mon = asyncio.create_task(self._monitor_barge_in())                  # con le cuffie: basta il rilevatore di voce
        elif self.cfg["audio"].get("barge_in_words", True):
            mon = asyncio.create_task(self._monitor_barge_in_words())            # con le casse: si guardano le parole
        else:
            mon = None
        stop = asyncio.create_task(self._stop_evt.wait())
        waiting = {play, stop} | ({mon} if mon else set())
        while True:
            done, _ = await asyncio.wait(waiting, return_when=asyncio.FIRST_COMPLETED)
            if mon and mon in done and not (mon.cancelled() or mon.exception() or mon.result()) and not ({play, stop} & done):
                waiting.discard(mon)                                       # l'interruzione a voce non e' disponibile: si continua ad aspettare la fine della frase o lo stop
                continue
            break
        stop.cancel()
        carry = None
        mon_res = mon.result() if (mon and mon in done and not mon.cancelled() and not mon.exception()) else None
        if stop in done:
            log.info("fermata dall'utente (stop)")
            if self._offrecord_now and self._quiet_now == "LETTURA":
                self._note_cut(gen.done(), self._stop_point)                   # SAPERE-10: la lettura riprende dalla frase a cui era arrivata
            self._stop_point = None
            self.speaker.stop()
            for t in (gen, play, mon):                                     # (anche il monitor dell'interruzione a voce: se restava vivo, respond() aspettava che l'utente dicesse qualcosa
                if t is not None:                                          #  e Aria sembrava ancora «sta parlando» a voce spenta)
                    t.cancel()
        elif mon_res:
            log.info("interrotta dall'utente")
            carry = mon_res
            self._note_cut(gen.done())                                     # VOCE-09: a che frase era arrivata (PRIMA di stop(), che svuota i sottotitoli)
            self.speaker.stop()
            for t in (gen, play):
                t.cancel()
        else:
            if mon:
                mon.cancel()
            await asyncio.gather(gen, return_exceptions=True)
            if self._cut is not None and len(re.findall(r"[.!?…](?=\s|$)", " ".join(self._said_now))) >= 3:
                self._cut = None                                           # una risposta lunga su altro ha preso il posto di quella interrotta: «continua» vale per questa
        await asyncio.gather(gen, play, *( [mon] if mon else []), return_exceptions=True)
        aec = getattr(self, "_aec", None)
        if aec is not None and aec.conv < 0.999:
            log.info("eco di Aria nel microfono: resta il %.0f%% dell'energia dopo il filtro (azzerato %d volte)", aec.conv * 100, aec.resets)
        if self._aec_dbg:
            self._save_aec_debug()
        if carry is None and not getattr(self.mic, "cleaned", False) and not self.text_only:          # (col filtro eco del Mac il microfono ha solo l'utente: se ha gia' cominciato a parlare non si butta niente)
            if not self.cfg["audio"]["barge_in"]:
                await asyncio.sleep(0.3)                                   # senza eco-cancellazione: lascia spegnere la "coda" del suono
            self.mic.flush()
        return carry

    async def _produce(self, messages: list[dict], q: asyncio.Queue) -> None:
        got_sentence = False
        started = asyncio.get_running_loop().time()
        self._filler_said = False
        fkind = self._arb.plan.filler                                            # (la regia la decide prima: reply_events poi la consuma)
        other = self._reply_lang is not None                                     # SAPERE-05: una risposta in inglese non comincia con un «Allora…» in italiano

        async def filler_timer():
            await asyncio.sleep(self.t["filler_after_ms"] / 1000)
            if not got_sentence and not other and (f := self._filler(kind=fkind)):
                self._filler_said = True                                        # (subito, prima di cedere il turno: la prima frase poi non aggiunge un «guarda,»)
                log.info("(riempitivo dopo %.0f ms: «%s»)", (asyncio.get_running_loop().time() - started) * 1000, f[0])
                await q.put((f[0], asyncio.ensure_future(self._const(f[1], f[2]))))

        ft = asyncio.create_task(filler_timer())
        try:
            async for kind, val in self.reply_events(messages):
                if kind in ("sentence", "quiet"):                               # «quiet»: appunti, mail, etichette (testo di altri): detto, ma non scritto nel registro
                    lang = getattr(val, "lang", "")
                    val = strip_emoji(val)
                    if not val:
                        continue
                    if lang:
                        val = Line(val, lang)                                   # (SAPERE-05: la frase in un'altra lingua resta tale, anche nel «continua» dopo un'interruzione)
                    if not got_sentence:                                        # CONV-02: quanto ci mette la prima frase vera (la misura per tarare il riempitivo)
                        log.info("(prima frase dopo %.0f ms)", (asyncio.get_running_loop().time() - started) * 1000)
                    got_sentence = True
                    if kind == "quiet":
                        log.info("ARIA: (testo scritto da altri, %d caratteri)", len(val))
                    else:
                        log.info("ARIA: %s", val)
                    self._said_now.append(val)                                  # per riconoscere la sua voce che rientra nel microfono (interruzione a voce)
                    if not self._captions_synced():
                        self.hub.transcript("aria", val, final=False)
                    await q.put((val, asyncio.create_task(self._tts(val))))
                elif kind == "tone":                                            # SAPERE-09: una nota da suonare dopo la frase (niente testo: non e' parlato)
                    await q.put(("", asyncio.ensure_future(self._const(*val))))
                elif kind == "tool_start" and not got_sentence and not other and (f := self._filler(tool=True)):
                    got_sentence = True
                    await q.put((f[0], asyncio.ensure_future(self._const(f[1], f[2]))))
        except Exception as e:                                       # noqa: BLE001
            log.error("generazione fallita: %s", e)
            if not got_sentence:
                self._play_chime(CHIME_ERROR)
                await q.put((self._brain_down_message(), asyncio.create_task(self.router.synthesize(self._brain_down_message()))))
        finally:
            ft.cancel()
            await q.put(None)

    @staticmethod
    async def _const(pcm, sr):
        return pcm, sr

    async def _consume_text(self, q: asyncio.Queue) -> None:
        """Solo testo: ogni frase compare intera appena e' pronta. Si aspetta solo se sulla schermatina non c'e' posto per quello che non hai ancora
        avuto il tempo di leggere e, quando legge un testo lungo, prima di passare al pezzo dopo. I suoni che non sono voce (il La) si sentono."""
        while (item := await q.get()) is not None:
            text, job = item if isinstance(item, tuple) else (None, item)
            try:
                pcm, sr = await job
            except Exception as e:                                   # noqa: BLE001
                log.error("suono non pronto: %s", e)
                pcm, sr = np.zeros(0, dtype=np.int16), 16000
            if self.hub.state != State.SPEAKING:
                self._read.reset()                                              # una risposta nuova: la schermatina riparte pulita (due frasi di fila invece si aggiungono)
                self.hub.set_state(State.SPEAKING)
            if len(pcm):
                self.speaker.play(pcm, sr)
            if text:
                await self._read_wait(lambda: self._read.wait_for(text))        # noqa: B023  (si aspetta subito, non dopo)
                if self._stop_evt.is_set():
                    continue                                                    # hai premuto il tasto: il resto non compare
                self._bubble(first=not self._read.items)
                self._read.add(text)
                self.hub.transcript("aria", text, final=False)
                self._handed.append(text)
        if self._text_hold:
            await self._read_wait(self._read.left)
        await self.speaker.wait_done()

    async def _read_wait(self, left) -> None:
        """Solo testo: aspetta finche' `left()` (secondi) non arriva a zero, o finche' non premi il tasto."""
        while not self._stop_evt.is_set() and (s := left()) > 0:
            await asyncio.sleep(min(0.1, s))

    async def _consume(self, q: asyncio.Queue) -> None:
        if self.text_only:
            return await self._consume_text(q)
        first = True
        ticker = None
        try:
            while True:
                item = await q.get()
                if item is None:
                    break
                text = None
                if isinstance(item, tuple):                          # (testo, sintesi): il testo serve a riconoscere l'eco di quello che sta dicendo
                    text, item = item
                try:
                    pcm, sr = await item
                except Exception as e:                               # noqa: BLE001
                    log.error("sintesi vocale fallita: %s", e)
                    continue
                if first:
                    self.hub.set_state(State.SPEAKING)
                    ticker = asyncio.create_task(self._speaking_level())
                    first = False
                self.speaker.next_text = text
                self.speaker.play(pcm, sr)
                if text:
                    self._handed.append(text)
            await self.speaker.wait_done()
        finally:
            if ticker:
                ticker.cancel()

    def _live_cut(self) -> dict | None:
        """VOCE-09: il resto della risposta interrotta, se vale ancora (e lo toglie: chi lo usa lo rimette se serve). Non vale piu' dopo 90 s o dopo due
        richieste di mezzo («continua» torna a voler dire «vai avanti con questo»), ne' se Aria stava chiedendo qualcosa: «no», «aspetta» rispondono a quello."""
        cut, self._cut = self._cut, None
        if cut is None or time.time() - cut.get("t", 0) > 90 or cut.get("turns", 0) > 2:
            return None
        if self.pending_confirm is not None or self.pending_slot is not None or self.pending is not None:
            return None
        return cut

    def _cut_point(self) -> tuple[int, str]:
        """VOCE-09: a che frase della risposta in corso era arrivata la voce. Restituisce (indice in _said_now della frase tagliata, la parte gia' detta).
        Con le casse vere si guarda quanti campioni sono usciti rispetto ai sottotitoli (inizio, fine, testo); se non lo sanno dire, la frase tagliata
        e' l'ultima passata alle casse. Un indice oltre la fine vuol dire che aveva gia' detto tutto."""
        said, sp = self._said_now, self.speaker
        if self.text_only:
            return self._text_cut_point(), ""
        caps, played = list(getattr(sp, "captions", None) or []), getattr(sp, "played_samples", None)
        base = getattr(self, "_cap_base", None)
        if isinstance(base, (int, float)):
            caps = [c for c in caps if c[0] >= base]                                # solo le frasi di questa risposta
        if caps and isinstance(played, (int, float)):
            lag = float(self.t.get("cut_lag_ms", float(self.t.get("barge_in_ms", 260)) + 100)) / 1000
            played = max(0, played - int(lag * float(getattr(sp, "rate", 16000) or 16000)))     # ci si accorge dell'interruzione ~0,3 s dopo che e' cominciata
            last_heard = -1
            for start, end, text in caps:
                if text not in said:
                    continue                                                        # un riempitivo («Allora…») o una frase di prima
                i = said.index(text)
                if end <= played:
                    last_heard = max(last_heard, i)
                elif start <= played:
                    words = text.split()
                    k = int(len(words) * min(1.0, (played - start) / max(1, end - start) / 0.92))
                    return i, " ".join(words[:k])
            return last_heard + 1, ""
        handed = [t for t in self._handed if t in said]
        return (said.index(handed[-1]), "") if handed else (0, "")

    def _text_cut_point(self) -> int:
        """Solo testo: da che frase riprendere. Una risposta: dalla prima non ancora mostrata (le altre le hai davanti). La lettura di un testo lungo:
        da quella a cui eri arrivato leggendo."""
        shown = [t for t in self._handed if t in self._said_now]
        if not shown:
            return 0
        if self._text_hold:
            k = len(shown) - (len(self._read.items) - self._read.index())
            if 0 <= k < len(shown):
                return self._said_now.index(shown[k])
        return self._said_now.index(shown[-1]) + 1

    def _note_cut(self, complete: bool, point: tuple[int, str] | None = None) -> None:
        """VOCE-09: l'utente l'ha interrotta. In cronologia resta quello che ha sentito davvero (la frase tagliata finisce con «…»); il resto, dalla frase
        tagliata in poi, si tiene da parte per un eventuale «continua». `complete`: il chatbot aveva gia' finito di scrivere la risposta.
        `point`: il punto gia' preso (il tasto lo prende prima di fermare le casse)."""
        said = list(self._said_now)
        try:
            i, part = point if point is not None else self._cut_point()
        except Exception as e:                                                      # noqa: BLE001
            log.debug("punto dell'interruzione non calcolato: %s", e)
            i, part = 0, ""
        heard = " ".join(said[:i] + ([part.rstrip(",;:") + "…"] if part else [])).strip()
        self._cut = {"rest": said[i:], "complete": complete, "asked": False, "t": time.time(), "turns": 0}
        quiet, off = getattr(self, "_quiet_now", None), getattr(self, "_offrecord_now", False)
        if quiet or off:                                                            # stava leggendo testo scritto da altri: in cronologia solo il segnaposto, nel registro niente testo
            self._cut["quiet"], self._cut["off"] = quiet, off                       # (una modalita': niente in cronologia, il resto si puo' riprendere con «continua»)
            if off:
                pass
            elif complete and self.history and self.history[-1]["role"] == "assistant":
                if heard:
                    self.history[-1]["content"] = untrusted_placeholder(quiet)
                else:
                    self.history.pop()
            elif heard:
                self.history.append({"role": "assistant", "content": untrusted_placeholder(quiet)})
            log.info("(interrotta alla frase %d di %d: %s)", min(i + 1, len(said)), len(said), "testo scritto da altri" if quiet else (part or "")[:40])
            return
        if complete and self.history and self.history[-1]["role"] == "assistant":
            if heard:
                self.history[-1]["content"] = heard                                 # la risposta intera era gia' in cronologia: resta solo la parte sentita
            else:
                self.history.pop()
        elif heard:
            self.history.append({"role": "assistant", "content": heard})
        log.info("(interrotta alla frase %d di %d: %s)", min(i + 1, len(said)), len(said), (part or "")[:40])

    def _captions_synced(self) -> bool:
        """I sottotitoli seguono la voce (parola per parola) se le casse sanno dire cosa stanno suonando; altrimenti compaiono quando la frase e' pronta.
        In solo testo li mostra chi «dice» la frase (_consume_text), quando c'e' posto per leggerla."""
        if self.text_only:
            return True
        return bool(self.cfg.get("human", {}).get("captions_sync", True)) and hasattr(self.speaker, "captions")

    def _sync_captions(self) -> None:
        """Ai 30 Hz: per la frase che la voce sta dicendo manda allo schermo il testo fino alla parola a cui e' arrivata (un filo in anticipo, per leggerla mentre la senti).
        Prima apparivano tutte le frasi appena scritte dal chatbot e, se erano troppe per lo spazio, si vedeva solo la fine."""
        sp = self.speaker
        played = sp.played_samples
        look = int(0.25 * sp.rate)
        sent = self._cap_sent
        for start, end, text in list(sp.captions):
            if start > played + look:
                break
            if sent.get(end, 0) >= len(text):
                continue
            frac = (played + look - start) / max(1, end - start)
            n = len(text) if frac >= 0.92 else int(len(text) * frac / 0.92)            # la coda dell'audio e' la pausa dopo la frase, non parlato
            if n < len(text):
                j = text.find(" ", max(1, n))
                n = len(text) if j < 0 else j                                          # mai a meta' parola
            if n > sent.get(end, 0):
                sent[end] = n
                self.hub.transcript("aria", text[:n], final=False, sid=end, full=text)

    async def _speaking_level(self) -> None:
        done = getattr(self.speaker, "played_samples", 0)                              # le frasi delle risposte di prima sono ancora in elenco: non tornano sullo schermo
        self._cap_sent = {end: len(text) for _start, end, text in list(getattr(self.speaker, "captions", None) or []) if end <= done}
        while True:
            self.hub.set_level(self.speaker.level)
            if self._captions_synced():
                try:
                    self._sync_captions()
                except Exception as e:                                                  # noqa: BLE001
                    log.debug("sottotitoli a tempo: %s", e)
            await asyncio.sleep(1 / 30)

    async def _monitor_barge_in(self):
        """Mentre parla ascolta: se sente la voce dell'utente per ~260 ms, restituisce i frame raccolti."""
        need = max(2, int(self.t["barge_in_ms"] / FRAME_MS))
        run, tail = 0, deque(maxlen=need + 10)
        async for frame in self.mic.frames():
            tail.append(frame)
            if self.vad.prob(frame) >= 0.7:
                run += 1
                if run >= need:
                    return list(tail)
            else:
                run = max(0, run - 1)
        return None

    async def _monitor_barge_in_words(self):
        """Interruzione a voce senza cancellare l'eco: vedi bargein.py. Restituisce i frame da cui riprendere l'ascolto (o None)."""
        from . import bargein
        words = self._barge_stt() is not False                            # senza il riconoscimento di Apple resta solo l'ascolto nelle pause
        if not words and not (self.cfg["audio"].get("barge_in_gaps", True) and hasattr(self.speaker, "ref_at")):
            return None
        self.mic.flush()                                                  # il microfono ha accumulato le parole che l'utente ha appena detto: non sono un'interruzione
        win: deque = deque(maxlen=int(1.6 * 16000 / FRAME_SAMPLES))
        clean = bool(getattr(self.mic, "cleaned", False))                 # il microfono ha gia' l'eco tolto dal Mac (audio.VoiceMic): niente filtro nostro, niente attesa delle pause
        aec = None if clean else self._echo_canceller()
        if aec is not None:
            aec.soft_reset()
        gap = None
        if not clean and self.cfg["audio"].get("barge_in_gaps", True) and hasattr(self.speaker, "ref_at"):
            gap = bargein.GapListener(self.vad)                           # nelle pause tra le frasi le casse sono zitte: li' la voce e' dell'utente (vedi bargein.GapListener)
        if gap is not None or clean:
            self.vad.reset()
        voiced: deque = deque(maxlen=12)                                  # (solo con l'eco tolto) i blocchi degli ultimi ~0,4 s in cui c'e' voce: senza voce non si riconosce niente
        every = 6 if clean else 14                                        # una volta ogni ~190 ms (con l'eco tolto) o ~450 ms
        stats = {"windows": 0, "voiced": 0, "heard": ""}
        try:
            return await self._barge_in_loop(win, voiced, every, clean, aec, gap, words, stats)
        finally:
            if stats["windows"] or stats["voiced"] > 20:
                log.info("interruzione a voce%s: %d finestre riconosciute, %d blocchi con voce, ultimo sentito %r", " (microfono senza eco)" if clean else "", stats["windows"], stats["voiced"],
                         "(mentre leggeva testo di altri)" if self._quiet_now else stats["heard"][:50])      # (nel microfono puo' esserci la sua voce che legge gli appunti)

    def _barge_stt(self):
        """Il riconoscimento dell'interruzione a voce: quello integrato del Mac (creato la prima volta che serve), o False se non c'e'."""
        if self._bi_stt is None:
            import os
            from .stt import AppleSTT, apple_helper_path
            self._bi_stt = AppleSTT({}) if os.path.exists(apple_helper_path()) else False
        return self._bi_stt

    def _playing_lang(self) -> str | None:
        """SAPERE-05: la lingua della frase che le casse stanno dicendo, se non e' quella di Aria (nel turno che apre la pratica d'inglese
        l'introduzione e' in italiano e la domanda in inglese: l'interruzione a voce ascolta nella lingua di quello che suona)."""
        said = self._said_now
        if self._reply_lang is None or not said:
            return None
        try:
            i = self._cut_point()[0]
        except Exception as e:                                           # noqa: BLE001
            log.debug("frase in corso non trovata: %s", e)
            i = len(said) - 1
        return lang_of(said[min(max(i, 0), len(said) - 1)])

    async def _barge_in_loop(self, win, voiced, every, clean, aec, gap, words, stats):
        from . import bargein
        n, fails = 0, 0
        decider = bargein.Interrupter()                                  # conferma le decisioni deboli: la stessa parola in due finestre di fila (l'eco capito male cambia ogni volta)
        async for frame in self.mic.frames():
            win.append(self._cancel_echo(aec, frame) if aec is not None else frame)
            n += 1
            if clean:
                v = len(frame) == FRAME_SAMPLES and self.vad.prob(self._boost(frame)) >= 0.5
                voiced.append(bool(v))
                stats["voiced"] += int(v)
            if gap is not None and len(frame) == FRAME_SAMPLES:
                try:
                    ref = self.speaker.ref_at(getattr(frame, "adc", None), FRAME_SAMPLES, 16000)
                    if gap.push(self._boost(frame), ref) and not self._tool_busy:
                        log.info("interrotta a voce (nella pausa tra due frasi)")
                        return list(win)[-22:]
                except Exception as e:                                   # noqa: BLE001
                    log.warning("interruzione nelle pause non riuscita (%s): la spengo per questa risposta", str(e)[:100])
                    gap = None
            if not words or n % every or len(win) < 20:
                continue
            if clean and sum(voiced) < 3:
                continue
            try:
                pl = self._playing_lang()                                # (SAPERE-05: mentre dice una frase in inglese, l'eco e le parole si riconoscono in inglese)
                heard = await (self._bi_stt.transcribe(np.concatenate(list(win)), 16000, lang=pl) if pl
                               else self._bi_stt.transcribe(np.concatenate(list(win)), 16000))
                stats["windows"] += 1
                stats["heard"] = heard or stats["heard"]
                fails = 0
            except Exception as e:                                       # noqa: BLE001
                fails += 1
                log.warning("interruzione a voce: riconoscimento non riuscito (%s)", str(e)[:120])
                getattr(self._bi_stt, "close", lambda: None)()           # si riparte pulito alla prossima finestra; solo dopo 3 errori di fila lascia perdere (per questa risposta)
                if fails >= 3:
                    return None
                continue
            kind = decider.feed(heard, self._recent_said(), clean)
            if kind == "talk" and self._tool_busy:                       # sta scrivendo un documento: un po' di rumore o una voce lontana non lo annullano, «stop» si
                continue
            if kind:
                log.info("interrotta a voce (%s): sentito %r", kind, "(mentre leggeva testo di altri)" if self._quiet_now else heard[:60])
                return list(win)[-(32 if clean else 22):] if kind == "talk" else [np.zeros(FRAME_SAMPLES, dtype=np.int16)]
        return None

    def _save_aec_debug(self) -> None:
        """Salva (sovrascrivendo) microfono / riferimento / residuo dell'ultima risposta in ~/.aria/aec_ultima.npz: restano sul Mac e servono solo a capire come va il filtro."""
        import os
        frames, self._aec_dbg = self._aec_dbg, []
        if len(frames) < 40:
            return
        try:
            d = os.path.join(self.cfg["data_dir"])
            os.makedirs(d, exist_ok=True)
            np.savez_compressed(os.path.join(d, "aec_ultima.npz"), mic=np.concatenate([f[0] for f in frames]), ref=np.concatenate([f[1] for f in frames]),
                                res=np.concatenate([f[2] for f in frames]), adc=np.array([f[3] for f in frames]), words="" if self._quiet_now else " ".join(self._said_now)[:2000])
        except Exception as e:                                                  # noqa: BLE001
            log.info("aec: non riesco a salvare la diagnosi (%s)", str(e)[:80])

    def _recent_said(self) -> str:
        """Il testo di cui l'eco puo' essere nel microfono adesso: le frasi che le casse stanno suonando (non tutta la risposta, che include frasi ancora da dire)."""
        if hasattr(self.speaker, "recent_text"):
            return self.speaker.recent_text()                    # se non sta uscendo niente, qualunque parola e' dell'utente
        return " ".join(self._said_now)

    def _echo_canceller(self):
        """Il filtro che toglie dal microfono la voce di Aria (aec.py): solo se le casse sanno dire cosa stanno suonando; vive quanto Aria (la stanza non cambia)."""
        if not self.cfg["audio"].get("aec", True) or not hasattr(self.speaker, "ref_at") or int(self.cfg["audio"].get("input_rate", 16000)) != 16000:
            return None
        if getattr(self, "_aec", None) is None:
            from .aec import EchoCanceller
            self._aec = EchoCanceller(FRAME_SAMPLES, 16, 0.35)
        return self._aec

    def _cancel_echo(self, aec, frame):
        t = getattr(frame, "adc", None)
        if t is None or len(frame) != FRAME_SAMPLES:
            return frame
        try:
            ref = self.speaker.ref_at(t, FRAME_SAMPLES, 16000)
            if ref is None:
                return frame
            x = np.asarray(frame, dtype=np.float32) / 32768.0
            e = aec.process(x, ref)
            if self.cfg["audio"].get("aec_debug", False) and len(self._aec_dbg) < 1500:                    # ~48 s: microfono, riferimento e residuo dell'ultima risposta, per analizzarli (e tarare il filtro)
                self._aec_dbg.append((x.astype(np.float16), ref.astype(np.float16), e.astype(np.float16), float(getattr(frame, "adc", 0.0))))
            return (np.clip(e, -1.0, 1.0) * 32767.0).astype(np.int16)
        except Exception as ex:                                              # noqa: BLE001
            log.warning("cancellazione dell'eco non riuscita (%s): la spengo", str(ex)[:100])
            self._aec = None
            self.cfg["audio"]["aec"] = False
            return frame

    # ---------------------------------------------------------------- diagnosi del microfono
    def _record_utterance(self, audio, text: str) -> None:
        """Log con durata e livello (picco/rms in dBFS) e, se audio.save_utterances, il WAV in <data_dir>/utterances (ultimi 40)."""
        from .stt import audio_stats
        peak, rms = audio_stats(audio)
        log.info("TU (%.1fs, picco %.0f dB, rms %.0f dB): %s", len(audio) / 16000, peak, rms, text)
        if peak < -40:
            log.warning("microfono molto basso (picco %.0f dB): avvicinati o alza il volume di ingresso in Impostazioni di Sistema", peak)
        elif peak > -1:
            log.warning("microfono in saturazione (picco %.0f dB): abbassa il volume di ingresso", peak)
        if not self.cfg["audio"].get("save_utterances") or self._private():      # in modalita' privata niente registrazioni
            return
        import os
        import time as _t
        import wave
        d = os.path.join(self.cfg["data_dir"], "utterances")
        os.makedirs(d, exist_ok=True)
        slug = "".join(ch if ch.isalnum() else "_" for ch in text)[:40]
        with wave.open(os.path.join(d, f"{_t.strftime('%H%M%S')}_{slug}.wav"), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(audio.astype(np.int16).tobytes())
        for old in sorted(os.listdir(d))[:-40]:
            os.unlink(os.path.join(d, old))

    # ---------------------------------------------------------------- varie
    def _play_chime(self, freqs: list[float]) -> None:
        self._sound_at = time.monotonic()
        try:
            self.speaker.play(tone(freqs, sr=self.cfg["audio"]["output_rate"]), self.cfg["audio"]["output_rate"])
        except Exception:                                            # noqa: BLE001
            pass

    def _bubble(self, first: bool) -> None:
        """Solo testo: un suono leggero ogni volta che compare una frase, cosi' ti accorgi che ha scritto anche se guardi altrove (Impostazioni → «Suono
        quando scrive»). E' piu' basso di notte e dopo «parla sottovoce», come farebbe la voce."""
        if time.monotonic() - self._sound_at < solotesto.BUBBLE_GAP_S:
            return
        try:
            on = getattr(self.tools, "_on", None)
            if on is not None and not on("write_sound"):
                return
            vg = getattr(self.tools, "voice_gain", None)
            sr = int(self.cfg["audio"]["output_rate"])
            vol = (solotesto.BUBBLE_VOL if first else solotesto.BUBBLE_SOFT) * (float(vg()) if vg is not None else 1.0)
            self.speaker.play(bubble(sr, vol, solotesto.BUBBLE_PITCHES[self._bubbles % len(solotesto.BUBBLE_PITCHES)]), sr)
            self._bubbles += 1
            self._sound_at = time.monotonic()
        except Exception as e:                                       # noqa: BLE001
            log.debug("suono della scrittura: %s", e)

    async def announce(self, text: str) -> None:
        """Parla fuori da una conversazione (es. timer scaduto): aspetta che Aria sia a riposo. Un annuncio alla volta (timer, pomodoro e abitudini
        possono scattare nello stesso minuto)."""
        async with self._announce_lock:
            await self._announce_now(text)

    async def _wait_idle(self, max_wait: float = 60.0) -> None:
        for _ in range(int(max_wait * 2)):
            if not self.in_session and self.hub.state == State.IDLE:
                return
            await asyncio.sleep(0.5)

    async def _announce_now(self, text: str, full: bool = False, max_wait: float = 60.0) -> None:
        await self._wait_idle(max_wait)
        self._metro_halt()                                                  # (un timer che scatta ferma il metronomo: si sentirebbe male)
        if self.text_only:
            return await self._announce_text(text)
        ticker = None
        try:
            self._play_chime(CHIME_TIMER)
            pcm, sr = await self._tts(text, full=full)
            self.hub.set_state(State.SPEAKING)
            ticker = asyncio.create_task(self._speaking_level())            # (anche un avviso si legge mentre lo dice, e i pallini seguono la voce)
            if self._captions_synced():
                self.speaker.next_text = text
            else:
                self.hub.transcript("aria", text, final=False)
            self.speaker.play(pcm, sr)
            await self.speaker.wait_done()
        finally:
            if ticker:
                ticker.cancel()
            self.hub.set_state(State.IDLE)

    async def _announce_text(self, text: str) -> None:
        """Solo testo: un avviso (timer, pomodoro, impegno, buongiorno della sveglia) si legge, e suona tre volte, perche' non c'e' una voce che lo dica a
        chi guarda altrove. Resta almeno otto secondi e comunque il tempo di leggerlo; il tasto lo toglie, «hey Aria» gli fa cedere il posto."""
        self._stop_evt.clear()
        self._read.reset()
        loop = asyncio.get_running_loop()
        t0, rung = loop.time(), 0
        ch = SentenceChunker(first_min=1, min_len=1)
        parts = deque(p for p in (strip_emoji(x).strip() for x in list(ch.push(text + " ")) + list(ch.flush())) if p)
        try:
            self.hub.set_state(State.SPEAKING)
            while not self.in_session and not self._stop_evt.is_set():
                if rung < solotesto.ALERT_RINGS and loop.time() - t0 >= rung * solotesto.ALERT_GAP_S:
                    self._play_chime(CHIME_TIMER)
                    rung += 1
                while parts and self._read.wait_for(parts[0]) <= 0:
                    p = parts.popleft()
                    self._read.add(p)
                    self.hub.transcript("aria", p, final=False)
                if not parts and self._read.left() <= 0 and loop.time() - t0 >= solotesto.ALERT_MIN_S:
                    break
                await asyncio.sleep(0.1)
        finally:
            if self._stop_evt.is_set():
                self._read.reset()
            if not self.in_session:                                         # (chiamata a meta' avviso: lo stato adesso e' della conversazione)
                self.hub.set_state(State.IDLE)

    async def on_event(self, kind: str, text: str, payload: dict) -> None:
        """Quello che gli strumenti fanno succedere a un'ora precisa (pomodoro, abitudini, avvisi prima degli impegni, sveglia gentile): lo dice ad alta voce."""
        if kind == "sveglia_gentile":
            await self._gentle_alarm(payload or {})
        elif text:
            await self.announce(text)

    async def _gentle_alarm(self, payload: dict) -> None:
        """GIORNO-13: la musica parte piano e sale a poco a poco (senza Musica: un suono che cresce); poi buongiorno, ora, meteo e impegni di oggi,
        a volume pieno anche se e' notte. Il tasto, lo stop o «hey Aria» chiudono la salita e si passa subito al buongiorno; un altro stop ferma anche quello."""
        async with self._announce_lock:
            await self._wait_idle(60.0)
            stop = self._alarm_stop = asyncio.Event()
            music = False
            try:
                if payload.get("music", True) and hasattr(self.tools, "music_ramp"):
                    try:
                        music = await self.tools.music_ramp(stop=stop)
                    except Exception as e:                                      # noqa: BLE001
                        log.info("sveglia gentile: musica non partita (%s)", e)
                if not music:
                    await self._chime_ramp(stop)
            finally:
                self._alarm_stop = None
                for step in (("music_ramp_end",) if music else ()) + ("volume_for_briefing",):
                    fn = getattr(self.tools, step, None)                        # la musica si ferma e il volume torna quello di prima (almeno 25%)
                    if fn is not None:
                        try:
                            await fn()
                        except Exception as e:                                  # noqa: BLE001
                            log.info("sveglia gentile: %s non riuscito (%s)", step, e)
            text = ""
            try:
                text = await self.tools.wake_briefing()
            except Exception as e:                                              # noqa: BLE001
                log.info("sveglia gentile: buongiorno incompleto (%s)", e)
            try:
                if text:
                    await self._announce_now(text, full=True, max_wait=300.0)  # (se l'ha svegliata a voce, aspetta la fine della conversazione)
            finally:
                fn = getattr(self.tools, "volume_restore", None)
                if fn is not None:
                    try:
                        await fn()                                              # il volume torna esattamente com'era prima della sveglia
                    except Exception:                                           # noqa: BLE001
                        pass

    async def _chime_ramp(self, stop: asyncio.Event, rounds: int = 8, every: float = 6.0) -> None:
        """Senza musica: lo stesso suono del timer, all'inizio appena udibile e poi sempre piu' forte (circa 45 secondi)."""
        sr = self.cfg["audio"]["output_rate"]
        for i in range(rounds):
            if stop.is_set():
                return
            try:
                self.speaker.play(tone(CHIME_TIMER, dur=0.16, sr=sr, vol=0.04 + 0.26 * i / max(1, rounds - 1)), sr)
                await self.speaker.wait_done()
            except Exception:                                                   # noqa: BLE001
                return
            try:
                await asyncio.wait_for(stop.wait(), timeout=every)
                return
            except asyncio.TimeoutError:
                pass

    async def _calendar_watch(self, every: float = 1800.0, first: float = 30.0) -> None:
        """GIORNO-07: ogni mezz'ora guarda gli impegni di oggi e arma gli avvisi «tra dieci minuti hai…». Solo se il calendario ha gia' risposto
        una volta (permesso dato): cosi' macOS non chiede permessi a sorpresa. Dopo tre errori di fila smette fino al prossimo avvio."""
        tick = getattr(self.tools, "calendar_alerts_tick", None)
        if tick is None:
            return
        await asyncio.sleep(first)
        fails = 0
        while True:
            try:
                n = await tick()
                if n:
                    log.info("avvisi prima degli impegni: %d armati", n)
                fails = 0
            except asyncio.CancelledError:
                raise
            except Exception as e:                                              # noqa: BLE001
                fails += 1
                log.info("avvisi prima degli impegni: calendario non letto (%s)", str(e)[:120])
                if fails >= 3:
                    return
            await asyncio.sleep(every)

    # ---------------------------------------------------------------- memoria: imparare, chiedere, ricordare
    def _refresh_prompt(self, query: str) -> None:
        """Ad ogni frase il prompt riporta quello che Aria sa e che c'entra con quello che hai appena detto, e la regia decide cosa puo' fare la risposta
        (arbiter.py: domanda si' o no, reazione, parola del parlato, argomento da proporre, parere da tenere)."""
        import datetime as dt
        h = self.cfg.get("human", {})
        prefs = self._prefs()
        ctx = self.memory.context(query, self.cfg["memory"]["max_facts_in_prompt"], include_last=sum(1 for m in self.history if m["role"] == "user") <= 2,
                                  use_name="niente_nome" not in prefs) if self.memory else ""
        notes: list[str] = []
        plan = arbiter.Plan(can_ask="niente_domande" not in prefs)
        mood, long = style.detect_mood(query), style.long_kind(query)
        if h.get("hints", True):                                                   # le «note di regia»: umore del giorno + come rispondere a QUESTA frase
            gender = self.memory.get_profile("gender") if self.memory else None
            past = self.history[:-1]
            ch = self._character()
            nxt = self._turn_no + 1                                                # (il numero che avra' la risposta: reply_events lo conta all'inizio)
            can_ask = "niente_domande" not in prefs and (not h.get("question_gap", True) or self._arb.question_ok(nxt, ch))     # CONV-06
            if arbiter.asks_back(query):
                can_ask = False                                                    # «Bene, e tu?»: si risponde, senza rifargli la domanda
            if self._delicate:                                                     # CONV-14: niente mosse (ironia, traino, pareri), niente «umore del giorno»: una nota sola su come stargli vicino
                self._rhythm = self._rhythm_prev = None
                plan = self._arb.decide(turn_no=nxt, text=query, turn=None, long=long, mood=mood, delicate=True, prefs=prefs, ch=ch, recent=[], can_ask=can_ask)
                notes = [crisis.hint(self._crisis_seen), style.turn_hint(past, query, gender, turn=None, delicate=True), *plan.notes]
            else:
                topic_req = arbiter.topic_request(query) if h.get("topics", True) else None          # CONV-07: «non so di cosa parlare», «raccontami qualcosa»
                self._rhythm = None
                if h.get("rhythm", True) and not topic_req:
                    self._rhythm = rhythm.plan(past, query, mood, long, rng=self._rng, prev=self._rhythm_prev, can_ask=can_ask)
                    if self._rhythm is not None and self._rhythm.mode == "chiacchiera" and ("lunghe" in prefs or intent.detect(query) is not None):
                        self._rhythm = None                                        # (vuole risposte complete, o e' una richiesta: niente tetto da chiacchiera)
                self._rhythm_prev = self._rhythm.mode if self._rhythm else None
                opts = arbiter.options(query)
                recent = [m["content"] for m in past if m["role"] == "assistant" and m["content"].strip()][-3:]
                plan = self._arb.decide(turn_no=nxt, text=query, turn=self._rhythm, long=long, mood=mood, delicate=False, prefs=prefs, ch=ch, recent=recent,
                                        can_ask=can_ask, topic=self._pick_topic() if topic_req else None, topic_req=topic_req,
                                        kept=self._kept_opinion(opts) if opts else None)
                notes = [arbiter.session_tone(dt.datetime.now(), ch), style.turn_hint(past, query, gender, turn=self._rhythm), *plan.notes]
        self._arb.plan = plan
        self._note_mood(mood)
        self.sys_prompt = self._build_system(self.persona, self.cfg, "\n".join(x for x in (ctx, self._hint, self._callback_note(query), *self._pref_notes(), *notes) if x))
        self._hint = ""

    # ---------------------------------------------------------------- la regia (blocco 3): carattere, argomenti, pareri, voce
    def _character(self) -> dict[str, float]:
        """CONV-17: il carattere scelto nelle Impostazioni (0 = come sempre). «Niente battute» (MEMO-07) lo rende pacato, qualunque cosa ci sia scritto."""
        fn = getattr(self.tools, "character", None)
        try:
            ch = arbiter.character(fn() if fn else None)
        except Exception:                                                       # noqa: BLE001
            ch = arbiter.character(None)
        if "niente_battute" in self._prefs():
            ch["ironica"] = min(ch["ironica"], -0.5)
        return ch

    def _pick_topic(self) -> tuple[str, str]:
        """CONV-07: di cosa parlare, se non lo sa lui. Prima un impegno passato di cui non ha ancora chiesto («il colloquio di giovedi'»), poi una cosa che
        gli piace (dai fatti: «Adora la montagna»), poi una leggera qualunque. In modalita' privata solo l'ultima: di suo non tira fuori cose personali."""
        mem, open_items, likes, ids = self.memory, [], [], {}
        if mem is not None and not self._private():
            try:
                for fid, text, _days in (mem.pending_followups() if hasattr(mem, "pending_followups") else []):
                    open_items.append(text)
                    ids[text] = fid
                likes = mem.interests() if hasattr(mem, "interests") else []
            except Exception as e:                                              # noqa: BLE001
                log.debug("argomenti: %s", e)
        kind, topic = arbiter.pick_topic(open_items, likes, self._arb.proposed, self._rng)
        if kind == "open" and topic in ids:
            mem.mark_followed(ids[topic])                                       # come il «com'e' andata?» del saluto: non lo richiede un'altra volta
        log.info("(argomento proposto: %s)", kind)
        return kind, topic

    def _kept_opinion(self, opts: tuple[str, str]) -> str | None:
        """CONV-09: cosa aveva scelto l'altra volta tra le stesse due cose, se l'aveva detto chiaro."""
        fn = getattr(self.memory, "opinion", None) if self.memory is not None else None
        try:
            return fn(*opts) if fn else None
        except Exception:                                                       # noqa: BLE001
            return None

    def _lead(self, plan: arbiter.Plan) -> _Lead:
        return _Lead(self, plan)                                                # (anche senza reazione/parola: toglie quelle ripetute dal chatbot)

    def _after_reply(self, said: str, plan: arbiter.Plan, lead: str | None, opinion: bool = True) -> None:
        """A risposta finita: il registro delle domande (CONV-06: se ha chiesto qualcosa, per un paio di turni niente altre domande) e la scelta da
        ricordare se le aveva chiesto «meglio X o Y?» (CONV-09: solo le due cose e quale, mai in modalita' privata)."""
        body = said[len(lead):].strip() if lead and said.startswith(lead) else said
        if re.search(r"\?(?=[\s\"»)]|$)", body):
            self._arb.asked(self._turn_no)
        if not opinion or not plan.options or not body or self.memory is None or not hasattr(self.memory, "set_opinion") or self._private():
            return
        a, b = plan.options
        pick = arbiter.detect_pick(body, a, b)
        try:
            if pick and self.memory.set_opinion(a, b, pick):
                log.info("(parere ricordato: tra «%s» e «%s», «%s»)", a, b, pick)
        except Exception as e:                                                  # noqa: BLE001
            log.debug("parere non ricordato: %s", e)

    _DOWN = ("triste", "solo", "stanco", "insonnia", "malato", "ansioso")

    def _note_mood(self, mood: str | None) -> None:
        """CONV-13: come deve suonare la voce. Giu' resta per la conversazione (finche' non dice che e' contento); vivace vale per la frase."""
        if self._delicate or mood in self._DOWN:
            self._voice_mood = "giu"
        elif mood == "contento":
            self._voice_mood = "vivace"
        elif self._voice_mood == "vivace":
            self._voice_mood = None

    def _mood_fx(self) -> tuple[float, float]:
        """CONV-13: (velocita', volume) della voce per il momento: piu' lenta e morbida se e' giu', un filo piu' lenta a notte fonda (il volume di notte
        lo abbassa gia' voice_gain), un po' piu' svelta se si scherza."""
        if not self.cfg.get("human", {}).get("voice_mood", True):
            return 1.0, 1.0
        if self._voice_mood == "giu":
            return 0.95, 0.85
        hour = self._hour()
        if hour >= 23 or hour < 6:
            return 0.97, 1.0
        if self._voice_mood == "vivace":
            return 1.04, 1.0
        return 1.0, 1.0

    def _learn(self, text: str) -> tuple[str | None, str | None]:
        """Impara da cio' che l'utente ha detto (solo regole esplicite: vedi learn.py). Restituisce (risposta_di_Aria, frase_da_rifare):
        la risposta c'e' se l'utente si e' solo presentato/ha solo risposto alla domanda; la frase da rifare e' il meteo chiesto prima di sapere la citta'."""
        if not self.memory:
            return None, None
        if self._private():
            return self._learn_private(text)
        mem, pending, self.pending = self.memory, self.pending, None
        if pending and intent.sure(text) is not None:                           # una richiesta («metti della musica») non e' la risposta a «come ti chiami?»
            pending = None
        gender = learn.parse_gender(text)                                      # «sono stanca»: cosi' sa se dire «stanco» o «stanca»
        if gender and mem.get_profile("gender") != gender:
            mem.set_profile("gender", gender)
            log.info("MEMORIA: genere = %s", gender)
        short = len(text.split()) <= 7
        if pending and learn.is_decline(text):
            return i18n.pick("Va bene, nessun problema.", "Okay, no problem."), None
        old_name = mem.get_profile("name")
        denied = learn.parse_name_denial(text)
        if denied and old_name and denied.lower() == old_name.lower():
            mem.del_profile("name")
            self.pending = "name"
            return i18n.pick("Scusa, ho capito male. Come ti chiami?", "Sorry, I got that wrong. What's your name?"), None
        ack = rewrite = None
        name = learn.parse_name(text, expect=(pending == "name"))
        if name:
            mem.set_profile("name", name)
            log.info("MEMORIA: nome = %s", name)
            self._hint = i18n.pick(f"Si è appena presentato: si chiama {name}.", f"They just introduced themselves: their name is {name}.")
            if short or pending == "name":
                ack = i18n.pick(f"Piacere, {name}!" + (" Aggiornato." if old_name and old_name != name else " Se ho capito male il nome, correggimi pure."),
                                f"Nice to meet you, {name}!" + (" Updated." if old_name and old_name != name else " If I got the name wrong, just correct me."))
        old_city = mem.get_profile("city")
        denied = learn.parse_city_denial(text)
        if denied and old_city and denied.lower() == old_city.lower():
            mem.del_profile("city")
        city = None if name and pending != "city" else learn.parse_city(text, expect=(pending == "city"))
        if city:
            mem.set_profile("city", city)
            log.info("MEMORIA: città = %s", city)
            self._hint = (self._hint + " " if self._hint else "") + i18n.pick(f"Ha detto che abita a {city}.", f"They said they live in {city}.")
            if self._weather_day and pending == "city":
                rewrite, self._weather_day = i18n.pick(f"che tempo fa {self._weather_day}", f"what's the weather {self._weather_day}"), None
            elif short or pending == "city":
                ack = ack or i18n.pick(f"{city}, bene. Me la segno.", f"{city}, nice. I'll note it down.")
        if pending == "city" and not city:
            self._weather_day = None
        for f in (learn.extract(text) if crisis.level(text) is None else []):
            if mem.add_fact(f.text, f.importance, f.due, f.kind):
                log.info("MEMORIA: %s (importanza %d)", f.text, f.importance)
        return (None if rewrite else ack), rewrite

    async def _say(self, text: str, remember: bool = True, quiet: str | None = None) -> None:
        """Dice una frase gia' pronta (con stato, livelli e sottotitoli come una risposta normale). `remember=False`: non va in cronologia
        (le riparazioni come «Scusa, a Corriva?» non sono parte del discorso: il chatbot vede solo la frase giusta). `quiet="STRUMENTO"`: testo
        scritto da altri (la risposta di un'estensione confermata): si dice, ma nel registro va solo quanto e' lungo e in cronologia il segnaposto."""
        lang = getattr(text, "lang", "")
        text = strip_emoji(text)
        if lang:
            text = Line(text, lang)                                             # (SAPERE-05: la lingua della frase resta attaccata)
        name = self._user_name()
        if name and not quiet and re.search(rf"\b{re.escape(name)}\b", text):
            self._name_turn = self._turn_no
        if quiet:
            log.info("ARIA: (testo scritto da altri, %d caratteri)", len(text))
        else:
            log.info("ARIA: %s", text)
        if not self._captions_synced():
            self.hub.transcript("aria", text, final=False)
        q: asyncio.Queue = asyncio.Queue()
        await q.put((text, asyncio.create_task(self._tts(text))) if self._captions_synced() else asyncio.create_task(self._tts(text)))
        await q.put(None)
        await self._consume(q)
        if not getattr(self.mic, "cleaned", False) and not self.text_only:
            if not self.cfg["audio"]["barge_in"]:
                await asyncio.sleep(0.3)
            self.mic.flush()
        if remember:
            self.history.append({"role": "assistant", "content": untrusted_placeholder(quiet) if quiet else text})

    def _hour(self) -> int:
        """L'ora locale (un metodo a parte: i test la fissano, cosi' non dipendono da quando girano)."""
        import datetime as dt
        return dt.datetime.now().hour

    async def _maybe_ask(self) -> None:
        """Dopo la prima risposta, se non conosce il nome (o la citta') lo chiede, una volta sola per conversazione e senza insistere."""
        if not self.memory or self._asked_session or self.pending or self.pending_slot is not None or self.pending_confirm is not None \
                or self._private() or "niente_domande" in self._prefs() or self._delicate:
            return                                                              # ha appena fatto una domanda sua (o aspetta un si'), o e' un momento delicato: non ne aggiunge un'altra
        if self.cfg.get("human", {}).get("question_gap", True) and not self._arb.question_ok(self._turn_no, self._character()):
            return                                                              # CONV-06: ha fatto una domanda da poco (anche in questa risposta): aspetta
        recent = [m["content"] for m in self.history if m["role"] == "user"][-3:]
        hour = self._hour()
        if any(style.detect_mood(t) in ("triste", "solo", "ansioso", "arrabbiato", "malato", "insonnia", "stanco") for t in recent) or hour >= 23 or hour < 6:
            return                                                              # una domanda personale non si fa a chi e' giu', agitato o sveglio a notte fonda
        now = time.time()
        for what, phrases in (("name", ASK_NAME_EN if i18n.is_en() else ASK_NAME), ("city", ASK_CITY_EN if i18n.is_en() else ASK_CITY)):
            if self.memory.get_profile(what):
                continue
            n, last = self.memory.times_asked(what)
            if n >= ASK_MAX or now - last < ASK_EVERY_H * 3600:
                continue
            self._asked_session = True
            self.memory.mark_asked(what)
            self.pending = what
            self._arb.asked(self._turn_no)
            await self._say(random.choice(phrases))
            return

    async def _ask_city_for_weather(self, arg: str):
        """Il meteo serve ma non si sa dove abita: lo chiede e, appena risponde, rifa' la domanda del meteo."""
        self._weather_day = (("tomorrow" if "tomorrow" in arg.lower() else "today") if i18n.is_en() else ("domani" if "domani" in arg.lower() else "oggi"))
        self.pending = "city"
        if self.memory:
            self.memory.mark_asked("city")
        msg = i18n.pick("Per dirti che tempo fa mi serve la città: dove abiti?", "To tell you the weather I need the city: where do you live?")
        self.history.append({"role": "assistant", "content": msg})
        yield "sentence", msg

    async def _generate_text(self, system: str, user: str, max_tokens: int = 600, temperature: float | None = None) -> str:
        """Una richiesta al chatbot fuori dal carattere di Aria e piu' lunga di una frase parlata (testi, riassunti)."""
        kw = {"temperature": temperature} if temperature is not None else {}
        out = "".join([t async for t in self.router.llm_stream([{"role": "system", "content": system}, {"role": "user", "content": user}],
                                                                 max_tokens=max_tokens, **kw)])
        return strip_think(out).strip()

    def _brain_down_message(self) -> str:
        if any((b.get("llm") or {}).get("kind") == "mlx-lm" for b in self.router.brains):
            return i18n.pick("Scusa, non riesco a pensare adesso. Controlla nelle Impostazioni che il chatbot sia scaricato.", "Sorry, I can't think right now. Check in Settings that the chatbot has been downloaded.")
        return i18n.pick("Scusa, non riesco a pensare adesso. Controlla che Ollama sia acceso.", "Sorry, I can't think right now. Check that Ollama is running.")

    async def _revive(self, stage: str) -> bool:
        """Nessun chatbot risponde: se e' Ollama (locale) lo riapre e aspetta che sia pronto."""
        from . import ollama
        if stage != "llm" or not any(ollama.is_local((b.get("llm") or {}).get("base_url")) for b in self.router.brains):
            return False
        try:
            msg = i18n.pick("Un attimo, sto svegliando il mio cervello.", "One moment, I'm waking up my brain.")
            if self.text_only:
                self._bubble(first=True)
                self.hub.transcript("aria", msg, final=False)
            else:
                pcm, sr = await self.router.synthesize(msg)
                self.speaker.play(pcm, sr)
        except Exception:                                            # noqa: BLE001
            pass
        return await asyncio.to_thread(ollama.ensure_running, 30.0)

    async def _remember_session(self, history: list[dict]) -> None:
        """A fine conversazione: chiede al modello fatti durevoli sull'utente + un riassunto di una riga."""
        if not self.cfg.get("memory", {}).get("auto_extract", False):    # spento: il modello piccolo inventava nomi e luoghi ("Luca", "Roma")
            return
        convo = "\n".join(f"{('User' if i18n.is_en() else 'Utente') if m['role'] == 'user' else 'Aria'}: {m['content']}" for m in history[-12:])
        prompt = (i18n.pick("Leggi questa conversazione. Scrivi, una per riga, fino a 3 informazioni DUREVOLI sull'utente "
                            "(nome, famiglia, gusti, impegni, progetti) con il prefisso 'FATTO: '. Se non ce ne sono, nessuna riga FATTO. "
                            "Poi una riga 'RIASSUNTO: ' di massimo 15 parole su cosa vi siete detti.",
                            "Read this conversation. Write, one per line, up to 3 LASTING facts about the user "
                            "(name, family, tastes, commitments, projects) with the prefix 'FATTO: '. If there are none, no FATTO line. "
                            "Then one line 'RIASSUNTO: ' of at most 15 words about what you talked about.") + "\n\n" + convo)
        try:
            out = "".join([t async for t in self.router.llm_stream([{"role": "user", "content": prompt}])])
        except Exception as e:                                       # noqa: BLE001
            log.debug("riassunto non riuscito: %s", e)
            return
        for line in strip_think(out).splitlines():
            line = line.strip()
            if line.upper().startswith("FATTO:"):
                self.memory.add_fact(line[6:])
            elif line.upper().startswith("RIASSUNTO:"):
                self.memory.add_session(line[10:])
