"""«Aria può parlare?» → «No, solo testo» (settings.json: "speaks": false; vedi aria/solotesto.py): impostazione, configurazione, comandi del backend,
nessun motore vocale, un turno intero con i finti di test_conversation, tempo di lettura, avvisi, interruzioni, cambio voce, sottotitoli, prefetch."""
import asyncio
import datetime as dt
import json
import sys
import time
import types

import numpy as np
import pytest

from aria import config as cfgmod
from aria import main as aria_main
from aria import models as M
from aria import profiles as P
from aria import solotesto, tts as T
from aria import conversation as conv
from aria.audio import CHIME_TIMER, CHIME_WAKE, bubble
from aria.router import LOCAL_KINDS, Router
from aria.state import Hub, State
from test_conversation import FakeTTS, build, utterance
from test_language_setting import path          # noqa: F401  (la fixture: stt/disco/chatbot finti + una cartella con config.yaml)
from test_profiles import _cfg

IT_VOICE_MSG = "usa on (parla) oppure off (solo testo)"
EN_VOICE_MSG = "use on (she speaks) or off (text only)"


def _json(p):
    with open(P.settings_path(p), encoding="utf-8") as f:
        return json.load(f)


def _bytes(p):
    with open(P.settings_path(p), "rb") as f:
        return f.read()


def _brains(tmp_path, voices=(("pocket", "marco"), ("say", "Alice"), ("piper", "paola"))):
    """Una configurazione con piu' «cervelli», ognuno con la sua voce: serve a vedere che il solo testo le tocca tutte e ne conserva il nome."""
    llm = {"base_url": "http://127.0.0.1:11434/v1", "model": "gemma3:4b", "extra_body": {}}
    stt = {"kind": "mlx-whisper", "model": "mlx-community/whisper-large-v3-turbo-q4", "prompt": False}
    return _cfg(tmp_path, {"brains": [{"name": f"b{i}", "llm": dict(llm), "stt": dict(stt), "tts": {"kind": k, "voice": v}} for i, (k, v) in enumerate(voices)]})


# ============================================================================================ 1. l'impostazione
def test_by_default_aria_speaks_and_settings_json_does_not_even_need_the_key(tmp_path):
    p = _cfg(tmp_path)
    assert P.get_speaks(p) is True                                          # nessun settings.json
    P.save_settings(p, {"profile": "media"})
    assert P.get_speaks(p) is True and "speaks" not in _json(p)             # c'e' un settings.json ma non la chiave: parla
    assert "speaks" in P.PRESERVED_KEYS


def test_saying_no_writes_false_and_saying_yes_removes_the_key_leaving_the_rest(tmp_path):
    p = _cfg(tmp_path)
    P.save_settings(p, {"profile": "pesante", "wake_phrase": "ciao aria"})
    before = _json(p)
    P.set_speaks(p, False)
    assert _json(p)["speaks"] is False and P.get_speaks(p) is False
    assert {k: v for k, v in _json(p).items() if k != "speaks"} == before            # il resto resta com'era
    P.set_speaks(p, True)
    assert "speaks" not in _json(p) and P.get_speaks(p) is True and _json(p) == before


def test_the_choice_survives_version_powers_language_and_wake_phrase(tmp_path):
    p = _cfg(tmp_path)
    P.set_speaks(p, False)
    P.save_settings(p, {"profile": "leggera", "llm_model": None})           # cambio di versione (salva una scelta di modelli senza la chiave)
    assert P.get_speaks(p) is False and _json(p)["profile"] == "leggera"
    P.set_power(p, "music", False)                                          # poteri
    assert P.get_speaks(p) is False
    P.set_language(p, "en")                                                 # lingua
    assert P.get_speaks(p) is False
    P.set_wake_phrase(p, "ehi aria")                                        # frase di attivazione
    assert P.get_speaks(p) is False
    P.save_settings(p, {"profile": "pesante"})
    assert P.get_speaks(p) is False and _json(p)["wake_phrase"] == "ehi aria" and _json(p)["language"] == "en"


# ============================================================================================ 2. config.load
@pytest.mark.parametrize("natural", [False, True])
@pytest.mark.parametrize("profile", ["leggera", "media", "pesante", P.CUSTOM])
def test_text_only_turns_every_brain_voice_into_none_and_keeps_its_name(tmp_path, profile, natural):
    p = _brains(tmp_path)
    settings = {"profile": profile}
    if profile == P.CUSTOM:
        settings.update(stt_model="mlx-community/whisper-small-mlx-q4", llm_model="mlx:mlx-community/gemma-3-text-4b-it-4bit")
    P.save_settings(p, settings)
    if natural:
        P.set_power(p, "voice_natural", True)
    speaking = cfgmod.load(p)
    assert "speaks" not in speaking and all(b["tts"]["kind"] != "none" for b in speaking["brains"])        # (controllo: acceso, le voci ci sono)
    P.set_speaks(p, False)
    cfg = cfgmod.load(p)
    assert cfg["speaks"] is False and len(cfg["brains"]) == 3
    assert [b["tts"]["kind"] for b in cfg["brains"]] == ["none"] * 3
    assert [b["tts"]["voice"] for b in cfg["brains"]] == ["marco", "Alice", "paola"] == [b["tts"]["voice"] for b in speaking["brains"]]
    assert cfg["profile"] == speaking["profile"]                            # il resto della scelta (versione, chatbot) non cambia
    assert [b["llm"] for b in cfg["brains"]] == [b["llm"] for b in speaking["brains"]]


def test_without_the_key_the_configuration_is_the_same_as_a_folder_that_never_had_it(tmp_path):
    p = _brains(tmp_path)
    clean = cfgmod.load(p)
    P.set_speaks(p, False)
    P.set_speaks(p, True)                                                   # torna com'era
    again = cfgmod.load(p)
    assert again == clean and "speaks" not in again
    assert [b["tts"]["kind"] for b in again["brains"]] == [b["tts"]["kind"] for b in clean["brains"]]


def test_in_english_the_text_only_voice_name_is_the_one_the_voice_had_before(tmp_path, english):
    p = _brains(tmp_path, voices=(("say", "Luca"), ("pocket", "marco")))
    P.set_language(p, "en")
    on = cfgmod.load(p)
    P.set_speaks(p, False)
    off = cfgmod.load(p)
    assert off["speaks"] is False and [b["tts"]["kind"] for b in off["brains"]] == ["none", "none"]
    assert [b["tts"]["voice"] for b in off["brains"]] == [b["tts"]["voice"] for b in on["brains"]]


# ============================================================================================ 3. models: comando e status
def test_speaks_set_accepts_on_off_in_any_case_and_refuses_anything_else(tmp_path):
    p = _cfg(tmp_path)
    assert M.speaks_set(p, "off") == {"ok": True, "speaks": False} and _json(p)["speaks"] is False
    assert M.speaks_set(p, " ON ") == {"ok": True, "speaks": True} and "speaks" not in _json(p)
    for bad in ("maybe", "", "si", None):
        r = M.speaks_set(p, bad)
        assert r == {"ok": False, "error": IT_VOICE_MSG}
    assert P.get_speaks(p) is True                                          # i rifiuti non scrivono niente


def test_speaks_set_error_is_in_english_when_aria_is_in_english(tmp_path, english):
    p = _cfg(tmp_path)
    M.language_set(p, "en")
    assert M.speaks_set(p, "perhaps") == {"ok": False, "error": EN_VOICE_MSG}


def test_the_speaks_command_prints_json_and_exits_1_only_on_a_wrong_value(tmp_path, capsys):
    p = _cfg(tmp_path)

    def run(*args):
        code = M.main(["speaks", *args, "--config", p])
        return code, json.loads(capsys.readouterr().out)
    assert run() == (0, {"ok": True, "speaks": True})
    assert run("status") == (0, {"ok": True, "speaks": True})
    assert run("off") == (0, {"ok": True, "speaks": False})
    assert run("status") == (0, {"ok": True, "speaks": False}) and _json(p)["speaks"] is False
    assert run("on") == (0, {"ok": True, "speaks": True}) and "speaks" not in _json(p)
    assert run("forse") == (1, {"ok": False, "error": IT_VOICE_MSG})
    assert P.get_speaks(p) is True
    M.language_set(p, "en")
    assert run("forse") == (1, {"ok": False, "error": EN_VOICE_MSG})


def test_status_reports_speaks_and_the_memory_of_the_voice(path):
    s = M.status(path, [])
    assert s["speaks"] is True and s["voice_gb"] == P.VOICE_GB == 0.5                       # di serie: Pocket TTS
    P.set_power(path, "voice_natural", True)
    assert M.status(path, [])["voice_gb"] == P.NATURAL_GB == 2.1                            # voce naturale
    P.set_power(path, "voice_natural_large", True)
    assert M.status(path, [])["voice_gb"] == 2.1                                            # (grande, ma con la versione media: non e' quella misurata)
    P.save_settings(path, {"profile": "pesante"})
    assert M.status(path, [])["voice_gb"] is None                                           # naturale grande + pesante: mai misurata
    P.set_power(path, "voice_natural", False)
    P.set_power(path, "voice_natural_large", False)
    P.set_power(path, "voice_zonos", True)
    assert M.status(path, [])["voice_gb"] is None                                           # zonos con pesante
    P.save_settings(path, {"profile": "media"})
    assert M.status(path, [])["voice_gb"] is None                                           # zonos con media
    P.save_settings(path, {"profile": "leggera"})
    assert M.status(path, [])["voice_gb"] == 0.5                                            # zonos con leggera: resta Pocket


def test_status_in_english_with_the_natural_voice_on_reports_the_standard_voice(path):
    P.set_power(path, "voice_natural", True)
    assert M.status(path, [])["voice_gb"] == 2.1
    M.language_set(path, "en")
    s = M.status(path, [])
    assert s["language"]["current"] == "en" and s["voice_gb"] == 0.5                        # in inglese parla sempre la voce di serie


def test_status_says_how_much_memory_the_text_only_mode_saves(path):
    on = {p["id"]: p for p in M.status(path, [])["profiles"]}
    P.set_speaks(path, False)
    s = M.status(path, [])
    off = {p["id"]: p for p in s["profiles"]}
    assert s["speaks"] is False and set(on) == set(off) >= {"leggera", "media", "pesante"}
    for pid in on:
        assert off[pid]["ram_gb"] < on[pid]["ram_gb"]
        assert on[pid]["ram_gb"] - off[pid]["ram_gb"] == pytest.approx(P.VOICE_GB, abs=0.051)       # (arrotondato a un decimale)
        assert off[pid]["measured"] is False                                                # senza la voce non e' piu' il numero misurato
    assert any(p["measured"] for p in on.values())                                          # (controllo: da accesa qualcuno lo era)
    P.set_speaks(path, True)
    assert {p["id"]: (p["ram_gb"], p["measured"]) for p in M.status(path, [])["profiles"]} == {k: (v["ram_gb"], v["measured"]) for k, v in on.items()}


# ============================================================================================ 4. nessun motore vocale
@pytest.fixture
def no_engines(monkeypatch):
    """Ogni costruttore di motori vocali lancia un errore: chi lo chiama, in solo testo, fa fallire la prova."""
    def boom(name):
        def f(*a, **k):
            raise AssertionError(f"{name} creato in solo testo")
        return f
    names = [n for n in vars(T) if n.endswith("TTS") and n != "SilentTTS" and isinstance(getattr(T, n), type)]
    assert {"PocketTTS", "AutoTTS", "ZonosTTS", "QwenTTS"} <= set(names)
    for n in names:
        monkeypatch.setattr(T, n, boom(n))
    return names


async def test_silent_tts_needs_no_engine_and_produces_empty_int16_audio(no_engines):
    s = T.make_tts({"kind": "none", "voice": "marco"})
    assert isinstance(s, T.SilentTTS) and s.voice == ""
    pcm, sr = await s.synthesize("Ciao a tutti.")
    assert isinstance(pcm, np.ndarray) and pcm.dtype == np.int16 and pcm.shape == (0,) and sr > 0
    assert s.can_speak("it") and s.can_speak("en") and s.can_speak("fr")
    assert s.set_voice("alba") is None and await s.warmup() is None and await s.warm_lang("en") is None
    for kind in ("pocket", "natural", "piper"):                              # (controllo: i finti che lanciano sono davvero in vigore)
        with pytest.raises(AssertionError):
            T.make_tts({"kind": kind})


async def test_the_router_of_a_text_only_configuration_never_builds_a_voice_engine_nor_pings_a_server(tmp_path, no_engines):
    p = _brains(tmp_path)
    P.set_speaks(p, False)
    cfg = cfgmod.load(p)
    pings = []
    import httpx
    http = httpx.AsyncClient(transport=httpx.MockTransport(lambda req: pings.append(str(req.url)) or httpx.Response(200, json={})))
    router = Router(cfg["brains"], lambda stage, c: T.make_tts(c) if stage == "tts" else types.SimpleNamespace(cfg=c), http=http)   # (solo la voce e' quella vera)
    pcm, sr = await router.synthesize("Ciao a tutti.")
    assert pcm.dtype == np.int16 and len(pcm) == 0
    assert await router.can_speak("it") and await router.can_speak("en")
    await router.warm("en")
    assert [type(o) for o in router.objects("tts")] == [T.SilentTTS]
    assert pings == [] and "none" in LOCAL_KINDS                # "none" e' locale: nessuna richiesta di salute
    await http.aclose()


# ============================================================================================ strumenti per i turni (finti di test_conversation)
@pytest.fixture
def text_build(monkeypatch):
    """`build` di test_conversation, ma con cfg["speaks"] = False PRIMA che il Conversation venga costruito, e senza aspettare davvero (tutto torna com'era a fine prova)."""
    real_load = build.__globals__["load"]

    def load_text(*a, **k):
        cfg = real_load(*a, **k)
        cfg["speaks"] = False
        cfg.setdefault("human", {})["read_chars_per_s"] = 1000
        return cfg
    monkeypatch.setitem(build.__globals__, "load", load_text)
    monkeypatch.setattr(solotesto, "MIN_S", 0.05)

    def make(script, stt_lines, **kw):
        out = build(script, stt_lines, **kw)
        out[0].t.update(first_turn_timeout_s=0.3, follow_up_timeout_s=0.3)
        out[5].now_fn = lambda: dt.datetime(2026, 12, 15, 12, 0)       # (a mezzogiorno: di notte la bollicina e la voce sono piu' basse)
        return out
    return make


class Clock:
    """Un orologio finto che si sposta a mano."""

    def __init__(self, t=100.0):
        self.t = t

    def __call__(self):
        return self.t


def _aria_texts(sub):
    out = []
    while not sub.empty():
        out.append(sub.get_nowait())
    return out


async def _turn(make, line, **kw):
    """Un turno intero: restituisce (aria, hub, llm, tts, spk, tools, messaggi dell'hub, frasi dette dalla risposta)."""
    a, hub, llm, tts, spk, tools = make(utterance(), [line], **kw)
    sub = hub.subscribe()
    said, real = [], a.respond

    async def spy():
        try:
            return await real()
        finally:
            said.append(list(a._said_now))
    a.respond = spy
    await asyncio.wait_for(a.session(), 20)
    return a, hub, llm, tts, spk, tools, _aria_texts(sub), said


def _is_subsequence(items, seq):
    it = iter(seq)
    return all(x in it for x in items)


# ============================================================================================ 5. un turno intero
async def test_a_text_only_turn_with_a_tool_shows_each_sentence_once_whole_and_in_order_and_never_calls_the_tts(text_build):
    a, hub, llm, tts, spk, tools, msgs, said = await _turn(text_build, "Hey Aria dimmi del tempo là fuori")
    shown = [m["text"] for m in msgs if m["type"] == "transcript" and m["role"] == "aria"]
    assert a.text_only is True and tts.said == []                                          # il finto TTS non si chiama mai
    assert tools.last.name == "METEO"
    assert len(said) == 1 and shown[:len(said[0])] == said[0]                              # una volta sola, intere, nell'ordine in cui le ha dette
    assert len(set(shown)) == len(shown)      # (dopo la risposta puo' venire una domanda della regia)
    assert shown[0] == "Vediamo."
    assert "Domani a Roma piove un po'. Prendi la giacca." in shown                        # (la frase dopo lo strumento, intera, non a pezzi)
    assert shown.index("Vediamo.") < shown.index("Domani a Roma piove un po'. Prendi la giacca.")
    assert all(m.get("final") is False and "id" not in m and "full" not in m for m in msgs if m["type"] == "transcript" and m["role"] == "aria")


async def test_a_text_only_turn_without_tool_shows_the_answer_and_walks_through_the_states(text_build):
    a, hub, llm, tts, spk, tools, msgs, said = await _turn(text_build, "Hey Aria dimmi una cosa")
    shown = [m["text"] for m in msgs if m["type"] == "transcript" and m["role"] == "aria"]
    assert tts.said == [] and len(said) == 1 and shown[:len(said[0])] == said[0] and len(set(shown)) == len(shown)
    assert said[0] == ["Ciao! Dimmi pure."] and " ".join(shown).count("Ciao!") == 1
    assert _is_subsequence(["thinking", "speaking", "listening", "idle"], hub.seen)
    assert hub.state == State.IDLE and not a.in_session


async def test_the_idle_message_carries_hold_only_in_text_only(text_build):
    a, hub, *_rest, msgs, said = await _turn(text_build, "Hey Aria dimmi del tempo là fuori")
    idle = [m for m in msgs if m["type"] == "state" and m["state"] == "idle"]
    assert len(idle) == 1 and isinstance(idle[0]["hold"], (int, float)) and idle[0]["hold"] >= 0
    assert not any("hold" in m for m in msgs if m["type"] == "state" and m["state"] != "idle")
    assert hub.hold is not None and hub.hold == a._read.left


async def test_without_text_only_the_tts_speaks_and_the_idle_message_has_no_hold():
    a, hub, llm, tts, spk, tools = build(utterance(), ["Hey Aria dimmi del tempo là fuori"])
    sub = hub.subscribe()
    await asyncio.wait_for(a.session(), 20)
    msgs = _aria_texts(sub)
    assert a.text_only is False and hub.hold is None and tts.said != []                    # (controllo: senza solo testo la voce parla)
    idle = [m for m in msgs if m["type"] == "state" and m["state"] == "idle"]
    assert idle and all("hold" not in m for m in idle)


def test_the_hub_adds_hold_to_idle_only_when_somebody_gave_it_a_reader():
    hub = Hub()
    sub = hub.subscribe()
    hub.set_state(State.SPEAKING)
    hub.set_state(State.IDLE)
    assert _aria_texts(sub) == [{"type": "state", "state": "speaking"}, {"type": "state", "state": "idle"}]
    hub.hold = lambda: -3.0
    hub.set_state(State.SPEAKING)
    hub.set_state(State.IDLE)
    assert _aria_texts(sub)[-1] == {"type": "state", "state": "idle", "hold": 0.0}          # mai negativo
    hub.hold = lambda: 4.26
    hub.set_state(State.LISTENING)
    hub.set_state(State.IDLE)
    assert _aria_texts(sub)[-1]["hold"] == 4.3


# ============================================================================================ 6. il tempo di lettura
def test_read_clock_counts_seconds_in_a_queue_and_makes_room():
    clock = Clock(100.0)
    r = solotesto.ReadClock(cps=10, room=30, now=clock)
    assert r.cps == 10 and r.left() == 0.0 and r.index() == 0 and r.wait_for("abc") == 0.0       # niente da leggere
    assert r.seconds("x" * 50) == 5.0 and r.seconds("Sì.") == solotesto.MIN_S == 0.8          # anche un «Sì.» va visto
    r.add("x" * 50)
    assert r.items == [("x" * 50, 100.0, 105.0)] and r.left() == 5.0
    clock.t = 102.0
    assert r.left() == 3.0
    r.add("y" * 20)                                                                        # in fila dopo la prima, non da adesso
    assert r.items[1] == ("y" * 20, 105.0, 107.0) and r.left() == 5.0
    assert r.index() == 0
    assert r.wait_for("z" * 10) == pytest.approx((30 + 20 + 10 - 30) / 10)                 # 30 car. della prima non ancora letti + 20 + 10 - il posto
    clock.t = 105.0
    assert r.index() == 1 and r.left() == 2.0
    assert r.wait_for("z" * 10) == 0.0                                                     # restano 20 + 10 = 30: ci sta
    assert r.wait_for("z" * 11) == pytest.approx(0.1)                                      # un carattere in piu': aspetta quanto serve a leggerne uno
    clock.t = 107.0
    assert r.index() == 2 and r.left() == 0.0 and r.wait_for("z" * 900) == 0.0              # ha letto tutto: si mostra comunque (e il testo lungo va solo)
    r.reset()
    assert r.items == [] and r.left() == 0.0 and r.index() == 0


def test_read_clock_never_reads_slower_than_five_chars_a_second_and_has_sane_defaults():
    assert solotesto.ReadClock(cps=1).cps == 5.0 and solotesto.ReadClock(cps=0.2).cps == 5.0
    assert solotesto.ReadClock().cps == solotesto.CPS == 18.0 and solotesto.ReadClock(cps=0).cps == solotesto.CPS
    assert solotesto.ReadClock().room == solotesto.ROOM == (700 if sys.platform == "darwin" else 420)           # il Mac ha la schermatina grande
    assert solotesto.ReadClock(cps=1).seconds("x" * 50) == 10.0
    assert solotesto.on({"speaks": False}) is True
    assert solotesto.on({}) is False and solotesto.on({"speaks": True}) is False and solotesto.on({"speaks": None}) is False and solotesto.on({"speaks": 0}) is False


async def test_with_little_room_the_next_sentence_waits_until_the_previous_one_is_read(text_build):
    a, hub, llm, tts, spk, tools = text_build(utterance(), ["Hey Aria dimmi del tempo là fuori"])
    a._read.cps, a._read.room = 20.0, 40                                                   # «Vediamo.» (9 car.) = 0,45 s; la frase dopo (44) non ci sta con lei
    times, real = [], hub.transcript

    def spy(role, text, *args, **kw):
        if role == "aria":
            times.append((text, time.monotonic()))
        return real(role, text, *args, **kw)
    hub.transcript = spy
    await asyncio.wait_for(a.session(), 20)
    byt = dict(times)
    first, second = "Vediamo.", "Domani a Roma piove un po'. Prendi la giacca."
    assert byt[second] - byt[first] >= 0.40                                                # ha aspettato che si leggesse la prima
    assert tts.said == []


async def test_with_enough_room_the_next_sentence_does_not_wait(text_build):
    a, hub, llm, tts, spk, tools = text_build(utterance(), ["Hey Aria dimmi del tempo là fuori"])
    a._read.cps, a._read.room = 20.0, 420
    times, real = [], hub.transcript

    def spy(role, text, *args, **kw):
        if role == "aria":
            times.append((text, time.monotonic()))
        return real(role, text, *args, **kw)
    hub.transcript = spy
    await asyncio.wait_for(a.session(), 20)
    byt = dict(times)
    assert byt["Domani a Roma piove un po'. Prendi la giacca."] - byt["Vediamo."] < 0.30


async def test_the_stop_key_ends_the_wait_and_the_rest_of_the_answer_never_appears(text_build):
    a, hub, llm, tts, spk, tools = text_build(utterance(), ["Hey Aria dimmi del tempo là fuori"])
    a._read.cps, a._read.room = 5.0, 40                                                    # «Vediamo.» si legge in 1,8 s: lunga attesa prima del resto
    shown, real = [], hub.transcript
    loop = asyncio.get_running_loop()

    def spy(role, text, *args, **kw):
        if role == "aria":
            shown.append(text)
            loop.call_later(0.15, hub.dispatch_command, {"cmd": "stop"})                  # il tasto, un attimo dopo la prima frase
        return real(role, text, *args, **kw)
    hub.transcript = spy
    t0 = time.monotonic()
    await asyncio.wait_for(a.session(), 20)
    assert shown == ["Vediamo."]                                                           # il resto non compare
    assert time.monotonic() - t0 < 1.7                                                     # e non ha aspettato i 1,8 s della lettura
    assert a._read.items == [] and a._read.left() == 0.0                                   # il tasto = hai finito di leggere


# ============================================================================================ 7. quanto aspetta che tu parli
def test_listen_wait_grows_by_what_is_left_to_read_up_to_the_maximum(text_build):
    a, hub, *_ = text_build(utterance(), ["x"])
    a.t.update(first_turn_timeout_s=6.0, follow_up_timeout_s=8.0)
    clock = Clock(10.0)
    a._read.now, a._read.cps = clock, 10.0
    assert a._listen_wait(True) == 6.0 and a._listen_wait(False) == 8.0                    # nulla da leggere
    a._read.add("x" * 100)                                                                 # 10 s di lettura
    assert a._listen_wait(True) == pytest.approx(16.0) and a._listen_wait(False) == pytest.approx(18.0)
    clock.t = 14.0
    assert a._listen_wait(False) == pytest.approx(14.0)                                    # ne mancano 6
    clock.t = 10.0
    a._read.add("x" * 2000)                                                                # una lettura lunghissima: l'ascolto non si allunga all'infinito
    assert a._listen_wait(True) == pytest.approx(6.0 + solotesto.MAX_LISTEN_S) and a._listen_wait(False) == pytest.approx(8.0 + solotesto.MAX_LISTEN_S)


def test_listen_wait_is_untouched_when_aria_speaks():
    a, hub, *_ = build(utterance(), ["x"])
    a.t.update(first_turn_timeout_s=6.0, follow_up_timeout_s=8.0)
    a._read.add("x" * 1000)                                                                # (anche se per assurdo ci fosse qualcosa da leggere)
    assert a.text_only is False and a._listen_wait(True) == 6.0 and a._listen_wait(False) == 8.0


# ============================================================================================ 8. gli avvisi (timer scaduto...)
@pytest.fixture
def alert(text_build, monkeypatch):
    """Un'Aria in solo testo, a riposo, con le costanti degli avvisi accorciate; `rings` raccoglie le suonerie."""
    monkeypatch.setattr(solotesto, "ALERT_MIN_S", 0.9)
    monkeypatch.setattr(solotesto, "ALERT_GAP_S", 0.2)
    a, hub, llm, tts, spk, tools = text_build(utterance(), ["x"])
    rings = []
    a._play_chime = lambda freqs: rings.append(list(freqs))
    sub = hub.subscribe()
    return a, hub, tts, rings, sub


async def test_a_text_alert_is_shown_as_text_rings_the_timer_chime_three_times_and_stays_at_least_the_minimum(alert):
    a, hub, tts, rings, sub = alert
    t0 = time.monotonic()
    await asyncio.wait_for(a._announce_now("Il timer è scaduto. La pasta è pronta."), 10)
    dur = time.monotonic() - t0
    msgs = _aria_texts(sub)
    shown = [m["text"] for m in msgs if m["type"] == "transcript" and m["role"] == "aria"]
    assert " ".join(shown) == "Il timer è scaduto. La pasta è pronta." and tts.said == []
    assert rings == [CHIME_TIMER] * solotesto.ALERT_RINGS == [CHIME_TIMER] * 3
    assert dur >= solotesto.ALERT_MIN_S
    assert [m["state"] for m in msgs if m["type"] == "state"] == ["speaking", "idle"] and hub.state == State.IDLE
    assert hub.seen[-1] == "idle"


async def test_the_key_closes_a_text_alert_at_once(alert):
    a, hub, tts, rings, sub = alert
    loop = asyncio.get_running_loop()
    task = asyncio.ensure_future(a._announce_now("Il timer è scaduto."))
    await asyncio.sleep(0.15)
    loop.call_soon(hub.dispatch_command, {"cmd": "stop"})
    t0 = time.monotonic()
    await asyncio.wait_for(task, 5)
    assert time.monotonic() - t0 < 0.4 and time.monotonic() - t0 < solotesto.ALERT_MIN_S
    assert hub.state == State.IDLE and a._read.items == []
    assert len(rings) < solotesto.ALERT_RINGS or rings == [CHIME_TIMER] * 3                # (non importa quante: ha smesso quando il tasto l'ha chiuso)


async def test_a_conversation_that_starts_during_a_text_alert_keeps_its_own_state(alert):
    a, hub, tts, rings, sub = alert
    task = asyncio.ensure_future(a._announce_now("Il timer è scaduto."))
    await asyncio.sleep(0.15)
    assert hub.state == State.SPEAKING
    a.in_session = True                                                                    # «hey Aria»: comincia una conversazione
    hub.set_state(State.LISTENING)
    await asyncio.wait_for(task, 5)
    assert hub.state == State.LISTENING                                                    # l'avviso non rimette «idle» sopra la conversazione
    assert "idle" not in hub.seen


# ============================================================================================ 9. interruzione
def test_text_cut_point_restarts_from_the_first_sentence_not_yet_shown(text_build):
    a, hub, *_ = text_build(utterance(), ["x"])
    a._said_now = ["Uno.", "Due.", "Tre.", "Quattro."]
    assert a._text_cut_point() == 0 and a._cut_point() == (0, "")                          # non ne ha mostrata nessuna
    a._handed = ["Uno."]
    assert a._text_cut_point() == 1
    a._handed = ["Uno.", "Due."]
    assert a._text_cut_point() == 2 and a._cut_point() == (2, "")
    a._handed = ["Uno.", "Due.", "Tre.", "Quattro."]
    assert a._text_cut_point() == 4                                                        # ha mostrato tutto: un indice oltre la fine
    a._handed = ["Una frase che non e' di questa risposta."]
    assert a._text_cut_point() == 0


def test_text_cut_point_while_reading_goes_back_to_the_sentence_the_reader_was_at(text_build):
    a, hub, *_ = text_build(utterance(), ["x"])
    clock = Clock(100.0)
    a._read.now, a._read.cps = clock, 10.0
    a._said_now = ["Aa" * 5 + ".", "Bb" * 5 + ".", "Cc" * 5 + ".", "Dd" * 5 + "."]
    a._handed = list(a._said_now[:3])                                                      # tre mostrate, la quarta no
    for s in a._handed:
        a._read.add(s)                                                                     # 1,1 s ciascuna: finiscono a 101,1 - 102,2 - 103,3
    a._text_hold = True
    assert a._read.index() == 0 and a._text_cut_point() == 0                               # sta ancora sulla prima
    clock.t = 101.5
    assert a._read.index() == 1 and a._text_cut_point() == 1                               # sulla seconda
    clock.t = 102.5
    assert a._text_cut_point() == 2                                                        # sulla terza
    clock.t = 110.0
    assert a._text_cut_point() == 3                                                        # ha letto tutto: riparte dopo l'ultima mostrata
    a._text_hold = False
    clock.t = 101.5
    assert a._text_cut_point() == 3                                                        # (senza lettura lunga conta solo cosa e' stato mostrato)


# ============================================================================================ 10. cambio voce a richiesta
@pytest.fixture
def folder_on_disk(tmp_path):
    p = _cfg(tmp_path)
    P.set_speaks(p, False)
    P.set_power(p, "voice_natural", False)
    return p


async def _voice_request(make, folder, line):
    a, hub, llm, tts, spk, tools = make(utterance(), [line])
    a.cfg["_config_path"] = folder                                                         # (perche' una modifica a settings.json, se ci fosse, si veda)
    sub = hub.subscribe()
    await asyncio.wait_for(a.session(), 20)
    return a, tts, _aria_texts(sub)


async def test_asking_for_another_voice_in_text_only_gets_one_honest_sentence_and_changes_nothing(text_build, folder_on_disk):
    before = _bytes(folder_on_disk)
    a, tts, msgs = await _voice_request(text_build, folder_on_disk, "Hey Aria attiva la voce naturale")
    shown = [m["text"] for m in msgs if m["type"] == "transcript" and m["role"] == "aria"]
    assert len(shown) == 1 and "Impostazioni" in shown[0] and "Aria può parlare?" in shown[0] and "solo per iscritto" in shown[0]
    assert _bytes(folder_on_disk) == before and P.get_powers(folder_on_disk)["voice_natural"] is False
    assert tts.said == [] and a._preview is None


async def test_asking_for_another_voice_in_text_only_answers_in_english_too(text_build, folder_on_disk, english):
    before = _bytes(folder_on_disk)
    a, tts, msgs = await _voice_request(text_build, folder_on_disk, "Hey Aria switch to the natural voice")
    shown = [m["text"] for m in msgs if m["type"] == "transcript" and m["role"] == "aria"]
    assert len(shown) == 1 and "Settings" in shown[0] and "Can Aria speak?" in shown[0] and "in writing only" in shown[0]
    assert _bytes(folder_on_disk) == before and tts.said == []


async def test_the_voice_command_in_text_only_prepares_no_preview_and_no_fillers(text_build):
    a, hub, llm, tts, spk, tools = text_build(utterance(), ["x"])
    a.t["filler_after_ms"] = 200                                                           # (di fabbrica e' 0: senza questo la prova non proverebbe niente)
    hub.dispatch_command({"cmd": "voice", "name": "marco"})
    await asyncio.sleep(0.15)
    assert a._preview is None and a.fillers == [] and tts.said == [] and spk.played == []
    assert hub.info["voice"] == "marco"                                                    # (la scelta della voce resta registrata per quando tornera' a parlare)


async def test_the_voice_command_when_aria_speaks_does_prepare_fillers_and_a_preview():
    a, hub, llm, tts, spk, tools = build(utterance(), ["x"])
    a.t["filler_after_ms"] = 200
    hub.dispatch_command({"cmd": "voice", "name": "marco"})
    await asyncio.sleep(0.15)
    assert a._preview is not None and a.fillers != [] and tts.said != []                  # (controllo: le due prove sopra possono fallire)


# ============================================================================================ 11. sottotitoli a voce
def test_sync_captions_sends_the_whole_sentence_in_full_next_to_the_part_already_said():
    a, hub, *_ = build(utterance(), ["x"])
    text = "Domani a Roma piove un po' di più."
    a.speaker = types.SimpleNamespace(captions=[(0, 16000, text)], played_samples=4000, rate=16000)
    a._cap_sent = {}
    sub = hub.subscribe()
    a._sync_captions()
    assert _aria_texts(sub) == [{"type": "transcript", "role": "aria", "text": "Domani a Roma piove", "final": False, "id": 16000, "full": text}]
    a.speaker.played_samples = 16000                                                       # ha detto tutta la frase
    a._sync_captions()
    assert _aria_texts(sub) == [{"type": "transcript", "role": "aria", "text": text, "final": False, "id": 16000, "full": text}]
    a._sync_captions()
    assert _aria_texts(sub) == []                                                          # niente da ripetere


def test_hub_transcript_adds_id_and_full_only_when_asked():
    hub = Hub()
    sub = hub.subscribe()
    hub.transcript("aria", "Ciao.")
    hub.transcript("user", "Ehi", final=True)
    hub.transcript("aria", "Cia", final=False, sid=7, full="Ciao.")
    hub.transcript("aria", "Ciao.", full="Ciao.")
    assert _aria_texts(sub) == [
        {"type": "transcript", "role": "aria", "text": "Ciao.", "final": True},
        {"type": "transcript", "role": "user", "text": "Ehi", "final": True},
        {"type": "transcript", "role": "aria", "text": "Cia", "final": False, "id": 7, "full": "Ciao."},
        {"type": "transcript", "role": "aria", "text": "Ciao.", "final": True, "full": "Ciao."},
    ]


# ============================================================================================ 12. avvio: prefetch, voce salvata, «dimmi la voce»
@pytest.fixture
def prefetch_fakes(monkeypatch):
    """Nessun download: i costruttori di riconoscimento e voce di main.py sono finti che registrano."""
    calls = {"tts": [], "stt": [], "loaded": []}

    class Obj:
        def __init__(self, kind, c):
            self.kind, self.c = kind, c

        def _load(self):
            calls["loaded"].append(self.kind)

    monkeypatch.setattr(aria_main, "make_tts", lambda c: calls["tts"].append(c) or Obj("tts", c))
    monkeypatch.setattr(aria_main, "make_stt", lambda c: calls["stt"].append(c) or Obj("stt", c))
    import httpx
    monkeypatch.setattr(httpx, "get", lambda *a, **k: (_ for _ in ()).throw(AssertionError("rete")))
    return calls


def _prefetch_cfg(tmp_path, speaks):
    p = _brains(tmp_path, voices=(("pocket", "marco"),))
    P.set_speaks(p, speaks)
    cfg = cfgmod.load(p)
    for b in cfg["brains"]:
        b.pop("llm")                                                                       # (il chatbot si controlla in rete: qui non interessa)
    return cfg


def test_prefetch_with_the_voice_off_downloads_no_voice(tmp_path, prefetch_fakes, capsys):
    cfg = _prefetch_cfg(tmp_path, False)
    assert aria_main.prefetch(cfg) == 0
    out = capsys.readouterr().out
    assert prefetch_fakes["tts"] == [] and "voce: spenta" in out and "ERRORE" not in out and "Pocket" not in out
    assert len(prefetch_fakes["stt"]) == 1 and prefetch_fakes["loaded"] == ["stt"]          # (il riconoscimento invece si prepara)


def test_prefetch_with_the_voice_on_downloads_the_voice(tmp_path, prefetch_fakes, capsys):
    cfg = _prefetch_cfg(tmp_path, True)
    assert aria_main.prefetch(cfg) == 0
    out = capsys.readouterr().out
    assert len(prefetch_fakes["tts"]) == 1 and "Pocket TTS" in out and "voce: spenta" not in out          # (controllo: lo stesso finto scatta da accesa)


def test_restore_voice_keeps_the_name_of_a_text_only_brain_for_the_menu_and_does_not_rewrite_it(tmp_path):
    p = _brains(tmp_path, voices=(("pocket", "marco"),))
    P.set_speaks(p, False)
    cfg = cfgmod.load(p)
    hub = Hub()
    aria_main._restore_voice(cfg, hub)
    assert hub.info["voice"] == "marco" and cfg["brains"][0]["tts"]["kind"] == "none"
    with open(aria_main._voice_file(cfg), "w", encoding="utf-8") as f:                    # una voce scelta in passato dal menu
        f.write("luca")
    hub2 = Hub()
    aria_main._restore_voice(cfg, hub2)
    assert cfg["brains"][0]["tts"]["kind"] == "none" and cfg["brains"][0]["tts"]["voice"] == "marco"         # la configurazione solo testo non cambia
    assert hub2.info["voice"] == "luca"                                                    # il menu mostra la scelta salvata, che vale quando torna a parlare


async def test_the_voice_tool_in_text_only_is_honest_and_changes_no_speed(tmp_path):
    from aria.textutil import ToolCall
    from tests.test_powers import make
    t, _runner = make(tmp_path)
    t.cfg["data_dir"] = str(tmp_path / "dati")
    t.cfg["speaks"] = False
    out = await t.run(ToolCall("VOCE", "lento"))
    assert "solo per iscritto" in out and "Impostazioni" in out and "Aria può parlare?" in out
    assert t.voice_speed() == 1.0                                                          # niente e' cambiato
    t.cfg.pop("speaks")
    assert "solo per iscritto" not in await t.run(ToolCall("VOCE", "lento")) and t.voice_speed() < 1.0       # (controllo: parlando, la velocita' cambia)


# ============================================================================================ 13. la bollicina (il suono di chi scrive)
@pytest.fixture
def bubbles(monkeypatch):
    """Registra ogni bollicina chiesta dal Conversation: (istante, volume, altezza). Il suono vero si crea comunque."""
    seen = []

    def spy(sr=24000, vol=0.25, pitch=1.0):
        seen.append((time.monotonic(), vol, pitch))
        return bubble(sr, vol, pitch)
    monkeypatch.setattr(conv, "bubble", spy)
    return seen


def _watch_transcripts(hub):
    """Gli istanti in cui compaiono le frasi di Aria (il finto hub non ha un orologio suo)."""
    at, real = [], hub.transcript

    def spy(role, text, *args, **kw):
        if role == "aria":
            at.append((text, time.monotonic()))
        return real(role, text, *args, **kw)
    hub.transcript = spy
    return at


def test_bubble_lasts_90_ms_is_int16_peaks_at_the_volume_and_starts_and_ends_near_zero():
    for sr in (24000, 16000):
        for vol in (0.26, 0.10, 0.55):
            x = bubble(sr, vol, 1.0)
            assert x.dtype == np.int16 and len(x) == int(sr * 0.09)
            peak = int(np.abs(x.astype(np.int32)).max())
            assert abs(peak - vol * 32767) <= 2
            assert abs(int(x[0])) <= peak * 0.01 and abs(int(x[-1])) <= peak * 0.01 and np.abs(x[:2]).max() <= peak * 0.01       # niente «clic»
    low, high = bubble(24000, 0.25, 0.94), bubble(24000, 0.25, 1.12)
    assert not np.array_equal(low, high)                                                   # l'altezza cambia davvero il suono
    assert int(np.sum(np.diff(np.sign(high)) != 0)) > int(np.sum(np.diff(np.sign(low)) != 0))


async def test_in_a_text_only_turn_the_first_sentence_rings_loud_the_others_soft_never_early_and_never_the_same_pitch_twice(text_build, bubbles, monkeypatch):
    monkeypatch.setattr(solotesto, "BUBBLE_GAP_S", 0.0)                                    # (le frasi dei finti arrivano insieme al «din»: qui si prova l'altezza e il volume)
    a, hub, llm, tts, spk, tools = text_build(utterance(), ["Hey Aria dimmi del tempo là fuori"])
    at = _watch_transcripts(hub)
    await asyncio.wait_for(a.session(), 20)
    assert len(at) >= 3 and len(bubbles) == len(at)                                        # una bollicina per frase
    assert bubbles[0][1] == solotesto.BUBBLE_VOL and bubbles[1][1] == solotesto.BUBBLE_SOFT and bubbles[2][1] in (solotesto.BUBBLE_VOL, solotesto.BUBBLE_SOFT)
    assert bubbles[1][1] < bubbles[0][1]
    for (when, _v, _p), (_text, shown) in zip(bubbles, at):
        assert 0 <= shown - when < 0.05                                                    # suona quando la frase compare: non prima
    pitches = [p for _t, _v, p in bubbles]
    assert all(x != y for x, y in zip(pitches, pitches[1:])) and set(pitches) <= set(solotesto.BUBBLE_PITCHES)
    assert tts.said == [] and any(n > 0 for n in spk.played)


async def test_with_the_write_sound_power_off_no_bubble_but_the_sentences_still_appear(text_build, bubbles, monkeypatch):
    monkeypatch.setattr(solotesto, "BUBBLE_GAP_S", 0.0)
    a, hub, llm, tts, spk, tools = text_build(utterance(), ["Hey Aria dimmi del tempo là fuori"])
    a.cfg["powers"] = {"write_sound": False}
    at = _watch_transcripts(hub)
    await asyncio.wait_for(a.session(), 20)
    assert bubbles == [] and [t for t, _ in at][:2] == ["Vediamo.", "Domani a Roma piove un po'. Prendi la giacca."]
    a2, hub2, *_ = text_build(utterance(), ["Hey Aria dimmi del tempo là fuori"])          # (controllo: acceso di fabbrica, suona)
    await asyncio.wait_for(a2.session(), 20)
    assert len(bubbles) >= 2


async def test_when_aria_speaks_there_is_no_bubble(bubbles, monkeypatch):
    monkeypatch.setattr(solotesto, "BUBBLE_GAP_S", 0.0)
    a, hub, llm, tts, spk, tools = build(utterance(), ["Hey Aria dimmi del tempo là fuori"])
    await asyncio.wait_for(a.session(), 20)
    assert a.text_only is False and tts.said != [] and bubbles == []


def test_right_after_a_chime_there_is_no_bubble_so_the_greeting_makes_one_sound_only(text_build, bubbles, monkeypatch):
    monkeypatch.setattr(solotesto, "BUBBLE_GAP_S", 0.1)
    a, hub, *_ = text_build(utterance(), ["x"])
    a._sound_at = time.monotonic() - solotesto.BUBBLE_GAP_S - 0.05
    a._bubble(first=True)
    assert len(bubbles) == 1                                                               # (controllo: passato il tempo, suona)
    time.sleep(solotesto.BUBBLE_GAP_S + 0.02)
    a._play_chime(CHIME_WAKE)                                                              # il «din» di chi la chiama
    a._bubble(first=True)
    assert len(bubbles) == 1                                                               # subito dopo: niente
    a._bubble(first=False)                                                                 # (nemmeno le altre frasi, finche' il din e la bollicina sono troppo vicini)
    assert len(bubbles) == 1
    time.sleep(solotesto.BUBBLE_GAP_S + 0.02)
    a._bubble(first=False)
    assert len(bubbles) == 2 and bubbles[1][1] == solotesto.BUBBLE_SOFT


def test_two_sentences_that_arrive_together_make_one_bubble(text_build, bubbles):
    a, hub, *_ = text_build(utterance(), ["x"])
    a._sound_at = 0.0
    a._bubble(first=True)
    a._bubble(first=False)
    assert len(bubbles) == 1


@pytest.mark.parametrize("hour,pref,gain", [(12, 1.0, 1.0), (23, 1.0, 0.55), (3, 1.0, 0.55), (12, 0.5, 0.5), (23, 0.5, 0.275)])
def test_the_bubble_is_quieter_at_night_and_after_speak_softly_in_proportion(text_build, bubbles, hour, pref, gain):
    a, hub, *_ = text_build(utterance(), ["x"])
    a.tools.now_fn = lambda: dt.datetime(2026, 12, 15, hour, 0)
    a.tools._set_pref("voice_gain", pref)
    a._sound_at = 0.0
    a._bubble(first=True)
    assert bubbles[0][1] == pytest.approx(solotesto.BUBBLE_VOL * gain)
    a._sound_at = 0.0
    a._bubble(first=False)
    assert bubbles[1][1] == pytest.approx(solotesto.BUBBLE_SOFT * gain)


async def test_a_text_alert_rings_its_three_chimes_and_no_bubble(alert, bubbles):
    a, hub, tts, rings, sub = alert
    await asyncio.wait_for(a._announce_now("Il timer è scaduto. La pasta è pronta."), 10)
    assert rings == [CHIME_TIMER] * 3 and bubbles == []


async def test_if_the_speaker_fails_the_sentences_still_appear(text_build, bubbles, monkeypatch):
    monkeypatch.setattr(solotesto, "BUBBLE_GAP_S", 0.0)
    a, hub, llm, tts, spk, tools = text_build(utterance(), ["Hey Aria dimmi del tempo là fuori"])

    def broken(pcm, sr):
        raise OSError("nessuna uscita audio")
    spk.play = broken
    at = _watch_transcripts(hub)
    await asyncio.wait_for(a.session(), 20)
    assert len(bubbles) >= 2                                                               # (ci ha provato)
    assert [t for t, _ in at][:2] == ["Vediamo.", "Domani a Roma piove un po'. Prendi la giacca."]
    assert hub.state == State.IDLE
