"""SAPERE-09: il metronomo, la nota di riferimento (DIAPASON) e l'accordatore. I suoni si provano con onde finte: niente altoparlanti, niente
microfono, niente Mac."""
import asyncio
import inspect
import re
import time

import numpy as np
import pytest

from aria import chains, intent, intent_en, intent_sapere, llmintent, modes, musicale
from aria.textutil import ToolCall
from aria.tools import MODEL_TOOLS, SPEAK_VERBATIM, Tools
from test_powers import make
from tests.test_conversation import QUIET, build, utterance
from tests.test_human_flow import Script

SR = 16000


def run(t, name, arg=""):
    return asyncio.run(t.run(ToolCall(name, arg)))


def string(freq, secs=1.5, sr=SR, decay=0.6, amp=8000):
    """Una corda finta: cinque armoniche che si spengono piano."""
    t = np.arange(int(sr * secs)) / sr
    x = sum(np.sin(2 * np.pi * freq * k * t + k) / k for k in range(1, 6)) * np.exp(-t * decay)
    return (x / np.abs(x).max() * amp).astype(np.int16)


def cents(f, ref):
    return 1200 * np.log2(f / ref)


# ================================================================================= i nomi
def test_the_new_tools_have_their_own_names_and_are_never_launched_by_the_chatbot():
    for name in musicale.MUSIC_TOOLS:
        assert name not in MODEL_TOOLS and name not in llmintent.ALLOWED and name not in chains.CHAIN_SAFE
    assert musicale.MUSIC_TOOLS <= SPEAK_VERBATIM
    builtin = set(re.findall(r'"([A-Z_]+)": self\._', inspect.getsource(Tools.run)))
    names = [n for k in Tools.__mro__ for n in (k.__dict__.get("TOOLS") or {})]
    assert len(names) == len(set(names)) and not set(names) & builtin            # (prima la nota si chiamava NOTA come «prendi nota»: avrebbe scritto un file)
    seen = {}
    for k in Tools.__mro__:
        for attr in k.__dict__:
            if not attr.startswith("__") and attr != "TOOLS":
                seen.setdefault(attr, []).append(k.__name__)
    assert {a: ks for a, ks in seen.items() if len(ks) > 1} == {}                # nessun metodo con lo stesso nome in due moduli (uno sparirebbe)


# ================================================================================= le note
@pytest.mark.parametrize("words,midi", [("la", 69), ("il la", 69), ("mi basso", 40), ("mi grave", 40), ("mi cantino", 64), ("fa diesis", 66),
                                        ("si bemolle", 70), ("do centrale", 60), ("la basso", 57), ("sol", 67), ("re", 62), ("la acuto", 81)])
def test_italian_notes(words, midi):
    assert musicale.parse_note(words) == midi


def test_english_notes(english):
    assert [musicale.parse_note(w) for w in ("A", "an A", "low E", "middle C", "B flat", "high E", "f sharp")] == [69, 69, 40, 60, 70, 64, 66]
    assert musicale.note_name(70) == "B flat"


def test_what_is_not_a_note():
    for w in ("ciao", "la mano", "lago", "", "il sale", "la nota"):
        assert musicale.parse_note(w) is None, w


def test_frequencies():
    assert musicale.freq_of(69) == 440.0
    assert abs(musicale.freq_of(40) - 82.41) < 0.01 and abs(musicale.freq_of(60) - 261.63) < 0.01


def test_the_reference_note_lasts_two_seconds_starts_soft_and_is_in_tune():
    pcm = musicale.render_note(440.0, SR)
    assert pcm.dtype == np.int16 and len(pcm) == 2 * SR
    assert 0.27 * 32767 < int(np.abs(pcm).max()) <= 0.3 * 32767                 # un volume tranquillo (l'attacco morbido toglie un pelo al picco)
    assert abs(int(pcm[0])) < 200 and abs(int(pcm[-1])) < 200                  # niente «clic» all'inizio e alla fine
    f0 = musicale.detect_pitch(pcm, SR)
    assert f0 is not None and abs(cents(f0, 440.0)) < 3


# ================================================================================= il metronomo: i clic
@pytest.mark.parametrize("bpm,sr", [(90, 16000), (77, 44100), (240, 24000), (30, 16000), (133, 48000)])
def test_the_clicks_fall_exactly_on_the_grid_across_chunks_with_the_accent_on_one(bpm, sr):
    period = sr * 60.0 / bpm
    parts, k = [], 0
    for _ in range(6):
        pcm, k = musicale.metro_chunk(bpm, 4, k, sr)
        assert abs(len(pcm) / sr - 2.0) <= 60.0 / bpm / 2 + 1e-9                # pezzi da circa due secondi, di battiti interi
        parts.append(pcm)
    x = np.concatenate(parts)
    assert len(x) == round(k * period)                                          # niente deriva: sei pezzi sono esattamente k battiti
    nz = np.flatnonzero(x)
    onsets = [int(nz[0])] + [int(b) for a_, b in zip(nz[:-1], nz[1:]) if b - a_ > 50]
    assert onsets == [round(j * period) + 1 for j in range(k)]                  # (il clic parte da sin(0) = 0: il primo campione sentito e' il dopo)
    peaks = [int(np.abs(x[o:o + int(0.03 * sr)]).max()) for o in onsets]
    assert all((p > 12000) == (j % 4 == 0) for j, p in enumerate(peaks)), peaks  # il primo della misura piu' forte


def test_without_a_meter_all_clicks_are_the_same():
    x, k = musicale.metro_chunk(120, 0, 0, SR)
    assert k == 4 and len(x) == 2 * SR
    peaks = [int(np.abs(x[round(j * SR / 2):round(j * SR / 2) + 480]).max()) for j in range(4)]
    assert max(peaks) - min(peaks) < 50 and max(peaks) < 12000


# ================================================================================= l'accordatore: la nota sentita
@pytest.mark.parametrize("freq", [82.41, 110.0, 146.83, 196.0, 246.94, 329.63, 440.0, 659.26])
def test_the_strings_of_a_guitar_and_a_violin_are_recognised(freq):
    f0 = musicale.detect_pitch(string(freq), SR)
    assert f0 is not None and abs(cents(f0, freq)) < 3, f0


@pytest.mark.parametrize("freq", [41.2, 55.0, 73.42, 98.0])
def test_the_bass_strings_give_the_right_note_even_an_octave_off(freq):
    f0 = musicale.detect_pitch(string(freq, secs=2.0), SR)
    assert f0 is not None
    want_near, _c = musicale.tuning(freq)
    near, c = musicale.tuning(f0)
    assert near % 12 == want_near % 12 and abs(c) <= 3                          # (si dice solo il nome della nota: l'ottava non conta)


def test_noise_silence_a_glide_a_flat_level_or_a_blip_are_not_notes():
    rng = np.random.default_rng(0)
    assert musicale.detect_pitch(rng.normal(0, 3000, SR * 2).astype(np.int16), SR) is None
    assert musicale.detect_pitch(np.zeros(SR * 2, dtype=np.int16), SR) is None
    assert musicale.detect_pitch(string(110.0, amp=60), SR) is None              # troppo piano
    t = np.arange(int(SR * 1.5)) / SR
    glide = (np.sin(2 * np.pi * (200 * t + 100 * t ** 2)) * 6000).astype(np.int16)     # da 200 a 500 Hz: una voce che parla, non una corda
    assert musicale.detect_pitch(glide, SR) is None
    flat = np.concatenate([np.zeros(4000), np.full(12000, 6000), np.zeros(8000)]).astype(np.int16)
    assert musicale.detect_pitch(flat, SR) is None                              # un livello fisso non ha un periodo
    assert musicale.detect_pitch(string(110.0, secs=0.1), SR) is None


def syllables(pitches, syl=0.2, gap=0.05, sr=SR):
    """Una voce finta: sillabe ferme ciascuna su una nota, con le pause in mezzo (come chi parla, anche monotono)."""
    out = []
    for f in pitches:
        t = np.arange(int(sr * syl)) / sr
        out.append(sum(np.sin(2 * np.pi * f * k * t) / k for k in (1, 2, 3, 4)) * 5000)
        out.append(np.zeros(int(sr * gap)))
    return np.concatenate(out).astype(np.int16)


def test_speech_even_monotone_is_not_a_note_but_a_held_note_is():
    assert musicale.detect_pitch(syllables([120, 135, 118, 150, 125, 110, 140]), SR) is None
    assert musicale.detect_pitch(syllables([120] * 8), SR) is None                     # monotona, ma a sillabe staccate
    assert musicale.detect_pitch(syllables([120], syl=0.4), SR) is None                # una vocale di 0,4 s: ancora poco
    f0 = musicale.detect_pitch(syllables([120], syl=0.7), SR)
    assert f0 is not None and abs(cents(f0, 120.0)) < 3                                # 0,7 s ferma: e' una nota


def test_a_long_sound_is_analysed_quickly():
    x = string(196.0, secs=12.0, decay=0.05)
    t0 = time.perf_counter()
    f0 = musicale.detect_pitch(x, SR)
    assert f0 is not None and abs(cents(f0, 196.0)) < 3
    assert time.perf_counter() - t0 < 1.5                                       # (si ferma dopo un paio di secondi di nota)


def test_what_the_tuner_says():
    assert musicale.say_tuning(440.0) == "È un La, perfetto."
    assert musicale.say_tuning(440 * 2 ** (-12 / 1200)) == "È un La, un po' calante: sali un pochino."
    assert musicale.say_tuning(440 * 2 ** (35 / 1200)) == "È un La, parecchio crescente: scendi ancora un po'."
    assert musicale.say_tuning(82.41) == "È un Mi, perfetto."
    assert musicale.say_tuning(108.0) == "È un La, parecchio calante: sali ancora un po'."
    assert musicale.tuning(466.16) == (70, 0)


def test_what_the_tuner_says_in_english(english):
    assert musicale.say_tuning(440.0) == "That's an A, spot on."
    assert musicale.say_tuning(246.94 * 2 ** (-25 / 1200)) == "That's a B, quite a bit flat: raise it a bit more."
    assert musicale.say_tuning(311.13) == "That's an E flat, spot on."
    assert musicale.say_tuning(196.0 * 2 ** (10 / 1200)) == "That's a G, a little sharp: lower it a touch."


def test_the_tuner_mode_says_the_note_and_gives_up_after_three_unclear_sounds():
    m = modes.Tuner()
    assert "suona una corda" in asyncio.run(m.open(None))[0]
    assert m.heard(110.0) == ["È un La, perfetto."]
    for _ in range(2):
        assert "Non ho sentito una nota chiara" in asyncio.run(m.turn("bla bla", None))[0]
    m.heard(110.0)                                                              # una nota sentita azzera il conto
    for _ in range(2):
        asyncio.run(m.turn("bla bla", None))
    assert not m.done
    assert "chiudo l'accordatore" in asyncio.run(m.turn("bla bla", None))[0] and m.done
    assert modes.Tuner.hears and modes.Tuner.answer


@pytest.mark.parametrize("text", ["accordatore", "apri l'accordatore", "accordiamo la chitarra", "aiutami ad accordare il basso", "accorda il mio ukulele"])
def test_tuner_starts(text):
    assert (modes.start(text) or ("",))[0] == "accordatore"


def test_tuner_starts_in_english(english):
    for text in ("tuner", "open the tuner", "guitar tuner", "tune my guitar", "help me tune the bass"):
        assert (modes.start(text) or ("",))[0] == "accordatore", text


def test_tuner_does_not_start_on_other_phrases():
    for text in ("l'accordatore è rotto", "dove ho messo l'accordatore", "sono d'accordo", "accordiamoci per domani", "ci accordiamo sul prezzo"):
        assert (modes.start(text) or ("",))[0] != "accordatore", text


# ================================================================================= gli strumenti
def test_the_metronome_tool(tmp_path):
    t, r = make(tmp_path)
    assert run(t, "METRONOMO", "start|90|") == "Metronomo a 90. Per fermarlo premi il tasto o chiamami."
    assert t.pop_sound() == ("metro", 90, 0) and t.pop_sound() is None          # una volta sola
    assert run(t, "METRONOMO", "start|120|3") == "Metronomo a 120, in tre. Per fermarlo premi il tasto o chiamami."
    assert t.pop_sound() == ("metro", 120, 3)
    assert run(t, "METRONOMO", "piu|") == "Va bene, 130." and t.pop_sound() == ("metro", 130, 3)
    assert run(t, "METRONOMO", "meno|") == "Va bene, 120."
    assert run(t, "METRONOMO", "riprendi|") == "Metronomo a 120, in tre. Per fermarlo premi il tasto o chiamami."
    assert run(t, "METRONOMO", "stop|") == "Metronomo fermo." and t.pop_sound() == ("metro_stop",)
    assert r.calls == []                                                        # il Mac non c'entra


def test_the_metronome_asks_the_tempo_understands_the_answer_and_checks_the_range(tmp_path):
    t, r = make(tmp_path)
    assert run(t, "METRONOMO", "piu|").startswith("Non c'è un metronomo da cambiare")
    assert run(t, "METRONOMO", "start||") == "@CHIEDI|METRONOMO||A quanti battiti al minuto? Per esempio 90."
    assert t.pop_sound() is None
    assert intent.merge_slot(ToolCall("METRONOMO", ""), "novanta.") == ToolCall("METRONOMO", "novanta")
    assert run(t, "METRONOMO", "novanta") == "Metronomo a 90. Per fermarlo premi il tasto o chiamami."
    assert run(t, "METRONOMO", "100 battiti al minuto").startswith("Metronomo a 100.")
    assert run(t, "METRONOMO", "centoventi battiti").startswith("Metronomo a 120.")
    assert run(t, "METRONOMO", "start|300|") == "Il metronomo va da 30 a 240 battiti al minuto."
    assert t.pop_sound() is None                                                # (la richiesta di prima non resta in giro)
    assert run(t, "METRONOMO", "start|20|").startswith("Il metronomo va da 30")
    assert run(t, "METRONOMO", "boh").startswith("@CHIEDI|METRONOMO||")


def test_the_metronome_tool_in_english(tmp_path, english):
    t, r = make(tmp_path)
    assert run(t, "METRONOMO", "start|90|4") == "Metronome at 90, in four. To stop it press the key or call me."
    assert run(t, "METRONOMO", "ninety") == "Metronome at 90, in four. To stop it press the key or call me."
    assert run(t, "METRONOMO", "piu|") == "All right, 100."
    assert run(t, "METRONOMO", "stop|") == "Metronome off."


def test_the_reference_note_tool(tmp_path):
    t, r = make(tmp_path)
    assert run(t, "DIAPASON", "la") == "Ecco il La." and t.pop_sound() == ("tone", 440.0, 2.0)
    assert run(t, "DIAPASON", "mi basso") == "Ecco il Mi." and t.pop_sound() == ("tone", 82.41, 2.0)
    assert run(t, "DIAPASON", "ciao").startswith("Non ho capito che nota") and t.pop_sound() is None
    run(t, "DIAPASON", "la")
    t._sound = (time.monotonic() - 9, t._sound[1])
    assert t.pop_sound() is None                                                # una richiesta di qualche secondo fa non suona piu'
    assert r.calls == [] and not list((tmp_path / "Aria").iterdir())            # (e non scrive niente: non e' «prendi nota»)


def test_the_reference_note_tool_in_english(tmp_path, english):
    t, r = make(tmp_path)
    assert run(t, "DIAPASON", "a") == "Here's an A."
    assert run(t, "DIAPASON", "low e") == "Here's an E." and t.pop_sound() == ("tone", 82.41, 2.0)
    assert run(t, "DIAPASON", "b flat") == "Here's a B flat."


# ================================================================================= le frasi
IT = [
    ("metronomo a 90", ToolCall("METRONOMO", "start|90|")),
    ("metti il metronomo a 120 in tre quarti", ToolCall("METRONOMO", "start|120|3")),
    ("metronomo a novanta", ToolCall("METRONOMO", "start|novanta|")),
    ("metti il metronomo", ToolCall("METRONOMO", "start||")),
    ("ferma il metronomo", ToolCall("METRONOMO", "stop|")),
    ("spegni il metronomo", ToolCall("METRONOMO", "stop|")),
    ("riprendi il metronomo", ToolCall("METRONOMO", "riprendi|")),
    ("metronomo più veloce", ToolCall("METRONOMO", "piu|")),
    ("metronomo un po' più lento", ToolCall("METRONOMO", "meno|")),
    ("dammi il la", ToolCall("DIAPASON", "la")),
    ("suonami il la", ToolCall("DIAPASON", "la")),
    ("dammi il mi basso", ToolCall("DIAPASON", "mi basso")),
    ("fammi sentire il la per accordare", ToolCall("DIAPASON", "la")),
    ("dammi un do", ToolCall("DIAPASON", "do")),
]
IT_NOT = ["cos'è un metronomo", "quanto costa un metronomo", "il metronomo è rotto", "dammi la mano", "suonami una canzone", "suona la chitarra",
          "dammi il latte", "mi dai il sale", "prendi nota: comprare il latte", "scrivi una nota", "metti la canzone la vie en rose"]


@pytest.mark.parametrize("text,call", IT)
def test_italian_phrases(text, call):
    assert intent.detect(text) == call


def test_other_italian_phrases_are_left_alone():
    for text in IT_NOT:
        c = intent.detect(text)
        assert c is None or c.name not in musicale.MUSIC_TOOLS, (text, c)
    c = intent.detect("prendi nota: comprare il latte")
    assert c is not None and c.name == "NOTA"                                   # «prendi nota» resta la nota nei file


EN = [
    ("metronome at 90", ToolCall("METRONOMO", "start|90|")),
    ("start a metronome at 120 in three", ToolCall("METRONOMO", "start|120|3")),
    ("turn off the metronome", ToolCall("METRONOMO", "stop|")),
    ("resume the metronome", ToolCall("METRONOMO", "riprendi|")),
    ("give me an A", ToolCall("DIAPASON", "a")),
    ("play a low E", ToolCall("DIAPASON", "low e")),
    ("give me a B flat", ToolCall("DIAPASON", "b flat")),
    ("play me an A to tune", ToolCall("DIAPASON", "a")),
]
EN_NOT = ["play a song", "give me a break", "give me an example", "what is a metronome", "play the a team", "play Adele", "my metronome is broken"]


@pytest.mark.parametrize("text,call", EN)
def test_english_phrases(english, text, call):
    assert intent_en.detect(text) == call


def test_other_english_phrases_are_left_alone(english):
    for text in EN_NOT:
        c = intent_en.detect(text)
        assert c is None or c.name not in musicale.MUSIC_TOOLS, (text, c)


def test_right_after_stopping_the_metronome_these_are_for_it():
    f = intent_sapere.metro_followup
    assert f("più veloce") == ToolCall("METRONOMO", "piu|") and f("un po' più veloce") == ToolCall("METRONOMO", "piu|") and f("accelera") == ToolCall("METRONOMO", "piu|")
    assert f("più lento") == ToolCall("METRONOMO", "meno|") and f("rallenta") == ToolCall("METRONOMO", "meno|")
    assert f("riprendi") == ToolCall("METRONOMO", "riprendi|") and f("vai") == ToolCall("METRONOMO", "riprendi|")
    assert f("a 100") == ToolCall("METRONOMO", "start|100|") and f("mettilo a 120") == ToolCall("METRONOMO", "start|120|")
    for text in ("che ore sono", "più veloce di me", "vai a dormire", "100 euro", "riprendi la musica"):
        assert f(text) is None, text


def test_the_follow_ups_on_the_corpora_are_only_tempos_in_range():
    from test_modes import _corpus
    from aria import i18n
    it, en = _corpus()
    hits = {s for s in it if intent_sapere.metro_followup(s) is not None}
    assert hits == {"30", "35", "45", "80", "81", "86", "90", "120", "144", "240"}, hits     # (e solo la prima frase dopo averlo fermato)
    i18n.set_language("en")
    try:
        assert {s for s in en if intent_sapere.metro_followup(s) is not None} == {"go on"}
    finally:
        i18n.set_language("it")
    assert intent_sapere.metro_followup("400") is None and intent_sapere.metro_followup("a 20") is None


def test_right_after_stopping_the_metronome_in_english(english):
    f = intent_sapere.metro_followup
    assert f("faster") == ToolCall("METRONOMO", "piu|") and f("slow down") == ToolCall("METRONOMO", "meno|")
    assert f("resume") == ToolCall("METRONOMO", "riprendi|") and f("make it 120") == ToolCall("METRONOMO", "start|120|")
    assert f("what time is it") is None


# ================================================================================= dentro la conversazione
def conv(tmp_path, lines, script=None):
    a, hub, llm, tts, spk, _t = build(script if script is not None else sum((utterance() for _ in range(4)), []), lines)
    chat = Script([])
    a.router.llm_stream = lambda messages, max_tokens=None, temperature=None: chat.stream(messages)
    a.memory.set_profile("name", "Mario")
    a.memory.set_profile("city", "Roma")
    t, r = make(tmp_path)
    t.generate = a._generate_text
    a.tools = t
    seen = []
    play = spk.play

    def logged(pcm, sr):
        seen.append((len(pcm), sr))
        play(pcm, sr)
    spk.play = logged
    return a, t, tts, spk, chat, seen


async def halt(a):
    task = a._metro_task
    a._metro_halt()
    if task is not None:
        await asyncio.wait_for(task, 3)


def stt_of(a):
    return a.router.objects("stt")[0]


async def test_the_metronome_plays_after_the_conversation_and_calling_her_stops_it(tmp_path):
    a, t, tts, spk, chat, seen = conv(tmp_path, ["metronomo a 90"])
    await asyncio.wait_for(a.session(), 40)
    assert tts.said[-2:] == ["Metronomo a novanta.", "Per fermarlo premi il tasto o chiamami."] and not chat.calls      # (la voce dice i numeri in parole)
    assert not a.in_session and a._metro_task is not None and not a._metro_task.done()
    await asyncio.sleep(0.05)
    sr = int(a.cfg["audio"]["output_rate"])
    assert (len(musicale.metro_chunk(90, 0, 0, sr)[0]), sr) in seen            # i clic suonano a conversazione finita
    stt_of(a).lines.append("più veloce")
    stops = spk.stopped
    await asyncio.wait_for(a.session(), 40)
    assert spk.stopped > stops                                                  # chiamarla ferma subito i clic in coda
    assert tts.said[-1] == "Va bene, cento." and not chat.calls                 # «più veloce» era per il metronomo: ne' la voce ne' il chatbot
    await asyncio.sleep(0.05)
    assert a._metro_task is not None and (len(musicale.metro_chunk(100, 0, 0, sr)[0]), sr) in seen
    await halt(a)
    assert a._metro_task is None


async def test_faster_is_for_the_metronome_only_right_after_it_was_stopped(tmp_path):
    a, t, tts, spk, chat, seen = conv(tmp_path, ["più veloce"])
    await asyncio.wait_for(a.session(), 40)
    assert t.metro_last is None and a._metro_task is None                       # nessun metronomo appena fermato: «più veloce» e' la voce, come prima


async def test_only_the_first_sentence_after_stopping_it_is_for_the_metronome(tmp_path):
    a, t, tts, spk, chat, seen = conv(tmp_path, ["che ore sono", "più veloce"])
    t.metro_last = {"bpm": 90, "beats": 0}
    a._metro_start(90, 0)
    await asyncio.sleep(0.01)
    await asyncio.wait_for(a.session(), 40)
    assert "Va bene, cento." not in tts.said and t.metro_last["bpm"] == 90 and a._metro_task is None    # «più veloce» era per la voce
    assert a._metro_was == 0.0


async def test_the_metronome_asks_the_tempo_and_starts_with_the_answer(tmp_path):
    a, t, tts, spk, chat, seen = conv(tmp_path, ["metti il metronomo", "novanta"])
    await asyncio.wait_for(a.session(), 40)
    assert "A quanti battiti al minuto? Per esempio novanta." in tts.said and "Metronomo a novanta." in tts.said
    assert a._metro_task is not None
    await halt(a)


async def test_stopping_the_metronome_by_voice_stops_it_for_good(tmp_path):
    for line in ("ferma il metronomo", "basta metronomo"):
        a, t, tts, spk, chat, seen = conv(tmp_path, [line, "più veloce"])
        t.metro_last = {"bpm": 90, "beats": 0}
        a._metro_start(90, 0)
        await asyncio.sleep(0.01)
        await asyncio.wait_for(a.session(), 40)
        assert a._metro_task is None and a._metro_next is None and a._metro_was == 0.0, line
        assert "Va bene, cento." not in tts.said                                # dopo lo stop «più veloce» non lo fa ripartire
        await asyncio.sleep(0.05)
        assert a._metro_task is None


async def test_english_stop_the_metronome_stops_it_for_good(tmp_path, english):
    a, t, tts, spk, chat, seen = conv(tmp_path, ["stop the metronome"])
    a._metro_start(90, 0)
    await asyncio.sleep(0.01)
    await asyncio.wait_for(a.session(), 40)
    assert a._metro_task is None and a._metro_next is None and a._metro_was == 0.0


async def test_the_key_only_stops_the_metronome_and_then_it_is_the_key_again(tmp_path):
    a, t, tts, spk, chat, seen = conv(tmp_path, [])
    a._metro_start(90, 0)
    await asyncio.sleep(0.01)
    a._wake_req = False
    a._on_command({"cmd": "wake"})
    assert a._metro_task is None and not a._wake_req and a._metro_was > 0       # niente conversazione: il tasto ha fermato il metronomo e basta
    a._on_command({"cmd": "wake"})
    assert a._wake_req


async def test_a_timer_announcement_stops_the_metronome(tmp_path):
    a, t, tts, spk, chat, seen = conv(tmp_path, [])
    a._metro_start(90, 0)
    await asyncio.sleep(0.01)
    await asyncio.wait_for(a._announce_now("Il timer è finito."), 10)
    assert a._metro_task is None and "Il timer è finito." in tts.said


async def test_the_metronome_keeps_half_a_second_queued_and_stops_by_itself(tmp_path, monkeypatch):
    monkeypatch.setattr(musicale, "METRO_MAX_S", 0.2)
    a, t, tts, spk, chat, seen = conv(tmp_path, [])
    spk.queued_samples = spk.played_samples = 0                                 # un altoparlante che dice quanto ha in coda (come quello vero)
    spk.rate = 16000
    a._metro_start(240, 0)
    task = a._metro_task
    await asyncio.wait_for(task, 3)
    assert task.done() and 2 <= len(seen) <= 8                                  # (in coda c'e' sempre poco: ripete presto, ma si ferma da solo)
    assert a._metro_halt() is False


async def test_the_reference_note_is_played_after_the_sentence(tmp_path):
    a, t, tts, spk, chat, seen = conv(tmp_path, ["dammi il la"])
    await asyncio.wait_for(a.session(), 40)
    sr = int(a.cfg["audio"]["output_rate"])
    assert "Ecco il La." in tts.said and not chat.calls
    assert (2 * sr, sr) in seen
    assert seen.index((2 * sr, sr)) >= 2                                        # dopo il suono d'inizio e la frase («Ecco il La.»), non sopra
    assert not a.in_session and len(tts.said) == 1                              # e poi la conversazione finisce: si accorda, non si parla
    assert a._metro_task is None


def tone_utterance(freq, secs=1.2, sr=SR):
    t = np.arange(int(sr * secs)) / sr
    x = sum(np.sin(2 * np.pi * freq * k * t) / k for k in (1, 2, 3))
    x = (x / np.abs(x).max() * 6000).astype(np.int16)
    return [x[i:i + 512] for i in range(0, len(x) - 511, 512)] + [QUIET] * 40


async def test_the_tuner_listens_to_the_sound_not_the_words_and_never_keeps_the_recording(tmp_path):
    a, t, tts, spk, chat, seen = conv(tmp_path, ["accordatore", "basta accordatore"], utterance() + tone_utterance(110.0) + utterance())
    heard, kept = [], []
    tr = a.router.transcribe

    async def transcribe(audio, sr):
        heard.append(len(audio))
        return await tr(audio, sr)
    a.router.transcribe = transcribe
    a._record_utterance = lambda audio, text: kept.append(text)
    await asyncio.wait_for(a.session(), 40)
    said = tts.said
    i_open = next(i for i, s in enumerate(said) if "suona una corda" in s)
    assert said.index("È un La, perfetto.") > i_open
    assert said[-1] == "È un La, perfetto." and a._mode is None                 # «basta accordatore» e' uno stop: chiude l'accordatore e la conversazione
    assert len(heard) == 2                                                      # la nota non e' passata dal riconoscimento vocale
    assert kept == ["accordatore"]                                              # e con l'accordatore aperto nessuna registrazione si tiene
    assert not chat.calls
