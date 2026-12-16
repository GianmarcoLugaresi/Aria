"""Memoria a lungo termine, un po' come quella di una persona.

  profilo   le cose certe: come ti chiami, dove abiti. Le scrive solo quello che DICI TU (mai il modello: i modelli piccoli inventano).
  fatti     cose che hai detto (gusti, famiglia, lavoro, salute...), ognuna con un'IMPORTANZA da 1 a 5:
            quelle importanti (4-5) restano per sempre, quelle futili (1-2) si sfumano dopo qualche settimana se non tornano utili.
  impegni   fatti con una data ("domani ho un esame"): si ricordano nei giorni intorno alla data, cosi' Aria puo' chiedere "com'e' andata?".
  detto     le frasi dette dall'utente (solo le sue parole, mai quelle del modello), con la data: per «quando ti ho parlato di…?» (MEMO-04)
            e per riprendere un discorso di giorni fa (CONV-11). Si tengono per un anno.
  posti     dove ha messo le cose («ho messo le chiavi nel cassetto»): vale l'ultima volta che l'ha detto (MEMO-01).
  date      compleanni (giorno e mese; il prossimo si calcola quando serve) (MEMO-02).
SQLite + FTS5. Un fatto uguale non si duplica ma si rafforza.

Modalita' privata (MEMO-06): con l'interruttore acceso NIENTE viene scritto (nemmeno «usato l'ultima volta»): il file resta identico byte per byte.
Si puo' solo dimenticare (cancellare e' sempre permesso) e spegnere l'interruttore.
"""
from __future__ import annotations

import datetime as dt
import math
import re
import sqlite3
import time

from . import i18n
from .textutil import normalize

DAY = 86400.0
PROFILE_LABELS = {"name": "nome", "city": "città"}
PRIVATE_KEY = "_private"
SAID_KEEP_DAYS = 365
ME = "_me"                                                                  # il compleanno dell'utente
PARKING = "_parcheggio"                                                     # «ho parcheggiato in via Roma»: la macchina, anche se non lo dice

_ART = {"il", "lo", "la", "l", "i", "gli", "le", "un", "uno", "una", "mio", "mia", "miei", "mie", "tuo", "tua", "tuoi", "tue", "nostro", "nostra", "nostri", "nostre",
        "quel", "quello", "quella", "quei", "quegli", "quelle", "questo", "questa", "questi", "queste", "di", "del", "della", "dello", "dei", "degli", "delle", "dell",
        "the", "my", "a", "an", "your", "our", "this", "that", "these", "those", "of"}
_STOP = _ART | {"che", "chi", "cosa", "come", "quando", "dove", "perche", "non", "per", "con", "su", "sul", "sulla", "nel", "nella", "in", "a", "al", "alla", "da", "dal",
                "ho", "hai", "ha", "abbiamo", "avevo", "avevi", "sono", "sei", "era", "ero", "mi", "ti", "ci", "si", "me", "te", "lui", "lei", "noi", "voi", "loro", "e",
                "ed", "o", "ma", "anche", "poi", "gia", "piu", "molto", "tanto", "detto", "parlato", "raccontato", "tutto", "quello", "quella", "questo", "qualcosa",
                "sulle", "sugli", "sui", "sullo", "sull", "nello", "nei", "negli", "nelle", "nell", "agli", "alle", "allo", "ai", "all", "dai", "dagli", "dalle",
                "dallo", "dalla", "dall", "col", "coi", "tra", "fra",
                "and", "or", "but", "to", "in", "on", "at", "for", "with", "about", "from", "i", "you", "he", "she", "we", "they", "it", "is", "was", "were", "are", "have",
                "had", "has", "did", "do", "told", "said", "talked", "what", "when", "where", "why", "how", "me", "him", "her", "them", "us", "not", "just", "very", "so"}


def _stem(w: str) -> str:
    """«chiavi»/«chiave» -> «chiav», «keys» -> «key», «glasses» -> «glass»: lo stesso oggetto detto al singolare o al plurale."""
    if len(w) > 4 and (w.endswith("sses") or (w.endswith("es") and w[-3] in "xzh")):
        w = w[:-2]
    elif len(w) >= 4 and w.endswith("s") and not w.endswith("ss"):
        w = w[:-1]
    if len(w) >= 4 and w[-1] in "aeio":
        w = w[:-1]
    return w


def item_key(text: str) -> str:
    """La chiave di una cosa: senza articoli e possessivi, parole al «singolare» (vedi _stem). «le mie chiavi» e «la chiave» -> «chiav»."""
    return " ".join(_stem(w) for w in normalize(text).split() if w not in _ART)


def content_words(text: str) -> list[str]:
    """Le parole che contano in una frase (per cercare tra le cose dette): niente articoli, preposizioni, ausiliari."""
    out = []
    for w in normalize(text).split():
        if len(w) >= 3 and w not in _STOP and not w.isdigit() and w not in out:
            out.append(w)
    return out


def next_occurrence(month: int, day: int, today: dt.date) -> dt.date:
    """Il prossimo 12 marzo (oggi compreso). Il 29 febbraio, negli anni che non ce l'hanno, si festeggia il 28."""
    for y in (today.year, today.year + 1, today.year + 2):
        d = day
        if month == 2 and day == 29 and not (y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)):
            d = 28
        try:
            cand = dt.date(y, month, d)
        except ValueError:
            return today
        if cand >= today:
            return cand
    return today


_FIRST = {"i'm": ("you're", "they're"), "i’m": ("you're", "they're"), "i've": ("you've", "they've"), "i'll": ("you'll", "they'll"), "i'd": ("you'd", "they'd"), "i": ("you", "they"),
          "me": ("you", "them"), "my": ("your", "their"), "mine": ("yours", "theirs"), "myself": ("yourself", "themselves"), "am": ("are", "are")}
_FIRST_RX = re.compile(r"\b(i['’]m|i['’]ve|i['’]ll|i['’]d|i|me|my|mine|myself)\b", re.I)
_THIRD_YOU = ((r"^is\b", "you're"), (r"^has\b", "you have"), (r"^works\b", "you work"), (r"^studies\b", "you study"), (r"^loves\b", "you love"), (r"^likes\b", "you like"),
              (r"^hates\b", "you hate"), (r"^dislikes\b", "you dislike"), (r"^adores\b", "you adore"), (r"^eats\b", "you eat"), (r"^can't stand\b", "you can't stand"),
              (r"^allergic\b", "you're allergic"), (r"^doesn't\b", "you don't"), (r"^(?=had|argued|broke|lost)", "you "))


def _says_i(text: str) -> bool:
    return bool(_FIRST_RX.search(text))


def person(fact: str, who: str = "you") -> str:
    """Un fatto sull'utente detto bene in inglese: «my dog is called Max» -> «your dog is called Max» (who='you') / «their dog…» (who='they');
    «Is vegetarian» -> «you're vegetarian». Per i fatti scritti dall'utente stesso (prima persona) e per quelli che Aria ricava (terza persona senza soggetto)."""
    idx = 0 if who == "you" else 1
    f = re.sub(r"\s*\((?:said|told) on [^)]*\)", "", fact.strip()) if who == "you" else fact.strip()
    if _says_i(f):
        out = _FIRST_RX.sub(lambda m: _FIRST[m.group(1).lower().replace("’", "'")][idx], f)
        out = re.sub(r"\b(you|they) am\b", r"\1 are", out, flags=re.I)
        out = re.sub(r"\b(you|they) was\b", r"\1 were", out, flags=re.I)
        return out[:1].lower() + out[1:]
    if who != "you":
        return f
    low = f[:1].lower() + f[1:]
    for rx, rep in _THIRD_YOU:
        if re.match(rx, low, re.I):
            return re.sub(r"\btheir\b", "your", re.sub(rx, rep, low, count=1, flags=re.I), flags=re.I)
    return re.sub(r"\btheir\b", "your", low, flags=re.I)


class Memory:
    def __init__(self, path: str = ":memory:"):
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.executescript(
            """
            CREATE TABLE IF NOT EXISTS facts(id INTEGER PRIMARY KEY, text TEXT NOT NULL, norm TEXT UNIQUE, created REAL, used REAL);
            CREATE VIRTUAL TABLE IF NOT EXISTS facts_fts USING fts5(text, tokenize='unicode61 remove_diacritics 2');
            CREATE TABLE IF NOT EXISTS sessions(id INTEGER PRIMARY KEY, started REAL, summary TEXT);
            CREATE TABLE IF NOT EXISTS profile(key TEXT PRIMARY KEY, value TEXT NOT NULL, updated REAL);
            CREATE TABLE IF NOT EXISTS said(id INTEGER PRIMARY KEY, ts REAL NOT NULL, text TEXT NOT NULL);
            CREATE VIRTUAL TABLE IF NOT EXISTS said_fts USING fts5(text, tokenize='unicode61 remove_diacritics 2');
            CREATE TABLE IF NOT EXISTS places(norm TEXT PRIMARY KEY, item TEXT NOT NULL, place TEXT NOT NULL, verb TEXT, ts REAL);
            CREATE TABLE IF NOT EXISTS dates(norm TEXT PRIMARY KEY, who TEXT NOT NULL, month INTEGER NOT NULL, day INTEGER NOT NULL, year INTEGER,
                                             kind TEXT DEFAULT 'compleanno', ts REAL);
            CREATE TABLE IF NOT EXISTS opinions(norm TEXT PRIMARY KEY, a TEXT NOT NULL, b TEXT NOT NULL, pick TEXT NOT NULL, ts REAL);
            """
        )
        cols = {r[1] for r in self.db.execute("PRAGMA table_info(facts)")}          # database di versioni precedenti: aggiunge le colonne nuove
        for col, ddl in (("importance", "INTEGER DEFAULT 3"), ("due", "REAL"), ("kind", "TEXT DEFAULT 'fatto'"), ("followed", "INTEGER DEFAULT 0")):
            if col not in cols:
                self.db.execute(f"ALTER TABLE facts ADD COLUMN {col} {ddl}")
        self.db.commit()
        r = self.db.execute("SELECT value FROM profile WHERE key=?", (PRIVATE_KEY,)).fetchone()
        self._priv: tuple[float, bool] = (time.monotonic(), bool(r and r[0] == "1"))   # subito giusto: il filtro dei log lo legge da qui fin dall'avvio

    # -- modalita' privata (MEMO-06)
    @property
    def private(self) -> bool:
        """Interruttore della modalita' privata. Riletto dal file ogni 2 secondi al massimo (lo puo' cambiare anche la pagina delle Impostazioni)."""
        now = time.monotonic()
        if now - self._priv[0] > 2.0:
            r = self.db.execute("SELECT value FROM profile WHERE key=?", (PRIVATE_KEY,)).fetchone()
            self._priv = (now, bool(r and r[0] == "1"))
        return self._priv[1]

    def set_private(self, on: bool) -> None:
        if on:
            self.db.execute("INSERT INTO profile(key,value,updated) VALUES(?,?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated=excluded.updated",
                            (PRIVATE_KEY, "1", time.time()))
        else:
            self.db.execute("DELETE FROM profile WHERE key=?", (PRIVATE_KEY,))
        self.db.commit()
        self._priv = (time.monotonic(), bool(on))

    # -- profilo (cose certe)
    def set_profile(self, key: str, value: str) -> None:
        if self.private:                                                       # modalita' privata: non si scrive niente
            return
        value = re.sub(r"\s+", " ", value or "").strip()
        if value:
            self.db.execute("INSERT INTO profile(key,value,updated) VALUES(?,?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated=excluded.updated",
                            (key, value, time.time()))
            self.db.commit()

    def get_profile(self, key: str) -> str | None:
        r = self.db.execute("SELECT value FROM profile WHERE key=?", (key,)).fetchone()
        return r[0] if r else None

    def del_profile(self, key: str) -> bool:
        n = self.db.execute("DELETE FROM profile WHERE key=?", (key,)).rowcount
        self.db.commit()
        return n > 0

    def profile(self) -> dict[str, str]:
        return {k: v for k, v in self.db.execute("SELECT key,value FROM profile WHERE key NOT LIKE '\\_%' ESCAPE '\\'")}

    def times_asked(self, what: str) -> tuple[int, float]:
        """Quante volte Aria ha gia' chiesto 'name'/'city' e quando l'ultima (per non diventare insistente)."""
        v = self.get_profile("_asked_" + what)
        if not v:
            return 0, 0.0
        n, _, ts = v.partition("|")
        return int(n), float(ts or 0)

    def mark_asked(self, what: str, count: int | None = None) -> None:
        n, _ = self.times_asked(what)
        self.set_profile("_asked_" + what, f"{n + 1 if count is None else count}|{time.time()}")

    # -- fatti
    def add_fact(self, text: str, importance: int = 3, due: float | None = None, kind: str = "fatto") -> int | None:
        """Aggiunge un fatto. Se c'e' gia' non lo duplica: lo rafforza (importanza piu' alta, ricordato adesso) e restituisce None."""
        text = re.sub(r"\s+", " ", text).strip().rstrip(".")
        if len(text) < 4 or self.private:
            return None
        importance = max(1, min(5, int(importance)))
        norm = normalize(text)
        now = time.time()
        row = self.db.execute("SELECT id, importance FROM facts WHERE norm=?", (norm,)).fetchone()
        if row:
            self.db.execute("UPDATE facts SET used=?, importance=? WHERE id=?", (now, max(row[1] or 3, importance), row[0]))
            self.db.commit()
            return None
        cur = self.db.execute("INSERT INTO facts(text,norm,created,used,importance,due,kind) VALUES(?,?,?,?,?,?,?)",
                              (text, norm, now, now, importance, due, kind))
        self.db.execute("INSERT INTO facts_fts(rowid,text) VALUES(?,?)", (cur.lastrowid, text))
        self.db.commit()
        return cur.lastrowid

    def forget(self, keyword: str) -> int:
        """Dimentica i fatti che contengono la parola e, se la parola riguarda il nome o la citta', anche il profilo."""
        key = normalize(keyword)
        key = re.sub(r"^(?:(?:tutto\s+)?quello|cio|quel|le cose|la cosa)\s+che\s+ti\s+(?:ho|avevo)\s+(?:detto|raccontato)\s+(?:a proposito\s+)?"
                     r"(?:(?:su|sul|sulla|sullo|sull|sui|sugli|sulle|di|del|della|dello|dell|dei|degli|delle|riguardo\s+a(?:l|lla)?)\b)?\s*", "", key)
        key = re.sub(r"^(?:what|everything|anything|the things?)\s+i\s+(?:told you|said|mentioned)\s+(?:about|of|regarding)?\s*", "", key)   # «…sulle noci» -> «noci»
        if not key:
            return 0
        m = re.match(r"^(?:dove|where)\s+(?:ho|avevo|abbiamo|i|i ve|did i)\s+(?P<v>messo|lasciato|nascosto|riposto|appoggiato|posato|infilato|sistemato|parcheggiato|"
                     r"put|left|hid|stored|parked)\b\s*(?P<what>.*)$", key)
        if m:                                                                  # «dimentica dove ho messo le chiavi»: solo quel posto (non la citta'!)
            k = item_key(m.group("what")) or (PARKING if m.group("v") in ("parcheggiato", "parked") else "")
            rows = [n for n, it in self.db.execute("SELECT norm,item FROM places").fetchall() if k and (n == k or (it and item_key(it) == k))]
            for n in rows:
                self.db.execute("DELETE FROM places WHERE norm=?", (n,))
            self.db.commit()
            return len(rows)
        gone = 0
        words = set(key.split())
        if words & {"nome", "chiamo", "chiamarmi", "chiami"} and self.del_profile("name"):
            gone += 1
        if words & {"citta", "abito", "abita", "vivo", "casa", "dove"} and self.del_profile("city"):
            gone += 1
        for k in ("name", "city"):                                   # "dimentica che mi chiamo Luca": il valore detto corrisponde
            v = self.get_profile(k)
            if v and normalize(v) in key:
                self.del_profile(k)
                gone += 1
        rows = self.db.execute("SELECT id,norm FROM facts").fetchall()
        ids = [i for i, n in rows if key in n]
        for i in ids:
            self.db.execute("DELETE FROM facts WHERE id=?", (i,))
            self.db.execute("DELETE FROM facts_fts WHERE rowid=?", (i,))
        words = content_words(key) or [w for w in key.split() if w not in _ART]   # parole intere: «dimentica Eva» non tocca «aveva», «il tè» non tocca «il telefono»

        def mentions(text: str) -> bool:
            padded_t = f" {normalize(text)} "
            return bool(words) and all(f" {w} " in padded_t for w in words)
        said = [i for i, t in self.db.execute("SELECT id,text FROM said").fetchall() if mentions(t)]     # anche le frasi dette che ne parlano
        for i in said:
            self.db.execute("DELETE FROM said WHERE id=?", (i,))
            self.db.execute("DELETE FROM said_fts WHERE rowid=?", (i,))
        ik, padded = item_key(key), f" {key} "
        places = [n for n, item, place in self.db.execute("SELECT norm,item,place FROM places").fetchall()
                  if (ik and (ik == n or ik == item_key(item))) or mentions(f"{item} {place}")]
        for n in places:
            self.db.execute("DELETE FROM places WHERE norm=?", (n,))
        dates = [n for n, who in self.db.execute("SELECT norm,who FROM dates").fetchall()
                 if n != ME and f" {n} " in padded or (n == ME and re.search(r"\b(?:mio compleanno|my birthday|sono nat[oa]|i was born)\b", key))]
        for n in dates:
            self.db.execute("DELETE FROM dates WHERE norm=?", (n,))
        ops = [n for n, a, b in self.db.execute("SELECT norm,a,b FROM opinions").fetchall() if mentions(f"{a} {b}")]       # i pareri su quelle cose (CONV-09)
        for n in ops:
            self.db.execute("DELETE FROM opinions WHERE norm=?", (n,))
        self.db.commit()
        return gone + len(ids) + len(said) + len(places) + len(dates) + len(ops)

    def all_facts(self) -> list[str]:
        return [r[0] for r in self.db.execute("SELECT text FROM facts ORDER BY created")]

    @staticmethod
    def _fades(importance: int, created: float, now: float, matched: bool) -> bool:
        """Le cose futili si sfumano: importanza 1-2 dopo 6 settimane, 3 dopo 6 mesi, 4-5 mai. Se tornano in un discorso, restano."""
        age_d = (now - created) / DAY
        return not matched and ((importance <= 2 and age_d > 42) or (importance == 3 and age_d > 180))

    def relevant(self, query: str | None, k: int = 6, now: float | None = None) -> list[str]:
        """I fatti da tenere a mente adesso: contano pertinenza alla frase, importanza e freschezza; i futili vecchi non ci sono."""
        now = now or time.time()
        matched: set[int] = set()
        words = [w for w in normalize(query or "").split() if len(w) >= 3]
        if words:
            q = " OR ".join(f'"{w}"' for w in words[:12])
            try:
                matched = {r[0] for r in self.db.execute("SELECT rowid FROM facts_fts WHERE facts_fts MATCH ? LIMIT 50", (q,))}
            except sqlite3.OperationalError:
                matched = set()
        scored = []
        for i, text, imp, created, used in self.db.execute("SELECT id,text,COALESCE(importance,3),created,used FROM facts WHERE COALESCE(kind,'fatto')='fatto'"):
            m = i in matched
            if self._fades(imp, created or now, now, m):
                continue
            fresh = math.exp(-((now - (used or created or now)) / DAY) / 30.0)
            scored.append((imp + (3.0 if m else 0.0) + 1.5 * fresh, i, text))
        scored.sort(key=lambda x: -x[0])
        out = scored[:k]
        if not self.private:                                                   # (in modalita' privata nemmeno «ricordato adesso»)
            for _, i, _ in out:
                self.db.execute("UPDATE facts SET used=? WHERE id=?", (now, i))
            self.db.commit()
        return [t for _, _, t in out]

    def upcoming(self, now: float | None = None) -> list[tuple[str, int]]:
        """Impegni vicini: [(testo, giorni)] con giorni < 0 se sono gia' passati (da ieri a 3 giorni fa), 0 oggi, 1 domani, 2 dopodomani."""
        now = now or time.time()
        today = dt.datetime.fromtimestamp(now).date()
        out = []
        for text, due in self.db.execute("SELECT text,due FROM facts WHERE kind='evento' AND due IS NOT NULL ORDER BY due"):
            days = (dt.datetime.fromtimestamp(due).date() - today).days
            if -3 <= days <= 2:
                out.append((text, days))
        return out

    def pending_followups(self, now: float | None = None) -> list[tuple[int, str, int]]:
        """Impegni passati da ieri a 3 giorni fa di cui Aria non ha ancora chiesto com'e' andata: [(id, testo, giorni)] con giorni < 0, i piu' recenti prima."""
        now = now or time.time()
        today = dt.datetime.fromtimestamp(now).date()
        out = []
        for i, text, due in self.db.execute("SELECT id,text,due FROM facts WHERE kind='evento' AND due IS NOT NULL AND COALESCE(followed,0)=0 ORDER BY due DESC"):
            days = (dt.datetime.fromtimestamp(due).date() - today).days
            if -3 <= days <= -1:
                out.append((i, text, days))
        return out

    def mark_followed(self, fact_id: int) -> None:
        if self.private:
            return
        self.db.execute("UPDATE facts SET followed=1 WHERE id=?", (fact_id,))
        self.db.commit()

    # -- le frasi dette dall'utente (MEMO-04, CONV-11): solo parole sue, con la data
    def add_said(self, text: str, now: float | None = None, keep_days: int = SAID_KEEP_DAYS) -> bool:
        text = re.sub(r"\s+", " ", text or "").strip()
        if self.private or len(text) < 8:
            return False
        ts = now or time.time()
        cur = self.db.execute("INSERT INTO said(ts,text) VALUES(?,?)", (ts, text[:600]))
        self.db.execute("INSERT INTO said_fts(rowid,text) VALUES(?,?)", (cur.lastrowid, text[:600]))
        old = [r[0] for r in self.db.execute("SELECT id FROM said WHERE ts < ?", (ts - keep_days * DAY,))]
        for i in old:                                                          # piu' vecchie di un anno: via
            self.db.execute("DELETE FROM said WHERE id=?", (i,))
            self.db.execute("DELETE FROM said_fts WHERE rowid=?", (i,))
        self.db.commit()
        return True

    @staticmethod
    def _fts_terms(query: str) -> list[str]:
        """Le parole della domanda come termini di ricerca: i nomi propri esatti, le altre «per radice» («viaggio» trova anche «viaggi»)."""
        terms = []
        raw_words = re.findall(r"[A-Za-zÀ-ÿ']+", query or "")
        proper = {normalize(w) for i, w in enumerate(raw_words) if w[:1].isupper() and i > 0}
        for w in content_words(query):
            if w in proper or len(w) < 5:
                terms.append(f'"{w}"')
            else:
                terms.append(f'"{w[:-1] if w[-1] in "aeiou" else w}"*')
        return terms[:8]

    def _said_match(self, terms: list[str], joiner: str, limit: int = 40) -> list[tuple[int, float, str]]:
        if not terms:
            return []
        try:
            rows = self.db.execute("SELECT rowid FROM said_fts WHERE said_fts MATCH ? ORDER BY bm25(said_fts) LIMIT ?", (f" {joiner} ".join(terms), limit)).fetchall()
        except sqlite3.OperationalError:
            return []
        out = []
        for (rid,) in rows:
            r = self.db.execute("SELECT ts,text FROM said WHERE id=?", (rid,)).fetchone()
            if r:
                out.append((rid, r[0], r[1]))
        return out

    def search_said(self, query: str, k: int = 3, before: float | None = None) -> list[tuple[float, str]]:
        """Le frasi dette che parlano di quella cosa (tutte le parole, se no almeno una), le piu' recenti prima: [(quando, frase)]."""
        terms = self._fts_terms(query)
        hits = self._said_match(terms, "AND") or (self._said_match(terms, "OR") if len(terms) > 1 else [])
        if before is not None:
            hits = [h for h in hits if h[1] < before]
        hits = hits[:12]
        hits.sort(key=lambda h: -h[1])
        return [(ts, text) for _, ts, text in hits[:k]]

    def said_between(self, start: float, end: float, k: int = 3) -> list[tuple[float, str]]:
        """Cosa ha detto tra due momenti (es. ieri): le frasi piu' lunghe, nell'ordine in cui le ha dette."""
        rows = self.db.execute("SELECT ts,text FROM said WHERE ts >= ? AND ts < ? ORDER BY ts", (start, end)).fetchall()
        best = sorted(rows, key=lambda r: -len(r[1]))[:k]
        return sorted(best, key=lambda r: r[0])

    def said_count(self) -> int:
        return self.db.execute("SELECT COUNT(*) FROM said").fetchone()[0]

    def clear_said(self) -> int:
        n = self.said_count()
        self.db.execute("DELETE FROM said")
        self.db.execute("DELETE FROM said_fts")
        self.db.commit()
        return n

    def callback(self, query: str, now: float | None = None, min_age: float = 6 * 3600, max_age: float = 60 * DAY) -> tuple[float, str] | None:
        """CONV-11: una cosa detta giorni fa che c'entra con quello che dice adesso (almeno due parole in comune, o un nome proprio),
        per un «prima mi dicevi che…». Le frasi quasi uguali a quella di adesso non contano (non e' un richiamo, e' la stessa cosa)."""
        now = now or time.time()
        words = set(content_words(query))
        if len(words) < 2:
            return None
        proper = {normalize(w) for i, w in enumerate(re.findall(r"[A-Za-zÀ-ÿ']+", query)) if w[:1].isupper() and i > 0}
        best = None
        for _, ts, text in self._said_match(self._fts_terms(query), "OR", limit=60):
            if not (now - max_age <= ts <= now - min_age):
                continue
            theirs = set(content_words(text))
            stems_q, stems_t = {_stem(w) for w in words}, {_stem(w) for w in theirs}
            common = stems_q & stems_t
            if not common or len(common) >= 0.8 * max(len(stems_q), 1):
                continue
            score = len(common) + (2 if proper & theirs else 0)
            if score < 2:
                continue
            if best is None or score > best[0] or (score == best[0] and ts > best[1]):
                best = (score, ts, text)
        return (best[1], best[2]) if best else None

    # -- dove ha messo le cose (MEMO-01): vale l'ultima volta
    def set_place(self, item: str, place: str, verb: str = "", now: float | None = None, key: str | None = None) -> bool:
        k = key or item_key(item)
        place = re.sub(r"\s+", " ", place or "").strip(" .,;")
        if self.private or not k or not place:
            return False
        self.db.execute("INSERT INTO places(norm,item,place,verb,ts) VALUES(?,?,?,?,?) ON CONFLICT(norm) DO UPDATE SET item=excluded.item, place=excluded.place, "
                        "verb=excluded.verb, ts=excluded.ts", (k, (item or "").strip(), place, verb, now or time.time()))
        self.db.commit()
        return True

    def find_place(self, item: str, key: str | None = None) -> tuple[str, str, str, float] | None:
        """(cosa, dove, verbo, quando) o None. Prima la cosa esatta, poi una che la contiene («gli occhiali» -> «gli occhiali da sole»): la piu' recente."""
        k = key or item_key(item)
        if not k:
            return None
        rows = self.db.execute("SELECT norm,item,place,verb,ts FROM places ORDER BY ts DESC").fetchall()
        for n, it, pl, vb, ts in rows:
            if k == n or (it and k == item_key(it)):
                return it, pl, vb or "", ts
        kw = set(k.split())
        for n, it, pl, vb, ts in rows:
            other = set((item_key(it) if it else n).split())
            if other and (kw <= other or other <= kw):
                return it, pl, vb or "", ts
        return None

    def places(self) -> list[tuple[str, str, str, float]]:
        return [(it, pl, vb or "", ts) for it, pl, vb, ts in self.db.execute("SELECT item,place,verb,ts FROM places ORDER BY ts DESC")]

    def place_keys(self) -> set[str]:
        return {n for (n,) in self.db.execute("SELECT norm FROM places")} | {item_key(it) for (it,) in self.db.execute("SELECT item FROM places") if it}

    # -- compleanni (MEMO-02)
    @staticmethod
    def who_key(who: str) -> str:
        return ME if who == ME else " ".join(w for w in normalize(who).split() if w not in _ART)

    def set_date(self, who: str, month: int, day: int, year: int | None = None, kind: str = "compleanno", now: float | None = None) -> bool:
        k = self.who_key(who)
        if self.private or not k or not (1 <= int(month) <= 12 and 1 <= int(day) <= 31):
            return False
        self.db.execute("INSERT INTO dates(norm,who,month,day,year,kind,ts) VALUES(?,?,?,?,?,?,?) ON CONFLICT(norm) DO UPDATE SET who=excluded.who, month=excluded.month, "
                        "day=excluded.day, year=excluded.year, kind=excluded.kind, ts=excluded.ts", (k, who.strip(), int(month), int(day), year, kind, now or time.time()))
        self.db.commit()
        return True

    def find_date(self, who: str) -> tuple[str, int, int, int | None] | None:
        k = self.who_key(who)
        if not k:
            return None
        r = self.db.execute("SELECT who,month,day,year FROM dates WHERE norm=?", (k,)).fetchone()
        if r:
            return r[0], r[1], r[2], r[3]
        if k != ME:                                                            # «Marco» -> «mio cugino Marco»
            for n, w, m, d, y in self.db.execute("SELECT norm,who,month,day,year FROM dates"):
                if n != ME and (set(k.split()) <= set(n.split()) or set(n.split()) <= set(k.split())):
                    return w, m, d, y
        return None

    def next_dates(self, within_days: int = 7, today: dt.date | None = None) -> list[tuple[str, int, int, int | None, int]]:
        """I compleanni dei prossimi giorni: [(chi, mese, giorno, anno di nascita, tra quanti giorni)], i piu' vicini prima."""
        today = today or dt.date.today()
        out = []
        for w, m, d, y in self.db.execute("SELECT who,month,day,year FROM dates"):
            nxt = next_occurrence(m, d, today)
            left = (nxt - today).days
            if 0 <= left <= within_days:
                out.append((w, m, d, y, left))
        return sorted(out, key=lambda r: (r[4], r[0]))

    def all_dates(self) -> list[tuple[str, int, int, int | None]]:
        return [tuple(r) for r in self.db.execute("SELECT who,month,day,year FROM dates ORDER BY month, day")]

    # -- i pareri di Aria tra due cose (CONV-09): solo le due cose, con le parole dell'utente, e quale ha scelto lei. Mai frasi del chatbot.
    @staticmethod
    def opinion_key(a: str, b: str) -> str:
        k = sorted(" ".join(w for w in normalize(x).split() if w not in _ART) for x in (a, b))
        return "|".join(k) if all(k) and k[0] != k[1] else ""

    def set_opinion(self, a: str, b: str, pick: str, now: float | None = None) -> bool:
        k = self.opinion_key(a, b)
        if self.private or not k or pick not in (a, b):
            return False
        self.db.execute("INSERT INTO opinions(norm,a,b,pick,ts) VALUES(?,?,?,?,?) ON CONFLICT(norm) DO UPDATE SET a=excluded.a, b=excluded.b, pick=excluded.pick, ts=excluded.ts",
                        (k, a.strip(), b.strip(), pick.strip(), now or time.time()))
        self.db.commit()
        return True

    def opinion(self, a: str, b: str) -> str | None:
        """Quale delle due cose aveva scelto l'altra volta (con le parole di allora), o None."""
        k = self.opinion_key(a, b)
        r = self.db.execute("SELECT pick FROM opinions WHERE norm=?", (k,)).fetchone() if k else None
        return r[0] if r else None

    def opinions(self) -> list[tuple[str, str, str, float]]:
        return [tuple(r) for r in self.db.execute("SELECT a,b,pick,ts FROM opinions ORDER BY ts")]

    # -- le cose che gli piacciono (CONV-07: di cosa parlare quando non sa cosa dire). Dai fatti con le sue parole: «Adora la montagna», «Likes jazz»
    _LIKE = re.compile(r"^(?:Adora|Ama|Apprezza|Sta imparando|Studia|Loves|Adores|Likes|Is learning|Studies)\s+\S")

    def interests(self, limit: int = 8) -> list[str]:
        out = [t for (t,) in self.db.execute("SELECT text FROM facts WHERE COALESCE(kind,'fatto')='fatto' ORDER BY used DESC") if self._LIKE.match(t)]
        return out[:limit]

    # -- tutto quello che sa, per la pagina delle Impostazioni e per il backup (MEMO-05, BASE-07)
    def export(self) -> dict:
        return {"profile": self.profile(), "private": self.private,
                "facts": [{"text": t, "importance": i, "kind": k, "due": d, "created": c} for t, i, k, d, c in
                          self.db.execute("SELECT text,COALESCE(importance,3),COALESCE(kind,'fatto'),due,created FROM facts ORDER BY created")],
                "places": [{"item": it, "place": pl, "verb": vb, "ts": ts} for it, pl, vb, ts in self.places()],
                "dates": [{"who": w, "month": m, "day": d, "year": y} for w, m, d, y in self.all_dates()],
                "said": [{"ts": ts, "text": t} for ts, t in self.db.execute("SELECT ts,text FROM said ORDER BY ts")],
                "opinions": [{"a": a, "b": b, "pick": pk, "ts": ts} for a, b, pk, ts in self.opinions()]}

    # -- per la pagina «Cosa sa di me» delle Impostazioni (MEMO-05): elenchi con gli identificativi, modifica e cancellazione puntuale
    def facts_list(self) -> list[dict]:
        return [{"id": i, "text": t, "kind": k, "importance": im, "due": d, "created": c} for i, t, k, im, d, c in
                self.db.execute("SELECT id,text,COALESCE(kind,'fatto'),COALESCE(importance,3),due,created FROM facts ORDER BY created DESC, id DESC")]

    def update_fact(self, fact_id: int, text: str) -> str:
        """Cambia il testo di un fatto: 'ok', 'missing' (non c'e'), 'short' (testo troppo corto), 'dup' (ce n'e' gia' uno uguale), 'private'."""
        text = re.sub(r"\s+", " ", text or "").strip().rstrip(".")
        if self.private:
            return "private"
        if len(text) < 4:
            return "short"
        if not self.db.execute("SELECT 1 FROM facts WHERE id=?", (fact_id,)).fetchone():
            return "missing"
        norm = normalize(text)
        if self.db.execute("SELECT 1 FROM facts WHERE norm=? AND id<>?", (norm, fact_id)).fetchone():
            return "dup"
        self.db.execute("UPDATE facts SET text=?, norm=? WHERE id=?", (text, norm, fact_id))
        self.db.execute("DELETE FROM facts_fts WHERE rowid=?", (fact_id,))
        self.db.execute("INSERT INTO facts_fts(rowid,text) VALUES(?,?)", (fact_id, text))
        self.db.commit()
        return "ok"

    def delete_fact(self, fact_id: int) -> bool:
        n = self.db.execute("DELETE FROM facts WHERE id=?", (fact_id,)).rowcount
        self.db.execute("DELETE FROM facts_fts WHERE rowid=?", (fact_id,))
        self.db.commit()
        return n > 0

    def places_keyed(self) -> list[dict]:
        return [{"key": n, "item": it, "place": pl, "when": ts} for n, it, pl, ts in self.db.execute("SELECT norm,item,place,ts FROM places ORDER BY ts DESC")]

    def delete_place(self, key: str) -> bool:
        n = self.db.execute("DELETE FROM places WHERE norm=?", (key,)).rowcount
        self.db.commit()
        return n > 0

    def dates_full(self) -> list[dict]:
        return [{"who": w, "month": m, "day": d, "year": y, "kind": k or "compleanno"} for w, m, d, y, k in
                self.db.execute("SELECT who,month,day,year,kind FROM dates ORDER BY month, day, who")]

    def delete_date(self, who: str) -> bool:
        n = self.db.execute("DELETE FROM dates WHERE norm=?", (self.who_key(who),)).rowcount
        self.db.commit()
        return n > 0

    def opinions_keyed(self) -> list[dict]:
        return [{"key": n, "a": a, "b": b, "pick": pk} for n, a, b, pk in self.db.execute("SELECT norm,a,b,pick FROM opinions ORDER BY ts")]

    def delete_opinion(self, key: str) -> bool:
        n = self.db.execute("DELETE FROM opinions WHERE norm=?", (key,)).rowcount
        self.db.commit()
        return n > 0

    def forget_all(self) -> None:
        """Dimentica tutto (fatti, posti, date, pareri, cose dette, sessioni e tutto il profilo, anche le chiavi nascoste): resta solo l'interruttore della modalita' privata."""
        for table in ("facts", "facts_fts", "places", "dates", "opinions", "said", "said_fts", "sessions"):
            self.db.execute(f"DELETE FROM {table}")
        self.db.execute("DELETE FROM profile WHERE key<>?", (PRIVATE_KEY,))
        self.db.commit()
        try:                                                                   # i testi cancellati non devono restare nelle pagine libere del file
            self.db.execute("VACUUM")
        except sqlite3.Error:
            pass

    # -- sessioni (i riassunti automatici non si usano piu': il modello piccolo li inventava)
    def add_session(self, summary: str) -> None:
        summary = summary.strip()
        if summary and not self.private:
            self.db.execute("INSERT INTO sessions(started,summary) VALUES(?,?)", (time.time(), summary))
            self.db.commit()

    def last_session(self) -> tuple[float, str] | None:
        r = self.db.execute("SELECT started,summary FROM sessions ORDER BY id DESC LIMIT 1").fetchone()
        return (r[0], r[1]) if r else None

    # -- prompt e risposte
    def set_last_topic(self, text: str, now: float | None = None) -> None:
        """Una frase detta dall'utente a fine conversazione (parole sue, non riassunti del modello): la volta dopo Aria puo' riprenderla."""
        self.set_profile("_last_topic", text[:140])
        self.set_profile("_last_topic_ts", str(now or time.time()))

    def last_topic(self, now: float | None = None) -> tuple[str, str] | None:
        """(frase, «ieri»/«ieri sera»…) se l'ultima conversazione e' di 30 minuti - 3 giorni fa, altrimenti None."""
        text, ts = self.get_profile("_last_topic"), self.get_profile("_last_topic_ts")
        if not text or not ts:
            return None
        now = now or time.time()
        age = now - float(ts)
        if age < 30 * 60 or age > 3 * DAY:
            return None
        then = dt.datetime.fromtimestamp(float(ts))
        days = (dt.datetime.fromtimestamp(now).date() - then.date()).days
        part = "sera" if then.hour >= 18 else "giorno"
        if i18n.is_en():
            when = ("earlier today, a few hours ago" if days == 0 else ("yesterday evening" if part == "sera" else "yesterday") if days == 1 else "the day before yesterday" if days == 2 else "a few days ago")
        else:
            when = ("oggi, qualche ora fa" if days == 0 else ("ieri sera" if part == "sera" else "ieri") if days == 1 else "l'altro ieri" if days == 2 else "qualche giorno fa")
        return text, when

    def context(self, query: str | None = None, k: int = 6, now: float | None = None, include_last: bool = False, use_name: bool = True) -> str:
        en = i18n.is_en()
        lines = []
        p = self.profile()
        known = []
        if p.get("name") and use_name:                                         # (use_name=False: gli ha chiesto di non chiamarlo per nome, MEMO-07)
            known.append(f"their name is {p['name']}" if en else f"si chiama {p['name']}")
        if p.get("city"):
            known.append(f"they live in {p['city']}" if en else f"abita a {p['city']}")
        if known:
            tip = (" Use the name now and then, not in every sentence." if en else " Usa il nome ogni tanto, non a ogni frase.") if p.get("name") and use_name else ""
            lines.append(("You know for sure that " + " and ".join(known) + "." + tip) if en
                         else "Sai con certezza che " + " e ".join(known) + "." + tip)
        facts = self.relevant(query, k, now)
        if facts:
            lines.append(("Things the user told you that you remember: " + "; ".join(person(f, "they") for f in facts) + ". If they relate to what they are saying now, bring them up naturally now and then (without listing them).") if en
                         else "Cose che l'utente ti ha detto e che ricordi: " + "; ".join(facts) + ". Se c'entrano con quello che dice adesso, ogni tanto riprendile con naturalezza (senza elencarle).")
        last = self.last_topic(now) if include_last else None
        if last:
            lines.append((f"Last time ({last[1]}) they told you: \"{last[0]}\". If it comes naturally, ask how that is going, only once and without pushing.") if en
                         else f"L'ultima volta ({last[1]}) ti ha detto: «{last[0]}». Se viene naturale, chiedi come va con quella cosa, una volta sola e senza insistere.")
        when = ({-3: "a few days ago", -2: "the day before yesterday", -1: "yesterday", 0: "today", 1: "tomorrow", 2: "the day after tomorrow"} if en
                else {-3: "qualche giorno fa", -2: "l'altro ieri", -1: "ieri", 0: "oggi", 1: "domani", 2: "dopodomani"})
        notes = []
        for text, d in self.upcoming(now):
            notes.append(f"{text} ({when[d]}" + (("; if it comes up, naturally ask how it went)" if en else "; se capita, chiedigli con naturalezza com'è andata)") if d < 0 else ")"))
        if notes:
            lines.append(("Commitments they told you about: " if en else "Impegni che ti ha detto: ") + "; ".join(notes) + ".")
        return "\n".join(lines)

    def describe(self, k: int = 6) -> str:
        """Cosa sa Aria dell'utente, detto a voce (per 'cosa sai di me?')."""
        p = self.profile()
        en = i18n.is_en()
        bits = []
        if p.get("name"):
            bits.append(f"your name is {p['name']}" if en else f"ti chiami {p['name']}")
        if p.get("city"):
            bits.append(f"you live in {p['city']}" if en else f"abiti a {p['city']}")
        facts = self.relevant(None, k)
        if not bits and not facts:
            return ("I don't know anything about you yet. Tell me something: to start, what's your name?" if en
                    else "Non so ancora niente di te. Raccontami qualcosa: per cominciare, come ti chiami?")
        out = []
        if bits:
            out.append(("I know that " + " and ".join(bits) + ".") if en else "So che " + " e ".join(bits) + ".")
        if facts:
            out.append(("I also remember that " + "; ".join(dict.fromkeys(person(f[0] if isinstance(f, tuple) else f, "you") for f in facts)) + ".") if en
                       else "Mi ricordo anche che " + "; ".join(f[0].lower() + f[1:] for f in facts) + ".")
        return " ".join(out)
