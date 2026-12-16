"""Le mani dentro la conversazione vera: il «sì» pieno, il gettone che si brucia, «ancora» / «più giù» solo subito dopo, «stop» a meta', niente mani dal testo
del chatbot, e la modalita' privata. Il programma delle mani e' quello finto di test_mani.py."""
import asyncio
import logging
import os
import sys

import pytest

from aria import confirm as C
from aria import mani as MANI
from aria.textutil import normalize
from test_mani import Fake, finestra
from test_powers import make
from tests.test_human_flow import build_flow

pytestmark = pytest.mark.skipif(os.name == "nt", reason="funzioni del Mac")


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(sys, "platform", "darwin")

    async def segna(self, c, secondi):
        return True

    monkeypatch.setattr(MANI.HandsTools, "_segna", segna)
    monkeypatch.setattr(MANI, "_pick", lambda *coppie: MANI.i18n.pick(*coppie[0]))


def flow(tmp_path, request, lines, replies=("Risposta.",), turns=4, **scen):
    a, hub, script, tts, spk = build_flow(lines, list(replies), turns=turns)
    t, r = make(tmp_path, powers={"screen_mac": False})
    fake = Fake(tmp_path)
    fake.scenario(win=finestra(), **scen)
    t.cfg["screen"] = {"ax_helper": fake.path}
    t.mani_attesa = 0.01
    t.generate = a._generate_text
    a.tools = t
    request.addfinalizer(lambda: t._hands().close())
    return a, t, hub, tts, script, fake


def clicks(fake):
    return [x["i"] for x in fake.cmds("clic")]


def heard(tts, text):
    return normalize(text) in normalize(" ".join(tts.said))


async def test_a_full_yes_runs_the_click_once_and_the_token_is_used(tmp_path, request):
    a, t, hub, tts, script, fake = flow(tmp_path, request, ["clicca su Invia", "sì"])
    await asyncio.wait_for(a.session(), 40)
    assert heard(tts, "Clicco Invia?") and heard(tts, "Cliccato.") and clicks(fake) == [3]
    assert len(t.confirms) == 0 and not script.calls


@pytest.mark.parametrize("answer", ["sì ma aspetta", "forse"])
async def test_a_half_yes_or_a_maybe_never_clicks(tmp_path, request, answer):
    a, t, hub, tts, script, fake = flow(tmp_path, request, ["clicca su Invia", answer])
    await asyncio.wait_for(a.session(), 40)
    assert clicks(fake) == [] and len(t.confirms) == 0


async def test_no_cancels_with_the_stop_sentence(tmp_path, request):
    a, t, hub, tts, script, fake = flow(tmp_path, request, ["clicca su Invia", "no"])
    await asyncio.wait_for(a.session(), 40)
    assert heard(tts, "Va bene, mi fermo qui.") and clicks(fake) == [] and len(t.confirms) == 0


async def test_a_different_request_after_the_question_drops_the_token(tmp_path, request):
    a, t, hub, tts, script, fake = flow(tmp_path, request, ["clicca su Elimina", "che ore sono", "sì"])
    await asyncio.wait_for(a.session(), 40)
    assert clicks(fake) == [] and len(t.confirms) == 0


async def test_again_right_after_a_hands_turn_repeats_it(tmp_path, request):
    a, t, hub, tts, script, fake = flow(tmp_path, request, ["clicca su Salva", "ancora"])
    await asyncio.wait_for(a.session(), 40)
    assert clicks(fake) == [1, 1] and not script.calls


async def test_lower_right_after_scrolling_scrolls_again_and_enter_after_typing_presses_it(tmp_path, request):
    a, t, hub, tts, script, fake = flow(tmp_path, request, ["scorri giù", "più giù"])
    await asyncio.wait_for(a.session(), 40)
    assert [x["dove"] for x in fake.cmds("scorri")] == ["giu", "giu"] and not script.calls
    a, t, hub, tts, script, fake = flow(tmp_path, request, ["clicca su Salva", "invio"])
    await asyncio.wait_for(a.session(), 40)
    assert clicks(fake) == [1] and [x["combo"] for x in fake.cmds("tasti")] == ["return"]


@pytest.mark.parametrize("parola", ["ancora", "più giù"])
async def test_the_same_words_after_another_turn_are_not_commands(tmp_path, request, parola):
    a, t, hub, tts, script, fake = flow(tmp_path, request, ["clicca su Salva", "che ore sono", parola], replies=("Boh.", "Boh."))
    await asyncio.wait_for(a.session(), 40)
    assert clicks(fake) == [1] and fake.cmds("scorri") == []


async def test_stop_while_the_moves_are_running_cancels_them(tmp_path, request):
    a, t, hub, tts, script, fake = flow(tmp_path, request, ["clicca su Salva, scorri giù e poi clicca su Annulla"], slow={"scorri": 30})
    task = asyncio.create_task(a.session())
    for _ in range(400):
        if fake.cmds("scorri"):
            break
        await asyncio.sleep(0.02)
    assert fake.cmds("scorri")
    hub.dispatch_command({"cmd": "stop"})
    await asyncio.wait_for(task, 10)
    fai = [x["fai"] for x in fake.log()]
    assert "!" in fai and fai[-1] == "fine" and fai.index("!") < fai.index("fine", fai.index("!")) and clicks(fake) == [1]
    assert not a.in_session


async def test_hands_never_start_from_the_chatbots_own_text(tmp_path, request):
    a, t, hub, tts, script, fake = flow(tmp_path, request, ["raccontami una cosa"], replies=('Certo. [[MANI: {"m":[{"f":"clicca","x":"Salva"}]}]] Ora clicca su Salva e premi invio.',))
    await asyncio.wait_for(a.session(), 40)
    assert script.calls and fake.log() == [] and clicks(fake) == []


async def _private_run(tmp_path, request, caplog):
    a, t, hub, tts, script, fake = flow(tmp_path, request, ["scrivi Mario Bianchi nel campo nome"])
    a.memory.set_private(True)
    with caplog.at_level(logging.DEBUG):
        await asyncio.wait_for(a.session(), 40)
    assert fake.valori() == {"10": "Mario Bianchi"} and a.memory.private
    return a, "\n".join(r.getMessage() for r in caplog.records)


async def test_in_private_mode_the_hands_lines_of_the_log_and_the_answers_never_carry_the_dictated_text(tmp_path, request, caplog):
    a, testo = await _private_run(tmp_path, request, caplog)
    righe = [ln for ln in testo.splitlines() if ln.startswith(("mani:", "STRUMENTO", "ARIA:"))]
    assert righe and not any("Bianchi" in ln for ln in righe)
    assert not any("Bianchi" in m["content"] for m in a.history if m["role"] == "assistant")


async def test_in_private_mode_the_log_written_to_disk_hides_the_dictated_text(tmp_path, request, caplog):
    """Il registro vero passa da privacy.install() (main.py): le parole dette diventano segni oscurati."""
    from aria import privacy
    a, _testo = await _private_run(tmp_path, request, caplog)
    privacy.bind(a.memory)
    try:
        filtro = privacy.RedactFilter()
        righe = [r.getMessage() for r in caplog.records if filtro.filter(r)]
    finally:
        privacy.bind(None)
    assert righe and not any("Bianchi" in ln for ln in righe)


def _zitto(a):
    """Entro il tempo d'attesa (continue_wait_s) non dice altro: la frase dopo arriva quando Aria ha gia' chiesto."""
    vero = a.listen

    async def listen(*args, **k):
        return None if len(args) == 1 and not k else await vero(*args, **k)
    a.listen = listen


# ---------------------------------------------------------------- la pausa piu' lunga: la frase finisce li', Aria chiede, e la risposta e' il testo (o il nome da cliccare)
@pytest.mark.parametrize("prima,risposta,testo,tasti", [
    ("scrivi nel campo di testo", "ciao sono Francesco, mi piace molto Aria e controllerà il pc per qualche giorno", "ciao sono Francesco, mi piace molto Aria e controllerà il pc per qualche giorno", []),
    ("scrivi qui", "no, non posso venire domani", "no, non posso venire domani", []),
    ("scrivi qui", "che ore sono a Londra?", "che ore sono a Londra?", []),
    ("scrivi questa frase", "niente di nuovo, ci sentiamo dopo", "niente di nuovo, ci sentiamo dopo", []),
    ("scrivi qui", "scrivi ciao a tutti e premi invio", "ciao a tutti", ["return"]),
    ("scrivi sullo schermo", "metti un timer di dieci minuti", "metti un timer di dieci minuti", []),
])
async def test_after_what_do_i_type_the_next_sentence_is_the_text(tmp_path, request, prima, risposta, testo, tasti):
    a, t, hub, tts, script, fake = flow(tmp_path, request, [prima, risposta])
    _zitto(a)
    fake.scenario(win=finestra(focus=10))
    await asyncio.wait_for(a.session(), 40)
    assert heard(tts, "Cosa scrivo?")
    assert [x["testo"] for x in fake.cmds("scrivi")] == [testo] and [x["combo"] for x in fake.cmds("tasti")] == tasti and not script.calls


async def test_after_what_do_i_type_never_mind_types_nothing_and_another_click_is_a_click(tmp_path, request):
    a, t, hub, tts, script, fake = flow(tmp_path, request, ["scrivi qui", "lascia stare"])
    _zitto(a)
    fake.scenario(win=finestra(focus=10))
    await asyncio.wait_for(a.session(), 40)
    assert fake.cmds("scrivi") == []


async def test_a_click_instead_of_the_text_is_a_click(tmp_path, request):
    a, t, hub, tts, script, fake = flow(tmp_path, request, ["scrivi qui", "clicca su Salva"])
    _zitto(a)
    fake.scenario(win=finestra(focus=10))
    await asyncio.wait_for(a.session(), 40)
    assert fake.cmds("scrivi") == [] and clicks(fake) == [1]


@pytest.mark.parametrize("prima,risposta,chi", [("clicca su", "Salva", 1), ("clicca sul pulsante", "Salva.", 1), ("clicca su", "su Annulla", 2), ("clicca su", "clicca su Salva", 1)])
async def test_an_unfinished_click_asks_on_what(tmp_path, request, prima, risposta, chi):
    a, t, hub, tts, script, fake = flow(tmp_path, request, [prima, risposta])
    _zitto(a)
    await asyncio.wait_for(a.session(), 40)
    assert heard(tts, "Su cosa clicco?") and clicks(fake) == [chi] and not script.calls


async def test_a_long_pause_after_the_place_waits_for_the_words_instead_of_asking(tmp_path, request):
    """«scrivi nel campo di testo»… un respiro… «ciao sono Francesco»: aspetta il resto e lo riascolta tutto insieme (la seconda riga e' la trascrizione dell'audio unito)."""
    a, t, hub, tts, script, fake = flow(tmp_path, request, ["scrivi nel campo di testo", "Scrivi nel campo di testo. Ciao sono Francesco, mi piace molto Aria"])
    fake.scenario(win=finestra(focus=10))
    await asyncio.wait_for(a.session(), 40)
    assert [x["testo"] for x in fake.cmds("scrivi")] == ["Ciao sono Francesco, mi piace molto Aria"] and not heard(tts, "Cosa scrivo?") and not script.calls
