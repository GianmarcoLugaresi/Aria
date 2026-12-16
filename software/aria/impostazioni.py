"""Le pagine delle Impostazioni del blocco 8: «Cosa sa di me», «Carattere», «Come vuoi le risposte», «Comandi tuoi», «Home Assistant» e «Backup».

L'app (Swift) lancia `python -m aria.models <comando> <azione> [ID] --config CONFIG [--data JSON]` e legge UN oggetto JSON dall'uscita:
  {"ok": true, ...} oppure {"ok": false, "error": "<testo nella lingua dell'app>"}  (codice di uscita 0 / 1).
I segreti non passano mai dalla riga di comando: il token di Home Assistant arriva dall'ingresso standard e non viene mai stampato.

Cosa legge il motore (e quindi cosa scriviamo in settings.json):
  - «character» e «reply_prefs»: aria/memoria.py li rilegge a ogni risposta (via giorno._pref);
  - «custom_commands» ({frase: [passi]}) e «home_assistant» ({"url": ...}): il motore legge cfg["frasi"] e cfg["tools"]["homeassistant"]["url"];
    `apply_to_config` li porta li' (va chiamata da profiles.apply_settings, vedi la sua nota).
"""
from __future__ import annotations

import json
import math
import os
import re
import stat
import sys
import tempfile

from . import i18n
from . import profiles as P

COMMANDS = ("memory", "character", "prefs", "phrases", "ha", "backup", "ext")
KEYCHAIN_ACCOUNT = "Aria"
TOKEN_RX = re.compile(r"[A-Za-z0-9._~+/=-]{8,4096}")           # i token di Home Assistant sono JWT: niente spazi, virgolette o barre inverse (finirebbero nella riga di `security -i`)


class Fail(Exception):
    """Un errore da mostrare all'utente, gia' nella sua lingua; `extra` finisce nel JSON accanto a «error»."""

    def __init__(self, message: str, **extra):
        super().__init__(message)
        self.extra = extra


def _t(it: str, en: str) -> str:
    return i18n.pick(it, en)


# ------------------------------------------------------------------------------------------------ percorsi
def config_dir(config: str) -> str:
    return os.path.dirname(os.path.abspath(config))


def _config_yaml(config: str) -> dict:
    try:
        import yaml
        with open(config, "r", encoding="utf-8") as f:
            d = yaml.safe_load(f)
        return d if isinstance(d, dict) else {}
    except Exception:                                                        # noqa: BLE001
        return {}


def data_dir(config: str) -> str:
    """La cartella dei dati di Aria (data_dir di config.yaml, come config.load): li' stanno la memoria e i file piccoli dell'utente. Non la crea."""
    return os.path.expanduser(str(_config_yaml(config).get("data_dir") or "~/.aria"))


def db_path(config: str) -> str:
    return os.path.join(data_dir(config), "memoria.db")


# ------------------------------------------------------------------------------------------------ MEMO-05 «Cosa sa di me»
_PROFILE_LABELS = {"name": ("Nome", "Name"), "city": ("Città", "City")}


def _open_memory(config: str, create: bool = False):
    """La memoria dell'app (stesso file del cervello; il motore di SQLite aspetta fino a 5 secondi se e' occupato). None se non esiste e `create` e' falso."""
    from .memory import Memory
    path = db_path(config)
    if not os.path.exists(path):
        if not create:
            return None
        os.makedirs(os.path.dirname(path), exist_ok=True)
    return Memory(path)


def _me_label() -> str:
    return _t("Il tuo compleanno", "Your birthday")


def memory_status(config: str) -> dict:
    mem = _open_memory(config)
    if mem is None:
        return {"ok": True, "private": False, "profile": [], "facts": [], "places": [], "dates": [], "opinions": [], "said_count": 0}
    try:
        profile = [{"key": k, "label": (_PROFILE_LABELS[k][1 if i18n.is_en() else 0] if k in _PROFILE_LABELS else k.replace("_", " ").capitalize()), "value": v}
                   for k, v in sorted(mem.profile().items(), key=lambda kv: (list(_PROFILE_LABELS).index(kv[0]) if kv[0] in _PROFILE_LABELS else 99, kv[0]))]
        dates = mem.dates_full()
        for d in dates:
            if d["who"] == "_me":                                             # il compleanno dell'utente: nome mostrabile (e «date-delete» lo riconosce)
                d["who"] = _me_label()
        return {"ok": True, "private": bool(mem.private), "profile": profile, "facts": mem.facts_list(), "places": mem.places_keyed(),
                "dates": dates, "opinions": mem.opinions_keyed(), "said_count": mem.said_count()}
    finally:
        mem.db.close()


def _fact_id(ident: str | None) -> int:
    try:
        return int(str(ident).strip())
    except (TypeError, ValueError):
        raise Fail(_t("Manca l'identificativo del fatto.", "The fact id is missing.")) from None


def _not_found() -> Fail:
    return Fail(_t("Non lo trovo: forse l'hai già tolto.", "I can't find it: maybe it's already gone."))


def memory_cmd(config: str, action: str, ident: str | None, data: dict) -> dict:
    if action == "status":
        return memory_status(config)
    mem = _open_memory(config, create=False)
    if mem is None:                                                           # niente memoria ancora: non c'e' niente da cambiare (e non la creiamo)
        if action in ("fact-edit", "fact-delete", "profile-set", "profile-delete", "place-delete", "date-delete", "opinion-delete"):
            raise _not_found()
        if action in ("said-clear",):
            return {"ok": True, "removed": 0}
        if action == "forget-all":
            if data.get("confirm") is not True:
                raise Fail(_t("Serve la conferma per dimenticare tutto.", "I need the confirmation to forget everything."))
            return {"ok": True}
        raise Fail(_t(f"Azione sconosciuta: {action}", f"Unknown action: {action}"))
    try:
        if action == "fact-edit":
            res = mem.update_fact(_fact_id(ident), str(data.get("text") or ""))
            if res == "short":
                raise Fail(_t("Scrivi almeno qualche parola.", "Write at least a few words."))
            if res == "dup":
                raise Fail(_t("C'è già un fatto uguale a questo.", "There's already an identical fact."))
            if res == "private":
                raise Fail(_t("In modalità privata non cambio la memoria: spegnila prima.", "In private mode I don't change my memory: turn it off first."))
            if res == "missing":
                raise _not_found()
            return {"ok": True}
        if action == "fact-delete":
            if not mem.delete_fact(_fact_id(ident)):
                raise _not_found()
            return {"ok": True}
        if action == "profile-set":
            key = str(ident or "")
            if key.startswith("_") or key not in mem.profile():
                raise Fail(_t("Questa voce non si può cambiare da qui.", "This entry can't be changed from here."))
            value = re.sub(r"\s+", " ", str(data.get("value") or "")).strip()
            if not value:
                raise Fail(_t("Il valore non può essere vuoto (per toglierlo usa «Dimentica»).", "The value can't be empty (use \"Forget\" to remove it)."))
            if mem.private:
                raise Fail(_t("In modalità privata non cambio la memoria: spegnila prima.", "In private mode I don't change my memory: turn it off first."))
            mem.set_profile(key, value)
            return {"ok": True}
        if action == "profile-delete":
            key = str(ident or "")
            if key.startswith("_") or not mem.del_profile(key):
                raise _not_found()
            return {"ok": True}
        if action == "place-delete":
            if not mem.delete_place(str(ident or "")):
                raise _not_found()
            return {"ok": True}
        if action == "date-delete":
            who = "_me" if str(ident or "") in ("_me", _me_label(), "Il tuo compleanno", "Your birthday") else str(ident or "")
            if not mem.delete_date(who):
                raise _not_found()
            return {"ok": True}
        if action == "opinion-delete":
            if not mem.delete_opinion(str(ident or "")):
                raise _not_found()
            return {"ok": True}
        if action == "said-clear":
            return {"ok": True, "removed": mem.clear_said()}
        if action == "forget-all":
            if data.get("confirm") is not True:
                raise Fail(_t("Serve la conferma per dimenticare tutto.", "I need the confirmation to forget everything."))
            mem.forget_all()
            return {"ok": True}
        raise Fail(_t(f"Azione sconosciuta: {action}", f"Unknown action: {action}"))
    finally:
        if mem is not None:
            mem.db.close()


# ------------------------------------------------------------------------------------------------ CONV-17 «Carattere»
CHARACTER_LABELS = {"ironica": (("Più calma", "Più ironica"), ("Calmer", "More ironic")),
                    "diretta": (("Più morbida", "Più diretta"), ("Softer", "More direct")),
                    "curiosa": (("Meno curiosa", "Più curiosa"), ("Less curious", "More curious"))}


def character_status(config: str) -> dict:
    from . import arbiter
    ch = arbiter.character(P.load_settings(config).get("character"))
    return {"ok": True, "character": {k: float(ch[k]) for k in arbiter.CHARACTER_KEYS},
            "labels": {k: list(CHARACTER_LABELS[k][1 if i18n.is_en() else 0]) for k in arbiter.CHARACTER_KEYS}}


def character_set(config: str, data: dict) -> dict:
    from . import arbiter
    cur = arbiter.character(P.load_settings(config).get("character"))
    for k in arbiter.CHARACTER_KEYS:                                          # le voci non dette restano come sono
        if k not in data:
            continue
        v = data[k]
        try:
            if isinstance(v, bool):
                raise ValueError
            f = float(v)
            if not math.isfinite(f):
                raise ValueError
        except (TypeError, ValueError):
            raise Fail(_t(f"Il valore di «{k}» deve essere un numero tra -1 e 1.", f"The value for \"{k}\" must be a number between -1 and 1.")) from None
        cur[k] = max(-1.0, min(1.0, f))
    if all(cur[k] == 0.0 for k in arbiter.CHARACTER_KEYS):                    # tutto a zero = «come sempre»: la chiave sparisce
        P.set_setting(config, "character", None)
    else:
        P.set_setting(config, "character", {k: cur[k] for k in arbiter.CHARACTER_KEYS})
    return character_status(config)


# ------------------------------------------------------------------------------------------------ MEMO-07 «Come vuoi le risposte»
PREF_LABELS = {"corte": ("Risposte brevi", "Short answers"), "lunghe": ("Risposte più complete", "Fuller answers"),
               "niente_nome": ("Non chiamarmi per nome", "Don't call me by name"), "niente_domande": ("Niente domande", "No questions"),
               "lei": ("Dammi del Lei", "Use a formal tone"), "niente_battute": ("Niente battute", "No jokes")}


def prefs_status(config: str) -> dict:
    from .memoria import PREF_KEYS
    raw = P.load_settings(config).get("reply_prefs")
    on = {k for k in raw if k in PREF_KEYS} if isinstance(raw, list) else set()
    return {"ok": True, "prefs": [{"id": k, "label": PREF_LABELS[k][1 if i18n.is_en() else 0], "on": k in on} for k in PREF_KEYS]}


def prefs_set(config: str, pid: str | None, state: str | None) -> dict:
    from .memoria import PREF_KEYS
    if pid not in PREF_KEYS:
        raise Fail(_t(f"Preferenza sconosciuta: {pid}", f"Unknown preference: {pid}"))
    s = (state or "").strip().lower()
    if s not in ("on", "off"):
        raise Fail(_t("Dimmi se accenderla o spegnerla: on oppure off.", "Say whether to turn it on or off: on or off."))
    raw = P.load_settings(config).get("reply_prefs")
    on = {k for k in raw if k in PREF_KEYS} if isinstance(raw, list) else set()
    if s == "on":
        on.add(pid)
        if pid == "corte":                                                    # brevi e complete si escludono, come a voce (memoria._preferenze)
            on.discard("lunghe")
        if pid == "lunghe":
            on.discard("corte")
    else:
        on.discard(pid)
    P.set_setting(config, "reply_prefs", [k for k in PREF_KEYS if k in on])
    return prefs_status(config)


# ------------------------------------------------------------------------------------------------ BASE-02 «Comandi tuoi»
def _stored_phrases(config: str) -> dict:
    v = P.load_settings(config).get("custom_commands")
    return {str(k): list(s) for k, s in v.items() if isinstance(s, list)} if isinstance(v, dict) else {}


def _key(phrase: str) -> str:
    from . import chains
    return chains._bare(chains._t(phrase))


def _check_step(step: str) -> str | None:
    """Il motivo per cui un passo non partirebbe (le stesse regole di conversation._run_chain), o None se va bene."""
    from . import chains, intent
    from .macplus import SIDE_EFFECT_TOOLS, UNTRUSTED_TOOLS
    call = intent.detect(step, [], screen_on=False)
    if call is None or call.name == "NON_SO":
        return _t(f"«{step}» non l'ho capito: scrivila come la diresti a voce (per esempio «metti la musica»).",
                  f"I didn't understand \"{step}\": write it the way you'd say it out loud (for example \"play some music\").")
    if call.name not in chains.CHAIN_SAFE or call.name in SIDE_EFFECT_TOOLS or call.name in UNTRUSTED_TOOLS:
        return _t(f"«{step}» non parte da solo: telefonare, scrivere, premere, stampare, la casa e i file li devi chiedere tu, uno alla volta.",
                  f"\"{step}\" doesn't run by itself: calls, messages, key presses, printing, the home and files are things you ask for yourself, one at a time.")
    return None


def _problems(phrase: str, steps: list) -> list[str]:
    from . import chains
    out = []
    if not chains.macro_key_ok(phrase):
        out.append(_t("La frase non vale più: servono almeno due parole e non può essere un «sì», un «no» o uno «stop».",
                      "The phrase doesn't work any more: it needs at least two words and can't be a \"yes\", a \"no\" or a \"stop\"."))
    if not steps:
        out.append(_t("Non ha passi.", "It has no steps."))
    elif len(steps) > chains.MAX_STEPS:
        out.append(_t(f"Ha troppi passi: ne partono solo {chains.MAX_STEPS}.", f"It has too many steps: only {chains.MAX_STEPS} will run."))
    for s in steps:
        if not isinstance(s, str):
            out.append(_t("Un passo non è un testo.", "A step isn't text."))
            continue
        why = _check_step(s)
        if why:
            out.append(why)
    return out


def phrases_status(config: str) -> dict:
    mine = _stored_phrases(config)
    out = [{"phrase": k, "steps": s, "problems": _problems(k, s), "source": "settings"} for k, s in mine.items()]
    theirs = _config_yaml(config).get("frasi")                                # quelle scritte a mano in config.yaml: solo da leggere (le Impostazioni non lo riscrivono)
    if isinstance(theirs, dict):
        taken = {_key(k) for k in mine}
        for k, st in theirs.items():
            if isinstance(k, str) and isinstance(st, list) and _key(k) not in taken:
                out.append({"phrase": k, "steps": [str(x) for x in st], "problems": _problems(k, st), "source": "config"})
    return {"ok": True, "phrases": out}


def phrases_set(config: str, data: dict) -> dict:
    from . import chains
    phrase = re.sub(r"\s+", " ", str(data.get("phrase") or "")).strip()
    steps_in = data.get("steps")
    if not phrase:
        raise Fail(_t("Scrivi la frase.", "Write the phrase."), step=None)
    if len(phrase) > 80:
        raise Fail(_t("La frase è troppo lunga (al massimo 80 caratteri).", "The phrase is too long (80 characters at most)."), step=None)
    if not chains.macro_key_ok(phrase):
        raise Fail(_t("La frase deve avere almeno due parole e non può essere un «sì», un «no», uno «stop» o un «lascia stare»: servono ad altro.",
                      "The phrase needs at least two words and can't be a \"yes\", a \"no\", a \"stop\" or a \"never mind\": those are used for other things."), step=None)
    if _key(phrase) in _ext_phrase_keys(config):
        raise Fail(_t("Questa frase è già collegata a un'estensione.", "This phrase is already linked to an extension."), step=None)
    if not isinstance(steps_in, list):
        raise Fail(_t("Servono i passi: una frase per ogni passo.", "The steps are needed: one sentence per step."), step=None)
    steps = []
    for i, s in enumerate(steps_in):
        s = re.sub(r"\s+", " ", s).strip() if isinstance(s, str) else ""
        if not s:
            raise Fail(_t("Questo passo è vuoto.", "This step is empty."), step=i)
        steps.append(s)
    if not steps:
        raise Fail(_t("Serve almeno un passo.", "At least one step is needed."), step=None)
    if len(steps) > chains.MAX_STEPS:
        raise Fail(_t(f"Troppi passi: al massimo {chains.MAX_STEPS}.", f"Too many steps: {chains.MAX_STEPS} at most."), step=None)
    for i, s in enumerate(steps):
        why = _check_step(s)
        if why:
            raise Fail(why, step=i)
    old = data.get("old")
    old_key = _key(str(old)) if isinstance(old, str) and old.strip() else None
    new_key = _key(phrase)
    cur, out, placed = _stored_phrases(config), {}, False
    if old_key and new_key != old_key and any(_key(k) == new_key for k in cur):
        raise Fail(_t("C'è già un comando con questa frase.", "There's already a command with this phrase."), step=None)
    for k, s in cur.items():
        if _key(k) in (old_key, new_key):                                     # lo stesso comando (rinominato o aggiornato): resta al suo posto
            if not placed:
                out[phrase] = steps
                placed = True
            continue
        out[k] = s
    if not placed:
        out[phrase] = steps
    P.set_setting(config, "custom_commands", out)
    return phrases_status(config)


def phrases_remove(config: str, data: dict) -> dict:
    phrase = str(data.get("phrase") or "")
    k = _key(phrase)
    cur = _stored_phrases(config)
    out = {p: s for p, s in cur.items() if _key(p) != k}
    if len(out) == len(cur):
        theirs = _config_yaml(config).get("frasi")
        if isinstance(theirs, dict) and any(isinstance(x, str) and _key(x) == k for x in theirs):
            raise Fail(_t("Questo comando è scritto in config.yaml: si toglie da lì.", "This command is written in config.yaml: remove it there."))
        raise _not_found()
    P.set_setting(config, "custom_commands", out or None)
    return phrases_status(config)


def apply_to_config(cfg: dict, settings: dict | None) -> dict:
    """Porta nella configurazione cio' che il motore legge: le frasi tue (cfg["frasi"]) e l'indirizzo di Home Assistant (cfg["tools"]["homeassistant"]["url"]).
    Quello di settings.json vale piu' di config.yaml. Da chiamare in profiles.apply_settings."""
    s = settings or {}
    mine = s.get("custom_commands")
    if isinstance(mine, dict) and mine:
        base = cfg.get("frasi") if isinstance(cfg.get("frasi"), dict) else {}
        cfg["frasi"] = {**base, **{k: v for k, v in mine.items() if isinstance(k, str)}}
    ha = s.get("home_assistant")
    if isinstance(ha, dict) and str(ha.get("url") or "").strip():
        tools = cfg.setdefault("tools", {})
        tools["homeassistant"] = {**(tools.get("homeassistant") or {}), "url": str(ha["url"]).strip()}
    return cfg


# ------------------------------------------------------------------------------------------------ MAC-05 «Home Assistant»
def _on_mac() -> bool:
    return sys.platform == "darwin"


def _security(argv: list[str], stdin: str | None = None) -> tuple[int, str, str]:
    """L'UNICO punto da cui parte il comando `security` del Portachiavi (le prove lo sostituiscono: nessuna prova tocca il Portachiavi vero)."""
    from . import macos
    return macos._subprocess_run(argv, 10.0, stdin)


def _kc_run(argv: list[str], stdin: str | None = None) -> tuple[int, str]:
    from .macos import MacError
    try:
        code, out, _err = _security(argv, stdin)
        return code, out or ""
    except MacError:
        return 1, ""


def keychain_has() -> bool:
    from . import homeassistant as HA
    return _kc_run(["security", "find-generic-password", "-s", HA.KEYCHAIN_SERVICE])[0] == 0


def keychain_get() -> str | None:
    from . import homeassistant as HA
    code, out = _kc_run(["security", "find-generic-password", "-s", HA.KEYCHAIN_SERVICE, "-w"])
    return out.strip() or None if code == 0 else None


def keychain_delete() -> None:
    from . import homeassistant as HA
    for _ in range(5):                                                         # (se ce ne sono piu' d'una con lo stesso servizio)
        if _kc_run(["security", "delete-generic-password", "-s", HA.KEYCHAIN_SERVICE])[0] != 0:
            break


def keychain_set(token: str) -> bool:
    """Salva il token nel Portachiavi senza metterlo in nessuna riga di comando: `security -i` legge i comandi dall'ingresso standard.
    Prima toglie le voci vecchie (il motore cerca per servizio e prenderebbe quella sbagliata). True se poi c'e' davvero."""
    from . import homeassistant as HA
    if not TOKEN_RX.fullmatch(token):
        return False
    keychain_delete()
    _kc_run(["security", "-i"], f'add-generic-password -s "{HA.KEYCHAIN_SERVICE}" -a "{KEYCHAIN_ACCOUNT}" -w "{token}"\n')
    return keychain_get() == token


def token_file() -> str:
    from . import homeassistant as HA
    return os.path.expanduser(HA.TOKEN_FILE)


def _write_token_file(token: str) -> None:
    """~/.aria/homeassistant_token, leggibile solo da chi lo scrive (600): creato con quei permessi fin dall'inizio, anche se il file c'era gia' con altri."""
    p = token_file()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(token + "\n")
    try:
        os.chmod(tmp, stat.S_IRUSR | stat.S_IWUSR)
    except OSError:
        pass
    os.replace(tmp, p)


def _file_has_token() -> bool:
    p = token_file()
    try:
        with open(p, encoding="utf-8") as f:
            return bool(f.read().strip())
    except OSError:
        return False


def token_kind() -> str:
    if _on_mac() and keychain_has():
        return "keychain"
    return "file" if _file_has_token() else "none"


def _the_token() -> str | None:
    """Il token come lo legge il motore (macplus._ha): Portachiavi sul Mac, poi il file."""
    from . import homeassistant as HA
    tok = keychain_get() if _on_mac() else None
    return tok or HA.token_from_file()


def _ha_url(config: str) -> str:
    ha = P.load_settings(config).get("home_assistant")
    url = str(ha.get("url") or "").strip() if isinstance(ha, dict) else ""
    if url:
        return url
    t = _config_yaml(config).get("tools")
    h = t.get("homeassistant") if isinstance(t, dict) else None
    return str(h.get("url") or "").strip() if isinstance(h, dict) else ""


def ha_status(config: str) -> dict:
    return {"ok": True, "url": _ha_url(config), "token": token_kind(), "power": bool(P.get_powers(config).get("home", True)), "supported": True}


def ha_set_url(config: str, data: dict) -> dict:
    from . import homeassistant as HA
    raw = str(data.get("url") or "").strip()
    ha = P.load_settings(config).get("home_assistant")
    ha = dict(ha) if isinstance(ha, dict) else {}
    if not raw:
        ha.pop("url", None)
        P.set_setting(config, "home_assistant", ha or None)
        return {"ok": True, "url": ""}
    try:
        clean = HA.check_url(raw)
    except HA.HAError as e:
        raise Fail(str(e)) from None
    ha["url"] = clean
    P.set_setting(config, "home_assistant", ha)
    return {"ok": True, "url": clean}


def ha_set_token(token: str) -> dict:
    token = (token or "").strip()
    if not TOKEN_RX.fullmatch(token):
        raise Fail(_t("Il token non sembra valido: è una sola riga lunga, senza spazi (lo crei nel tuo profilo di Home Assistant).",
                      "The token doesn't look valid: it's one long line without spaces (you create it in your Home Assistant profile)."))
    if _on_mac() and keychain_set(token):
        try:                                                                   # (un file vecchio non deve restare con un token vecchio)
            os.remove(token_file())
        except OSError:
            pass
        return {"ok": True, "token": "keychain"}
    _write_token_file(token)
    return {"ok": True, "token": "file"}


def ha_clear_token() -> dict:
    if _on_mac():
        keychain_delete()
    try:
        os.remove(token_file())
    except OSError:
        pass
    return {"ok": True, "token": "none"}


def ha_fetch(url: str, headers: dict, timeout: float) -> int:
    """GET a Home Assistant: il codice HTTP. Niente reindirizzamenti (il token non deve seguirli altrove). Nelle prove (ARIA_NO_REAL_NET) la rete vera e' bloccata."""
    if os.environ.get("ARIA_NO_REAL_NET"):
        from . import sapere
        sapere.BLOCKED.append("http")
        raise sapere.NetBlocked("rete vera nelle prove")
    import httpx
    return httpx.get(url, headers=headers, timeout=timeout, follow_redirects=False).status_code


def ha_test(config: str) -> dict:
    from . import homeassistant as HA
    url = _ha_url(config)
    if not url:
        raise Fail(_t("Manca l'indirizzo di Home Assistant.", "The Home Assistant address is missing."))
    try:
        base = HA.check_url(url)
        token = _the_token()
    except HA.HAError as e:
        raise Fail(str(e)) from None
    if not token:
        raise Fail(_t("Manca il token di Home Assistant: salvalo qui sopra.", "The Home Assistant token is missing: save it above."))
    try:
        code = ha_fetch(base + "/api/", {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}, 5.0)
    except Exception:                                                          # noqa: BLE001  (il testo dell'errore non si mostra: potrebbe contenere l'indirizzo o altro)
        raise Fail(_t(f"Non riesco a collegarmi a {base}: è acceso e sei sulla stessa rete?",
                      f"I can't reach {base}: is it on and are you on the same network?")) from None
    if code == 200:
        return {"ok": True, "message": _t("Collegata: Home Assistant risponde.", "Connected: Home Assistant is answering.")}
    if code in (401, 403):
        raise Fail(_t("Home Assistant non accetta il token: creane uno nuovo nel tuo profilo e salvalo di nuovo.",
                      "Home Assistant doesn't accept the token: create a new one in your profile and save it again."))
    raise Fail(_t(f"Home Assistant ha risposto con un errore ({code}).", f"Home Assistant answered with an error ({code})."))


def ha_cmd(config: str, action: str, data: dict, stdin) -> dict:
    if action == "status":
        return ha_status(config)
    if action == "set-url":
        return ha_set_url(config, data)
    if action == "set-token":
        return ha_set_token(stdin.readline() if stdin is not None else "")
    if action == "clear-token":
        return ha_clear_token()
    if action == "test":
        return ha_test(config)
    raise Fail(_t(f"Azione sconosciuta: {action}", f"Unknown action: {action}"))


# ------------------------------------------------------------------------------------------------ BASE-07 «Backup»
def backup_cmd(config: str, action: str, data: dict) -> dict:
    from . import backup
    path = str(data.get("path") or "").strip()
    if not path:
        raise Fail(_t("Manca il percorso del file di backup.", "The backup file path is missing."))
    path = os.path.expanduser(path)
    if action == "export":
        return backup.export_backup(config, path)
    if action == "inspect":
        return backup.inspect_backup(path)
    if action == "import":
        return backup.import_backup(config, path)
    raise Fail(_t(f"Azione sconosciuta: {action}", f"Unknown action: {action}"))


# ------------------------------------------------------------------------------------------------ BASE-03 «Estensioni (MCP)»
EXT_NAME_MAX = 40
ENV_KEY_RX = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")
MAX_FIXED = 2048
MAX_EXT_PHRASES = 50


def _ext_list(config: str) -> list:
    v = P.load_settings(config).get("mcp_servers")
    return v if isinstance(v, list) else []


def _ext_save(config: str, lst: list) -> None:
    P.set_setting(config, "mcp_servers", lst or None)


def _ext_phrase_keys(config: str, skip: tuple[str, str] | None = None) -> set[str]:
    """Le frasi gia' collegate a un'estensione (confrontate come fa il motore); `skip` = (nome, frase) da non contare (quella che si sta cambiando)."""
    out = set()
    for e in _ext_list(config):
        if not isinstance(e, dict) or not isinstance(e.get("phrases"), list):
            continue
        for b in e["phrases"]:
            if isinstance(b, dict) and isinstance(b.get("phrase"), str) and not (skip and e.get("name") == skip[0] and _key(b["phrase"]) == _key(skip[1])):
                out.add(_key(b["phrase"]))
    return out


def _custom_phrase_keys(config: str) -> set[str]:
    theirs = _config_yaml(config).get("frasi")
    return {_key(k) for k in _stored_phrases(config)} | ({_key(k) for k in theirs if isinstance(k, str)} if isinstance(theirs, dict) else set())


def _ext_status(config: str) -> dict:
    from . import estensioni
    out = []
    for e in _ext_list(config):
        if not isinstance(e, dict) or not isinstance(e.get("name"), str):
            continue
        args = e.get("args") if isinstance(e.get("args"), list) else []
        env = e.get("env") if isinstance(e.get("env"), dict) else {}
        phrases = [{"phrase": b["phrase"], "tool": str(b.get("tool") or ""), "arg": b.get("arg") if isinstance(b.get("arg"), str) else None,
                    "fixed": b.get("fixed") if isinstance(b.get("fixed"), dict) else {}, "ask": b.get("ask") is not False}
                   for b in (e.get("phrases") if isinstance(e.get("phrases"), list) else []) if isinstance(b, dict) and isinstance(b.get("phrase"), str)]
        out.append({"name": e["name"], "command": str(e.get("command") or ""), "args": [str(a) for a in args], "env_keys": sorted(str(k) for k in env),
                    "on": e.get("on") is True, "found": estensioni.command_argv(e) is not None, "phrases": phrases})
    private = False
    if os.path.exists(db_path(config)):
        mem = _open_memory(config)
        try:
            private = bool(mem.private)
        finally:
            mem.db.close()
    return {"ok": True, "power": bool(P.get_powers(config).get("extensions", False)), "private": private, "extensions": out}


def _ext_find(config: str, name: str | None) -> tuple[list, dict]:
    lst = _ext_list(config)
    for e in lst:
        if isinstance(e, dict) and e.get("name") == (name or "").strip() and name and name.strip():
            return lst, e
    raise Fail(_t("Non trovo quell'estensione.", "I can't find that extension."))


def _ext_program(data: dict, old: dict | None) -> dict:
    """command, args e env controllati (quelli non detti restano quelli di prima); Fail se qualcosa non va o il programma non c'e'."""
    from . import estensioni
    cmd = data["command"] if "command" in data else (old or {}).get("command")
    if not isinstance(cmd, str) or not cmd.strip():
        raise Fail(_t("Scrivi il programma da avviare.", "Write the program to start."))
    args = data["args"] if "args" in data else (old or {}).get("args", [])
    if not isinstance(args, list) or not all(isinstance(a, str) for a in args):
        raise Fail(_t("Gli argomenti devono essere un elenco di testi.", "The arguments must be a list of strings."))
    env = data["env"] if "env" in data else (old or {}).get("env", {})
    if not isinstance(env, dict):
        raise Fail(_t("Le variabili devono essere nomi e valori di testo.", "The variables must be names with text values."))
    for k, v in env.items():
        if not isinstance(k, str) or not ENV_KEY_RX.match(k) or not isinstance(v, str):
            raise Fail(_t("Il nome di una variabile non va (lettere, numeri e _, senza cominciare con un numero) o il valore non è un testo.",
                          "A variable name isn't valid (letters, digits and _, not starting with a digit) or the value isn't text."))
    prog = {"command": cmd.strip(), "args": list(args), "env": dict(env)}
    if estensioni.command_argv(prog) is None:
        raise Fail(_t("Non trovo quel programma, o non si può eseguire.", "I can't find that program, or it can't be run."))
    return prog


def ext_add(config: str, data: dict) -> dict:
    name = re.sub(r"\s+", " ", data["name"]).strip() if isinstance(data.get("name"), str) else ""
    if not name or len(name) > EXT_NAME_MAX or not name.isprintable():
        raise Fail(_t(f"Dai un nome all'estensione (al massimo {EXT_NAME_MAX} caratteri).", f"Give the extension a name ({EXT_NAME_MAX} characters at most)."))
    lst = _ext_list(config)
    if any(isinstance(e, dict) and str(e.get("name", "")).strip().lower() == name.lower() for e in lst):
        raise Fail(_t("C'è già un'estensione con questo nome.", "There's already an extension with this name."))
    prog = _ext_program(data, None)
    _ext_save(config, [*lst, {"name": name, **prog, "on": False, "phrases": []}])
    return _ext_status(config)


def ext_set(config: str, name: str | None, data: dict) -> dict:
    lst, e = _ext_find(config, name)
    e.update(_ext_program(data, e))
    e["on"] = False                                                            # un programma nuovo si accende sapendolo
    _ext_save(config, lst)
    return _ext_status(config)


def ext_remove(config: str, name: str | None) -> dict:
    lst, e = _ext_find(config, name)
    _ext_save(config, [x for x in lst if x is not e])
    return _ext_status(config)


def ext_power(config: str, name: str | None, state: str | None) -> dict:
    from . import estensioni
    lst, e = _ext_find(config, name)
    s = (state or "").strip().lower()
    if s not in ("on", "off"):
        raise Fail(_t("Dimmi se accenderla o spegnerla: on oppure off.", "Say whether to turn it on or off: on or off."))
    if s == "on" and estensioni.command_argv(e) is None:
        raise Fail(_t("Non trovo il programma di questa estensione: controllalo prima di accenderla.", "I can't find this extension's program: check it before turning it on."))
    e["on"] = s == "on"
    _ext_save(config, lst)
    return _ext_status(config)


def ext_tools(config: str, name: str | None) -> dict:
    """Avvia l'estensione, ne elenca gli strumenti e la chiude (anche da spenta). Mai il testo di un errore del programma: solo frasi fisse."""
    import asyncio
    from . import estensioni
    _lst, e = _ext_find(config, name)
    try:
        tools = asyncio.run(asyncio.wait_for(estensioni.probe(e), 40.0))
    except estensioni.ExtError as err:
        raise Fail(str(err)) from None
    except asyncio.TimeoutError:
        raise Fail(estensioni._msg("timeout", e["name"])) from None
    except Exception:                                                          # noqa: BLE001
        raise Fail(estensioni._msg("error", e["name"])) from None
    return {"ok": True, "tools": tools}


def ext_phrase_set(config: str, name: str | None, data: dict) -> dict:
    from . import chains
    lst, e = _ext_find(config, name)
    phrase = re.sub(r"\s+", " ", data["phrase"]).strip() if isinstance(data.get("phrase"), str) else ""
    if not phrase or len(phrase) > 80 or not chains.macro_key_ok(phrase):
        raise Fail(_t("La frase deve avere almeno due parole (al massimo 80 caratteri) e non può essere un «sì», un «no», uno «stop» o un «lascia stare».",
                      "The phrase needs at least two words (80 characters at most) and can't be a \"yes\", a \"no\", a \"stop\" or a \"never mind\"."))
    tool = data.get("tool")
    if not isinstance(tool, str) or not tool.strip() or len(tool) > 120:
        raise Fail(_t("Scegli lo strumento dell'estensione.", "Pick the extension's tool."))
    arg = data.get("arg")
    if arg is not None and not (isinstance(arg, str) and arg.strip()):
        raise Fail(_t("Il nome dell'argomento deve essere un testo (o vuoto).", "The argument name must be text (or empty)."))
    fixed = data.get("fixed", {})
    if fixed is None:
        fixed = {}
    if not isinstance(fixed, dict):
        raise Fail(_t("I valori fissi devono essere un oggetto.", "The fixed values must be an object."))
    try:
        too_big = len(json.dumps(fixed, ensure_ascii=False)) > MAX_FIXED
    except (TypeError, ValueError):
        raise Fail(_t("I valori fissi non sono validi.", "The fixed values aren't valid.")) from None
    if too_big:
        raise Fail(_t("I valori fissi sono troppo grandi (al massimo 2 KB).", "The fixed values are too big (2 KB at most)."))
    ask = data.get("ask", True)
    if not isinstance(ask, bool):
        raise Fail(_t("«Chiedi conferma» deve essere sì o no.", "\"Ask first\" must be yes or no."))
    old = data.get("old") if isinstance(data.get("old"), str) and data["old"].strip() else None
    skip = (e["name"], old) if old else None
    key = _key(phrase)
    if key in _ext_phrase_keys(config, skip):
        raise Fail(_t("Questa frase è già collegata a un'estensione.", "This phrase is already linked to an extension."))
    if key in _custom_phrase_keys(config):
        raise Fail(_t("Questa frase è già uno dei tuoi «Comandi tuoi».", "This phrase is already one of your own commands."))
    ph = e.get("phrases") if isinstance(e.get("phrases"), list) else []
    new = {"phrase": phrase, "tool": tool.strip(), "arg": arg.strip() if arg else None, "fixed": fixed, "ask": ask}
    out, placed = [], False
    for b in ph:
        if isinstance(b, dict) and isinstance(b.get("phrase"), str) and _key(b["phrase"]) in {k for k in (_key(old) if old else None, key) if k}:
            if not placed:
                out.append(new)
                placed = True
            continue
        out.append(b)
    if not placed:
        if len(out) >= MAX_EXT_PHRASES:
            raise Fail(_t("Troppe frasi per questa estensione.", "Too many phrases for this extension."))
        out.append(new)
    e["phrases"] = out
    _ext_save(config, lst)
    return _ext_status(config)


def ext_phrase_remove(config: str, name: str | None, data: dict) -> dict:
    lst, e = _ext_find(config, name)
    k = _key(str(data.get("phrase") or ""))
    ph = e.get("phrases") if isinstance(e.get("phrases"), list) else []
    out = [b for b in ph if not (isinstance(b, dict) and isinstance(b.get("phrase"), str) and _key(b["phrase"]) == k)]
    if len(out) == len(ph):
        raise _not_found()
    e["phrases"] = out
    _ext_save(config, lst)
    return _ext_status(config)


def ext_cmd(config: str, action: str, ident: str | None, extra: str | None, data: dict) -> dict:
    if action == "status":
        return _ext_status(config)
    if action == "add":
        return ext_add(config, data)
    if action == "set":
        return ext_set(config, ident, data)
    if action == "remove":
        return ext_remove(config, ident)
    if action == "power":
        return ext_power(config, ident, extra)
    if action == "tools":
        return ext_tools(config, ident)
    if action == "phrase-set":
        return ext_phrase_set(config, ident, data)
    if action == "phrase-remove":
        return ext_phrase_remove(config, ident, data)
    raise Fail(_t(f"Azione sconosciuta: {action}", f"Unknown action: {action}"))


# ------------------------------------------------------------------------------------------------ ingresso per `python -m aria.models`
def run(cmd: str, action: str | None, ident: str | None, extra: str | None, data_json: str | None, config: str, stdin=None) -> dict:
    """Esegue un comando di queste pagine e restituisce SEMPRE un dizionario con «ok» (mai un'eccezione: l'app legge solo il JSON)."""
    try:
        data: dict = {}
        if data_json:
            try:
                data = json.loads(data_json)
            except ValueError:
                raise Fail(_t("I dati (--data) non sono un JSON valido.", "The data (--data) isn't valid JSON.")) from None
            if not isinstance(data, dict):
                raise Fail(_t("I dati (--data) devono essere un oggetto JSON.", "The data (--data) must be a JSON object."))
        action = action or "status"
        if cmd == "memory":
            return memory_cmd(config, action, ident, data)
        if cmd == "character":
            if action == "status":
                return character_status(config)
            if action == "set":
                return character_set(config, data)
        elif cmd == "prefs":
            if action == "status":
                return prefs_status(config)
            if action == "set":
                return prefs_set(config, ident, extra)
        elif cmd == "phrases":
            if action == "status":
                return phrases_status(config)
            if action == "set":
                return phrases_set(config, data)
            if action == "remove":
                return phrases_remove(config, data)
        elif cmd == "ha":
            return ha_cmd(config, action, data, stdin if stdin is not None else sys.stdin)
        elif cmd == "backup":
            return backup_cmd(config, action, data)
        elif cmd == "ext":
            return ext_cmd(config, action, ident, extra, data)
        raise Fail(_t(f"Azione sconosciuta: {action}", f"Unknown action: {action}"))
    except Fail as e:
        return {"ok": False, "error": str(e), **e.extra}
    except Exception as e:                                                      # noqa: BLE001
        return {"ok": False, "error": _t(f"Qualcosa è andato storto ({type(e).__name__}).", f"Something went wrong ({type(e).__name__}).")}


def atomic_write(path: str, data: bytes) -> None:
    """Scrive un file sostituendolo in un colpo solo (un file a meta' non resta mai)."""
    d = os.path.dirname(os.path.abspath(path))
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".aria-", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
