"""Velocita' e volume della voce (VOCE-03 «parla piu' piano/veloce», VOCE-04 «di notte piu' bassa»).

Si applicano all'audio gia' sintetizzato, quindi valgono con qualunque voce. La velocita' cambia senza cambiare il tono (WSOLA: l'audio si
ricompone con pezzetti di 30 ms che si sovrappongono a meta', e ogni pezzetto si sposta di qualche millisecondo per combaciare con l'onda
del precedente: niente «voce da robot» e niente voce piu' acuta come col nastro accelerato).
"""
from __future__ import annotations

import numpy as np


def time_stretch(pcm: np.ndarray, sr: int, rate: float, frame_ms: float = 30.0, search_ms: float = 10.0) -> np.ndarray:
    """rate > 1 = piu' veloce (audio piu' corto), < 1 = piu' lento. Mono; restituisce lo stesso tipo (int16 o float)."""
    x = np.asarray(pcm).reshape(-1)
    if abs(rate - 1.0) < 0.02 or sr <= 0:
        return x
    n = max(64, int(sr * frame_ms / 1000) // 2 * 2)
    if len(x) < 2 * n:
        return x
    f = x.astype(np.float32)
    hs = n // 2                                                                 # passo in uscita: meta' pezzetto
    ha = hs * rate                                                              # passo in entrata: piu' lungo = si salta audio = piu' veloce
    d = max(1, int(sr * search_ms / 1000))                                      # di quanto si puo' spostare un pezzetto per combaciare
    win = np.hanning(n + 1)[:n].astype(np.float32)                              # (Hann periodica: a meta' sovrapposizione somma esattamente 1)
    frames = int((len(f) - n) / ha) + 1
    pad = np.zeros(len(f) + 2 * d + 2 * n, dtype=np.float32)
    pad[d:d + len(f)] = f
    out = np.zeros(frames * hs + n, dtype=np.float32)
    prev = 0
    for k in range(frames):
        ideal = int(round(k * ha))
        if k == 0:
            p = 0
        else:
            target = pad[prev + d + hs: prev + d + hs + n]                      # come continuerebbe naturalmente il pezzetto di prima
            region = pad[ideal: ideal + 2 * d + n]                              # (nel vettore con i bordi: inizio = ideal - d + d)
            if len(region) < n + 2 * d or len(target) < n:
                break
            corr = np.correlate(region, target, mode="valid")
            p = ideal - d + int(np.argmax(corr))
            p = max(0, min(p, len(f) - 1))
        out[k * hs: k * hs + n] += pad[p + d: p + d + n] * win
        prev = p
    out = out[:int(len(f) / rate)]
    if np.issubdtype(x.dtype, np.integer):
        info = np.iinfo(x.dtype)
        return np.clip(np.round(out), info.min, info.max).astype(x.dtype)
    return out.astype(x.dtype)


def apply_gain(pcm: np.ndarray, gain: float) -> np.ndarray:
    """Volume della voce (0,25-1): moltiplica e taglia (mai piu' forte dell'originale, quindi niente distorsione)."""
    x = np.asarray(pcm)
    if abs(gain - 1.0) < 0.01:
        return x
    g = max(0.0, min(1.0, float(gain)))
    y = x.astype(np.float32) * g
    if np.issubdtype(x.dtype, np.integer):
        info = np.iinfo(x.dtype)
        return np.clip(np.round(y), info.min, info.max).astype(x.dtype)
    return y.astype(x.dtype)


def adjust(pcm: np.ndarray, sr: int, speed: float = 1.0, gain: float = 1.0) -> np.ndarray:
    return apply_gain(time_stretch(pcm, sr, speed), gain)
