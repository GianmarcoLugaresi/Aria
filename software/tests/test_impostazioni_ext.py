"""BASE-03: la pagina «Estensioni» (python -m aria.models ext ...): nessun programma vero parte mai."""
import json
import sys

import pytest
import yaml

from aria import config as cfgmod
from aria import estensioni
from aria import impostazioni as I
from aria import models as M
from aria import profiles as P


@pytest.fixture
def cfg(tmp_path):
    (tmp_path / "cfg").mkdir()
    p = tmp_path / "cfg" / "config.yaml"
    p.write_text(yaml.safe_dump({"data_dir": str(tmp_path / "data")}), encoding="utf-8")
    return str(p)


def call(capsys, *argv, cfg, data=None):
    args = [*argv] + (["--data", json.dumps(data)] if data is not None else [])
    code = M.main([*args, "--config", cfg])
    res = json.loads(capsys.readouterr().out)
    assert (code == 0) == bool(res["ok"])
    return res


PROG = {"name": "Note", "command": sys.executable, "args": ["/x/server.js"], "env": {"VAULT": "SEGRETO-VALORE"}}


def add(capsys, cfg, **kw):
    return call(capsys, "ext", "add", cfg=cfg, data={**PROG, **kw})


def ext(r, name="Note"):
    return [e for e in r["extensions"] if e["name"] == name][0]


def test_add_stores_it_switched_off_and_status_never_shows_env_values(capsys, cfg):
    r = add(capsys, cfg)
    e = ext(r)
    assert e == {"name": "Note", "command": sys.executable, "args": ["/x/server.js"], "env_keys": ["VAULT"], "on": False, "found": True, "phrases": []}
    assert r["power"] is False and r["private"] is False
    assert "SEGRETO-VALORE" not in json.dumps(call(capsys, "ext", "status", cfg=cfg))
    assert P.load_settings(cfg)["mcp_servers"][0]["env"] == {"VAULT": "SEGRETO-VALORE"}      # (i valori stanno solo in settings.json)


def test_add_errors(capsys, cfg):
    add(capsys, cfg)
    for bad in ({"name": ""}, {"name": "x" * 41}, {"name": "note"},                       # vuoto, troppo lungo, doppio (senza badare alle maiuscole)
                {"name": "B", "command": "/non/esiste/programma"}, {"name": "B", "command": ""}, {"name": "B", "command": "/etc/hosts"},
                {"name": "B", "args": "non una lista"}, {"name": "B", "args": [1]},
                {"name": "B", "env": {"1BAD": "x"}}, {"name": "B", "env": {"OK": 5}}, {"name": "B", "env": ["x"]}):
        code = M.main(["ext", "add", "--data", json.dumps({**PROG, **bad}), "--config", cfg])
        out = json.loads(capsys.readouterr().out)
        assert code == 1 and out["ok"] is False and out["error"], bad
    assert len(P.load_settings(cfg)["mcp_servers"]) == 1


def test_set_keeps_phrases_and_env_and_switches_off(capsys, cfg):
    add(capsys, cfg)
    call(capsys, "ext", "phrase-set", "Note", cfg=cfg, data={"phrase": "cerca nelle note", "tool": "search", "arg": "query"})
    call(capsys, "ext", "power", "Note", "on", cfg=cfg)
    r = call(capsys, "ext", "set", "Note", cfg=cfg, data={"args": ["/y/other.js"]})
    e = ext(r)
    assert e["on"] is False and e["args"] == ["/y/other.js"] and e["env_keys"] == ["VAULT"] and len(e["phrases"]) == 1
    r = call(capsys, "ext", "set", "Note", cfg=cfg, data={"env": {"A": "1", "B": "2"}})
    assert ext(r)["env_keys"] == ["A", "B"]
    code = M.main(["ext", "set", "Note", "--data", json.dumps({"command": "/non/esiste"}), "--config", cfg])
    assert code == 1 and json.loads(capsys.readouterr().out)["ok"] is False
    code = M.main(["ext", "set", "Boh", "--data", "{}", "--config", cfg])
    assert code == 1 and json.loads(capsys.readouterr().out)["ok"] is False


def test_power_on_needs_the_program(capsys, cfg):
    add(capsys, cfg)
    assert ext(call(capsys, "ext", "power", "Note", "on", cfg=cfg))["on"] is True
    assert ext(call(capsys, "ext", "power", "Note", "off", cfg=cfg))["on"] is False
    e = P.load_settings(cfg)["mcp_servers"]
    e[0]["command"] = "/sparito/programma"
    P.set_setting(cfg, "mcp_servers", e)
    st = call(capsys, "ext", "status", cfg=cfg)
    assert ext(st)["found"] is False
    code = M.main(["ext", "power", "Note", "on", "--config", cfg])
    assert code == 1 and json.loads(capsys.readouterr().out)["ok"] is False
    assert P.load_settings(cfg)["mcp_servers"][0]["on"] is False
    assert M.main(["ext", "power", "Note", "forse", "--config", cfg]) == 1
    capsys.readouterr()


def test_remove(capsys, cfg):
    add(capsys, cfg)
    assert call(capsys, "ext", "remove", "Note", cfg=cfg)["extensions"] == []
    assert "mcp_servers" not in P.load_settings(cfg)
    assert M.main(["ext", "remove", "Note", "--config", cfg]) == 1
    capsys.readouterr()


def phrase(capsys, cfg, ph, name="Note", ok=True, **kw):
    data = {"phrase": ph, "tool": "search", "arg": "query", **kw}
    code = M.main(["ext", "phrase-set", name, "--data", json.dumps(data), "--config", cfg])
    out = json.loads(capsys.readouterr().out)
    assert (code == 0) == ok, out
    return out


def test_phrase_set_accepted_and_stored_in_the_engine_shape(capsys, cfg):
    add(capsys, cfg)
    r = phrase(capsys, cfg, "Cerca nelle note", fixed={"limit": 5}, ask=False)
    assert ext(r)["phrases"] == [{"phrase": "Cerca nelle note", "tool": "search", "arg": "query", "fixed": {"limit": 5}, "ask": False}]
    r = phrase(capsys, cfg, "apri le note", arg=None)
    assert ext(r)["phrases"][1] == {"phrase": "apri le note", "tool": "search", "arg": None, "fixed": {}, "ask": True}
    c = {"estensioni": P.load_settings(cfg)["mcp_servers"]}
    c["estensioni"][0]["on"] = True
    call_ = estensioni.match(c, "cerca nelle note pizza")                                    # ...e il motore le capisce
    assert call_ is not None and call_.name == "ESTENSIONE"


@pytest.mark.parametrize("bad", [{"phrase": "note"}, {"phrase": "sì grazie"}, {"phrase": "ok stop"}, {"phrase": ""}, {"phrase": "due parole", "tool": ""},
                                 {"phrase": "due parole", "arg": ""}, {"phrase": "due parole", "arg": 5}, {"phrase": "due parole", "fixed": [1]},
                                 {"phrase": "due parole", "fixed": {"x": "y" * 3000}}, {"phrase": "due parole", "ask": "si"}])
def test_phrase_set_refused(capsys, cfg, bad):
    add(capsys, cfg)
    data = {"phrase": "due parole", "tool": "search", "arg": "query", **bad}
    code = M.main(["ext", "phrase-set", "Note", "--data", json.dumps(data), "--config", cfg])
    out = json.loads(capsys.readouterr().out)
    assert code == 1 and out["ok"] is False and out["error"]
    assert ext(call(capsys, "ext", "status", cfg=cfg))["phrases"] == []


def test_phrase_duplicates_across_extensions_and_custom_commands(capsys, cfg, tmp_path):
    add(capsys, cfg)
    add(capsys, cfg, name="Altra")
    phrase(capsys, cfg, "cerca nelle note")
    phrase(capsys, cfg, "Cerca  nelle NOTE per favore", name="Altra", ok=False)              # uguale una volta normalizzata
    phrase(capsys, cfg, "cerca nelle note", ok=False)
    P.set_setting(cfg, "custom_commands", {"serata film": ["metti la musica"]})
    phrase(capsys, cfg, "serata film", name="Altra", ok=False)
    # ...e nell'altro senso: «Comandi tuoi» rifiuta una frase collegata a un'estensione
    code = M.main(["phrases", "set", "--data", json.dumps({"phrase": "cerca nelle note", "steps": ["metti la musica"]}), "--config", cfg])
    out = json.loads(capsys.readouterr().out)
    assert code == 1 and out["ok"] is False and "estensione" in out["error"]
    # frasi scritte a mano in config.yaml
    p = tmp_path / "cfg" / "config.yaml"
    p.write_text(yaml.safe_dump({"data_dir": str(tmp_path / "data"), "frasi": {"buon caffè": ["metti la musica"]}}), encoding="utf-8")
    phrase(capsys, cfg, "buon caffè", name="Altra", ok=False)


def test_phrase_old_renames_in_place_and_remove(capsys, cfg):
    add(capsys, cfg)
    phrase(capsys, cfg, "cerca nelle note")
    phrase(capsys, cfg, "apri le note", arg=None)
    r = phrase(capsys, cfg, "trova nelle note", old="cerca nelle note", tool="find")
    assert [(b["phrase"], b["tool"]) for b in ext(r)["phrases"]] == [("trova nelle note", "find"), ("apri le note", "search")]
    phrase(capsys, cfg, "apri le note", old="trova nelle note", ok=False)                    # rinominare su una frase di un'altra voce: no
    r = call(capsys, "ext", "phrase-remove", "Note", cfg=cfg, data={"phrase": "Trova nelle note"})
    assert [b["phrase"] for b in ext(r)["phrases"]] == ["apri le note"]
    assert M.main(["ext", "phrase-remove", "Note", "--data", json.dumps({"phrase": "boh boh"}), "--config", cfg]) == 1
    capsys.readouterr()


def test_tools_with_a_fake_probe_works_even_when_switched_off(capsys, cfg, monkeypatch):
    add(capsys, cfg)
    seen = {}

    async def fake(server, spawner=None):
        seen["name"] = server["name"]
        return estensioni.describe_tools([{"name": "search", "description": "Cerca", "inputSchema": {"properties": {"query": {"type": "string"}}, "required": ["query"]},
                                           "annotations": {"readOnlyHint": True}}])
    monkeypatch.setattr(estensioni, "probe", fake)
    r = call(capsys, "ext", "tools", "Note", cfg=cfg)
    assert seen["name"] == "Note" and r["tools"] == [{"name": "search", "title": "", "description": "Cerca.", "read_only": True, "text_args": ["query"], "required": ["query"]}]


def test_tools_errors_are_fixed_messages_never_the_programs_text(capsys, cfg, monkeypatch):
    add(capsys, cfg)

    async def closed(server, spawner=None):
        raise estensioni.ExtError("closed", server["name"])

    async def weird(server, spawner=None):
        raise RuntimeError("TRACEBACK con SEGRETO-VALORE")
    monkeypatch.setattr(estensioni, "probe", closed)
    assert M.main(["ext", "tools", "Note", "--config", cfg]) == 1
    assert json.loads(capsys.readouterr().out)["error"] == "L'estensione «Note» si è chiusa all'improvviso."
    monkeypatch.setattr(estensioni, "probe", weird)
    assert M.main(["ext", "tools", "Note", "--config", cfg]) == 1
    out = capsys.readouterr().out
    assert "SEGRETO" not in out and "TRACEBACK" not in out and json.loads(out)["error"]
    assert M.main(["ext", "tools", "Boh", "--config", cfg]) == 1
    capsys.readouterr()


def test_real_program_is_never_started_in_tests(capsys, cfg):
    add(capsys, cfg)
    r = M.main(["ext", "tools", "Note", "--config", cfg])                                       # (ARIA_NO_REAL_MAC ferma lo spawn vero)
    out = json.loads(capsys.readouterr().out)
    from aria import macos
    macos.BLOCKED.clear()
    assert r == 1 and out["ok"] is False


def test_the_engine_config_exposes_the_stored_list(capsys, cfg, tmp_path):
    add(capsys, cfg)
    phrase(capsys, cfg, "cerca nelle note")
    call(capsys, "ext", "power", "Note", "on", cfg=cfg)
    c = cfgmod.load(cfg)
    assert c["estensioni"] == P.load_settings(cfg)["mcp_servers"] and c["estensioni"][0]["phrases"][0]["phrase"] == "cerca nelle note"
    assert [s["name"] for s in estensioni.servers(c)] == ["Note"]
    assert any(b["phrase"] == "cerca nelle note" for _s, b in estensioni.bindings(c))
