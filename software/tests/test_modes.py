"""Blocco 5 — le modalità: cucina passo passo (SAPERE-07) e indovinelli (SAPERE-11), e le regole comuni: le frasi in modalità non vanno nella
cronologia del chatbot, non insegnano niente alla memoria, non diventano comandi; «basta» e le frasi d'uscita chiudono; un gioco ancora aperto
si annuncia; la cucina finisce da sola all'ultimo passo. Niente audio vero né modelli: voce, microfono e chatbot finti."""
import asyncio
import importlib
import json
import os
import random

import pytest

from aria import i18n, modes
from aria.textutil import normalize
from tests.test_human_flow import ScriptedTools, build_flow


@pytest.fixture(autouse=True)
def _italian(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))                     # (la cartella di Aria deve stare dentro la Home)
    i18n.set_language("it")
    yield
    i18n.set_language("it")


RECIPE = """# Spaghetti alla carbonara

Un classico romano.

## Ingredienti
- 320 g di spaghetti
- 150 g di guanciale
- 4 tuorli
- 50 g di pecorino
- pepe nero

## Preparazione
1. Taglia il guanciale a listarelle e rosolalo in padella senza olio per 8-10 minuti.
2. Sbatti i tuorli con il pecorino e il pepe.
3. Cuoci gli spaghetti in acqua salata per 10 minuti.
4. Scola la pasta e mantecala fuori dal fuoco con le uova e il guanciale.

## Consigli
- Non far cuocere le uova.
"""


# ------------------------------------------------------------------ la ricetta
def test_a_recipe_written_by_aria_is_read_as_title_ingredients_and_steps():
    r = modes.parse_recipe(RECIPE, "Ricetta carbonara")
    assert r.title == "Spaghetti alla carbonara"
    assert r.ingredients == ["320 g di spaghetti", "150 g di guanciale", "4 tuorli", "50 g di pecorino", "pepe nero"]
    assert len(r.steps) == 4 and r.steps[0].startswith("Taglia il guanciale") and r.steps[3].startswith("Scola la pasta")
    assert not any("Non far cuocere" in s for s in r.steps)                    # i consigli non sono passi


def test_steps_written_as_paragraphs_or_numbered_without_titles_also_work():
    r = modes.parse_recipe("Pasta al pomodoro\n\nProcedimento:\nMetti a bollire l'acqua.\n\nIntanto scalda il sugo per 5 minuti.\n\nScola e condisci.", "Pasta")
    assert r.steps == ["Metti a bollire l'acqua.", "Intanto scalda il sugo per 5 minuti.", "Scola e condisci."]
    r2 = modes.parse_recipe("1. Accendi il forno.\n2. Inforna per mezz'ora.\n3. Sforna.", "Torta")
    assert r2.steps == ["Accendi il forno.", "Inforna per mezz'ora.", "Sforna."] and r2.title == "Torta"
    assert modes.parse_recipe("Lista della spesa: latte, pane.", "Spesa") is None


@pytest.mark.parametrize("step,sec", [("rosola per 8-10 minuti", 480), ("cuoci 10 minuti", 600), ("inforna per mezz'ora", 1800), ("lascia riposare un'ora", 3600),
                                      ("in forno per 2 ore", 7200), ("lascia riposare un quarto d'ora", 900), ("cuoci per dieci minuti", 600),
                                      ("bake for 25 minutes", 1500), ("simmer for half an hour", 1800), ("mescola bene", None), ("frulla per 10 secondi", None)])
def test_how_long_a_step_lasts(step, sec):
    assert modes.step_seconds(step) == sec


# ------------------------------------------------------------------ l'avvio (rigido) e le parole delle modalità
@pytest.mark.parametrize("text,want", [("cuciniamo la carbonara", ("cucina", "carbonara")), ("Aria, cuciniamo insieme la pasta al pomodoro", ("cucina", "pasta al pomodoro")),
                                       ("cuciniamo", ("cucina", None)), ("leggimi la ricetta passo passo", ("cucina", None)),
                                       ("leggimi la ricetta della carbonara passo passo", ("cucina", "carbonara")), ("guidami nella ricetta del tiramisù", ("cucina", "tiramisu")),
                                       ("aiutami a cucinare le lasagne", ("cucina", "lasagne")), ("fammi un indovinello", ("indovinelli", None)),
                                       ("mi dici un indovinello?", ("indovinelli", None)), ("indovinello", ("indovinelli", None)), ("giochiamo agli indovinelli", ("indovinelli", None))])
def test_what_opens_a_mode(text, want):
    assert modes.start(text) == want


@pytest.mark.parametrize("text", ["cuciniamo qualcosa?", "prepariamo la valigia", "ieri abbiamo cucinato la carbonara", "che ricetta mi consigli?", "dimmi la ricetta della carbonara",
                                  "scrivimi la ricetta della carbonara in un file", "mi racconti una barzelletta?", "chi ha inventato gli indovinelli?", "aiutami a fare i compiti"])
def test_what_does_not_open_a_mode(text):
    assert modes.start(text) is None


def test_english_openings():
    i18n.set_language("en")
    assert modes.start("let's cook carbonara") == ("cucina", "carbonara")
    assert modes.start("walk me through the recipe") == ("cucina", None)
    assert modes.start("tell me a riddle") == ("indovinelli", None)
    assert modes.start("what's a good recipe for dinner?") is None and modes.start("I love riddles and puzzles") is None


def _corpus():
    """Tutte le frasi delle prove (italiane e inglesi): comandi, chiacchiere, frasi che non sono comandi."""
    import sys
    sys.path.insert(0, os.path.join(os.path.dirname(__file__)))
    it, en = set(), set()

    def strings(obj):
        if isinstance(obj, str):
            yield obj
        elif isinstance(obj, (list, tuple)):
            if obj and isinstance(obj[0], str) and len(obj) in (2, 3) and isinstance(obj[1], (str, type(None))) and (len(obj) == 2 or isinstance(obj[2], list)):
                yield obj[0]
                return
            for x in obj:
                yield from strings(x)
    for i in ["", "2", "3", "4", "5", "6", "7", "8"]:
        m = importlib.import_module(f"intent_corpus{i}")
        for name in dir(m):
            if name.isupper() and name != "FILES":
                for s in strings(getattr(m, name)):
                    (en if name.endswith("_EN") else it).add(s)
    here = os.path.dirname(__file__)
    it |= set(json.load(open(os.path.join(here, "chat_sentences.json"), encoding="utf-8")))
    for fn in ("positives_en.txt", "negatives_en.txt"):
        for line in open(os.path.join(here, fn), encoding="utf-8"):
            line = line.strip()
            if line:
                en.add(line.split("|", 1)[1] if "|" in line and line.split("|", 1)[0].isupper() else line)
    return sorted(it), sorted(en)


# frasi delle prove che aprono una modalità o sono sue, e devono esserlo (elenco esplicito: tutto il resto no)
EXPECTED_START = {"let's play a game"}                         # (in negatives_en: intent.detect resta None; qui apre la scelta del gioco, ed e' giusto)
EXPECTED_EXIT_IT = {"lascia perdere", "lascia stare", "lasciamo perdere", "lasciamo stare", "fine", "esci", "chiudi"}
EXPECTED_EXIT_EN = {"never mind", "forget it", "exit", "quit"}
COOK_WORDS_IT = {"avanti", "e poi", "poi", "dopo", "fatto", "ripeti", "come", "cosa", "indietro", "torna indietro", "continua", "vai avanti", "finito", "ho finito",
                 "prossimo", "successivo", "via", "parti", "timer", "ingredienti", "e adesso", "e ora", "dove siamo", "eh", "scusa", "prego",
                 "next", "previous", "start", "i didn t hear you", "excuse me", "one more time"}             # (parole inglesi e richieste di ripetere: anche loro)
COOK_WORDS_EN = {"next", "repeat", "back", "go back", "done", "go", "start", "continue", "what", "sorry", "pardon", "huh", "eh", "previous", "then what", "and then",
                 "what now", "timer", "ingredients", "go on", "carry on", "keep going", "move on", "i m done", "i didn t hear you", "excuse me", "one more time"}


def test_no_sentence_of_the_corpora_opens_a_mode_by_mistake():
    it, en = _corpus()
    hits = [s for s in it if modes.start(s) is not None and s not in EXPECTED_START]
    i18n.set_language("en")
    hits += [s for s in en if modes.start(s) is not None and s not in EXPECTED_START]
    assert hits == [], hits


def test_exit_phrases_are_strict_on_the_corpora():
    it, en = _corpus()
    hits = [s for s in it if modes.is_exit(s) and modes._t(s) not in EXPECTED_EXIT_IT]
    i18n.set_language("en")
    hits += [s for s in en if modes.is_exit(s) and modes._t(s) not in EXPECTED_EXIT_EN]
    assert hits == [], hits


def test_cooking_takes_only_its_own_words_from_the_corpora():
    r = modes.parse_recipe(RECIPE)
    it, en = _corpus()
    c = modes.Cooking(r)
    hits = [s for s in it if c.claims(s) and modes._t(s) not in COOK_WORDS_IT]
    i18n.set_language("en")
    c = modes.Cooking(r)
    hits += [s for s in en if c.claims(s) and modes._t(s) not in COOK_WORDS_EN]
    assert hits == [], hits


# ------------------------------------------------------------------ cucina, dentro la conversazione
def cook_flow(tmp_path, lines, recipe=RECIPE, tool_results=None):
    a, hub, script, tts, spk = build_flow(lines, [], tool_results=tool_results or [], turns=len(lines) + 1)
    ws = tmp_path / "Aria"
    ws.mkdir(exist_ok=True)
    if recipe is not None:
        (ws / "Ricetta carbonara.md").write_text(recipe, encoding="utf-8")
    a.cfg["workspace"] = a.tools.cfg["workspace"] = str(ws)
    return a, script, tts


def nz(text: str) -> str:
    return " ".join(normalize(text).split())


def said(tts) -> str:
    return nz(" ".join(tts.said))


async def test_cooking_step_by_step_with_a_timer_and_it_ends_by_itself(tmp_path):
    lines = ["cuciniamo la carbonara", "avanti", "via", "avanti", "ripeti", "ingredienti", "indietro", "avanti", "avanti", "avanti", "avanti"]
    a, script, tts = cook_flow(tmp_path, lines, tool_results=["Ok, otto minuti, per la carbonara, passo 1."])
    await asyncio.wait_for(a.session(), 60)
    out = said(tts)
    assert "sono quattro passi" in out and "ti servono" in out and "guanciale" in out
    assert "passo uno taglia il guanciale" in out and "dimmi via e metto un timer di otto minuti" in out
    assert [(c.name, c.arg) for c in a.tools.seen] == [("TIMER", "8 minuti | Spaghetti alla carbonara, passo 1")]      # solo il timer chiesto con «via»
    assert out.count("sbatti i tuorli") == 3                                   # detto, ripetuto, e di nuovo dopo «indietro» + «avanti»
    assert "e l ultimo passo" in out and "buon appetito" in out
    assert a._mode is None                                                     # dopo l'ultimo passo la ricetta si chiude: «avanti» torna alla musica
    assert not script.calls                                                    # niente chatbot
    assert [m["content"] for m in a.history] == ["cuciniamo la carbonara", a.history[1]["content"]]
    assert a.history[1]["content"].startswith("(Ti sto guidando nella ricetta")   # il chatbot sa che c'e', ma non vede i passi


async def test_while_cooking_other_requests_pass_as_usual(tmp_path):
    a, script, tts = cook_flow(tmp_path, ["cuciniamo la carbonara", "metti un timer di 5 minuti", "avanti"], tool_results=["Ok, cinque minuti."])
    await asyncio.wait_for(a.session(), 40)
    assert [c.name for c in a.tools.seen] == ["TIMER"] and a.tools.seen[0].arg.startswith("5 minuti")
    assert "passo uno" in said(tts) and a._mode is not None and a._mode.name == "cucina"


async def test_after_the_recipe_next_is_music_again(tmp_path):
    short = "# Toast\n## Preparazione\n1. Tosta il pane.\n2. Metti il burro.\n"
    a, script, tts = cook_flow(tmp_path, ["cuciniamo", "avanti", "avanti", "avanti", "avanti"], recipe=short)
    (tmp_path / "Aria" / "Ricetta carbonara.md").unlink()
    (tmp_path / "Aria" / "Ricetta toast.md").write_text(short, encoding="utf-8")
    await asyncio.wait_for(a.session(), 40)
    assert "buon appetito" in said(tts)
    assert [c.name for c in a.tools.seen] == ["MUSICA"]                        # l'ultimo «avanti» e' la canzone dopo


async def test_no_recipe_in_the_folder_says_how_to_make_one(tmp_path):
    a, script, tts = cook_flow(tmp_path, ["cuciniamo il tiramisù"], recipe=None)
    await asyncio.wait_for(a.session(), 40)
    assert "non trovo la ricetta di tiramisu" in said(tts) and "scrivimi la ricetta" in said(tts)
    assert a._mode is None and not script.calls


async def test_stop_closes_the_recipe(tmp_path):
    a, script, tts = cook_flow(tmp_path, ["cuciniamo la carbonara", "avanti", "basta"])
    await asyncio.wait_for(a.session(), 40)
    assert a._mode is None and not a.in_session


# ------------------------------------------------------------------ indovinelli, dentro la conversazione
def riddle_flow(lines, seed=0, results=None):
    a, hub, script, tts, spk = build_flow(lines, [], tool_results=results or [], turns=len(lines) + 1)
    a._mode_rng = random.Random(seed)
    return a, script, tts


def first_riddle(seed=0):
    rng = random.Random(seed)
    return modes.RIDDLES_IT[rng.choice(range(len(modes.RIDDLES_IT)))]


async def test_a_riddle_a_wrong_answer_a_hint_then_the_right_answer():
    q, keys, hint = first_riddle()
    a, script, tts = riddle_flow(["fammi un indovinello", "la mamma", "sì", keys[0], "no"])
    await asyncio.wait_for(a.session(), 40)
    out = said(tts)
    assert nz(q) in out and "vuoi un indizio" in out and nz(hint) in out
    assert "ne vuoi un altro" in out and "ne hai indovinati uno su uno" in out
    assert a._mode is None and not script.calls and not a.tools.seen         # nessun comando: «la mamma» e' una risposta (sbagliata), non una telefonata
    assert [m["content"] for m in a.history] == ["fammi un indovinello", "(Abbiamo fatto qualche indovinello.)"]   # le risposte non sono in cronologia


async def test_an_answer_that_sounds_like_a_command_is_never_run_and_never_learnt():
    a, script, tts = riddle_flow(["fammi un indovinello", "chiama la mamma", "mi chiamo Pippo", "metti un timer di dieci minuti"])
    await asyncio.wait_for(a.session(), 40)
    assert not a.tools.seen and not script.calls
    assert a.memory.profile().get("name") == "Mario"                          # «mi chiamo Pippo» era una risposta al gioco: la memoria non impara
    assert "la risposta era" in said(tts)


async def test_between_two_riddles_another_request_closes_the_game_and_passes():
    q, keys, hint = first_riddle()
    a, script, tts = riddle_flow(["fammi un indovinello", "mi arrendo", "che ore sono"], results=["Sono le cinque."])
    await asyncio.wait_for(a.session(), 40)
    assert "la risposta era" in said(tts) and [c.name for c in a.tools.seen] == ["ORA"]
    assert a._mode is None


async def test_the_exit_phrase_closes_the_game():
    a, script, tts = riddle_flow(["fammi un indovinello", "smettiamo", "che ore sono"], results=["Sono le cinque."])
    await asyncio.wait_for(a.session(), 40)
    assert "basta indovinelli" in said(tts) and [c.name for c in a.tools.seen] == ["ORA"]


async def test_a_game_still_open_is_announced_at_the_next_conversation():
    a, script, tts = riddle_flow(["fammi un indovinello"])
    await asyncio.wait_for(a.session(), 40)
    assert a._mode is not None and a._mode.name == "indovinelli"             # (pensa alla risposta: la conversazione si e' chiusa, il gioco no)
    q, keys, hint = a._mode.bank[a._mode.cur]
    from tests.test_conversation import FakeSTT
    a.router.objects = lambda stage: []
    a.pending_text = keys[0]
    n = len(tts.said)
    await asyncio.wait_for(a.session(), 40)
    later = nz(" ".join(tts.said[n:]))
    assert later.startswith("stiamo ancora facendo l indovinello")             # prima di tutto dice che il gioco e' ancora aperto
    assert "giusto" in later or "esatto" in later or "bravo" in later


def test_riddle_banks_are_well_formed():
    for bank in (modes.RIDDLES_IT, modes.RIDDLES_EN):
        assert len(bank) >= 20
        for q, keys, hint in bank:
            assert q.endswith("?") and keys and hint and all(k == k.lower() for k in keys)
            assert not modes._says(q, keys)                                     # la domanda non contiene la risposta


async def test_a_riddle_asked_while_cooking_takes_the_place_of_the_recipe(tmp_path):
    a, script, tts = cook_flow(tmp_path, ["cuciniamo la carbonara", "fammi un indovinello"])
    await asyncio.wait_for(a.session(), 40)
    assert a._mode is not None and a._mode.name == "indovinelli"


# ------------------------------------------------------------------ quiz, venti domande, catena di parole, «facciamo un gioco»
@pytest.mark.parametrize("answer,opts,want", [("la seconda", ["il Po", "il Tevere", "l'Adige"], 1), ("b", ["x", "y", "z"], 1), ("il Tevere", ["il Po", "il Tevere", "l'Adige"], 1),
                                              ("dico il lago di Garda", ["il lago di Como", "il lago Maggiore", "il lago di Garda"], 2),
                                              ("trecentosessantasei", ["365", "366", "364"], 1), ("366", ["365", "366", "364"], 1),
                                              ("Leonardo", ["Michelangelo", "Raffaello", "Leonardo da Vinci"], None),
                                              ("Leonardo da Vinci", ["Michelangelo", "Raffaello", "Leonardo da Vinci"], 2), ("boh forse", ["a1", "b2", "c3"], None),
                                              ("il Po o il Tevere", ["il Po", "il Tevere", "l'Adige"], None)])
def test_quiz_answers(answer, opts, want):
    assert modes.quiz_choice(answer, opts) == want


def test_quiz_banks_are_well_formed():
    for bank in (modes.QUIZ_IT, modes.QUIZ_EN):
        assert len(bank) >= 25 and len({q for q, _o, _k in bank}) == len(bank)
        for q, opts, ok in bank:
            assert q.endswith("?") and len(opts) == 3 and 0 <= ok < 3
            for i, o in enumerate(opts):                                          # ogni risposta detta per intero si riconosce, e solo lei
                assert modes.quiz_choice(o, opts) == i, (q, o)


async def test_a_full_quiz_round_with_the_score():
    probe = modes.Quiz(random.Random(3))
    answers = []
    for idx in probe.order[:5]:                                                   # le domande che usciranno, nell'ordine
        q, opts, ok = probe.bank[idx]
        answers.append(opts[ok] if len(answers) % 2 == 0 else opts[(ok + 1) % 3])
    a, script, tts = riddle_flow(["facciamo un quiz"] + answers + ["no"], seed=3)
    await asyncio.wait_for(a.session(), 60)
    out = said(tts)
    assert "domanda uno" in out and "domanda cinque" in out and "hai fatto tre su cinque" in out
    assert a._mode is None and not script.calls and not a.tools.seen


@pytest.mark.parametrize("word,syl", [("casa", "sa"), ("gatto", "to"), ("capra", "pra"), ("pasta", "sta"), ("bagno", "gno"), ("famiglia", "glia"), ("occhio", "chio"),
                                      ("acqua", "qua"), ("idea", "a"), ("parte", "te"), ("conto", "to"), ("lampada", "da"), ("zio", "zio"), ("computer", "ter"),
                                      ("strada", "da"), ("finestra", "stra"), ("tedeschi", "schi"), ("città", "ta"), ("albero", "ro")])
def test_the_last_syllable(word, syl):
    assert modes.last_syllable(word) == syl


async def test_word_chain_her_words_follow_the_rule_and_a_wrong_word_loses():
    m = modes.WordChain(random.Random(1))
    lines = await m.open(modes.Ctx())
    need = modes.last_syllable(m.cur)
    mine = next(w for w in modes.WORDS_IT if w.startswith(need) and w != m.cur)
    out = await m.turn(mine, modes.Ctx())
    assert m.n == 2 and m.cur.startswith(modes.last_syllable(mine)) and m.cur not in (mine,)      # la sua parola comincia con l'ultima sillaba della mia
    out = await m.turn("ippopotamo" if not modes.last_syllable(m.cur).startswith("i") else "zebra", modes.Ctx())
    assert m.state == "again" and "ho vinto io" in nz(" ".join(out))
    out = await m.turn("no", modes.Ctx())
    assert m.done


async def test_twenty_questions_answers_with_one_word_and_recognises_the_guess():
    m = modes.TwentyQuestions(random.Random(2))

    async def gen(system, user, max_tokens, temperature):
        assert m.thing in system and "UNA sola" in system                       # il chatbot sa la cosa e deve rispondere con una parola
        return "Sì, certo! [[TIMER: 5 minuti]]"
    ctx = modes.Ctx(gen=gen)
    await m.open(ctx)
    assert await m.turn("è un animale?", ctx) == ["Sì."]                          # (il resto, comandi compresi, non passa)
    out = await m.turn(f"è {m.keys[0]}?", ctx)
    assert "era proprio" in nz(" ".join(out)) and m.state == "again"
    m2 = modes.TwentyQuestions(random.Random(2))
    out = await m2.turn("è grande?", modes.Ctx(gen=None))
    assert m2.done and "non riesco a pensare" in nz(" ".join(out))               # senza chatbot lo dice e chiude


async def test_lets_play_a_game_then_the_quiz():
    a, script, tts = riddle_flow(["facciamo un gioco", "il quiz", "smettiamo"])
    await asyncio.wait_for(a.session(), 40)
    out = said(tts)
    assert "cosa scegli" in out and "facciamo un quiz di cinque domande" in out and "chiudiamo il quiz" in out
    assert a._mode is None


@pytest.mark.parametrize("text,want", [("facciamo un quiz", "quiz"), ("giochiamo a venti domande", "venti"), ("catena di parole", "catena"), ("facciamo un gioco", "giochi"),
                                       ("giochiamo", "giochi"), ("fammi delle domande di cultura generale", "quiz")])
def test_game_openings(text, want):
    assert modes.start(text) == (want, None)
