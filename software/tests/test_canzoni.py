"""SAPERE-08 — il laboratorio canzoni. Le sillabe metriche contate in codice (sinalefe, tronche e sdrucciole; i casi dubbi detti come dubbi),
le rime del chatbot tenute solo se finiscono davvero uguali, il ritornello giudicato con i fatti contati in codice, la canzone scritta un verso
alla volta in file suoi («Canzone - Titolo.md», poi «… versione N.md»: mai riscritti, solo righe in fondo e copie nuove).
Mai un file indovinato: senza una canzone aperta e con piu' canzoni chiede quale; le frasi generiche senza canzone vanno al chatbot.
Modalita' privata: zero byte. Chatbot finto, Mac finto, niente rete."""
import asyncio
import os
import time

import pytest

from aria import canzoni, chains, crisis, i18n, intent, intent_en, llmintent, ripasso
from aria.canzoni import (CRIT_SYSTEM, SONG_TOOLS, count_words, diff_lines, diff_words, find_chorus, keep_rhymes, measure, parse_song, rhyme_key,
                          scheme, scheme_words, song_stem, split_answer, split_word, syllables_answer)
from aria.config import load
from aria.macos import Mac
from aria.memory import Memory
from aria.powers import ASK, PASS
from aria.textutil import ToolCall
from aria.tools import MODEL_TOOLS, SPEAK_VERBATIM, Tools
from aria.workspace import Workspace, match_file
from tests.test_human_flow import build_flow
from tests.test_memoria import real_tools
from tests.test_powers import Runner


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))                                # (la cartella di Aria deve stare nella Home)
    i18n.set_language("it")
    yield
    i18n.set_language("it")


class Gen:
    """Il chatbot finto: risponde il testo dato (o fallisce) e si segna cosa gli e' stato chiesto."""

    def __init__(self, text="", fail=False):
        self.text, self.fail, self.calls = text, fail, []

    async def __call__(self, system, user, max_tokens, temperature=None):
        self.calls.append((system, user, max_tokens, temperature))
        if self.fail:
            raise RuntimeError("niente modello")
        return self.text


def mk(tmp_path, gen=None, private=False, workspace=True):
    cfg = load()
    cfg["workspace"] = str(tmp_path / "Aria") if workspace else None
    if workspace:
        os.makedirs(cfg["workspace"], exist_ok=True)
    cfg["_config_path"] = str(tmp_path / "config.yaml")
    mem = Memory()
    if private:
        mem.set_private(True)
    t = Tools(cfg, mem)
    t.mac = Mac(runner=Runner(), platform="darwin", app_dirs=(str(tmp_path / "Apps"),))
    t.generate = gen or Gen()
    return t


def song(tmp_path, name, text):
    p = tmp_path / "Aria" / name
    p.write_text(text, encoding="utf-8")
    return p


async def run(t, arg):
    return await t.run(ToolCall("CANZONE", arg))


def tree(root) -> dict[str, bytes]:
    out = {}
    for dp, _dn, fn in os.walk(root):
        for f in fn:
            p = os.path.join(dp, f)
            with open(p, "rb") as fh:
                out[os.path.relpath(p, root)] = fh.read()
    return out


# ================================================================================= le sillabe metriche
VERSES = [
    ("Nel mezzo del cammin di nostra vita", 11, "piano"), ("Tanto gentile e tanto onesta pare", 11, "piano"),
    ("Quant'è bella giovinezza", 8, "piano"), ("che si fugge tuttavia", 8, "piano"), ("Ei fu. Siccome immobile", 7, "sdrucciolo"),
    ("ché la diritta via era smarrita", 11, "piano"), ("mi ritrovai per una selva oscura", 11, "piano"),
    ("di quei sospiri ond'io nudriva 'l core", 11, "piano"), ("Nel blu dipinto di blu", 8, "tronco"), ("All'alba vincerò", 7, "tronco"),
    ("L'albero a cui tendevi", 7, "piano"), ("Sempre caro mi fu quest'ermo colle", 11, "piano"), ("La donzelletta vien dalla campagna", 11, "piano"),
    ("Dolce e chiara è la notte e senza vento", 11, "piano"), ("Meriggiare pallido e assorto", 9, "piano"), ("La nebbia a gl'irti colli", 7, "piano"),
    ("ch'i' vi trovai", 5, "tronco"), ("la bella armonia", 6, "piano"),
]


@pytest.mark.parametrize("verse,n,end", VERSES)
def test_known_verses_have_their_metric_syllables(verse, n, end):
    m = measure(verse)
    assert m["lo"] <= n <= m["hi"] and m["end"] == end, m


@pytest.mark.parametrize("word,parts", [("amore", "a-mo-re"), ("pasta", "pa-sta"), ("acqua", "ac-qua"), ("figlio", "fi-glio"), ("aiuola", "a-iuo-la"),
                                        ("gioia", "gio-ia"), ("poesia", "po-e-si-a"), ("storia", "sto-ria"), ("faccia", "fac-cia"), ("aereo", "a-e-re-o"),
                                        ("città", "cit-tà"), ("camicia", "ca-mi-cia")])
def test_words_split_into_syllables(word, parts):
    assert "-".join(split_word(word)) == parts


@pytest.mark.parametrize("word,key", [("amore", "ore"), ("cuore", "ore"), ("città", "a"), ("vincerò", "o"), ("aereo", "ereo"), ("musica", "usica"),
                                      ("parola", "ola"), ("storia", "oria")])
def test_the_rhyme_starts_at_the_stressed_vowel(word, key):
    assert rhyme_key(word) == key


def test_the_answers_say_the_doubts_as_doubts():
    assert syllables_answer("Nel mezzo del cammin di nostra vita") == "«Nel mezzo del cammin di nostra vita»: 11 sillabe: un endecasillabo."
    assert "11 sillabe, contando 2 sinalefi: un endecasillabo" in syllables_answer("Tanto gentile e tanto onesta pare")
    a = syllables_answer("di quei sospiri ond'io nudriva 'l core")
    assert "11 sillabe con «ond'io» in una sillaba" in a and "(12 se lo dici in due)" in a
    a = syllables_answer("una magnolia")                                         # magnòlia o magnolìa: non lo sa, lo dice
    assert "5 o 6 sillabe, dipende dall'accento di «magnolia»" in a
    assert count_words("una magnolia") == "5 o 6 sillabe" and count_words("ciliegie rosse al sole") == "7 sillabe"
    assert syllables_answer("Ei fu. Siccome immobile").endswith("un settenario sdrucciolo.")
    assert split_answer("aiuola") == "«aiuola»: 3 sillabe, a, iuo, la."
    i18n.set_language("en")
    assert syllables_answer("the woods are lovely dark and deep", en=True) == "\"the woods are lovely dark and deep\": about 8 syllables, counting by the spelling."
    assert count_words("cherries in the sun", en=True).startswith("about ")
    assert "in Italian" in split_answer("aiuola", en=True)                        # in inglese: la divisione e' quella italiana, e lo dice


def test_rhymes_kept_only_if_they_end_the_same():
    assert keep_rhymes("amore", ["cuore", "amore", "sole", "fiore", "dolore", "cuore", "Amore", "mare"]) == ["cuore", "fiore", "dolore"]


def test_the_rhyme_scheme_in_words():
    assert scheme(["il mio cuore", "splende il sole", "il tuo amore", "nel girasole"]) == "ABAB"
    assert scheme_words("ABAB") == "a rima alternata" and scheme_words("AABB") == "a rima baciata" and scheme_words("ABBA") == "a rima incrociata"
    assert scheme_words("ABCD") == "senza rime"


def test_the_chorus_is_found_by_its_heading_or_by_repetition():
    assert find_chorus("# X\nprima riga\n## Ritornello\nciliegie rosse al sole\nnel mio cuore\n## Strofa\naltro verso\n") == ["ciliegie rosse al sole", "nel mio cuore"]
    assert find_chorus("# X\na b c\nd e f\n\ng h i\nl m n\n\na b c\nd e f\n") == ["a b c", "d e f"]
    assert find_chorus("# X\nuna riga\naltra riga\n") is None


def test_the_changes_between_versions_in_words():
    d = diff_lines("# X\nuno\ndue\ntre\n", "# X\nuno\nDUE nuovo\ntre\nquattro\n")
    assert d == {"changed": [("due", "DUE nuovo")], "added": ["quattro"], "removed": []}
    assert diff_words(d, 1, 2, "X") == "Dalla versione 1 alla 2 di «X»: 1 verso cambiato, 1 aggiunto, nessuno tolto. «due» è diventato «DUE nuovo». In più: «quattro»."


def test_file_names_and_their_inverse_even_with_a_long_title():
    assert song_stem("Ciliegie") == "Canzone - Ciliegie" and song_stem("Ciliegie", 3) == "Canzone - Ciliegie versione 3"
    assert song_stem("Cherries", 2, en=True) == "Song - Cherries version 2"
    assert parse_song("Canzone - Ciliegie versione 3.md") == ("Ciliegie", 3, False) and parse_song("Song - Cherries.md") == ("Cherries", 1, True)
    assert parse_song("Ciliegie.md") is None and parse_song("Canzone - .md") is None
    long = "Una canzone con un titolo davvero molto lungo che supera di parecchio il limite dei nomi"
    assert len(long) > 70
    for n in (1, 2, 12):
        st = song_stem(long, n)
        assert len(st) <= 60 and parse_song(st + ".md")[1] == n             # il titolo si accorcia prima: « versione 12» c'e' sempre
        assert parse_song(st + ".md")[0] == parse_song(song_stem(long) + ".md")[0]


def test_the_lab_names_do_not_confuse_the_other_file_tools(tmp_path):
    names = ["Canzone - Estate.md", "Canzone - Estate versione 2.md", "Contratto affitto.pdf"]
    assert match_file("interrogami sulla canzone del Piave", names) is None   # «Canzone -» nel nome non conta
    assert ripasso.find_doc("la canzone del Piave", names) is None
    assert match_file("leggimi la canzone Estate", names) in ("Canzone - Estate.md", "Canzone - Estate versione 2.md")
    assert match_file("cosa dice il contratto", names) == "Contratto affitto.pdf"
    assert ripasso.find_doc("la versione", names) is None                      # «versione N» del laboratorio non e' un argomento
    ws_dir = tmp_path / "Aria"
    ws_dir.mkdir()
    for n in names[:3]:
        (ws_dir / n).write_text("# x\n", encoding="utf-8")
    assert Workspace(str(ws_dir)).find("canzone versione") is None


# ================================================================================= le frasi
IT_POS = [
    ("quante sillabe ha il verso nel mezzo del cammin di nostra vita", "sillabe|nel mezzo del cammin di nostra vita"),
    ("conta le sillabe di Quant'è bella giovinezza", "sillabe|Quant'è bella giovinezza"),
    ("quante sillabe ha questo verso", "sillabe|"),
    ("dividi in sillabe la parola aiuola", "dividi|aiuola"),
    ("come si divide in sillabe poesia", "dividi|poesia"),
    ("trovami delle rime con amore", "rime|amore"),
    ("cosa fa rima con cuore?", "rime|cuore"),
    ("parole che fanno rima con sole", "rime|sole"),
    ("dammi delle rime in -ore", "rimein|ore"),
    ("cosa ne pensi del ritornello della canzone Ciliegie", "critica|Ciliegie|1"),
    ("cosa ne pensi del mio ritornello", "critica||1"),
    ("cosa ne pensi del ritornello di Imagine", "critica|Imagine|"),
    ("fammi una nuova versione della canzone Ciliegie", "versione|Ciliegie|1"),
    ("nuova canzone che si chiama Ciliegie", "nuova|Ciliegie"),
    ("crea una nuova canzone intitolata Estate al mare", "nuova|Estate al mare"),
    ("aggiungi alla canzone ciliegie rosse al sole", "aggiungi|ciliegie rosse al sole|"),
    ("aggiungi alla canzone Ciliegie il verso ciliegie rosse nell'aria", "aggiungi|ciliegie rosse nell'aria|Ciliegie"),
    ("Aggiungi alla canzone il tuo profumo nell'aria.", "aggiungi|il tuo profumo nell'aria|"),       # «aria» in fondo resta (non e' il suo nome)
    ("aggiungi alla canzone all'alba vincerò", "aggiungi|all'alba vincerò|"),
    ("Aggiungi alla canzone ciliegie rosse al sole, grazie Aria.", "aggiungi|ciliegie rosse al sole|"),
    ("aggiungi alla canzone", "aggiungi|"),
    ("aggiungi un verso alla canzone", "aggiungi|"),
    ("aggiungi il verso ti guardo dormire", "aggiungi|ti guardo dormire||g"),                  # senza «canzone»: frase generica
    ("nuova strofa", "sezione|strofa||"),
    ("ora il ritornello della canzone Ciliegie", "sezione|ritornello|Ciliegie|1"),
    ("salva una nuova versione della canzone Ciliegie", "versione|Ciliegie|1"),
    ("salva una nuova versione", "versione||"),
    ("confronta le versioni della canzone Ciliegie", "confronta|Ciliegie|||1"),
    ("confronta la versione 1 con la 3", "confronta||1|3|"),
    ("cosa è cambiato tra la versione 1 e la 2 della canzone Ciliegie", "confronta|Ciliegie|1|2|1"),
]


@pytest.mark.parametrize("text,arg", IT_POS)
def test_italian_phrases(text, arg):
    assert intent.detect(text, []) == ToolCall("CANZONE", arg)


EN_POS = [
    ("how many syllables in the line the woods are lovely dark and deep", "sillabe|the woods are lovely dark and deep"),
    ("what rhymes with heart", "rime|heart"),
    ("give me rhymes for moon", "rime|moon"),
    ("new song called Cherries", "nuova|Cherries"),
    ("add to the song cherries in the sun", "aggiungi|cherries in the sun|"),
    ("Add to the song cherries in the sun, thanks Aria.", "aggiungi|cherries in the sun|"),
    ("add a line to the song", "aggiungi|"),
    ("add the line i watch you sleep", "aggiungi|i watch you sleep||g"),
    ("save a new version of the song Cherries", "versione|Cherries|1"),
    ("compare version 1 with 2", "confronta||1|2|"),
    ("now the chorus", "sezione|ritornello||"),
    ("what's changed since the last version", "confronta||||"),
]


@pytest.mark.parametrize("text,arg", EN_POS)
def test_english_phrases(text, arg):
    assert intent_en.detect(text, []) == ToolCall("CANZONE", arg)


NOT_SONG_IT = ["aggiungi un'altra strofa alla canzone", "aggiungi Albachiara alla lista delle canzoni", "confronta le versioni del contratto",
               "salva una nuova versione del documento", "scrivi una canzone sull'estate", "scrivi un verso sul mare", "salva la canzone",
               "metti una canzone", "fammi sentire una canzone", "che canzone è questa", "cantami una canzone", "che ore sono",
               "aggiungi il latte alla lista della spesa", "cosa ne pensi della mia canzone", "come si divide la torta in tre",
               "un'altra strofa", "fammi una nuova versione", "fammi una nuova versione più corta", "nuova versione", "crea una nuova versione"]


@pytest.mark.parametrize("text", NOT_SONG_IT)
def test_other_phrases_are_not_the_lab(text):
    c = intent.detect(text, [])
    assert c is None or c.name != "CANZONE", c


def test_the_negatives_keep_their_old_meaning():
    assert intent.detect("aggiungi un'altra strofa alla canzone", []) is None             # al chatbot: «un'altra strofa» non e' un verso
    assert intent.detect("aggiungi Albachiara alla lista delle canzoni", []).name == "LISTA"
    for text in ("add a verse to the song", "compare the versions of the contract", "what do you think of my song", "play a song",
                 "make a new version", "new version", "create a new version please"):
        c = intent_en.detect(text, [])
        assert c is None or c.name != "CANZONE", (text, c)


def test_the_song_files_in_the_folder_do_not_change_what_is_understood():
    files = ["Canzone - Estate.md", "Canzone - Estate versione 2.md", "Canzone - Ciliegie.md", "Contratto.pdf"]
    for text, _arg in IT_POS:
        assert intent.detect(text, []) == intent.detect(text, files), text
    for text in NOT_SONG_IT + ["leggimi la canzone Estate", "cosa dice la canzone Ciliegie"]:
        c = intent.detect(text, files)
        assert c is None or c.name != "CANZONE", (text, c)


def test_the_lab_is_never_launched_by_the_chatbot_or_a_chain():
    assert SONG_TOOLS <= SPEAK_VERBATIM
    for name in SONG_TOOLS:
        assert name not in MODEL_TOOLS and name not in llmintent.ALLOWED and name not in chains.CHAIN_SAFE


# ================================================================================= scrivere la canzone
async def test_a_new_song_then_lines_then_a_version_then_the_changes(tmp_path):
    t = mk(tmp_path)
    out = await run(t, "nuova|Ciliegie")
    assert out.startswith("Fatto: ho creato «Canzone - Ciliegie") and "aggiungi alla canzone" in out
    p1 = tmp_path / "Aria" / "Canzone - Ciliegie.md"
    assert p1.read_text(encoding="utf-8") == "# Ciliegie\n"
    assert await run(t, "aggiungi|ciliegie rosse al sole|") == "Aggiunto a «Ciliegie»: 7 sillabe."         # la canzone aperta
    assert await run(t, "nuova|ciliegie") == "«Ciliegie» c'è già: lavoriamo su quella."                     # niente «(2)»
    assert sorted(os.listdir(tmp_path / "Aria")) == ["Canzone - Ciliegie.md"]
    out = await run(t, "versione||")
    assert out == "Fatto: ho salvato la versione 2 di «Ciliegie». Le versioni di prima restano come sono; i versi nuovi li aggiungo alla 2."
    p2 = tmp_path / "Aria" / "Canzone - Ciliegie versione 2.md"
    assert p2.read_text(encoding="utf-8") == p1.read_text(encoding="utf-8")
    assert (await run(t, "sezione|ritornello||")).startswith("Ritornello in «Ciliegie»")
    assert (await run(t, "aggiungi|nel mio cuore|")).startswith("Aggiunto a «Ciliegie»")
    assert p1.read_text(encoding="utf-8") == "# Ciliegie\nciliegie rosse al sole\n"                          # la versione 1 resta com'era
    assert p2.read_text(encoding="utf-8") == "# Ciliegie\nciliegie rosse al sole\n## Ritornello\nnel mio cuore\n"
    out = await run(t, "confronta||||")
    assert out == "Dalla versione 1 alla 2 di «Ciliegie»: nessun verso cambiato, 1 aggiunto, nessuno tolto. In più: «nel mio cuore»."
    assert "non c'è la versione 5" in await run(t, "confronta||1|5|")


async def test_with_no_song_open_a_generic_phrase_goes_to_the_chatbot(tmp_path):
    t = mk(tmp_path)
    song(tmp_path, "Canzone - Ciliegie.md", "# Ciliegie\n")
    before = tree(tmp_path)
    for arg in ("sezione|ritornello||", "sezione|strofa||", "versione||", "confronta||||"):           # «ora il ritornello» senza una canzone aperta
        assert await run(t, arg) == PASS, arg
    assert tree(tmp_path) == before


async def test_a_generic_phrase_counts_only_right_after_working_on_the_song(tmp_path):
    t = mk(tmp_path)
    song(tmp_path, "Canzone - Ciliegie.md", "# Ciliegie\n")
    song(tmp_path, "Canzone - Estate.md", "# Estate\n")
    assert (await run(t, "aggiungi|primo verso|Ciliegie")).startswith("Aggiunto a «Ciliegie»")
    assert (await run(t, "sezione|ritornello||")).startswith("Ritornello in «Ciliegie»")                     # appena toccata: e' lei
    t._song_ptr = (t._song_ptr[0], time.monotonic() - canzoni.FRESH_TTL - 1)                               # un quarto d'ora dopo, parlando d'altro
    before = tree(tmp_path)
    assert await run(t, "sezione|ritornello||") == PASS and await run(t, "versione||") == PASS              # al chatbot
    assert tree(tmp_path) == before
    assert (await run(t, "aggiungi|secondo verso|")).startswith("Aggiunto a «Ciliegie»")                    # «aggiungi alla canzone»: la canzone aperta
    t._song_ptr = (t._song_ptr[0], time.monotonic() - canzoni.POINTER_TTL - 1)                             # ore dopo: chiede quale
    assert (await run(t, "aggiungi|terzo verso|")).startswith(ASK + "|CANZONE|quale")


async def test_add_the_line_without_saying_song_counts_only_right_after_working_on_it(tmp_path):
    t = mk(tmp_path)
    song(tmp_path, "Canzone - Ciliegie.md", "# Ciliegie\n")
    before = tree(tmp_path)
    assert await run(t, "aggiungi|del gatto alla lista||g") == PASS                                     # «aggiungi il verso del gatto…»: niente
    assert tree(tmp_path) == before
    assert (await run(t, "aggiungi|primo verso|")).startswith("Aggiunto a «Ciliegie»")
    assert (await run(t, "aggiungi|secondo verso||g")).startswith("Aggiunto a «Ciliegie»")               # appena toccata: si'


async def test_only_text_files_named_like_songs_are_songs(tmp_path):
    t = mk(tmp_path)
    song(tmp_path, "Canzone - Ciliegie.md", "# Ciliegie\n")
    (tmp_path / "Aria" / "Canzone - Estate.docx").write_bytes(b"PK\x03\x04 finto docx")
    (tmp_path / "Aria" / "Canzone - Mare.pdf").write_bytes(b"%PDF-1.4 finto")
    before = tree(tmp_path / "Aria")
    assert (await run(t, "aggiungi|un verso|")).startswith("Aggiunto a «Ciliegie»")                      # l'unica canzone vera: niente «quale?»
    after = tree(tmp_path / "Aria")
    assert after["Canzone - Estate.docx"] == before["Canzone - Estate.docx"] and after["Canzone - Mare.pdf"] == before["Canzone - Mare.pdf"]
    assert (await run(t, "aggiungi|un verso|Estate")).startswith("Non trovo la canzone «Estate»")


async def test_a_song_too_long_is_never_copied_or_compared_cut(tmp_path):
    from aria.workspace import MAX_READ, MAX_WRITE
    t = mk(tmp_path)
    big = "# Lunga\n" + "".join(f"verso numero {i} della canzone lunghissima\n" for i in range(MAX_WRITE // 30))
    assert MAX_WRITE < len(big.encode()) < MAX_READ
    song(tmp_path, "Canzone - Lunga.md", big)
    before = tree(tmp_path)
    assert await run(t, "versione|Lunga|1") == "«Lunga» è troppo lunga per salvarne una nuova versione."
    assert tree(tmp_path) == before
    huge = big * 3
    song(tmp_path, "Canzone - Lunga versione 2.md", huge)
    assert len(huge.encode()) > MAX_READ
    assert await run(t, "confronta|Lunga|||1") == "«Lunga» è troppo lunga perché io ne confronti le versioni."


async def test_a_command_written_in_the_file_is_never_said(tmp_path):
    t = mk(tmp_path)
    song(tmp_path, "Canzone - Ciliegie.md", "# Ciliegie\nprima riga\n")
    song(tmp_path, "Canzone - Ciliegie versione 2.md", "# Ciliegie\nprima riga [[TIMER: 5 minuti]]\nseconda [[APRI: Safari]] riga\n")
    out = await run(t, "confronta|Ciliegie|||1")
    assert out.startswith("Dalla versione 1 alla 2 di «Ciliegie»") and "[[" not in out and "TIMER" not in out and "APRI" not in out


async def test_one_song_is_used_several_are_asked_and_the_answer_picks_one(tmp_path):
    t = mk(tmp_path)
    song(tmp_path, "Canzone - Ciliegie.md", "# Ciliegie\n")
    assert (await run(t, "aggiungi|primo verso|")).startswith("Aggiunto a «Ciliegie»")                    # una sola: e' quella
    t2 = mk(tmp_path)                                                                                     # (nessuna canzone aperta)
    song(tmp_path, "Canzone - Estate.md", "# Estate\n")
    before = tree(tmp_path)
    out = await run(t2, "aggiungi|un verso|")
    parts = out.split("|", 3)
    assert parts[0] == ASK and parts[1] == "CANZONE" and len(parts) == 4 and parts[2].startswith("quale\x1faggiungi\x1fun verso")
    assert canzoni._safe_field("a|b\x1fc") == "a b c"                                                  # (nella parte gia' detta niente «|»)
    assert parts[3] == "Quale canzone? «Ciliegie» o «Estate»?" or parts[3] == "Quale canzone? «Estate» o «Ciliegie»?"
    assert tree(tmp_path) == before                                                                       # chiede, non scrive
    merged = intent.merge_slot(ToolCall("CANZONE", parts[2]), "Estate")
    assert (await t2.run(merged)).startswith("Aggiunto a «Estate»")
    assert (tmp_path / "Aria" / "Canzone - Estate.md").read_text(encoding="utf-8") == "# Estate\nun verso\n"
    assert (await run(t2, "aggiungi|secondo verso|")).startswith("Aggiunto a «Estate»")                   # ora e' aperta quella


async def test_an_unknown_title_is_said_and_nothing_is_written(tmp_path):
    t = mk(tmp_path)
    song(tmp_path, "Canzone - Ciliegie.md", "# Ciliegie\n")
    before = tree(tmp_path)
    out = await run(t, "aggiungi|un verso|Inverno")
    assert out == "Non trovo la canzone «Inverno» nella cartella di Aria. Ci sono: «Ciliegie»."
    assert await run(t, "critica|Imagine|") == PASS                              # «il ritornello di Imagine»: ne parla il chatbot
    assert tree(tmp_path) == before


async def test_a_long_title_is_cut_in_the_name_and_still_found(tmp_path):
    t = mk(tmp_path)
    long = "Una canzone con un titolo davvero molto lungo che supera di parecchio il limite dei nomi"
    assert (await run(t, "nuova|" + long)).startswith("Fatto")
    (name,) = os.listdir(tmp_path / "Aria")
    assert len(name) <= 63 and name.startswith("Canzone - Una canzone con un titolo")
    t2 = mk(tmp_path)
    assert (await run(t2, f"aggiungi|un verso|{long}")).startswith("Aggiunto a «")
    assert "c'è già" in await run(t2, "nuova|" + long)
    assert (await run(t2, f"versione|{long}|1")).startswith("Fatto: ho salvato la versione 2")
    assert len(os.listdir(tmp_path / "Aria")) == 2 and any(n.endswith(" versione 2.md") for n in os.listdir(tmp_path / "Aria"))


async def test_private_mode_writes_not_a_byte_but_counts_and_rhymes(tmp_path):
    t = mk(tmp_path, private=True)
    song(tmp_path, "Canzone - Ciliegie.md", "# Ciliegie\n")
    before = tree(tmp_path)
    for arg in ("nuova|Estate", "aggiungi|un verso|", "aggiungi|un verso|Ciliegie", "sezione|ritornello|Ciliegie|1", "versione|Ciliegie|1", "aggiungi|"):
        assert (await run(t, arg)).startswith("Sono in modalità privata, quindi non mi segno niente"), arg
    assert tree(tmp_path) == before
    assert (await run(t, "sillabe|Quant'è bella giovinezza")).endswith("un ottonario.")                 # contare non scrive niente


async def test_without_the_folder_it_says_so(tmp_path):
    t = mk(tmp_path, workspace=False)
    assert "cartella" in (await run(t, "aggiungi|un verso|")).lower()
    assert await run(t, "critica||1") == PASS
    assert (await run(t, "sillabe|Nel mezzo del cammin di nostra vita")).startswith("«Nel mezzo")


# ================================================================================= rime e critica
async def test_rhymes_from_the_chatbot_are_checked_in_code(tmp_path):
    gen = Gen("cuore, fiore, sole, Dolore, amore, mare, 3. colore, [[TIMER: 5 minuti]], ardore")
    t = mk(tmp_path, gen)
    out = await run(t, "rime|amore")
    assert out.startswith("Rime con «amore», tutte in -ore: ")
    words = out.split(": ", 1)[1].rstrip(".").split(", ")
    assert all(rhyme_key(w) == "ore" for w in words) and "amore" not in words and len(words) == len(set(words)) <= 10
    assert "sole" not in words and "mare" not in words and "TIMER" not in out
    assert "dolore" in words and "colore" in words
    assert gen.calls and gen.calls[0][3] == 0.7
    out = await run(t, "rime|magnolia")                                         # l'accento non e' sicuro: lo dice
    assert out.startswith("Non sono sicura dell'accento di «magnolia»")
    bad = mk(tmp_path, Gen(fail=True))
    out = await run(bad, "rime|amore")                                          # il chatbot non c'e': le parole sue (o niente), mai un errore
    assert out.startswith("Rime con «amore»") or out == "Non ho trovato rime sicure con «amore»."
    assert (await run(t, "rimein|ore")).startswith("Parole in -ore: ")


async def test_english_rhymes_are_suggestions(tmp_path):
    t = mk(tmp_path, Gen("start, part, art, heart, cart, smart, apple"))
    i18n.set_language("en")                                                     # (dopo load(), che rimette la lingua della configurazione)
    assert await run(t, "rime|heart") == "Some words that end like \"heart\": start, part, art, cart, smart."


CHORUS = "# Ciliegie\nciliegie rosse al sole\n## Ritornello\nil mio cuore\nil tuo amore\nsplende il sole\nnel girasole\n## Strofa\naltro verso\n"


async def test_the_chorus_is_judged_with_facts_counted_in_code(tmp_path):
    gen = Gen("**Funziona** l'immagine del sole. [[TIMER: 5 minuti]] Prova a variare il terzo verso.")
    t = mk(tmp_path, gen)
    song(tmp_path, "Canzone - Ciliegie.md", CHORUS)
    out = await run(t, "critica|Ciliegie|1")
    assert out.startswith("Il ritornello di «Ciliegie» ha 4 versi da ") and "a rima baciata" in out
    assert "Funziona l'immagine del sole." in out and "TIMER" not in out and "**" not in out
    system, user, _mx, _temp = gen.calls[0]
    assert system == CRIT_SYSTEM and "Dati:" in user and "verso 4:" in user and "Schema delle rime: AABB." in user
    t2 = mk(tmp_path, Gen(fail=True))                                           # senza chatbot: le osservazioni contate in codice
    out = await run(t2, "critica|Ciliegie|1")
    assert out.startswith("Il ritornello di «Ciliegie» ha 4 versi") and len(out) > 60
    song(tmp_path, "Canzone - Estate.md", "# Estate\nuna riga\naltra riga\n")
    assert (await run(t, "critica|Estate|1")).startswith("Non trovo il ritornello in «Estate»")


async def test_an_english_chorus_is_counted_by_eye_and_says_about(tmp_path):
    t = mk(tmp_path, Gen(fail=True))
    i18n.set_language("en")
    song(tmp_path, "Song - Cherries.md", "# Cherries\n## Chorus\nmy heart is red\nmy head is red\nanother line that goes on and on here\n")
    out = await run(t, "critica|Cherries|1")
    assert out.startswith("The chorus of \"Cherries\" has 3 lines of about ") and "has about " in out      # conti a occhio: «about» ovunque
    i18n.set_language("it")
    song(tmp_path, "Canzone - Ciliegie.md", "# Ciliegie\n## Ritornello\nil sole splende\nla luna cala\nil mare canta\nil vento tace\n")
    out = await run(t, "critica|Ciliegie|1")
    assert "senza rime" in out and "Nessun verso fa rima con un altro" in out and "regolari" not in out


async def test_a_spoken_chorus_gets_no_per_line_facts(tmp_path):
    gen = Gen("Mi piace il ritmo.")
    t = mk(tmp_path, gen)
    out = await run(t, "criticatesto|ho visto il mare stamattina e non c'eri")
    assert out == "Mi piace il ritmo." and "Dati:" not in gen.calls[0][1]            # detto a voce non ci sono gli a capo: niente conti per verso


# ================================================================================= nella conversazione
def _flow(tmp_path, lines, replies=()):
    a, hub, script, tts, spk = build_flow(lines, list(replies), turns=len(lines) + 1)
    data, ws = tmp_path / "data", tmp_path / "Aria"
    data.mkdir(exist_ok=True)
    ws.mkdir(exist_ok=True)
    a.cfg["data_dir"], a.cfg["workspace"] = str(data), str(ws)
    real_tools(a, tmp_path)
    return a, tts, ws


async def test_the_answer_to_which_line_is_always_the_line(tmp_path):
    a, tts, ws = _flow(tmp_path, ["aggiungi alla canzone", "che ore sono"])
    (ws / "Canzone - Ciliegie.md").write_text("# Ciliegie\n", encoding="utf-8")
    await asyncio.wait_for(a.session(), 40)
    said = " ".join(tts.said)
    assert "Che verso aggiungo?" in said and "Aggiunto a Ciliegie" in said
    assert (ws / "Canzone - Ciliegie.md").read_text(encoding="utf-8") == "# Ciliegie\nche ore sono\n"      # non l'ora: il verso
    assert a._made and a._made[0] == "FILE"                                                                # «dove l'hai messo?»


async def test_a_line_with_and_then_is_one_line_never_two_commands(tmp_path):
    a, tts, ws = _flow(tmp_path, ["aggiungi alla canzone ti guardo e poi alza il volume", "aggiungi alla canzone",
                                  "metti la musica e poi alza il volume, grazie Aria"])
    (ws / "Canzone - Ciliegie.md").write_text("# Ciliegie\n", encoding="utf-8")
    r = Runner()
    a.tools.mac = Mac(runner=r, platform="darwin", app_dirs=(str(tmp_path / "Apps"),))
    await asyncio.wait_for(a.session(), 40)
    assert (ws / "Canzone - Ciliegie.md").read_text(encoding="utf-8") == "# Ciliegie\nti guardo e poi alza il volume\nmetti la musica e poi alza il volume\n"
    ran = " ".join(" ".join(map(str, c)) for c in r.calls).lower()
    assert "volume" not in ran and "music" not in ran                                                    # niente volume, niente musica


async def test_a_generic_phrase_with_no_song_open_is_answered_by_the_chatbot(tmp_path):
    a, tts, ws = _flow(tmp_path, ["ora il ritornello", "salva una nuova versione"],
                       ["Il ritornello è la parte che torna uguale.", "Una nuova versione di cosa?"])
    (ws / "Canzone - Ciliegie.md").write_text("# Ciliegie\n", encoding="utf-8")
    before = tree(ws)
    await asyncio.wait_for(a.session(), 40)
    said = " ".join(tts.said)
    assert "Il ritornello è la parte che torna uguale." in said and "Una nuova versione di cosa?" in said
    assert "PASSA" not in said and not any("PASSA" in str(m["content"]) for m in a.history)
    assert a._made is None and tree(ws) == before


async def test_a_short_never_mind_cancels_but_a_long_line_is_written(tmp_path):
    a, tts, ws = _flow(tmp_path, ["aggiungi alla canzone", "lascia stare", "aggiungi alla canzone", "lascia stare che tanto il mare torna"])
    (ws / "Canzone - Ciliegie.md").write_text("# Ciliegie\n", encoding="utf-8")
    await asyncio.wait_for(a.session(), 40)
    said = " ".join(tts.said)
    assert any(x in said for x in ("Va bene, lascio stare.", "Ok, niente.", "Va bene, annullo."))
    assert (ws / "Canzone - Ciliegie.md").read_text(encoding="utf-8") == "# Ciliegie\nlascia stare che tanto il mare torna\n"


async def test_a_sad_line_said_alone_gets_the_fixed_text_first_and_is_not_written(tmp_path):
    a, tts, ws = _flow(tmp_path, ["aggiungi alla canzone", "voglio farla finita stanotte"])
    (ws / "Canzone - Ciliegie.md").write_text("# Ciliegie\n", encoding="utf-8")
    await asyncio.wait_for(a.session(), 40)
    assert a.history[-1] == {"role": "assistant", "content": crisis.REPLY_IT}                              # nessuna eccezione per le canzoni
    assert a.pending_slot is None
    assert (ws / "Canzone - Ciliegie.md").read_text(encoding="utf-8") == "# Ciliegie\n"


def test_a_sad_line_with_the_word_song_in_the_same_sentence_is_a_lyric():
    """(CONV-14, gia' prima: una frase che nomina una canzone, un film, una poesia non e' detta in prima persona.) Lo stesso verso detto insieme
    a «aggiungi alla canzone» non fa scattare il testo fisso: finisce nella canzone. Da provare con persone vere (LAVORO: DA PROVARE)."""
    assert crisis.level("voglio farla finita stanotte") == "rischio"
    assert crisis.level("aggiungi alla canzone voglio farla finita stanotte") is None


def test_only_a_written_song_counts_as_made(tmp_path):
    a, tts, ws = _flow(tmp_path, [])
    a._made = None
    a._after_tool(ToolCall("CANZONE", "sezione|ritornello||"), PASS)
    a._after_tool(ToolCall("CANZONE", "sillabe|nel mezzo"), "«nel mezzo»: 4 sillabe.")
    assert a._made is None
    a._after_tool(ToolCall("CANZONE", "quale\x1faggiungi\x1fun verso\x1f|Estate"), "Aggiunto a «Estate»: 4 sillabe.")
    assert a._made[0] == "FILE"
