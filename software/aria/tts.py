"""Sintesi vocale (italiano o inglese, vedi i18n.py). Tre modi: Piper (CPU, leggerissimo), Kokoro (82M, piu' naturale), server compatibile OpenAI (es. Qwen3-TTS sul Mac)."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import shutil

import httpx
import numpy as np

from . import i18n

log = logging.getLogger("aria.tts")


def _i16(x: np.ndarray) -> np.ndarray:
    if x.dtype.kind == "f":
        x = np.clip(x, -1.0, 1.0) * 32767.0
    return x.astype(np.int16)


class PiperTTS:
    """Usa l'eseguibile `piper` (pip install piper-tts) leggendo PCM grezzo: API stabile anche se la libreria cambia."""

    def __init__(self, cfg: dict):
        self.model = os.path.expanduser(cfg["model_path"])
        self.bin = cfg.get("binary") or shutil.which("piper") or "piper"
        self.speed = float(cfg.get("speed", 1.0))
        meta = self.model + ".json"
        self.sr = json.load(open(meta))["audio"]["sample_rate"] if os.path.exists(meta) else 22050

    async def synthesize(self, text: str) -> tuple[np.ndarray, int]:
        proc = await asyncio.create_subprocess_exec(
            self.bin, "--model", self.model, "--output_raw", "--length_scale", str(1.0 / self.speed),
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
        out, _ = await proc.communicate(text.encode("utf-8"))
        if not out:
            raise RuntimeError("piper non ha prodotto audio")
        return np.frombuffer(out, dtype=np.int16), self.sr


class KokoroTTS:
    """pip install kokoro-onnx; servono kokoro-v1.0.onnx e voices-v1.0.bin. Voci italiane: if_sara (donna), im_nicola (uomo)."""

    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.k = None

    def _load(self):
        if self.k is None:
            from kokoro_onnx import Kokoro  # type: ignore
            d = os.path.expanduser(cfg_dir) if (cfg_dir := self.cfg.get("model_dir")) else "models"
            self.k = Kokoro(os.path.join(d, "kokoro-v1.0.onnx"), os.path.join(d, "voices-v1.0.bin"))
        return self.k

    _VOICE = {"it": "if_sara", "en": "af_sarah"}
    _CODE = {"it": "it", "en": "en-us"}

    def _run(self, text: str, lang: str | None = None):
        k = self._load()
        if lang and lang != i18n.language():                                 # una frase in un'altra lingua (la pratica d'inglese): la voce di quella lingua
            voice, code = self._VOICE[lang], self._CODE[lang]
        else:
            voice, code = self.cfg.get("voice", i18n.pick("if_sara", "af_sarah")), i18n.pick("it", "en-us")
        samples, sr = k.create(text, voice=voice, speed=float(self.cfg.get("speed", 1.0)), lang=code)
        return _i16(np.asarray(samples)), int(sr)

    def can_speak(self, lang: str) -> bool:
        return lang in self._VOICE

    async def synthesize(self, text: str, lang: str | None = None) -> tuple[np.ndarray, int]:
        return await asyncio.get_running_loop().run_in_executor(None, self._run, text, lang if lang in self._VOICE else None)


class OpenAITTS:
    """POST /v1/audio/speech con response_format=pcm (s16le mono). Es. Kokoro-FastAPI, openedai-speech, server MLX."""

    def __init__(self, cfg: dict):
        self.base = cfg["base_url"].rstrip("/")
        self.model = cfg.get("model", "tts-1")
        self.voice = cfg.get("voice", "alloy")
        self.sr = int(cfg.get("sample_rate", 24000))
        self.speed = float(cfg.get("speed", 1.0))
        self.http = httpx.AsyncClient(timeout=30.0)

    async def synthesize(self, text: str) -> tuple[np.ndarray, int]:
        r = await self.http.post(self.base + "/audio/speech", json={"model": self.model, "input": text, "voice": self.voice,
                                                                   "response_format": "pcm", "speed": self.speed})
        r.raise_for_status()
        return np.frombuffer(r.content, dtype=np.int16), self.sr


def _guard_eos(model, confirm_logit: float = 0.0, extra_frames: int = 8) -> bool:
    """Pocket TTS decide da solo quando ha finito la frase, ma a volte lo «sente» troppo presto (il segnale di fine sale piano, senza il picco netto
    che c'e' quando ha davvero finito) e l'ultima parola si taglia («scacchi» -> «sca», «insalata» -> «insalto»). Qui, se il segnale di fine non ha
    raggiunto un picco sicuro, si lasciano `extra_frames` pezzetti (80 ms l'uno) in piu' perche' la parola finisca. Se qualcosa non torna con la
    versione di pocket-tts installata, non si cambia niente (resta il comportamento originale). Restituisce True se il controllo e' attivo."""
    try:
        import torch
        state = {"logit": -99.0}
        orig_forward = model.flow_lm.out_eos.forward

        def hook(x):
            y = orig_forward(x)
            state["logit"] = float(y.reshape(-1)[0])
            return y
        model.flow_lm.out_eos.forward = hook
        min_frames = model._MIN_FRAMES_BEFORE_EOS

        @torch.no_grad()
        def generate(self, model_state, max_gen_len, frames_after_eos, latents_queue, stop):
            backbone_input = torch.full((1, 1, self.flow_lm.ldim), fill_value=float("NaN"), device=next(iter(self.flow_lm.parameters())).device, dtype=self.flow_lm.dtype)
            eos_step = spike_step = None
            for step in range(max_gen_len):
                if stop.is_set():
                    break
                next_latent, is_eos = self._run_flow_lm_and_increment_step(model_state=model_state, backbone_input_latents=backbone_input)
                if step >= min_frames:
                    if is_eos.item() and eos_step is None:
                        eos_step = step
                    if state["logit"] > confirm_logit and spike_step is None:
                        spike_step = step
                if spike_step is not None and step >= spike_step + frames_after_eos:
                    break                                                   # fine sicura: come prima
                if spike_step is None and eos_step is not None and step >= eos_step + frames_after_eos + extra_frames:
                    break                                                   # fine incerta: gli si e' dato il tempo di finire la parola
                latents_queue.put(next_latent)
                backbone_input = next_latent
            latents_queue.put(None)

        import types
        model._autoregressive_generation = types.MethodType(generate, model)
        return True
    except Exception as e:                                                   # noqa: BLE001
        log.warning("controllo della fine frase di Pocket TTS non attivato (%s): resta quello di fabbrica", e)
        return False


class PocketTTS:
    """Kyutai Pocket TTS: 100M parametri, solo CPU, ~7x tempo reale su Mac, italiano incluso (MIT + CC-BY-4.0).
    pip install pocket-tts. Voci predefinite: lola, vera, eve, jane, mary, cosette, anna, estelle, fantine (donne); giovanni, paul, ... (uomini)."""

    VOICES_F = ["lola", "vera", "eve", "jane", "mary", "cosette", "anna", "estelle", "fantine", "azelma", "eponine", "alba"]

    def __init__(self, cfg: dict, pool=None):
        self.cfg = cfg
        self.language = cfg.get("language") or i18n.POCKET_LANG[i18n.language()]          # "italian_24l" = piu' qualita', 3x piu' pesante; "english" per l'inglese
        self.others: dict[str, "PocketTTS"] = {}                                           # le voci in un'altra lingua (la pratica d'inglese), caricate solo se servono
        self.ready = False                                                                 # il modello e' caricato (per una voce in un'altra lingua: si puo' usare)
        self._loader = None                                                                # (il caricamento in corso di una voce in un'altra lingua)
        self.voice = cfg.get("voice") or i18n.pick(i18n.IT_DEFAULT_VOICE, i18n.EN_DEFAULT_VOICE)
        self.frames_after_eos = cfg.get("frames_after_eos", 14)  # quanti pezzetti (80 ms) generare dopo il «ho finito» del modello (di fabbrica 1-5): con pochi l'ultima parola si taglia.
        #                                                          Misurato su 24 frasi difficili x voce: con la voce «anna» da 3/24 frasi complete a ~16/24, le altre voci restano a 20-21/24
        self.eos_threshold = cfg.get("eos_threshold")            # piu' alto = il modello finisce piu' tardi
        self.temperature = cfg.get("temperature")                # None = quella consigliata dal modello (0,3); piu' bassa = voce piu' stabile
        self.eos_guard = cfg.get("eos_guard", True)              # lascia finire l'ultima parola quando il modello «chiude» troppo presto
        self.model = None
        self.state = None
        if pool is None:
            from concurrent.futures import ThreadPoolExecutor
            pool = ThreadPoolExecutor(max_workers=1)
        self.pool = pool                                          # torch non e' thread-safe: una sintesi alla volta (anche la voce in un'altra lingua usa lo stesso)

    def _load(self):
        if self.model is None:
            from pocket_tts import TTSModel  # type: ignore
            kw = {"eos_threshold": float(self.eos_threshold)} if self.eos_threshold is not None else {}
            if self.temperature is not None:
                kw["temp"] = float(self.temperature)
            model = TTSModel.load_model(language=self.language, **kw)
            self.state = model.get_state_for_audio_prompt(self.voice)
            guard = _guard_eos(model) if self.eos_guard else False
            self.model = model                                                    # (solo a modello completo: chi controlla `ready` non vede mai un modello a meta')
            log.info("Pocket TTS pronto (%s, voce %s, %d Hz%s)", self.language, self.voice, self.model.sample_rate, ", fine frase protetta" if guard else "")
        self.ready = True
        return self.model

    def set_voice(self, name: str) -> None:
        self.voice = name
        if self.model is not None:
            self.state = self.model.get_state_for_audio_prompt(name)
        for lang, other in self.others.items():                              # (la voce in un'altra lingua segue la scelta)
            other.set_voice(i18n.EN_DEFAULT_VOICE if lang == "en" and name == i18n.IT_DEFAULT_VOICE else name)

    def _run(self, text: str):
        m = self._load()
        kw = {"frames_after_eos": int(self.frames_after_eos)} if self.frames_after_eos is not None else {}
        audio = m.generate_audio(self.state, text, **kw)
        return _i16(audio.detach().cpu().numpy().astype(np.float32).squeeze()), int(m.sample_rate)

    async def warmup(self) -> None:
        await asyncio.get_running_loop().run_in_executor(self.pool, self._run, i18n.pick("Ciao.", "Hello."))

    def can_speak(self, lang: str) -> bool:
        return lang in i18n.POCKET_LANG

    def _other(self, lang: str | None):
        """Il modello di un'altra lingua (Pocket TTS ne ha uno per lingua) con la stessa voce, se esiste anche li' (i nomi sono gli stessi in ogni lingua;
        «lola», quella di fabbrica dell'italiano, in inglese diventa quella di fabbrica dell'inglese, come quando si cambia lingua nelle Impostazioni).
        None se la lingua e' quella di sempre."""
        if not lang or lang == i18n.language() or lang not in i18n.POCKET_LANG:
            return None
        if lang not in self.others:
            voice = self.voice
            if lang == "en" and voice in (None, i18n.IT_DEFAULT_VOICE):
                voice = i18n.EN_DEFAULT_VOICE
            elif lang == "it" and voice in (None, i18n.EN_DEFAULT_VOICE):
                voice = i18n.IT_DEFAULT_VOICE
            cfg = {k: v for k, v in self.cfg.items() if k not in ("language", "voice")}
            self.others[lang] = PocketTTS({**cfg, "language": i18n.POCKET_LANG[lang], "voice": voice}, pool=self.pool)
        return self.others[lang]

    def _start_loading(self, other: "PocketTTS"):
        """Carica (e la prima volta scarica) il modello dell'altra lingua in un filo A PARTE, non in quello della voce: le frasi italiane intanto
        escono come sempre. Se non riesce, l'altra lingua resta detta con la voce di sempre (per questa sessione dell'app)."""
        if other._loader is None:
            async def load():
                try:
                    await asyncio.to_thread(other._load)
                except Exception as e:                                       # noqa: BLE001
                    log.warning("voce in %s non disponibile (%s): la dice la voce di sempre", other.language, str(e)[:120])
            other._loader = asyncio.ensure_future(load())
        return other._loader

    async def warm_lang(self, lang: str) -> None:
        other = self._other(lang)
        if other is not None and not other.ready:
            await self._start_loading(other)

    async def synthesize(self, text: str, lang: str | None = None) -> tuple[np.ndarray, int]:
        other = self._other(lang)
        if other is not None:
            if other.ready:
                return await other.synthesize(text)
            self._start_loading(other)                                       # non ancora pronta: questa frase la dice la voce di sempre
        return await asyncio.get_running_loop().run_in_executor(self.pool, self._run, text)


class MacSayTTS:
    """Il comando `say` di macOS: zero installazione, voci italiane di sistema (Alice, ...). Piu' robotica di Pocket TTS."""

    def __init__(self, cfg: dict):
        self.voice = cfg.get("voice") or i18n.SAY_VOICE[i18n.language()]
        self.rate = int(cfg.get("rate", 175))

    def set_voice(self, name: str) -> None:
        self.voice = name

    def can_speak(self, lang: str) -> bool:
        return lang in i18n.SAY_VOICE

    async def synthesize(self, text: str, lang: str | None = None) -> tuple[np.ndarray, int]:
        import tempfile
        import wave
        voice = i18n.SAY_VOICE[lang] if lang and lang != i18n.language() and lang in i18n.SAY_VOICE else self.voice      # (una frase in un'altra lingua: la voce di sistema di quella lingua)
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            path = f.name
        try:
            proc = await asyncio.create_subprocess_exec("say", "-v", voice, "-r", str(self.rate), "-o", path,
                                                        "--file-format=WAVE", "--data-format=LEI16@22050", text,
                                                        stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
            await proc.wait()
            with wave.open(path, "rb") as w:
                return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16), w.getframerate()
        finally:
            os.unlink(path)


LARGE_PEAK_GB = 6.9                       # picco di memoria misurato di Qwen3-TTS 1.7B (8 bit)
LARGE_HEADROOM_GB = 2.0                   # margine per il sistema e le altre app


def large_voice_fits(total_gb: float | None, pesante_gb: float | None = None) -> bool:
    """VOCE-02: il Mac regge la versione Pesante (10 GB) PIU' la voce grande (picco 6,9 GB) e ~2 GB di margine? Un Mac da 16 GB no. Memoria sconosciuta = no."""
    if total_gb is None:
        return False
    if pesante_gb is None:
        from . import profiles as P
        pesante_gb = float(P.PROFILES["pesante"]["ram_gb"])
    return pesante_gb + LARGE_PEAK_GB + LARGE_HEADROOM_GB <= float(total_gb)


def _ram_total_gb() -> float | None:
    from . import models
    return models.ram_total_gb()


class QwenTTS:
    """La «voce naturale»: Qwen3-TTS (0,6 mld di parametri, 4 bit) in un processo a parte (qwentts_server.py). Parla con la voce di una registrazione di riferimento (aria/voices/<nome>.wav):
    sempre la stessa voce, in italiano, senza i tagli e le parole mangiate di Pocket TTS. Misurato su 18 frasi: 13 perfette, 2,6 % di parole sbagliate (Pocket 10 perfette, 5,2 %),
    ~3x il tempo reale, 1,8 GB di RAM (picco 2,8). Si accende dalle Impostazioni (potere «voice_natural»); il modello (~1,7 GB: si scarica tutto il repo) si scarica da solo la prima volta.
    VOCE-02: con il potere «voice_natural_large», la versione Pesante e abbastanza memoria usa il modello da 1,7 mld (REPO_LARGE) al posto di questo."""

    REPO = "mlx-community/Qwen3-TTS-12Hz-0.6B-Base-4bit"
    REPO_LARGE = "mlx-community/Qwen3-TTS-12Hz-1.7B-Base-8bit"          # 3,1 GB (stessa struttura e stessa API di REPO), picco di memoria misurato 6,9 GB
    NATURAL_ONLY = ("aria", "chiara", "elena", "marco")                  # si chiamano solo a voce («usa la voce di Marco»)
    FOLLOW = ("lola", "vera", "eve", "jane", "mary", "cosette", "anna", "estelle", "fantine", "giovanni", "paul", "george", "michael", "javert")
    #                                                                    i nomi del selettore dell'app: sceglierne uno cambia la voce di Pocket E quella naturale (che ha una registrazione di riferimento per ciascuno)
    VOICES = NATURAL_ONLY + FOLLOW
    FILES = ("model.safetensors", "speech_tokenizer/model.safetensors", "config.json")

    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.repo = cfg.get("repo", self.REPO)
        self._repo_small = self.repo                                       # (il modello di sempre; self.repo diventa REPO_LARGE solo se la catena VOCE-02 lo permette)
        self._proc_repo: str | None = None                                 # il modello con cui e' partito il processo in corso
        self._large_cache: tuple[float, bool] = (-99.0, False)
        self._large_pending = False                                        # il grande si sta scaricando: nel frattempo il piccolo, se c'e', altrimenti Pocket
        self._dl_large = None
        self._dl_large_retry_at = 0.0
        self._dl_large_cache: tuple[float, bool] = (-99.0, False)
        self.voice = cfg.get("voice_natural") or (cfg.get("voice") if cfg.get("voice") in self.FOLLOW else "aria")             # (senza una scelta a voce: quella del selettore)
        self.temperature = float(cfg.get("temperature", 0.8))
        self.proc: asyncio.subprocess.Process | None = None
        self.lock = asyncio.Lock()
        self._rid = 0
        self._starting: asyncio.Task | None = None
        self._dl = None
        self._dl_error = ""
        self._ready = False                                                # il processo ha detto READY (il modello e' in memoria e i kernel compilati)
        self._bad_until = 0.0                                              # dopo un errore: pausa, si usa la voce di prima
        self._on_cache: tuple[float, bool] = (0.0, False)
        self._dl_cache: tuple[float, bool] = (-99.0, False)
        self._dl_retry_at = 0.0

    # ---- disponibilita'
    def enabled(self) -> bool:
        import time
        if i18n.is_en():
            return False                                                   # la voce naturale ha le registrazioni di riferimento in italiano: in inglese parla Pocket TTS (voce inglese)
        ts, val = self._on_cache
        if time.monotonic() - ts < 2.0:
            return val
        try:
            from . import profiles as P
            val = bool(P.get_powers(self.cfg.get("_config_path")).get("voice_natural", False))
        except Exception:                                                  # noqa: BLE001
            val = False
        self._on_cache = (time.monotonic(), val)
        return val

    def downloaded(self) -> bool:
        import time
        ts, val = self._dl_cache
        if val and time.monotonic() - ts < 30.0 or (not val and time.monotonic() - ts < 3.0):
            return val
        try:
            from huggingface_hub import try_to_load_from_cache
            val = all(isinstance(try_to_load_from_cache(self.repo, f), str) for f in self.FILES)
        except Exception:                                                  # noqa: BLE001
            val = False
        self._dl_cache = (time.monotonic(), val)
        return val

    def _download_bg(self, repo: str | None = None) -> None:
        """Scarica il modello senza bloccare Aria (la voce di prima parla nel frattempo). Senza argomento: quello in uso (self.repo; si scarica TUTTO il repo, nessun filtro: ~1,7 GB)."""
        import threading
        import time
        large = repo is not None and repo != self._repo_small                # (il modello grande ha il suo stato: quello del piccolo non si tocca)
        thread, retry_at = (self._dl_large, self._dl_large_retry_at) if large else (self._dl, self._dl_retry_at)
        if (thread is not None and thread.is_alive()) or time.monotonic() < retry_at:
            return
        repo = repo or self.repo

        def run():
            try:
                from huggingface_hub import snapshot_download
                log.info("voce naturale: scarico il modello (%s)…", repo)
                snapshot_download(repo)
                log.info("voce naturale: modello scaricato")
                self._dl_error = ""
            except Exception as e:                                         # noqa: BLE001
                self._dl_error = str(e)[:120]
                if large:
                    self._dl_large_retry_at = time.monotonic() + 300.0
                else:
                    self._dl_retry_at = time.monotonic() + 300.0            # (rete assente o lenta: riprova fra cinque minuti, non a ogni frase)
                log.warning("voce naturale: download non riuscito (%s)", self._dl_error)
        t = threading.Thread(target=run, daemon=True)
        if large:
            self._dl_large = t
        else:
            self._dl = t
        t.start()

    # ---- VOCE-02: il modello grande (Qwen3-TTS 1.7B), catena 1.7B -> 0.6B -> Pocket
    def _large_wanted(self) -> bool:
        """Potere acceso + versione Pesante + memoria sufficiente (riletti dalle Impostazioni ogni 2 s). Spento (di fabbrica) = no."""
        import time
        ts, val = self._large_cache
        if time.monotonic() - ts < 2.0:
            return val
        try:
            from . import profiles as P
            cp = self.cfg.get("_config_path")
            val = bool(P.get_powers(cp).get("voice_natural_large", False)) and P.active_profile(cp) == "pesante" and large_voice_fits(_ram_total_gb())
        except Exception:                                                  # noqa: BLE001
            val = False
        self._large_cache = (time.monotonic(), val)
        return val

    def _large_downloaded(self) -> bool:
        import time
        ts, val = self._dl_large_cache
        if val and time.monotonic() - ts < 30.0 or (not val and time.monotonic() - ts < 3.0):
            return val
        try:
            from huggingface_hub import try_to_load_from_cache
            val = all(isinstance(try_to_load_from_cache(self.REPO_LARGE, f), str) for f in self.FILES)
        except Exception:                                                  # noqa: BLE001
            val = False
        self._dl_large_cache = (time.monotonic(), val)
        return val

    def _pick_repo(self) -> None:
        """Sceglie il modello da usare ADESSO. Il grande solo se voluto (potere + Pesante + memoria) E scaricato; mentre si scarica (il download parte solo da qui, cioe' solo
        con il potere acceso) vale il piccolo se c'e', altrimenti Pocket. Cambiare modello a caldo riavvia il processo con quello nuovo."""
        want = self._repo_small
        self._large_pending = False
        if self._large_wanted():
            if self._large_downloaded():
                want = self.REPO_LARGE
            else:
                self._large_pending = True
                self._download_bg(self.REPO_LARGE)
        if want != self.repo:
            log.info("voce naturale: passo al modello %s", want)
            self.repo = want
            self._dl_cache = (-99.0, False)
        if self._ready and self.proc is not None and self._proc_repo not in (None, self.repo):
            self.close()                                                   # il processo ha il modello sbagliato: riparte con quello nuovo (alla prossima frase)

    def usable(self) -> bool:
        """Si puo' parlare con la voce naturale ADESSO? (acceso nelle Impostazioni, modello scaricato, processo pronto). Altrimenti avvia quello che manca e risponde no."""
        import time
        if not self.enabled():
            if self.proc is not None:
                self.close()                                               # spenta: libera la memoria
            return False
        self._pick_repo()
        if time.monotonic() < self._bad_until:
            return False
        if not self.downloaded():
            if not self._large_pending:                                    # (si sta scaricando il grande: non si scarica anche il piccolo, 1,7 GB in piu')
                self._download_bg()
            return False
        if self._ready and self.proc is not None and self.proc.returncode is None:
            return True
        if self._starting is None or self._starting.done():
            try:
                self._starting = asyncio.get_running_loop().create_task(self._start_quiet())
            except RuntimeError:
                return False
        return False

    # ---- processo
    def _voice_files(self) -> tuple[str, str]:
        d = os.path.join(os.path.dirname(os.path.abspath(__file__)), "voices")
        name = self.voice if self.voice in self.VOICES else "aria"
        return os.path.join(d, name + ".wav"), os.path.join(d, name + ".txt")

    async def _start_quiet(self) -> None:
        try:
            await self._start()
        except Exception as e:                                             # noqa: BLE001
            import time
            log.warning("voce naturale non partita (%s): resta la voce di prima per un po'", str(e)[:150])
            self._bad_until = time.monotonic() + 120

    async def _start(self) -> None:
        import json
        import sys
        async with self.lock:
            if self.proc and self.proc.returncode is None:
                return
            wav, txt = self._voice_files()
            repo = self.repo
            conf = {"repo": repo, "ref_audio": wav, "ref_text": open(txt, encoding="utf-8").read().strip(), "temperature": self.temperature}
            self._ready = False
            cmd = list(self.cfg.get("server_cmd") or [sys.executable, "-m", "aria.qwentts_server"])                       # ("server_cmd": solo per i test)
            self.proc = await asyncio.create_subprocess_exec(*cmd, json.dumps(conf), stdin=asyncio.subprocess.PIPE,
                                                             stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL, cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
            line = b""
            try:
                for _ in range(50):                                         # (qualche libreria stampa prima: si cerca la riga READY)
                    line = await asyncio.wait_for(self.proc.stdout.readline(), 240)
                    if not line or line.decode("utf-8", "ignore").strip() == "READY":
                        break
            except asyncio.TimeoutError:
                line = b""
            if line.decode("utf-8", "ignore").strip() != "READY":
                self.proc.kill()
                self.proc = None
                raise RuntimeError("il processo della voce non e' diventato pronto")
            if repo != self.repo:                                           # nel frattempo e' cambiato il modello voluto: questo processo non serve, ripartira' con quello giusto
                if self.proc is not None:
                    self.proc.kill()
                    self.proc = None
                return
            self._proc_repo = repo
            self._ready = True
            log.info("voce naturale pronta (%s)", self.voice)

    def close(self) -> None:
        self._ready = False
        self._proc_repo = None
        if self.proc is not None:
            try:
                self.proc.kill()
            except ProcessLookupError:
                pass
            self.proc = None

    def set_voice(self, name: str) -> None:
        if name in self.VOICES:
            self.voice = name                                              # (la registrazione di riferimento viaggia con ogni frase: nessun riavvio)

    async def warmup(self) -> None:
        if self.enabled():
            self._pick_repo()
        if self.enabled() and self.downloaded():
            await self._start()

    async def synthesize(self, text: str, lang: str | None = None) -> tuple[np.ndarray, int]:
        import json
        import time
        import wave
        lang = lang or i18n.language()
        if not self.usable():
            raise RuntimeError("voce naturale non pronta")
        async with self.lock:
            if not self._ready or self.proc is None or self.proc.returncode is not None:
                raise RuntimeError("voce naturale non attiva")
            self._rid += 1
            rid = self._rid
            wav, txt = self._voice_files()
            try:
                self.proc.stdin.write((json.dumps({"id": rid, "text": text, "seed": int(time.time() * 1000) % 100000, "ref_audio": wav,
                                                   "ref_text": open(txt, encoding="utf-8").read().strip(), "lang": lang}) + "\n").encode())
                await self.proc.stdin.drain()
                while True:
                    line = await asyncio.wait_for(self.proc.stdout.readline(), 20 + 0.25 * len(text))
                    if not line:
                        raise RuntimeError("il processo della voce si e' chiuso")
                    ans = json.loads(line)
                    if ans.get("id") == rid:
                        break                                              # (una risposta rimasta a una richiesta annullata si salta)
                    if ans.get("path"):
                        try:
                            os.unlink(ans["path"])
                        except OSError:
                            pass
            except Exception:                                              # noqa: BLE001
                self.close()
                self._bad_until = time.monotonic() + 30
                raise
        if "error" in ans:
            raise RuntimeError(ans["error"])
        path = ans["path"]
        try:
            with wave.open(path, "rb") as w:
                pcm = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
                sr = w.getframerate()
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass
        return pcm, sr


class ZonosTTS:
    """VOCE-01: la voce di serie «nuova», ZONOS3-Mini (Zyphra, pesi Apache-2.0; codice adattato dall'implementazione MIT di Zyphra, kernel Gated DeltaNet MIT di Apple), in un processo a parte
    (zonostts_server.py) come QwenTTS. 44,1 kHz mono, 27 voci incluse, 43 lingue (italiano e inglese compresi). Si accende dal potere «voice_zonos» (spento di fabbrica; mai nella Leggera); il modello (1,4 GB)
    si scarica da solo la prima volta e nel frattempo parla Pocket TTS. Serve un mlx-audio che contenga `zonos3` (>= 0.6.6; quello installato, 0.5.8, no): se manca ZONOS non e' usabile
    (un avviso nel log, una volta sola) e parla Pocket.
    Velocita': Aria la regola da se' DOPO la sintesi (conversation._voice_fx, allungamento del suono): a ZONOS si chiede sempre la velocita' normale (1.0), cosi' non si applica due volte.
    Numeri e date: conversation._tts li ha gia' scritti a parole con speechify() prima di sintetizzare, quindi la normalizzazione (solo inglese) del modello e' spenta."""

    REPO = "mlx-community/ZONOS3-Mini"
    FILES = ("model.safetensors", "codec/model.safetensors", "speaker_encoder/model.safetensors", "config.json", "voices.json")
    SAMPLE_RATE = 44100
    CHUNK = 100
    #   voci di fabbrica di ZONOS per lingua: (donna, uomo). Le voci di Aria sono donne tranne queste (che prendono quella da uomo):
    MALE = ("marco", "giovanni", "paul", "george", "michael", "javert")
    BUILTIN = {"it": ("ginevra", "lorenzo"), "en": ("savannah", "wyatt"), "fr": ("gaspard", "gaspard"), "de": ("liesel", "wolfgang"),
               "es": ("ximena", "rodrigo"), "pt": ("leonor", "thiago")}

    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.repo = cfg.get("zonos_repo", self.REPO)
        self.voice = cfg.get("voice_natural") or cfg.get("voice") or "aria"          # il nome di Aria (selettore delle voci): diventa una voce di ZONOS in zonos_voice()
        self.proc: asyncio.subprocess.Process | None = None
        self.lock = asyncio.Lock()
        self._rid = 0
        self._starting: asyncio.Task | None = None
        self._dl = None
        self._dl_error = ""
        self._ready = False
        self._bad_until = 0.0
        self._on_cache: tuple[float, bool] = (-99.0, False)
        self._dl_cache: tuple[float, bool] = (-99.0, False)
        self._dl_retry_at = 0.0
        self._support: bool | None = None
        self._gen = 0                                                       # cresce a ogni close(): un avvio iniziato prima non deve lasciare un processo orfano

    @classmethod
    def zonos_voice(cls, name: str | None, lang: str | None = None) -> str:
        """Il nome di una voce di Aria -> la voce di fabbrica di ZONOS di quella lingua: le voci da uomo (marco, giovanni, paul, george, michael, javert) quella maschile, tutte le altre quella femminile.
        Italiano: ginevra / lorenzo; inglese: savannah / wyatt; lingua sconosciuta: l'italiano."""
        fem, mal = cls.BUILTIN.get((lang or i18n.language()).lower()[:2], cls.BUILTIN["it"])
        return mal if (name or "").lower() in cls.MALE else fem

    # ---- disponibilita'
    def supported(self) -> bool:
        """L'mlx-audio installato contiene ZONOS3 (mlx_audio/tts/models/zonos3)? Si guarda sul disco, senza importare mlx (e senza errori se mlx_audio non c'e')."""
        if self._support is None:
            ok = False
            try:
                import importlib.util
                spec = importlib.util.find_spec("mlx_audio")
                ok = bool(spec and spec.submodule_search_locations and any(os.path.isdir(os.path.join(d, "tts", "models", "zonos3")) for d in spec.submodule_search_locations))
            except Exception:                                              # noqa: BLE001
                ok = False
            self._support = ok
            if not ok:
                log.warning("voce ZONOS: l'mlx-audio installato non la contiene (serve la 0.6.6 o piu' recente): resta la voce di prima")
        return self._support

    def enabled(self) -> bool:
        """Potere «voice_zonos» acceso, e non nella versione Leggera (non c'e' memoria per una seconda voce accanto al chatbot)."""
        import time
        ts, val = self._on_cache
        if time.monotonic() - ts < 2.0:
            return val
        try:
            from . import profiles as P
            cp = self.cfg.get("_config_path")
            val = bool(P.get_powers(cp).get("voice_zonos", False)) and P.active_profile(cp) != "leggera"
        except Exception:                                                  # noqa: BLE001
            val = False
        self._on_cache = (time.monotonic(), val)
        return val

    def armed(self) -> bool:
        """Accesa e utilizzabile in questa installazione (anche se il modello non e' ancora pronto)."""
        return self.enabled() and self.supported()

    def downloaded(self) -> bool:
        import time
        ts, val = self._dl_cache
        if val and time.monotonic() - ts < 30.0 or (not val and time.monotonic() - ts < 3.0):
            return val
        try:
            from huggingface_hub import try_to_load_from_cache
            val = all(isinstance(try_to_load_from_cache(self.repo, f), str) for f in self.FILES)
        except Exception:                                                  # noqa: BLE001
            val = False
        self._dl_cache = (time.monotonic(), val)
        return val

    def _download_bg(self) -> None:
        import threading
        import time
        if (self._dl is not None and self._dl.is_alive()) or time.monotonic() < self._dl_retry_at:
            return

        def run():
            try:
                from huggingface_hub import snapshot_download
                log.info("voce ZONOS: scarico il modello (%s)…", self.repo)
                snapshot_download(self.repo)
                log.info("voce ZONOS: modello scaricato")
                self._dl_error = ""
            except Exception as e:                                         # noqa: BLE001
                self._dl_error = str(e)[:120]
                self._dl_retry_at = time.monotonic() + 300.0
                log.warning("voce ZONOS: download non riuscito (%s)", self._dl_error)
        self._dl = threading.Thread(target=run, daemon=True)
        self._dl.start()

    def usable(self) -> bool:
        """Si puo' parlare con ZONOS ADESSO? Altrimenti avvia quello che manca (solo se acceso e supportato) e risponde no."""
        import time
        if not self.enabled():
            if self.proc is not None:
                self.close()
            return False
        if not self.supported():
            return False
        if time.monotonic() < self._bad_until:
            return False
        if not self.downloaded():
            self._download_bg()
            return False
        if self._ready and self.proc is not None and self.proc.returncode is None:
            return True
        if self._starting is None or self._starting.done():
            try:
                self._starting = asyncio.get_running_loop().create_task(self._start_quiet())
            except RuntimeError:
                return False
        return False

    # ---- processo
    async def _start_quiet(self) -> None:
        try:
            await self._start()
        except Exception as e:                                             # noqa: BLE001
            import time
            log.warning("voce ZONOS non partita (%s): resta la voce di prima per un po'", str(e)[:150])
            self._bad_until = time.monotonic() + 120

    async def _start(self) -> None:
        import sys
        async with self.lock:
            if self.proc and self.proc.returncode is None:
                return
            conf = {"repo": self.repo, "voice": self.zonos_voice(self.voice)}
            self._ready = False
            gen = self._gen
            cmd = list(self.cfg.get("zonos_server_cmd") or [sys.executable, "-m", "aria.zonostts_server"])                  # ("zonos_server_cmd": solo per i test)
            self.proc = await asyncio.create_subprocess_exec(*cmd, json.dumps(conf), stdin=asyncio.subprocess.PIPE,
                                                             stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL, cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
            line = b""
            try:
                for _ in range(50):
                    line = await asyncio.wait_for(self.proc.stdout.readline(), 240)
                    if not line or line.decode("utf-8", "ignore").strip() == "READY":
                        break
            except asyncio.TimeoutError:
                line = b""
            if line.decode("utf-8", "ignore").strip() != "READY":
                if self.proc is not None:
                    self.proc.kill()
                    self.proc = None
                raise RuntimeError("il processo della voce non e' diventato pronto")
            if gen != self._gen:                                            # spenta (close) mentre partiva: questo processo non serve piu'
                if self.proc is not None:
                    self.proc.kill()
                    self.proc = None
                return
            self._ready = True
            log.info("voce ZONOS pronta")

    def close(self) -> None:
        self._ready = False
        self._gen += 1
        if self.proc is not None:
            try:
                self.proc.kill()
            except ProcessLookupError:
                pass
            self.proc = None

    def set_voice(self, name: str) -> None:
        self.voice = name                                                  # (la voce viaggia con ogni frase: nessun riavvio)

    async def synthesize(self, text: str, lang: str | None = None) -> tuple[np.ndarray, int]:
        import time
        import wave
        lang = lang or i18n.language()
        if not self.usable():
            raise RuntimeError("voce ZONOS non pronta")
        async with self.lock:
            if not self._ready or self.proc is None or self.proc.returncode is not None:
                raise RuntimeError("voce ZONOS non attiva")
            self._rid += 1
            rid = self._rid
            try:
                req = {"id": rid, "text": text, "seed": int(time.time() * 1000) % 100000, "lang": lang, "voice": self.zonos_voice(self.voice, lang), "speed": 1.0}
                self.proc.stdin.write((json.dumps(req) + "\n").encode())
                await self.proc.stdin.drain()
                while True:
                    line = await asyncio.wait_for(self.proc.stdout.readline(), 20 + 0.25 * len(text))
                    if not line:
                        raise RuntimeError("il processo della voce si e' chiuso")
                    ans = json.loads(line)
                    if ans.get("id") == rid:
                        break
                    if ans.get("path"):
                        try:
                            os.unlink(ans["path"])
                        except OSError:
                            pass
            except Exception:                                              # noqa: BLE001
                self.close()
                self._bad_until = time.monotonic() + 30
                raise
        if "error" in ans:
            raise RuntimeError(ans["error"])
        path = ans["path"]
        try:
            with wave.open(path, "rb") as w:
                pcm = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
                sr = w.getframerate()                                      # (44100: il lettore audio la porta alla frequenza di uscita, vedi audio.resample)
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass
        return pcm, sr


class AutoTTS:
    """La voce di Aria: la «naturale» (Qwen3-TTS) quando e' accesa e pronta, altrimenti Pocket TTS come sempre. Se la naturale sbaglia, quella frase la dice Pocket."""

    def __init__(self, cfg: dict):
        self.pocket = PocketTTS(cfg)
        self.qwen = QwenTTS(cfg)
        self.zonos = ZonosTTS(cfg)                                          # VOCE-01: spenta di fabbrica (potere «voice_zonos»)

    @property
    def voice(self):
        return self.pocket.voice

    @property
    def chunk_chars(self) -> int:
        """Pocket TTS taglia le frasi lunghe: a pezzi da 30 caratteri. La voce naturale regge frasi intere."""
        if self.qwen.usable():
            return self.qwen.CHUNK
        return self.zonos.CHUNK if self.zonos.usable() else 30

    def set_voice(self, name: str) -> None:
        if name in QwenTTS.VOICES:
            self.qwen.set_voice(name)                                        # la voce naturale con quel nome…
        self.zonos.set_voice(name)                                           # …ZONOS ne sceglie la voce di fabbrica (donna/uomo)
        if name not in QwenTTS.NATURAL_ONLY:
            self.pocket.set_voice(name)                                      # …e quella di prima (i nomi del selettore valgono per tutte e due)

    async def warmup(self) -> None:
        if self.qwen.enabled():
            self.qwen._pick_repo()                                           # (VOCE-02: il modello grande, se voluto e scaricato)
        if self.qwen.enabled() and self.qwen.downloaded():
            try:
                await self.qwen.warmup()
                return
            except Exception as e:                                         # noqa: BLE001
                log.warning("voce naturale: avvio non riuscito (%s)", str(e)[:120])
        if self.zonos.enabled() and self.zonos.supported() and self.zonos.downloaded():
            try:
                await self.zonos._start()
                return
            except Exception as e:                                         # noqa: BLE001
                log.warning("voce ZONOS: avvio non riuscito (%s)", str(e)[:120])
        await self.pocket.warmup()

    def can_speak(self, lang: str) -> bool:
        return self.pocket.can_speak(lang)

    async def warm_lang(self, lang: str) -> None:
        if not self.qwen.usable() and not self.zonos.usable():               # (la voce naturale e ZONOS parlano gia' anche l'inglese: niente da preparare)
            await self.pocket.warm_lang(lang)

    _FOREIGN = re.compile(r"^In (inglese|francese|spagnolo|tedesco|portoghese): (.+)$", re.S)
    _LANG_CODE = {"inglese": "en", "francese": "fr", "spagnolo": "es", "tedesco": "de", "portoghese": "pt"}

    async def synthesize(self, text: str, lang: str | None = None) -> tuple[np.ndarray, int]:
        pcm, sr = await self._synthesize(text, lang)
        if self.zonos.armed() and not self.qwen.usable() and sr != ZonosTTS.SAMPLE_RATE:
            # ZONOS e' a 44,1 kHz, Pocket a 24: i pezzi di una frase sono uniti (conversation._synth_parts) con la frequenza dell'ULTIMO, quindi con ZONOS in gioco
            # tutto esce a 44,1 kHz (una frase che ripiega su Pocket non cambia velocita'). Senza ZONOS acceso non si tocca niente.
            from .audio import resample
            pcm, sr = resample(np.asarray(pcm).reshape(-1), sr, ZonosTTS.SAMPLE_RATE), ZonosTTS.SAMPLE_RATE
        return pcm, sr

    async def _synthesize(self, text: str, lang: str | None = None) -> tuple[np.ndarray, int]:
        if lang and lang != i18n.language():                                 # una frase intera in un'altra lingua (la pratica d'inglese)
            if self.qwen.usable():
                try:
                    return await self.qwen.synthesize(text, lang)
                except Exception as e:                                     # noqa: BLE001
                    log.warning("voce naturale: %s -> questa frase la dice Pocket TTS", str(e)[:120])
            if self.zonos.usable():
                try:
                    return await self.zonos.synthesize(text, lang)
                except Exception as e:                                     # noqa: BLE001
                    log.warning("voce ZONOS: %s -> questa frase la dice Pocket TTS", str(e)[:120])
            return await self.pocket.synthesize(text, lang)
        if self.qwen.usable():
            try:
                m = self._FOREIGN.match(text)
                if m:                                                            # «In inglese: good morning»: l'introduzione in italiano e la frase nella sua lingua
                    a, sr = await self.qwen.synthesize(f"In {m.group(1)}:")
                    b, sr2 = await self.qwen.synthesize(m.group(2), self._LANG_CODE[m.group(1)])
                    return np.concatenate([np.asarray(a).reshape(-1), np.zeros(int(0.15 * sr), dtype=np.int16), np.asarray(b).reshape(-1)]), sr
                return await self.qwen.synthesize(text)
            except Exception as e:                                         # noqa: BLE001
                log.warning("voce naturale: %s -> questa frase la dice Pocket TTS", str(e)[:120])
        if self.zonos.usable():
            try:
                m = self._FOREIGN.match(text)
                if m:
                    a, sr = await self.zonos.synthesize(f"In {m.group(1)}:")
                    b, sr2 = await self.zonos.synthesize(m.group(2), self._LANG_CODE[m.group(1)])
                    return np.concatenate([np.asarray(a).reshape(-1), np.zeros(int(0.15 * sr), dtype=np.int16), np.asarray(b).reshape(-1)]), sr
                return await self.zonos.synthesize(text)
            except Exception as e:                                         # noqa: BLE001
                log.warning("voce ZONOS: %s -> questa frase la dice Pocket TTS", str(e)[:120])
        return await self.pocket.synthesize(text)


QwenTTS.CHUNK = 120


class SilentTTS:
    """Solo testo (Impostazioni → «Aria può parlare?» → No; vedi solotesto.py): nessun modello, nessun programma, nessun download. Le frasi le mostra
    la schermatina; qui non esce nessun suono. Sta al posto di AutoTTS, cosi' niente puo' far partire per sbaglio la voce naturale o ZONOS."""

    voice = ""

    def __init__(self, cfg: dict):
        self.cfg = cfg

    async def synthesize(self, text: str, lang: str | None = None) -> tuple[np.ndarray, int]:
        return np.zeros(0, dtype=np.int16), 24000

    def can_speak(self, lang: str) -> bool:
        return True                                                        # scrivere si puo' in qualunque lingua (pratica d'inglese, interprete)

    def set_voice(self, name: str) -> None:
        """La voce scelta la salva main._restore_voice: vale quando Aria torna a parlare."""

    async def warmup(self) -> None:
        """Niente da caricare."""

    async def warm_lang(self, lang: str) -> None:
        """Niente da preparare."""


def make_tts(cfg: dict):
    kind = cfg.get("kind", "piper")
    return {"piper": PiperTTS, "kokoro": KokoroTTS, "openai": OpenAITTS, "pocket": PocketTTS, "say": MacSayTTS, "natural": AutoTTS, "none": SilentTTS}[kind](cfg)
