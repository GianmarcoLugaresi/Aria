"""SAPERE-09 (blocco 5): il metronomo («metronomo a 90»), la nota di riferimento («dammi il la») e l'accordatore (suoni una corda, Aria dice
che nota e' e se e' calante o crescente).

Qui solo i conti e i suoni (numpy, provati con onde finte); chi suona e' conversation.py:
  - il metronomo gira solo a conversazione finita (a riposo), a blocchi di battiti esatti al campione (niente deriva); si ferma col tasto, con
    «hey Aria» (la conversazione che parte lo ferma), con «ferma il metronomo», con un annuncio (timer) e comunque dopo 30 minuti;
  - la nota si suona dopo la frase («Ecco il La.»), due secondi;
  - gli strumenti METRONOMO e DIAPASON preparano la richiesta (`_sound`) e la conversazione la prende (pop_sound) entro pochi secondi: una richiesta
    vecchia non suona mai a sorpresa.
"""
from __future__ import annotations

import math
import re
import time

import numpy as np

from . import i18n
from .textutil import normalize

A4 = 440.0
BPM_MIN, BPM_MAX = 30, 240
METRO_MAX_S = 30 * 60
NOTES_IT = {"do": 0, "re": 2, "mi": 4, "fa": 5, "sol": 7, "la": 9, "si": 11}
NOTES_EN = {"c": 0, "d": 2, "e": 4, "f": 5, "g": 7, "a": 9, "b": 11}
NAMES_IT = ["Do", "Do diesis", "Re", "Mi bemolle", "Mi", "Fa", "Fa diesis", "Sol", "La bemolle", "La", "Si bemolle", "Si"]
NAMES_EN = ["C", "C sharp", "D", "E flat", "E", "F", "F sharp", "G", "A flat", "A", "B flat", "B"]


def freq_of(midi: float) -> float:
    return A4 * 2 ** ((midi - 69) / 12)


def midi_of(pc: int, octave: int) -> int:
    return 12 * (octave + 1) + pc


# ------------------------------------------------------------------------------- le note dette
_NOTE_IT = re.compile(r"^(?P<n>do|re|mi|fa|sol|la|si)(?:\s+(?P<acc>diesis|bemolle))?(?:\s+(?P<oct>basso|grave|alto|acuto|cantino|centrale))?$")
_NOTE_EN = re.compile(r"^(?:(?P<oct>low|high|middle)\s+)?(?P<n>[a-g])(?:\s+(?P<acc>sharp|flat))?$")


def parse_note(words: str) -> int | None:
    """«la» -> 69 (La 440), «mi basso» -> 40 (il Mi grave della chitarra), «mi cantino» -> 64, «fa diesis» -> 66; EN «A», «low E», «middle C», «B flat».
    (Prima si prova la frase com'e': «la» e' una nota, non l'articolo.)"""
    t = normalize(words)
    for cand in (t, re.sub(r"^(?:il|lo|la nota|un|una|uno|l|the note|the|an|a|note)\s+", "", t)):
        hit = _parse_en(cand) if i18n.is_en() else _parse_it(cand)
        if hit is not None:
            return hit
    return None


def _parse_en(t: str) -> int | None:
    m = _NOTE_EN.match(t)
    if not m:
        return None
    pc = NOTES_EN[m.group("n")] + (1 if m.group("acc") == "sharp" else -1 if m.group("acc") == "flat" else 0)
    octave = {"low": 2 if m.group("n") == "e" else 3, "high": 4 if m.group("n") == "e" else 5, "middle": 4}.get(m.group("oct") or "", 4)
    return midi_of(pc, octave)


def _parse_it(t: str) -> int | None:
    m = _NOTE_IT.match(t)
    if not m:
        return None
    n = m.group("n")
    pc = NOTES_IT[n] + (1 if m.group("acc") == "diesis" else -1 if m.group("acc") == "bemolle" else 0)
    octave = {"basso": 2 if n == "mi" else 3, "grave": 2 if n == "mi" else 3, "alto": 5, "acuto": 5, "cantino": 4, "centrale": 4}.get(m.group("oct") or "", 4)
    return midi_of(pc, octave)


def note_name(midi: int) -> str:
    return (NAMES_EN if i18n.is_en() else NAMES_IT)[midi % 12]


# ------------------------------------------------------------------------------- i suoni
def render_note(freq: float, sr: int, dur: float = 2.0, vol: float = 0.3) -> np.ndarray:
    """Una nota «da strumento» (armoniche che si spengono piano, attacco morbido): si accorda meglio di un fischio puro."""
    t = np.arange(int(sr * dur)) / sr
    out = np.zeros_like(t)
    for k in range(1, 7):
        if freq * k >= sr / 2:
            break
        out += np.sin(2 * np.pi * freq * k * t) / k ** 1.5 * np.exp(-t * (0.8 + 0.6 * k))
    env = np.minimum(1.0, t / 0.008) * np.minimum(1.0, (dur - t) / 0.15)
    out *= env / max(1e-9, np.max(np.abs(out)))
    return (out * vol * 32767).astype(np.int16)


def _click(sr: int, accent: bool) -> np.ndarray:
    n = int(sr * 0.03)
    t = np.arange(n) / sr
    f = 2000.0 if accent else 1400.0
    return np.sin(2 * np.pi * f * t) * np.exp(-t / 0.006) * (0.45 if accent else 0.3)


def metro_chunk(bpm: float, beats: int, start: int, sr: int, seconds: float = 2.0) -> tuple[np.ndarray, int]:
    """Un pezzo di metronomo di battiti INTERI (cosi' il pezzo dopo continua esattamente sulla griglia) e il numero del battito dopo.
    `beats` = battiti per misura (accento sul primo), 0 = tutti uguali."""
    period = sr * 60.0 / bpm
    n = max(1, round(seconds / (60.0 / bpm)))
    first = round(start * period)                                   # i battiti cadono su round(k * periodo): nessuna deriva anche con periodi non interi
    end = round((start + n) * period)
    buf = np.zeros(end - first, dtype=np.float64)
    for k in range(start, start + n):
        at = round(k * period) - first
        c = _click(sr, beats > 1 and k % beats == 0)
        buf[at:at + len(c)] += c[:max(0, len(buf) - at)]
    return (np.clip(buf, -1, 1) * 32767).astype(np.int16), start + n


# ------------------------------------------------------------------------------- l'accordatore
def detect_pitch(x: np.ndarray, sr: int, fmin: float = 38.0, fmax: float = 1100.0, hold: float = 0.5) -> float | None:       # (38 Hz: anche il Mi grave del basso, 41 Hz)
    """La nota fondamentale di un suono intonato (YIN semplificato su finestre di 80 ms ogni 40 ms): None se non c'e' una nota chiara.
    Una corda tiene la nota: serve un tratto di finestre DI FILA, tutte entro 25 centesimi e senza buchi di volume, lungo almeno `hold` secondi.
    Una voce che parla (anche monotona) si ferma tra una sillaba e l'altra e cambia nota; rumore e silenzio non ne hanno una. Si guardano al
    massimo 60 finestre con suono."""
    a = np.asarray(x, dtype=np.float64)
    if a.size < sr * 0.15:
        return None
    a = a - a.mean()
    if np.sqrt(np.mean(a ** 2)) < 120.0:                              # (int16: sotto circa -48 dB non c'e' niente da accordare)
        return None
    w = int(sr * 0.08)
    hop = w // 2
    tmin, tmax = int(sr / fmax), int(sr / fmin)
    need = max(3, int(math.ceil((hold - w / sr) / (hop / sr))) + 1)    # finestre di fila per coprire `hold` secondi
    step = max(1, sr // 100)                                          # il volume a pezzi di 10 ms
    nfr = max(1, w // step)
    best: list[float] = []
    run: list[float] = []
    prev = -2
    looked = 0
    for idx, s in enumerate(range(0, a.size - w - tmax, hop)):
        fr = a[s:s + w + tmax]
        energy = float(np.sum(fr[:w] ** 2))
        if np.sqrt(energy / w) < 120.0:
            continue
        looked += 1
        if looked > 60:
            break                                                     # (un paio di secondi di suono bastano: un audio lungo non fa aspettare)
        env = np.sqrt(np.mean(fr[:nfr * step].reshape(nfr, step) ** 2, axis=1))
        if env.min() < 0.1 * env.max():
            continue                                                  # dentro la finestra il suono crolla (la pausa tra due sillabe, l'attacco): non e' una nota ferma
        f0 = _yin_frame(fr, sr, w, tmin, tmax, energy)
        if f0 is None:
            continue
        if run and idx == prev + 1 and abs(1200 * math.log2(f0 / float(np.median(run)))) < 25:
            run.append(f0)
        else:
            run = [f0]
        prev = idx
        if len(run) > len(best):
            best = list(run)
    if len(best) < need:
        return None
    return float(np.median(best))


def _yin_frame(fr: np.ndarray, sr: int, w: int, tmin: int, tmax: int, energy: float) -> float | None:
    """La frequenza di una finestra (YIN: la prima valle sotto 0,15 della differenza normalizzata), o None."""
    d = np.array([np.sum((fr[:w] - fr[tau:tau + w]) ** 2) for tau in range(tmax + 1)])
    cum = np.cumsum(d[1:])
    if cum[-1] <= 1e-6 * energy * tmax:
        return None                                                   # un tratto costante non ha un periodo: non e' una nota
    dn = np.ones_like(d)
    dn[1:] = d[1:] * np.arange(1, tmax + 1) / np.maximum(cum, 1e-12)
    cand = np.where(dn[tmin:tmax] < 0.15)[0]
    if cand.size == 0:
        return None
    tau = tmin + int(cand[0])
    while tau + 1 < tmax and dn[tau + 1] < dn[tau]:
        tau += 1                                                      # il fondo della valle
    t = float(tau)
    if 1 <= tau < tmax:
        y0, y1, y2 = dn[tau - 1], dn[tau], dn[tau + 1]
        den = y0 - 2 * y1 + y2
        t = tau + (0.5 * (y0 - y2) / den if abs(den) > 1e-12 else 0.0)
    return sr / t


def tuning(f0: float) -> tuple[int, int]:
    """(nota piu' vicina in MIDI, scarto in centesimi: negativo = calante)."""
    m = 69 + 12 * math.log2(f0 / A4)
    near = int(round(m))
    return near, int(round(100 * (m - near)))


def say_tuning(f0: float) -> str:
    near, cents = tuning(f0)
    name = note_name(near)
    if i18n.is_en():
        art = "an" if name[0] in "AEF" else "a"
        if abs(cents) <= 5:
            return f"That's {art} {name}, spot on."
        how = "a little" if abs(cents) <= 20 else "quite a bit"
        return f"That's {art} {name}, {how} {'flat' if cents < 0 else 'sharp'}: {'raise' if cents < 0 else 'lower'} it {'a touch' if abs(cents) <= 20 else 'a bit more'}."
    if abs(cents) <= 5:
        return f"È un {name}, perfetto."
    how = "un po'" if abs(cents) <= 20 else "parecchio"
    return f"È un {name}, {how} {'calante' if cents < 0 else 'crescente'}: {'sali' if cents < 0 else 'scendi'} {'un pochino' if abs(cents) <= 20 else "ancora un po'"}."


# ------------------------------------------------------------------------------- lo strumento
_SOUND_TTL = 8.0
MUSIC_TOOLS = {"METRONOMO", "DIAPASON"}            # (DIAPASON, non NOTA: «NOTA» e' gia' «prendi nota», nei file)


class MusicTools:
    TOOLS = {"METRONOMO": "_metronomo", "DIAPASON": "_diapason"}
    metro_last: dict | None = None                                    # l'ultimo metronomo suonato: {"bpm", "beats"} (non si scrive su disco)

    def _sound_set(self, req: tuple) -> None:
        self._sound = (time.monotonic(), req)

    def pop_sound(self) -> tuple | None:
        """La richiesta di suono preparata dall'ultimo strumento (nota, metronomo): una sola volta, e solo se e' di pochi secondi fa."""
        got = getattr(self, "_sound", None)
        self._sound = None
        if not got or time.monotonic() - got[0] > _SOUND_TTL:
            return None
        return got[1]

    async def _metronomo(self, arg: str) -> str:
        """arg = «azione|bpm|battiti»: start (bpm vuoto = quello di prima o la domanda), stop, riprendi, piu, meno."""
        from .powers import ASK
        self._sound = None                                             # (una richiesta vecchia non resta in giro: suona solo quella di adesso)
        arg = arg or "start|"
        if "|" not in arg:
            arg = "start|" + arg                                       # la risposta a «A quanti battiti al minuto?» («novanta») arriva da sola
        act, _, rest = arg.partition("|")
        bpm_s, _, beats_s = rest.partition("|")
        act = act.strip() or "start"
        en = i18n.is_en()
        if act == "stop":
            self._sound_set(("metro_stop",))
            return i18n.pick("Metronomo fermo.", "Metronome off.")
        last = self.metro_last or {}
        if act in ("piu", "meno", "riprendi") and not last:
            return i18n.pick("Non c'è un metronomo da cambiare: dimmi per esempio «metronomo a 90».", "There's no metronome to change: say for example \"metronome at 90\".")
        beats = int(beats_s) if beats_s.strip().isdigit() else int(last.get("beats", 0) or 0)
        if act == "piu":
            bpm = int(last["bpm"]) + (int(bpm_s) if bpm_s.strip().isdigit() else 10)
        elif act == "meno":
            bpm = int(last["bpm"]) - (int(bpm_s) if bpm_s.strip().isdigit() else 10)
        elif act == "riprendi":
            bpm = int(last["bpm"])
        else:
            bpm_s = bpm_s.strip()
            if not bpm_s:
                if last:
                    bpm = int(last["bpm"])
                else:
                    return f"{ASK}|METRONOMO||" + i18n.pick("A quanti battiti al minuto? Per esempio 90.", "How many beats per minute? For example 90.")
            else:
                words = re.sub(r"\b(?:battiti|battute|bpm|al minuto|beats?|per minute|a minute)\b", " ", normalize(bpm_s)).strip()
                digits = re.search(r"\d+", words)
                n = None
                if digits:
                    n = int(digits.group())
                elif en:
                    from .everyday_en import number_en
                    n = number_en(words)
                else:
                    from .everyday import num
                    n = num(words)
                if n is None:
                    return f"{ASK}|METRONOMO||" + i18n.pick("A quanti battiti al minuto?", "How many beats per minute?")
                bpm = int(n)
        if not BPM_MIN <= bpm <= BPM_MAX:
            return i18n.pick(f"Il metronomo va da {BPM_MIN} a {BPM_MAX} battiti al minuto.", f"The metronome goes from {BPM_MIN} to {BPM_MAX} beats per minute.")
        self.metro_last = {"bpm": bpm, "beats": beats}
        self._sound_set(("metro", bpm, beats))
        meter = ""
        if beats in (2, 3, 4, 6):
            meter = i18n.pick(f", in {['', '', 'due', 'tre', 'quattro', '', 'sei'][beats]}", f", in {['', '', 'two', 'three', 'four', '', 'six'][beats]}")
        if act in ("piu", "meno"):
            return i18n.pick(f"Va bene, {bpm}.", f"All right, {bpm}.")
        return i18n.pick(f"Metronomo a {bpm}{meter}. Per fermarlo premi il tasto o chiamami.", f"Metronome at {bpm}{meter}. To stop it press the key or call me.")

    async def _diapason(self, arg: str) -> str:
        self._sound = None
        midi = parse_note(arg)
        if midi is None:
            return i18n.pick("Non ho capito che nota: dimmi per esempio «dammi il la» o «dammi il mi basso».", "I didn't catch the note: say for example \"give me an A\" or \"play a low E\".")
        f = freq_of(midi)
        self._sound_set(("tone", round(f, 2), 2.0))
        name = note_name(midi)
        if i18n.is_en():
            return f"Here's {'an' if name[0] in 'AEF' else 'a'} {name}."
        return f"Ecco il {name}."
