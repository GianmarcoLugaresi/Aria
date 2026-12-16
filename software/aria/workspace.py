"""La cartella di Aria: l'UNICO posto dove puo' creare e leggere file, scelto dall'utente.

Regole di sicurezza (valgono per tutto cio' che Aria fa con i file):
  - solo dentro la cartella scelta: niente ".." e niente collegamenti simbolici che escano (si controlla il percorso reale);
  - solo file di testo (.md .txt per scrivere; in lettura anche .csv, .pdf e .docx), mai file nascosti;
  - non cancella e non sovrascrive: se un nome esiste gia' ne crea uno nuovo ("Testo (2).md"); a un file esistente si aggiungono righe in fondo
    (liste e note). Unica eccezione: togliere o spuntare una voce da una lista (o l'ultima spesa) che Aria stessa ha scritto, e solo dopo averne
    fatto una copia nella cartella nascosta «.aria-copie» (le ultime 20 per file), con scrittura atomica (`replace`);
  - limiti di grandezza, cosi' un errore del modello non riempie il disco.
"""
from __future__ import annotations

import datetime as dt
import os
import re
import sys

from . import i18n
from .textutil import normalize

WRITE_EXT = (".md", ".txt")
READ_EXT = (".md", ".txt", ".csv", ".pdf", ".docx")        # PDF e Word solo in lettura
MAX_WRITE = 120_000                   # byte per un file nuovo
MAX_FILE = 400_000                    # un file a cui si aggiungono righe non supera questa grandezza
MAX_READ = 200_000


class WorkspaceError(Exception):
    """Un problema spiegabile all'utente, gia' nella sua lingua (italiano o inglese, vedi i18n.py)."""


def _home() -> str:
    return os.path.realpath(os.path.expanduser("~"))


_WIN_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


def win_forbidden(p: str, home: str, env: dict) -> bool:
    """Windows: il disco intero, le cartelle di sistema e dei programmi, AppData. Funziona su stringhe (ntpath), cosi' si prova anche su un altro sistema."""
    import ntpath
    n, h = ntpath.normcase(ntpath.normpath(p)), ntpath.normcase(ntpath.normpath(home))
    if ntpath.splitdrive(n)[1] in ("", "\\"):
        return True
    for key in ("SystemRoot", "windir", "ProgramFiles", "ProgramFiles(x86)", "ProgramW6432", "ProgramData"):
        r = env.get(key)
        if r:
            r = ntpath.normcase(ntpath.normpath(r))
            if n == r or n.startswith(r + "\\"):
                return True
    appdata = ntpath.join(h, "appdata")
    return n == appdata or n.startswith(appdata + "\\")


def check_root(path: str | None) -> str:
    """Convalida una cartella scelta come cartella di Aria e restituisce il percorso reale. Rifiuta le cartelle di sistema, la Home intera, la Libreria."""
    if not path or not str(path).strip():
        raise WorkspaceError(i18n.pick("Non è stata indicata nessuna cartella.", "No folder was given."))
    p = os.path.realpath(os.path.expanduser(str(path).strip()))
    home = _home()
    if not os.path.isdir(p):
        raise WorkspaceError(i18n.pick("La cartella non esiste (più).", "The folder doesn't exist (any more)."))
    if sys.platform == "win32" and win_forbidden(p, home, os.environ):
        raise WorkspaceError(i18n.pick("Questa è una cartella di sistema o dei programmi: scegline un'altra (meglio una cartella dedicata, ad esempio «Aria» nei Documenti).", "This is a system or programs folder: pick another one (ideally a dedicated folder, for example \"Aria\" in Documents)."))
    system = ("/System", "/usr", "/bin", "/sbin", "/etc", "/var", "/private", "/Library", "/Applications", "/opt", "/dev", "/cores")
    if p == "/" or p == home or home.startswith(p + os.sep):
        raise WorkspaceError(i18n.pick("Scegli una cartella dedicata, non la Home o il disco intero: crea una cartella apposta, ad esempio «Aria».", "Pick a dedicated folder, not the Home folder or the whole disk: create a folder just for this, for example \"Aria\"."))
    in_home = p.startswith(home + os.sep)
    if (not in_home and any(p == s or p.startswith(s + os.sep) for s in system)) or p == os.path.join(home, "Library") or p.startswith(os.path.join(home, "Library") + os.sep):
        raise WorkspaceError(i18n.pick("Questa è una cartella di sistema: scegline un'altra.", "This is a system folder: pick another one."))
    rel = os.path.relpath(p, home) if p.startswith(home + os.sep) else ""
    if rel.split(os.sep)[0].startswith("."):
        raise WorkspaceError(i18n.pick("Le cartelle nascoste (come .ssh o .config) non vanno bene: scegline un'altra.", "Hidden folders (like .ssh or .config) won't do: pick another one."))
    if not os.access(p, os.W_OK | os.X_OK):
        raise WorkspaceError(i18n.pick("Non ho il permesso di scrivere in questa cartella.", "I don't have permission to write in this folder."))
    return p


_BAD = re.compile(r"[\\/:*?\"<>|\x00-\x1f]")


def safe_stem(title: str, max_len: int = 60) -> str:
    """Un nome di file sicuro e leggibile a partire da un titolo (senza estensione)."""
    t = _BAD.sub(" ", title or "")
    t = re.sub(r"\s+", " ", t).strip(" .-_'")
    t = t[:max_len].strip(" .-_'")
    if t.split(".")[0].upper() in _WIN_RESERVED:                       # «Con», «Aux», «Nul»…: su Windows non si possono usare come nome di file (nemmeno con l'estensione)
        t += i18n.pick(" (testo)", " (text)")
    return (t[:1].upper() + t[1:]) if t else i18n.pick("Senza titolo", "Untitled")


class Workspace:
    def __init__(self, root: str):
        self.root = os.path.realpath(root)

    # ---------------------------------------------------------------- percorsi
    def _inside(self, path: str) -> str:
        real = os.path.realpath(path)
        if real != self.root and not real.startswith(self.root + os.sep):
            raise WorkspaceError(i18n.pick("Quel file è fuori dalla mia cartella: non lo tocco.", "That file is outside my folder: I won't touch it."))
        return real

    def _path(self, name: str, ext_ok: tuple[str, ...]) -> str:
        if not name or os.sep in name or name.startswith(".") or name != os.path.basename(name):
            raise WorkspaceError(i18n.pick("Nome di file non valido.", "Invalid file name."))
        if not name.lower().endswith(ext_ok):
            raise WorkspaceError(i18n.pick("Posso usare solo file di testo.", "I can only use text files."))
        return self._inside(os.path.join(self.root, name))

    @staticmethod
    def display(name: str) -> str:
        """Il nome come si dice a voce: senza estensione."""
        return os.path.splitext(name)[0]

    # ---------------------------------------------------------------- scrivere
    def new_file(self, title: str, text: str, ext: str = ".md") -> str:
        """Crea un file NUOVO (mai sovrascrive: se il nome esiste ne cerca uno libero). Restituisce il nome."""
        if ext not in WRITE_EXT:
            raise WorkspaceError(i18n.pick("Posso scrivere solo file di testo.", "I can only write text files."))
        data = (text or "").strip() + "\n"
        if len(data.encode("utf-8")) > MAX_WRITE:
            raise WorkspaceError(i18n.pick("Il testo è troppo lungo per un file solo.", "The text is too long for a single file."))
        stem = safe_stem(title)
        for n in range(1, 100):
            name = f"{stem}{'' if n == 1 else f' ({n})'}{ext}"
            path = self._path(name, WRITE_EXT)
            try:
                with open(path, "x", encoding="utf-8") as f:              # "x": fallisce se esiste gia' (anche per una gara)
                    f.write(data)
                return name
            except FileExistsError:
                continue
        raise WorkspaceError(i18n.pick("Ci sono già troppi file con questo nome.", "There are already too many files with this name."))

    def append(self, title: str, line: str, header: str | None = None) -> str:
        """Aggiunge una riga in fondo a un file (lo crea se manca). L'unica modifica che Aria fa a un file esistente."""
        line = re.sub(r"\s+", " ", line or "").strip()
        if not line:
            raise WorkspaceError(i18n.pick("Non c'è niente da aggiungere.", "There is nothing to add."))
        name = safe_stem(title) + ".md"
        path = self._path(name, WRITE_EXT)
        if os.path.exists(path):
            if os.path.islink(path) or not os.path.isfile(path) or os.path.getsize(path) > MAX_FILE:
                raise WorkspaceError(i18n.pick("Quel file non si può aggiornare (è troppo grande o non è un file normale).", "That file can't be updated (it's too big or not a regular file)."))
            new = False
        else:
            new = True
        with open(path, "a", encoding="utf-8") as f:
            if new and header:
                f.write(f"# {header}\n\n")
            f.write(line[:400] + "\n")
        return name

    def append_to(self, name: str, line: str) -> str:
        """Aggiunge una riga in fondo a un file che C'E' GIA' (il nome viene da un file trovato nella cartella, mai da un titolo detto): se manca
        non lo crea. Serve al laboratorio canzoni (SAPERE-08), dove un file sbagliato creato per sbaglio sarebbe peggio di un «non lo trovo»."""
        line = re.sub(r"\s+", " ", line or "").strip()
        if not line:
            raise WorkspaceError(i18n.pick("Non c'è niente da aggiungere.", "There is nothing to add."))
        path = self._path(name, WRITE_EXT)
        if os.path.islink(path) or not os.path.isfile(path):
            raise WorkspaceError(i18n.pick("Non trovo quel file.", "I can't find that file."))
        size = os.path.getsize(path)
        if size > MAX_FILE:
            raise WorkspaceError(i18n.pick("Quel file non si può aggiornare (è troppo grande).", "That file can't be updated (it's too big)."))
        lead = ""
        if size:
            with open(path, "rb") as f:
                f.seek(-1, os.SEEK_END)
                lead = "" if f.read(1) == b"\n" else "\n"                  # un file scritto a mano senza «a capo» in fondo
        with open(path, "a", encoding="utf-8") as f:
            f.write(lead + line[:400] + "\n")
        return name

    BACKUP_DIR = ".aria-copie"
    KEEP_COPIES = 20

    def replace(self, name: str, text: str) -> str:
        """Riscrive un file di testo ESISTENTE (solo per togliere/spuntare voci delle liste di Aria): prima ne salva una copia in «.aria-copie»,
        poi scrive un file nuovo accanto e lo scambia (os.replace): se qualcosa va storto il file di prima resta com'era. Restituisce il nome della copia."""
        path = self._path(name, WRITE_EXT)
        if os.path.islink(path) or not os.path.isfile(path):
            raise WorkspaceError(i18n.pick("Non trovo quel file.", "I can't find that file."))
        data = (text or "").encode("utf-8")
        if len(data) > MAX_FILE:
            raise WorkspaceError(i18n.pick("Il file diventerebbe troppo grande.", "The file would get too big."))
        bdir = self._inside(os.path.join(self.root, self.BACKUP_DIR)) if os.path.exists(os.path.join(self.root, self.BACKUP_DIR)) else os.path.join(self.root, self.BACKUP_DIR)
        if os.path.islink(bdir):
            raise WorkspaceError(i18n.pick("La cartella delle copie non è una cartella normale: non scrivo.", "The backup folder isn't a normal folder: I won't write."))
        os.makedirs(bdir, exist_ok=True)
        stem = os.path.splitext(name)[0]
        base = f"{stem} {dt.datetime.now():%Y-%m-%d %H%M%S}"
        with open(path, "rb") as src:
            original = src.read()
        for k in range(1, 1000):                                            # due modifiche nello stesso secondo: «… 213207-2.md» (mai sovrascrivere una copia)
            copy_name = f"{base}.md" if k == 1 else f"{base}-{k}.md"
            try:
                with open(os.path.join(bdir, copy_name), "xb") as dst:
                    dst.write(original)
                break
            except FileExistsError:
                continue
        else:
            raise WorkspaceError(i18n.pick("Non riesco a fare la copia di sicurezza: non modifico il file.", "I can't make the backup copy: I won't change the file."))
        mine = re.compile(rf"^{re.escape(stem)} (\d{{4}}-\d{{2}}-\d{{2}} \d{{6}})(?:-(\d+))?\.md$")

        def order(n: str) -> tuple[str, int]:
            m = mine.match(n)
            return (m.group(1), int(m.group(2) or 1)) if m else ("", 0)
        old = sorted((n for n in os.listdir(bdir) if mine.match(n)), key=order)
        for n in old[:-self.KEEP_COPIES]:                                  # (solo le copie piu' vecchie della stessa lista, mai altro)
            try:
                os.remove(os.path.join(bdir, n))
            except OSError:
                pass
        tmp = os.path.join(self.root, f".{name}.tmp")
        with open(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
        return copy_name

    # ---------------------------------------------------------------- leggere
    def list(self) -> list[tuple[str, int]]:
        """[(nome, byte)] dei file di testo nella cartella (non nascosti, non nelle sottocartelle), dal piu' recente."""
        out = []
        try:
            entries = os.listdir(self.root)
        except OSError:
            return []
        for n in entries:
            p = os.path.join(self.root, n)
            if n.startswith(".") or not n.lower().endswith(READ_EXT) or os.path.islink(p) or not os.path.isfile(p):
                continue
            try:
                st = os.stat(p)
            except OSError:
                continue
            out.append((st.st_mtime, n, st.st_size))
        return [(n, sz) for _m, n, sz in sorted(out, reverse=True)]

    def find(self, query: str) -> str | None:
        """Il file che meglio corrisponde a quello che l'utente ha detto ("il file della spesa")."""
        words = [w for w in normalize(query).split() if len(w) >= 3 and w not in {"file", "documento", "nota", "della", "dello", "delle", "degli", "del", "dei", "nel", "nella", "document", "the", "for", "from", "about", "with", "into", "that", "this", "your", "my"}]
        best, best_score = None, 0
        for name, _sz in self.list():
            stem = normalize(match_stem(name))
            if normalize(query) == stem:
                return name
            score = sum(1 for w in words if w in stem)
            if score > best_score:
                best, best_score = name, score
        return best if best_score else None

    def read(self, name: str, limit: int = MAX_READ) -> str:
        path = self._path(name, READ_EXT)
        if os.path.islink(path) or not os.path.isfile(path):
            raise WorkspaceError(i18n.pick("Non trovo quel file.", "I can't find that file."))
        if path.lower().endswith((".pdf", ".docx")):
            from .docs import extract_text                                      # import qui: docs usa WorkspaceError di questo file
            return extract_text(path, limit)[:limit]
        with open(path, "rb") as f:
            raw = f.read(min(limit, MAX_READ))
        return raw.decode("utf-8", errors="replace")


_SONG_FILE = re.compile(r"^(?:canzone|song)\s+-\s+(?P<t>.+?)(?:\s+(?:versione|version)\s+\d{1,3})?\.(?:md|txt)$", re.I)


def match_stem(name: str) -> str:
    """Il nome di un file come conta per riconoscerlo dalle parole dette: per le canzoni del laboratorio (SAPERE-08) solo il titolo, senza
    «Canzone -» e «versione N». Cosi' la parola «canzone» non fa trovare un testo di canzone a chi chiede «interrogami sulla canzone del Piave»."""
    m = _SONG_FILE.match(name or "")
    return m.group("t") if m else os.path.splitext(name)[0]


_GENERIC = {"file", "documento", "documenti", "testo", "pdf", "word", "della", "dello", "delle", "degli", "nella", "nello", "nelle", "negli", "sulla", "sullo",
            "sulle", "sugli", "quanto", "quando", "quale", "quali", "dimmi", "dammi", "leggi", "guarda", "controlla", "cerca", "trova", "dice", "scritto", "cosa",
            "come", "dove", "perche", "questo", "questa", "quello", "quella", "dentro", "mio", "mia", "miei", "sono", "hanno", "fatto", "fare", "dire",
            # inglese
            "document", "documents", "text", "what", "when", "where", "which", "does", "about", "this", "that", "with", "from", "there", "their", "your", "tell", "give", "read",
            "look", "check", "find", "says", "said", "written", "inside", "have", "many", "much", "into", "should", "could", "would", "please", "mine", "file's", "whether", "these", "those"}


def match_file(query: str, names: list[str]) -> str | None:
    """Quale file di `names` e' quello di cui si parla nella frase: parole intere (o quasi: singolare/plurale) in comune col nome del file.
    Rigoroso apposta: le parole corte e quelle generiche non contano, cosi' una frase qualsiasi non "trova" un file per caso."""
    words = [w for w in normalize(query).split() if len(w) >= 4 and w not in _GENERIC]
    best, best_score = None, 0
    for name in names:
        stem = [w for w in normalize(match_stem(name)).split() if len(w) >= 3]
        score = 0
        for w in words:
            if any(w == t or (len(w) >= 5 and len(t) >= 5 and (w.startswith(t[:5]) and t.startswith(w[:5]))) for t in stem):
                score += 1
        if score > best_score:
            best, best_score = name, score
    return best if best_score else None


def stamp(now: dt.datetime | None = None) -> str:
    n = now or dt.datetime.now()
    return n.strftime("%Y-%m-%d %H:%M")


def plain_for_speech(markdown: str, max_chars: int = 700) -> str:
    """Un testo Markdown ridotto a parole da leggere a voce: senza #, asterischi, elenchi, link."""
    t = re.sub(r"```.*?```", " ", markdown or "", flags=re.S)
    t = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", t)
    t = re.sub(r"^[#>\-\*\+\s\[\]xX]+(?=\S)", "", t, flags=re.M)
    t = re.sub(r"[*_`#]+", "", t)
    t = re.sub(r"\s+", " ", t).strip()
    if len(t) > max_chars:
        t = t[:max_chars].rsplit(" ", 1)[0].rstrip(",;:") + "…"
    return t
