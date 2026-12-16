"""Riconoscimento vocale (italiano o inglese, vedi i18n.py). Due modi: server compatibile OpenAI sul tuo Mac/mini PC, oppure Whisper nel processo."""
from __future__ import annotations

import asyncio
import base64
import io
import re
import logging
import os
import time
import wave

import httpx
import numpy as np

from . import i18n
from .lingua import AUTO, PAIR, Line, guess_lang, other_of, pick_pair

log = logging.getLogger("aria.stt")
_LANG_NAMES = {"italian": "it", "it": "it", "english": "en", "en": "en"}        # (il server dice la lingua col nome o col codice)
PROMPT = "Conversazione in italiano tra una persona e Aria, un'assistente da scrivania."
PROMPT_EN = "A conversation in English between a person and Aria, a desk assistant."


_VOCAB: list[str] = []                                                     # parole insegnate dall'utente (VOCE-08): suggerite al riconoscimento


def set_vocabulary(words) -> None:
    global _VOCAB
    _VOCAB = [w for w in dict.fromkeys(str(x).strip() for x in (words or [])) if w][:40]


def prompt(lang: str | None = None) -> str:
    """Il suggerimento che si da' a Whisper: nella lingua in uso (cosi' ascolta in quella lingua e non indovina) e con le parole che gli hai insegnato.
    `lang`: la lingua di questa frase (la pratica d'inglese), di solito quella di Aria."""
    en = (lang or i18n.language()) == "en"
    base = PROMPT_EN if en else PROMPT
    if _VOCAB:
        base += (" Words that may come up: " if en else " Parole che possono comparire: ") + ", ".join(_VOCAB) + "."
    return base


def prepare_audio(pcm: np.ndarray, target_db: float = -20.0, max_gain_db: float = 24.0) -> np.ndarray:
    """int16 -> float32 [-1,1]. Toglie il DC e ALZA il volume se il microfono e' basso: Whisper sbaglia molto con audio debole.
    Non abbassa mai e non manda in saturazione."""
    x = pcm.astype(np.float32) / 32768.0
    if len(x) == 0:
        return x
    x = x - float(x.mean())
    peak = float(np.max(np.abs(x))) + 1e-9
    rms = float(np.sqrt(np.mean(x * x))) + 1e-9
    gain = 10 ** ((target_db - 20 * np.log10(rms)) / 20)
    gain = max(1.0, min(gain, 10 ** (max_gain_db / 20), 0.95 / peak))
    return np.clip(x * gain, -1.0, 1.0)


def audio_stats(pcm: np.ndarray) -> tuple[float, float]:
    """(picco, rms) in dBFS: servono a capire se il microfono e' troppo basso o in saturazione."""
    x = pcm.astype(np.float32) / 32768.0
    if len(x) == 0:
        return -99.0, -99.0
    return (20 * np.log10(float(np.max(np.abs(x))) + 1e-9), 20 * np.log10(float(np.sqrt(np.mean(x * x))) + 1e-9))


# frasi che Whisper "inventa" sul silenzio o sul rumore (sottotitoli dei video su cui e' stato addestrato)
_HALLUCINATIONS = ("sottotitoli", "amara org", "sottotitoli creati", "iscriviti al canale", "grazie a tutti per la visione",
                   "alla prossima", "grazie per la visione", "ci vediamo al prossimo video", "subtitles by", "www ")
_HALLUCINATIONS_EN = ("thanks for watching", "thank you for watching", "please subscribe", "like and subscribe", "subtitles by", "amara org", "see you in the next video",
                      "see you next time", "transcribed by", "captions by", "www ", "subscribe to")


_FUNC = {"il", "lo", "la", "le", "i", "gli", "l", "un", "una", "uno", "del", "dello", "della", "dei", "degli", "delle", "dell", "di", "da", "in", "con", "su", "per", "tra", "fra", "a", "al", "allo", "alla", "ai",
         "agli", "alle", "all", "e", "o", "ma", "se", "che", "non", "mi", "ti", "ci", "si", "vi", "li", "ne", "poi", "come", "cosa", "quando", "dove", "perche", "perché", "gia", "già", "anche", "sul", "sulla",
         "nel", "nella", "nello", "dal", "dalla", "ho", "ha", "hai", "sono", "è", "e'", "ora", "allora", "quindi", "cioe", "cioè", "ecco", "tipo"}
_FUNC_EN = {"the", "a", "an", "of", "to", "in", "on", "at", "and", "or", "but", "if", "that", "it", "is", "i", "you", "we", "my", "your", "for", "with", "um", "uh", "like", "then", "just"}
_PREP_PAIR = {"di": {"del", "dello", "della", "dei", "degli", "delle", "dell"}, "a": {"al", "allo", "alla", "ai", "agli", "alle", "all"}, "in": {"nel", "nello", "nella", "nei", "negli", "nelle", "nell"},
              "da": {"dal", "dallo", "dalla", "dai", "dagli", "dalle", "dall"}, "su": {"sul", "sullo", "sulla", "sui", "sugli", "sulle", "sull"}}


def dedupe_repeats(text: str, lang: str | None = None) -> str:
    """Le esitazioni del parlato che il riconoscimento di Apple trascrive alla lettera: «del del», «se se va», «già già», «ti sto ti sto», «di degli». Whisper le toglie da solo; qui si fa lo stesso
    (solo parole di servizio e gruppi di 2-3 parole ripetuti: «molto molto» o «no no» restano, sono enfasi)."""
    toks = text.split()
    if len(toks) < 2:
        return text
    bare = lambda w: re.sub(r"[^\wàèéìòù']", "", w.lower())
    en = (lang or i18n.language()) == "en"
    func = _FUNC_EN if en else _FUNC
    out: list[str] = []
    i = 0
    cap = lambda w, was_cap: (w[:1].upper() + w[1:]) if was_cap and w[:1].islower() else w
    while i < len(toks):
        done = False
        for n in (3, 2):                                                      # gruppo di n parole subito ripetuto: si tiene la SECONDA volta (ha la punteggiatura finale)
            a, b = toks[i:i + n], toks[i + n:i + 2 * n]
            if len(a) == n and len(b) == n and [bare(x) for x in a] == [bare(x) for x in b] and all(bare(x) for x in a):
                b = list(b)
                b[0] = cap(b[0], a[0][:1].isupper())
                out.extend(b)
                i += 2 * n
                done = True
                break
        if done:
            continue
        w = toks[i]
        nxt = toks[i + 1] if i + 1 < len(toks) else ""
        if nxt and bare(w) == bare(nxt) and bare(w) in func:                  # «del del» -> «del» (con la maiuscola e la punteggiatura giuste)
            toks[i + 1] = cap(nxt, w[:1].isupper())
            i += 1
            continue
        if not en and nxt and bare(w) in _PREP_PAIR and bare(nxt) in _PREP_PAIR[bare(w)]:  # «di degli» -> «degli»
            toks[i + 1] = cap(nxt, w[:1].isupper())
            i += 1
            continue
        out.append(w)
        i += 1
    return " ".join(out)


def clean_transcript(text: str, lang: str | None = None) -> str:
    from .textutil import normalize
    t = normalize(text)
    if not t:
        return ""
    if any(h in t for h in (_HALLUCINATIONS_EN if (lang or i18n.language()) == "en" else _HALLUCINATIONS)) and len(t.split()) <= 8:
        return ""
    words = t.split()
    if len(words) >= 6 and len(set(words)) <= 2:                  # "sì sì sì sì sì sì" / "yes yes yes yes yes yes": ripetizione da allucinazione
        return ""
    return dedupe_repeats(text.strip(), lang)


def segment_confidence(segments: list[dict]) -> dict | None:
    """Fiducia di Whisper sulla frase: avg_logprob (0 = sicurissimo, -1 = incerto, -2 = quasi a caso), probabilita' di "non e' parlato", compressione (ripetizioni)."""
    segs = [x for x in segments if "avg_logprob" in x]
    if not segs:
        return None
    dur = sum(max(0.05, float(x.get("end", 0)) - float(x.get("start", 0))) for x in segs)
    avg = sum(float(x["avg_logprob"]) * max(0.05, float(x.get("end", 0)) - float(x.get("start", 0))) for x in segs) / dur
    return {"avg_logprob": avg, "no_speech": max(float(x.get("no_speech_prob", 0.0)) for x in segs), "compression": max(float(x.get("compression_ratio", 1.0)) for x in segs)}


def pcm_to_wav(pcm: np.ndarray, sr: int) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.astype(np.int16).tobytes())
    return buf.getvalue()


def word_confidence(field: str) -> dict | None:
    """La sicurezza di Apple parola per parola («parola=0.93|altra=0.41», vedi helpers/aria_apple_stt.swift) → {"words": [(parola, 0-1)], "mean", "min"}.
    CONV-08: serve a chiedere solo la parola che non ha capito («Scusa, a Corriva?») invece di «puoi ripetere?»."""
    words = []
    for item in (field or "").split("|"):
        w, eq, c = item.rpartition("=")
        if not eq or not w.strip():
            continue
        try:
            words.append((w.strip(), max(0.0, min(1.0, float(c)))))
        except ValueError:
            continue
    if not words:
        return None
    cs = [c for _w, c in words]
    return {"words": words, "mean": sum(cs) / len(cs), "min": min(cs)}


class OpenAISTT:
    """POST /v1/audio/transcriptions: va bene speaches/faster-whisper-server, mlx-audio, LocalAI, whisper.cpp (modalita' OpenAI)."""

    def __init__(self, cfg: dict):
        self.base = cfg["base_url"].rstrip("/")
        self.model = cfg.get("model", "whisper-1")
        self.lang = cfg.get("language", "it")
        self.http = httpx.AsyncClient(timeout=30.0)

    def can_hear(self, lang: str) -> bool:
        return lang in i18n.WHISPER_LANG or lang == AUTO         # (Whisper sul server: la lingua si sceglie a ogni richiesta, o la riconosce lui)

    async def _post(self, pcm: np.ndarray, sr: int, data: dict) -> dict:
        r = await self.http.post(self.base + "/audio/transcriptions", files={"file": ("audio.wav", pcm_to_wav(pcm, sr), "audio/wav")}, data=data)
        r.raise_for_status()
        return r.json()

    async def transcribe(self, pcm: np.ndarray, sr: int = 16000, lang: str | None = None) -> str:
        if lang == AUTO:
            return await self._auto(pcm, sr)
        j = await self._post(pcm, sr, {"model": self.model, "language": i18n.WHISPER_LANG.get(lang or "", self.lang), "temperature": "0",
                                       "response_format": "json", "prompt": prompt(lang)})
        return j.get("text", "").strip()

    async def _auto(self, pcm: np.ndarray, sr: int) -> Line:
        """SAPERE-06: senza lingua il server la riconosce da solo e la dice (verbose_json). Se non e' italiano o inglese (o non la dice), la frase si
        rifa' nella lingua che sembra dalle parole, o in quella di Aria."""
        base = {"model": self.model, "temperature": "0"}
        try:
            j = await self._post(pcm, sr, {**base, "response_format": "verbose_json"})
        except httpx.HTTPStatusError:
            j = await self._post(pcm, sr, {**base, "response_format": "json"})                      # (un server che non sa dire la lingua)
        text = (j.get("text") or "").strip()
        lg = _LANG_NAMES.get(str(j.get("language") or "").strip().lower())
        if lg not in PAIR:
            lg = guess_lang(text) or i18n.language()
            if text:
                j = await self._post(pcm, sr, {**base, "language": i18n.WHISPER_LANG[lg], "response_format": "json", "prompt": prompt(lg)})
                text = (j.get("text") or "").strip()
        return Line(text, lg)


class FasterWhisperSTT:
    """Whisper in-process con CTranslate2 (pip install faster-whisper). Sul Raspberry: model 'small' o 'base', int8."""

    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.model = None

    def _load(self):
        if self.model is None:
            from faster_whisper import WhisperModel  # type: ignore
            import os
            self.model = WhisperModel(self.cfg.get("model", "small"), device=self.cfg.get("device", "auto"),
                                      compute_type=self.cfg.get("compute_type", "int8"),
                                      cpu_threads=int(self.cfg.get("cpu_threads", min(8, os.cpu_count() or 4))))
            log.info("Whisper '%s' caricato", self.cfg.get("model", "small"))
        return self.model

    def _run(self, pcm: np.ndarray, lang: str | None = None) -> str:
        m = self._load()
        audio = prepare_audio(pcm)
        auto = lang == AUTO
        if auto:
            lang = self._detect(m, audio)
        segs, _ = m.transcribe(audio, language=i18n.WHISPER_LANG.get(lang or "", self.cfg.get("language", "it")), beam_size=int(self.cfg.get("beam_size", 5)), vad_filter=False,
                               condition_on_previous_text=False, initial_prompt=prompt(lang), temperature=[0.0, 0.2, 0.4])
        text = clean_transcript(" ".join(s.text.strip() for s in segs), lang)
        return Line(text, lang) if auto else text

    @staticmethod
    def _detect(m, audio) -> str:
        """SAPERE-06: la lingua della frase, scelta solo tra italiano e inglese (Whisper ne riconosce 99: un «OK» non diventa olandese).
        Il riconoscimento della lingua si fa subito; le frasi si scriverebbero solo leggendo i pezzi, che qui si buttano."""
        try:
            _segs, info = m.transcribe(audio, language=None, beam_size=1, vad_filter=False, condition_on_previous_text=False)
            lg = pick_pair(dict(getattr(info, "all_language_probs", None) or []))
            return lg or (info.language if getattr(info, "language", None) in PAIR else i18n.language())
        except Exception as e:                                    # noqa: BLE001
            log.warning("lingua della frase non riconosciuta (%s): ascolto nella lingua di Aria", str(e)[:120])
            return i18n.language()

    def can_hear(self, lang: str) -> bool:
        if str(self.cfg.get("model", "")).endswith(".en"):       # (i modelli «.en» sanno solo l'inglese)
            return False
        return lang in i18n.WHISPER_LANG or lang == AUTO          # (lo stesso modello, la lingua a ogni frase, o la riconosce lui)

    async def warmup(self) -> None:
        await asyncio.get_running_loop().run_in_executor(None, self._run, np.zeros(16000, dtype=np.int16))

    async def transcribe(self, pcm: np.ndarray, sr: int = 16000, lang: str | None = None) -> str:
        if sr != 16000:
            raise ValueError("faster-whisper needs 16 kHz audio")
        return await asyncio.get_running_loop().run_in_executor(None, self._run, pcm, lang)


class MLXWhisperSTT:
    """Whisper su GPU Apple (MLX): gira sul Mac con chip Apple. Con 'mlx-community/whisper-large-v3-turbo-q4' (0,46 GB)
    si ha un modello MOLTO piu' preciso di 'small' allo stesso peso. pip install mlx-whisper"""

    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.repo = cfg.get("model", "mlx-community/whisper-large-v3-turbo-q4")
        from .mlxpool import POOL
        self.pool = POOL                                          # MLX vuole sempre lo stesso thread (condiviso con il chatbot MLX)
        self.loaded = False
        self.last_conf: dict | None = None                        # quanto era sicuro Whisper dell'ultima frase (serve a dire «non ho capito» invece di rispondere a caso)

    def _load(self):
        if not self.loaded:
            from huggingface_hub import snapshot_download
            snapshot_download(self.repo)                          # scarica se manca
            self._run(np.zeros(16000, dtype=np.int16))            # e compila i kernel una volta
            self.loaded = True
            log.info("MLX Whisper '%s' pronto", self.repo)

    def _run(self, pcm: np.ndarray, lang: str | None = None) -> str:
        import mlx_whisper                                       # type: ignore
        audio = prepare_audio(pcm)
        auto = lang == AUTO
        if auto:
            lang = self._detect(audio)
        r = mlx_whisper.transcribe(audio, path_or_hf_repo=self.repo, language=i18n.WHISPER_LANG.get(lang or "", self.cfg.get("language", "it")),
                                   condition_on_previous_text=False, initial_prompt=prompt(lang) if self.cfg.get("prompt", True) else None,
                                   verbose=None, fp16=True, no_speech_threshold=0.6)
        self.last_conf = segment_confidence(r.get("segments") or [])
        text = clean_transcript(r.get("text", ""), lang)
        return Line(text, lang) if auto else text

    def _detect(self, audio: np.ndarray) -> str:
        """SAPERE-06: la lingua della frase, scelta solo tra italiano e inglese, con lo stesso modello gia' in memoria (Whisper ne riconosce 99:
        un «OK» non diventa olandese). Lo stesso calcolo che fa mlx_whisper.transcribe quando la lingua non gliela si dice."""
        try:
            import mlx.core as mx                                 # type: ignore
            from mlx_whisper.audio import N_FRAMES, N_SAMPLES, log_mel_spectrogram, pad_or_trim      # type: ignore
            from mlx_whisper.transcribe import ModelHolder        # type: ignore
            model = ModelHolder.get_model(self.repo, mx.float16)  # (fp16=True nella trascrizione: lo stesso modello, niente secondo caricamento)
            mel = log_mel_spectrogram(audio, n_mels=model.dims.n_mels, padding=N_SAMPLES)
            _tok, probs = model.detect_language(pad_or_trim(mel, N_FRAMES, axis=-2).astype(mx.float16))
            return pick_pair(probs) or i18n.language()
        except Exception as e:                                    # noqa: BLE001
            log.warning("lingua della frase non riconosciuta (%s): ascolto nella lingua di Aria", str(e)[:120])
            return i18n.language()

    def can_hear(self, lang: str) -> bool:
        if self.repo.rstrip("/").endswith((".en", "-en")):
            return False
        return lang in i18n.WHISPER_LANG or lang == AUTO

    async def warmup(self) -> None:
        await asyncio.get_running_loop().run_in_executor(self.pool, self._load)

    async def transcribe(self, pcm: np.ndarray, sr: int = 16000, lang: str | None = None) -> str:
        if sr != 16000:
            raise ValueError("MLX Whisper vuole audio a 16 kHz")
        self.loaded = True
        return await asyncio.get_running_loop().run_in_executor(self.pool, self._run, pcm, lang)


APPLE_HELPER = os.path.join(os.environ.get("ARIA_BIN") or os.path.expanduser("~/Library/Application Support/Aria/bin"), "aria-apple-stt")


def apple_helper_path(cfg: dict | None = None) -> str:
    return (cfg or {}).get("helper") or os.environ.get("ARIA_APPLE_STT") or APPLE_HELPER


def _audio_key(audio) -> tuple:
    """Per riconoscere la frase ascoltata dal vivo quando poi arriva da trascrivere (lunghezza, inizio e fine)."""
    a = np.asarray(audio)
    return (len(a), a[:256].tobytes(), a[-256:].tobytes())


class AppleLive:
    """VOCE-06, ascolto in diretta: lo stesso programma di supporto avviato con --stream, a parte da quello di sempre. L'audio gli arriva MENTRE
    parli e a fine frase il testo e' pronto in 0,03-0,07 s invece di 0,06-0,15 s col file intero (misurato su un Mac M2 Pro, frase di 7 s).
    Il testo provvisorio non esce mai dal programma. Ogni intoppo (programma di prima senza --stream, errore, tempo scaduto, testo vuoto, audio
    diverso da quello ascoltato dal vivo) fa riconoscere la frase col file intero, come prima."""

    END_TIMEOUT = 1.0                                           # attesa massima della risposta a fine frase (di solito 0,03-0,07 s)

    def __init__(self, helper: str, locale: str):
        self.helper, self.locale = helper, locale
        self.proc: asyncio.subprocess.Process | None = None
        self.ok = False                                         # il programma ha risposto «READY\tstream»
        self.old = False                                        # il programma installato e' quello di prima: non si riprova (si aggiorna con app/install.sh)
        self.open = False                                       # una frase dal vivo aperta («S» mandato, «E»/«X» non ancora)
        self.sent = 0                                           # frasi aperte con questo processo (ognuna avra' una riga di risposta: R, E o C)
        self.got = 0                                            # righe di risposta lette
        self.result: tuple | None = None                        # (chiave dell'audio, task col testo, quando) dell'ultima frase chiusa
        self.last_conf: dict | None = None
        self._starting: asyncio.Task | None = None
        self._reading = asyncio.Lock()
        self._bad_until = 0.0

    def ready(self) -> bool:
        return self.ok and self.proc is not None and self.proc.returncode is None

    def warm(self) -> None:
        """Avvia il programma in sottofondo (non aspetta): servira' dalla frase dopo."""
        if self.ready() or self.old or time.monotonic() < self._bad_until or (self._starting is not None and not self._starting.done()):
            return
        try:
            self._starting = asyncio.get_running_loop().create_task(self._start())
        except RuntimeError:                                    # (nessun ciclo asyncio in corso)
            pass

    async def _start(self) -> None:
        try:
            if not os.path.exists(self.helper):
                self.old = True
                return
            self.proc = await asyncio.create_subprocess_exec(self.helper, "--locale", self.locale, "--confidence", "--stream",
                                                             stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
            line = (await asyncio.wait_for(self.proc.stdout.readline(), 600)).decode("utf-8", "ignore").strip()
            self.ok, self.open, self.sent, self.got = line == "READY\tstream", False, 0, 0
            if not self.ok:
                self.old = line == "READY"                      # il programma di prima: resta al file intero
                self._kill()
                if not self.old:
                    self._bad_until = time.monotonic() + 300
                log.info("ascolto in diretta non disponibile (%s): riconoscimento col file intero", "programma di supporto da aggiornare" if self.old else "non pronto")
            else:
                log.info("ascolto in diretta pronto")
        except Exception as e:                                  # noqa: BLE001
            log.warning("ascolto in diretta: avvio non riuscito (%s)", type(e).__name__)
            self._kill()
            self._bad_until = time.monotonic() + 300

    def _kill(self) -> None:
        if self.proc is not None and self.proc.returncode is None:
            try:
                self.proc.kill()
            except ProcessLookupError:
                pass
        self.proc, self.ok, self.open = None, False, False

    def _write(self, data: bytes) -> bool:
        try:
            self.proc.stdin.write(data)
            return True
        except Exception:                                       # noqa: BLE001  (il programma e' caduto)
            self._kill()
            self._bad_until = time.monotonic() + 30
            return False

    def begin(self, frames=()) -> bool:
        """Apre una frase dal vivo con l'audio gia' preso (il pre-ascolto). False se il programma non e' pronto (intanto lo avvia)."""
        if not self.ready():
            self.warm()
            return False
        if self.open:
            self.cancel()
        self.result = None
        if not self._write(b"S\n"):
            return False
        self.sent += 1
        self.open = True
        for f in frames:
            self.feed(f)
        return True

    def feed(self, frame) -> None:
        if self.open:
            self._write(b"A\t" + base64.b64encode(np.ascontiguousarray(frame, dtype=np.int16).tobytes()) + b"\n")

    def cancel(self) -> None:
        """Butta la frase aperta (la sua risposta, «C», si salta alla lettura dopo)."""
        if self.open:
            self.open = False
            self._write(b"X\n")
        self.result = None

    def finish(self, audio) -> None:
        """Chiude la frase: il programma finisce l'ultimo pezzo mentre Aria va avanti; il testo lo prende `take` con l'audio della frase."""
        if not self.open:
            return
        self.feed(np.zeros(8000, np.int16))                     # mezzo secondo di silenzio in coda, come col file intero
        self.open = False
        if not self._write(b"E\n"):
            return
        self.result = (_audio_key(audio), asyncio.get_running_loop().create_task(self._reply(self.sent, self.proc)), time.monotonic())

    async def _reply(self, n: int, proc) -> str | None:
        line = ""
        try:
            async with self._reading:
                if proc is not self.proc:
                    return None
                await proc.stdin.drain()
                while self.got < n:
                    raw = await asyncio.wait_for(proc.stdout.readline(), self.END_TIMEOUT)
                    if not raw:
                        raise EOFError
                    self.got += 1
                    if self.got == n:                           # (le righe prima sono le risposte delle frasi buttate)
                        line = raw.decode("utf-8", "ignore").rstrip("\n")
        except Exception as e:                                  # noqa: BLE001
            log.warning("ascolto in diretta: nessuna risposta (%s): uso il file intero", type(e).__name__)
            if proc is self.proc:
                self._kill()
                self._bad_until = time.monotonic() + 30
            return None
        if not line.startswith("R\t"):
            return None
        text, _sep, conf = line[2:].partition("\t")
        self.last_conf = word_confidence(conf)
        return text if text.strip() else None

    def take(self, pcm, sr: int, lang: str | None):
        """Il task col testo dal vivo, se `pcm` e' proprio la frase ascoltata dal vivo (altrimenti None, e quel testo si butta)."""
        res, self.result = self.result, None
        if res is None:
            return None
        key, task, t0 = res
        if lang is not None or sr != 16000 or time.monotonic() - t0 > 30 or _audio_key(pcm) != key:
            return None
        return task

    def close(self) -> None:
        self.result = None
        self._kill()


class AppleSTT:
    """Il riconoscimento vocale INTEGRATO nel Mac (Apple SpeechTranscriber, macOS 26+): nessun modello da scaricare, non pesa sulla RAM di Aria
    e risponde in ~0,1 s. Parla con un programma di supporto (software/helpers/aria_apple_stt.swift, compilato dall'installer): una riga per frase."""

    def __init__(self, cfg: dict, lang: str | None = None):
        self.cfg = cfg
        self.helper = apple_helper_path(cfg)
        self.lang = lang                                        # (un riconoscimento «gemello» in un'altra lingua: vedi _other)
        self.locale = i18n.APPLE_LOCALE[lang] if lang else (cfg.get("locale") or i18n.APPLE_LOCALE[i18n.language()])
        self.others: dict[str, "AppleSTT"] = {}
        self.proc: asyncio.subprocess.Process | None = None
        self.lock = asyncio.Lock()
        self.last_conf: dict | None = None                      # Apple non da' una misura di sicurezza come Whisper
        self.pending = 0                                        # richieste scritte al programma di cui non si e' ancora letta la risposta (una richiesta annullata a meta')
        self._live: AppleLive | None = None                     # VOCE-06: l'ascolto in diretta (solo se acceso; vedi AppleLive)

    # -- VOCE-06: l'ascolto in diretta. Lo usa la conversazione mentre ascolta; il testo lo riprende transcribe() con la stessa frase.
    def live_ready(self) -> bool:
        return self._live is not None and self._live.ready()

    def live_warm(self) -> None:
        if self._live is None:
            self._live = AppleLive(self.helper, self.locale)
        self._live.warm()

    def live_begin(self, frames=()) -> bool:
        return self._live is not None and self._live.begin(frames)

    def live_feed(self, frame) -> None:
        if self._live is not None:
            self._live.feed(frame)

    def live_cancel(self) -> None:
        if self._live is not None:
            self._live.cancel()

    def live_finish(self, audio) -> None:
        if self._live is not None:
            self._live.finish(audio)

    async def _start(self) -> None:
        if self.proc and self.proc.returncode is None:
            return
        if not os.path.exists(self.helper):
            raise RuntimeError(i18n.pick(f"manca il programma di supporto per il riconoscimento di Apple ({self.helper}): rilancia app/install.sh",
                                         f"the helper program for Apple speech recognition is missing ({self.helper}): run app/install.sh again"))
        self.pending = 0
        self.proc = await asyncio.create_subprocess_exec(self.helper, "--locale", self.locale, "--confidence", stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
        line = await asyncio.wait_for(self.proc.stdout.readline(), 600)         # la prima volta puo' scaricare la lingua (dati di Apple)
        if line.decode("utf-8", "ignore").strip() != "READY":
            err = line.decode("utf-8", "ignore").strip()
            self.proc.kill()
            self.proc = None
            raise RuntimeError(i18n.pick(f"riconoscimento di Apple non pronto: {err or 'nessuna risposta'}", f"Apple speech recognition is not ready: {err or 'no answer'}"))
        log.info("Riconoscimento vocale di Apple pronto")

    async def warmup(self) -> None:
        async with self.lock:
            await self._start()

    def can_hear(self, lang: str) -> bool:
        if lang == AUTO:                                          # SAPERE-06: le due lingue insieme (vedi _auto)
            return all(x in i18n.APPLE_LOCALE for x in PAIR)
        return lang in i18n.APPLE_LOCALE

    def _mine(self) -> str:
        """La lingua di questo riconoscimento («it» per quello di sempre con Aria in italiano)."""
        return self.lang or next((k for k, v in i18n.APPLE_LOCALE.items() if v == self.locale), i18n.language())

    def _other(self, lang: str | None):
        """Per una frase in un'altra lingua (la pratica d'inglese): lo stesso programma di supporto avviato con l'altra lingua, a parte (quello di
        sempre resta pronto per l'italiano). None se la lingua e' quella di sempre."""
        if not lang or lang not in i18n.APPLE_LOCALE or i18n.APPLE_LOCALE[lang] == self.locale:
            return None
        if lang not in self.others:
            self.others[lang] = AppleSTT(self.cfg, lang)
        return self.others[lang]

    async def warm_lang(self, lang: str) -> None:
        other = self._other(other_of(self._mine()) if lang == AUTO else lang)
        if other is not None:
            await other.warmup()

    async def _auto(self, pcm: np.ndarray, sr: int) -> Line:
        """SAPERE-06: la frase si riconosce nelle due lingue insieme (il programma di sempre e il gemello nell'altra lingua, ~0,1 s ciascuno) e
        vince quella di cui Apple e' piu' sicura; una vuota perde contro una piena. Se una delle due non riesce, vale l'altra."""
        mine = self._mine()
        twin = self._other(other_of(mine))
        res = await asyncio.gather(self.transcribe(pcm, sr), twin.transcribe(pcm, sr), return_exceptions=True)
        cands = []
        for lg, eng, r in ((mine, self, res[0]), (twin.lang or other_of(mine), twin, res[1])):
            if isinstance(r, BaseException):
                continue
            conf = eng.last_conf
            score = float(conf["mean"]) if conf else 0.5
            cands.append((bool(str(r).strip()), score, guess_lang(r) == lg, lg == mine, lg, str(r), conf))
        if not cands:
            raise res[0] if isinstance(res[0], BaseException) else RuntimeError("riconoscimento di Apple non riuscito")
        best = max(cands, key=lambda c: c[:4])
        self.last_conf = best[6]
        return Line(best[5], best[4])

    async def transcribe(self, pcm: np.ndarray, sr: int = 16000, lang: str | None = None) -> str:
        live = self._live.take(pcm, sr, lang) if self._live is not None else None
        if live is not None:                                     # VOCE-06: la frase e' gia' stata riconosciuta mentre la dicevi
            text = await live
            if text:
                self.last_conf = self._live.last_conf
                return clean_transcript(text, self.lang)
        if lang == AUTO:
            return await self._auto(pcm, sr)
        other = self._other(lang)
        if other is not None:
            try:
                return await other.transcribe(pcm, sr)
            finally:
                self.last_conf = other.last_conf                 # (la sicurezza la guarda la conversazione su questo oggetto)
        if sr != 16000:
            raise ValueError("il riconoscimento di Apple qui vuole audio a 16 kHz")
        import os as _os
        import tempfile
        x = prepare_audio(pcm)                                   # lo stesso trattamento (volume) che si da' a Whisper
        x = np.concatenate([np.zeros(8000, np.float32), x, np.zeros(8000, np.float32)])
        fd, path = tempfile.mkstemp(suffix=".wav", prefix="aria_stt_")
        _os.close(fd)
        try:
            with open(path, "wb") as f:
                f.write(pcm_to_wav((np.clip(x, -1, 1) * 32767).astype(np.int16), 16000))
            async with self.lock:
                await self._start()
                try:
                    while self.pending > 0:                      # la risposta a una richiesta annullata arriva comunque: si butta, altrimenti questa frase riceve il testo di un'altra
                        await asyncio.wait_for(self.proc.stdout.readline(), 10)
                        self.pending -= 1
                    self.proc.stdin.write((path + "\n").encode())
                    self.pending += 1
                    await self.proc.stdin.drain()
                    line = (await asyncio.wait_for(self.proc.stdout.readline(), 30)).decode("utf-8", "ignore").rstrip("\n")
                    self.pending -= 1
                except Exception:                                # noqa: BLE001
                    if self.proc:
                        self.proc.kill()
                    self.proc, self.pending = None, 0
                    raise
        finally:
            try:
                _os.remove(path)
            except OSError:
                pass
        if not line.startswith("R\t"):
            raise RuntimeError(i18n.pick(f"riconoscimento di Apple: {line[:120] or 'nessuna risposta'}", f"Apple speech recognition: {line[:120] or 'no answer'}"))
        text, _sep, conf = line[2:].partition("\t")                            # (il programma di supporto di prima non scriveva la sicurezza: va bene lo stesso)
        self.last_conf = word_confidence(conf)
        return clean_transcript(text, self.lang)

    def close(self) -> None:
        if self.proc and self.proc.returncode is None:
            self.proc.kill()
        for other in self.others.values():
            other.close()
        if self._live is not None:
            self._live.close()


def make_stt(cfg: dict):
    kind = cfg.get("kind", "openai")
    if kind == "openai":
        return OpenAISTT(cfg)
    if kind == "faster-whisper":
        return FasterWhisperSTT(cfg)
    if kind == "mlx-whisper":
        return MLXWhisperSTT(cfg)
    if kind == "apple":
        return AppleSTT(cfg)
    raise ValueError(f"STT sconosciuto: {kind}")
