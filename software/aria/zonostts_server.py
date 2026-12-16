"""La voce di serie «nuova» di Aria: ZONOS3-Mini (Zyphra, 100 M di parametri attivi, 44,1 kHz mono, 27 voci incluse, 43 lingue) in un processo a parte, come qwentts_server.py.
Serve un mlx-audio che contenga `mlx_audio.tts.models.zonos3` (0.6.6 o piu' recente). Pesi Apache-2.0; codice adattato dall'implementazione MIT di Zyphra.
Protocollo (una riga JSON per richiesta su stdin / risposta su stdout), uguale a quello di Qwen:
    avvio:     python -m aria.zonostts_server '{"repo": "mlx-community/ZONOS3-Mini", "voice": "ginevra"}'   ->   «READY»
    richiesta: {"id": 3, "text": "Ciao!", "seed": 7, "lang": "it", "voice": "ginevra", "speed": 1.0}   ->   {"id": 3, "path": "/tmp/xxx.wav", "sec": 1.2, "sr": 44100}   oppure   {"id": 3, "error": "..."}
Il WAV e' mono 16 bit alla frequenza che dice il modello (44100): NON 24000 come Qwen. `speed` e' 1.0 (Aria regola la velocita' dopo, sul suono). Il testo arriva gia' scritto a parole
(speechify), quindi la normalizzazione dei numeri del modello (solo inglese) e' spenta."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import traceback
import wave


def pick_voice(requested: str | None, available: list[str], default: str = "ginevra") -> str:
    """Il nome si cerca senza badare alle maiuscole; se la voce non esiste: quella di fabbrica italiana, poi la prima dell'elenco."""
    names = {str(v).lower(): v for v in available}
    for cand in ((requested or "").lower(), default):
        if cand in names:
            return names[cand]
    return next(iter(sorted(names.values())), "none")


def _accepts(fn):
    """I parametri che `fn` accetta (None = accetta tutto, **kwargs): a una versione di mlx-audio che non conosce un parametro non si passa, invece di fallire."""
    import inspect
    try:
        ps = inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return None
    if any(p.kind is inspect.Parameter.VAR_KEYWORD for p in ps.values()):
        return None
    return set(ps)


def level(audio, target: float = 0.12, max_gain: float = 8.0, peak: float = 0.97):
    """Stesso volume per tutte le voci di ZONOS: da sole vanno da 0,04 a 0,20 di RMS (provato: lorenzo e savannah ~12-14 dB sotto ginevra).
    RMS misurato solo sui pezzi con la voce (10 ms sopra un decimo del piu' forte), guadagno al massimo x8, mai oltre il picco: il silenzio resta silenzio."""
    import numpy as np
    x = np.asarray(audio, dtype=np.float32).reshape(-1)
    hop = 441
    n = x.size // hop
    if n == 0:
        return x
    e = np.sqrt((x[:n * hop].reshape(n, hop).astype(np.float64) ** 2).mean(axis=1))
    voiced = e[e > max(float(e.max()) * 0.1, 1e-4)]
    if voiced.size == 0:
        return x
    g = min(max_gain, target / max(float(np.sqrt((voiced ** 2).mean())), 1e-6))
    pk = float(np.abs(x).max())
    if pk * g > peak:
        g = peak / pk
    return (x * g).astype(np.float32)


def _write_wav(path: str, pcm, sr: int) -> None:
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(int(sr))
        w.writeframes(pcm.tobytes())


def main() -> None:
    cfg = json.loads(sys.argv[1])
    out_f = os.fdopen(os.dup(1), "w")                                # il canale del protocollo; le stampe delle librerie vanno altrove
    sys.stdout = sys.stderr
    import numpy as np
    import mlx.core as mx
    try:
        from mlx_audio.tts import load as load_model                # (come nella scheda del modello; 0.6.x: scarica da Hugging Face se serve)
    except ImportError:
        try:
            from mlx_audio.tts.utils import load as load_model
        except ImportError:
            from mlx_audio.tts.utils import load_model

    mx.set_cache_limit(256 * 1024 * 1024)
    model = load_model(cfg["repo"])
    voices = list(getattr(model, "voices", []) or [])
    names = _accepts(model.generate)

    def accepted(kw: dict) -> dict:
        return kw if names is None else {k: v for k, v in kw.items() if k in names or k == "text"}
    default_voice = pick_voice(cfg.get("voice"), voices)

    def synth(text: str, seed, voice, lang: str):
        if seed is not None:
            mx.random.seed(int(seed))
        kw = {"text": text, "voice": pick_voice(voice, voices, default_voice), "speed": 1.0, "lang_code": (lang or "it"), "text_normalization": False,
              "max_tokens": int(len(text) * 1.7) + 60}
        results = list(model.generate(**accepted(kw)))
        if not results:
            raise RuntimeError("nessun audio")
        sr = int(getattr(results[0], "sample_rate", 0) or getattr(model, "sample_rate", 44100))
        a = level(np.concatenate([np.array(r.audio).reshape(-1) for r in results]))
        return (np.clip(a, -1.0, 1.0) * 32767.0).astype(np.int16), sr

    for warm in ("Ciao.", "Va bene, ti ricordo io domani alle nove di chiamare il dentista."):
        synth(warm, 1, default_voice, "it")                          # i primi giri compilano i kernel: meglio farlo prima di READY
    out_f.write("READY\n")
    out_f.flush()
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        rid = None
        try:
            req = json.loads(line)
            rid = req.get("id")
            pcm, sr = synth(str(req["text"]), req.get("seed"), req.get("voice"), str(req.get("lang") or "it"))
            fd, path = tempfile.mkstemp(suffix=".wav", prefix="aria_zonos_")
            os.close(fd)
            _write_wav(path, pcm, sr)
            out = {"id": rid, "path": path, "sec": round(len(pcm) / sr, 2), "sr": sr}
        except Exception as e:                                       # noqa: BLE001
            traceback.print_exc(file=sys.stderr)
            out = {"id": rid, "error": f"{type(e).__name__}: {str(e)[:200]}"}
        out_f.write(json.dumps(out) + "\n")
        out_f.flush()


if __name__ == "__main__":
    main()
