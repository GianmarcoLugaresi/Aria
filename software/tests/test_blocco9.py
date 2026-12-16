"""0.5, blocco 9 (consegna): il nome di un altro non diventa il tuo; su Windows le funzioni del Mac rispondono come prima (niente rimandi a Impostazioni
e Scorciatoie che li' non ci sono)."""
import asyncio
import sys

from aria import homeassistant as HA
from aria.lexicon import Lexicon
from aria.textutil import ToolCall
from test_mac_plus import ha_tools, run
from test_powers import make
from tests.test_human_flow import build_flow


# ------------------------------------------------------------------------------------------------ il tuo nome e quello degli altri
def test_a_name_that_only_sounds_like_yours_becomes_yours_only_when_you_introduce_yourself():
    lex = Lexicon()
    lex.add_all(["Mario"], loose=True, person=True)
    lex.add_all(["Torino"], loose=True, place=True)
    for t in ("Il compleanno di Marco è il 3 marzo", "Va bene, chiama Marco", "Manda un messaggio a Marco: arrivo", "Cosa ti avevo detto su Marco?",
              "Ieri io e Marco siamo andati al mare", "Ricordami di chiamare Marco", "Mio cugino Marco arriva domani", "Please call Marco now", "I was with Marco",
              "Dov'è Marco?", "Ho chiamato Marco ieri", "Va bene, chiama subito Marco", "Il mio capo è Marco", "Manda un messaggio a Luca: Marco arriva tardi",
              "Ci sono Marco e Luca", "Ho visto Torina ieri"):
        assert lex.correct(t) == t, t
    for said, fixed in (("Mi chiamo Maria e abito a Torino.", "Mi chiamo Mario e abito a Torino."), ("Ciao Maria, come stai?", "Ciao Mario, come stai?"),
                        ("Ciao, sono Maria.", "Ciao, sono Mario."), ("Io sono Maria", "Io sono Mario"), ("My name is Maria", "My name is Mario"),
                        ("Che tempo fa a Torina?", "Che tempo fa a Torino?"), ("Il meteo di Torina", "Il meteo di Torino")):
        assert lex.correct(said) == fixed, said                                                            # il tuo nome sentito male, la tua citta': come prima
    assert lex.correct("Chiama Mario") == "Chiama Mario"


def test_your_city_never_replaces_a_person_with_the_same_sound():
    from aria.conversation import _names_a_person
    lex = Lexicon()
    lex.add_all(["Lucca"], loose=True, place=True)
    assert lex.correct("Va bene, chiama Luca") == "Va bene, chiama Luca"                               # stessa impronta («luka»): dopo «chiama» e' una persona
    assert lex.correct("Che tempo fa a Luka?") == "Che tempo fa a Lucca?"
    for t in ("Manda un messaggio a Luca: arrivo tardi", "chiama Luca", "il compleanno di Luca è il 3 marzo", "ricordami di chiamare Luca domani alle 9"):
        assert _names_a_person(t), t                                                                   # (e li' la citta' non entra proprio nel vocabolario)
    assert not _names_a_person("che tempo fa a Luca")


async def test_in_the_conversation_marco_s_birthday_is_not_saved_under_your_name(tmp_path):
    a, hub, script, tts, spk = build_flow(["il compleanno di Marco è il 3 marzo"], ["Risposta."])       # (il profilo dice «Mario»)
    t, _r = make(tmp_path)
    t.generate = a._generate_text
    a.tools = t
    await asyncio.wait_for(a.session(), 40)
    assert "Segnato: il compleanno di Marco è il tre marzo." in tts.said, tts.said
    assert t.memory.find_date("Marco") is not None and t.memory.find_date("Mario") is None


# ------------------------------------------------------------------------------------------------ Windows
async def test_on_windows_the_mac_only_features_give_the_answers_of_before(tmp_path, monkeypatch):
    t, _r = make(tmp_path, powers={"calls": False, "camera": False})               # anche a potere spento: su Windows niente «accendilo nelle Impostazioni»
    monkeypatch.setattr(sys, "platform", "win32")
    for name, arg, want in (("CHIAMA", "Marco|", "elefon"), ("MESSAGGIO", "Marco|arrivo", "messaggi"),
                            ("POSTA", "", "mail"), ("CHIUDI_APP", "Safari", "Chiudere le app"), ("STAMPA", "ricetta", "Stampare non so farlo"),
                            ("IMPOSTAZIONI", "wifi|cmd", "impostazioni del PC")):
        out = await t.run(ToolCall(name, arg))
        assert want in out and "Impostazioni" not in out and "solo sul Mac" not in out, (name, out)
    for name, arg in (("ETICHETTA", ""), ("APPUNTI", "leggi|")):
        out = await t.run(ToolCall(name, arg))
        assert out == "Questa funzione c'è solo sul Mac.", (name, out)
    assert await t.run(ToolCall("MANI", '{"m":[{"f":"clicca","x":"Salva"}]}')) == "Cliccare e scrivere al posto tuo lo so fare solo sul Mac."      # (le mani rispondono con una frase loro)


async def test_on_windows_home_control_points_to_home_assistant_in_the_configuration(tmp_path, monkeypatch):
    t, _r = make(tmp_path)
    monkeypatch.setattr(sys, "platform", "win32")
    out = await t.run(ToolCall("CASA", "on|luce soggiorno"))
    assert "Home Assistant" in out and "configurazione" in out and "Scorciatoie" not in out and "Impostazioni" not in out, out
    monkeypatch.setattr(sys, "platform", "darwin")
    assert "Scorciatoie" in await t.run(ToolCall("CASA", "on|luce soggiorno"))                   # sul Mac: come prima


def test_on_windows_the_home_assistant_lines_of_the_configuration_file_really_work(tmp_path, monkeypatch):
    import json
    import os
    from pathlib import Path

    import httpx

    from aria import config as cfgmod
    from aria.memory import Memory
    from aria.tools import Tools
    src = (Path(__file__).resolve().parents[2] / "windows" / "config.windows.yaml").read_text(encoding="utf-8")
    line = '  # homeassistant: {url: "http://192.168.1.20:8123"}\n'
    assert line in src                                                                            # l'esempio che il messaggio a voce indica
    yml = tmp_path / "config.yaml"
    yml.write_text(src.replace(line, line.replace("# ", "", 1)), encoding="utf-8")                # tolto il # come dice il commento
    cfg = cfgmod.load(str(yml))
    assert cfg["tools"]["homeassistant"] == {"url": "http://192.168.1.20:8123"}
    tok = Path(os.path.expanduser(HA.TOKEN_FILE))                                                 # (conftest: una HOME finta)
    tok.parent.mkdir(parents=True, exist_ok=True)
    tok.write_text("segreto-di-prova\n")
    seen = []

    def handler(req):
        seen.append(req)
        return httpx.Response(200, json=[{"entity_id": "light.cucina", "state": "off", "attributes": {"friendly_name": "Luce cucina"}}]
                              if req.url.path == "/api/states" else [])
    t = Tools(cfg, Memory())
    t.ha_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(HA, "_posix_perms", lambda: False)
    assert run(t, "CASA", "on|luce cucina") == "Fatto: acceso «Luce cucina»."
    post = [q for q in seen if q.method == "POST"]
    assert [str(q.url) for q in post] == ["http://192.168.1.20:8123/api/services/light/turn_on"] and json.loads(post[0].content) == {"entity_id": "light.cucina"}
    assert post[0].headers["authorization"] == "Bearer segreto-di-prova"


def test_on_windows_a_missing_home_assistant_token_points_to_the_file_not_the_keychain(tmp_path, monkeypatch):
    t, _seen = ha_tools(tmp_path, token=None)
    monkeypatch.setattr(sys, "platform", "win32")
    out = run(t, "CASA", "on|cucina")
    assert "Manca il token" in out and "homeassistant_token" in out and "Portachiavi" not in out, out
    monkeypatch.setattr(HA, "_posix_perms", lambda: False)
    (tmp_path / "ha_token").write_text("segreto-di-prova")                                       # su Windows il file (senza 0600) basta
    assert "Fatto" in run(t, "CASA", "on|luce cucina")


# ------------------------------------------------------------------------------------------------ «cosa sai fare?»
async def test_what_can_you_do_follows_the_powers_written_in_the_configuration_too(tmp_path):
    t, _r = make(tmp_path)                                                                        # (make: `powers:` della configurazione)
    full = await t.run(ToolCall("AIUTO", ""))
    assert "telefonare" in full and "schermo" not in full and "Non so" not in full
    t.cfg["powers"] = {"calls": False, "screen_mac": True}
    out = await t.run(ToolCall("AIUTO", ""))
    assert "telefonare" not in out and "schermo" in out


def test_smart_turn_can_be_switched_on_from_the_configuration_file_like_the_tools():
    from aria import smart_turn as S
    sess = object()                                                                               # (una sessione finta: onnxruntime «c'e'»)
    assert S.SmartTurn({"powers": {"smart_turn": True}}, session=sess).enabled()
    assert not S.SmartTurn({"powers": {"smart_turn": False}}, session=sess).enabled()
    assert not S.SmartTurn({}, session=sess).enabled()                                            # di fabbrica: spento
