"""BASE-07: esportare, guardare e ripristinare il backup, in cartelle provvisorie (mai la vera ~/.aria)."""
import json
import os
import sqlite3
import zipfile

import pytest
import yaml

from aria import backup as B
from aria import impostazioni as I
from aria import models as M
from aria import profiles as P
from aria.memory import Memory


@pytest.fixture
def cfg(tmp_path):
    (tmp_path / "cfg").mkdir()
    (tmp_path / "data").mkdir()
    p = tmp_path / "cfg" / "config.yaml"
    p.write_text(yaml.safe_dump({"data_dir": str(tmp_path / "data")}), encoding="utf-8")
    return str(p)


def call(capsys, *argv, cfg):
    code = M.main([*argv, "--config", cfg])
    res = json.loads(capsys.readouterr().out)
    assert (code == 0) == bool(res["ok"])
    return res


def fill(cfg, fact="Ha un cane di nome Briciola"):
    m = Memory(I.db_path(cfg))
    m.add_fact(fact)
    m.set_profile("name", "Mario")
    m.db.close()
    d = I.data_dir(cfg)
    for name, body in (("timers.json", "[]"), ("voce.txt", "lola")):
        open(os.path.join(d, name), "w").write(body)
    open(os.path.join(d, "homeassistant_token"), "w").write("SEGRETISSIMO-TOKEN")
    open(os.path.join(d, "abitudini.json"), "w").write("{}")
    os.makedirs(os.path.join(d, "utterances"))
    open(os.path.join(d, "utterances", "a.wav"), "wb").write(b"RIFF")
    open(os.path.join(d, "aria.log"), "w").write("log")
    P.set_setting(cfg, "character", {"ironica": 1.0, "diretta": 0.0, "curiosa": 0.0})
    P.set_setting(cfg, "custom_commands", {"serata film": ["metti la musica"]})
    open(os.path.join(os.path.dirname(cfg), "persona.md"), "w").write("Sei Aria.")


def export(capsys, cfg, tmp_path, name="b.zip"):
    z = str(tmp_path / name)
    r = call(capsys, "backup", "export", "--data", json.dumps({"path": z}), cfg=cfg)
    assert r["ok"] and r["path"] == z
    return z, r


def write_zip(path, entries, manifest=True, files=None):
    with zipfile.ZipFile(path, "w") as zf:
        if manifest:
            zf.writestr("manifest.json", json.dumps({"format": 1, "created": "2026-12-07T10:00:00", "aria_version": "x",
                                                     "files": files if files is not None else sorted(entries)}))
        for n, b in entries.items():
            zf.writestr(n, b)


def test_export_contains_only_the_users_things(capsys, cfg, tmp_path):
    fill(cfg)
    z, r = export(capsys, cfg, tmp_path)
    names = set(zipfile.ZipFile(z).namelist())
    assert names == {"manifest.json", "memoria.db", "settings.json", "config.yaml", "persona.md", "timers.json", "voce.txt", "abitudini.json"}
    assert r["files"] == 7 and r["bytes"] == os.path.getsize(z)
    blob = b"".join(zipfile.ZipFile(z).read(n) for n in names)
    assert b"SEGRETISSIMO" not in blob and b"RIFF" not in blob
    info = call(capsys, "backup", "inspect", "--data", json.dumps({"path": z}), cfg=cfg)
    assert info["ok"] and "memoria.db" in info["files"] and "manifest.json" not in info["files"] and info["created"] and info["version"]


def test_round_trip_restores_memory_and_settings_with_a_safety_copy(capsys, cfg, tmp_path):
    fill(cfg)
    z, _ = export(capsys, cfg, tmp_path)
    m = Memory(I.db_path(cfg)); m.add_fact("Un fatto nuovo dopo il backup"); m.forget("Briciola"); m.db.close()
    P.set_setting(cfg, "custom_commands", None)
    r = call(capsys, "backup", "import", "--data", json.dumps({"path": z}), cfg=cfg)
    assert r["ok"] and r["restart"] is True and os.path.isfile(r["safety_copy"])
    assert os.path.basename(r["safety_copy"]).startswith("prima-del-ripristino-") and os.path.dirname(r["safety_copy"]) == os.path.dirname(cfg)
    m = Memory(I.db_path(cfg))
    assert m.all_facts() == ["Ha un cane di nome Briciola"] and m.get_profile("name") == "Mario"
    m.db.close()
    assert P.load_settings(cfg)["custom_commands"] == {"serata film": ["metti la musica"]}
    safe = zipfile.ZipFile(r["safety_copy"])                                     # la copia di sicurezza ha lo stato di PRIMA del ripristino
    tmp = tmp_path / "chk"; tmp.mkdir()
    safe.extract("memoria.db", tmp)
    assert "Un fatto nuovo dopo il backup" in [t for (t,) in sqlite3.connect(tmp / "memoria.db").execute("SELECT text FROM facts")]
    assert not [p for p in os.listdir(os.path.dirname(cfg)) if p.startswith(".ripristino-")]


def test_import_into_a_fresh_install(capsys, cfg, tmp_path):
    fill(cfg)
    z, _ = export(capsys, cfg, tmp_path)
    (tmp_path / "cfg2").mkdir()
    p2 = tmp_path / "cfg2" / "config.yaml"
    p2.write_text(yaml.safe_dump({"data_dir": str(tmp_path / "data2")}), encoding="utf-8")
    r = call(capsys, "backup", "import", "--data", json.dumps({"path": z}), cfg=str(p2))
    assert r["ok"] and "config.yaml" in r["skipped"]                              # la cartella dei dati era un'altra: config.yaml di qui non si tocca
    assert yaml.safe_load(p2.read_text())["data_dir"] == str(tmp_path / "data2")
    m = Memory(str(tmp_path / "data2" / "memoria.db")); assert m.all_facts() == ["Ha un cane di nome Briciola"]; m.db.close()
    assert (tmp_path / "data2" / "timers.json").exists() and (tmp_path / "cfg2" / "persona.md").exists()


@pytest.mark.parametrize("evil", ["../evil.json", "/etc/passwd", "sub/dir.json", "..\\x.json", "C:evil.json", "programma.sh", "homeassistant_token", "ha_token.txt", "memoria.db-wal"])
def test_bad_or_unknown_names_are_refused_and_nothing_changes(capsys, cfg, tmp_path, evil):
    fill(cfg)
    z = str(tmp_path / "evil.zip")
    write_zip(z, {"settings.json": "{}", evil: "x"})
    before = open(P.settings_path(cfg)).read()
    for cmd in ("inspect", "import"):
        r = call_fail(capsys, cmd, z, cfg)
        assert r["ok"] is False and r["error"]
    assert open(P.settings_path(cfg)).read() == before
    assert not [p for p in os.listdir(os.path.dirname(cfg)) if p.startswith("prima-del")]
    assert not (tmp_path / "evil.json").exists() and not (tmp_path / "cfg" / "evil.json").exists()


def call_fail(capsys, cmd, z, cfg):
    code = M.main(["backup", cmd, "--data", json.dumps({"path": z}), "--config", cfg])
    assert code == 1
    return json.loads(capsys.readouterr().out)


def test_other_broken_zips_are_refused(capsys, cfg, tmp_path):
    notzip = tmp_path / "x.zip"; notzip.write_text("niente")
    assert call_fail(capsys, "inspect", str(notzip), cfg)["ok"] is False
    assert call_fail(capsys, "inspect", str(tmp_path / "manca.zip"), cfg)["ok"] is False
    nomanifest = str(tmp_path / "n.zip"); write_zip(nomanifest, {"settings.json": "{}"}, manifest=False)
    assert call_fail(capsys, "inspect", nomanifest, cfg)["ok"] is False
    future = str(tmp_path / "f.zip")
    with zipfile.ZipFile(future, "w") as zf:
        zf.writestr("manifest.json", json.dumps({"format": 99, "files": []}))
    assert call_fail(capsys, "inspect", future, cfg)["ok"] is False
    lying = str(tmp_path / "l.zip"); write_zip(lying, {"settings.json": "{}"}, files=["settings.json", "timers.json"])
    assert call_fail(capsys, "import", lying, cfg)["ok"] is False
    baddb = str(tmp_path / "d.zip"); write_zip(baddb, {"memoria.db": b"questo non e' sqlite" * 50})
    assert call_fail(capsys, "import", baddb, cfg)["ok"] is False
    badjson = str(tmp_path / "j.zip"); write_zip(badjson, {"settings.json": "[1, 2"})
    assert call_fail(capsys, "import", badjson, cfg)["ok"] is False


def test_export_and_import_need_a_path_and_a_real_folder(capsys, cfg, tmp_path):
    assert call_fail(capsys, "export", "", cfg)["ok"] is False
    assert call_fail(capsys, "export", str(tmp_path / "no" / "b.zip"), cfg)["ok"] is False


def test_extensions_come_back_disabled(capsys, cfg, tmp_path):
    P.set_setting(cfg, "mcp_servers", [{"name": "a", "command": "npx foo", "on": True, "env": {"KEY": "SEGRETO"}}, {"name": "b", "command": "bar"}])
    z, _ = export(capsys, cfg, tmp_path)
    assert b"SEGRETO" not in zipfile.ZipFile(z).read("settings.json")
    r = call(capsys, "backup", "import", "--data", json.dumps({"path": z}), cfg=cfg)
    assert r["extensions_disabled"] == 2
    ext = P.load_settings(cfg)["mcp_servers"]
    assert [e["on"] for e in ext] == [False, False] and ext[0]["command"] == "npx foo" and ext[1]["name"] == "b"


def test_a_backup_without_extensions_leaves_the_local_ones_alone(capsys, cfg, tmp_path):
    z = str(tmp_path / "s.zip"); write_zip(z, {"settings.json": json.dumps({"profile": "media"})})
    P.set_setting(cfg, "mcp_servers", [{"name": "a", "on": True}])
    r = call(capsys, "backup", "import", "--data", json.dumps({"path": z}), cfg=cfg)
    assert r["extensions_disabled"] == 0 and P.load_settings(cfg)["mcp_servers"] == [{"name": "a", "on": True}]


def test_restore_into_a_live_wal_database_with_an_open_connection(capsys, cfg, tmp_path):
    fill(cfg)
    z, _ = export(capsys, cfg, tmp_path)
    live = sqlite3.connect(I.db_path(cfg), timeout=5)                            # il cervello tiene il file aperto, in modalita' WAL
    assert live.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
    live.execute("INSERT INTO facts(text,norm,created,used) VALUES('rimasto nel wal','rimasto nel wal',1,1)")
    live.commit()
    assert os.path.exists(I.db_path(cfg) + "-wal")
    r = call(capsys, "backup", "import", "--data", json.dumps({"path": z}), cfg=cfg)
    assert r["ok"]
    texts = [t for (t,) in live.execute("SELECT text FROM facts")]                # anche chi lo teneva aperto vede la memoria ripristinata
    assert texts == ["Ha un cane di nome Briciola"]
    live.close()
    chk = sqlite3.connect(I.db_path(cfg))
    assert chk.execute("PRAGMA integrity_check").fetchone()[0] == "ok" and chk.execute("SELECT count(*) FROM facts").fetchone()[0] == 1
    chk.close()
    # la copia di sicurezza ha preso anche quello che stava solo nel wal
    tmp = tmp_path / "chk"; tmp.mkdir()
    zipfile.ZipFile(r["safety_copy"]).extract("memoria.db", tmp)
    assert "rimasto nel wal" in [t for (t,) in sqlite3.connect(tmp / "memoria.db").execute("SELECT text FROM facts")]


def test_settings_naming_missing_folder_and_model_still_import(capsys, cfg, tmp_path, monkeypatch):
    monkeypatch.setattr(I, "_on_mac", lambda: False)
    z = str(tmp_path / "w.zip")
    write_zip(z, {"settings.json": json.dumps({"workspace": "/Volumes/Disco-che-non-c-e/Aria", "profile": "personalizzata", "llm_model": "mlx:org/non-esiste-qui"})})
    r = call(capsys, "backup", "import", "--data", json.dumps({"path": z}), cfg=cfg)
    assert r["ok"]
    s = P.load_settings(cfg)
    assert s["workspace"] == "/Volumes/Disco-che-non-c-e/Aria" and s["llm_model"] == "mlx:org/non-esiste-qui"
    assert call(capsys, "ha", "status", cfg=cfg)["ok"]                            # le pagine reggono impostazioni che puntano al nulla
