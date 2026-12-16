"""Smart Turn v3.2 (pipecat-ai/smart-turn-v3): dall'audio decide se l'utente ha FINITO di parlare.

- log_mel(): le feature del modello (80 mel x 800 frame = ultimi 8 s), identiche a transformers.WhisperFeatureExtractor(chunk_length=8), ma in numpy puro.
- SmartTurn: sessione onnxruntime (CPU), scaricata da sola la prima volta (8,7 MB), accesa dal potere «smart_turn».
"""
from __future__ import annotations

import logging
import time

import numpy as np

log = logging.getLogger("aria.smart_turn")

SR = 16000
N_SAMPLES = 8 * SR                 # il modello vede gli ultimi 8 s
N_FFT = 400
HOP = 160
N_MELS = 80
N_FRAMES = N_SAMPLES // HOP        # 800
REPO = "pipecat-ai/smart-turn-v3"
FILENAME = "smart-turn-v3.2-cpu.onnx"

_WINDOW: np.ndarray | None = None
_FILTERS: np.ndarray | None = None


def _hz_to_mel(f):
    f = np.asarray(f, dtype=np.float64)
    mels = 3.0 * f / 200.0
    logstep = 27.0 / np.log(6.4)
    return np.where(f >= 1000.0, 15.0 + np.log(np.maximum(f, 1e-12) / 1000.0) * logstep, mels)


def _mel_to_hz(m):
    m = np.asarray(m, dtype=np.float64)
    freqs = 200.0 * m / 3.0
    logstep = np.log(6.4) / 27.0
    return np.where(m >= 15.0, 1000.0 * np.exp(logstep * (m - 15.0)), freqs)


def _filterbank() -> np.ndarray:
    """Banco di filtri mel slaney (201 x 80), come transformers.audio_utils.mel_filter_bank."""
    global _FILTERS
    if _FILTERS is None:
        n_bins = N_FFT // 2 + 1
        mel_pts = np.linspace(_hz_to_mel(0.0), _hz_to_mel(8000.0), N_MELS + 2)
        filt_freqs = _mel_to_hz(mel_pts)
        fft_freqs = np.linspace(0.0, 8000.0, n_bins)
        slopes = filt_freqs[None, :] - fft_freqs[:, None]
        fdiff = np.diff(filt_freqs)
        down = -slopes[:, :-2] / fdiff[:-1]
        up = slopes[:, 2:] / fdiff[1:]
        fb = np.maximum(0.0, np.minimum(down, up))
        fb *= 2.0 / (filt_freqs[2:N_MELS + 2] - filt_freqs[:N_MELS])
        _FILTERS = fb
    return _FILTERS


def _window() -> np.ndarray:
    global _WINDOW
    if _WINDOW is None:
        _WINDOW = np.hanning(N_FFT + 1)[:-1]                           # Hann periodica
    return _WINDOW


def log_mel(audio: np.ndarray) -> np.ndarray:
    """Audio mono 16 kHz (int16 o float) -> log-mel float32 (80, 800) degli ultimi 8 s (zeri davanti se piu' corto)."""
    x = np.asarray(audio)
    if x.dtype == np.int16:
        x = x.astype(np.float32) / 32768.0
    else:
        x = x.astype(np.float32, copy=False)
    x = x.reshape(-1)[-N_SAMPLES:]
    if x.shape[0] < N_SAMPLES:
        x = np.concatenate([np.zeros(N_SAMPLES - x.shape[0], dtype=np.float32), x])
    x = x.astype(np.float64)
    x = (x - x.mean()) / np.sqrt(x.var() + 1e-7)                       # la parte di zeri conta: il buffer e' gia' pieno
    xp = np.pad(x, N_FFT // 2, mode="reflect")
    frames = np.lib.stride_tricks.sliding_window_view(xp, N_FFT)[::HOP]    # (801, 400)
    spec = np.fft.rfft(frames * _window(), axis=1)
    power = spec.real ** 2 + spec.imag ** 2                            # (801, 201)
    mel = np.maximum(1e-10, power @ _filterbank())                     # (801, 80)
    lg = np.log10(mel).T[:, :-1]                                       # via l'ultimo frame -> 800
    lg = np.maximum(lg, lg.max() - 8.0)
    return ((lg + 4.0) / 4.0).astype(np.float32)


class SmartTurn:
    """Sessione del modello «ha finito di parlare?». Non alza mai eccezioni: se qualcosa non va risponde None e il chiamante usa i silenzi di prima."""

    def __init__(self, cfg: dict, session=None, power_fn=None):
        self.cfg = cfg
        self.threshold = float((cfg.get("turn") or {}).get("smart_threshold", 0.5))
        self._session = session
        self._power_fn = power_fn
        self._ort_ok: bool | None = None                               # onnxruntime importabile? (controllato una volta sola)
        self._on_cache: tuple[float, bool] = (-99.0, False)
        self._dl_cache: tuple[float, bool] = (-99.0, False)
        self._dl = None
        self._dl_retry_at = 0.0
        self._bad_until = 0.0                                          # dopo un errore: pausa
        self._warming = None
        self.last_ms = 0.0

    # ---- disponibilita'
    def _has_ort(self) -> bool:
        if self._session is not None:
            return True
        if self._ort_ok is None:
            try:
                import onnxruntime  # noqa: F401
                self._ort_ok = True
            except Exception:                                          # noqa: BLE001
                self._ort_ok = False
                log.info("smart turn: onnxruntime non installato, resta il metodo a silenzi")
        return self._ort_ok

    def enabled(self) -> bool:
        ts, val = self._on_cache
        if time.monotonic() - ts < 2.0:
            return val
        try:
            if self._power_fn is not None:
                val = bool(self._power_fn())
            else:
                from . import profiles as P
                over = (self.cfg.get("powers") or {}).get("smart_turn")        # `powers:` nel file di configurazione vince, come per gli strumenti (Windows: niente pagina dei poteri)
                val = bool(over) if over is not None else bool(P.get_powers(self.cfg.get("_config_path")).get("smart_turn", False))
        except Exception:                                              # noqa: BLE001
            val = False
        val = val and self._has_ort()
        self._on_cache = (time.monotonic(), val)
        return val

    def _model_path(self) -> str | None:
        try:
            from huggingface_hub import try_to_load_from_cache
            p = try_to_load_from_cache(REPO, FILENAME)
            return p if isinstance(p, str) else None
        except Exception:                                              # noqa: BLE001
            return None

    def downloaded(self) -> bool:
        if self._session is not None:
            return True
        ts, val = self._dl_cache
        if val and time.monotonic() - ts < 30.0 or (not val and time.monotonic() - ts < 3.0):
            return val
        val = self._model_path() is not None
        self._dl_cache = (time.monotonic(), val)
        return val

    def _download_bg(self) -> None:
        """Scarica il modello senza bloccare Aria (nel frattempo valgono i silenzi di prima)."""
        import threading
        if (self._dl is not None and self._dl.is_alive()) or time.monotonic() < self._dl_retry_at:
            return

        def run():
            try:
                from huggingface_hub import hf_hub_download
                log.info("smart turn: scarico il modello…")
                hf_hub_download(REPO, FILENAME)
                log.info("smart turn: modello scaricato")
            except Exception as e:                                     # noqa: BLE001
                self._dl_retry_at = time.monotonic() + 300.0           # (rete assente: riprova fra cinque minuti, non a ogni frase)
                log.warning("smart turn: download non riuscito (%s)", str(e)[:120])
        self._dl_retry_at = time.monotonic() + 300.0                   # anche mentre scarica non se ne avvia un secondo
        self._dl = threading.Thread(target=run, daemon=True)
        self._dl.start()

    def ready(self) -> bool:
        """Acceso, modello scaricato e nessun errore recente. Se manca il file avvia il download (uno solo)."""
        if not self.enabled():
            return False
        if time.monotonic() < self._bad_until:
            return False
        if not self.downloaded():
            self._download_bg()
            return False
        return True

    # ---- sessione
    def session_ready(self) -> bool:
        return self._session is not None

    def warm(self) -> None:
        """Prepara la sessione in sottofondo (la prima volta ci mette un attimo): intanto la frase in corso usa i silenzi di prima."""
        import threading
        if self._session is not None or (self._warming is not None and self._warming.is_alive()) or not self.ready():
            return

        def run():
            try:
                self._get_session()
                log.info("smart turn pronto")
            except Exception as e:                                     # noqa: BLE001
                self._bad_until = time.monotonic() + 60.0
                log.warning("smart turn: sessione non pronta (%s: %s)", type(e).__name__, str(e)[:80])
        self._warming = threading.Thread(target=run, daemon=True)
        self._warming.start()

    def _get_session(self):
        if self._session is None:
            import onnxruntime as ort
            path = self._model_path()
            if path is None:
                raise FileNotFoundError("modello smart turn non in cache")
            so = ort.SessionOptions()
            so.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
            so.inter_op_num_threads = 1
            so.intra_op_num_threads = 2
            so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
            self._session = ort.InferenceSession(path, sess_options=so, providers=["CPUExecutionProvider"])
        return self._session

    def probability(self, audio: np.ndarray) -> float | None:
        """Probabilita' che il turno sia completo (0..1); None se non disponibile o in errore. Mai eccezioni."""
        if not self.ready():
            return None
        t0 = time.perf_counter()
        try:
            x = log_mel(audio)[None].astype(np.float32, copy=False)
            out = self._get_session().run(None, {"input_features": x})[0]
            p = float(np.asarray(out).reshape(-1)[0])
        except Exception as e:                                         # noqa: BLE001
            self._bad_until = time.monotonic() + 60.0
            log.warning("smart turn: errore (%s: %s), sospeso per 60 s", type(e).__name__, str(e)[:80])
            return None
        finally:
            self.last_ms = (time.perf_counter() - t0) * 1000.0
        return p

    def is_complete(self, audio: np.ndarray) -> bool | None:
        p = self.probability(audio)
        return None if p is None else p >= self.threshold
