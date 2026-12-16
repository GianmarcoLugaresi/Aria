"""0.5 — Più cose con una frase sola: routine (GIORNO-03), frasi tue (BASE-02), comandi doppi (GIORNO-04).

Le regole che contano: i passi partono SOLO se innocui (telefonare, scrivere, premere, la casa: mai da soli), un passo che chiede qualcosa ferma la catena
e la risposta la da' l'utente (mai un «sì» automatico), e una «e» dentro un orario, un elenco o un messaggio non spezza la frase."""
import asyncio
import datetime as dt
import json
import os
import time

import pytest

import intent_corpus as c1
import intent_corpus2 as c2
import intent_corpus3 as c3
import intent_corpus4 as c4
import intent_corpus5 as c5
import intent_corpus6 as c6
import intent_corpus7 as c7
import intent_corpus8 as c8
from aria import chains, confirm, i18n, intent
from aria.macos import Mac
from aria.macplus import SIDE_EFFECT_TOOLS, UNTRUSTED_TOOLS
from aria.textutil import ToolCall
from aria.tools import MODEL_TOOLS, SPEAK_VERBATIM
from test_powers import Runner
from tests.test_human_flow import build_flow

NIGHT = dt.datetime(2026, 12, 6, 23, 30)
MORNING = dt.datetime(2026, 12, 7, 7, 30)


def _d(t):
    return intent.detect(t, c2.FILES, screen_on=True)


# ---------------------------------------------------------------------------------------------- che cosa puo' partire da solo
def test_only_harmless_tools_can_run_inside_a_chain():
    assert chains.CHAIN_SAFE <= SPEAK_VERBATIM                                   # la risposta e' gia' una frase: niente chatbot in mezzo
    assert not chains.CHAIN_SAFE & (SIDE_EFFECT_TOOLS | UNTRUSTED_TOOLS | confirm.STRICT | {"SCHERMO", "NON_SO", "SCORCIATOIA", "SCORCIATOIA_OK"})
    assert chains.DOUBLE_SAFE <= chains.CHAIN_SAFE
    assert not chains.DOUBLE_SAFE & {"PROMEMORIA", "EVENTO", "NOTA", "LISTA", "MESSAGGIO", "SCRIVI", "TRADUCI"}     # testo libero: una «e» li' e' testo
    assert not {"CHIAMA", "MESSAGGIO", "STAMPA", "MANI", "MANI_OK"} & MODEL_TOOLS


# ---------------------------------------------------------------------------------------------- GIORNO-03: quando partono le routine
@pytest.mark.parametrize("text,hour,kind", [
    ("buonanotte", 23, "buonanotte"), ("Buonanotte Aria!", 22, "buonanotte"), ("ok, buonanotte", 1, "buonanotte"), ("vado a letto", 21, "buonanotte"),
    ("buonanotte", 15, None), ("buonanotte", 5, None), ("buonanotte a domani, e ricordami il dentista", 23, None),
    ("buongiorno", 7, "buongiorno"), ("Buongiorno Aria", 11, "buongiorno"), ("buongiorno", 13, None), ("buongiorno", 3, None),
    ("vado a letto tardi stasera", 23, None), ("che buongiorno oggi", 8, None),
])
def test_routines_start_only_on_the_bare_phrase_at_the_right_time(text, hour, kind):
    assert chains.routine_kind(text, dt.datetime(2026, 12, 6, hour, 5)) == kind


def test_english_routine_phrases(english):
    assert chains.routine_kind("Good night Aria", NIGHT) == "buonanotte"
    assert chains.routine_kind("I'm off to bed", NIGHT) == "buonanotte"
    assert chains.routine_kind("good morning", MORNING) == "buongiorno"
    assert chains.routine_kind("good night", dt.datetime(2026, 12, 6, 14, 0)) is None
    assert chains.routine_steps({}, "buonanotte")[-1] == "set the alarm"


def test_one_routine_per_night_even_across_midnight():
    assert chains.day_key("buonanotte", dt.datetime(2026, 12, 6, 23, 50)) == chains.day_key("buonanotte", dt.datetime(2026, 12, 7, 1, 30))
    assert chains.day_key("buonanotte", dt.datetime(2026, 12, 6, 23, 50)) != chains.day_key("buonanotte", dt.datetime(2026, 12, 7, 23, 50))


def test_routine_steps_come_from_settings_or_from_the_defaults():
    assert chains.routine_steps({}, "buonanotte") == ["ferma la musica", "abbassa il volume al 30", "metti la sveglia"]
    assert chains.routine_steps({}, "buongiorno") == ["fammi il briefing", "metti la musica"]
    assert chains.routine_steps({"routines": {"buonanotte": "spegni la musica; metti la sveglia alle 7"}}, "buonanotte") == ["spegni la musica", "metti la sveglia alle 7"]
    assert chains.routine_steps({"routines": {"buongiorno": []}}, "buongiorno") == []
    assert chains.routines_on({"routines": {"attive": True}}) and not chains.routines_on({"routines": {"attive": False}})


# ---------------------------------------------------------------------------------------------- BASE-02: le frasi tue
def test_your_own_phrase_matches_the_whole_sentence_only():
    cfg = {"frasi": {"serata film": ["abbassa il volume al 30", "apri Netflix"], "sì": ["metti la musica"], "si va": ["metti la musica"],
                     "stop": ["x"], "lascia stare": ["x"], "casa": ["x"]}}
    assert chains.macro_steps(cfg, "Serata film!") == ["abbassa il volume al 30", "apri Netflix"]
    assert chains.macro_steps(cfg, "Aria, serata film, per favore") == ["abbassa il volume al 30", "apri Netflix"]
    assert chains.macro_steps(cfg, "stasera serata film con Luca") is None
    for k in ("sì", "stop", "lascia stare", "casa"):                             # una parola sola, o un «sì»/«stop»/«lascia stare»: servono ad altro
        assert chains.macro_steps(cfg, k) is None, k
    assert not chains.macro_key_ok("va bene") and not chains.macro_key_ok("no grazie") and chains.macro_key_ok("serata film")


# ---------------------------------------------------------------------------------------------- GIORNO-04: dove si divide una frase
@pytest.mark.parametrize("text,want", [
    ("apri Safari e vai su GitHub", [("APRI_APP", "Safari"), ("APRI_APP", "~GitHub")]),
    ("metti un timer di 10 minuti e la musica", [("TIMER", "10 minuti"), ("MUSICA", "play")]),
    ("Aria, metti la musica e alza il volume", [("MUSICA", "play"), ("VOLUME", "up")]),
    ("ferma la musica e poi metti un timer di 5 minuti", [("MUSICA", "pause"), ("TIMER", "5 minuti")]),
    ("che ore sono e che tempo fa", [("ORA", "ora"), ("METEO", "oggi")]),
    ("apri Safari e vai su GitHub e metti la musica", [("APRI_APP", "Safari"), ("APRI_APP", "~GitHub"), ("MUSICA", "play")]),
])
def test_two_commands_in_one_sentence_are_split(text, want):
    got = chains.split_double(text, _d)
    assert got is not None and [(c.name, c.arg) for _s, c in got] == want


@pytest.mark.parametrize("text", [
    "metti la sveglia alle 7 e mezza", "metti un timer di un'ora e un quarto", "metti un timer di 10 minuti per la pasta e il sugo",
    "metti Simon e Garfunkel", "ricordami di comprare pane e latte e metti la musica", "aggiungi pane e latte alla lista della spesa",
    "scrivi a Luca che arrivo e metti la musica", "accendi la luce e metti la musica", "chiama la mamma e poi metti la musica",
    "sono andato al mare e ho mangiato il gelato", "apri Safari e Mail", "apri la cartella foto e video",
])
def test_an_and_inside_a_time_a_list_a_message_or_a_risky_command_does_not_split(text):
    assert chains.split_double(text, _d) is None


def test_no_corpus_sentence_is_split_and_no_chit_chat_either():
    """Il cancello: nessuna frase delle prove di sempre (comandi singoli e chiacchiera, anche con «Ehi Aria» o «per favore») viene divisa."""
    neg = list(c1.NEG) + [x for c in (c2.NEG2, c3.NEG3, c4.NEG4, c5.NEG5, c6.NEG6, c7.NEG7, c8.NEG8) for x in c]
    neg += json.load(open(os.path.join(os.path.dirname(__file__), "chat_sentences.json"), encoding="utf-8"))
    pos = [p[0] for p in c1.POS] + [t for c in (c2.POS2, c3.POS3, c4.POS4, c5.POS5, c6.POS6, c7.POS7, c8.POS8) for t, _tools, _p in c]
    wraps = (lambda p: p, lambda p: "Ehi Aria, " + p[0].lower() + p[1:], lambda p: p.rstrip("?.!") + " per favore")
    hits = [w(t) for t in neg + pos for w in wraps if chains.split_double(w(t), _d)]
    assert not hits, hits


def test_english_doubles_and_the_english_gate(english):
    got = chains.split_double("open Safari and go to GitHub", _d)
    assert [(c.name, c.arg) for _s, c in got] == [("APRI_APP", "Safari"), ("APRI_APP", "GitHub")]
    got = chains.split_double("set a timer for 10 minutes and play music", _d)
    assert [(c.name, c.arg) for _s, c in got] == [("TIMER", "10 minutes"), ("MUSICA", "play")]
    for t in ("set a timer for an hour and a half", "play Simon and Garfunkel", "remind me to buy bread and milk and play music", "I went to the beach and ate ice cream"):
        assert chains.split_double(t, _d) is None, t
    here = os.path.dirname(__file__)
    lines = [ln.strip() for ln in open(os.path.join(here, "negatives_en.txt"), encoding="utf-8") if ln.strip() and not ln.startswith("#")]
    lines += [ln.strip().split("|", 1)[1] for ln in open(os.path.join(here, "positives_en.txt"), encoding="utf-8") if "|" in ln and not ln.startswith("#")]
    assert not [t for t in lines if chains.split_double(t, _d)]


# ---------------------------------------------------------------------------------------------- nella conversazione
def _flow(lines, results, now, mac_replies=None, cfg=None):
    a, hub, script, tts, spk = build_flow(lines, [], tool_results=results)
    a.cfg.update(cfg or {})
    a.tools.now_fn = lambda: now
    a.tools.mac = Mac(runner=Runner(mac_replies or {}), platform="darwin")
    order = []
    run = a.tools.run

    async def spy(call):
        order.append((call.name, call.arg, len(tts.said)))
        return await run(call)
    a.tools.run = spy
    return a, script, tts, order


async def test_good_night_stops_the_music_lowers_the_volume_and_asks_for_the_alarm():
    a, script, tts, order = _flow(["buonanotte", "le sette", "buonanotte"],
                                  ["Ho messo in pausa.", "Volume al 30 per cento.", "Va bene, ti sveglio domani alle sette."], NIGHT,
                                  {"is running": (0, "true", ""), "output volume": (0, "70", "")}, {"routines": {"attive": True}})
    await asyncio.wait_for(a.session(), 40)
    assert [(n, x) for n, x, _k in order] == [("MUSICA", "pause"), ("VOLUME", "set:30"), ("TIMER", "sveglia alle sette")]
    assert "A che ora ti sveglio domani?" in tts.said                           # la sveglia la chiede (non se la inventa), poi aspetta la risposta
    assert not script.calls                                                     # niente chatbot
    assert a._said_goodbye and not a.in_session                                 # il secondo «buonanotte» (stessa notte) e' solo un saluto


async def test_good_night_with_the_alarm_already_set_and_nothing_playing_just_says_goodnight():
    a, script, tts, order = _flow(["buonanotte"], [], NIGHT, {"is running": (0, "false", ""), "output volume": (0, "20", "")}, {"routines": {"attive": True}})
    a.tools._live_timers = lambda: [(1, time.time() + 7.5 * 3600, "")]          # c'e' gia' una sveglia alle 7
    await asyncio.wait_for(a.session(), 40)
    assert order == []                                                          # niente pausa (Musica era chiusa: la aprirebbe), volume gia' basso (non lo alza)
    assert any(s.startswith("La sveglia c'è già") and "sette" in s for s in tts.said)
    assert a._said_goodbye and not a.in_session and not script.calls


async def test_a_morning_reminder_is_not_mistaken_for_the_alarm():
    a, script, tts, order = _flow(["buonanotte"], [], NIGHT, {"is running": (0, "false", ""), "output volume": (0, "20", "")}, {"routines": {"attive": True}})
    a.tools._live_timers = lambda: [(1, time.time() + 9.5 * 3600, "di comprare il latte")]   # «ricordami alle 9 di comprare il latte»
    await asyncio.wait_for(a.session(), 40)
    assert "A che ora ti sveglio domani?" in tts.said and not any(s.startswith("La sveglia c'è già") for s in tts.said)


async def test_good_night_routine_is_off_unless_switched_on_and_outside_its_hours():
    a, script, tts, order = _flow(["buonanotte"], [], NIGHT, {"is running": (0, "true", "")})                       # routine spente: un saluto e basta
    await asyncio.wait_for(a.session(), 40)
    assert order == [] and not any("sveglia" in s for s in tts.said)
    a, script, tts, order = _flow(["ciao come stai", "buonanotte"], [], dt.datetime(2026, 12, 6, 16, 0), {"is running": (0, "true", "")}, {"routines": {"attive": True}})
    await asyncio.wait_for(a.session(), 40)
    assert order == []


async def test_good_morning_gives_the_briefing_then_starts_the_music():
    brief = "Buongiorno, Mario! Oggi è lunedì sette dicembre. Non hai impegni in calendario."
    a, script, tts, order = _flow(["buongiorno"], [brief, "Ecco la musica."], MORNING, cfg={"routines": {"attive": True}})
    await asyncio.wait_for(a.session(), 40)
    assert [(n, x) for n, x, _k in order] == [("BRIEFING", ""), ("MUSICA", "play")]
    assert order[1][2] >= 3                                                     # la musica parte quando il briefing (tre frasi) e' gia' stato detto
    assert tts.said[:3] == ["Buongiorno, Mario!", "Oggi è lunedì sette dicembre.", "Non hai impegni in calendario."]
    assert not script.calls


async def test_two_commands_in_one_sentence_run_in_order_without_the_chatbot():
    a, script, tts, order = _flow(["apri Safari e vai su GitHub"], ["Apro Safari.", "Ecco GitHub."], NIGHT)
    await asyncio.wait_for(a.session(), 40)
    assert [(n, x) for n, x, _k in order] == [("APRI_APP", "Safari"), ("APRI_APP", "~GitHub")]
    assert "Apro Safari." in tts.said and "Ecco GitHub." in tts.said and not script.calls
    a, script, tts, order = _flow(["metti un timer di 10 minuti e la musica"], ["Timer impostato: dieci minuti.", "Ecco la musica."], NIGHT)
    await asyncio.wait_for(a.session(), 40)
    assert [(n, x) for n, x, _k in order] == [("TIMER", "10 minuti"), ("MUSICA", "play")]


async def test_your_phrase_never_runs_a_call_or_a_message_by_itself():
    cfg = {"frasi": {"serata film": ["abbassa il volume al 30", "chiama la mamma", "manda un messaggio a Luca che arrivo", "apri Netflix"]}}
    a, script, tts, order = _flow(["serata film"], ["Volume al 30 per cento.", "Apro Netflix."], NIGHT, {"output volume": (0, "80", "")}, cfg)
    await asyncio.wait_for(a.session(), 40)
    assert [(n, x) for n, x, _k in order] == [("VOLUME", "set:30"), ("APRI_APP", "Netflix")]
    said = " ".join(tts.said)                                                   # (la voce non legge le virgolette «»)
    assert "chiama la mamma non lo faccio in automatico" in said and "manda un messaggio a Luca che arrivo non lo faccio in automatico" in said
    assert a.pending_confirm is None


async def test_a_step_that_asks_stops_the_chain_and_never_gets_an_automatic_yes():
    cfg = {"frasi": {"pausa caffè": ["metti un timer", "metti la musica"], "festa subito": ["metti la musica", "alza il volume"]}}
    a, script, tts, order = _flow(["pausa caffè"], ["@CHIEDI|TIMER||Per quanto tempo, o a che ora?"], NIGHT, cfg=cfg)
    await asyncio.wait_for(a.session(), 40)
    assert [(n, x) for n, x, _k in order] == [("TIMER", "")]                    # la musica non parte: la catena si e' fermata alla domanda
    assert tts.said[-2:] == ["Mi fermo un attimo: metti la musica dimmelo dopo, se ti serve ancora.", "Per quanto tempo, o a che ora?"]
    a, script, tts, order = _flow(["festa subito"], ["@CONFERMA|SCORCIATOIA_OK|Festa|Avvio la scorciatoia «Festa»?"], NIGHT, cfg=cfg)
    await asyncio.wait_for(a.session(), 40)
    assert [n for n, _x, _k in order] == ["MUSICA"]                              # nessun *_OK: il «sì» lo deve dire l'utente
    assert tts.said[-1] == "Avvio la scorciatoia Festa?" and a.pending_confirm == ToolCall("SCORCIATOIA_OK", "Festa")


async def test_show_me_after_a_chain_opens_what_it_just_made():
    cfg = {"frasi": {"lista domani": ["aggiungi il pane alla lista della spesa"]}}
    a, script, tts, order = _flow(["lista domani"], ["Aggiunto il pane alla lista della spesa."], NIGHT, cfg=cfg)
    await asyncio.wait_for(a.session(), 40)
    assert order[0][0] == "LISTA" and a._made is not None and a._made[0] == "FILE"


async def test_english_good_night_and_double_command(english):
    a, script, tts, order = _flow(["good night", "seven"], ["Paused.", "Volume at 30 percent.", "Okay, I'll wake you tomorrow at seven."], NIGHT,
                                  {"is running": (0, "true", ""), "output volume": (0, "70", "")}, {"routines": {"attive": True}})
    await asyncio.wait_for(a.session(), 40)
    assert [(n, x) for n, x, _k in order] == [("MUSICA", "pause"), ("VOLUME", "set:30"), ("TIMER", "alarm at seven")]
    assert "What time should I wake you tomorrow?" in tts.said
    a, script, tts, order = _flow(["open Safari and go to GitHub"], ["Opening Safari.", "Here's GitHub."], NIGHT)
    await asyncio.wait_for(a.session(), 40)
    assert [(n, x) for n, x, _k in order] == [("APRI_APP", "Safari"), ("APRI_APP", "GitHub")]


def test_the_alarm_answer_becomes_a_morning_alarm():
    assert intent.merge_slot(ToolCall("TIMER", "sveglia"), "le sette") == ToolCall("TIMER", "sveglia alle sette")
    assert intent.merge_slot(ToolCall("TIMER", "sveglia"), "6:45") == ToolCall("TIMER", "sveglia alle 6:45")
    assert intent.merge_slot(ToolCall("TIMER", "sveglia"), "domani alle 8") == ToolCall("TIMER", "sveglia domani alle 8")
    assert intent.merge_slot(ToolCall("TIMER", ""), "dieci minuti") == ToolCall("TIMER", "dieci minuti")     # il timer di sempre: com'era
    i18n.set_language("en")
    try:
        assert intent.merge_slot(ToolCall("TIMER", "alarm"), "seven") == ToolCall("TIMER", "alarm at seven")
        assert intent.merge_slot(ToolCall("TIMER", "alarm"), "at 6:45") == ToolCall("TIMER", "alarm at 6:45")
    finally:
        i18n.set_language("it")
