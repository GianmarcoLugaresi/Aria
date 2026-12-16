"""BASE-07 — il backup di Aria: un solo file .zip con quello che e' tuo (memoria, scelte, frasi, voce), da rimettere su questo Mac o su un altro.

Dentro ci sono SOLO (tutti con il nome in cima, mai cartelle):
  manifest.json                  versione del formato, data, versione di Aria, elenco dei file
  memoria.db                     la memoria (copia coerente fatta con l'API di backup di SQLite, anche se Aria sta scrivendo)
  settings.json                  le scelte delle Impostazioni (le estensioni «mcp_servers» senza «env» e «headers»; al ripristino tornano tutte spente)
  config.yaml, persona.md, persona.en.md   quelli accanto alla configurazione
  <altro>.json|txt|md|yaml       i file piccoli della cartella dei dati (timers.json, voce.txt, voce_naturale.txt…)
MAI: modelli, ambiente Python, programmi, registri, le registrazioni in utterances/, il token di Home Assistant e qualunque segreto.

Il ripristino controlla tutto PRIMA di toccare qualcosa (nomi dei file, manifest, dimensioni, database integro), salva una copia di sicurezza di quello che c'e'
adesso accanto alla configurazione e poi rimette i file; il database passa dall'API di backup di SQLite (mai sostituito sotto i piedi di chi lo tiene aperto).
"""
from __future__ import annotations

import datetime as dt
import io
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import zipfile

from . import i18n
from . import profiles as P
from .impostazioni import Fail, atomic_write, config_dir, data_dir, db_path

FORMAT = 1
MANIFEST = "manifest.json"
DB_NAME = "memoria.db"
SETTINGS_NAME = "settings.json"
CONFIG_NAME = "config.yaml"
CONFIG_SIDE = ("persona.md", "persona.en.md")                       # i file accanto a config.yaml che l'utente scrive
FIXED = {MANIFEST, DB_NAME, SETTINGS_NAME, CONFIG_NAME, *CONFIG_SIDE}
DATA_RX = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,80}\.(?:json|txt|md|ya?ml)$")
SECRET_RX = re.compile(r"token|secret|passw|credential|apikey|api_key|private|\.key|keychain", re.I)
MCP_KEY = "mcp_servers"                                             # le estensioni: nel backup senza «env» e «headers» (possono avere chiavi), e al ripristino SEMPRE spente
MCP_SECRET_FIELDS = ("env", "headers")
MAX_DB = 2 * 1024 ** 3
MAX_FILE = 4 * 1024 ** 2
MAX_TOTAL = 3 * 1024 ** 3


def _t(it: str, en: str) -> str:
    return i18n.pick(it, en)


def _aria_version() -> str:
    from . import __version__
    return __version__


def _name_ok(name: str) -> bool:
    """Un nome di file valido dentro il backup: uno dei nostri, o un file dati piccolo; mai percorsi, «..», lettere di unita', nomi di segreti."""
    if name in FIXED:
        return True
    if any(c in name for c in "/\\:\x00") or ".." in name or name.startswith(".") or not name.isprintable():
        return False
    return bool(DATA_RX.match(name)) and not SECRET_RX.search(name)


def _bad_zip() -> Fail:
    return Fail(_t("Questo non è un backup di Aria (o è rovinato).", "This isn't an Aria backup (or it's damaged)."))


# ------------------------------------------------------------------------------------------------ esportare
def _db_snapshot(config: str, tmp_dir: str) -> str | None:
    """Una copia coerente della memoria (anche mentre Aria scrive); None se non c'e' ancora."""
    src_path = db_path(config)
    if not os.path.isfile(src_path):
        return None
    out = os.path.join(tmp_dir, DB_NAME)
    src = sqlite3.connect(src_path, timeout=15)
    dst = sqlite3.connect(out)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    return out


def _settings_bytes(config: str) -> bytes | None:
    p = P.settings_path(config)
    if not os.path.isfile(p):
        return None
    cur = P.load_settings(config)
    if isinstance(cur.get(MCP_KEY), list):
        cur[MCP_KEY] = [{k: v for k, v in e.items() if k not in MCP_SECRET_FIELDS} if isinstance(e, dict) else e for e in cur[MCP_KEY]]
    return json.dumps(cur, indent=2, ensure_ascii=False).encode("utf-8")


def _read_small(path: str) -> bytes | None:
    try:
        if os.path.getsize(path) > MAX_FILE:
            return None
        with open(path, "rb") as f:
            return f.read()
    except OSError:
        return None


def collect(config: str, tmp_dir: str) -> dict[str, bytes | str]:
    """nome nel backup -> contenuto (bytes) o percorso di un file (il database)."""
    out: dict[str, bytes | str] = {}
    snap = _db_snapshot(config, tmp_dir)
    if snap:
        out[DB_NAME] = snap
    sb = _settings_bytes(config)
    if sb is not None:
        out[SETTINGS_NAME] = sb
    cfg_dir = config_dir(config)
    pairs = [(CONFIG_NAME, config)] + [(n, os.path.join(cfg_dir, n)) for n in CONFIG_SIDE]
    for name, p in pairs:
        b = _read_small(p) if os.path.isfile(p) else None
        if b is not None:
            out[name] = b
    dd = data_dir(config)
    if os.path.isdir(dd):
        for name in sorted(os.listdir(dd)):                         # solo i file della cartella (niente sottocartelle: utterances/, modelli, registri)
            p = os.path.join(dd, name)
            if name in out or name in FIXED or not _name_ok(name) or not os.path.isfile(p) or os.path.islink(p):
                continue
            b = _read_small(p)
            if b is not None:
                out[name] = b
    return out


def export_backup(config: str, path: str) -> dict:
    parent = os.path.dirname(os.path.abspath(path))
    if not os.path.isdir(parent):
        raise Fail(_t("La cartella dove salvare il backup non esiste.", "The folder where the backup should be saved doesn't exist."))
    with tempfile.TemporaryDirectory(prefix="aria-backup-") as tmp:
        files = collect(config, tmp)
        manifest = {"format": FORMAT, "created": dt.datetime.now().astimezone().isoformat(timespec="seconds"), "aria_version": _aria_version(),
                    "platform": sys.platform, "files": sorted(files)}
        out_tmp = path + ".tmp"
        try:
            with zipfile.ZipFile(out_tmp, "w", zipfile.ZIP_DEFLATED) as zf:
                zf.writestr(MANIFEST, json.dumps(manifest, indent=2, ensure_ascii=False))
                for name in sorted(files):
                    src = files[name]
                    if isinstance(src, bytes):
                        zf.writestr(name, src)
                    else:
                        zf.write(src, name)
            os.replace(out_tmp, path)
        except OSError as e:
            try:
                os.remove(out_tmp)
            except OSError:
                pass
            raise Fail(_t(f"Non riesco a scrivere il backup ({e.strerror or type(e).__name__}).", f"I can't write the backup ({e.strerror or type(e).__name__}).")) from None
    return {"ok": True, "path": path, "files": len(files), "bytes": os.path.getsize(path)}


# ------------------------------------------------------------------------------------------------ guardare e controllare
def _open_checked(path: str) -> tuple[zipfile.ZipFile, dict, dict[str, zipfile.ZipInfo]]:
    """Apre il backup e lo controlla senza estrarre niente: nomi, manifest, dimensioni. Chiude e lancia Fail se qualcosa non torna."""
    if not os.path.isfile(path) or not zipfile.is_zipfile(path):
        raise _bad_zip()
    zf = zipfile.ZipFile(path)
    try:
        infos: dict[str, zipfile.ZipInfo] = {}
        for zi in zf.infolist():
            if zi.filename in infos or not _name_ok(zi.filename) or zi.is_dir():
                raise Fail(_t(f"Il backup contiene un file che non riconosco o non è sicuro: «{zi.filename[:60]!s}». Non ripristino niente.",
                              f"The backup contains a file I don't recognise or that isn't safe: \"{zi.filename[:60]!s}\". I'm not restoring anything."))
            infos[zi.filename] = zi
        if MANIFEST not in infos or infos[MANIFEST].file_size > 1024 * 1024:
            raise _bad_zip()
        try:
            manifest = json.loads(zf.read(MANIFEST).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise _bad_zip() from None
        if not isinstance(manifest, dict) or not isinstance(manifest.get("format"), int) or not isinstance(manifest.get("files"), list):
            raise _bad_zip()
        if manifest["format"] != FORMAT:
            raise Fail(_t("Questo backup è di un'altra versione di Aria che non so leggere.", "This backup comes from a version of Aria I can't read."))
        listed = manifest["files"]
        if not all(isinstance(n, str) for n in listed) or sorted(listed) != sorted(n for n in infos if n != MANIFEST):
            raise Fail(_t("L'elenco dei file nel backup non corrisponde a quello che c'è dentro: non ripristino niente.",
                          "The list of files in the backup doesn't match what's inside: I'm not restoring anything."))
        total = 0
        for n, zi in infos.items():
            cap = MAX_DB if n == DB_NAME else MAX_FILE
            total += zi.file_size
            if zi.file_size > cap or total > MAX_TOTAL:
                raise Fail(_t("Il backup è troppo grande per essere un backup di Aria.", "The backup is too big to be an Aria backup."))
        return zf, manifest, infos
    except BaseException:
        zf.close()
        raise


def inspect_backup(path: str) -> dict:
    zf, manifest, infos = _open_checked(path)
    zf.close()
    return {"ok": True, "created": str(manifest.get("created") or ""), "version": str(manifest.get("aria_version") or ""), "files": sorted(n for n in infos if n != MANIFEST)}


def _extract(zf: zipfile.ZipFile, infos: dict[str, zipfile.ZipInfo], tmp: str) -> dict[str, str]:
    """Estrae in una cartella provvisoria, contando i byte davvero letti (la dimensione scritta nello zip potrebbe mentire)."""
    out = {}
    for n, zi in infos.items():
        if n == MANIFEST:
            continue
        cap = MAX_DB if n == DB_NAME else MAX_FILE
        dest = os.path.join(tmp, n)
        got = 0
        with zf.open(zi) as src, open(dest, "wb") as dst:
            while True:
                chunk = src.read(1 << 20)
                if not chunk:
                    break
                got += len(chunk)
                if got > cap:
                    raise Fail(_t("Il backup è troppo grande per essere un backup di Aria.", "The backup is too big to be an Aria backup."))
                dst.write(chunk)
        out[n] = dest
    return out


def _validate_content(files: dict[str, str]) -> None:
    """Il contenuto estratto e' quello che ci aspettiamo: database integro, impostazioni e configurazione leggibili, testi in UTF-8."""
    if DB_NAME in files:
        try:
            con = sqlite3.connect(files[DB_NAME])
            try:
                ok = con.execute("PRAGMA quick_check").fetchone()
            finally:
                con.close()
        except sqlite3.Error:
            ok = None
        if not ok or ok[0] != "ok":
            raise Fail(_t("La memoria nel backup è rovinata: non ripristino niente.", "The memory in the backup is damaged: I'm not restoring anything."))
    try:
        if SETTINGS_NAME in files:
            with open(files[SETTINGS_NAME], encoding="utf-8") as f:
                if not isinstance(json.load(f), dict):
                    raise ValueError
        if CONFIG_NAME in files:
            import yaml
            with open(files[CONFIG_NAME], encoding="utf-8") as f:
                if not isinstance(yaml.safe_load(f) or {}, dict):
                    raise ValueError
        for n, p in files.items():
            if n not in (DB_NAME, SETTINGS_NAME, CONFIG_NAME):
                with open(p, encoding="utf-8") as f:
                    f.read()
    except Exception:                                                           # noqa: BLE001
        raise Fail(_t("Un file del backup non è leggibile: non ripristino niente.", "A file in the backup can't be read: I'm not restoring anything.")) from None


def _backup_yaml_data_dir(path: str) -> str:
    import yaml
    with open(path, encoding="utf-8") as f:
        d = yaml.safe_load(f) or {}
    return os.path.normcase(os.path.expanduser(str(d.get("data_dir") or "~/.aria")))


# ------------------------------------------------------------------------------------------------ ripristinare
def import_backup(config: str, path: str) -> dict:
    zf, _manifest, infos = _open_checked(path)
    cfg_dir = config_dir(config)
    os.makedirs(cfg_dir, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix=".ripristino-", dir=cfg_dir)                   # (nella stessa cartella: gli spostamenti restano sullo stesso disco)
    try:
        try:
            files = _extract(zf, infos, tmp)
        finally:
            zf.close()
        _validate_content(files)
        stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        safety = os.path.join(cfg_dir, f"prima-del-ripristino-{stamp}.zip")
        try:
            export_backup(config, safety)                                        # prima di toccare qualcosa: se non riesce, non si fa niente
        except Fail as e:
            raise Fail(_t("Non riesco a salvare una copia di sicurezza di quello che c'è ora, quindi non ripristino niente. ", "I can't save a safety copy of what's here now, so I'm not restoring anything. ") + str(e)) from None
        skipped: list[str] = []
        disabled = 0
        restored: list[str] = []
        try:
            for n in sorted(files):
                if n == DB_NAME:
                    continue
                with open(files[n], "rb") as f:
                    body = f.read()
                if n == SETTINGS_NAME:
                    new = json.loads(body.decode("utf-8"))
                    cur = P.load_settings(config)
                    if isinstance(new.get(MCP_KEY), list):                       # un backup ripristinato non fa partire programmi da solo: ogni estensione torna spenta
                        for e in new[MCP_KEY]:
                            if isinstance(e, dict):
                                e["on"] = False
                                disabled += 1
                    elif MCP_KEY in cur:
                        new[MCP_KEY] = cur[MCP_KEY]                              # (nel backup non ce n'erano: restano quelle di qui, come sono)
                    body = json.dumps(new, indent=2, ensure_ascii=False).encode("utf-8")
                    atomic_write(P.settings_path(config), body)
                elif n == CONFIG_NAME:
                    if _backup_yaml_data_dir(files[n]) != os.path.normcase(data_dir(config)):
                        skipped.append(n)                                        # la cartella dei dati sarebbe un'altra (altro utente o altro Mac): la configurazione di qui resta
                        continue
                    atomic_write(config, body)
                elif n in P_CONFIG_SIDE:
                    atomic_write(os.path.join(cfg_dir, n), body)
                else:
                    atomic_write(os.path.join(data_dir(config), n), body)
                restored.append(n)
            if DB_NAME in files:
                _restore_db(files[DB_NAME], db_path(config))
                restored.append(DB_NAME)
        except Fail:
            raise
        except Exception as e:                                                   # noqa: BLE001
            raise Fail(_t(f"Il ripristino si è fermato a metà ({type(e).__name__}). Quello che c'era prima è nella copia di sicurezza: {safety}",
                          f"The restore stopped halfway ({type(e).__name__}). What was here before is in the safety copy: {safety}"), safety_copy=safety) from None
        return {"ok": True, "restart": True, "safety_copy": safety, "restored": sorted(restored), "skipped": skipped, "extensions_disabled": disabled}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


P_CONFIG_SIDE = set(CONFIG_SIDE)


def _restore_db(src_path: str, live: str) -> None:
    """Rimette la memoria dentro il file vero con l'API di backup di SQLite: se il cervello lo tiene aperto non si rompe niente (e sul Mac non serve fermarlo)."""
    os.makedirs(os.path.dirname(live), exist_ok=True)
    src = sqlite3.connect(src_path)
    dst = sqlite3.connect(live, timeout=15)
    try:
        src.backup(dst)
    except sqlite3.OperationalError:
        raise Fail(_t("La memoria è in uso e non riesco a sostituirla adesso: chiudi Aria e riprova.", "The memory is in use and I can't replace it right now: quit Aria and try again.")) from None
    finally:
        dst.close()
        src.close()
