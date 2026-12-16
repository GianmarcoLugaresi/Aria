"""Solo testo: Aria non parla, scrive (Impostazioni → «Aria può parlare?» → «No, solo testo»; in settings.json "speaks": false).

Con la voce spenta:
- nessun modello della voce viene creato, scaricato o caricato: al posto di Pocket TTS, della voce naturale e di ZONOS c'e' tts.SilentTTS. Misurato il
  16/12/2026 su un M2 Pro: 0,5 GB in meno con la voce di serie, 2,1 GB in meno con la voce naturale;
- ogni frase compare intera sulla schermatina appena il chatbot l'ha scritta, senza aspettare la sintesi, e Aria torna subito ad ascoltare;
- il testo resta finche' c'e' stato il tempo di leggerlo: lo conta ReadClock, qui sotto;
- una bollicina (audio.bubble) avverte che ha scritto qualcosa: la prima frase di una risposta si sente, le altre appena. Si spegne dalle Impostazioni.
Restano i suoni che non sono voce (timer, sveglie, il La, il metronomo, il «din» di quando ascolta).
"""
from __future__ import annotations

import sys
import time
from typing import Callable

CPS = 18.0                     # caratteri al secondo di chi legge con calma (~180 parole al minuto); si cambia con human.read_chars_per_s
# Quanti caratteri tiene la schermatina in solo testo: oltre, sparirebbero le prime frasi. Mac (Overlay.swift, writtenSizes): nelle prove ce ne stanno
# da 753 a 823; altrove c'e' ancora la schermatina piccola (overlay.html, body.textonly).
ROOM = 700 if sys.platform == "darwin" else 420
MIN_S = 0.8                    # anche un «Sì.» va visto
MAX_LISTEN_S = 25.0            # quanto si allunga al massimo l'ascolto dopo una risposta, per chi sta ancora leggendo
ALERT_MIN_S = 8.0              # un avviso (timer scaduto…) resta almeno cosi'
ALERT_RINGS = 3                # e suona tre volte: non c'e' una voce che lo dica a chi guarda altrove
ALERT_GAP_S = 2.0
BUBBLE_VOL, BUBBLE_SOFT = 0.26, 0.10                  # la bollicina della prima frase, e delle altre
BUBBLE_GAP_S = 0.35                                  # subito dopo un altro suono non si sente (frasi che arrivano insieme, il «din» del saluto)
BUBBLE_PITCHES = (1.0, 1.12, 0.94, 1.06)             # mai due uguali di fila


def on(cfg: dict) -> bool:
    """True se Aria risponde solo per iscritto."""
    return cfg.get("speaks") is False


class ReadClock:
    """Quanto manca perche' tu abbia letto quello che c'e' sulla schermatina. Ogni frase mostrata prende il suo tempo, in fila dopo le altre."""

    def __init__(self, cps: float | None = None, room: int = ROOM, now: Callable[[], float] = time.monotonic):
        self.cps = max(5.0, float(cps or CPS))
        self.room, self.now = room, now
        self.items: list[tuple[str, float, float]] = []                          # (frase, quando la comincia a leggere, quando l'ha letta)

    def reset(self) -> None:
        self.items.clear()

    def seconds(self, text: str) -> float:
        return max(MIN_S, len(text) / self.cps)

    def add(self, text: str) -> None:
        start = max(self.now(), self.items[-1][2] if self.items else 0.0)
        self.items.append((text, start, start + self.seconds(text)))

    def left(self) -> float:
        """Secondi che mancano alla fine della lettura (0 = hai letto tutto)."""
        return max(0.0, self.items[-1][2] - self.now()) if self.items else 0.0

    def wait_for(self, text: str) -> float:
        """Quanto aspettare prima di mostrare anche `text`: 0 se ci sta, altrimenti finche' si e' letto abbastanza da fargli posto."""
        t = self.now()
        unread = sum(len(s) * min(1.0, (end - t) / max(1e-6, end - start)) for s, start, end in self.items if end > t)
        return max(0.0, (unread + len(text) - self.room) / self.cps) if unread else 0.0

    def index(self) -> int:
        """A che frase e' arrivato chi legge: l'indice della prima non ancora letta tutta (la lunghezza, se ha letto tutto)."""
        t = self.now()
        return next((i for i, (_s, _a, end) in enumerate(self.items) if end > t), len(self.items))
