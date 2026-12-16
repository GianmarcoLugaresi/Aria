"""SAPERE-10 (blocco 5): il testo da leggere ad alta voce — l'articolo di una pagina web, un libro EPUB — diviso in blocchi di qualche frase.

Il testo e' scritto da altri: Aria lo dice e basta (mai nel chatbot, nella cronologia, nel registro, in intent.detect). Qui solo il testo:
chi lo va a prendere e' sapere.py (rete) e chi lo legge e' modes.Reading con conversation.py.
"""
from __future__ import annotations

import posixpath
import re
import xml.etree.ElementTree as ET
import zipfile
from html.parser import HTMLParser
from urllib.parse import unquote

from . import i18n
from .textutil import strip_emoji

BLOCK_CHARS = 420                                     # un blocco: due o tre frasi, una trentina di secondi di voce
CHARS_PER_MIN = 900                                   # (la voce di Aria dice circa 15 caratteri al secondo)
MIN_ARTICLE = 600                                     # meno testo di cosi': la pagina non e' un articolo (o va aperta col login, o la scrive JavaScript)

_SKIP = {"script", "style", "nav", "header", "footer", "aside", "form", "noscript", "svg", "iframe", "figure", "figcaption", "button", "select",
         "template", "canvas", "audio", "video", "object", "picture", "menu", "dialog", "textarea", "label", "math"}
_BLOCK = {"p", "h1", "h2", "h3", "h4", "h5", "h6", "li", "blockquote", "pre", "dd", "dt", "td", "th", "div", "section", "article", "main", "tr",
          "ul", "ol", "table", "body", "caption", "address"}
_HEAD = {"h1", "h2", "h3", "h4"}
_VOID = {"br", "hr", "img", "meta", "link", "input", "source", "wbr", "area", "base", "col", "embed", "param", "track"}
_JUNK = re.compile(r"(?i)\b(?:cookie|newsletter|iscriviti|abbonati|leggi anche|potrebbe interessarti|tutti i diritti riservati|riproduzione riservata|"
                   r"all rights reserved|subscribe|sign up|advertisement|pubblicit[aà]|condividi|share this|read more|related articles|accedi|log in)\b")


class _Text(HTMLParser):
    """Raccoglie i paragrafi e si ricorda se stavano dentro <article> (o articleBody) o <main>; salta menu, piedi pagina, script, cose nascoste."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack: list[tuple[str, bool, str]] = []   # (tag, nascosto, dove: "article" / "main" / "")
        self.buf: list[str] = []
        self.paras: list[tuple[str, str, bool]] = []   # (testo, dove, titoletto)
        self.title, self.og_title, self._in_title = "", "", False

    def handle_starttag(self, tag, attrs):
        a = {k: (v or "") for k, v in attrs}
        if tag == "meta" and a.get("property", a.get("name", "")).lower() in ("og:title", "twitter:title") and not self.og_title:
            self.og_title = a.get("content", "")
        if tag in _VOID:
            if tag in ("br", "hr"):
                self._flush()
            return
        if tag in _BLOCK:
            self._flush()
        hidden = tag in _SKIP or "hidden" in a or a.get("aria-hidden", "").lower() == "true" or bool(re.search(r"display\s*:\s*none", a.get("style", ""), re.I))
        where = "article" if tag == "article" or a.get("itemprop", "").lower() == "articlebody" else "main" if tag == "main" or a.get("role", "").lower() == "main" else ""
        self.stack.append((tag, hidden, where))
        if tag == "title":
            self._in_title = True

    def handle_endtag(self, tag):
        if tag in _BLOCK:
            self._flush()
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                break
        if tag == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._in_title:
            self.title += data
            return
        if any(h for _t, h, _w in self.stack):
            return
        self.buf.append(data)

    def _flush(self):
        text = re.sub(r"\s+", " ", " ".join(self.buf)).strip()
        self.buf = []
        if not text:
            return
        wheres = {w for _t, _h, w in self.stack if w}
        where = "article" if "article" in wheres else "main" if "main" in wheres else ""
        head = any(t in _HEAD for t, _h, _w in self.stack)
        self.paras.append((text, where, head))

    def close(self):
        super().close()
        self._flush()


def _clean(s: str) -> str:
    s = re.sub(r"\[\[|\]\]|[\x00-\x08\x0b-\x1f\x7f]", " ", s)               # niente [[comandi]] ne' caratteri di controllo (e' testo di altri)
    return re.sub(r"\s+", " ", s).strip()


def _keep(paras: list[tuple[str, str, bool]]) -> list[str]:
    out: list[str] = []
    for text, _w, head in paras:
        t = _clean(text)
        if head:
            if 3 <= len(t) <= 160 and not _JUNK.search(t):
                out.append(t if t.endswith((".", "!", "?", ":", "…")) else t + ".")
            continue
        if len(t) < 40 or (len(t) < 200 and _JUNK.search(t)):
            continue
        if out and out[-1] == t:
            continue
        out.append(t)
    while out and len(out[-1]) < 60 and not out[-1].endswith((".", "!", "?", "…")):
        out.pop()                                                         # (in coda: firme, didascalie)
    return out


def article_from_html(raw: str) -> tuple[str, list[str]]:
    """(titolo, paragrafi) dell'articolo di una pagina: prima quello dentro <article>, poi <main>, poi tutta la pagina."""
    p = _Text()
    try:
        p.feed(raw)
        p.close()
    except Exception:                                                     # noqa: BLE001  (HTML rotto: si tiene quello letto fin li')
        pass
    best: list[str] = []
    for where in ("article", "main", None):
        got = _keep([x for x in p.paras if where is None or x[1] == where])
        if sum(len(x) for x in got) >= MIN_ARTICLE:
            best = got
            break
        if len(" ".join(got)) > len(" ".join(best)):
            best = got
    title = _clean(p.og_title) or _clean(p.title)
    if len(title) > 70:
        title = re.split(r"\s+[|\-–—·]\s+", title)[0]                      # «Titolo - Il Sito»: il sito via
    first_head = next((t for t, _w, h in p.paras if h), "")
    return (title or _clean(first_head))[:160], best


# ------------------------------------------------------------------------------- i libri EPUB
class BookError(Exception):
    """Il libro non si puo' leggere (rotto, protetto, troppo grande): il messaggio e' gia' da dire."""


def _broken() -> str:
    return i18n.pick("Il libro sembra rovinato: non riesco ad aprirlo.", "The book seems damaged: I can't open it.")


EPUB_MAX_FILES, EPUB_MAX_FILE, EPUB_MAX_TOTAL = 2000, 5_000_000, 30_000_000


def _read_capped(z: zipfile.ZipFile, name: str, cap: int) -> bytes:
    """Legge al massimo `cap` byte VERI (decompressi), non quelli dichiarati nell'archivio."""
    with z.open(name) as f:
        data = f.read(cap + 1)
    if len(data) > cap:
        raise BookError(i18n.pick("Il libro è troppo grande per leggerlo.", "The book is too big to read."))
    return data


def _xml(data: bytes) -> ET.Element:
    if b"<!DOCTYPE" in data[:4096].upper() or b"<!ENTITY" in data.upper():
        raise BookError(i18n.pick("Il libro ha un formato che non leggo.", "The book is in a format I can't read."))             # (niente DTD ne' entita' nei file di servizio)
    try:
        return ET.fromstring(data)
    except ET.ParseError as e:
        raise BookError(_broken()) from e


def _local(tag) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def book_from_epub(path: str) -> tuple[str, list[str]]:
    """(titolo, paragrafi) di un EPUB, nell'ordine dei capitoli. Rifiuta i libri con i capitoli cifrati (DRM)."""
    try:
        z = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError) as e:
        raise BookError(_broken()) from e
    with z:
        names = set(z.namelist())
        if "META-INF/container.xml" not in names:
            raise BookError(_broken())
        cont = _xml(_read_capped(z, "META-INF/container.xml", 200_000))
        opf_path = next((el.get("full-path") for el in cont.iter() if _local(el.tag) == "rootfile" and el.get("full-path")), None)
        if not opf_path or opf_path not in names:
            raise BookError(_broken())
        opf = _xml(_read_capped(z, opf_path, 2_000_000))
        base = posixpath.dirname(opf_path)
        title = next(((el.text or "").strip() for el in opf.iter() if _local(el.tag) == "title" and (el.text or "").strip()), "")
        manifest = {el.get("id"): (el.get("href") or "", (el.get("media-type") or "").lower()) for el in opf.iter() if _local(el.tag) == "item" and el.get("id")}
        spine = [el.get("idref") for el in opf.iter() if _local(el.tag) == "itemref" and el.get("idref") and el.get("linear", "yes") != "no"]
        docs: list[str] = []
        for idref in spine[:EPUB_MAX_FILES]:
            href, typ = manifest.get(idref, ("", ""))
            if not href or ("html" not in typ and not href.lower().endswith((".xhtml", ".html", ".htm"))):
                continue
            docs.append(posixpath.normpath(posixpath.join(base, unquote(href.split("#")[0]))))
        enc: set[str] = set()
        if "META-INF/encryption.xml" in names:                          # (ci sono anche nei libri senza DRM, per i caratteri: conta solo se tocca i capitoli)
            for el in _xml(_read_capped(z, "META-INF/encryption.xml", 1_000_000)).iter():
                if _local(el.tag) == "CipherReference" and el.get("URI"):
                    enc.add(posixpath.normpath(unquote(el.get("URI"))))
        if any(d in enc for d in docs):
            raise BookError(i18n.pick("Questo libro è protetto (DRM): non posso leggerlo.", "This book is protected (DRM): I can't read it."))
        paras: list[str] = []
        total = 0
        for d in docs:
            if d not in names:
                continue
            data = _read_capped(z, d, EPUB_MAX_FILE)
            total += len(data)
            if total > EPUB_MAX_TOTAL:
                break
            p = _Text()
            try:
                p.feed(data.decode("utf-8", errors="replace"))
                p.close()
            except Exception:                                              # noqa: BLE001
                continue
            for text, _w, head in p.paras:
                t = _clean(text)
                if not t:
                    continue
                if head and not t.endswith((".", "!", "?", ":", "…")):
                    t += "."
                paras.append(t)
    return _clean(title)[:160], paras


# ------------------------------------------------------------------------------- i blocchi
_SENT = re.compile(r"(?:(?<=[.!?…])|(?<=[.!?…][»\"”’)]))\s+(?=[«\"“(]?[A-ZÀ-ÖØ-Ý0-9])")       # (le virgolette che chiudono restano con la loro frase)


_ABBR = re.compile(r"(?:\b(?i:sig|sigg|sig\.ra|dott|dott\.ssa|prof|prof\.ssa|avv|geom|pag|pagg|vol|nn?|ca|cfr|p\.es|mr|mrs|ms|dr|st|"
                   r"vs|jr|sr|inc|ltd|gen|lt|mons|sen)|\b[A-Z])\.$")      # «il sig. Rossi», «J. R. R. Tolkien»: non e' la fine della frase


def sentences(par: str, cap: int = 320) -> list[str]:
    """Le frasi di un paragrafo; una frase lunghissima si spezza alle virgole (la voce non regge 600 caratteri di fila)."""
    out: list[str] = []
    pieces: list[str] = []
    for p in _SENT.split(par):
        if pieces and _ABBR.search(pieces[-1]):
            pieces[-1] += " " + p
        else:
            pieces.append(p)
    for s in pieces:
        s = strip_emoji(s)                                                     # (come la dice la voce: cosi' la frase interrotta si ritrova uguale)
        while len(s) > cap:
            cut = max(s.rfind("; ", 0, cap), s.rfind(", ", 0, cap), s.rfind(": ", 0, cap))
            if cut < cap // 3:
                cut = s.rfind(" ", 0, cap)
            if cut <= 0:
                break
            out.append(s[:cut + 1].strip())
            s = s[cut + 1:].strip()
        if s:
            out.append(s)
    return out


def blocks(paras: list[str], size: int = BLOCK_CHARS) -> list[list[str]]:
    """Blocchi di frasi intere (un paragrafo non si spezza se non serve): l'unita' con cui Aria legge, si ferma e riprende."""
    out: list[list[str]] = []
    cur: list[str] = []
    n = 0
    for p in paras:
        for s in sentences(p):
            if cur and n + len(s) > size:
                out.append(cur)
                cur, n = [], 0
            cur.append(s)
            n += len(s) + 1
        if n >= size * 0.6:
            out.append(cur)
            cur, n = [], 0
    if cur:
        out.append(cur)
    return out


def anchor_of(sentence: str) -> str:
    """Un'impronta corta della frase (per ritrovare il punto in una pagina che nel frattempo e' cambiata): nel file c'e' questa, mai il testo."""
    import hashlib
    return hashlib.sha256(" ".join(sentence.split()).encode("utf-8")).hexdigest()[:16]


def find_anchor(bl: list[list[str]], anchor: str, near: int = 0) -> tuple[int, int] | None:
    """Il punto (pezzo, frase) con quell'impronta; se ce ne sono piu' d'uno, il piu' vicino al pezzo `near`."""
    hits = [(b, j) for b, block in enumerate(bl) for j, s in enumerate(block) if anchor_of(s) == anchor]
    return min(hits, key=lambda h: abs(h[0] - near)) if hits else None


def minutes(bl: list[list[str]], start: int = 0) -> int:
    chars = sum(len(s) + 1 for b in bl[start:] for s in b)
    return max(1, round(chars / CHARS_PER_MIN))
