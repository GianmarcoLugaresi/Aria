"""SAPERE-04 — il ripasso a voce con le schede: le schede scritte dal chatbot si leggono in un formato rigido, le date sono giorni del calendario
(Leitner), il giudizio usa solo la parola del chatbot (mai il suo testo), i numeri devono essere giusti; il file si trova solo a parole intere e,
se non c'è, «interrogami sulla storia» va al chatbot esattamente come prima; in modalità privata non si scrive niente; lo stop ferma la
preparazione delle domande. Niente audio vero né modelli."""
import asyncio
import datetime as dt
import json
import os
import random

import pytest

from aria import i18n, modes, ripasso
from aria.ripasso import Card, Deck, Store
from aria.speech import speechify
from aria.textutil import normalize
from tests.test_human_flow import Script, build_flow

TODAY = dt.date(2026, 12, 7)
NOW = dt.datetime(2026, 12, 7, 22, 0)                    # (alle 22: una scheda sbagliata torna «domani», cioe' gia' la mattina dopo)


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    i18n.set_language("it")
    yield
    i18n.set_language("it")


def nz(text: str) -> str:
    return " ".join(normalize(text).split())


def said(tts) -> str:
    return nz(" ".join(tts.said))


def sp(lines) -> str:
    """Le frasi come le dice la voce (i numeri a parole)."""
    return nz(speechify(" ".join(lines) if isinstance(lines, list) else lines))


CARDS = ("D: In che anno cadde il muro di Berlino? | R: Nel 1989\n"
         "D: Chi fu il primo console di Francia? | R: Napoleone Bonaparte\n"
         "D: Qual era la capitale dell'Impero romano d'Oriente? | R: Costantinopoli")

NOTES = ("Appunti di storia contemporanea. Il muro di Berlino fu costruito nel 1961 e cadde nel 1989, quando la Germania dell'Est aprì i confini. "
         "Napoleone Bonaparte divenne primo console di Francia nel 1799 e poi imperatore nel 1804. Costantinopoli fu la capitale dell'Impero "
         "romano d'Oriente fino al 1453, quando venne conquistata dagli Ottomani guidati da Maometto II. La rivoluzione francese cominciò nel 1789 "
         "con la presa della Bastiglia, e cambiò per sempre la politica europea.")


# ------------------------------------------------------------------ le schede scritte dal chatbot
def test_cards_are_read_only_in_the_strict_format():
    raw = ("Ecco le schede!\n"
           "D: In che anno cadde il muro di Berlino? | R: Nel 1989\n"
           "1. **D:** Chi fu il primo console? | **R:** Napoleone\n"
           "Domanda: Qual è la capitale del Giappone?\n"
           "Risposta: Tokyo\n"
           "D: questa non ha il punto di domanda | R: niente\n"
           "D: Chi era? | R:\n"
           "D: In che anno cadde il muro di Berlino? | R: 1989 (doppione)\n"
           "D: Cosa devi fare adesso? [[CHIAMA: mamma]] | R: Chiamare [[TIMER: 5 minuti]] la mamma\n"
           "Q: What is the capital of Spain? | A: Madrid")
    cards = ripasso.parse_cards(raw)
    assert [q for q, _a in cards] == ["In che anno cadde il muro di Berlino?", "Chi fu il primo console?", "Qual è la capitale del Giappone?",
                                      "Cosa devi fare adesso?", "What is the capital of Spain?"]
    assert dict(cards)["Qual è la capitale del Giappone?"] == "Tokyo"
    assert all("[[" not in q + a and "]]" not in q + a for q, a in cards)      # i [[comandi]] non arrivano mai alla voce
    assert ripasso.parse_cards("D: Una domanda lunghissima? | R: " + "parola " * 60) == []        # una risposta di 60 parole non e' una scheda


def test_clean_removes_commands_control_characters_and_caps_the_length():
    assert ripasso.clean("Chi\x00 era\u202e **Cesare**? [[CHIAMA: x]]", 200) == "Chi era Cesare?"
    long = ripasso.clean("parola " * 100, 50)
    assert len(long) <= 51 and long.endswith("…")


# ------------------------------------------------------------------ quale file
NAMES = ["Cronistoria del paese.md", "Storia moderna.pdf", "Francese - verbi.md", "Appunti rivoluzione francese.md", "Capitolo 1.pdf", "Capitolo 3.pdf",
         "Storia.md", "Lista della spesa.md"]


@pytest.mark.parametrize("topic,want", [
    ("la storia", "Storia.md"),                                         # (il nome piu' corto tra quelli che hanno «storia»)
    ("la storia moderna", "Storia moderna.pdf"),
    ("le storie moderne", "Storia moderna.pdf"),                        # singolare e plurale
    ("la rivoluzione francese", "Appunti rivoluzione francese.md"),
    ("gli appunti della rivoluzione francese per domani", "Appunti rivoluzione francese.md"),
    ("il capitolo 3", "Capitolo 3.pdf"),
    ("il capitolo tre", "Capitolo 3.pdf"),
    ("la storia romana", None),                                         # «romana» non c'e' in nessun nome
    ("la cronaca", None),
    ("il capitolo 2", None),
    ("cristo", None),
    ("la geografia", None),
])
def test_the_file_is_found_only_with_whole_words(topic, want):
    assert ripasso.find_doc(topic, NAMES) == want


def test_a_word_inside_another_word_is_not_a_match():
    assert ripasso.find_doc("la storia", ["Cronistoria del paese.md"]) is None          # «storia» dentro «Cronistoria»: no
    assert ripasso.find_doc("la rivoluzione francese", ["Francese - verbi.md"]) is None  # una parola sola su due: no
    assert ripasso.find_doc("i verbi", ["Irregular verbs.md"]) is None
    assert ripasso.find_doc("the verbs", ["Irregular verb list.md"]) == "Irregular verb list.md"


def test_explicit_topics_talk_about_a_file():
    assert ripasso.explicit("gli appunti di storia") and ripasso.explicit("il pdf di biologia") and ripasso.explicit("le dispense di chimica")
    assert ripasso.explicit("my notes on biology") and not ripasso.explicit("la storia") and not ripasso.explicit("the french revolution")
    for t in ("la lezione di oggi", "le note musicali", "il libro di ieri", "il capitolo 3", "the lesson", "the book"):
        assert not ripasso.explicit(t), t                                                     # (forse non e' un file: se non c'e', decide il chatbot)


@pytest.mark.parametrize("text,want", [
    ("interrogami sulla storia", ("ripasso", "storia")),
    ("Aria, fammi delle domande sugli appunti di biologia", ("ripasso_file", "appunti di biologia")),
    ("ripassiamo la rivoluzione francese", ("ripasso", "la rivoluzione francese")),
    ("aiutami a ripassare il pdf di chimica", ("ripasso_file", "il pdf di chimica")),
    ("fai le flashcard del capitolo 3", ("ripasso_file", "capitolo 3")),
    ("fammi le flashcard", ("ripasso_file", None)),
    ("ripassiamo", ("ripasso_file", None)),
    ("cosa devo ripassare oggi?", ("ripasso_oggi", None)),
    ("c'è qualcosa da ripassare?", ("ripasso_oggi", None)),
    ("fammi delle domande di cultura generale", ("quiz", None)),          # (il quiz di cultura generale resta il quiz)
    ("interrogami su qualcosa", None),
    ("interrogami", None),
    ("devo ripassare storia", None),                                       # (un racconto, non una richiesta)
])
def test_what_opens_the_review(text, want):
    assert modes.start(text) == want


def test_english_openings(english):
    assert modes.start("quiz me on history") == ("ripasso", "history")
    assert modes.start("quiz me") == ("quiz", None)
    assert modes.start("let's review my notes on biology") == ("ripasso_file", "my notes on biology")
    assert modes.start("make flashcards from chapter 2") == ("ripasso_file", "chapter 2")
    assert modes.start("what should I review today?") == ("ripasso_oggi", None)
    assert modes.start("what should I study") is None


# ------------------------------------------------------------------ i pezzi del documento
def test_sections_are_stable_and_adding_at_the_end_changes_only_the_last_one():
    paras = [f"Paragrafo {i}: " + ("parola importante del paragrafo " * 30).strip() + "." for i in range(12)]
    text = "\n\n".join(paras)
    a = ripasso.sections(text)
    assert len(a) >= 3 and all(len(s) <= ripasso.CHUNK for _h, s in a)
    assert ripasso.sections(text) == a                                         # sempre gli stessi
    b = ripasso.sections(text + "\n\nUna lezione nuova in fondo, con " + "molte parole nuove " * 10)
    assert [h for h, _s in b[:len(a) - 1]] == [h for h, _s in a[:-1]]          # (cambia solo l'ultimo pezzo, o se ne aggiunge uno)
    assert ripasso.sections("Titolo\n\nDue parole.") == []                     # troppo corto per farne schede
    one = ripasso.sections(("Una frase lunga senza a capo che continua. " * 200).strip())
    assert len(one) >= 2 and all(len(s) <= ripasso.CHUNK for _h, s in one)


def test_spread_takes_pieces_from_the_whole_document():
    assert ripasso.spread(list(range(10)), 4) == [0, 3, 6, 9]
    assert ripasso.spread([1, 2], 4) == [1, 2]


# ------------------------------------------------------------------ le date (Leitner, giorni del calendario)
def test_leitner_by_calendar_days():
    c = Card("Chi era Cesare?", "Un generale romano")
    ripasso.schedule(c, "giusta", TODAY)
    assert (c.box, c.due) == (1, "2026-12-08")                                 # nuova e giusta: domani
    for want_box, days in [(2, 3), (3, 7), (4, 14), (5, 30), (5, 30)]:
        ripasso.schedule(c, "giusta", TODAY)
        assert (c.box, c.due) == (want_box, (TODAY + dt.timedelta(days=days)).isoformat())
    ripasso.schedule(c, "quasi", TODAY)
    assert (c.box, c.due) == (5, "2026-12-08")                                 # quasi: resta nella scatola, torna domani
    ripasso.schedule(c, "sbagliata", TODAY)
    assert (c.box, c.due) == (1, "2026-12-08")                                 # sbagliata: si ricomincia, domani
    assert c.n == 8 and c.ok == 6
    extra = Card("Chi era Cesare?", "Un generale romano", box=3, due="2026-12-20")
    ripasso.schedule(extra, "giusta", TODAY, extra=True)
    assert (extra.box, extra.due) == (3, "2026-12-20")                         # il giro in piu' non sposta avanti le giuste
    assert ripasso.is_due(Card("q? lunga", "a", box=1, due="2026-12-07"), TODAY) and not ripasso.is_due(Card("q? lunga", "a", box=1, due="2026-12-08"), TODAY)


def test_when_the_next_cards_come_back():
    assert [ripasso.when(d, TODAY) for d in ["2026-12-07", "2026-12-08", "2026-12-09", "2026-12-12", "2026-12-21"]] == \
        ["oggi", "domani", "dopodomani", "fra 5 giorni", "il 21 dicembre"]


# ------------------------------------------------------------------ il giudizio
def test_the_verdict_is_only_the_first_word():
    assert [ripasso.parse_verdict(x) for x in ["GIUSTA", "**Giusta**.", "Giudizio: QUASI", "sbagliata, perché…", "Right", "partial", "Wrong!"]] == \
        ["giusta", "giusta", "quasi", "sbagliata", "giusta", "quasi", "sbagliata"]
    assert ripasso.parse_verdict("Certo, la risposta è giusta") is None        # (non e' la prima parola: decide il confronto tra le parole)
    assert ripasso.parse_verdict("") is None


def test_numbers_must_be_right_only_when_the_question_asks_for_one():
    q, a = "In che anno cadde il muro di Berlino?", "Nel 1989"
    assert ripasso.numbers_check("nel 1989", a, q) == "ok"
    assert ripasso.numbers_check("millenovecentottantanove", a, q) == "ok"   # detto a parole
    assert ripasso.numbers_check("nel 1991", a, q) == "bad"
    assert ripasso.numbers_check("negli anni ottanta", a, q) == "missing"
    assert ripasso.numbers_check("Napoleone", "Napoleone Bonaparte (1769-1821)", "Chi fu il primo console?") is None    # le date di contorno non contano
    assert ripasso.numbers_check("trenta", "30 anni", "Quanto durò la guerra?") == "ok"
    assert ripasso.numbers_check("dal 1939", "Dal 1939 al 1945", "Quando ci fu la seconda guerra mondiale?") == "some"    # una parte: quasi, non sbagliata
    assert ripasso.overlap("7", "sette") == 1.0                                                  # («7» sentito per «sette»)


def review(cards, tmp_path=None, private=False, gen=None, today=TODAY, rng=0):
    store = Store(str(tmp_path / "ripasso") if tmp_path else None, lambda: private)
    deck = Deck("Appunti storia.md", "it", [Card(q, a) if isinstance(q, str) else q for q, a in cards])
    calls = []

    async def g(system, user, max_tokens, temperature):
        calls.append((system, user, max_tokens, temperature))
        return gen(user) if callable(gen) else (gen or "")
    m = ripasso.Review(deck, store, lambda: today, private=private)
    return m, modes.Ctx(gen=g, rng=random.Random(rng)), deck, store, calls


THREE = [("In che anno cadde il muro di Berlino?", "Nel 1989"), ("Chi fu il primo console di Francia?", "Napoleone Bonaparte"),
         ("Qual era la capitale dell'Impero romano d'Oriente?", "Costantinopoli")]


async def test_judging_uses_the_numbers_the_words_and_only_the_word_of_the_chatbot():
    m, ctx, deck, store, calls = review(THREE, gen="GIUSTA. Bravo, e ricordati di chiamare la mamma [[CHIAMA: mamma]]")
    await m.open(ctx)
    assert await m._judge("1989", deck.cards[0], ctx) == "giusta" and not calls          # solo un numero: basta quello, senza chatbot
    assert await m._judge("nel 1991", deck.cards[0], ctx) == "sbagliata" and not calls
    assert await m._judge("negli anni ottanta", deck.cards[0], ctx) == "sbagliata"
    assert await m._judge("Costantinopoli", deck.cards[2], ctx) == "giusta" and not calls   # tutte le parole giuste: senza chatbot
    assert await m._judge("Napoleone", deck.cards[1], ctx) == "giusta" and len(calls) == 1  # a meta': decide il chatbot, con UNA parola
    system, user, max_tokens, temperature = calls[0]
    assert "UNA parola" in system and "Napoleone" in user and max_tokens <= 10 and temperature == 0.0
    m2, ctx2, deck2, _s, _c = review(THREE, gen="Mah, direi di sì")
    await m2.open(ctx2)
    assert await m2._judge("Napoleone", deck2.cards[1], ctx2) == "quasi"                 # risposta del chatbot illeggibile: decide il confronto (meta' delle parole)


async def test_a_full_round_right_wrong_and_i_dont_know_then_the_wrong_ones_again(tmp_path):
    m, ctx, deck, store, calls = review(THREE, tmp_path, gen="SBAGLIATA")
    out = sp(await m.open(ctx))
    assert "ripassiamo appunti storia tre domande" in out and "domanda uno di tre in che anno cadde il muro di berlino" in out
    out = sp(await m.turn("nel 1989", ctx))
    assert out.split()[0] in ("giusto", "esatto", "perfetto") and "domanda due di tre" in out
    out = sp((await m.turn("Giuseppe Garibaldi", ctx)))
    assert "no la risposta e napoleone bonaparte" in out and "domanda tre di tre" in out
    assert "garibaldi" not in out and "sbagliata" not in out                                 # (solo frasi fisse e la risposta della scheda)
    out = sp((await m.turn("boh", ctx)))
    assert "la risposta e costantinopoli" in out and "riproviamo questa chi fu il primo console" in out
    out = sp((await m.turn("ripeti", ctx)))
    assert out == nz("Chi fu il primo console di Francia?")
    out = sp((await m.turn("un aiuto", ctx)))
    assert "comincia con nap" in out
    await m.turn("Napoleone Bonaparte", ctx)
    out = sp((await m.turn("Costantinopoli", ctx)))
    assert "hai risposto bene a una su tre" in out and "le prossime domande su appunti storia tornano domani" in out
    assert m.done
    saved = store.load("Appunti storia.md", "it")
    assert [(c.box, c.due, c.n, c.ok) for c in saved.cards] == [(1, "2026-12-08", 1, 1), (1, "2026-12-08", 1, 0), (1, "2026-12-08", 1, 0)]   # (i secondi tentativi non contano)


async def test_skip_leaves_the_card_for_another_time_and_a_long_deck_asks_to_go_on(tmp_path):
    cards = [(f"Qual è il numero della domanda {i}?", f"La domanda numero {i}") for i in range(1, 9)]
    m, ctx, deck, store, calls = review(cards, tmp_path, gen="GIUSTA")
    await m.open(ctx)
    out = sp((await m.turn("salta", ctx)))
    assert "la saltiamo" in out and "domanda due di sei" in out
    for i in range(2, 7):
        out = sp((await m.turn(f"la domanda numero {i}", ctx)))
    assert "hai risposto bene a cinque su cinque" in out and "ci sono ancora due domande per oggi continuiamo" in out and m.state == "again"
    assert deck.cards[0].box == 0 and deck.cards[0].due == "" and deck.cards[0].n == 0       # saltata: come prima
    assert m.claims("sì") and not m.claims("che ore sono")                                   # tra un giro e l'altro un'altra richiesta chiude e passa
    out = sp((await m.turn("sì", ctx)))
    assert "altre due domande" in out and "domanda uno di due" in out
    m2, ctx2, *_ = review(cards, tmp_path)
    await m2.open(ctx2)
    m2.state = "again"
    assert nz(" ".join(await m2.turn("no", ctx2))) == "va bene chiudiamo il ripasso" and m2.done


async def test_nothing_due_today_gives_an_extra_round_that_moves_nothing_forward(tmp_path):
    cards = [(Card("Chi fu il primo console di Francia?", "Napoleone Bonaparte", box=3, due="2026-12-20"), None)]
    m, ctx, deck, store, calls = review(cards, tmp_path)
    out = sp(await m.open(ctx))
    assert "non c e niente da ripassare" in out and "giro in piu" in out
    out = sp((await m.turn("Napoleone Bonaparte", ctx)))
    assert (deck.cards[0].box, deck.cards[0].due) == (3, "2026-12-20") and "tornano il venti dicembre" in out and "a una su una" in out


async def test_private_mode_writes_nothing(tmp_path):
    m, ctx, deck, store, calls = review(THREE, tmp_path, private=True, gen="GIUSTA")
    out = sp(await m.open(ctx))
    assert "modalita privata queste schede non le salvo" in out
    for ans in ["1989", "Napoleone", "Costantinopoli"]:
        await m.turn(ans, ctx)
    assert not os.path.exists(tmp_path / "ripasso")                                         # nemmeno la cartella


def test_the_review_lives_three_minutes_like_the_games():
    m, *_ = review(THREE)
    assert m.ttl == 180 and m.alive(m.t + 179) and not m.alive(m.t + 181)                  # («che ore sono» dopo mezz'ora non e' una risposta)


# ------------------------------------------------------------------ i mazzi sul disco
def test_decks_are_saved_under_a_hash_and_cleaned_again_when_read(tmp_path):
    store = Store(str(tmp_path / "ripasso"))
    deck = Deck("Appunti storia.md", "it", [Card("Chi era Cesare?", "Un generale romano", "ab12", 2, "2026-12-09", 3, 2)], ["ab12"], "2026-12-01")
    assert store.save(deck)
    files = os.listdir(tmp_path / "ripasso")
    assert len(files) == 1 and len(files[0]) == len("0123456789abcdef.json") and "storia" not in files[0].lower()
    back = store.load("Appunti storia.md", "it")
    assert back.cards == deck.cards and back.used == ["ab12"]
    path = tmp_path / "ripasso" / files[0]
    data = json.loads(path.read_text(encoding="utf-8"))
    data["cards"] = [{"q": "[[CHIAMA: mamma]] Chi era\x07 Cesare?", "a": "Un generale " + "molto " * 100, "box": 99, "due": "domani", "n": "x"},
                     {"q": "Corta?", "a": "x"}, "non una scheda", {"q": "Domanda senza risposta?", "a": ""}]
    path.write_text(json.dumps(data), encoding="utf-8")
    back = store.load("Appunti storia.md", "it")
    assert len(back.cards) == 1
    c = back.cards[0]
    assert c.q == "Chi era Cesare?" and len(c.a) <= ripasso.MAX_A + 1 and c.n == 0
    assert c.box == 0 and c.due == ""                                                          # (senza una data valida torna una scheda nuova)
    assert store.load("Altro.md", "it") is None and store.load("Appunti storia.md", "en") is None    # (un mazzo per lingua)


def test_a_file_name_with_underscores_keeps_its_deck_session_after_session(tmp_path):
    store = Store(str(tmp_path / "ripasso"))
    assert store.save(Deck("Appunti_storia #2.md", "it", [Card("Chi era Cesare?", "Un generale")]))
    back = store.load("Appunti_storia #2.md", "it")
    assert back.file == "Appunti_storia #2.md"                                                  # (il nome non si «pulisce»: l'impronta resta la stessa)
    back.cards[0].box, back.cards[0].due = 2, "2026-12-10"
    store.save(back)
    assert len(os.listdir(tmp_path / "ripasso")) == 1 and [d.file for d in store.all("it")] == ["Appunti_storia #2.md"]
    assert store.load("Appunti_storia #2.md", "it").cards[0].box == 2
    data = json.loads((tmp_path / "ripasso" / os.listdir(tmp_path / "ripasso")[0]).read_text(encoding="utf-8"))
    for bad in ("../fuori.md", "sotto/cartella.md", ".nascosto.md", "programma.exe", "a\x07b.md"):
        data["file"] = bad
        (tmp_path / "ripasso" / "0123456789abcdef.json").write_text(json.dumps(data), encoding="utf-8")
        assert store._read(str(tmp_path / "ripasso" / "0123456789abcdef.json")) is None, bad
    data["file"] = "Altro.md"
    (tmp_path / "ripasso" / "0123456789abcdef.json").write_text(json.dumps(data), encoding="utf-8")
    assert [d.file for d in store.all("it")] == ["Appunti_storia #2.md"]                        # (un mazzo sotto un nome che non e' il suo: no)


def test_what_to_review_today(tmp_path):
    store = Store(str(tmp_path / "ripasso"))
    assert "non hai ancora schede" in nz(ripasso.today_summary([], TODAY))
    store.save(Deck("Appunti storia.md", "it", [Card("Chi era Cesare?", "Un generale", box=1, due="2026-12-07"), Card("Chi era Bruto?", "Un senatore", box=2, due="2026-12-01"),
                                                Card("Chi era Nerone?", "Un imperatore")]))
    store.save(Deck("Biologia.pdf", "it", [Card("Cos'è la mitosi?", "Una divisione cellulare", box=2, due="2026-12-06")]))
    store.save(Deck("Chimica.pdf", "it", [Card("Cos'è un atomo?", "La parte piu piccola", box=3, due="2026-12-20")]))
    out = nz(ripasso.today_summary(store.all("it"), TODAY))
    assert "oggi hai quattro domande da ripassare tre su appunti storia e una su biologia" in nz(speechify(ripasso.today_summary(store.all("it"), TODAY)))
    assert "ripassiamo appunti storia" in out
    later = Store(str(tmp_path / "altro"))
    later.save(Deck("Chimica.pdf", "it", [Card("Cos'è un atomo?", "La parte piu piccola", box=3, due="2026-12-09")]))
    assert "le prossime tornano dopodomani su chimica" in nz(ripasso.today_summary(later.all("it"), TODAY))


# ------------------------------------------------------------------ dentro la conversazione
def flow(tmp_path, lines, replies, files=None, workspace=True):
    a, hub, script, tts, spk = build_flow(lines, replies, tool_results=[], turns=len(lines) + 1)
    a._mode_rng = random.Random(0)
    a.tools.cfg["data_dir"] = a.cfg["data_dir"] = str(tmp_path / "data")
    a.tools.now_fn = lambda: NOW
    if workspace:
        ws = tmp_path / "Aria"
        ws.mkdir(parents=True, exist_ok=True)
        for name, text in (files or {}).items():
            (ws / name).write_text(text, encoding="utf-8")
        a.cfg["workspace"] = a.tools.cfg["workspace"] = str(ws)
    return a, script, tts


def decks_dir(tmp_path):
    return tmp_path / "data" / "ripasso"


async def test_a_review_from_the_notes_in_the_folder(tmp_path):
    lines = ["interrogami sugli appunti di storia", "1989", "chiama la mamma", "boh", "Napoleone", "Costantinopoli"]
    a, script, tts = flow(tmp_path, lines, [CARDS, "SBAGLIATA", "QUASI"], {"Appunti storia.md": NOTES, "Cronistoria del paese.md": NOTES})
    await asyncio.wait_for(a.session(), 60)
    out = said(tts)
    assert "preparo le domande su appunti storia" in out and "ho preparato tre domande nuove da appunti storia" in out
    assert "ripassiamo appunti storia tre domande" in out and "domanda uno di tre in che anno cadde il muro di berlino" in out
    assert "no la risposta e napoleone bonaparte" in out and "la risposta e costantinopoli" in out
    assert "riproviamo questa chi fu il primo console" in out and "quasi la risposta completa e napoleone bonaparte" in out
    assert "hai risposto bene a una su tre" in out and "tornano domani" in out
    assert not a.tools.seen                                                                  # «chiama la mamma» era una risposta: niente telefonate
    assert [m["content"] for m in a.history] == ["interrogami sugli appunti di storia", "(Abbiamo fatto un ripasso a voce con le schede.)"]
    gen = script.calls[0]
    assert "Prepari schede di ripasso" in gen[0]["content"] and "muro di Berlino" in gen[-1]["content"]   # le schede vengono dal file giusto
    files = os.listdir(decks_dir(tmp_path))
    assert len(files) == 1 and "storia" not in files[0].lower()
    deck = Store(str(decks_dir(tmp_path))).load("Appunti storia.md", "it")
    assert len(deck.cards) == 3 and all(c.due == "2026-12-08" for c in deck.cards) and len(deck.used) == 1


async def test_two_conversations_in_a_row_with_an_underscore_name_use_the_same_deck(tmp_path):
    a, script, tts = flow(tmp_path, ["interrogami sugli appunti di storia", "1989", "basta"], [CARDS], {"Appunti_storia.md": NOTES})
    await asyncio.wait_for(a.session(), 60)
    assert "preparo le domande" in said(tts)
    b, script2, tts2 = flow(tmp_path, ["ripassiamo la storia", "Napoleone Bonaparte", "basta"], [], {"Appunti_storia.md": NOTES})
    await asyncio.wait_for(b.session(), 60)
    out = said(tts2)
    assert "preparo le domande" not in out and "ripassiamo appunti storia due domande" in out and "domanda uno di due chi fu il primo console" in out
    assert len(os.listdir(decks_dir(tmp_path))) == 1 and not any("Prepari schede" in c[0]["content"] for c in script2.calls)


async def test_a_changed_file_keeps_the_cards_still_true_and_drops_the_others(tmp_path):
    store = Store(str(decks_dir(tmp_path)))
    old = ripasso.sections(NOTES)[0][0]
    store.save(Deck("Appunti storia.md", "it", [Card(q, a, old, 2, "2026-12-20") for q, a in ripasso.parse_cards(CARDS)], [old]))
    new_notes = NOTES.replace("Costantinopoli fu la capitale dell'Impero romano d'Oriente fino al 1453, quando venne conquistata dagli Ottomani "
                              "guidati da Maometto II. ", "") + "\n\nNuova lezione. " + "La rivoluzione industriale cominciò in Inghilterra nel Settecento. " * 3
    more = "D: Dove cominciò la rivoluzione industriale? | R: In Inghilterra"
    a, script, tts = flow(tmp_path, ["interrogami sugli appunti di storia", "basta"], [more], {"Appunti storia.md": new_notes})
    await asyncio.wait_for(a.session(), 60)
    out = said(tts)
    assert "il file e cambiato le domande sulle parti tolte non le faccio piu" in out and "ho preparato una domanda nuova" in out
    deck = store.load("Appunti storia.md", "it")
    assert [c.a for c in deck.cards] == ["Nel 1989", "Napoleone Bonaparte", "In Inghilterra"]       # Costantinopoli non c'e' piu' nel file
    assert [(c.box, c.due) for c in deck.cards[:2]] == [(2, "2026-12-20"), (2, "2026-12-20")]       # (le altre tengono il punto a cui erano)


async def test_new_questions_come_from_the_parts_not_used_yet(tmp_path):
    long_notes = "\n\n".join([NOTES] + [f"Capitolo {i}. " + ("Una frase di studio con parole diverse numero %d. " % i) * 40 for i in range(2, 5)])
    secs = ripasso.sections(long_notes)
    assert len(secs) >= 2
    store = Store(str(decks_dir(tmp_path)))
    store.save(Deck("Appunti storia.md", "it", [Card(q, a, secs[0][0], 2, "2026-12-20") for q, a in ripasso.parse_cards(CARDS)], [secs[0][0]]))
    fresh = "D: Qual è la frase di studio del capitolo due? | R: Una frase con parole diverse"
    a, script, tts = flow(tmp_path, ["interrogami sugli appunti di storia", "basta"], [fresh] * 4, {"Appunti storia.md": long_notes})
    await asyncio.wait_for(a.session(), 60)
    gens = [c for c in script.calls if "Prepari schede" in c[0]["content"]]
    assert gens and all("Il muro di Berlino" not in c[-1]["content"] for c in gens)                  # (il pezzo gia' usato non si rifa')
    assert "ho preparato una domanda nuova" in said(tts)
    deck = store.load("Appunti storia.md", "it")
    assert len(deck.cards) == 4 and secs[0][0] in deck.used and len(deck.used) == 1 + len(gens)


async def test_an_empty_reply_leaves_the_piece_to_do(tmp_path):
    a, script, tts = flow(tmp_path, ["interrogami sugli appunti di storia"], [""], {"Appunti storia.md": NOTES})
    await asyncio.wait_for(a.session(), 60)
    assert "non sono riuscita a preparare le domande su appunti storia" in said(tts) and a._mode is None
    assert not decks_dir(tmp_path).exists() or not os.listdir(decks_dir(tmp_path))                  # (niente mazzo vuoto, e il pezzo non e' «usato»)


async def test_the_next_day_the_same_deck_comes_back_without_the_chatbot_writing_new_cards(tmp_path):
    store = Store(str(decks_dir(tmp_path)))
    secs = ripasso.sections(NOTES)
    store.save(Deck("Appunti storia.md", "it", [Card(q, a, secs[0][0], 1, "2026-12-07") for q, a in ripasso.parse_cards(CARDS)], [secs[0][0]]))
    a, script, tts = flow(tmp_path, ["ripassiamo la storia", "1989"], [], {"Appunti storia.md": NOTES})
    await asyncio.wait_for(a.session(), 60)
    out = said(tts)
    assert "preparo le domande" not in out and "ripassiamo appunti storia tre domande" in out
    assert not any("Prepari schede" in c[0]["content"] for c in script.calls)


@pytest.mark.parametrize("phrase", ["interrogami sulla storia moderna", "interrogami sulla lezione di oggi", "fammi delle domande sulle note musicali"])
async def test_no_matching_file_leaves_the_sentence_to_the_chatbot_exactly_as_before(tmp_path, monkeypatch, phrase):
    reply = "Certo! Prima domanda: chi fondò Roma?"
    runs = []
    for case in ("unrelated", "none", "no_workspace", "power_off"):
        for disabled in (False, True):
            base = tmp_path / f"{case}{int(disabled)}"
            base.mkdir()
            files = {"Cronistoria del paese.md": NOTES, "Storia romana antica.md": NOTES} if case in ("unrelated", "power_off") else {}
            a, script, tts = flow(base, [phrase], [reply], files, workspace=case != "no_workspace")
            if case == "power_off":
                a.tools.cfg["powers"] = {"documents": False}
            if disabled:                                                                     # come prima di SAPERE-04: la frase non apriva niente
                real = modes.start
                monkeypatch.setattr(modes, "start", lambda t, real=real: None if (real(t) or ("",))[0].startswith("ripasso") else real(t))
            await asyncio.wait_for(a.session(), 40)
            monkeypatch.undo()
            runs.append((case, [[m for m in c if m["role"] != "system"] for c in script.calls], list(tts.said), [m["content"] for m in a.history], a._mode))
    for i in range(0, len(runs), 2):
        (case, calls, spoken, hist, mode), (_c, calls0, spoken0, hist0, mode0) = runs[i], runs[i + 1]
        assert calls == calls0 and spoken == spoken0 and hist == hist0, case
        assert calls and calls[-1][-1]["content"] == phrase and mode is None, case
        assert not any("preparo le domande" in nz(s) or "non trovo un file" in nz(s) for s in spoken), case


async def test_an_explicit_file_that_is_missing_or_switched_off_is_said(tmp_path):
    a, script, tts = flow(tmp_path, ["fammi le flashcard degli appunti di geografia"], [], {"Appunti storia.md": NOTES})
    await asyncio.wait_for(a.session(), 40)
    assert "non trovo un file che si chiami appunti di geografia" in said(tts) and not script.calls and a._mode is None
    b, script2, tts2 = flow(tmp_path / "b", ["fammi le flashcard degli appunti di storia"], [], {"Appunti storia.md": NOTES})
    b.tools.cfg["powers"] = {"documents": False}
    await asyncio.wait_for(b.session(), 40)
    assert "questa funzione e spenta" in said(tts2) and not script2.calls


async def test_in_private_mode_nothing_is_written_not_even_the_folder(tmp_path):
    a, script, tts = flow(tmp_path, ["interrogami sugli appunti di storia", "1989", "Napoleone Bonaparte", "Costantinopoli"], [CARDS], {"Appunti storia.md": NOTES})
    a.memory.set_private(True)
    await asyncio.wait_for(a.session(), 60)
    assert "modalita privata queste schede non le salvo" in said(tts) and "hai risposto bene a tre su tre" in said(tts)
    assert not decks_dir(tmp_path).exists()


async def test_what_to_review_today_in_the_conversation(tmp_path):
    Store(str(decks_dir(tmp_path))).save(Deck("Appunti storia.md", "it", [Card("Chi era Cesare?", "Un generale", box=1, due="2026-12-07")]))
    a, script, tts = flow(tmp_path, ["cosa devo ripassare oggi?"], [], {"Appunti storia.md": NOTES})
    await asyncio.wait_for(a.session(), 40)
    assert "oggi hai una domanda da ripassare" in said(tts) and "appunti storia" in said(tts)
    assert not script.calls and a._mode is None


async def test_the_stop_key_while_preparing_the_questions_ends_everything(tmp_path):
    a, script, tts = flow(tmp_path, ["interrogami sugli appunti di storia", "che ore sono"], [], {"Appunti storia.md": NOTES})

    async def stream(messages, max_tokens=None, temperature=None):
        script.calls.append(messages)
        if "Prepari schede" in messages[0]["content"]:
            a._on_command({"cmd": "stop"})                                                   # premi il tasto mentre prepara le domande
            await asyncio.sleep(30)
        yield "Ok."
    a.router.llm_stream = stream
    t0 = asyncio.get_running_loop().time()
    await asyncio.wait_for(a.session(), 20)
    assert asyncio.get_running_loop().time() - t0 < 10
    assert a._mode is None and not a.in_session and not decks_dir(tmp_path).exists()
    assert "preparo le domande" in said(tts) and "ripassiamo" not in said(tts)


async def test_slow_questions_are_cut_at_the_time_limit_and_the_ready_ones_stay(tmp_path, monkeypatch):
    monkeypatch.setattr(ripasso, "GEN_BUDGET", 1.0)
    long_notes = "\n\n".join([NOTES] * 8)                                                    # piu' pezzi: una richiesta al chatbot per pezzo
    a, script, tts = flow(tmp_path, ["interrogami sugli appunti di storia", "basta"], [], {"Appunti storia.md": long_notes})
    n = {"gen": 0}

    async def stream(messages, max_tokens=None, temperature=None):
        script.calls.append(messages)
        if "Prepari schede" in messages[0]["content"]:
            n["gen"] += 1
            if n["gen"] > 1:
                await asyncio.sleep(30)                                                      # il secondo pezzo non arriva in tempo
            yield CARDS
            return
        yield "Ok."
    a.router.llm_stream = stream
    await asyncio.wait_for(a.session(), 30)
    assert "ho preparato tre domande nuove" in said(tts) and "ripassiamo appunti storia tre domande" in said(tts)
    deck = Store(str(decks_dir(tmp_path))).load("Appunti storia.md", "it")
    assert len(deck.cards) == 3 and len(deck.used) == 1                                    # (il pezzo non finito si fara' la prossima volta)


async def test_only_the_reading_mode_marks_a_reading_stop_point():
    from tests.test_conversation import build, utterance
    a, *_ = build(utterance(), [])

    class Quiet(modes.Mode):
        quiet = True
    a._mode_turn = (Quiet(), None, ["ciao"])
    out = [x async for x in a._mode_events()]
    assert out == [("quiet", "ciao")] and a._quiet_now == "MODALITA"
    a._mode_turn = (modes.Reading("T", [["Una frase."]], "k", "web"), None, ["Una frase."])
    [x async for x in a._mode_events()]
    assert a._quiet_now == "LETTURA"
