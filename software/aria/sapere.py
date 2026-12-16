"""Il blocco 5 (0.5), la parte che va in rete: notizie per argomento (SAPERE-03), radio in diretta (SAPERE-01), podcast (SAPERE-02).

Regole:
  - i titoli delle notizie e i nomi che arrivano dalle API (Radio Browser, iTunes, i feed dei podcast) sono testo scritto da altri. Le notizie si
    leggono come gli appunti (UNTRUSTED_TOOLS: mai nella cronologia del chatbot, nel registro solo la lunghezza); di radio e podcast Aria dice
    le parole dell'utente («Metto Radio Deejay.»), mai il nome trovato in rete;
  - un indirizzo trovato in rete si apre solo se e' http/https e porta a un host pubblico (mai il Mac stesso o la rete di casa), ricontrollato
    a ogni rinvio; nei comandi per Musica va come dato (argv dopo «--»), mai dentro lo script;
  - la radio, se qualcosa va storto (stazione che non c'e', rete assente, tempo scaduto), fa quello che si faceva prima con quelle frasi: cerca
    nella musica («metti Radio Ga Ga» e' una canzone);
  - il feed di un podcast si legge un pezzo alla volta e ci si ferma alla prima puntata con l'audio (al massimo 3 MB);
  - il punto del podcast (podcast.json) e la radio di prima (radio.json) non si scrivono in modalita' privata;
  - nelle prove la rete vera e' chiusa (ARIA_NO_REAL_NET, conftest): chi la prova inietta un client finto (httpx.MockTransport) e `news_fetch`;
  - SAPERE-10, la lettura: la pagina aperta in Safari/Chrome, l'articolo di una notizia appena detta o un libro EPUB della cartella di Aria;
    l'indirizzo e' testo di altri (sito pubblico, rinvii ricontrollati, al massimo 3 MB); nel registro solo il sito; il punto (letture.json)
    mai in modalita' privata. Il testo lo legge modes.Reading (lettura.py lo prepara).
"""
from __future__ import annotations

import asyncio
import datetime as dt
import email.utils
import logging
import os
import re
import time
import xml.etree.ElementTree as ET
from urllib.parse import urljoin, urlparse

import httpx

from . import i18n
from .macos import MacError
from .textutil import normalize, pick

log = logging.getLogger("aria.sapere")

SAPERE_TOOLS = {"NOTIZIE", "RADIO", "PODCAST"}
RAI = {"1": "https://icestreaming.rai.it/1.mp3", "2": "https://icestreaming.rai.it/2.mp3", "3": "https://icestreaming.rai.it/3.mp3"}   # (provati il 6/12/2026: 302 -> audio/mpeg)
RADIO_BROWSER = "https://all.api.radio-browser.info/json/stations/search"             # (il nome «all» gira su tutti i server: nessuno fisso)
ITUNES_SEARCH = "https://itunes.apple.com/search"
FEED_MAX = 3_000_000                                                                   # un feed piu' grande non si legge oltre
NEWS_MAX = 4
PAGE_MAX = 3_000_000                                                                   # SAPERE-10: di una pagina web si leggono al massimo 3 MB
READ_ITEMS = 10                                                                        # letture.json: le ultime 10
# SAPERE-10: l'indirizzo della pagina aperta (solo lettura; Safari o Chrome, quello in primo piano se e' uno dei due; niente si apre se e' chiuso).
# Lo script si compone con le sole app installate: un «tell application» verso un'app che non c'e' fa fallire tutto lo script (o chiede dov'e').
_CHROME_FRONT = """if fa contains "Google Chrome" and application "Google Chrome" is running then
    try
        tell application "Google Chrome" to return URL of active tab of front window
    end try
end if"""
_SAFARI = """if application "Safari" is running then
    try
        tell application "Safari" to return URL of front document
    end try
end if"""
_CHROME = """if application "Google Chrome" is running then
    try
        tell application "Google Chrome" to return URL of active tab of front window
    end try
end if"""


def front_url_script(safari: bool, chrome: bool) -> str:
    parts = ['set fa to ""', "try", "    set fa to (path to frontmost application as text)", "end try"]
    if chrome:
        parts.append(_CHROME_FRONT)
    if safari:
        parts.append(_SAFARI)
    if chrome:
        parts.append(_CHROME)
    parts.append('return ""')
    return "\n".join(parts)
BLOCKED: list[str] = []                                                                # (prove) le richieste vere fermate: il conftest fa fallire la prova

# Musica apre l'indirizzo (radio o puntata) e, per riprendere un podcast, salta al punto giusto. I dati sono argv, mai testo dello script.
PLAY_URL_SCRIPT = """
on run argv
tell application "Music"
open location (item 1 of argv)
if (count of argv) > 1 then
delay 2
try
set player position to ((item 2 of argv) as integer)
end try
end if
end tell
return "ok"
end run
"""
# mette in pausa e dice dov'era arrivato (secondi interi) e cosa suonava (l'indirizzo, se e' una radio o un podcast aperto per indirizzo);
# se Musica non e' aperta non la apre (un «tell» la lancerebbe)
PAUSE_SCRIPT = """
on run argv
if application "Music" is not running then return "STOP"
tell application "Music"
if player state is not playing then return "STOP"
set p to player position
set a to ""
try
set a to address of current track
end try
pause
return ((round p) as text) & "|" & a
end tell
end run
"""
STATE_SCRIPT = """
on run argv
if application "Music" is not running then return "stopped|"
tell application "Music"
set s to (player state as text)
set a to ""
try
set a to address of current track
end try
return s & "|" & a
end tell
end run
"""

_GENERIC_RADIO = {"radio", "la", "il", "lo", "l", "fm", "in", "diretta", "streaming", "stazione", "emittente", "the", "station", "live", "on", "di", "a"}
_GENERIC_POD = {"il", "lo", "la", "i", "gli", "le", "l", "un", "una", "podcast", "di", "del", "della", "dello", "dei", "degli", "delle", "dell", "the", "a", "an", "of", "show", "programma"}
_NUM_IT = {"uno": "1", "due": "2", "tre": "3", "1": "1", "2": "2", "3": "3"}
_FEEDS = {"ansa.it": "ANSA", "bbci.co.uk": "BBC News", "bbc.co.uk": "BBC News"}


def _charset(content_type: str, raw: bytes) -> str:
    """La codifica della pagina: quella dell'intestazione, altrimenti quella scritta nella pagina (<meta charset>), altrimenti UTF-8."""
    import codecs
    m = re.search(r"charset=[\"']?([\w.:-]+)", content_type or "", re.I) or re.search(rb"<meta[^>]{0,200}?charset=[\"']?([\w.:-]+)", raw[:4096], re.I)
    name = m.group(1) if m else "utf-8"
    name = name.decode("ascii", "ignore") if isinstance(name, bytes) else name
    try:
        return codecs.lookup(name).name
    except LookupError:
        return "utf-8"


def _replace(bl: list, mark: dict, pos: int, sent: int, find) -> tuple[int, int, bool]:
    """Riprendendo una lettura: la frase con l'impronta salvata (la pagina puo' essere cambiata). Se non c'e' piu' ma i pezzi sono quanti prima
    (una frase corretta), il punto resta quello; altrimenti si ricomincia da capo, e lo si dice (il terzo valore)."""
    if not mark or (pos, sent) == (0, 0):
        return pos, sent, False
    hit = find(bl, str(mark.get("anchor") or ""), pos) if mark.get("anchor") else None
    if hit is not None:
        return hit[0], hit[1], False
    if int(mark.get("total") or -1) == len(bl):
        return pos, sent, False
    return 0, 0, True


class NetBlocked(RuntimeError):
    pass


def _guard(client) -> None:
    """Nelle prove (ARIA_NO_REAL_NET) niente rete vera: passa solo un client finto (httpx.MockTransport)."""
    if os.environ.get("ARIA_NO_REAL_NET") and not isinstance(getattr(client, "_transport", None), httpx.MockTransport):
        BLOCKED.append("http")
        raise NetBlocked("rete vera nelle prove")


def clean_text(s, n: int = 140) -> str:
    """Un titolo o un nome arrivato dalla rete, pronto da dire: niente [[comandi]], caratteri di controllo o spazi doppi; tagliato a una parola."""
    s = re.sub(r"\[\[|\]\]|[\x00-\x1f\x7f]", " ", str(s or ""))
    s = re.sub(r"\s+", " ", s).strip(" -–—|:;,")
    if len(s) <= n:
        return s
    return s[:n].rsplit(" ", 1)[0].rstrip(" ,;:") + "…"


def _host(url: str) -> str:
    h = (urlparse(url or "").hostname or "").lower()
    return h[4:] if h.startswith("www.") else h


def feed_source(url: str) -> str:
    """Il nome da dire della fonte di un feed: «ANSA», «BBC News», o il sito («repubblica.it»)."""
    h = _host(url)
    for dom, name in _FEEDS.items():
        if h == dom or h.endswith("." + dom):
            return name
    return h


def _words(text: str, generic: set[str]) -> list[str]:
    return [w for w in normalize(text).split() if w not in generic]


def name_matches(want: list[str], name: str) -> bool:
    """Tutte le parole chieste sono nel nome trovato (anche attaccate: «deejay» in «radiodeejay», «105» in «radio105network»)."""
    if not want:
        return False
    nw = normalize(name).split()
    compact = "".join(nw)
    for w in want:
        if w in nw:
            continue
        if (w.isdigit() or len(w) >= 4) and w in compact:
            continue
        return False
    return True


def _extra(want: list[str], name: str, generic: set[str]) -> int:
    """Quante parole in piu' ha il nome trovato rispetto a quello chiesto (0 = proprio quello)."""
    return max(0, len(_words(name, generic)) - len(want))


def rai_channel(words: str) -> str | None:
    """«Radio 2», «Rai Radio Tre», «radiodue», «Radio Rai 1» -> «2»; None se non e' una delle tre radio della RAI."""
    t = normalize(words)
    t = re.sub(r"\bradio(uno|due|tre)\b", r"radio \1", t)
    m = re.fullmatch(r"(?:rai\s+)?radio\s+(?:rai\s+)?(uno|due|tre|1|2|3)|rai\s+(uno|due|tre|1|2|3)\s+radio", t)
    if not m:
        return None
    return _NUM_IT[m.group(1) or m.group(2)]


def _parse_date(s: str) -> dt.datetime | None:
    if not s:
        return None
    try:
        d = email.utils.parsedate_to_datetime(s)
    except (TypeError, ValueError, IndexError):
        try:
            d = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
        except ValueError:
            return None
    return d.astimezone() if d.tzinfo else d


def _stamp(s: str) -> float:
    d = _parse_date(s)
    return d.timestamp() if d else 0.0


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower() if isinstance(tag, str) else ""


def episode_from_item(item) -> dict | None:
    """Da un <item> del feed: l'indirizzo dell'audio, l'identificativo e la data (il titolo si tiene ma non si dice)."""
    enc = None
    for child in item:
        if _local(child.tag) == "enclosure" and child.get("url"):
            typ = (child.get("type") or "").lower()
            if not typ or typ.startswith("audio") or re.search(r"\.(?:mp3|m4a|aac|ogg|opus)(?:\?|$)", child.get("url", ""), re.I):
                enc = child
                break
    if enc is None:
        return None
    vals = {_local(c.tag): (c.text or "").strip() for c in item if _local(c.tag) in ("guid", "title", "pubdate")}
    return {"url": enc.get("url").strip(), "guid": vals.get("guid", "")[:300], "title": clean_text(vals.get("title", ""), 120), "date": vals.get("pubdate", "")}


def _ddgs_news(query: str, region: str, n: int) -> list[dict]:
    from ddgs import DDGS                                                              # pip install ddgs (come la ricerca web)
    return DDGS().news(query, region=region, safesearch="moderate", timelimit="w", max_results=n)


class KnowTools:
    TOOLS = {"NOTIZIE": "_notizie", "RADIO": "_radio", "PODCAST": "_podcast"}
    news_fetch = None                                   # (prove) al posto di ddgs: (argomento, regione, quante) -> [{"title", "source", "url", "date"}]

    # ------------------------------------------------------------------------------- comuni
    def _net(self) -> httpx.AsyncClient:
        _guard(self.http)
        return self.http

    async def _public_web(self, url: str) -> bool:
        from .filetools import _public_https
        return await _public_https(url, schemes=("http", "https"))

    def _sapere_state(self, name: str) -> dict:
        from .giorno import _read_json
        path = getattr(self, "_data_path", lambda _n: None)(name)
        return _read_json(path, {})

    def _ripasso_store(self):
        """SAPERE-04: i mazzi del ripasso (data_dir/ripasso/): in modalita' privata non si scrive niente, nemmeno la cartella (MEMO-06)."""
        from .ripasso import Store
        return Store(getattr(self, "_data_path", lambda _n: None)("ripasso"), getattr(self, "_is_private", lambda: False))

    def _sapere_save(self, name: str, data: dict) -> None:
        """podcast.json, radio.json: mai in modalita' privata (MEMO-06)."""
        if getattr(self, "_is_private", lambda: False)():
            return
        path = getattr(self, "_data_path", lambda _n: None)(name)
        if not path:
            return
        from .giorno import _atomic_json
        try:
            _atomic_json(path, data)
        except OSError as e:
            log.info("non riesco a scrivere %s (%s)", name, e)

    async def _play_url(self, url: str, at: int = 0) -> None:
        mac = self._mac()
        if getattr(mac, "is_windows", False):                                         # su Windows: l'indirizzo si apre nel programma predefinito
            await self._blocking(mac.open_url, url)
            return
        args = [url, str(int(at))] if at > 0 else [url]
        await self._osa(PLAY_URL_SCRIPT, *args, app="Musica")

    async def _media_pause(self) -> str:
        """«ferma la radio», «metti in pausa il podcast», «basta musica»: pausa in Musica; se suonava il podcast di Aria, si segna il punto."""
        from .powers import _music_ack
        mac = self._mac()
        if getattr(mac, "is_windows", False):
            await self._blocking(mac.media, "pause")
            return pick(_music_ack()["pause"])
        out = await self._osa(PAUSE_SCRIPT, app="Musica")
        if out != "STOP":
            pos, _, addr = out.partition("|")
            st = self._sapere_state("podcast.json")
            if st.get("url") and addr.strip() == st["url"] and pos.strip().isdigit():
                st["position"], st["at"] = int(pos.strip()), time.time()
                self._sapere_save("podcast.json", st)
        return pick(_music_ack()["pause"])

    def _podcast_live(self) -> bool:
        """C'e' un podcast fatto partire da Aria nelle ultime 12 ore: la pausa di Musica deve segnarne il punto."""
        st = self._sapere_state("podcast.json")
        return bool(st.get("url")) and time.time() - float(st.get("at", 0) or 0) < 12 * 3600

    # ------------------------------------------------------------------------------- SAPERE-03 notizie
    async def _notizie(self, arg: str) -> str:
        topic = clean_text(arg, 80)
        if not topic:
            return await self._news_general()
        try:
            items = await asyncio.wait_for(self._news_items(topic), 15)
        except NetBlocked:
            raise
        except Exception as e:                                                          # noqa: BLE001  (rete assente, ddgs mancante, tempo scaduto)
            log.info("notizie: ricerca non riuscita (%s)", type(e).__name__)
            return i18n.pick("Adesso non riesco a cercare le notizie: forse manca la connessione.", "I can't look up the news right now: maybe there's no connection.")
        if not items:
            return i18n.pick(f"Non trovo notizie recenti su «{topic}».", f"I can't find any recent news about \"{topic}\".")
        self._news_last = items
        return self._news_said(i18n.pick(f"Le ultime su «{topic}».", f"The latest on \"{topic}\"."), items)

    def _news_said(self, head: str, items: list[dict]) -> str:
        out = head
        for it in items:
            title = it["title"].rstrip(" .")
            if not title.endswith(("?", "!", "…")):
                title += "."
            src = it.get("source") or ""
            piece = (f" From {src}: {title}" if src else f" {title}") if i18n.is_en() else (f" Da {src}: {title}" if src else f" {title}")
            if len(out) + len(piece) > 860:
                break
            out += piece
        return out

    async def _news_items(self, topic: str) -> list[dict]:
        en = i18n.is_en()
        cfg = (self.cfg.get("tools") or {}).get("web_search") or {}
        rows: list[dict] = []
        if cfg.get("searxng_url"):
            r = await self._net().get(cfg["searxng_url"].rstrip("/") + "/search",
                                      params={"q": topic, "format": "json", "categories": "news", "time_range": "week", "language": "en-US" if en else "it-IT"})
            rows = [{"title": x.get("title"), "source": _host(x.get("url", "")), "url": x.get("url", ""), "date": x.get("publishedDate") or ""}
                    for x in (r.json().get("results") or [])[:10] if isinstance(x, dict)]
        else:
            fetch = self.news_fetch
            if fetch is None:
                if os.environ.get("ARIA_NO_REAL_NET"):
                    BLOCKED.append("ddgs")
                    raise NetBlocked("ddgs nelle prove")
                fetch = _ddgs_news
            rows = await asyncio.get_running_loop().run_in_executor(None, fetch, topic, "us-en" if en else "it-it", 10) or []
        items, seen = [], set()
        for x in rows:
            if not isinstance(x, dict):
                continue
            title = clean_text(x.get("title"), 140)
            key = normalize(title)
            if len(key) < 8 or key in seen:
                continue
            seen.add(key)
            url = str(x.get("url") or "")
            items.append({"title": title, "source": clean_text(x.get("source") or _host(url), 40), "url": url, "date": str(x.get("date") or "")})
        items.sort(key=lambda it: _stamp(it["date"]), reverse=True)                     # le piu' recenti prima (senza data: in fondo)
        return items[:NEWS_MAX]

    async def _news_general(self) -> str:
        from .powers import NEWS_FEED, NEWS_FEED_EN
        feed = (self.cfg.get("tools") or {}).get("news_feed", i18n.pick(NEWS_FEED, NEWS_FEED_EN))
        if not feed:
            return i18n.pick("Non ho un giornale da cui leggere le notizie: nelle impostazioni manca l'indirizzo del feed.", "I don't have a news feed to read from: the feed address is missing in the settings.")
        _guard(self.http)
        try:
            heads = await asyncio.wait_for(self._feed_rows(feed, NEWS_MAX + 1), 10)
        except Exception as e:                                                          # noqa: BLE001
            log.info("notizie: feed non disponibile (%s)", type(e).__name__)
            heads = []
        if not heads:
            return i18n.pick("Adesso non riesco a leggere le notizie: forse manca la connessione.", "I can't read the news right now: maybe there's no connection.")
        src = feed_source(feed)
        items = [{"title": clean_text(h, 140), "source": "", "url": u, "date": ""} for h, u in heads[:NEWS_MAX + 1]]
        self._news_last = [dict(it, source=src) for it in items]
        head = (f"The latest headlines from {src}." if i18n.is_en() else
                f"Le ultime notizie dall'{src}." if src[:1].upper() in "AEIOU" else f"Le ultime notizie da {src}.")
        return self._news_said(head, items)

    async def _feed_rows(self, feed: str, n: int) -> list[tuple[str, str]]:
        """(titolo, link) dei primi articoli del feed delle notizie (il link serve a «leggimi la prima notizia»)."""
        r = await self.http.get(feed, timeout=6.0)
        if len(r.content) > 600_000:
            return []
        root = ET.fromstring(r.content)                                                 # ElementTree non risolve entita' esterne: niente XXE
        rows = []
        for it in root.iter("item"):
            t = re.sub(r"\s+", " ", (it.findtext("title") or "")).strip()[:110].rstrip(" ,;:")
            if t:
                rows.append((t, (it.findtext("link") or "").strip()))
        return rows[:n]

    # ------------------------------------------------------------------------------- SAPERE-01 radio
    async def _radio(self, arg: str) -> str:
        from .powers import ASK, _off
        if not self._on("music"):
            return _off()
        act, _, words = arg.partition("|") if "|" in arg else ("play", "", arg)
        if act.strip() == "stop":
            return await self._media_pause()
        words = clean_text(words, 60).strip(" .!?«»\"")
        url = None
        if not _words(words, _GENERIC_RADIO) and not (not i18n.is_en() and rai_channel(words)):
            last = self._sapere_state("radio.json")
            if last.get("url") and last.get("name"):
                words, url = clean_text(last["name"], 60), str(last["url"])
            else:
                return f"{ASK}|RADIO||" + i18n.pick("Quale radio vuoi sentire? Per esempio Radio 2 o Radio Deejay.", "Which station would you like? For example BBC Radio 2.")
        try:
            if url is None:
                ch = None if i18n.is_en() else rai_channel(words)
                url = RAI[ch] if ch else await asyncio.wait_for(self._find_station(words), 12)
            if not url or not await self._public_web(url):
                raise LookupError("nessuna stazione")
            await self._play_url(url)
        except NetBlocked:
            raise
        except Exception as e:                                                          # noqa: BLE001  qualunque cosa vada storta: si torna alla musica di prima
            log.info("radio: «%s» non trovata o non partita (%s): provo nella musica", words, type(e).__name__)
            return await self._musica(f"track:{words}")
        self._sapere_save("radio.json", {"name": words, "url": url, "at": time.time()})
        if i18n.is_en():
            return pick([f"Here's {words}.", f"Putting on {words}.", f"{words}, coming up."])
        return pick([f"Ecco {words}.", f"Metto {words}.", f"Parte {words}."])

    async def _find_station(self, words: str) -> str | None:
        want = _words(words, _GENERIC_RADIO)
        name_q = " ".join(tok for tok in words.split() if normalize(tok) and normalize(tok) not in _GENERIC_RADIO)[:60]
        if not want or not name_q:
            return None
        tries = [{}] if i18n.is_en() else [{"countrycode": "IT"}, {}]
        for extra in tries:
            r = await self._net().get(RADIO_BROWSER, params={"name": name_q, "hidebroken": "true", "order": "clickcount", "reverse": "true", "limit": "25", **extra}, timeout=6.0)
            if r.status_code != 200:
                continue
            rows = r.json()
            if not isinstance(rows, list):
                continue
            good = []
            for row in rows:
                if not isinstance(row, dict) or not isinstance(row.get("name"), str):
                    continue
                url = row.get("url_resolved") or row.get("url")
                if not isinstance(url, str) or urlparse(url).scheme not in ("http", "https") or not name_matches(want, row["name"]):
                    continue
                hls = bool(row.get("hls")) or ".m3u8" in url.lower()
                codec = str(row.get("codec") or "").upper()
                good.append((_extra(want, row["name"], _GENERIC_RADIO), hls, codec not in ("MP3", "AAC", "AAC+"), url))
            if good:
                good.sort(key=lambda g: g[:3])                                            # il nome giusto prima («Deejay Time» non e' «Radio Deejay»), poi MP3/AAC
                return good[0][3]                                                         #  (stabile: a parita' resta l'ordine per ascolti)
        return None

    # ------------------------------------------------------------------------------- SAPERE-02 podcast
    async def _podcast(self, arg: str) -> str:
        from .powers import ASK, _off
        if not self._on("music"):
            return _off()
        act, _, show = arg.partition("|") if "|" in arg else ("ultima", "", arg)
        act = act.strip()
        if act == "pausa":
            return await self._media_pause()
        show = clean_text(show, 60).strip(" .!?«»\"")
        st = self._sapere_state("podcast.json")
        if act == "riprendi" and (not show or name_matches(_words(show, _GENERIC_POD), st.get("show", ""))):
            if not st.get("url"):
                return i18n.pick("Non ho un podcast da riprendere: dimmi per esempio «metti l'ultima puntata di» e il nome.",
                                 "I don't have a podcast to resume: say for example \"play the latest episode of\" and the name.")
            return await self._podcast_resume(st)
        if not _words(show, _GENERIC_POD):
            return f"{ASK}|PODCAST||" + i18n.pick("Quale podcast vuoi sentire?", "Which podcast would you like to hear?")
        try:
            feed = await asyncio.wait_for(self._find_podcast(show), 12)
            ep = await asyncio.wait_for(self._latest_episode(feed), 20) if feed else None
        except NetBlocked:
            raise
        except Exception as e:                                                          # noqa: BLE001
            log.info("podcast: ricerca non riuscita (%s)", type(e).__name__)
            return i18n.pick("Adesso non riesco a cercare i podcast: forse manca la connessione.", "I can't look up podcasts right now: maybe there's no connection.")
        if not feed:
            return i18n.pick(f"Non trovo un podcast che si chiama «{show}».", f"I can't find a podcast called \"{show}\".")
        if not ep or not await self._public_web(ep["url"]):
            return i18n.pick(f"Non riesco a leggere le puntate di «{show}».", f"I can't read the episodes of \"{show}\".")
        same = bool(st.get("url")) and (st["url"] == ep["url"] or (ep["guid"] and st.get("guid") == ep["guid"]))
        at = max(0, int(st.get("position", 0) or 0) - 5) if same and int(st.get("position", 0) or 0) > 30 else 0
        await self._play_url(ep["url"], at)
        self._sapere_save("podcast.json", {"show": show, "feed": feed, "url": ep["url"], "guid": ep["guid"], "date": ep["date"], "position": at, "at": time.time()})
        if at:
            return i18n.pick(f"Riprendo l'ultima puntata di {show} da dove eri rimasto, al minuto {at // 60}.",
                             f"Picking up the latest episode of {show} where you left off, at minute {at // 60}.")
        when = self._episode_day(ep["date"])
        return i18n.pick(f"Ecco l'ultima puntata di {show}{when}.", f"Here's the latest episode of {show}{when}.")

    def _episode_day(self, raw: str) -> str:
        d = _parse_date(raw)
        if d is None:
            return ""
        today = getattr(self, "now_fn", dt.datetime.now)().date()
        day = d.date()
        if day == today:
            return i18n.pick(", di oggi", ", from today")
        if day == today - dt.timedelta(days=1):
            return i18n.pick(", di ieri", ", from yesterday")
        if i18n.is_en():
            from .speech_en import MONTHS
            return f", from {MONTHS[day.month - 1]} {day.day}"
        from .timeparse import MESI
        return f", del {day.day} {MESI[day.month - 1]}"

    async def _podcast_resume(self, st: dict) -> str:
        from .powers import MUSIC_SCRIPT
        show = clean_text(st.get("show", ""), 60) or i18n.pick("il podcast", "the podcast")
        mac = self._mac()
        playing_ours = False
        if not getattr(mac, "is_windows", False):
            try:
                state, _, addr = (await self._osa(STATE_SCRIPT, app="Musica")).partition("|")
                playing_ours = addr.strip() == st["url"] and state.strip() == "paused"
            except MacError:
                playing_ours = False
        if playing_ours:
            await self._osa(MUSIC_SCRIPT, "play", app="Musica")                         # era solo in pausa: Musica sa gia' dov'era
        else:
            if not await self._public_web(st["url"]):
                return i18n.pick(f"Non riesco a riaprire {show}.", f"I can't reopen {show}.")
            await self._play_url(st["url"], max(0, int(st.get("position", 0) or 0) - 5))
        st["at"] = time.time()
        self._sapere_save("podcast.json", st)
        return i18n.pick(f"Riprendo {show} da dove eri rimasto.", f"Resuming {show} where you left off.")

    async def _find_podcast(self, show: str) -> str | None:
        want = _words(show, _GENERIC_POD)
        if not want:
            return None
        r = await self._net().get(ITUNES_SEARCH, params={"media": "podcast", "entity": "podcast", "term": show[:60], "limit": "8", "country": i18n.pick("IT", "US")}, timeout=8.0)
        if r.status_code != 200:
            return None
        good = []
        for row in (r.json().get("results") or []):
            if not isinstance(row, dict):
                continue
            feed, name = row.get("feedUrl"), row.get("collectionName")
            if isinstance(feed, str) and isinstance(name, str) and name_matches(want, name):
                good.append((_extra(want, name, _GENERIC_POD), feed))
        good.sort(key=lambda g: g[0])                                                     # «Muschio Selvaggio» prima di «Muschio Selvaggio Fan Club»
        return good[0][1] if good else None

    async def _latest_episode(self, url: str) -> dict | None:
        """La prima puntata con l'audio del feed: si legge un pezzo alla volta e ci si ferma li' (ogni rinvio deve essere di nuovo un sito pubblico)."""
        client = self._net()
        for _hop in range(5):
            if not await self._public_web(url):
                return None
            async with client.stream("GET", url, timeout=10.0, follow_redirects=False) as r:
                if r.status_code in (301, 302, 303, 307, 308) and r.headers.get("location"):
                    url = urljoin(url, r.headers["location"])
                    continue
                if r.status_code != 200:
                    return None
                parser = ET.XMLPullParser(events=("end",))                              # (ElementTree non risolve entita' esterne)
                total = 0
                try:
                    async for chunk in r.aiter_bytes():
                        total += len(chunk)
                        if total > FEED_MAX:
                            return None
                        parser.feed(chunk)
                        for _ev, el in parser.read_events():
                            if _local(el.tag) == "item":
                                ep = episode_from_item(el)
                                if ep:
                                    return ep
                                el.clear()
                except ET.ParseError:
                    return None
                return None
        return None

    # ------------------------------------------------------------------------------- SAPERE-10 lettura
    async def _fetch_page(self, url: str) -> str | None:
        """L'HTML di una pagina pubblica (ogni rinvio ricontrollato), al massimo PAGE_MAX byte; None se non e' una pagina leggibile."""
        client = self._net()
        for _hop in range(5):
            if not await self._public_web(url):
                return None
            async with client.stream("GET", url, timeout=12.0, follow_redirects=False, headers={"Accept": "text/html,application/xhtml+xml"}) as r:
                if r.status_code in (301, 302, 303, 307, 308) and r.headers.get("location"):
                    url = urljoin(url, r.headers["location"])
                    continue
                if r.status_code != 200 or "html" not in r.headers.get("content-type", "").lower():
                    return None
                buf = bytearray()
                async for chunk in r.aiter_bytes():
                    buf += chunk
                    if len(buf) >= PAGE_MAX:
                        break                                                           # (l'articolo e' in cima: il resto della pagina non serve)
                raw = bytes(buf[:PAGE_MAX])
                return raw.decode(_charset(r.headers.get("content-type", ""), raw), errors="replace")
        return None

    async def _front_url(self) -> str:
        """L'indirizzo della pagina aperta (Safari o Chrome), altrimenti quello copiato negli appunti; "" se non c'e'."""
        mac = self._mac()
        apps = set((await self._blocking(mac.apps)).keys())
        safari, chrome = "safari" in apps, "google chrome" in apps
        url = ""
        if safari or chrome:
            try:
                url = (await self._osa(front_url_script(safari, chrome), app="Safari" if safari else "Google Chrome", timeout=8.0)).strip()
            except MacError as e:
                log.info("lettura: la pagina aperta non si legge (%s)", str(e)[:80])
        if not re.match(r"(?i)^https?://", url or "") and getattr(self, "_on", lambda _n: True)("clipboard"):
            try:
                clip = (await self._blocking(mac.clipboard)).strip()                    # (gli appunti solo con il loro interruttore acceso)
            except Exception:                                                           # noqa: BLE001
                clip = ""
            url = clip if re.fullmatch(r"(?i)https?://\S{4,2000}", clip) else ""
        return url

    def _epubs(self) -> list[str]:
        ws = self._ws() if hasattr(self, "_ws") else None
        if ws is None:
            return []
        out = []
        try:
            for n in os.listdir(ws.root):
                p = os.path.join(ws.root, n)
                if n.startswith(".") or not n.lower().endswith(".epub") or os.path.islink(p) or not os.path.isfile(p):
                    continue
                out.append((os.path.getmtime(p), n))
        except OSError:
            return []
        return [n for _m, n in sorted(out, reverse=True)]

    def _epub_path(self, name: str) -> str | None:
        ws = self._ws() if hasattr(self, "_ws") else None
        if ws is None or name not in self._epubs():
            return None
        try:
            return ws._inside(os.path.join(ws.root, name))
        except Exception:                                                               # noqa: BLE001
            return None

    async def _reader_open(self, arg: str) -> dict | str:
        """Il testo da leggere: «web» (la pagina aperta), «notizia|N», «libro|nome», «riprendi» (l'ultima lettura lasciata a meta').
        Restituisce {"title", "blocks", "key", "kind", "src", "pos", "sent"} oppure la frase da dire (perche' no)."""
        from .lettura import MIN_ARTICLE, BookError, article_from_html, blocks, book_from_epub, find_anchor
        if not getattr(self, "_on", lambda _n: True)("reading"):
            return i18n.pick("Questa funzione è spenta: puoi accenderla nelle Impostazioni di Aria, sotto «Poteri».",
                             "This feature is off: you can switch it on in Aria's Settings, under \"Powers\".")
        kind, _, rest = (arg or "web").partition("|")
        pos = sent = 0
        mark: dict = {}
        if kind == "riprendi":
            items = [x for x in (self._sapere_state("letture.json").get("items") or []) if isinstance(x, dict) and x.get("key")]
            if not items:
                return i18n.pick("Non ho letture lasciate a metà. Dimmi per esempio «leggimi questo articolo» o «leggimi il libro…».",
                                 "I don't have anything half-read. Say for example \"read me this article\" or \"read me the book…\".")
            last = mark = items[0]
            pos, sent = int(last.get("pos") or 0), int(last.get("sent") or 0)
            if last.get("kind") == "libro":
                kind, rest = "libro", str(last.get("file") or "")
            else:
                kind, rest = "url", str(last.get("url") or "")
        if kind == "libro":
            books = self._epubs()
            ws = self._ws() if hasattr(self, "_ws") else None
            if ws is None:
                return i18n.pick("Per leggere un libro mi serve la cartella di Aria: sceglila nelle Impostazioni e mettici il file EPUB.",
                                 "To read a book I need Aria's folder: choose it in Settings and put the EPUB file in it.")
            if not books:
                return i18n.pick("Nella tua cartella non trovo libri EPUB: mettine uno lì e poi dimmi «leggimi il libro».",
                                 "I can't find any EPUB books in your folder: put one there and then say \"read me the book\".")
            name = rest if rest in books else None
            if name is None and rest:
                words = [w for w in normalize(rest).split() if len(w) >= 3 and w not in {"libro", "book", "del", "della", "the", "di", "of"}]
                scored = sorted(((sum(w in normalize(b) for w in words), b) for b in books), reverse=True)
                name = scored[0][1] if scored and scored[0][0] else None
            if name is None and len(books) == 1 and not rest:
                name = books[0]
            if name is None:
                names = [os.path.splitext(b)[0] for b in books[:4]]
                listed = ", ".join(names[:-1]) + (i18n.pick(" e ", " and ") if len(names) > 1 else "") + names[-1]
                head = i18n.pick(f"Non trovo il libro «{clean_text(rest, 60)}». ", f"I can't find the book \"{clean_text(rest, 60)}\". ") if rest else ""
                return head + i18n.pick(f"Nella cartella ci sono: {listed}. Dimmi quale, per esempio «leggimi il libro {names[0]}».",
                                        f"In the folder there are: {listed}. Tell me which, for example \"read me the book {names[0]}\".")
            path = self._epub_path(name)
            if path is None:
                return i18n.pick("Non trovo più quel libro nella cartella.", "I can't find that book in the folder anymore.")
            try:
                title, paras = await asyncio.to_thread(book_from_epub, path)
            except BookError as e:
                return str(e)
            bl = blocks(paras)
            if not bl:
                return i18n.pick("In questo libro non trovo testo da leggere.", "I can't find any text to read in this book.")
            pos, sent, again = _replace(bl, mark, pos, sent, find_anchor)
            log.info("lettura: libro EPUB (%d blocchi)", len(bl))
            return {"title": clean_text(title or os.path.splitext(name)[0], 120), "blocks": bl, "key": "libro:" + name, "kind": "libro",
                    "src": {"file": name}, "pos": pos, "sent": sent, "changed": again}
        if kind == "notizia":
            items = getattr(self, "_news_last", None) or []
            if not items:
                return i18n.pick("Prima chiedimi le notizie, per esempio «notizie su Ferrari», e poi dimmi «leggimi la prima notizia».",
                                 "First ask me for the news, for example \"news about Tesla\", then say \"read me the first story\".")
            n = int(rest) if rest.strip().lstrip("-").isdigit() else 1
            n = len(items) if n == -1 else n
            if not 1 <= n <= len(items):
                return i18n.pick(f"Ti ho detto solo {len(items)} notizie.", f"I only told you {len(items)} stories.")
            url = str(items[n - 1].get("url") or "")
            if not url:
                return i18n.pick("Di questa notizia non ho l'articolo, solo il titolo.", "For this story I don't have the article, just the headline.")
        elif kind == "url":
            url = rest
        else:
            if getattr(self._mac(), "is_windows", False):
                return i18n.pick("Su questo computer non vedo la pagina aperta nel browser. Posso leggerti una notizia che ti ho appena detto («leggimi la prima notizia») o un libro EPUB della tua cartella.",
                                 "On this computer I can't see the page open in the browser. I can read you a story I just told you (\"read me the first story\") or an EPUB book from your folder.")
            url = await self._front_url()
            if not url:
                return i18n.pick("Non vedo una pagina aperta: apri l'articolo in Safari o in Chrome (oppure copia il suo indirizzo) e poi dimmi «leggimi questo articolo».",
                                 "I can't see an open page: open the article in Safari or Chrome (or copy its address), then say \"read me this article\".")
        url = url.split("#", 1)[0]
        if not await self._public_web(url):
            return i18n.pick("Questa pagina non la apro: non è un sito pubblico.", "I won't open this page: it isn't a public website.")
        try:
            raw = await asyncio.wait_for(self._fetch_page(url), 20)
        except NetBlocked:
            raise
        except Exception as e:                                                          # noqa: BLE001
            log.info("lettura: %s non si apre (%s)", _host(url), type(e).__name__)
            raw = None
        if not raw:
            return i18n.pick("Non riesco ad aprire la pagina: forse manca la connessione, o non è una pagina da leggere.",
                             "I can't open the page: maybe there's no connection, or it isn't a page to read.")
        title, paras = await asyncio.to_thread(article_from_html, raw)
        bl = blocks(paras)
        if sum(len(s) for b in bl for s in b) < MIN_ARTICLE:
            log.info("lettura: %s ha poco testo", _host(url))
            return i18n.pick("In questa pagina trovo poco testo da leggere: forse serve l'accesso, o il sito la scrive mentre la apri. Se vuoi, copiane il testo in un file e te lo leggo.",
                             "I find very little text to read on this page: maybe it needs a login, or the site builds it as it opens. If you like, copy its text into a file and I'll read it to you.")
        pos, sent, again = _replace(bl, mark, pos, sent, find_anchor)
        log.info("lettura: pagina di %s (%d blocchi)", _host(url), len(bl))
        return {"title": clean_text(title, 120), "blocks": bl, "key": url, "kind": "web", "src": {"url": url}, "pos": pos, "sent": sent, "changed": again}

    def _reading_save(self, key: str, kind: str, pos: int, sent: int, total: int, src: dict, anchor: str = "") -> None:
        """Il punto della lettura (per «riprendi la lettura»): indirizzo o file, il punto e l'impronta della frase, mai il testo; mai in modalita' privata."""
        st = self._sapere_state("letture.json")
        items = [x for x in (st.get("items") or []) if isinstance(x, dict) and x.get("key") and x.get("key") != key]
        entry = {"key": key, "kind": kind, "pos": int(pos), "sent": int(sent), "total": int(total), "anchor": str(anchor or "")[:32], "at": time.time()}
        entry.update({k: v for k, v in (src or {}).items() if k in ("url", "file")})
        self._sapere_save("letture.json", {"items": [entry] + items[:READ_ITEMS - 1]})

    def _reading_forget(self, key: str) -> None:
        st = self._sapere_state("letture.json")
        items = [x for x in (st.get("items") or []) if isinstance(x, dict) and x.get("key") != key]
        if items != (st.get("items") or []):
            self._sapere_save("letture.json", {"items": items})
