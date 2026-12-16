"""CONV-01 (Smart Turn decide se hai finito) e VOCE-06 (ascolto in diretta) nel ciclo d'ascolto della conversazione.
Spenti (di fabbrica) il ciclo e' quello di prima; accesi: chiusura dopo una breve pausa se hai finito, piu' attesa se stai pensando,
sempre ~250 ms di coda nell'audio; l'ascolto in diretta riceve tutta la frase (pre-ascolto compreso) e il suo testo vale solo per quell'audio."""
import asyncio

import numpy as np

from aria import profiles as P
from tests.test_conversation import LOUD, QUIET, build, utterance

FR = 512


class FakeJudge:
    """Al posto di Smart Turn: risponde come da copione (True = finito, False = sta pensando, None = errore)."""

    def __init__(self, *answers):
        self.answers, self.calls, self.last_ms = list(answers), [], 1.0

    def ready(self):
        return True

    def session_ready(self):
        return True

    def is_complete(self, audio):
        self.calls.append(len(audio))
        return self.answers.pop(0) if self.answers else None


def mic_left(a):
    return len(a.mic.script)


def end_frames(a):
    return max(1, round(a.t["end_silence_ms"] / 32))                     # il silenzio che chiude la frase di solito (750 ms -> 23 frame)


async def test_off_means_the_usual_silence_and_nothing_new_starts():
    a, *_ = build([LOUD] * 14 + [QUIET] * 40, [])
    assert a._turn_judge() is None and a._live_ear() is None              # di fabbrica: spenti
    audio = await a.listen(2.0)
    assert len(audio) == (14 + 8) * FR                                    # ~250 ms di coda, come sempre
    assert mic_left(a) == 40 - end_frames(a)                              # chiusa dopo il solito silenzio


async def test_finished_closes_after_the_short_pause():
    a, *_ = build([LOUD] * 14 + [QUIET] * 40, [])
    a._smart = judge = FakeJudge(True)
    audio = await a.listen(2.0)
    assert judge.calls == [(14 + 8) * FR]                                 # una sola domanda, alla pausa di 256 ms
    assert len(audio) == (14 + 8) * FR                                    # stessa coda di ~250 ms
    assert mic_left(a) == 40 - 8                                          # mezzo secondo prima del solito


async def test_thinking_waits_longer_and_still_keeps_a_short_tail():
    a, *_ = build([LOUD] * 14 + [QUIET] * 80, [])
    a._smart = judge = FakeJudge(False)
    audio = await a.listen(3.0)
    assert len(judge.calls) == 1
    assert mic_left(a) == 80 - 62                                         # ha aspettato 2 s di silenzio invece di 0,8
    assert len(audio) == (14 + 8) * FR                                    # ma la coda resta di ~250 ms (niente secondi di silenzio a Whisper)


async def test_speaking_again_after_a_thinking_pause_is_judged_again():
    a, *_ = build([LOUD] * 14 + [QUIET] * 20 + [LOUD] * 10 + [QUIET] * 40, [])
    a._smart = judge = FakeJudge(False, True)
    audio = await a.listen(3.0)
    assert len(judge.calls) == 2                                          # una per pausa
    assert len(audio) == (14 + 20 + 10 + 8) * FR                          # le due parti nella stessa frase
    assert mic_left(a) == 40 - 8


async def test_a_breath_during_the_wait_does_not_restart_it():
    a, *_ = build([LOUD] * 14 + [QUIET] * 30 + [LOUD] + [QUIET] * 80, [])
    a._smart = judge = FakeJudge(False, False)
    audio = await a.listen(4.0)
    assert len(judge.calls) == 1                                          # un respiro (un frame di voce) non fa rifare la domanda...
    assert mic_left(a) == (30 + 1 + 80) - 62                              # ...e non fa ripartire l'attesa: 2 s dal primo «sta pensando», respiro compreso
    assert len(audio) == (14 + 8) * FR                                    # coda ~250 ms dopo l'ultima voce vera, senza il respiro


async def test_an_error_or_a_slow_answer_keeps_the_usual_silence():
    a, *_ = build([LOUD] * 14 + [QUIET] * 40, [])
    a._smart = FakeJudge(None)
    audio = await a.listen(2.0)
    assert len(audio) == (14 + 8) * FR and mic_left(a) == 40 - end_frames(a)

    class Slow(FakeJudge):
        def is_complete(self, audio):
            import time
            time.sleep(0.5)                                               # oltre gli 0,3 s concessi
            return True

    a, *_ = build([LOUD] * 14 + [QUIET] * 40, [])
    a._smart = Slow()
    audio = await a.listen(2.0)
    assert len(audio) == (14 + 8) * FR and mic_left(a) == 40 - end_frames(a)


async def test_a_click_is_never_judged():
    a, *_ = build([LOUD] * 4 + [QUIET] * 30 + [LOUD] * 14 + [QUIET] * 40, [])
    a._smart = judge = FakeJudge(True)
    audio = await a.listen(3.0)
    assert judge.calls == [(14 + 8) * FR]                                 # il clic (128 ms) e' sotto il parlato minimo: nessuna domanda
    assert len(audio) == (14 + 8) * FR


class FakeLiveSTT:
    """Un riconoscimento con l'ascolto in diretta finto: registra cosa riceve e restituisce il testo dal vivo solo per lo stesso audio."""

    def __init__(self):
        self.begun, self.fed, self.finished, self.cancelled, self.used_live = [], 0, None, 0, 0

    def live_ready(self):
        return True

    def live_warm(self):
        pass

    def live_begin(self, frames=()):
        self.begun.append(len(frames))
        return True

    def live_feed(self, frame):
        self.fed += 1

    def live_cancel(self):
        self.cancelled += 1

    def live_finish(self, audio):
        self.finished = audio

    async def transcribe(self, pcm, sr=16000):
        if self.finished is not None and pcm is self.finished:
            self.used_live += 1
            self.finished = None
            return "che ore sono"
        return "frase sbagliata dal file"


def with_live(monkeypatch, script, lines=()):
    a, hub, llm, tts, spk, tools = build(script, list(lines))
    stt = FakeLiveSTT()
    a.router.factory = lambda stage, c: {"llm": llm, "stt": stt, "tts": tts}[stage]
    a.router._objs.clear()
    a.router._obj(a.router.brains[0], "stt")                              # (all'avvio vero lo crea il riscaldamento)
    a.cfg["_config_path"] = a.cfg.get("_config_path") or "/tmp/aria-test-config.yaml"
    monkeypatch.setattr(P, "get_powers", lambda path: {"live_listen": True})
    return a, stt, tts


async def test_live_listening_gets_the_whole_phrase_and_its_text_is_used(monkeypatch):
    a, stt, tts = with_live(monkeypatch, utterance())
    assert a._live_ear() is stt
    audio = await a.listen(2.0)
    assert stt.begun == [3]                                               # parte col pre-ascolto (i primi 96 ms di voce)
    assert stt.fed == 11 + end_frames(a)                                  # poi ogni frame, silenzio finale compreso
    assert stt.finished is audio                                          # e il testo vale per questo audio
    a2, stt2, tts2 = with_live(monkeypatch, utterance())
    await asyncio.wait_for(a2.session(), 20)
    assert stt2.used_live == 1 and any("ore" in s or ":" in s or "sono le" in s.lower() for s in tts2.said)


async def test_live_listening_is_cancelled_when_nothing_is_said_or_stop_is_pressed(monkeypatch):
    a, stt, _ = with_live(monkeypatch, [QUIET] * 80)
    assert await a.listen(1.0) is None
    assert stt.begun == [] and stt.finished is None

    a, stt, _ = with_live(monkeypatch, [LOUD] * 30)
    task = asyncio.create_task(a.listen(3.0))
    for _ in range(20):
        await asyncio.sleep(0)
    a._stop_evt.set()
    assert await task is None
    assert stt.begun == [3] and stt.cancelled == 1 and stt.finished is None


async def test_live_listening_stays_off_in_another_language(monkeypatch):
    a, stt, _ = with_live(monkeypatch, utterance())
    a._hear_lang = lambda: "en"                                           # la pratica d'inglese: si ascolta nell'altra lingua, col file intero
    assert a._live_ear() is None
