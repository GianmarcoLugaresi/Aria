"""Blocco 8: quello che si sceglie nelle Impostazioni (settings.json) arriva davvero al motore (config.load)."""
import json

from aria import chains
from aria import config as cfgmod


def _cfg(tmp_path, yaml_text: str, settings: dict) -> dict:
    p = tmp_path / "config.yaml"
    p.write_text(yaml_text, encoding="utf-8")
    (tmp_path / "settings.json").write_text(json.dumps(settings), encoding="utf-8")
    return cfgmod.load(str(p))


def test_phrases_from_settings_reach_the_engine_and_win_over_config_yaml(tmp_path):
    cfg = _cfg(tmp_path, "frasi:\n  Serata film: [\"apri Netflix\"]\n  buona lettura: [\"abbassa il volume al 20\"]\n",
               {"custom_commands": {"serata  film": ["abbassa il volume al 30", "apri Netflix"]}})
    assert chains.macro_steps(cfg, "Serata film") == ["abbassa il volume al 30", "apri Netflix"]          # quella delle Impostazioni
    assert chains.macro_steps(cfg, "buona lettura") == ["abbassa il volume al 20"]                        # quella di config.yaml resta
    assert len([k for k in cfg["frasi"] if "film" in k.lower()]) == 1


def test_bad_phrase_entries_in_settings_are_ignored(tmp_path):
    cfg = _cfg(tmp_path, "brains: []\n", {"custom_commands": {"vuota": [], "": ["apri Netflix"], "numero": 3}})
    assert not cfg.get("frasi")
    cfg = _cfg(tmp_path, "brains: []\n", {"custom_commands": "non un dizionario"})
    assert not cfg.get("frasi")


def test_home_assistant_url_from_settings_reaches_the_engine(tmp_path):
    cfg = _cfg(tmp_path, "tools:\n  homeassistant:\n    url: http://vecchio.local:8123\n    timeout: 5\n",
               {"home_assistant": {"url": " http://homeassistant.local:8123 "}})
    assert cfg["tools"]["homeassistant"] == {"url": "http://homeassistant.local:8123", "timeout": 5}
    cfg = _cfg(tmp_path, "brains: []\n", {"home_assistant": {"url": "https://casa.example.org"}})
    assert cfg["tools"]["homeassistant"]["url"] == "https://casa.example.org"


def test_without_settings_nothing_changes(tmp_path):
    p = tmp_path / "config.yaml"
    p.write_text("frasi:\n  serata film: [\"apri Netflix\"]\ntools:\n  homeassistant:\n    url: http://a.local:8123\n", encoding="utf-8")
    cfg = cfgmod.load(str(p))
    assert cfg["frasi"] == {"serata film": ["apri Netflix"]} and cfg["tools"]["homeassistant"] == {"url": "http://a.local:8123"}
    cfg = _cfg(tmp_path, "brains: []\n", {"home_assistant": {"url": ""}, "custom_commands": {}})
    assert "frasi" not in cfg and not (cfg.get("tools", {}).get("homeassistant") or {}).get("url")
