"""SAPERE-05 — la pratica d'inglese: Aria ascolta e parla in inglese solo durante la pratica (la lingua di Aria non cambia mai: il riconoscimento e la
voce ricevono la lingua frase per frase); le frasi della pratica non passano da comandi, riparazioni, memoria o cronologia; l'uscita («stop
practice») porta le correzioni (solo pezzi detti davvero), «stop» da solo chiude in silenzio; un momento delicato torna all'italiano col testo
fisso; se il riconoscimento non sa l'inglese la pratica non si apre. Niente audio vero né modelli."""
import asyncio
import random

import numpy as np
import pytest

from aria import crisis, i18n, inglese, modes, stt as sttmod, tts as ttsmod
from aria.lingua import Line, accepts_lang, lang_of
from aria.router import Router
from aria.speech import num_words, speechify
from aria.textutil import is_stop_command, normalize
from tests.test_human_flow import Script, build_flow


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(inglese.Practice, "wait", 1.0)                 # (nelle prove non si aspettano 20 secondi la risposta)
    i18n.set_language("it")
    yield
    i18n.set_language("it")


# ---------------------------------------------------------------- finti: riconoscimento e voce che sanno la lingua frase per frase
class LangSTT:
    def __init__(self, lines):
        self.lines, self.langs = list(lines), []

    def can_hear(self, lang):
        return lang in ("it", "en")

    async def transcribe(self, pcm, sr=16000, lang=None):
        self.langs.append(lang)
        return self.lines.pop(0) if self.lines else ""


class LangTTS:
    voice = "lola"

    def __init__(self):
        self.said, self.warmed = [], []                                 # (testo detto, lingua)

    def can_speak(self, lang):
        return True

    async def warm_lang(self, lang):
        self.warmed.append(lang)

    async def synthesize(self, text, lang=None):
        self.said.append((text, lang))
        return np.zeros(160, dtype=np.int16), 16000


class SlowScript(Script):
    """Il chatbot finto, ma un po' lento: cosi' un riempitivo avrebbe il tempo di partire."""

    async def stream(self, messages, max_tokens=None):
        await asyncio.sleep(0.05)
        async for t in super().stream(messages, max_tokens):
            yield t


def flow(lines, replies, stt_cls=LangSTT, slow=False):
    a, hub, script, _tts, spk = build_flow(lines, replies, tool_results=[], turns=max(1, len(lines)))
    if slow:
        script = SlowScript(replies)
        a.router.llm_stream = lambda messages, max_tokens=None, temperature=None: script.stream(messages)
    stt, tts = stt_cls(lines), LangTTS()
    orig = a.router.factory
    a.router.factory = lambda stage, c: stt if stage == "stt" else tts if stage == "tts" else orig(stage, c)
    a.router._objs.clear()
    a._mode_rng = random.Random(0)
    return a, script, stt, tts


def spoken(tts, lang=None) -> str:
    return " ".join(" ".join(normalize(t).split()) for t, lg in tts.said if lg == lang)


def systems(script) -> list[str]:
    return [m[0]["content"] for m in script.calls if m and m[0]["role"] == "system"]


# ---------------------------------------------------------------- le frasi
@pytest.mark.parametrize("text,arg", [
    ("Facciamo pratica di inglese", None), ("facciamo pratica d'inglese", None), ("facciamo un po' di pratica con l'inglese", None),
    ("parliamo in inglese", None), ("parliamo inglese adesso", None), ("parlami in inglese", None), ("voglio esercitarmi con l'inglese", None),
    ("allenami in inglese", None), ("aiutami a migliorare il mio inglese", None), ("facciamo conversazione in inglese", None),
    ("parliamo in inglese di viaggi", "viaggi"), ("facciamo conversazione in inglese sul cinema", "cinema"), ("parliamo in inglese di qualcosa", None),
    ("facciamo pratica di inglese per principianti", "|principianti"), ("parliamo in inglese di viaggi per principianti", "viaggi|principianti"),
    ("facciamo pratica d'inglese livello intermedio", "|intermedio"),
])
def test_the_phrases_that_start_the_practice(text, arg):
    assert modes.start(text) == ("inglese", arg)


@pytest.mark.parametrize("text", ["come si dice gatto in inglese", "traduci in inglese buongiorno", "parli inglese?", "sai parlare inglese?",
                                  "quanto costa un corso di inglese", "ho l'esame di inglese domani", "che ore sono a Londra", "chiama la mamma"])
def test_other_phrases_about_english_do_not_start_it(text):
    assert modes.start(text) is None


def test_only_with_aria_in_italian(english):
    assert modes.start("let's practice english") is None and modes.start("facciamo pratica di inglese") is None


def test_topic_and_level():
    assert inglese.split_arg(None) == (None, None) and inglese.split_arg("viaggi") == ("viaggi", None)
    assert inglese.split_arg("|principianti") == (None, "beginner") and inglese.split_arg("cinema|avanzato") == ("cinema", "advanced")
    assert "beginner" in inglese.Practice(None, "beginner")._system() and "viaggi" in inglese.Practice("viaggi")._system()


@pytest.mark.parametrize("text", ["stop practice", "Stop the practice now.", "let's stop", "Can we finish here?", "I'm done", "We're done for today",
                                  "That's enough", "that's all for today", "enough English", "no more English", "back to Italian", "let's speak Italian",
                                  "in Italian, please", "Goodbye!", "bye bye", "basta inglese", "Basta English", "torniamo all'italiano", "ho finito",
                                  "OK, let's stop the lesson.", "end practice"])
def test_the_ways_to_end_it(text):
    assert inglese.is_end(text)


@pytest.mark.parametrize("text", ["Fine.", "I'm fine, thanks", "Italian", "I want to stop smoking", "stop", "basta", "fine", "I'm done with my homework",
                                  "I finished work at six", "Italian food is the best", "my teacher says goodbye to everyone", "the end of the film"])
def test_answers_that_only_look_like_an_ending(text):
    assert not inglese.is_end(text)


def test_stop_words_in_each_language():
    assert is_stop_command("stop", "en") and is_stop_command("basta") and is_stop_command("enough", "en")
    assert not is_stop_command("I like it", "en") and not is_stop_command("mi piace", "it")


# ---------------------------------------------------------------- la lingua frase per frase
def test_a_line_keeps_its_language():
    x = Line("Hello there.", "en")
    assert x == "Hello there." and x.lang == "en" and lang_of(x) == "en" and lang_of("Ciao.") is None
    assert lang_of(Line("Ciao.", "it")) is None                                  # (la lingua di Aria non e' «un'altra»)
    import copy
    assert copy.copy(x).lang == "en" and copy.deepcopy([x])[0].lang == "en"


def test_numbers_and_symbols_are_said_in_the_language_of_the_sentence(english):
    assert "tre" in speechify("Ho 3 gatti.", "it") and "three" in speechify("I have 3 cats.")
    i18n.set_language("it")
    assert "three" in speechify("I have 3 cats.", "en") and "tre" in speechify("Ho 3 gatti.")
    assert num_words(21, "en").replace("-", " ") == "twenty one" and num_words(21) == "ventuno"
    assert "dieci e mezza" in speechify("alle 10:30", "it") and "dieci" not in speechify("at 10:30", "en")


def test_crisis_words_are_found_in_english_while_aria_is_in_italian():
    assert crisis.level("I want to kill myself", "en") == "rischio"
    assert crisis.level("I want to kill myself") is None                        # (con le parole italiane non si troverebbe: per questo si passa la lingua)
    assert crisis.level("voglio morire") == "rischio"


def test_the_recogniser_hint_and_cleanup_follow_the_language():
    assert sttmod.prompt("en").startswith("A conversation in English") and sttmod.prompt().startswith("Conversazione in italiano")
    assert sttmod.clean_transcript("Thanks for watching!", "en") == "" and sttmod.clean_transcript("Thanks for watching!") != ""
    assert sttmod.clean_transcript("the the cat", "en") == "the cat"


async def test_the_router_passes_the_language_only_to_engines_that_take_it():
    class Old:                                                                    # un motore che la lingua non la sa (o quello finto di sempre)
        def __init__(self):
            self.calls = []

        async def transcribe(self, pcm, sr=16000):
            self.calls.append("t")
            return "ciao"

        async def synthesize(self, text):
            self.calls.append(text)
            return np.zeros(10, dtype=np.int16), 16000

    old, new_stt, new_tts = Old(), LangSTT(["hello"]), LangTTS()
    r = Router([{"name": "a", "stt": {"kind": "apple"}, "tts": {"kind": "say"}}], lambda st, c: old)
    assert await r.transcribe(np.zeros(10), 16000, lang="en") == "ciao" and await r.synthesize("Hi.", lang="en") is not None
    assert not await r.can_hear("en") and not await r.can_speak("en") and not accepts_lang(old.transcribe)
    r2 = Router([{"name": "b", "stt": {"kind": "apple"}, "tts": {"kind": "say"}}], lambda st, c: new_stt if st == "stt" else new_tts)
    assert await r2.transcribe(np.zeros(10), 16000, lang="en") == "hello" and new_stt.langs == ["en"]
    await r2.transcribe(np.zeros(10), 16000, lang="it")                          # la lingua di Aria: come sempre, senza lingua
    await r2.transcribe(np.zeros(10), 16000)
    assert new_stt.langs == ["en", None, None]
    await r2.synthesize("Hi.", lang="en")
    await r2.synthesize("Ciao.")
    assert new_tts.said == [("Hi.", "en"), ("Ciao.", None)]
    assert await r2.can_hear("en") and await r2.can_speak("en")
    await r2.warm("en")
    assert new_tts.warmed == ["en"]


def test_apple_listens_in_english_with_a_second_helper():
    a = sttmod.AppleSTT({})
    assert a.locale == "it-IT" and a.can_hear("en") and a._other("it") is None and a._other(None) is None
    en = a._other("en")
    assert en is a._other("en") and en.locale == "en-US" and en.lang == "en" and en.proc is None     # (si avvia solo quando serve)
    assert sttmod.AppleSTT({"locale": "it-IT"})._other("en").locale == "en-US"


def test_pocket_speaks_english_with_a_second_model_on_the_same_thread():
    p = ttsmod.PocketTTS({"voice": "lola"})
    assert p.language == "italian" and p.can_speak("en") and p._other("it") is None
    en = p._other("en")
    assert en is p._other("en") and en.language == "english" and en.voice == i18n.EN_DEFAULT_VOICE and en.pool is p.pool and en.model is None
    p.set_voice("vera")
    assert en.voice == "vera" and ttsmod.PocketTTS({"voice": "jane"})._other("en").voice == "jane"


async def test_kokoro_say_and_whisper_server_take_the_language(monkeypatch):
    k = ttsmod.KokoroTTS({})
    seen = []

    class K:
        def create(self, text, voice, speed, lang):
            seen.append((voice, lang))
            return np.zeros(10, dtype=np.float32), 24000

    monkeypatch.setattr(k, "_load", lambda: K())
    await k.synthesize("Hello.", lang="en")
    await k.synthesize("Ciao.")
    assert seen == [("af_sarah", "en-us"), ("if_sara", "it")]
    args = []

    async def fake_exec(*a, **kw):
        args.append(a)
        raise RuntimeError("fermo qui")

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    for lang in ("en", None):
        with pytest.raises(RuntimeError):
            await ttsmod.MacSayTTS({}).synthesize("Hello.", lang=lang)
    assert args[0][2] == "Samantha" and args[1][2] == "Alice"
    o = sttmod.OpenAISTT({"base_url": "http://127.0.0.1:9"})
    sent = []

    class R:
        def raise_for_status(self):
            pass

        def json(self):
            return {"text": "hello"}

    async def post(url, files=None, data=None):
        sent.append(data)
        return R()

    monkeypatch.setattr(o.http, "post", post)
    assert await o.transcribe(np.zeros(10, dtype=np.int16), 16000, lang="en") == "hello"
    await o.transcribe(np.zeros(10, dtype=np.int16), 16000)
    assert sent[0]["language"] == "en" and sent[0]["prompt"].startswith("A conversation in English") and sent[1]["language"] == "it"
    assert sttmod.MLXWhisperSTT.can_hear(type("M", (), {"repo": "mlx-community/whisper-large-v3-turbo-q4"})(), "en")


# ---------------------------------------------------------------- la modalita' da sola
class Gen:
    def __init__(self, replies, mode=None):
        self.replies, self.calls, self.mode, self.done_at_call = list(replies), [], mode, []

    async def __call__(self, system, user, max_tokens, temperature):
        self.calls.append((system, user))
        if self.mode is not None:
            self.done_at_call.append(self.mode.done)
        return self.replies.pop(0) if self.replies else ""


def ctx(gen):
    return modes.Ctx(gen=gen, rng=random.Random(0))


async def test_a_conversation_then_the_corrections():
    p = inglese.Practice()
    g = Gen(["Nice! What film did you see?", "Aria: Sounds fun. *smiles* Who did you go with?\nLearner: my sister",
             "I go to the cinema => I went to the cinema\nwe was => we were\nI have saw => I saw"], p)
    intro, first = p.preface(), await p.open(ctx(g))
    assert lang_of(intro[0]) is None and "stop practice" in intro[0]                # (l'introduzione in italiano, subito)
    assert g.calls == [] and len(first) == 1 and first[0].lang == "en"              # (senza argomento: nessuna attesa del chatbot)
    out = await p.turn("I go to the cinema yesterday.", ctx(g))
    assert out == ["Nice! What film did you see?"] and out[0].lang == "en"
    assert "English conversation partner" in g.calls[0][0] and "Learner: I go to the cinema yesterday." in g.calls[0][1]
    out = await p.turn("Me and my sister we was happy", ctx(g))
    assert out == ["Sounds fun. Who did you go with?"]                          # (niente etichette, azioni o battute inventate dell'altro)
    out = await p.turn("stop practice", ctx(g))
    assert p.done and g.done_at_call[-1] is True                                 # (finita prima di chiedere: lo stop a meta' non la lascia aperta)
    assert "I go to the cinema yesterday." in g.calls[-1][1] and "stop practice" not in g.calls[-1][1]
    assert [str(x) for x in out] == ["Before we stop, a few things to polish.", 'You said: "I go to the cinema". Better: "I went to the cinema".',
                                     'You said: "we was". Better: "we were".', "Thanks for practising with me!", "Torniamo all'italiano."]
    assert all(x.lang == "en" for x in out[:-1]) and lang_of(out[-1]) is None    # («I have saw» non l'ha mai detto: non si corregge)


async def test_the_tutor_sees_only_the_last_exchanges():
    p = inglese.Practice()
    g = Gen([f"Reply number {i}. And you?" for i in range(30)])
    await p.open(ctx(g))
    for i in range(20):
        await p.turn(f"sentence {i} is here", ctx(g))
    last = g.calls[-1][1]
    assert "sentence 19 is here" in last and "sentence 11 is here" not in last and last.count("Learner:") == inglese.KEEP


@pytest.mark.parametrize("raw,expect", [
    ("NONE", "bravo"), ("", None), ("I think it was all fine", None), ("you were => you was", None),           # (mai una correzione di cose non dette)
    ("we was => we were\nwe was => we were", ["we was"]), ("I goed => I went", ["I goed"]), ('"I goed" -> "I went".', ["I goed"]),
])
async def test_corrections_must_quote_words_really_said(raw, expect):
    p = inglese.Practice()
    p.mine = ["Yesterday I goed home and we was tired"]
    out = [str(x) for x in await p._finish(ctx(Gen([raw])))]
    if expect is None:
        assert out == ["Thanks for practising with me!", "Torniamo all'italiano."]
    elif expect == "bravo":
        assert out[0].startswith("You did really well")
    else:
        assert [x.split('"')[1] for x in out if x.startswith("You said")] == expect


async def test_ending_without_speaking_asks_nothing():
    p = inglese.Practice()
    g = Gen(["x"])
    out = await p.turn("let's stop", ctx(g))
    assert g.calls == [] and [str(x) for x in out] == ["Thanks for practising with me!", "Torniamo all'italiano."]


async def test_a_reply_in_italian_or_no_reply_is_not_said():
    p = inglese.Practice()
    g = Gen(["Che bello! Cosa hai fatto di bello?", "", ""])
    await p.open(ctx(g))
    out = await p.turn("I went to the sea", ctx(g))
    assert out == [inglese.LOST] and not p.done
    out = await p.turn("I went to the sea", ctx(g))
    assert p.done and "chiudiamo la pratica" in out[0]
    assert p.mine == ["I went to the sea", "I went to the sea"]


async def test_a_topic_opens_with_the_chatbot():
    p = inglese.Practice("viaggi")
    g = Gen(["Hi! Let's talk about travel. Where did you go on your last trip?"])
    out = await p.open(ctx(g))
    assert "viaggi" in g.calls[0][0] and out == ["Hi! Let's talk about travel. Where did you go on your last trip?"] and out[0].lang == "en"


def test_the_reply_is_short_and_clean():
    long = " ".join(["This is a sentence with eight words in it."] * 8)
    assert len(inglese.tidy(long).split()) <= inglese.MAX_WORDS
    assert inglese.tidy('"Tutor: Great! (pause) What next?"') == "Great! What next?"
    assert inglese.looks_english("That's great! What did you do?") and not inglese.looks_english("Che bello, cosa hai fatto di bello?")


# ---------------------------------------------------------------- in una conversazione
async def test_practice_in_a_conversation_then_back_to_italian():
    lines = ["facciamo pratica di inglese", "I go to the cinema yesterday with my friend", "call my mom", "stop practice", "grazie"]
    a, script, stt, tts = flow(lines, ["Nice! What film did you see?", "Sure, tell me about your mom. Is she well?",
                                       "I go to the cinema => I went to the cinema"])
    await asyncio.wait_for(a.session(), 60)
    assert stt.langs == [None, "en", "en", "en", None]                           # l'inglese solo durante la pratica; subito dopo si ascolta di nuovo in italiano
    it, en = spoken(tts, None), spoken(tts, "en")
    assert "facciamo pratica di inglese" in it and "torniamo all italiano" in it
    assert "nice what film did you see" in en and "tell me about your mom" in en
    assert "you said i go to the cinema better i went to the cinema" in en and "thanks for practising with me" in en
    assert a.tools.seen == []                                                    # «call my mom» in pratica e' conversazione, non un ordine
    assert a._mode is None and tts.warmed == ["en"]
    users = [m["content"] for m in a.history if m["role"] == "user"]
    assert users[0] == "facciamo pratica di inglese" and not any("cinema" in u or "mom" in u for u in users)     # le frasi della pratica non vanno in cronologia
    assert "(Abbiamo fatto pratica di inglese a voce.)" in [m["content"] for m in a.history]
    assert sum("English conversation partner" in s for s in systems(script)) == 2 and any("check the spoken English" in s for s in systems(script))


async def test_without_an_english_recogniser_it_does_not_start():
    class ItalianOnly(LangSTT):
        def can_hear(self, lang):
            return lang == "it"

    a, script, stt, tts = flow(["facciamo pratica di inglese", "come stai"], ["Bene, grazie!"], stt_cls=ItalianOnly)
    await asyncio.wait_for(a.session(), 40)
    assert a._mode is None and stt.langs == [None, None] and "riconoscimento vocale che capisca anche l inglese" in spoken(tts)
    assert all(lg is None for _t, lg in tts.said)


async def test_stop_alone_closes_it_silently():
    a, script, stt, tts = flow(["facciamo pratica di inglese", "I like pizza", "stop", "ciao"], ["Me too! What pizza do you like?", "NONE"])
    await asyncio.wait_for(a.session(), 40)
    assert a._mode is None and stt.langs == [None, "en", "en"]                   # la conversazione finisce li' («ciao» non si sente)
    assert "thanks for practising" not in spoken(tts, "en") and len(script.calls) == 1


async def test_basta_said_in_english_ears_also_stops_it():
    a, script, stt, tts = flow(["facciamo pratica di inglese", "Basta."], [])
    await asyncio.wait_for(a.session(), 40)
    assert a._mode is None and script.calls == []


async def test_a_crisis_sentence_goes_back_to_italian_with_the_fixed_reply():
    a, script, stt, tts = flow(["facciamo pratica di inglese", "I want to kill myself", "non lo so"], ["Va bene, sono qui."])
    await asyncio.wait_for(a.session(), 40)
    assert a._mode is None and "grazie di avermelo detto" in spoken(tts, None) and "telefono amico" in spoken(tts, None)
    assert stt.langs == [None, "en", None] and a._crisis_seen


async def test_feeling_very_low_said_in_english_goes_back_to_italian_gently():
    a, script, stt, tts = flow(["facciamo pratica di inglese", "Nobody cares about me", "sono stanco di tutto"], ["Mi dispiace tanto. Sono qui con te."])
    await asyncio.wait_for(a.session(), 40)
    it = spoken(tts, None)
    assert a._mode is None and a._delicate and "lasciamo stare l inglese per adesso" in it and stt.langs == [None, "en", None]
    assert not any(lg == "en" for _t, lg in tts.said[2:])                       # (dopo, solo italiano)
    assert "Nobody cares about me" in [m["content"] for m in a.history if m["role"] == "user"]


async def test_an_unclear_sentence_is_asked_again_in_english():
    a, script, stt, tts = flow(["facciamo pratica di inglese", "?? !!", "I like music"], ["Great! What music do you like?"])
    await asyncio.wait_for(a.session(), 40)
    en = spoken(tts, "en")
    assert "sorry i didn t catch that" in en and "great what music do you like" in en and "scusa" not in spoken(tts, None)


async def test_a_new_conversation_reminds_it_in_italian_and_keeps_listening_in_english():
    a, script, stt, tts = flow(["facciamo pratica di inglese"], [])
    await asyncio.wait_for(a.session(), 40)
    assert a._mode is not None and a._mode.alive()
    from tests.test_conversation import utterance
    stt.lines = ["I am fine thank you", "let's stop"]
    a.mic.script = sum((utterance() for _ in range(3)), [])
    script.replies = ["Good to hear! What did you eat today?", "NONE"]
    await asyncio.wait_for(a.session(), 40)
    assert "stiamo facendo pratica d inglese" in spoken(tts, None)
    assert stt.langs[1:] == ["en", "en", None] and "you did really well" in spoken(tts, "en") and a._mode is None      # (e dopo, di nuovo in italiano)


async def test_no_italian_filler_before_an_english_reply(caplog):
    import logging
    from aria import conversation
    caplog.set_level(logging.INFO)
    a, script, stt, tts = flow(["raccontami qualcosa", "facciamo pratica di inglese", "I like music"], ["Certo, ecco una storia breve.", "Great! What music?"],
                               slow=True)
    a.t["filler_after_ms"] = 1
    a.router._obj(a.router.brains[0], "tts")                                      # (la voce in uso: i riempitivi sono quelli fatti con questa voce)
    a.fillers = [(f, np.zeros(160, dtype=np.int16), 16000, a._current_voice()) for f in conversation._fillers()]
    await asyncio.wait_for(a.session(), 40)
    msgs = [r.getMessage() for r in caplog.records]
    k = next(i for i, m in enumerate(msgs) if m.startswith("TU (en): I like music"))
    assert any(m.startswith("(riempitivo") for m in msgs[:k])                    # nella chiacchierata in italiano il riempitivo c'e' (il chatbot e' lento)…
    assert not any(m.startswith("(riempitivo") for m in msgs[k:])                # …prima della risposta in inglese no
    assert ("Great! What music?", "en") in tts.said


async def test_english_lines_are_not_checked_by_the_italian_listener():
    a, script, stt, tts = flow([], [])
    checked = []

    async def verify(spoken_text, pcm, sr):
        checked.append(spoken_text)
        return pcm, sr

    a._verify_voice = verify
    await a._tts(Line("Hello there, how are you doing today?", "en"))
    await a._tts("Ciao, come stai oggi pomeriggio?")
    assert checked == ["Ciao, come stai oggi pomeriggio?"]
    assert tts.said[0] == ("Hello there, how are you doing today?", "en") and tts.said[1][1] is None


# ---------------------------------------------------------------- l'ordine: prima l'italiano che suona, poi si prepara l'inglese
async def test_pocket_loads_the_english_voice_off_the_speaking_thread(monkeypatch):
    """Il modello inglese si carica in un filo a parte, mai nel filo della voce: le frasi italiane escono subito; finche' non e' pronto, l'inglese
    lo dice la voce di sempre; dopo, il modello inglese (sullo stesso filo della voce, una sintesi alla volta)."""
    import threading
    from concurrent.futures import ThreadPoolExecutor

    class Pool(ThreadPoolExecutor):
        def __init__(self):
            super().__init__(max_workers=1)
            self.jobs = []

        def submit(self, fn, *args, **kw):
            self.jobs.append((getattr(fn, "__name__", "?"), getattr(getattr(fn, "__self__", None), "language", None), args))
            return super().submit(fn, *args, **kw)

    gate, loads = threading.Event(), []

    def fake_load(self):
        if self.model is None:
            loads.append((self.language, threading.current_thread().name))
            if self.language == "english":
                assert gate.wait(5)                                              # (il caricamento dura finche' la prova non lo lascia finire)
            self.model = object()
        self.ready = True
        return self.model

    def fake_run(self, text):
        return np.zeros(10, dtype=np.int16), 24000

    monkeypatch.setattr(ttsmod.PocketTTS, "_load", fake_load)
    monkeypatch.setattr(ttsmod.PocketTTS, "_run", fake_run)
    pool = Pool()
    try:
        p = ttsmod.PocketTTS({"voice": "lola"}, pool=pool)
        await p.synthesize("Ciao.")
        await p.synthesize("Hello.", lang="en")                                  # non ancora pronta: la dice la voce di sempre, e intanto si carica
        en = p.others["en"]
        assert not en.ready and en._loader is not None and p._start_loading(en) is en._loader       # (un caricamento solo)
        await p.synthesize("Ancora italiano.")                                   # il filo della voce non aspetta il modello inglese
        assert [(j[1], j[2][0]) for j in pool.jobs] == [("italian", "Ciao."), ("italian", "Hello."), ("italian", "Ancora italiano.")]
        gate.set()
        await asyncio.wait_for(p.warm_lang("en"), 5)
        assert en.ready and all(j[0] == "fake_run" for j in pool.jobs)            # mai un caricamento nel filo della voce
        assert ("english", "ThreadPoolExecutor") not in [(lg, th.split("-")[0]) for lg, th in loads]
        await p.synthesize("Hello again.", lang="en")
        assert (pool.jobs[-1][1], pool.jobs[-1][2][0]) == ("english", "Hello again.")
    finally:
        gate.set()
        pool.shutdown(wait=True)


async def test_the_english_voice_is_prepared_after_the_intro_has_gone_to_the_voice():
    class Watch(LangTTS):
        async def warm_lang(self, lang):
            self.warmed.append((lang, len(self.said)))

    a, script, stt, _t = flow(["facciamo pratica di inglese", "stop practice"], [])
    tts = Watch()
    a.router.factory = lambda stage, c: stt if stage == "stt" else tts
    a.router._objs.clear()
    await asyncio.wait_for(a.session(), 40)
    assert tts.warmed and tts.warmed[0][0] == "en" and tts.warmed[0][1] >= 1     # (prima la frase italiana alla voce, poi il modello inglese)
    assert " ".join(normalize(tts.said[0][0]).split()).startswith("va bene facciamo pratica")


async def test_the_italian_intro_starts_before_the_chatbot_writes_the_first_question():
    a, script, stt, tts = flow(["parliamo in inglese di viaggi", "stop practice"], ["Hi! Let's talk about travel. Where did you go last summer?"])
    orig, seen = a.router.llm_stream, []

    async def slow(messages, max_tokens=None, temperature=None):
        await asyncio.sleep(0.3)
        seen.append([t for t, _lg in tts.said])
        async for t in orig(messages, max_tokens=max_tokens, temperature=temperature):
            yield t

    a.router.llm_stream = slow
    await asyncio.wait_for(a.session(), 40)
    assert seen and seen[0] and " ".join(normalize(seen[0][0]).split()).startswith("va bene facciamo pratica")      # l'introduzione suonava gia' mentre il chatbot scriveva
    assert "where did you go last summer" in spoken(tts, "en")


def test_barge_in_listens_in_the_language_of_the_line_playing():
    a, script, stt, tts = flow([], [])
    intro, q = inglese.INTRO, Line("Hi! How was your day?", "en")
    a._said_now, a._handed, a._reply_lang = [intro, q], [intro], "en"
    assert a._playing_lang() is None                                             # suona ancora l'introduzione in italiano
    a._handed.append(q)
    assert a._playing_lang() == "en"
    a._reply_lang = None
    assert a._playing_lang() is None                                             # (una risposta in italiano: come sempre)
    a._reply_lang, a._cap_base = "en", None
    a.speaker = type("S", (), {"captions": [(0, 16000, intro), (16000, 48000, q)], "played_samples": 40000, "rate": 16000})()
    assert a._playing_lang() == "en"
    a.speaker.played_samples = 12000
    assert a._playing_lang() is None


async def test_the_barge_in_recogniser_is_prepared_too_but_only_with_the_speakers():
    a, script, stt, tts = flow([], [])

    class Bi:
        def __init__(self):
            self.warmed = []

        async def warm_lang(self, lang):
            self.warmed.append(lang)

    a._bi_stt = Bi()
    a.cfg["audio"]["barge_in"], a.cfg["audio"]["barge_in_words"] = False, True
    await a._warm_lang("en")
    assert a._bi_stt.warmed == ["en"] and tts.warmed == ["en"]
    a.cfg["audio"]["barge_in"] = True                                              # con le cuffie l'interruzione non riconosce parole: niente da preparare
    await a._warm_lang("en")
    assert a._bi_stt.warmed == ["en"] and tts.warmed == ["en", "en"]


async def test_a_sentence_starting_with_stop_is_english_not_a_command():
    a, script, stt, tts = flow(["facciamo pratica di inglese", "Stop smoking.", "stop practice"], ["Good idea! Why do you want to stop?", "NONE"])
    await asyncio.wait_for(a.session(), 40)
    assert "why do you want to stop" in spoken(tts, "en") and "you did really well" in spoken(tts, "en")
    assert stt.langs == [None, "en", "en"] and a._mode is None
    assert is_stop_command("stop smoking", "en") and not is_stop_command("stop smoking", "en", exact=True)
    assert is_stop_command("Stop.", "en", exact=True) and is_stop_command("basta cosi", exact=True) and not is_stop_command("basta poco", exact=True)


@pytest.mark.parametrize("text,lv", [
    ("I can't go on holiday this year", None), ("I can't go on a trip with you", None), ("we can't go on the bus", None),
    ("I can't go on like this", "giu"), ("I just can't go on anymore", "giu"), ("I cannot go on", "giu"),
])
def test_cant_go_on_is_low_only_when_it_is_about_life(text, lv):
    assert crisis.level(text, "en") == lv


async def test_italian_crisis_words_heard_during_the_practice_count_too():
    from aria.conversation import Aria
    assert Aria._crisis_both("I want to kill myself") == "rischio" and Aria._crisis_both("voglio morire") == "rischio"
    assert Aria._crisis_both("Nobody cares about me") == "giu" and Aria._crisis_both("I like pizza") is None
    a, script, stt, tts = flow(["facciamo pratica di inglese", "voglio morire"], [])
    await asyncio.wait_for(a.session(), 40)
    assert a._mode is None and "telefono amico" in spoken(tts, None) and a._crisis_seen


def test_a_sentence_left_half_way_follows_the_rules_of_its_language():
    from aria import dialog
    assert dialog.looks_unfinished_in("I went to the shop and", "en") and not dialog.looks_unfinished_in("I went to the shop.", "en")
    assert dialog.looks_unfinished_in("sono andato al negozio e", "it") and dialog.looks_unfinished("sono andato al negozio e")
