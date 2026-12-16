"""Home Assistant (MAC-05): luci, prese e scene, e i sensori di temperatura e umidità.

Regole:
  - l'indirizzo viene SOLO dalle Impostazioni di Aria (cfg["tools"]["homeassistant"]["url"]); http solo in casa (homeassistant.local, 192.168…, localhost),
    fuori casa serve https;
  - il token lo scrive l'utente: nel Portachiavi (servizio «Aria Home Assistant») oppure in un file leggibile solo da lui (permessi 600).
    Aria non lo scrive mai nel registro e lo manda solo a quell'indirizzo, nell'intestazione Authorization;
  - si comandano SOLO luci, prese (switch) e scene. Serrature, porte, tapparelle, allarmi, riscaldamento: no (si fanno dall'app, a mano);
  - se il nome detto corrisponde a piu' cose, si chiede quale: mai accendere «a caso».
"""
from __future__ import annotations

import ipaddress
import os
import re
import stat
import urllib.parse

from . import i18n
from .textutil import normalize

KEYCHAIN_SERVICE = "Aria Home Assistant"
TOKEN_FILE = "~/.aria/homeassistant_token"
DOMAINS = ("light", "switch", "scene")                       # le sole cose che Aria accende e spegne
SENSOR_CLASSES = {"temperatura": "temperature", "umidita": "humidity"}
_STOP = {"la", "le", "il", "lo", "l", "i", "gli", "del", "della", "dello", "dei", "delle", "di", "in", "nel", "nella", "nello", "sul", "sulla", "luce", "luci",
         "lampada", "lampade", "lampadina", "lampadine", "presa", "prese", "the", "light", "lights", "lamp", "lamps", "plug", "in", "of", "on", "scena", "scene", "a", "e", "and"}


class HAError(Exception):
    """Un problema spiegabile, gia' nella lingua di Aria."""


def check_url(url: str) -> str:
    """L'indirizzo di Home Assistant, ripulito; HAError se non va bene (protocollo strano, http fuori casa)."""
    u = urllib.parse.urlparse((url or "").strip())
    if u.scheme not in ("http", "https") or not u.hostname:
        raise HAError(i18n.pick("L'indirizzo di Home Assistant non è valido (deve essere tipo http://homeassistant.local:8123).",
                                "The Home Assistant address isn't valid (it should look like http://homeassistant.local:8123)."))
    host = u.hostname.lower()
    local = host == "localhost" or host.endswith((".local", ".lan", ".home", ".internal"))
    try:
        local = local or ipaddress.ip_address(host).is_private or ipaddress.ip_address(host).is_loopback
    except ValueError:
        pass
    if u.scheme == "http" and not local:
        raise HAError(i18n.pick("Per collegarmi a Home Assistant fuori casa serve un indirizzo https: con http il token viaggerebbe in chiaro.",
                                "To reach Home Assistant outside your home I need an https address: with http the token would travel in the clear."))
    return f"{u.scheme}://{u.netloc}"


def _posix_perms() -> bool:
    """I permessi alla Unix (chmod 600) hanno senso: macOS e Linux si', Windows no."""
    return os.name != "nt"


def token_from_file(path: str = TOKEN_FILE) -> str | None:
    """Il token scritto dall'utente in un file: solo se leggibile da lui soltanto (permessi 600), altrimenti HAError."""
    p = os.path.expanduser(path)
    if not os.path.isfile(p):
        return None
    mode = os.stat(p).st_mode
    if _posix_perms() and mode & (stat.S_IRWXG | stat.S_IRWXO):              # (Windows: i permessi stanno nelle ACL, st_mode li dice sempre «aperti»;
        #                                                                        la cartella dell'utente e' gia' sua soltanto)
        raise HAError(i18n.pick("Il file con il token di Home Assistant è leggibile anche da altri: rendilo solo tuo (chmod 600) e riprova.",
                                "The file with the Home Assistant token can be read by others: make it yours only (chmod 600) and try again."))
    with open(p, encoding="utf-8") as f:
        tok = f.read().strip()
    return tok or None


def friendly(state: dict) -> str:
    name = (state.get("attributes") or {}).get("friendly_name") or state.get("entity_id", "")
    return re.sub(r"[^\w\s'.-]", "", str(name))[:40].strip() or "?"


def match(states: list[dict], words: str, domains: tuple[str, ...] = DOMAINS) -> list[dict]:
    """Le cose (solo nei domini permessi) il cui nome contiene TUTTE le parole utili dette («cucina» -> «Luce cucina», «Luce cucina tavolo»).
    Prima quelle col nome piu' corto: «luce cucina» batte «luce cucina tavolo» solo se e' l'unica a pari parole."""
    want = [w for w in normalize(words).split() if w not in _STOP]
    out = []
    for s in states:
        eid = str(s.get("entity_id", ""))
        if eid.split(".", 1)[0] not in domains:
            continue
        name = normalize(friendly(s)) + " " + normalize(eid.split(".", 1)[-1].replace("_", " "))
        if want and all(w in name.split() for w in want):
            out.append(s)
    if not want:                                                     # «accendi la luce» senza dire quale: va bene solo se ce n'e' UNA
        out = [s for s in states if str(s.get("entity_id", "")).startswith("light.")]
    return sorted(out, key=lambda s: len(friendly(s)))


def sensors(states: list[dict], kind: str, room: str) -> list[dict]:
    cls = SENSOR_CLASSES.get(kind, kind)
    r = normalize(room)
    r_words = [w for w in r.split() if w not in _STOP and w not in ("casa", "house", "home")]
    out = []
    for s in states:
        if not str(s.get("entity_id", "")).startswith("sensor."):
            continue
        if (s.get("attributes") or {}).get("device_class") != cls:
            continue
        name = normalize(friendly(s))
        if all(w in name.split() for w in r_words):
            out.append(s)
    return out


class HomeAssistant:
    """Un cliente minimo dell'API REST di Home Assistant (https://developers.home-assistant.io/docs/api/rest/)."""

    def __init__(self, url: str, token: str, http):
        self.base, self._token, self.http = check_url(url), token, http

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self._token}", "Content-Type": "application/json"}

    async def states(self) -> list[dict]:
        r = await self.http.get(self.base + "/api/states", headers=self._headers(), timeout=8.0)
        if r.status_code == 401:
            raise HAError(i18n.pick("Home Assistant non accetta il token: rifallo nel tuo profilo di Home Assistant e salvalo di nuovo.",
                                    "Home Assistant doesn't accept the token: create a new one in your Home Assistant profile and save it again."))
        r.raise_for_status()
        data = r.json()
        return data if isinstance(data, list) else []

    async def call(self, domain: str, service: str, entity_id: str) -> None:
        if domain not in DOMAINS or service not in ("turn_on", "turn_off"):
            raise HAError(i18n.pick("Quello non lo comando.", "I don't control that."))
        r = await self.http.post(f"{self.base}/api/services/{domain}/{service}", headers=self._headers(), json={"entity_id": entity_id}, timeout=8.0)
        if r.status_code == 401:
            raise HAError(i18n.pick("Home Assistant non accetta il token.", "Home Assistant doesn't accept the token."))
        r.raise_for_status()
