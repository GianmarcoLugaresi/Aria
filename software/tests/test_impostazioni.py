"""Blocco 8: le pagine delle Impostazioni parlano con `python -m aria.models <comando>`: un solo JSON in uscita, offline e in una cartella provvisoria."""
import io
import json
import os
import re
import stat
import sys

import pytest
import yaml

from aria import chains
from aria import impostazioni as I
from aria import models as M
from aria import profiles as P
from aria.memory import Memory


@pytest.fixture
def cfg(tmp_path):
    (tmp_path / "cfg").mkdir()
    p = tmp_path / "cfg" / "config.yaml"
    p.write_text(yaml.safe_dump({"data_dir": str(tmp_path / "data")}), encoding="utf-8")
    return str(p)


def call(capsys, *argv, cfg, stdin=None, monkeypatch=None):
    if stdin is not None:
        monkeypatch.setattr(sys, "stdin", io.StringIO(stdin))
    code = M.main([*argv, "--config", cfg])
    out = capsys.readouterr().out
    res = json.loads(out)                                   # UN solo oggetto JSON
    assert (code == 0) == bool(res["ok"])
    return res


def seed(cfg):
    m = Memory(I.db_path(cfg)) if os.path.isdir(I.data_dir(cfg)) else None
    if m is None:
        os.makedirs(I.data_dir(cfg))
        m = Memory(I.db_path(cfg))
    m.set_profile("name", "Mario")
    m.set_profile("city", "Roma")
    m.set_profile("_last_topic", "il mio esame")
    fid = m.add_fact("Ha un cane di nome Briciola", importance=4)
    m.add_fact("Domani ha un esame di storia", kind="evento", due=1.0)
    m.set_place("le chiavi", "nel cassetto")
    m.set_date("Luca", 5, 3, 1990)
    m.set_date("_me", 7, 9)
    m.set_opinion("mare", "montagna", "mare")
    m.add_said("oggi ho parlato con mia sorella")
    m.add_session("una sessione")
    m.db.close()
    return fid


# ------------------------------------------------------------------ memoria
def test_memory_status_without_a_database_is_empty_and_creates_nothing(capsys, cfg):
    r = call(capsys, "memory", "status", cfg=cfg)
    assert r["ok"] and r["facts"] == [] and r["said_count"] == 0 and r["private"] is False
    assert not os.path.exists(I.db_path(cfg))


def test_memory_status_lists_everything_but_hidden_profile_keys(capsys, cfg):
    seed(cfg)
    r = call(capsys, "memory", "status", cfg=cfg)
    assert [p["key"] for p in r["profile"]] == ["name", "city"] and r["profile"][0]["label"] == "Nome" and r["profile"][0]["value"] == "Mario"
    assert all(not p["key"].startswith("_") for p in r["profile"])
    assert len(r["facts"]) == 2
    assert {f["kind"] for f in r["facts"]} == {"fatto", "evento"} and all(isinstance(f["id"], int) for f in r["facts"])
    assert r["places"][0]["place"] == "nel cassetto" and r["opinions"][0]["pick"] == "mare" and r["said_count"] == 1
    assert {d["who"] for d in r["dates"]} == {"Luca", "Il tuo compleanno"}


def test_memory_fact_edit_and_delete(capsys, cfg):
    fid = seed(cfg)
    assert call(capsys, "memory", "fact-edit", str(fid), "--data", json.dumps({"text": "Ha un gatto di nome Nuvola"}), cfg=cfg)["ok"]
    texts = [f["text"] for f in call(capsys, "memory", "status", cfg=cfg)["facts"]]
    assert "Ha un gatto di nome Nuvola" in texts and "Ha un cane di nome Briciola" not in texts
    m = Memory(I.db_path(cfg))                                            # anche la ricerca ritrova il testo nuovo
    assert m.db.execute("SELECT count(*) FROM facts_fts WHERE facts_fts MATCH 'gatto'").fetchone()[0] == 1
    m.db.close()
    bad = call(capsys, "memory", "fact-edit", str(fid), "--data", json.dumps({"text": "  "}), cfg=cfg)
    assert bad["ok"] is False and bad["error"]
    assert call(capsys, "memory", "fact-delete", str(fid), cfg=cfg)["ok"]
    assert call(capsys, "memory", "fact-delete", str(fid), cfg=cfg)["ok"] is False


def test_memory_edit_refuses_a_duplicate_and_private_mode(capsys, cfg):
    fid = seed(cfg)
    other = [f for f in call(capsys, "memory", "status", cfg=cfg)["facts"] if f["id"] != fid][0]
    r = call(capsys, "memory", "fact-edit", str(fid), "--data", json.dumps({"text": other["text"]}), cfg=cfg)
    assert r["ok"] is False
    m = Memory(I.db_path(cfg)); m.set_private(True); m.db.close()
    assert call(capsys, "memory", "fact-edit", str(fid), "--data", json.dumps({"text": "Qualcosa di nuovo"}), cfg=cfg)["ok"] is False
    assert call(capsys, "memory", "profile-set", "name", "--data", json.dumps({"value": "Luigi"}), cfg=cfg)["ok"] is False
    assert call(capsys, "memory", "fact-delete", str(fid), cfg=cfg)["ok"]                      # dimenticare si puo' sempre


def test_memory_profile_set_delete_and_hidden_keys_are_untouchable(capsys, cfg):
    seed(cfg)
    assert call(capsys, "memory", "profile-set", "name", "--data", json.dumps({"value": "Luigi"}), cfg=cfg)["ok"]
    assert call(capsys, "memory", "profile-set", "_last_topic", "--data", json.dumps({"value": "x"}), cfg=cfg)["ok"] is False
    assert call(capsys, "memory", "profile-set", "colore", "--data", json.dumps({"value": "x"}), cfg=cfg)["ok"] is False      # solo chiavi gia' mostrate
    assert call(capsys, "memory", "profile-delete", "_last_topic", cfg=cfg)["ok"] is False
    assert call(capsys, "memory", "profile-delete", "city", cfg=cfg)["ok"]
    assert [p["value"] for p in call(capsys, "memory", "status", cfg=cfg)["profile"]] == ["Luigi"]
    m = Memory(I.db_path(cfg)); assert m.get_profile("_last_topic") == "il mio esame"; m.db.close()


def test_memory_delete_place_date_opinion_and_said(capsys, cfg):
    seed(cfg)
    st = call(capsys, "memory", "status", cfg=cfg)
    assert call(capsys, "memory", "place-delete", st["places"][0]["key"], cfg=cfg)["ok"]
    assert call(capsys, "memory", "date-delete", "Luca", cfg=cfg)["ok"]
    assert call(capsys, "memory", "date-delete", "Il tuo compleanno", cfg=cfg)["ok"]
    assert call(capsys, "memory", "opinion-delete", st["opinions"][0]["key"], cfg=cfg)["ok"]
    assert call(capsys, "memory", "place-delete", "boh", cfg=cfg)["ok"] is False
    assert call(capsys, "memory", "said-clear", cfg=cfg) == {"ok": True, "removed": 1}
    st = call(capsys, "memory", "status", cfg=cfg)
    assert st["places"] == st["dates"] == st["opinions"] == [] and st["said_count"] == 0


def test_memory_forget_all_needs_confirmation(capsys, cfg):
    seed(cfg)
    assert call(capsys, "memory", "forget-all", cfg=cfg)["ok"] is False
    assert call(capsys, "memory", "forget-all", "--data", json.dumps({"confirm": False}), cfg=cfg)["ok"] is False
    assert call(capsys, "memory", "status", cfg=cfg)["facts"]
    m = Memory(I.db_path(cfg)); m.set_private(True); m.db.close()
    assert call(capsys, "memory", "forget-all", "--data", json.dumps({"confirm": True}), cfg=cfg)["ok"]
    st = call(capsys, "memory", "status", cfg=cfg)
    assert st["facts"] == st["places"] == st["dates"] == st["opinions"] == st["profile"] == [] and st["said_count"] == 0
    assert st["private"] is True                                                                # l'interruttore resta com'era
    m = Memory(I.db_path(cfg)); assert m.get_profile("_last_topic") is None and m.last_session() is None; m.db.close()


# ------------------------------------------------------------------ carattere e risposte
def test_character_set_clamps_keeps_the_rest_and_zero_removes_the_key(capsys, cfg):
    assert call(capsys, "character", "status", cfg=cfg)["character"] == {"ironica": 0.0, "diretta": 0.0, "curiosa": 0.0}
    r = call(capsys, "character", "set", "--data", json.dumps({"ironica": 5, "diretta": -0.25}), cfg=cfg)
    assert r["character"] == {"ironica": 1.0, "diretta": -0.25, "curiosa": 0.0} and r["labels"]["ironica"] == ["Più calma", "Più ironica"]
    assert P.load_settings(cfg)["character"]["ironica"] == 1.0
    r = call(capsys, "character", "set", "--data", json.dumps({"ironica": 0, "diretta": 0, "curiosa": 0}), cfg=cfg)
    assert r["character"]["ironica"] == 0.0 and "character" not in P.load_settings(cfg)
    assert call(capsys, "character", "set", "--data", json.dumps({"ironica": "tanto"}), cfg=cfg)["ok"] is False
    assert call(capsys, "character", "set", "--data", "{non json", cfg=cfg)["ok"] is False


def test_prefs_status_set_and_mutual_exclusion(capsys, cfg):
    r = call(capsys, "prefs", "status", cfg=cfg)
    assert [p["id"] for p in r["prefs"]] == ["corte", "lunghe", "niente_nome", "niente_domande", "lei", "niente_battute"] and not any(p["on"] for p in r["prefs"])
    assert r["prefs"][0]["label"] == "Risposte brevi"
    call(capsys, "prefs", "set", "corte", "on", cfg=cfg)
    call(capsys, "prefs", "set", "lei", "on", cfg=cfg)
    r = call(capsys, "prefs", "set", "lunghe", "on", cfg=cfg)
    assert {p["id"] for p in r["prefs"] if p["on"]} == {"lunghe", "lei"}
    assert P.load_settings(cfg)["reply_prefs"] == ["lunghe", "lei"]
    r = call(capsys, "prefs", "set", "lei", "off", cfg=cfg)
    assert {p["id"] for p in r["prefs"] if p["on"]} == {"lunghe"}
    assert call(capsys, "prefs", "set", "boh", "on", cfg=cfg)["ok"] is False
    assert call(capsys, "prefs", "set", "lei", "forse", cfg=cfg)["ok"] is False


def test_the_engine_reads_what_the_pages_write(capsys, cfg):
    """memoria.py rilegge character e reply_prefs da settings.json: lo stesso formato che scriviamo."""
    from aria.memoria import PREF_KEYS
    call(capsys, "prefs", "set", "niente_nome", "on", cfg=cfg)
    call(capsys, "character", "set", "--data", json.dumps({"curiosa": -1}), cfg=cfg)
    s = P.load_settings(cfg)
    assert s["reply_prefs"] == ["niente_nome"] and set(s["reply_prefs"]) <= set(PREF_KEYS)
    from aria import arbiter
    assert arbiter.character(s["character"])["curiosa"] == -1.0


# ------------------------------------------------------------------ comandi tuoi
def phrase(capsys, cfg, name, steps, old=None):
    return call(capsys, "phrases", "set", "--data", json.dumps({"phrase": name, "steps": steps, "old": old}), cfg=cfg)


def test_phrases_accept_valid_and_the_engine_runs_them(capsys, cfg):
    r = phrase(capsys, cfg, "serata film", ["abbassa il volume al 30", "apri Netflix"])
    assert r["ok"] and r["phrases"][0] == {"phrase": "serata film", "steps": ["abbassa il volume al 30", "apri Netflix"], "problems": [], "source": "settings"}
    cfg_dict = I.apply_to_config({}, P.load_settings(cfg))
    assert chains.macro_steps(cfg_dict, "Aria, serata film per favore") == ["abbassa il volume al 30", "apri Netflix"]


def test_phrases_refuse_what_the_engine_would_refuse(capsys, cfg):
    assert phrase(capsys, cfg, "film", ["metti la musica"])["ok"] is False                       # una parola sola
    assert phrase(capsys, cfg, "sì", ["metti la musica"])["ok"] is False
    r = phrase(capsys, cfg, "chiama mamma", ["chiama la mamma"])
    assert r["ok"] is False and r["step"] == 0
    r = phrase(capsys, cfg, "serata strana", ["metti la musica", "blablabla zzz qqq"])
    assert r["ok"] is False and r["step"] == 1
    assert phrase(capsys, cfg, "serata vuota", [])["ok"] is False
    assert phrase(capsys, cfg, "serata lunga", ["metti la musica"] * (chains.MAX_STEPS + 1))["ok"] is False
    assert phrase(capsys, cfg, "serata vuota", ["metti la musica", " "])["step"] == 1


def test_phrases_rename_with_old_keeps_the_place_and_refuses_duplicates(capsys, cfg):
    phrase(capsys, cfg, "serata film", ["metti la musica"])
    phrase(capsys, cfg, "pausa caffè", ["metti un timer"])
    r = phrase(capsys, cfg, "serata cinema", ["metti la musica", "alza il volume"], old="serata film")
    assert [p["phrase"] for p in r["phrases"]] == ["serata cinema", "pausa caffè"]
    assert phrase(capsys, cfg, "Pausa Caffè", ["metti la musica"], old="serata cinema")["ok"] is False
    r = phrase(capsys, cfg, "pausa caffè", ["metti la musica"])                                  # senza «old»: aggiorna quella uguale
    assert [p["phrase"] for p in r["phrases"]] == ["serata cinema", "pausa caffè"] and r["phrases"][1]["steps"] == ["metti la musica"]


def test_phrases_remove_and_config_yaml_ones_are_read_only(capsys, tmp_path):
    p = tmp_path / "c" / "config.yaml"
    p.parent.mkdir()
    p.write_text(yaml.safe_dump({"data_dir": str(tmp_path / "d"), "frasi": {"buon caffè": ["metti la musica"]}}), encoding="utf-8")
    cfg = str(p)
    phrase(capsys, cfg, "serata film", ["metti la musica"])
    st = call(capsys, "phrases", "status", cfg=cfg)
    assert {(x["phrase"], x["source"]) for x in st["phrases"]} == {("serata film", "settings"), ("buon caffè", "config")}
    assert call(capsys, "phrases", "remove", "--data", json.dumps({"phrase": "buon caffè"}), cfg=cfg)["ok"] is False
    r = call(capsys, "phrases", "remove", "--data", json.dumps({"phrase": "serata film"}), cfg=cfg)
    assert [x["phrase"] for x in r["phrases"]] == ["buon caffè"] and "custom_commands" not in P.load_settings(cfg)
    assert call(capsys, "phrases", "remove", "--data", json.dumps({"phrase": "serata film"}), cfg=cfg)["ok"] is False
    assert yaml.safe_load(p.read_text(encoding="utf-8"))["frasi"] == {"buon caffè": ["metti la musica"]}      # config.yaml non si riscrive


def test_phrases_status_flags_a_stored_phrase_that_stopped_working(capsys, cfg):
    P.set_setting(cfg, "custom_commands", {"sì": ["metti la musica"], "serata film": ["chiama la mamma"]})
    st = call(capsys, "phrases", "status", cfg=cfg)["phrases"]
    assert all(x["problems"] for x in st)


def test_phrases_in_english(capsys, cfg, english):
    r = phrase(capsys, cfg, "movie night", ["turn the volume down to 30", "play some music"])
    assert r["ok"], r
    r = phrase(capsys, cfg, "call mum now", ["call my mom"])
    assert r["ok"] is False and r["step"] == 0 and "doesn't run by itself" in r["error"]


# ------------------------------------------------------------------ Home Assistant
class FakeKeychain:
    def __init__(self):
        self.token, self.argvs = None, []

    def __call__(self, argv, stdin=None):
        self.argvs.append(list(argv))
        if "-i" in argv:
            m = re.search(r'-w "([^"]*)"', stdin or "")
            self.token = m.group(1) if m else self.token
            return 0, "", ""
        if argv[1] == "delete-generic-password":
            had, self.token = self.token is not None, None
            return (0 if had else 44), "", ""
        if argv[1] == "find-generic-password":
            if self.token is None:
                return 44, "", ""
            return 0, (self.token + "\n" if "-w" in argv else "attributes"), ""
        raise AssertionError(argv)


@pytest.fixture
def kc(monkeypatch):
    k = FakeKeychain()
    monkeypatch.setattr(I, "_security", k)
    return k


TOKEN = "eyJhbGciOi.JIUzI1NiIsInR5c.CI6IkpXVCJ9-token"


def test_ha_set_url_validation(capsys, cfg, kc):
    assert call(capsys, "ha", "set-url", "--data", json.dumps({"url": "http://casa.example.com"}), cfg=cfg)["ok"] is False
    assert call(capsys, "ha", "set-url", "--data", json.dumps({"url": "file:///etc/passwd"}), cfg=cfg)["ok"] is False
    assert call(capsys, "ha", "set-url", "--data", json.dumps({"url": "https://casa.example.com/"}), cfg=cfg)["url"] == "https://casa.example.com"
    assert call(capsys, "ha", "set-url", "--data", json.dumps({"url": "http://homeassistant.local:8123"}), cfg=cfg)["url"] == "http://homeassistant.local:8123"
    assert P.load_settings(cfg)["home_assistant"] == {"url": "http://homeassistant.local:8123"}
    assert I.apply_to_config({}, P.load_settings(cfg))["tools"]["homeassistant"]["url"] == "http://homeassistant.local:8123"
    assert call(capsys, "ha", "status", cfg=cfg)["url"] == "http://homeassistant.local:8123"
    assert call(capsys, "ha", "set-url", "--data", json.dumps({"url": ""}), cfg=cfg) == {"ok": True, "url": ""}
    assert "home_assistant" not in P.load_settings(cfg)


def test_ha_status_url_falls_back_to_config_yaml(capsys, tmp_path, kc):
    p = tmp_path / "config.yaml"
    p.write_text(yaml.safe_dump({"data_dir": str(tmp_path / "d"), "tools": {"homeassistant": {"url": "http://192.168.1.5:8123"}}}), encoding="utf-8")
    r = call(capsys, "ha", "status", cfg=str(p))
    assert r["url"] == "http://192.168.1.5:8123" and r["token"] == "none" and r["power"] is True and r["supported"] is True


def test_ha_token_on_the_mac_goes_to_the_keychain_through_stdin_only(capsys, cfg, kc, monkeypatch):
    monkeypatch.setattr(I, "_on_mac", lambda: True)
    r = call(capsys, "ha", "set-token", cfg=cfg, stdin=TOKEN + "\n", monkeypatch=monkeypatch)
    assert r == {"ok": True, "token": "keychain"} and kc.token == TOKEN
    assert not any(TOKEN in a for argv in kc.argvs for a in argv)                               # mai nella riga di comando
    assert not os.path.exists(I.token_file())
    assert call(capsys, "ha", "status", cfg=cfg)["token"] == "keychain"
    assert call(capsys, "ha", "clear-token", cfg=cfg) == {"ok": True, "token": "none"} and kc.token is None
    assert call(capsys, "ha", "status", cfg=cfg)["token"] == "none"


def test_ha_token_elsewhere_goes_to_a_file_with_mode_600(capsys, cfg, kc, monkeypatch):
    monkeypatch.setattr(I, "_on_mac", lambda: False)
    r = call(capsys, "ha", "set-token", cfg=cfg, stdin=TOKEN + "\n", monkeypatch=monkeypatch)
    assert r == {"ok": True, "token": "file"} and kc.argvs == []
    p = I.token_file()
    assert p.startswith(os.path.expanduser("~")) and open(p).read().strip() == TOKEN
    if sys.platform != "win32":
        assert stat.S_IMODE(os.stat(p).st_mode) == 0o600
    from aria import homeassistant as HA
    if sys.platform != "win32":
        assert HA.token_from_file() == TOKEN                                                    # quello che legge il motore
    assert call(capsys, "ha", "status", cfg=cfg)["token"] == "file"
    assert call(capsys, "ha", "clear-token", cfg=cfg)["token"] == "none" and not os.path.exists(p)


def test_ha_set_token_rejects_odd_tokens_and_never_echoes_them(capsys, cfg, kc, monkeypatch):
    monkeypatch.setattr(I, "_on_mac", lambda: True)
    for bad in ("", "corto", 'abc" ; delete-generic-password -s x "def1234', "con spazi dentro 12345678"):
        r = call(capsys, "ha", "set-token", cfg=cfg, stdin=bad + "\n", monkeypatch=monkeypatch)
        assert r["ok"] is False and bad not in json.dumps(r) or bad == ""
    assert kc.argvs == [] and kc.token is None
    r = call(capsys, "ha", "set-token", cfg=cfg, stdin=TOKEN + "\n", monkeypatch=monkeypatch)
    assert TOKEN not in json.dumps(r)


def test_ha_replaces_an_old_keychain_entry(capsys, cfg, kc, monkeypatch):
    monkeypatch.setattr(I, "_on_mac", lambda: True)
    kc.token = "vecchio-token-a-mano"
    call(capsys, "ha", "set-token", cfg=cfg, stdin=TOKEN + "\n", monkeypatch=monkeypatch)
    assert kc.token == TOKEN


def test_ha_test_with_a_fake_http_layer(capsys, cfg, kc, monkeypatch):
    monkeypatch.setattr(I, "_on_mac", lambda: False)
    assert call(capsys, "ha", "test", cfg=cfg)["ok"] is False                                   # senza indirizzo
    call(capsys, "ha", "set-url", "--data", json.dumps({"url": "http://homeassistant.local:8123"}), cfg=cfg)
    assert call(capsys, "ha", "test", cfg=cfg)["ok"] is False                                   # senza token
    call(capsys, "ha", "set-token", cfg=cfg, stdin=TOKEN + "\n", monkeypatch=monkeypatch)
    seen = {}

    def fake(code):
        def f(url, headers, timeout):
            seen.update(url=url, headers=headers, timeout=timeout)
            if code == "boom":
                raise OSError(f"connessione rifiutata {headers['Authorization']}")
            return code
        return f
    monkeypatch.setattr(I, "ha_fetch", fake(200))
    r = call(capsys, "ha", "test", cfg=cfg)
    assert r == {"ok": True, "message": "Collegata: Home Assistant risponde."}
    assert seen["url"] == "http://homeassistant.local:8123/api/" and seen["timeout"] == 5.0 and seen["headers"]["Authorization"] == f"Bearer {TOKEN}"
    for code in (401, 500, "boom"):
        monkeypatch.setattr(I, "ha_fetch", fake(code))
        r = call(capsys, "ha", "test", cfg=cfg)
        assert r["ok"] is False and TOKEN not in json.dumps(r)


def test_real_network_is_blocked_in_the_tests(monkeypatch):
    from aria import sapere
    with pytest.raises(sapere.NetBlocked):
        I.ha_fetch("http://homeassistant.local:8123/api/", {}, 5.0)
    sapere.BLOCKED.clear()


def test_unknown_commands_and_actions_are_json_errors(capsys, cfg):
    for argv in (("memory", "boh"), ("ha", "boh"), ("phrases", "boh"), ("backup", "export")):
        r = call(capsys, *argv, cfg=cfg)
        assert r["ok"] is False and r["error"]


def test_errors_speak_english_when_the_app_does(capsys, cfg, english):
    r = call(capsys, "memory", "forget-all", cfg=cfg)
    assert r["error"] == "I need the confirmation to forget everything."
    assert call(capsys, "prefs", "status", cfg=cfg)["prefs"][0]["label"] == "Short answers"
