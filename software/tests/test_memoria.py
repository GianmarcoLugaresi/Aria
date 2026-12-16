"""Blocco 2 della 0.5: dove ho messo le cose (MEMO-01), compleanni (MEMO-02), diario (MEMO-03), «cosa ti avevo detto di…?» (MEMO-04),
modalita' privata (MEMO-06), come vuoi le risposte (MEMO-07), parole nuove (VOCE-08), «prima mi dicevi che…» (CONV-11).

La prova piu' importante e' in fondo: una conversazione intera in modalita' privata non cambia nemmeno un byte dei file di Aria, e nei log
non resta nessuna parola detta. Nessun test tocca il Mac (esecutore finto) ne' i dati veri (la Home e' una cartella temporanea)."""
import asyncio
import datetime as dt
import json
import logging
import os
import time

import pytest

from aria import intent_memo, privacy, stt
from aria.config import load
from aria.intent import detect
from aria.macos import Mac
from aria.memoria import MEMO_TOOLS, apply_aliases, said_when, spell, to_you
from aria.memory import DAY, ME, PARKING, Memory, content_words, item_key, next_occurrence
from aria.powers import ASK, PASS
from aria.textutil import ToolCall
from aria.tools import Tools
from tests.test_human_flow import build_flow
from tests.test_powers import Runner

NOW = dt.datetime(2026, 12, 6, 10, 0)                          # domenica 6 dicembre 2026, le dieci


@pytest.fixture(autouse=True)
def _clean_globals():
    """Le parole insegnate, le cose di cui si sa il posto e la memoria guardata dal filtro dei log sono globali: si ripuliscono dopo ogni prova."""
    yield
    stt.set_vocabulary([])
    intent_memo.KNOWN.clear()
    privacy.bind(None)


def mk(tmp_path, monkeypatch, mem=None, now=NOW):
    """Strumenti veri con la cartella di Aria nella Home finta, l'ora fissa e il Mac finto."""
    monkeypatch.setenv("HOME", str(tmp_path))
    cfg = load()
    cfg["workspace"] = str(tmp_path / "Aria")
    os.makedirs(cfg["workspace"], exist_ok=True)
    cfg["_config_path"] = str(tmp_path / "config.yaml")             # le preferenze finiscono in settings.json accanto (come nell'app)
    t = Tools(cfg, mem if mem is not None else Memory())
    t.now_fn = lambda: now
    t.mac = Mac(runner=Runner(), platform="darwin", app_dirs=(str(tmp_path / "Apps"),))
    return t


async def run(t, name, arg):
    return await t.run(ToolCall(name, arg))


# ============================================================================== la memoria
def test_item_key_treats_singular_plural_and_possessives_as_the_same_thing():
    assert item_key("le mie chiavi") == item_key("la chiave") == item_key("Chiavi")
    assert item_key("my keys") == item_key("the key")
    assert item_key("glasses") == item_key("the glass")
    assert item_key("gli occhiali da sole") != item_key("gli occhiali")
    assert content_words("Ho detto a Marco che il viaggio è saltato") == ["marco", "viaggio", "saltato"]


def test_next_birthday_counts_today_and_moves_feb_29_in_short_years():
    assert next_occurrence(12, 6, dt.date(2026, 12, 6)) == dt.date(2026, 12, 6)
    assert next_occurrence(12, 5, dt.date(2026, 12, 6)) == dt.date(2027, 12, 5)
    assert next_occurrence(2, 29, dt.date(2026, 12, 6)) == dt.date(2027, 2, 28)
    assert next_occurrence(2, 29, dt.date(2027, 12, 6)) == dt.date(2028, 2, 29)


def test_places_the_last_time_wins_and_a_shorter_name_finds_the_longer_one():
    m = Memory()
    m.set_place("le chiavi", "nel cassetto", "hai messo", now=1000.0)
    m.set_place("le mie chiavi", "sul tavolo", "hai lasciato", now=2000.0)
    assert m.find_place("la chiave") == ("le mie chiavi", "sul tavolo", "hai lasciato", 2000.0)
    m.set_place("gli occhiali da sole", "in macchina", "hai lasciato", now=3000.0)
    assert m.find_place("gli occhiali")[1] == "in macchina"
    assert m.find_place("il telefono") is None
    assert len(m.places()) == 2 and item_key("chiavi") in m.place_keys()


def test_birthdays_are_found_by_first_name_and_listed_by_how_soon():
    m = Memory()
    m.set_date("mio cugino Marco", 12, 8)
    m.set_date(ME, 12, 6, 1990)
    assert m.find_date("Marco") == ("mio cugino Marco", 12, 8, None)
    assert m.find_date(ME) == (ME, 12, 6, 1990)
    assert m.next_dates(7, dt.date(2026, 12, 6)) == [(ME, 12, 6, 1990, 0), ("mio cugino Marco", 12, 8, None, 2)]
    assert m.next_dates(1, dt.date(2026, 12, 6)) == [(ME, 12, 6, 1990, 0)]
    assert not m.set_date("Anna", 13, 1)                                        # un mese che non esiste


def test_the_said_log_is_searched_by_root_by_name_and_newest_first():
    m = Memory()
    now = time.time()
    assert not m.add_said("ciao", now=now)                                      # troppo corta per essere un racconto
    m.add_said("Sto organizzando un viaggio in Portogallo con Marco", now=now - 3 * DAY)
    m.add_said("Oggi ho cucinato la parmigiana per tutti", now=now - 2 * DAY)
    m.add_said("Marco mi ha detto che cambia lavoro a gennaio", now=now - DAY)
    assert [t for _, t in m.search_said("Marco")] == ["Marco mi ha detto che cambia lavoro a gennaio",
                                                      "Sto organizzando un viaggio in Portogallo con Marco"]
    assert [t for _, t in m.search_said("viaggi")] == ["Sto organizzando un viaggio in Portogallo con Marco"]    # per radice
    assert [t for _, t in m.search_said("il viaggio con Marco")] == ["Sto organizzando un viaggio in Portogallo con Marco"]   # tutte le parole
    assert len(m.search_said("parmigiana gennaio")) == 2                                                          # se no, almeno una
    assert [t for _, t in m.search_said("Marco", before=now - 2 * DAY)] == ["Sto organizzando un viaggio in Portogallo con Marco"]
    assert m.search_said("astronave") == []
    assert [t for _, t in m.said_between(now - 2.5 * DAY, now - 1.5 * DAY)] == ["Oggi ho cucinato la parmigiana per tutti"]
    assert m.said_count() == 3 and m.clear_said() == 3 and m.said_count() == 0


def test_the_said_log_keeps_one_year():
    m = Memory()
    now = time.time()
    m.add_said("Una frase di tanto tempo fa sul mare", now=now - 400 * DAY)
    m.add_said("Una frase di adesso sulla montagna", now=now)
    assert m.search_said("mare") == [] and m.said_count() == 1


def test_a_callback_needs_a_related_thing_said_days_ago_not_too_fresh_not_too_old_not_the_same():
    m = Memory()
    now = time.time()
    m.add_said("Sabato sono andato al concerto jazz di Marco al Blue Note", now=now - 2 * DAY)
    q = "Stasera ripenso ancora al concerto jazz di sabato"
    hit = m.callback(q, now=now)
    assert hit and "Blue Note" in hit[1]
    assert m.callback("Ho rivisto Marco al mare", now=now)                                    # un nome proprio vale doppio
    assert m.callback("Il concerto di ieri era noioso", now=now) is None                      # una parola sola in comune
    assert m.callback("Sabato sono andato al concerto jazz di Marco", now=now) is None        # quasi la stessa frase: non e' un richiamo
    assert m.callback(q, now=now - 2 * DAY + 3600) is None                                    # detta un'ora fa
    assert m.callback(q, now=now + 70 * DAY) is None                                          # troppo vecchia


def test_forget_where_i_put_removes_only_that_place_and_not_the_city():
    m = Memory()
    m.set_profile("city", "Roma")
    m.set_place("le chiavi", "nel cassetto", "hai messo")
    m.set_place("gli occhiali", "sul comodino", "hai messo")
    m.set_place("", "in via Garibaldi", "hai parcheggiato", key=PARKING)
    assert m.forget("dove ho messo le chiavi") == 1
    assert m.get_profile("city") == "Roma" and m.find_place("le chiavi") is None and m.find_place("gli occhiali")
    assert m.forget("dove ho parcheggiato") == 1 and m.find_place("", key=PARKING) is None


def test_forget_a_name_also_clears_what_was_said_about_it_and_the_birthday():
    m = Memory()
    m.add_fact("Marco è il mio collega di stanza")
    m.add_said("Marco mi ha prestato la bici per il weekend", now=time.time() - DAY)
    m.add_said("Ho comprato un libro di cucina giapponese", now=time.time() - DAY)
    m.set_date("Marco", 3, 8)
    m.set_date(ME, 4, 3)
    assert m.forget("Marco") == 3
    assert m.all_facts() == [] and m.said_count() == 1 and m.find_date("Marco") is None and m.find_date(ME)
    assert m.forget("il mio compleanno") == 1 and m.find_date(ME) is None


def test_forget_matches_whole_words_only():
    m = Memory()
    now = time.time() - DAY
    m.add_said("Da piccolo aveva sempre paura del buio", now=now)
    m.add_said("Mi piace tantissimo andare in montagna", now=now)
    m.add_said("Eva mi ha regalato un libro bellissimo", now=now)
    m.add_said("Sono allergico alle noci e alle mandorle", now=now)
    m.set_place("il telefono", "sul comodino", "hai lasciato")
    assert m.forget("Eva") == 1 and m.said_count() == 3                          # «aveva» resta
    assert m.forget("Pia") == 0 and m.said_count() == 3                          # «mi piace» resta
    assert m.forget("il tè") == 0 and m.find_place("il telefono")                # «il telefono» resta
    assert m.forget("quello che ti ho detto sulle noci") == 1 and m.said_count() == 2


def test_private_mode_blocks_every_writer_and_the_file_stays_byte_identical(tmp_path):
    path = tmp_path / "memoria.db"
    m = Memory(str(path))
    m.set_profile("name", "Mario")
    fid = m.add_fact("ha la visita dal dentista", importance=4, due=time.time() - DAY, kind="evento")
    m.add_fact("ha un cane che si chiama Fido", importance=4)
    m.set_private(True)
    before = path.read_bytes()
    m.set_profile("name", "Luca")
    m.set_profile("city", "Napoli")
    assert m.add_fact("gli piace il jazz") is None
    assert not m.add_said("Mi piace molto il jazz la domenica")
    assert not m.set_place("le chiavi", "nel cassetto", "hai messo")
    assert not m.set_date("Giulia", 3, 12)
    m.add_session("abbiamo parlato di jazz")
    m.mark_followed(fid)
    m.mark_asked("name")
    m.set_last_topic("Mi piace molto il jazz")
    assert m.relevant("cane") == ["ha un cane che si chiama Fido"]                # leggere si puo' (senza segnarsi «ricordato adesso»)
    assert path.read_bytes() == before
    assert Memory(str(path)).private                                              # l'interruttore resta anche dopo un riavvio
    assert m.profile() == {"name": "Mario"}                                       # (e non compare tra le cose che sa di te)
    m.set_private(False)
    assert not Memory(str(path)).private
    m.set_profile("city", "Napoli")
    assert m.get_profile("city") == "Napoli"


def test_export_has_everything_for_the_settings_page_and_the_backup():
    m = Memory()
    m.set_profile("name", "Mario")
    m.add_fact("ha un cane")
    m.set_place("le chiavi", "nel cassetto", "hai messo")
    m.set_date("Giulia", 3, 12)
    m.add_said("Mi piace molto il jazz la domenica")
    e = m.export()
    assert e["profile"] == {"name": "Mario"} and e["private"] is False
    assert [f["text"] for f in e["facts"]] == ["ha un cane"]
    assert e["places"][0]["item"] == "le chiavi" and e["dates"] == [{"who": "Giulia", "month": 3, "day": 12, "year": None}]
    assert [s["text"] for s in e["said"]] == ["Mi piace molto il jazz la domenica"]
    json.dumps(e)                                                                 # si salva cosi' com'e'


def test_the_log_filter_hides_words_and_errors_only_in_private_mode():
    class Mem:
        _priv = (0.0, True)
    privacy.bind(Mem())
    f = privacy.RedactFilter()
    rec = logging.LogRecord("aria", logging.INFO, __file__, 1, "TU (%.1fs): %s", (2.5, "mi chiamo Luca"), None)
    rec.exc_info = (ValueError, ValueError("Luca"), None)
    assert f.filter(rec) and rec.getMessage() == "TU (2.5s): (…)" and rec.exc_info is None
    Mem._priv = (0.0, False)
    rec = logging.LogRecord("aria", logging.INFO, __file__, 1, "TU: %s", ("mi chiamo Luca",), None)
    assert f.filter(rec) and rec.getMessage() == "TU: mi chiamo Luca"


def test_after_a_restart_in_private_mode_the_logs_are_hidden_from_the_first_line(tmp_path):
    import io
    path = str(tmp_path / "memoria.db")
    Memory(path).set_private(True)
    privacy.bind(Memory(path))                                                    # riaperta: nessuno ha ancora chiesto .private
    assert privacy.active()
    lg = logging.getLogger("aria.test_privata")
    buf = io.StringIO()
    h = logging.StreamHandler(buf)
    lg.addHandler(h)
    lg.propagate = False
    try:
        privacy.install(lg)
        privacy.install(lg)                                                       # (due volte non mette due filtri)
        assert sum(isinstance(f, privacy.RedactFilter) for f in h.filters) == 1
        lg.warning("TU: %s", "mi chiamo Luca")
        assert "Luca" not in buf.getvalue() and "(…)" in buf.getvalue()
    finally:
        lg.removeHandler(h)
        lg.propagate = True


# ============================================================================== le frasi
IT_POS = [
    ("Ho messo le chiavi nel cassetto", ToolCall("POSTO", "set|le chiavi|nel cassetto|hai messo")),
    ("Ricordati che ho lasciato gli occhiali da sole sul tavolo della cucina", ToolCall("POSTO", "set|gli occhiali da sole|sul tavolo della cucina|hai lasciato|fact")),
    ("Ho parcheggiato in via Roma", ToolCall("POSTO", "set||in via Roma|hai parcheggiato|park")),
    ("Ho parcheggiato la macchina al secondo piano", ToolCall("POSTO", "set|la macchina|al secondo piano|hai parcheggiato|park")),
    ("Ho messo le chiavi sul tavolo così non le dimentico", ToolCall("POSTO", "set|le chiavi|sul tavolo|hai messo")),
    ("Ricordati che il passaporto è nel cassetto della scrivania", ToolCall("POSTO", "set|il passaporto|nel cassetto della scrivania|è|fact")),
    ("Ho messo la bici in garage", ToolCall("POSTO", "set|la bici|in garage|hai messo")),
    ("Dove ho messo le chiavi?", ToolCall("POSTO", "get|le chiavi")),
    ("Dove ho parcheggiato?", ToolCall("POSTO", "get|park")),
    ("Dove ho parcheggiato la macchina?", ToolCall("POSTO", "get|park")),
    ("Dove le ho messe?", ToolCall("POSTO", "get|")),
    ("Dov'è il mio portafoglio?", ToolCall("POSTO", "get|il mio portafoglio")),
    ("Il compleanno di mia sorella Giulia è il 12 marzo", ToolCall("COMPLEANNO", "set|mia sorella Giulia|3|12|")),
    ("Il mio compleanno è il 3 aprile", ToolCall("COMPLEANNO", "set|_me|4|3|")),
    ("Sono nato il 3 aprile 1990", ToolCall("COMPLEANNO", "set|_me|4|3|1990")),
    ("Marco compie gli anni l'8 marzo", ToolCall("COMPLEANNO", "set|Marco|3|8|")),
    ("Quando è il compleanno di Marco?", ToolCall("COMPLEANNO", "get|Marco")),
    ("Quando compio gli anni?", ToolCall("COMPLEANNO", "get|_me")),
    ("Chi compie gli anni questa settimana?", ToolCall("COMPLEANNO", "list|questa settimana")),
    ("Scrivi nel diario che oggi è andata bene", ToolCall("DIARIO", "add|oggi è andata bene")),
    ("Caro diario, oggi ho visto il mare", ToolCall("DIARIO", "add|oggi ho visto il mare")),
    ("Voglio scrivere nel diario", ToolCall("DIARIO", "add|")),
    ("Leggimi il diario di ieri", ToolCall("DIARIO", "read|ieri")),
    ("Quando ti ho parlato di Marco?", ToolCall("RICORDI", "cerca|Marco")),
    ("Cosa ti avevo detto del viaggio in Spagna?", ToolCall("RICORDI", "cerca|viaggio in Spagna")),
    ("Ti ho mai parlato di Lisbona?", ToolCall("RICORDI", "cerca|Lisbona")),
    ("Di cosa abbiamo parlato ieri?", ToolCall("RICORDI", "giorno|ieri")),
    ("Attiva la modalità privata", ToolCall("PRIVATA", "on")),
    ("Da adesso non ricordarti niente", ToolCall("PRIVATA", "on")),
    ("Esci dalla modalità privata", ToolCall("PRIVATA", "off")),
    ("Sei in modalità privata?", ToolCall("PRIVATA", "stato")),
    ("Rispondimi più breve", ToolCall("PREFERENZE", "set|corte")),
    ("Non chiamarmi per nome", ToolCall("PREFERENZE", "set|niente_nome")),
    ("Puoi chiamarmi di nuovo per nome", ToolCall("PREFERENZE", "unset|niente_nome")),
    ("Dammi del lei", ToolCall("PREFERENZE", "set|lei")),
    ("Non farmi troppe domande", ToolCall("PREFERENZE", "set|niente_domande")),
    ("Rispondi come prima", ToolCall("PREFERENZE", "reset|")),
    ("Come ti ho chiesto di rispondere?", ToolCall("PREFERENZE", "list|")),
    ("Impara la parola Somnium", ToolCall("PAROLA", "impara|Somnium")),
    ("Dimentica la parola Somnium", ToolCall("PAROLA", "dimentica|Somnium")),
    ("Quali parole hai imparato?", ToolCall("PAROLA", "elenco|")),
]

IT_NEG = [
    "Ho messo un timer sul forno ma non suona", "Ho dimenticato la lista a casa", "Dov'è il Colosseo?", "Ho messo in pausa la musica",
    "Ti ho detto di chiamare Marco!", "Ho messo su la pasta", "Ho lasciato perdere", "Dove sono i miei soldi?", "Dov'è finita la mia vita?",
    "Mi piace molto il jazz e la domenica vado ai concerti", "Ho messo le mani avanti", "Ho lasciato il lavoro perché ero stanco", "Mi chiamo Luca",
]


@pytest.mark.parametrize("text,call", IT_POS)
def test_memory_phrases_in_italian(text, call):
    assert detect(text) == call


@pytest.mark.parametrize("text", IT_NEG)
def test_phrases_that_only_look_like_memory_ones_in_italian(text):
    c = detect(text)
    assert c is None or c.name not in MEMO_TOOLS


def test_the_old_commands_that_look_alike_still_go_where_they_went():
    assert detect("Ho messo la sveglia alle 7").name == "TIMER"
    assert detect("Cosa ti ho detto di me?") == ToolCall("MEMORIA", "")
    assert detect("Parla normale") == ToolCall("VOCE", "normale")
    assert detect("Come si dice gatto in inglese").name == "TRADUCI"
    assert detect("Ricordati che domani ho il dentista") == ToolCall("RICORDA", "domani ho il dentista")


def test_where_is_x_is_a_memory_question_only_for_things_she_knows_the_place_of():
    c = detect("Dov'è la bici?")
    assert c is None or c.name != "POSTO"                                         # «dov'è la Torre Eiffel?» e' per il chatbot
    intent_memo.KNOWN.add(item_key("la bici"))
    assert detect("Dov'è la bici?") == ToolCall("POSTO", "get|la bici")


EN_POS = [
    ("I put my keys in the drawer", ToolCall("POSTO", "set|my keys|in the drawer|put")),
    ("I parked on level 2", ToolCall("POSTO", "set||on level 2|parked|park")),
    ("Remember that the passport is in the desk drawer", ToolCall("POSTO", "set|the passport|in the desk drawer|is|fact")),
    ("Where did I put my glasses?", ToolCall("POSTO", "get|my glasses")),
    ("Where is my phone?", ToolCall("POSTO", "get|my phone")),
    ("My sister's birthday is March 12", ToolCall("COMPLEANNO", "set|My sister|3|12|")),
    ("My birthday is April 3", ToolCall("COMPLEANNO", "set|_me|4|3|")),
    ("When is Mark's birthday?", ToolCall("COMPLEANNO", "get|Mark")),
    ("Write in my diary that today went well", ToolCall("DIARIO", "add|today went well")),
    ("Dear diary, I saw the sea today", ToolCall("DIARIO", "add|I saw the sea today")),
    ("Read me my diary from yesterday", ToolCall("DIARIO", "read|yesterday")),
    ("When did I tell you about Mark?", ToolCall("RICORDI", "cerca|Mark")),
    ("What did we talk about yesterday?", ToolCall("RICORDI", "giorno|yesterday")),
    ("Turn on private mode", ToolCall("PRIVATA", "on")),
    ("Turn off private mode", ToolCall("PRIVATA", "off")),
    ("Are you in private mode?", ToolCall("PRIVATA", "stato")),
    ("Keep your answers short", ToolCall("PREFERENZE", "set|corte")),
    ("Don't call me by my name", ToolCall("PREFERENZE", "set|niente_nome")),
    ("Learn the word Somnium", ToolCall("PAROLA", "impara|Somnium")),
    ("What words have you learned?", ToolCall("PAROLA", "elenco|")),
]


@pytest.mark.parametrize("text,call", EN_POS)
def test_memory_phrases_in_english(english, text, call):
    assert detect(text) == call


@pytest.mark.parametrize("text", ["Where is my mind", "I left the meeting early because I was tired", "I put the kettle on"])
def test_phrases_that_only_look_like_memory_ones_in_english(english, text):
    c = detect(text)
    assert c is None or c.name not in MEMO_TOOLS


def test_spelled_letters_become_a_word():
    assert intent_memo.letters("esse o emme enne i u emme") == "somnium"
    assert intent_memo.letters("S O M N I U M") == "somnium"
    assert intent_memo.letters("no, si scrive: esse, o, emme") == "som"
    assert intent_memo.letters("doppia vu i ics") == "wix"
    assert intent_memo.letters("S O M", en=True) == "som"
    assert intent_memo.letters("è giusto così") is None
    assert intent_memo.letters("no") is None


def test_small_phrase_helpers():
    assert to_you("le mie chiavi") == "le tue chiavi" and to_you("da mia mamma") == "da tua mamma"
    assert spell("Somnium") == "esse, o, emme, enne, i, u, emme"
    assert said_when(NOW.timestamp(), NOW) == "Oggi"
    assert said_when((NOW - dt.timedelta(days=1)).timestamp(), NOW) == "Ieri"
    assert said_when((NOW - dt.timedelta(days=3)).timestamp(), NOW) == "Giovedì"
    assert said_when(dt.datetime(2026, 11, 8, 9, 0).timestamp(), NOW) == "L'8 novembre"
    assert said_when(dt.datetime(2025, 11, 1, 9, 0).timestamp(), NOW) == "Il primo novembre 2025"


# ============================================================================== MEMO-01 dove ho messo
async def test_where_i_put_it_is_said_back_with_the_day(tmp_path, monkeypatch):
    t = mk(tmp_path, monkeypatch)
    assert await run(t, "POSTO", "set|le mie chiavi|nel cassetto della cucina|hai messo") == "Segnato: le tue chiavi, nel cassetto della cucina."
    assert await run(t, "POSTO", "get|le chiavi") == "Oggi mi hai detto che hai messo le tue chiavi nel cassetto della cucina."
    t.now_fn = lambda: NOW + dt.timedelta(days=1)
    assert await run(t, "POSTO", "get|la chiave") == "Ieri mi hai detto che hai messo le tue chiavi nel cassetto della cucina."
    assert item_key("chiavi") in intent_memo.KNOWN                                # da adesso «dove sono le chiavi?» e' una domanda di memoria


async def test_parking_is_found_even_when_asked_about_the_car(tmp_path, monkeypatch):
    t = mk(tmp_path, monkeypatch)
    assert await run(t, "POSTO", "set||in via Garibaldi|hai parcheggiato|park") == "Segnato: hai parcheggiato in via Garibaldi."
    assert await run(t, "POSTO", "get|park") == "Oggi mi hai detto che hai parcheggiato in via Garibaldi."
    assert await run(t, "POSTO", "get|la macchina") == "Oggi mi hai detto che hai parcheggiato in via Garibaldi."


async def test_a_place_said_with_remember_is_also_a_fact(tmp_path, monkeypatch):
    t = mk(tmp_path, monkeypatch)
    assert await run(t, "POSTO", "set|il passaporto|nel cassetto della scrivania|è|fact") == "Segnato: il passaporto, nel cassetto della scrivania."
    assert t.memory.all_facts() == ["il passaporto è nel cassetto della scrivania"]
    assert await run(t, "POSTO", "get|il passaporto") == "Oggi mi hai detto che il passaporto è nel cassetto della scrivania."


async def test_where_unknown_asks_what_and_says_it_does_not_know(tmp_path, monkeypatch):
    t = mk(tmp_path, monkeypatch)
    assert await run(t, "POSTO", "get|") == f"{ASK}|POSTO|get|Che cosa?"
    assert await run(t, "POSTO", "get|le chiavi") == "Non mi hai detto dove sono le chiavi. Quando metti via qualcosa, dimmelo e me lo ricordo."
    assert await run(t, "POSTO", "get|il telefono") == "Non mi hai detto dov'è il telefono. Quando metti via qualcosa, dimmelo e me lo ricordo."
    assert (await run(t, "POSTO", "get|park")).startswith("Non mi hai detto dove hai parcheggiato.")


async def test_where_i_put_it_in_english(tmp_path, monkeypatch, english):
    t = mk(tmp_path, monkeypatch)
    assert await run(t, "POSTO", "set|my keys|in the drawer|put") == "Got it: your keys, in the drawer."
    assert await run(t, "POSTO", "get|my keys") == "Today you told me that you put your keys in the drawer."
    assert await run(t, "POSTO", "get|my wallet") == "You haven't told me where your wallet is. When you put something away, tell me and I'll remember."


# ============================================================================== MEMO-02 compleanni
async def test_birthdays_are_saved_said_back_and_listed(tmp_path, monkeypatch):
    t = mk(tmp_path, monkeypatch)
    assert await run(t, "COMPLEANNO", "set|mia sorella Giulia|3|12|") == "Segnato: il compleanno di tua sorella Giulia è il 12 marzo."
    assert await run(t, "COMPLEANNO", "set|Marco|12|7|") == "Segnato: il compleanno di Marco è il 7 dicembre. È domani!"
    assert await run(t, "COMPLEANNO", "set|_me|12|10|1990") == "Segnato: il tuo compleanno è il 10 dicembre. Manca poco: tra 4 giorni."
    assert await run(t, "COMPLEANNO", "get|Giulia") == "Il compleanno di tua sorella Giulia è il 12 marzo: mancano 96 giorni."
    assert await run(t, "COMPLEANNO", "get|_me") == "Il tuo compleanno è il 10 dicembre: mancano 4 giorni. Compi 36 anni."
    assert await run(t, "COMPLEANNO", "list|questa settimana") == "Questa settimana: Marco domani, tu giovedì 10."
    assert await run(t, "COMPLEANNO", "list|domani") == "Domani è il compleanno di Marco."
    assert await run(t, "COMPLEANNO", "list|a marzo") == "A marzo: tua sorella Giulia il 12 marzo."
    assert t.birthday_note() == "Domani è il compleanno di Marco."
    assert t.birthday_note(today=dt.date(2026, 12, 7), tomorrow=False) == "Oggi è il compleanno di Marco."
    assert t.birthday_note(today=dt.date(2026, 12, 10), tomorrow=False) == "Oggi è il tuo compleanno: tanti auguri!"


async def test_a_birthday_she_was_never_told(tmp_path, monkeypatch):
    t = mk(tmp_path, monkeypatch)
    assert await run(t, "COMPLEANNO", "get|Napoleone") == PASS                         # di Napoleone ne parla il chatbot
    assert (await run(t, "COMPLEANNO", "get|mia mamma")).startswith("Non mi hai detto quando è il compleanno di tua mamma.")
    assert (await run(t, "COMPLEANNO", "get|_me")).startswith("Non me l'hai mai detto.")
    assert (await run(t, "COMPLEANNO", "list|")).startswith("Non mi hai ancora detto nessun compleanno.")


async def test_birthdays_in_english(tmp_path, monkeypatch, english):
    t = mk(tmp_path, monkeypatch)
    assert await run(t, "COMPLEANNO", "set|My sister|3|12|") == "Got it: your sister's birthday is March 12."
    assert await run(t, "COMPLEANNO", "get|my sister") == "Your sister's birthday is March 12: 96 days to go."
    assert await run(t, "COMPLEANNO", "get|Mark") == PASS


# ============================================================================== MEMO-03 diario
async def test_the_diary_is_one_file_a_month_with_a_heading_a_day(tmp_path, monkeypatch):
    t = mk(tmp_path, monkeypatch)
    assert await run(t, "DIARIO", "add|oggi è andata bene") == "Scritto nel diario."
    t.now_fn = lambda: NOW + dt.timedelta(minutes=5)
    await run(t, "DIARIO", "add|ho visto il mare")
    t.now_fn = lambda: NOW + dt.timedelta(days=1, hours=-1)
    await run(t, "DIARIO", "add|pizza con gli amici")
    path = tmp_path / "Aria" / "Diario 2026-12.md"
    assert path.read_text(encoding="utf-8") == ("# Diario di dicembre 2026\n\n## Domenica 6 dicembre\n\n- 10:00 — Oggi è andata bene.\n- 10:05 — Ho visto il mare.\n"
                                                "\n## Lunedì 7 dicembre\n\n- 09:00 — Pizza con gli amici.\n")
    assert await run(t, "DIARIO", "read|ieri") == "Ieri hai scritto 2 cose. Alle 10:00: «Oggi è andata bene.» Alle 10:05: «Ho visto il mare.»"
    t.now_fn = lambda: NOW + dt.timedelta(days=3)
    assert await run(t, "DIARIO", "read|") == "L'altro ieri hai scritto: «Pizza con gli amici.»"           # l'ultimo giorno in cui hai scritto
    assert await run(t, "DIARIO", "read|oggi") == "Oggi non hai scritto niente nel diario."


async def test_the_diary_asks_what_to_write_and_refuses_in_private_mode(tmp_path, monkeypatch):
    t = mk(tmp_path, monkeypatch)
    assert await run(t, "DIARIO", "add|") == f"{ASK}|DIARIO|add|Dimmi pure, scrivo."
    t.memory.set_private(True)
    assert await run(t, "DIARIO", "add|oggi è andata bene") == t.private_refusal()
    assert os.listdir(tmp_path / "Aria") == []


# ============================================================================== MEMO-04 cosa ti avevo detto
async def test_what_did_i_tell_you_quotes_your_own_words_with_the_day(tmp_path, monkeypatch):
    t = mk(tmp_path, monkeypatch)
    assert (await run(t, "RICORDI", "cerca|Lisbona")).startswith("Non ho ancora niente da cercare")
    t.memory.add_said("Il weekend scorso sono stato a Lisbona con mia sorella", now=(NOW - dt.timedelta(days=1)).timestamp())
    t.memory.add_said("Ho cominciato un corso di ceramica il martedì sera", now=(NOW - dt.timedelta(days=9)).timestamp())
    assert await run(t, "RICORDI", "cerca|Lisbona") == "Ieri mi hai detto: «Il weekend scorso sono stato a Lisbona con mia sorella»."
    assert await run(t, "RICORDI", "cerca|ceramica") == "Il 27 novembre mi hai detto: «Ho cominciato un corso di ceramica il martedì sera»."
    assert await run(t, "RICORDI", "cerca|Parigi") == "Non trovo niente su Parigi in quello che mi hai detto."
    assert await run(t, "RICORDI", "giorno|ieri") == "Ieri mi hai detto: «Il weekend scorso sono stato a Lisbona con mia sorella»."
    assert await run(t, "RICORDI", "giorno|oggi") == "Oggi non mi hai raccontato niente di particolare."


# ============================================================================== MEMO-06 modalita' privata
async def test_private_mode_is_turned_on_asked_about_and_off(tmp_path, monkeypatch):
    t = mk(tmp_path, monkeypatch)
    assert (await run(t, "PRIVATA", "stato")).startswith("No, la modalità privata è spenta")
    assert (await run(t, "PRIVATA", "on")).startswith("Modalità privata accesa") and t.memory.private
    assert (await run(t, "PRIVATA", "on")).startswith("Sono già in modalità privata")
    assert (await run(t, "PRIVATA", "stato")).startswith("Sì, sono in modalità privata")
    assert await run(t, "POSTO", "set|le chiavi|nel cassetto|hai messo") == t.private_refusal()
    assert await run(t, "COMPLEANNO", "set|Marco|3|8|") == t.private_refusal()
    assert await run(t, "RICORDA", "domani ho il dentista") == t.private_refusal()
    assert (await run(t, "PRIVATA", "off")).startswith("Modalità privata spenta") and not t.memory.private
    assert await run(t, "POSTO", "set|le chiavi|nel cassetto|hai messo") == "Segnato: le chiavi, nel cassetto."


# ============================================================================== MEMO-07 come vuoi le risposte
async def test_reply_preferences_are_a_fixed_list_saved_in_the_settings(tmp_path, monkeypatch):
    t = mk(tmp_path, monkeypatch)
    assert await run(t, "PREFERENZE", "set|corte") == "Va bene, da adesso rispondo più breve."
    assert t.reply_prefs() == {"corte"}
    await run(t, "PREFERENZE", "set|lunghe")
    assert t.reply_prefs() == {"lunghe"}                                          # brevi e complete non stanno insieme
    await run(t, "PREFERENZE", "set|niente_nome")
    saved = json.loads((tmp_path / "settings.json").read_text(encoding="utf-8"))
    assert saved["reply_prefs"] == ["lunghe", "niente_nome"]
    assert t.pref_hints() == ["Quando spieghi qualcosa, puoi essere più completa del solito.", "Non usare mai il nome dell'utente."]
    assert await run(t, "PREFERENZE", "list|") == "Mi hai chiesto: risposte più complete, non chiamarti per nome."
    cfg2 = {k: v for k, v in t.cfg.items() if k != "_runtime"}                    # riaperta: le rilegge dal file
    assert Tools(cfg2, Memory()).reply_prefs() == {"lunghe", "niente_nome"}
    assert await run(t, "PREFERENZE", "unset|niente_nome") == "Va bene, ti chiamo di nuovo per nome."
    await run(t, "PREFERENZE", "reset|")
    assert t.reply_prefs() == set()


def test_the_settings_page_keeps_the_new_preferences_when_it_saves():
    from aria.profiles import PRESERVED_KEYS
    assert {"reply_prefs", "learned_words"} <= set(PRESERVED_KEYS)


# ============================================================================== VOCE-08 parole nuove
async def test_a_new_word_is_spelled_back_and_learned_on_yes(tmp_path, monkeypatch):
    t = mk(tmp_path, monkeypatch)
    q = await run(t, "PAROLA", "impara|Somnium")
    assert q == f"{ASK}|PAROLA|conferma;Somnium;;1|Ho capito «Somnium», che si scrive: esse, o, emme, enne, i, u, emme. È giusto?"
    assert await run(t, "PAROLA", "conferma;Somnium;;1|sì") == "Imparata: Somnium. Se la sento storpiata, da adesso la correggo."
    assert t.learned_words() == [{"word": "Somnium", "aliases": []}]
    assert "Parole che possono comparire: Somnium." in stt.prompt()
    assert await run(t, "PAROLA", "elenco|") == "Mi hai insegnato: Somnium."
    assert await run(t, "PAROLA", "dimentica|Somnium") == "Fatto, ho dimenticato la parola Somnium."
    assert t.learned_words() == [] and "Somnium" not in stt.prompt()


async def test_a_misheard_word_is_corrected_by_voice_or_by_spelling_and_the_wrong_one_becomes_an_alias(tmp_path, monkeypatch):
    t = mk(tmp_path, monkeypatch)
    q = await run(t, "PAROLA", "conferma;Sonnio;;1|no, è Somnium")
    assert q.startswith(f"{ASK}|PAROLA|conferma;Somnium;Sonnio;2|Ho capito «Somnium»")
    assert await run(t, "PAROLA", "conferma;Sonnio;;1|no") == f"{ASK}|PAROLA|compita;Sonnio;;1|Allora dimmela lettera per lettera."
    q = await run(t, "PAROLA", "compita;Sonnio;;1|esse o emme enne i u emme")
    assert q.startswith(f"{ASK}|PAROLA|conferma;Somnium;Sonnio;2|")
    await run(t, "PAROLA", "conferma;Somnium;Sonnio;2|sì")
    assert t.learned_words() == [{"word": "Somnium", "aliases": ["Sonnio"]}]
    assert apply_aliases("Ieri ho letto sonnio di Lethem", t.learned_words()) == "Ieri ho letto Somnium di Lethem"
    assert apply_aliases("Sonniosa e Sonnio", t.learned_words()) == "Sonniosa e Somnium"       # solo parole intere
    assert (await run(t, "PAROLA", "conferma;Xyz;;4|no")).startswith("Lasciamo stare")             # dopo quattro giri si arrende


async def test_a_wrong_guess_that_is_a_different_word_does_not_become_a_correction(tmp_path, monkeypatch):
    t = mk(tmp_path, monkeypatch)
    await run(t, "PAROLA", "conferma;Somnium;sonno,Sonnio,son;3|sì")
    assert t.learned_words() == [{"word": "Somnium", "aliases": ["Sonnio"]}]      # «sonno» resterebbe «Somnium» per sempre: no
    assert apply_aliases("ho tanto sonno", t.learned_words()) == "ho tanto sonno"


async def test_no_new_words_in_private_mode(tmp_path, monkeypatch):
    t = mk(tmp_path, monkeypatch)
    t.memory.set_private(True)
    assert await run(t, "PAROLA", "impara|Somnium") == t.private_refusal()
    assert await run(t, "PAROLA", "conferma;Somnium;;1|sì") == t.private_refusal()
    assert t.learned_words() == [] and not (tmp_path / "settings.json").exists()


async def test_learning_a_word_in_english(tmp_path, monkeypatch, english):
    t = mk(tmp_path, monkeypatch)
    q = await run(t, "PAROLA", "impara|Somnium")
    assert q == f"{ASK}|PAROLA|conferma;Somnium;;1|I heard \"Somnium\", spelled S, O, M, N, I, U, M. Is that right?"
    q = await run(t, "PAROLA", "conferma;Sonnio;;1|no, it's Somnium")
    assert q.startswith(f"{ASK}|PAROLA|conferma;Somnium;Sonnio;2|")
    assert await run(t, "PAROLA", "conferma;Somnium;Sonnio;2|yes") == "Learned: Somnium. If I mishear it, I'll fix it from now on."
    assert "Words that may come up: Somnium." in stt.prompt()


# ============================================================================== nella conversazione
def real_tools(a, tmp_path=None):
    t = Tools(a.cfg, a.memory)
    t.generate = a._generate_text
    if tmp_path is not None:
        t.mac = Mac(runner=Runner(), platform="darwin", app_dirs=(str(tmp_path / "Apps"),))
    a.tools = t
    return t


async def test_only_your_own_statements_go_in_the_said_log():
    a, hub, script, tts, spk = build_flow(["Mi piace molto il jazz e la domenica vado ai concerti", "che tempo fa domani a Roma", "grazie mille", "boh"],
                                          ["Che bello!", "Ok.", "Ok."], turns=5)
    await asyncio.wait_for(a.session(), 40)
    assert [t for _, t in a.memory.search_said("jazz")] == ["Mi piace molto il jazz e la domenica vado ai concerti"]
    assert a.memory.said_count() == 1                                             # niente comandi, niente «grazie», niente frasi di una parola


async def test_the_said_log_can_be_turned_off_in_the_config():
    a, hub, script, tts, spk = build_flow(["Mi piace molto il jazz e la domenica vado ai concerti"], ["Che bello!"], turns=2)
    a.cfg["memory"]["said_log"] = False
    await asyncio.wait_for(a.session(), 40)
    assert a.memory.said_count() == 0


async def test_private_mode_by_voice_stops_the_said_log_until_you_turn_it_off():
    lines = ["Attiva la modalità privata", "Mi piace molto il jazz e la domenica vado ai concerti", "Esci dalla modalità privata",
             "Ieri sono andato al mare con i miei cugini"]
    a, hub, script, tts, spk = build_flow(lines, ["Che bello!", "Bello!"], turns=len(lines) + 1)
    real_tools(a)
    await asyncio.wait_for(a.session(), 40)
    assert [t for _, t in a.memory.search_said("mare")] == ["Ieri sono andato al mare con i miei cugini"]
    assert a.memory.said_count() == 1 and not a.memory.private


async def test_a_thing_said_days_ago_comes_back_once_in_the_prompt():
    a, hub, script, tts, spk = build_flow(["Stasera ripenso ancora al concerto jazz di sabato", "Il sassofonista del concerto jazz era bravissimo davvero"],
                                          ["Bello!", "Già."], turns=3)
    a.memory.add_said("Sabato sono andato al concerto jazz di Marco al Blue Note", now=time.time() - 2 * DAY)
    await asyncio.wait_for(a.session(), 40)
    first, second = script.calls[0][0]["content"], script.calls[1][0]["content"]
    assert "Qualche tempo fa (l'altro ieri) ti aveva detto: «Sabato sono andato al concerto jazz di Marco al Blue Note»" in first
    assert "Qualche tempo fa" not in second                                       # una volta sola per conversazione


async def test_the_callback_can_be_turned_off():
    a, hub, script, tts, spk = build_flow(["Stasera ripenso ancora al concerto jazz di sabato"], ["Bello!"], turns=2)
    a.cfg.setdefault("human", {})["callbacks"] = False
    a.memory.add_said("Sabato sono andato al concerto jazz di Marco al Blue Note", now=time.time() - 2 * DAY)
    await asyncio.wait_for(a.session(), 40)
    assert "Qualche tempo fa" not in script.calls[0][0]["content"]


async def test_a_misheard_learned_word_is_fixed_before_anything_else():
    a, hub, script, tts, spk = build_flow(["Ieri ho finito di leggere Sonnium, che libro"], ["Bello!"], turns=2)
    a.tools._set_pref("learned_words", [{"word": "Somnium", "aliases": ["Sonnium"]}])
    await asyncio.wait_for(a.session(), 40)
    users = [m["content"] for m in a.history if m["role"] == "user"]
    assert "Somnium" in users[0] and "Sonnium" not in users[0]


async def test_teaching_a_word_with_spelling_over_several_turns():
    lines = ["Impara la parola Sonnio", "no", "esse o emme enne i u emme", "sì"]
    a, hub, script, tts, spk = build_flow(lines, [], turns=len(lines) + 1)
    real_tools(a)
    await asyncio.wait_for(a.session(), 40)
    assert a.tools.learned_words() == [{"word": "Somnium", "aliases": ["Sonnio"]}]   # il «no» era una risposta, non un «lascia stare»
    said = " ".join(tts.said)
    assert "Sonnio" in said and "lettera per lettera" in said and "Imparata: Somnium" in said
    assert a.memory.said_count() == 0                                             # le lettere compitate non sono un racconto da ricordare


async def test_a_dictated_diary_answer_starting_with_niente_is_written_not_cancelled(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    lines = ["Voglio scrivere nel diario", "Niente di speciale, giornata tranquilla a casa"]
    a, hub, script, tts, spk = build_flow(lines, [], turns=len(lines) + 1)
    (tmp_path / "Aria").mkdir()
    a.cfg["workspace"] = str(tmp_path / "Aria")
    real_tools(a, tmp_path)
    await asyncio.wait_for(a.session(), 40)
    files = [n for n in os.listdir(tmp_path / "Aria") if n.startswith("Diario")]
    assert files and "Niente di speciale, giornata tranquilla a casa." in (tmp_path / "Aria" / files[0]).read_text(encoding="utf-8")
    assert a.memory.said_count() == 0                                             # (il diario va nel diario, non nel registro delle frasi)


async def test_short_answers_preference_caps_the_reply_at_two_sentences():
    a, hub, script, tts, spk = build_flow(["come va la vita"], ["Ecco la prima. Poi la seconda. Poi la terza. Poi la quarta."])
    a.tools._set_pref("reply_prefs", ["corte"])
    await asyncio.wait_for(a.session(), 40)
    spoken = " ".join(tts.said)
    assert "seconda" in spoken and "terza" not in spoken
    assert "Rispondi in modo breve: una o due frasi." in script.calls[0][0]["content"]


async def test_no_questions_preference_drops_the_question_at_the_end():
    a, hub, script, tts, spk = build_flow(["oggi ho fatto una passeggiata lunghissima"], ["Che bella cosa, camminare fa bene. Dove sei andato?"])
    a.tools._set_pref("reply_prefs", ["niente_domande"])
    await asyncio.wait_for(a.session(), 40)
    assert any("camminare" in s for s in tts.said) and not any("?" in s for s in tts.said)


async def test_no_name_preference_keeps_the_name_out_of_the_prompt_and_the_greeting():
    a, hub, script, tts, spk = build_flow([""], [], turns=1)
    a.tools._set_pref("reply_prefs", ["niente_nome"])
    a._voice_wake = True
    await asyncio.wait_for(a.session(), 40)
    assert tts.said and not any("Mario" in s for s in tts.said)
    assert "Mario" not in a.sys_prompt and "Non usare mai il nome dell'utente." in a.sys_prompt


async def test_the_greeting_mentions_private_mode_and_todays_birthdays_once():
    a, hub, script, tts, spk = build_flow([""], [], turns=1)
    today = dt.date.today()
    a.memory.set_date("Giulia", today.month, today.day)
    a.memory.set_private(True)
    a._voice_wake = True
    await asyncio.wait_for(a.session(), 40)
    said = " ".join(tts.said)
    assert "Ti ricordo che sono in modalità privata" in said and "Oggi è il compleanno di Giulia." in said
    assert a._greet_notes() == ""                                                 # alla chiamata dopo non lo ripete


# ============================================================================== la prova del nove: una conversazione privata intera
LINES = ["Mi chiamo Luca", "Mi piace molto il jazz e la domenica vado sempre ai concerti in centro", "Ricordati che domani ho il dentista",
         "Ho messo le chiavi nel cassetto", "Dove ho messo le chiavi?", "Scrivi nel diario che oggi è andata bene",
         "Nuova canzone che si chiama Ciliegie", "Aggiungi alla canzone ciliegie rosse al sole",                  # SAPERE-08: i quattro modi
         "Salva una nuova versione della canzone Ciliegie", "Ora il ritornello della canzone Ciliegie",           # di scrivere una canzone
         "Il compleanno di mia sorella Giulia è il 12 marzo", "Ti ho mai parlato di Lisbona?",
         "Meglio il mare o la montagna?", "Non so di cosa parlare"]                  # (blocco 3: il parere scelto e l'argomento proposto)
SECRETS = ["Luca", "jazz", "dentista", "cassetto", "andata bene", "Giulia", "Lisbona", "Ciliegie", "ciliegie rosse"]


def _tree(root) -> dict[str, bytes]:
    out = {}
    for dp, _dn, fn in os.walk(root):
        for f in fn:
            p = os.path.join(dp, f)
            with open(p, "rb") as fh:
                out[os.path.relpath(p, root)] = fh.read()
    return out


@pytest.mark.parametrize("private", [True, False])
async def test_a_whole_conversation_in_private_mode_changes_not_a_single_byte(tmp_path, monkeypatch, caplog, private):
    monkeypatch.setenv("HOME", str(tmp_path))
    a, hub, script, tts, spk = build_flow(LINES, ["Che bello, il jazz dal vivo è un'altra cosa.", "La montagna, tutta la vita: silenzio e aria buona.",
                                                  "Senti, parliamo di film."], turns=len(LINES) + 1, known=False)
    data, ws = tmp_path / "data", tmp_path / "Aria"
    data.mkdir()
    ws.mkdir()
    a.cfg["data_dir"], a.cfg["workspace"] = str(data), str(ws)
    a.cfg["audio"]["save_utterances"] = True                                      # (in modalita' privata nemmeno le registrazioni)
    mem = Memory(str(data / "memoria.db"))
    mem.set_profile("city", "Roma")
    mem.add_said("Il weekend scorso sono stato a Lisbona con mia sorella", now=time.time() - 3 * DAY)
    a.memory = mem
    real_tools(a, tmp_path)
    privacy.bind(mem)
    caplog.handler.addFilter(privacy.RedactFilter())
    caplog.set_level(logging.DEBUG)
    a._voice_wake = True                                                          # anche il saluto (che di solito chiede il nome)
    if private:
        mem.set_private(True)
    before = _tree(tmp_path)
    await asyncio.wait_for(a.session(), 60)
    after = _tree(tmp_path)
    said = " ".join(tts.said)
    logs = "\n".join(r.getMessage() for r in caplog.records)
    if private:
        assert after == before                                                    # nemmeno un byte: memoria, diario, impostazioni, registrazioni
        assert "Piacere, Luca! Sono in modalità privata" in said
        assert said.count("Sono in modalità privata, quindi non mi segno niente") == 8     # promemoria, posto, diario, 4 della canzone, compleanno
        assert not [n for n in os.listdir(ws) if n.startswith("Canzone")]
        assert "Non mi hai detto dove sono le chiavi" in said
        assert "Lisbona" in said                                                  # quello che sapeva gia' lo puo' dire
        assert "come ti chiami" not in said.lower()
        assert mem.opinion("il mare", "la montagna") is None                     # il parere non si scrive
        last_system = script.calls[-1][0]["content"]
        assert "proponi tu UN argomento leggero" in last_system and "partendo da una cosa che gli piace" not in last_system   # l'argomento non viene dai suoi ricordi
        leaked = [w for w in SECRETS if w in logs]
        assert leaked == [], leaked
    else:                                                                         # la stessa conversazione senza modalita' privata scrive davvero
        assert after != before
        assert mem.get_profile("name") == "Luca" and mem.find_place("le chiavi") and mem.find_date("Giulia")
        assert mem.said_count() >= 2 and any("dentista" in f for f in mem.all_facts())
        assert [n for n in os.listdir(ws) if n.startswith("Diario")]
        assert sorted(n for n in os.listdir(ws) if n.startswith("Canzone")) == ["Canzone - Ciliegie versione 2.md", "Canzone - Ciliegie.md"]
        assert (ws / "Canzone - Ciliegie.md").read_text(encoding="utf-8") == "# Ciliegie\nciliegie rosse al sole\n"
        assert (ws / "Canzone - Ciliegie versione 2.md").read_text(encoding="utf-8") == "# Ciliegie\nciliegie rosse al sole\n## Ritornello\n"
        assert "Oggi mi hai detto che hai messo le chiavi nel cassetto" in said
        assert mem.opinion("il mare", "la montagna") == "la montagna"
        assert "Luca" in logs and "dentista" in logs                             # (i log si leggono davvero: la prova sopra non passa per caso)
