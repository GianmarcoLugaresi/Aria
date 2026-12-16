"""Le funzioni di tutti i giorni della 0.5 (blocco 1): cronometro, pomodoro, cambi BCE, spese a voce, togliere dalle liste, abitudini e medicine,
sveglia gentile, avvisi prima degli impegni, velocita' e volume della voce. Tutto con il Mac finto: nessun test tocca Musica, il volume o il calendario veri."""
import asyncio
import datetime as dt
import json
import os
import sys
import time

import httpx
import numpy as np
import pytest

from aria import audiofx, cambi, giorno, i18n
from aria.intent import detect
from aria.powers import ASK, CONFIRM, PASS
from aria.textutil import ToolCall
from aria.tools import Tools
from tests.test_powers import NOW, make


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))                                # (la cartella di Aria deve stare nella Home)


def tools(tmp_path, replies=None, powers=None):
    t, r = make(tmp_path, replies=replies, powers=powers)
    t.cfg["data_dir"] = str(tmp_path / "dati")
    t.runner = r
    return t


def _read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def _json(path):
    return json.loads(_read(path))


async def _run(t, name, arg):
    return await t.run(ToolCall(name, arg))


# ============================================================================================ riconoscimento delle frasi
IT_POS = [
    ("Fai partire il cronometro", ToolCall("CRONOMETRO", "start")),
    ("ferma il cronometro", ToolCall("CRONOMETRO", "stop")),
    ("quanto segna il cronometro?", ToolCall("CRONOMETRO", "stato")),
    ("azzera il cronometro", ToolCall("CRONOMETRO", "azzera")),
    ("giro", ToolCall("CRONOMETRO", "giro")),
    ("fai partire un pomodoro", ToolCall("POMODORO", "start|||")),
    ("facciamo un pomodoro da 50 minuti e 10 di pausa", ToolCall("POMODORO", "start|50|10|")),
    ("facciamo quattro pomodori", ToolCall("POMODORO", "start|||4")),
    ("ferma il pomodoro", ToolCall("POMODORO", "stop")),
    ("quanto manca alla pausa?", ToolCall("POMODORO", "stato")),
    ("salta la pausa", ToolCall("POMODORO", "salta")),
    ("quanti dollari sono 50 euro?", ToolCall("CAMBIO", "quanti dollari sono 50 euro?")),
    ("a quanto sta il dollaro?", ToolCall("CAMBIO", "a quanto sta il dollaro?")),
    ("ho speso 12 euro di benzina", ToolCall("SPESE", "add;12.00;benzina")),
    ("Ho speso 12,50 € per la spesa", ToolCall("SPESE", "add;12.50;la spesa")),
    ("segna una spesa di 8 euro per il bar", ToolCall("SPESE", "add;8.00;il bar")),
    ("cancella l'ultima spesa", ToolCall("SPESE", "undo;")),
    ("togli il latte dalla lista della spesa", ToolCall("LISTA_TOGLI", "togli;della spesa;il latte")),
    ("spunta il pane", ToolCall("LISTA_TOGLI", "spunta;;il pane")),
    ("svuota la lista della spesa", ToolCall("LISTA_TOGLI", "svuota;della spesa;")),
    ("quali abitudini ho?", ToolCall("ABITUDINE", "lista;")),
    ("smetti di ricordarmi di bere acqua", ToolCall("ABITUDINE", "togli;di bere acqua")),
    ("l'ho presa", ToolCall("ABITUDINE", "fatto;l ho presa")),
    ("svegliami dolcemente alle 7", ToolCall("SVEGLIA_GENTILE", "svegliami dolcemente alle 7")),
    ("parla più lentamente", ToolCall("VOCE", "lento")),
    ("parla più piano", ToolCall("VOCE", "lento?")),
    ("parla più veloce", ToolCall("VOCE", "veloce")),
    ("parla sottovoce", ToolCall("VOCE", "piano")),
    ("parla normale", ToolCall("VOCE", "normale")),
]
IT_KIND = [
    ("quanto ho speso questo mese?", "SPESE"), ("quanto ho speso di benzina a novembre?", "SPESE"),
    ("ricordami di bere acqua ogni due ore", "ABITUDINE"), ("ricordami ogni giorno alle 8 di prendere la pillola", "ABITUDINE"),
    ("ogni sera alle 22 ricordami le gocce", "ABITUDINE"),
]
IT_NOT = [                                                         # frasi che NON devono finire negli strumenti nuovi
    ("metti il pomodoro nel sugo", None), ("metti il pomodoro", None),
    ("ho speso un sacco di soldi per il regalo di mia sorella, che dici?", None),
    ("ogni tanto ricordami di chiamare la nonna", None), ("sono stanco morto oggi", None),
    ("quanti euro sono 2 bitcoin", "CERCA"), ("metti una sveglia alle 7", "TIMER"), ("metti un timer di 10 minuti", "TIMER"),
    ("fai partire il cronometro per dieci minuti", "TIMER"), ("più piano", "VOLUME"), ("parla più forte", "VOLUME"), ("non ti sento", "VOLUME"),
    ("quanto costa il pane", "CERCA"),
]


@pytest.mark.parametrize("text,call", IT_POS)
def test_italian_phrases_reach_the_new_tools(text, call):
    assert detect(text) == call


@pytest.mark.parametrize("text,name", IT_KIND)
def test_italian_phrases_reach_the_right_tool(text, name):
    c = detect(text)
    assert c is not None and c.name == name, (text, c)


@pytest.mark.parametrize("text,name", IT_NOT)
def test_other_italian_phrases_are_not_stolen(text, name):
    c = detect(text)
    assert (c.name if c else None) == name, (text, c)


EN_POS = [
    ("start the stopwatch", "CRONOMETRO", "start"), ("stop the stopwatch", "CRONOMETRO", "stop"), ("lap", "CRONOMETRO", "giro"),
    ("start a pomodoro", "POMODORO", "start|||"), ("stop the pomodoro", "POMODORO", "stop"),
    ("how many dollars is 50 euros", "CAMBIO", None), ("what's the dollar at", "CAMBIO", None),
    ("I spent 12 euros on gas", "SPESE", "add;12.00;gas"), ("how much have I spent this month", "SPESE", None),
    ("remove milk from the shopping list", "LISTA_TOGLI", "togli;shopping;milk"), ("tick off the bread", "LISTA_TOGLI", "spunta;;the bread"),
    ("remind me to drink water every two hours", "ABITUDINE", None), ("done", "ABITUDINE", "fatto;done"),
    ("wake me up gently at 7", "SVEGLIA_GENTILE", None), ("talk slower", "VOCE", "lento"), ("slow down", "VOCE", "lento"),
]


@pytest.mark.parametrize("text,name,arg", EN_POS)
def test_english_phrases_reach_the_new_tools(english, text, name, arg):
    c = detect(text)
    assert c is not None and c.name == name, (text, c)
    if arg is not None:
        assert c.arg == arg


def test_english_louder_stays_the_volume_and_other_talk_is_not_stolen(english):
    assert detect("speak up").name == "VOLUME"
    for text in ("what is the dollar sign", "how is the weather", "every time I see you I smile"):
        c = detect(text)
        assert c is None or c.name not in giorno.DAILY_TOOLS, (text, c)


# ============================================================================================ pianificatore (timer e eventi)
async def test_old_timer_files_still_load_and_two_alarms_at_the_same_time_stay_separate(tmp_path):
    t = tools(tmp_path)
    os.makedirs(t.cfg["data_dir"], exist_ok=True)
    due = time.time() + 300
    with open(os.path.join(t.cfg["data_dir"], "timers.json"), "w") as f:
        json.dump([{"due": due, "label": "pasta"}], f)                    # come lo scriveva la 0.4
    assert await t.restore_timers() == 1
    assert [lbl for _tid, (_d, lbl) in t.timer_meta.items()] == ["pasta"]
    a = t.schedule(due, "timer", "uno")
    b = t.schedule(due, "timer", "due")
    t._drop_timer(a)
    saved = _json(t._timers_path())
    assert sorted(i["label"] for i in saved) == ["due", "pasta"]                # tolta solo quella giusta
    for task in list(t.timers.values()):
        task.cancel()
    await asyncio.sleep(0)
    assert len(_json(t._timers_path())) == 2                         # chiusura di Aria: restano su disco per la prossima apertura
    assert b


async def test_an_event_runs_its_handler_and_reaches_on_event(tmp_path):
    t = tools(tmp_path)
    heard = []

    async def on_event(kind, text, payload):
        heard.append((kind, text, payload))
    t.on_event = on_event
    t.schedule(time.time() + 0.05, "avviso", label="Lezione", payload={"start": (NOW + dt.timedelta(minutes=10)).isoformat()}, persist=False)
    assert len(t.events_of("avviso")) == 1
    await asyncio.sleep(0.2)
    assert heard and heard[0][0] == "avviso" and "dieci minuti" in heard[0][1] and "Lezione" in heard[0][1]
    assert t.events_of("avviso") == []


async def test_cancel_events_by_kind_and_match(tmp_path):
    t = tools(tmp_path)
    t.schedule(time.time() + 600, "abitudine", payload={"id": "a"}, persist=False)
    t.schedule(time.time() + 600, "abitudine", payload={"id": "b"}, persist=False)
    assert t.cancel_events("abitudine", lambda ev: ev["payload"]["id"] == "a") == 1
    assert [ev["payload"]["id"] for _tid, ev in t.events_of("abitudine")] == ["b"]
    assert t.cancel_events("abitudine") == 1


# ============================================================================================ GIORNO-01 cronometro
async def test_stopwatch_counts_up_laps_stops_and_survives_a_restart(tmp_path):
    t = tools(tmp_path)
    assert "partito" in (await _run(t, "CRONOMETRO", "start")).lower()
    t._sw_state["start"] = time.time() - 125
    assert await _run(t, "CRONOMETRO", "stato") == "Siamo a due minuti e cinque secondi."
    assert (await _run(t, "CRONOMETRO", "giro")).startswith("Giro uno: due minuti")
    out = await _run(t, "CRONOMETRO", "stop")
    assert out.startswith("Fermato: due minuti")
    t2 = tools(tmp_path)                                                   # Aria riaperta: il cronometro fermo e' ancora li'
    assert "fermo a due minuti" in await _run(t2, "CRONOMETRO", "stato")
    assert await _run(t2, "CRONOMETRO", "azzera") == "Cronometro azzerato."
    assert (await _run(t2, "CRONOMETRO", "stato")).startswith(f"{CONFIRM}|CRONOMETRO|start|")


# ============================================================================================ GIORNO-02 pomodoro
async def test_pomodoro_alternates_work_and_break_and_ends_after_the_rounds(tmp_path):
    t = tools(tmp_path)
    out = await _run(t, "POMODORO", "start|25|5|2")
    assert out.startswith("Via: venticinque minuti di concentrazione, poi cinque di pausa, per due giri")
    (_tid, ev), = t.events_of("pomodoro")
    assert ev["payload"]["phase"] == "work" and 24 * 60 < ev["due"] - time.time() <= 25 * 60
    assert (await _run(t, "POMODORO", "salta")).startswith("Adesso stai lavorando")
    assert (await _run(t, "POMODORO", "stato")).startswith("Mancano venticinque minuti alla pausa: giro uno di due")
    say = await t._ev_pomodoro("", ev["payload"])                          # fine del primo giro: pausa
    assert "pausa" in say.lower()
    t.cancel_events("pomodoro", lambda e: e["payload"]["phase"] == "work")
    (_tid, brk), = t.events_of("pomodoro")
    assert brk["payload"]["phase"] == "break"
    assert (await t._ev_pomodoro("", brk["payload"])).startswith("Si riparte: giro due di due")
    (_tid, last), = [x for x in t.events_of("pomodoro") if x[1]["payload"]["round"] == 2]
    assert (await t._ev_pomodoro("", last["payload"])).startswith("Pomodoro finito: due giri completati")
    assert (await _run(t, "POMODORO", "stop")).startswith("Pomodoro fermato")
    assert t.events_of("pomodoro") == []
    assert (await _run(t, "POMODORO", "stop")) == "Non c'è nessun pomodoro in corso."


async def test_skipping_the_break_starts_the_next_round(tmp_path):
    t = tools(tmp_path)
    t.schedule(time.time() + 300, "pomodoro", payload={"phase": "break", "round": 1, "rounds": 4, "work": 25, "brk": 5})
    assert (await _run(t, "POMODORO", "salta")).startswith("Va bene, niente pausa: giro due di quattro")
    (_tid, ev), = t.events_of("pomodoro")
    assert ev["payload"]["phase"] == "work" and ev["payload"]["round"] == 2


# ============================================================================================ GIORNO-14 cambi BCE
ECB_XML = """<?xml version="1.0" encoding="UTF-8"?>
<gesmes:Envelope xmlns:gesmes="http://www.gesmes.org/xml/2002-08-01" xmlns="http://www.ecb.int/vocabulary/2002-08-01/eurofxref">
<Cube><Cube time='2026-10-06'><Cube currency='USD' rate='1.0801'/><Cube currency='JPY' rate='160.12'/><Cube currency='GBP' rate='0.8402'/><Cube currency='CHF' rate='0.9333'/></Cube></Cube>
</gesmes:Envelope>"""


def _http(status=200, body=ECB_XML, seen=None):
    def handler(req):
        if seen is not None:
            seen.append(str(req.url))
        return httpx.Response(status, content=body.encode())
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


async def test_exchange_uses_the_official_ecb_rate_and_caches_it(tmp_path):
    t = tools(tmp_path)
    seen = []
    t.http = _http(seen=seen)
    out = await _run(t, "CAMBIO", "quanti dollari sono 50 euro?")
    assert out == "50 euro sono circa 54 dollari americani e 1 centesimo, al cambio ufficiale BCE di oggi."
    assert seen == [cambi.ECB_URL]
    out = await _run(t, "CAMBIO", "a quanto sta lo yen?")
    assert out.startswith("Un euro vale 160 yen") and len(seen) == 1                 # stessa giornata: niente secondo scaricamento


async def test_exchange_offline_uses_the_last_rates_and_says_so(tmp_path):
    t = tools(tmp_path)
    t.http = _http()
    await _run(t, "CAMBIO", "50 euro in sterline")
    t2 = tools(tmp_path)
    t2.now_fn = lambda: NOW + dt.timedelta(days=2)
    data = _json(os.path.join(t.cfg["data_dir"], "cambi_bce.json"))
    data["fetched"] = time.time() - 7 * 3600
    with open(os.path.join(t.cfg["data_dir"], "cambi_bce.json"), "w") as f:
        json.dump(data, f)
    t2.http = _http(status=503)
    out = await _run(t2, "CAMBIO", "50 euro in sterline")
    assert "del 6 ottobre" in out and "non riesco a collegarmi" in out
    t3 = tools(tmp_path / "altro")
    t3.http = _http(status=503)
    assert "connessione" in (await _run(t3, "CAMBIO", "50 euro in sterline")).lower() or "internet" in (await _run(t3, "CAMBIO", "50 euro in sterline")).lower()


def test_ecb_parsing_and_english_answer(english):
    day, rates = cambi.parse_rates(ECB_XML)
    assert day == "2026-10-06" and rates["USD"] == 1.0801
    assert cambi.parse("how many dollars is 50 euros") == (50.0, "EUR", "USD")
    assert cambi.answer((50.0, "EUR", "USD"), day, rates, dt.date(2026, 10, 6)) == "50 euros is about 54 US dollars and 1 cent, at today's official ECB rate."
    assert not cambi.supported("how much is a bitcoin in euros")


# ============================================================================================ GIORNO-11 spese
async def test_expenses_go_into_a_monthly_file_with_totals_and_undo(tmp_path):
    t = tools(tmp_path)
    assert (await _run(t, "SPESE", "add;12.00;benzina")) in ("Segnato: 12 euro di benzina.", "Fatto, 12 euro di benzina.")
    out = await _run(t, "SPESE", "add;30.50;il pieno")
    assert out.endswith("A ottobre, di benzina sei a 42 euro e 50.")
    await _run(t, "SPESE", "add;8.00;il bar")
    path = os.path.join(t.cfg["workspace"], "Spese 2026-10.md")
    text = _read(path)
    assert text.startswith("# Spese di ottobre 2026") and "| 30.50 € | benzina" in text and "| 8.00 € | bar" in text
    assert await _run(t, "SPESE", "query;quanto ho speso questo mese") == "Questo mese hai speso 50 euro e 50: 42 euro e 50 di benzina, 8 euro di bar."
    assert await _run(t, "SPESE", "query;quanto ho speso di benzina") == "Questo mese, di benzina hai speso 42 euro e 50."
    assert await _run(t, "SPESE", "query;quanto ho speso a settembre") == "A settembre non hai segnato spese."
    out = await _run(t, "SPESE", "undo;")
    assert out.startswith("Tolta l'ultima spesa: 8 euro di bar")
    assert "bar" not in _read(path) and "benzina" in _read(path)
    copies = os.listdir(os.path.join(t.cfg["workspace"], ".aria-copie"))
    assert len(copies) == 1 and "bar" in _read(os.path.join(t.cfg["workspace"], ".aria-copie", copies[0]))


def test_expense_categories():
    assert giorno.expense_category("il pieno") == "benzina"
    assert giorno.expense_category("la spesa al Conad") == "spesa"
    assert giorno.expense_category("un regalo per Luca") == "regalo per luca"


# ============================================================================================ GIORNO-05 togliere dalle liste
async def test_items_are_removed_or_ticked_only_in_arias_own_lists_with_a_backup(tmp_path):
    t = tools(tmp_path)
    await _run(t, "LISTA", "della spesa|latte, uova e pane")
    out = await _run(t, "LISTA_TOGLI", "togli;della spesa;il latte")
    assert out == "Tolto dalla lista della spesa: latte."
    path = os.path.join(t.cfg["workspace"], "Lista della spesa.md")
    assert "latte" not in _read(path)
    assert await _run(t, "LISTA_TOGLI", "spunta;;l'uovo") == "Spuntato: uova."
    assert "- [x] uova" in _read(path)
    assert await _run(t, "LISTA_TOGLI", "togli;della spesa;il caffè") == "Nella lista della spesa non trovo «caffè». Ci sono: pane."
    ask = await _run(t, "LISTA_TOGLI", "svuota;della spesa;")
    assert ask.startswith(f"{CONFIRM}|LISTA_TOGLI|svuota!;della spesa;|Tolgo tutte le voci dalla lista della spesa? Sono due.")
    assert (await _run(t, "LISTA_TOGLI", "svuota!;della spesa;")).startswith("Fatto, la lista della spesa è vuota")
    assert _read(path).strip() == "# Lista della spesa"
    assert len(os.listdir(os.path.join(t.cfg["workspace"], ".aria-copie"))) == 3
    with open(os.path.join(t.cfg["workspace"], "Lista dei regali.md"), "w") as f:
        f.write("Regali\n- [ ] sciarpa\n")                                      # scritta a mano: non si tocca
    assert "non l'ho scritta io" in await _run(t, "LISTA_TOGLI", "togli;dei regali;sciarpa")
    assert "sciarpa" in _read(os.path.join(t.cfg["workspace"], "Lista dei regali.md"))


# ============================================================================================ GIORNO-12 abitudini e medicine
def test_habits_are_parsed_from_natural_sentences():
    h = giorno.parse_habit("ricordami di bere acqua ogni due ore", NOW)
    assert h["what"] == "bere acqua" and h["every_s"] == 7200 and h["kind"] == "habit"
    h = giorno.parse_habit("ricordami ogni giorno alle 8 di prendere la pillola", NOW)
    assert h["at"] == "08:00" and h["kind"] == "medicine" and h["what"] == "prendere la pillola"
    h = giorno.parse_habit("ogni sera alle 10 ricordami le gocce", NOW)
    assert h["at"] == "22:00" and h["what"] == "le gocce"
    h = giorno.parse_habit("tutti i lunedì alle 9 ricordami di portare fuori la plastica", NOW)
    assert h["days"] == [0] and h["at"] == "09:00"
    assert giorno.parse_habit("ricordami ogni 2 minuti di respirare", NOW) is None        # troppo spesso: non e' un'abitudine


def test_next_time_respects_the_quiet_hours():
    h = {"every_s": 7200}
    assert giorno._next_at(h, dt.datetime(2026, 10, 6, 21, 30), hours=(8, 22)) == dt.datetime(2026, 10, 7, 8, 0)
    h = {"at": "09:00", "days": [0]}
    assert giorno._next_at(h, NOW) == dt.datetime(2026, 10, 12, 9, 0)                    # il prossimo lunedi'


async def test_a_medicine_is_reminded_once_more_and_done_closes_it(tmp_path):
    t = tools(tmp_path)
    out = await _run(t, "ABITUDINE", "nuova;ricordami ogni giorno alle 8 di prendere la pillola")
    assert out.startswith("Va bene: ogni giorno alle otto ti ricordo prendere la pillola") or "pillola" in out
    assert "dimmi «fatto»" in out
    (_tid, ev), = t.events_of("abitudine")
    assert await _run(t, "ABITUDINE", "fatto;fatto") == PASS                              # nessun promemoria appena detto: non e' per Aria
    say = await t._ev_abitudine("", ev["payload"])
    assert say.startswith("Ti ricordo di prendere la pillola") and "fatto" in say
    assert len(t.events_of("abitudine_richiamo")) == 1 and len(t.events_of("abitudine")) == 1       # richiamo tra 15 minuti, e domani di nuovo
    assert await _run(t, "ABITUDINE", "fatto;l ho presa") in ("Segnato.", "Bene, segnato.", "Perfetto.")
    assert t.events_of("abitudine_richiamo") == []
    assert "pillola" in await _run(t, "ABITUDINE", "lista;")
    t2 = tools(tmp_path)                                                    # riavvio: le abitudini si riarmano
    assert await t2.restore_timers() == 1 and len(t2.events_of("abitudine")) == 1
    assert (await _run(t2, "ABITUDINE", "togli;di prendere la pillola")).startswith("Va bene, non ti ricordo più")
    assert t2.events_of("abitudine") == []
    assert await _run(t2, "ABITUDINE", "lista;") == "Non hai promemoria ripetuti."


async def test_the_reminder_asks_again_only_if_not_done(tmp_path):
    t = tools(tmp_path)
    await _run(t, "ABITUDINE", "nuova;ricordami di prendere le gocce ogni sera alle 21")
    (_tid, ev), = t.events_of("abitudine")
    await t._ev_abitudine("", ev["payload"])
    (_tid, rich), = t.events_of("abitudine_richiamo")
    assert "hai preso le gocce" in await t._ev_abitudine_richiamo("", rich["payload"])
    t._habit_pending = None
    assert await t._ev_abitudine_richiamo("", rich["payload"]) == ""


# ============================================================================================ GIORNO-13 sveglia gentile
def test_alarm_hours_are_in_the_morning_unless_said_otherwise():
    from aria.timeparse import parse_when
    now = dt.datetime(2026, 12, 5, 22, 0)
    for text, hour in (("svegliami dolcemente alle 7", 7), ("sveglia gentile alle 6:45", 6), ("svegliami dolcemente alle 19", 19),
                       ("svegliami alle 7 di sera con la musica", 19), ("svegliami dolcemente alle diciannove", 19)):
        w = parse_when(text, now)
        assert giorno.morning_alarm(w.dt, text, now).hour == hour, text


async def test_gentle_alarm_is_scheduled_and_can_be_cancelled(tmp_path):
    t = tools(tmp_path)
    evening = (dt.datetime.now() + dt.timedelta(days=1)).replace(hour=22, minute=0, second=0, microsecond=0)
    t.now_fn = lambda: evening                                              # (nel futuro: la sveglia non deve suonare durante il test)
    out = await _run(t, "SVEGLIA_GENTILE", "svegliami dolcemente domani alle 7")
    assert out.startswith("Va bene, domani alle sette ti sveglio piano, con la musica")
    (_tid, ev), = t.events_of("sveglia_gentile")
    assert dt.datetime.fromtimestamp(ev["due"]) == (evening + dt.timedelta(days=1)).replace(hour=7) and ev["payload"] == {"music": True}
    assert (await _run(t, "TIMER_STATO", "")).startswith("Hai la sveglia gentile")
    assert await _run(t, "SVEGLIA_GENTILE", "annulla") == "Fatto, ho tolto la sveglia."
    assert t.events_of("sveglia_gentile") == []
    assert (await _run(t, "SVEGLIA_GENTILE", "svegliami dolcemente")).startswith(f"{ASK}|SVEGLIA_GENTILE|")


async def test_music_ramp_starts_quiet_and_rises_and_restores_the_volume(tmp_path):
    vols = []

    def osa(argv):
        if "get volume settings" in " ".join(argv):
            return (0, "50\n", "")
        if "set volume output volume" in " ".join(argv):
            vols.append(int(argv[-1]))
        return (0, "ok\n", "")
    t = tools(tmp_path, replies={"osascript": osa})
    assert await t.music_ramp(stop=asyncio.Event(), seconds=0.05, start=6, steps=4) is True
    assert vols[0] == 6 and vols[-1] == 50 and vols == sorted(vols)
    await t.music_ramp_end()
    await t.volume_restore()
    assert vols[-1] == 50
    plays = [c for c in t.runner.calls if "play" in c]
    assert plays                                                            # Musica fatta partire (finta)


async def test_music_ramp_is_skipped_when_music_is_switched_off(tmp_path):
    t = tools(tmp_path, powers={"music": False})
    assert await t.music_ramp(stop=asyncio.Event(), seconds=0.01) is False


# ============================================================================================ GIORNO-07 avvisi prima degli impegni
async def test_calendar_alerts_are_armed_once_before_each_event(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    t = tools(tmp_path, replies={"is running": (0, "true\n", "")})
    noon = (dt.datetime.now() + dt.timedelta(days=1)).replace(hour=12, minute=0, second=0, microsecond=0)
    t.now_fn = lambda: noon                                                 # (domani: l'avviso non deve scattare durante il test)

    async def events_of(day):
        return [("Lezione di chitarra", False, 12, 30), ("Compleanno", True, 0, 0), ("Riunione", False, 11, 0)]
    t._events_of = events_of
    assert await t.calendar_alerts_tick() == 0                             # il calendario non ha mai risposto: niente permessi a sorpresa
    t._calendar_ok = True
    assert await t.calendar_alerts_tick() == 1
    assert await t.calendar_alerts_tick() == 0                             # gia' armato
    (_tid, ev), = t.events_of("avviso")
    assert dt.datetime.fromtimestamp(ev["due"]) == noon.replace(minute=20)
    assert await t._ev_avviso(ev["label"], ev["payload"]) == "Tra trenta minuti hai «Lezione di chitarra»."
    t2 = tools(tmp_path / "b", replies={"is running": (0, "true\n", "")}, powers={"event_alerts": False})
    t2._calendar_ok = True
    t2._events_of = events_of
    assert await t2.calendar_alerts_tick() == 0


# ============================================================================================ VOCE-03 / VOCE-04 velocita' e volume
async def test_voice_speed_steps_within_limits_and_the_ambiguous_piano_says_how_to_be_quieter(tmp_path):
    t = tools(tmp_path)
    out = await _run(t, "VOCE", "lento?")
    assert "parla sottovoce" in out and t.voice_speed() == pytest.approx(0.9)
    assert "sottovoce" not in await _run(t, "VOCE", "lento?")              # il suggerimento si dice una volta sola
    assert t.voice_speed() == pytest.approx(0.8)
    assert "Più piano di così non vado" in await _run(t, "VOCE", "lento")
    for _ in range(5):
        await _run(t, "VOCE", "veloce")
    assert t.voice_speed() == pytest.approx(1.3)
    assert "Più veloce di così no" in await _run(t, "VOCE", "veloce")
    await _run(t, "VOCE", "normale")
    assert t.voice_speed() == 1.0


async def test_voice_is_quieter_at_night_unless_asked_to_speak_up(tmp_path):
    t = tools(tmp_path)
    assert t.voice_gain(dt.datetime(2026, 10, 6, 15, 0)) == 1.0
    assert t.voice_gain(dt.datetime(2026, 10, 6, 23, 0)) == pytest.approx(0.55)
    assert t.voice_gain(dt.datetime(2026, 10, 6, 15, 0), soft_user=True) == pytest.approx(0.75)
    await _run(t, "VOCE", "piano")
    assert t.voice_gain(dt.datetime(2026, 10, 6, 15, 0)) == pytest.approx(0.6)
    t.now_fn = lambda: dt.datetime(2026, 10, 6, 23, 0)
    t.runner.replies["get volume settings"] = (0, "40\n", "")
    await _run(t, "VOLUME", "up")                                          # «alza il volume» / «non ti sento»: anche la voce di Aria torna piena
    assert t.voice_gain(dt.datetime(2026, 10, 6, 23, 30)) == 1.0
    assert t.voice_gain(dt.datetime(2026, 10, 7, 23, 0)) == pytest.approx(0.55)    # la notte dopo torna bassa
    t2 = tools(tmp_path / "x", powers={"night_voice": False})
    assert t2.voice_gain(dt.datetime(2026, 10, 6, 23, 0)) == 1.0


def test_time_stretch_keeps_the_pitch_and_changes_the_length():
    sr = 24000
    x = np.arange(sr) / sr
    pcm = (np.sin(2 * np.pi * 200 * x) * 12000).astype(np.int16)
    for rate in (0.8, 1.25):
        y = audiofx.time_stretch(pcm, sr, rate)
        assert abs(len(y) - len(pcm) / rate) < sr * 0.01 and y.dtype == np.int16
        seg = y[len(y) // 4: len(y) // 4 + sr // 4].astype(np.float32)
        f0 = np.argmax(np.abs(np.fft.rfft(seg * np.hanning(len(seg))))) * sr / len(seg)
        assert abs(f0 - 200) < 8
    assert audiofx.time_stretch(pcm, sr, 1.0) is pcm or np.array_equal(audiofx.time_stretch(pcm, sr, 1.0), pcm)
    assert audiofx.apply_gain(pcm, 0.5).max() == pytest.approx(pcm.max() * 0.5, abs=1)


# ============================================================================================ Aria li dice ad alta voce
async def test_events_are_announced_and_the_gentle_alarm_falls_back_to_a_rising_chime(tmp_path):
    from tests.test_conversation import build, utterance
    a, hub, llm, tts, spk, _tools = build(utterance(), [])
    said = []

    async def announce(text):
        said.append(text)

    async def announce_now(text, full=False, max_wait=60.0):
        said.append(text)
    a.announce = announce
    a._announce_now = announce_now
    await a.on_event("pomodoro", "Pausa!", {})
    await a.on_event("abitudine", "", {})
    assert said == ["Pausa!"]

    class T:
        async def music_ramp(self, stop=None):
            return False

        async def wake_briefing(self):
            return "Buongiorno! Sono le sette."
    a.tools = T()
    a._chime_ramp = _fast_chime(a)
    await a.on_event("sveglia_gentile", "", {"music": True})
    assert said[-1] == "Buongiorno! Sono le sette." and a._chimes >= 1


def _fast_chime(a):
    a._chimes = 0

    async def chime(stop, rounds=8, every=6.0):
        a._chimes += 1
    return chime


async def test_the_voice_effects_follow_the_tools_settings():
    from tests.test_conversation import build, utterance
    a, *_ = build(utterance(), [])

    class T:
        def voice_speed(self):
            return 1.25

        def voice_gain(self, soft_user=False, quiet_room=False):
            return 0.5
    a.tools = T()
    pcm = (np.sin(np.arange(24000) / 24000 * 2 * np.pi * 180) * 10000).astype(np.int16)
    out = a._voice_fx(pcm, 24000)
    assert abs(len(out) - 24000 / 1.25) < 300 and np.abs(out).max() <= 5001


# ============================================================================================ dopo la revisione del blocco 1
def _vol_runner(fail_music=False):
    vols = []

    def osa(argv):
        joined = " ".join(argv)
        if "get volume settings" in joined:
            return (0, f"{vols[-1] if vols else 50}\n", "")
        if "set volume output volume" in joined:
            vols.append(int(argv[-1]))
            return (0, "", "")
        if fail_music and 'tell application "Music"' in joined:
            return (1, "", "Music non risponde")
        return (0, "ok\n", "")
    return vols, {"osascript": osa}


def _aria_with(t):
    from tests.test_conversation import build, utterance
    a, hub, llm, tts, spk, _fake = build(utterance(), [])
    t.http = _http(status=503)                                              # niente rete: il meteo manca e il buongiorno va avanti
    a.tools = t
    return a, tts


async def test_if_music_fails_the_volume_comes_back_and_the_chime_rings(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    vols, replies = _vol_runner(fail_music=True)
    t = tools(tmp_path, replies=replies)
    a, tts = _aria_with(t)
    rang = []

    async def chime(stop, rounds=8, every=6.0):
        rang.append(True)
    a._chime_ramp = chime
    await asyncio.wait_for(a._gentle_alarm({"music": True}), 10)
    assert vols[0] == 6 and vols[-1] == 50                                  # era sceso al 6% per la musica: torna al 50 prima del suono
    assert rang and tts.said and "non hai impegni" in tts.said[-1]


async def test_the_hotkey_ends_the_gentle_alarm_without_opening_a_conversation(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    vols, replies = _vol_runner()
    t = tools(tmp_path, replies=replies)
    a, tts = _aria_with(t)
    task = asyncio.create_task(a._gentle_alarm({"music": True}))
    for _ in range(100):
        if a._alarm_stop is not None:
            break
        await asyncio.sleep(0.01)
    assert a._alarm_stop is not None
    a._on_command({"cmd": "wake"})
    await asyncio.wait_for(task, 5)                                          # la salita (75 s) finisce subito
    assert not a._wake_req and a._alarm_stop is None
    assert vols[-1] == 50 and tts.said                                       # volume com'era, e il buongiorno detto


async def test_announcements_never_overlap(tmp_path):
    from tests.test_conversation import build, utterance
    a, *_ = build(utterance(), [])
    spans = []

    async def slow_tts(text, full=False):
        start = time.monotonic()
        await asyncio.sleep(0.05)
        spans.append((start, time.monotonic()))
        return np.zeros(10, dtype=np.int16), 16000
    a._tts = slow_tts
    await asyncio.gather(a.announce("Pausa!"), a.announce("Ti ricordo di bere acqua."), a.announce("Tra dieci minuti hai «Lezione»."))
    spans.sort()
    assert all(spans[i][1] <= spans[i + 1][0] + 1e-3 for i in range(len(spans) - 1))


def test_a_nap_alarm_in_twenty_minutes_is_not_moved_to_the_night():
    from aria.timeparse import parse_when
    now = dt.datetime(2026, 10, 6, 14, 0)
    for text in ("svegliami dolcemente tra venti minuti", "svegliami dolcemente tra un'ora"):
        w = parse_when(text, now)
        assert giorno.morning_alarm(w.dt, text, now) == w.dt, text
        assert w.dt.date() == now.date() and w.dt.hour in (14, 15)


async def test_done_is_only_taken_after_a_medicine_reminder(tmp_path):
    from tests.test_human_flow import build_flow
    for kind_sentence, expect_chatbot in (("ricordami di bere acqua ogni due ore", True), ("ricordami ogni giorno alle 8 di prendere la pillola", False)):
        a, hub, script, tts, spk = build_flow(["fatto"], ["Bene!"])
        t = tools(tmp_path / ("a" if expect_chatbot else "b"))
        t.generate = a._generate_text
        a.tools = t
        await _run(t, "ABITUDINE", "nuova;" + kind_sentence)
        (_tid, ev), = t.events_of("abitudine")
        await t._ev_abitudine("", ev["payload"])
        await asyncio.wait_for(a.session(), 40)
        if expect_chatbot:
            assert script.calls, "dopo «bevi acqua» il «fatto» va alla conversazione"
        else:
            assert not script.calls and any(s in ("Segnato.", "Bene, segnato.", "Perfetto.") for s in tts.said)


def test_a_silent_room_lowers_the_voice_a_little(tmp_path):
    from tests.test_conversation import build, utterance
    a, *_ = build(utterance(), [])
    for _ in range(400):
        a._track_floor(np.full(512, 20, dtype=np.int16))                      # stanza silenziosa (-64 dBFS)
    assert a._quiet_room()
    for _ in range(4000):
        a._track_floor((np.random.default_rng(1).normal(0, 600, 512)).astype(np.int16))     # un po' di rumore: il minimo risale piano
    assert not a._quiet_room()
    t = tools(tmp_path)
    assert t.voice_gain(dt.datetime(2026, 10, 6, 15, 0), quiet_room=True) == pytest.approx(0.75)


def test_prices_in_a_currency_are_searched_not_converted(english):
    assert detect("how much is gold in euros").name == "CERCA"
    c = detect("how much is a pound of butter")
    assert c is None or c.name != "CAMBIO"


def test_gold_in_euro_is_searched():
    assert detect("quanto vale l'oro in euro").name == "CERCA"
    assert detect("quanto vale il dollaro").name == "CAMBIO"


async def test_calendar_is_read_by_itself_only_when_it_is_already_open(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    t = tools(tmp_path, replies={"is running": (0, "false\n", "")})
    t._calendar_ok = True
    assert await t.calendar_alerts_tick() == 0
    assert not any("every event of c" in " ".join(c) for c in t.runner.calls)    # Calendario chiuso: non lo si riapre
    t2 = tools(tmp_path / "b", replies={"every event of c": (0, "Lezione|false|12|30\n", "")})
    out = await _run(t2, "AGENDA", "oggi")
    assert "Lezione" in out and len(t2.events_of("avviso")) == 1                 # «cosa ho oggi?» arma anche l'avviso


async def test_yesterdays_expense_is_dated_yesterday(tmp_path):
    assert detect("ieri ho speso 10 euro di benzina") == ToolCall("SPESE", "add;10.00;benzina;1")
    t = tools(tmp_path)
    await _run(t, "SPESE", "add;10.00;benzina;1")
    assert "- 2026-10-05" in _read(os.path.join(t.cfg["workspace"], "Spese 2026-10.md"))


async def test_stop_the_timer_and_how_long_left_mean_the_pomodoro_when_it_is_the_only_one(tmp_path):
    t = tools(tmp_path)
    await _run(t, "POMODORO", "start|25|5|4")
    assert (await _run(t, "TIMER_STATO", "")).startswith("Mancano venticinque minuti alla pausa")
    assert (await _run(t, "TIMER_ANNULLA", "")).startswith("Pomodoro fermato")
    assert t.events_of("pomodoro") == []
