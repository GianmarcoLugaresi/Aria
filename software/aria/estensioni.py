"""BASE-03 Estensioni (MCP): programmi che installi tu e che Aria usa con il protocollo standard MCP (Model Context Protocol). In questa versione
solo quelli che girano sul computer (trasporto «stdio»: Aria li avvia e ci parla dall'ingresso e dall'uscita standard, un messaggio JSON-RPC per
riga); niente HTTP, niente risorse ne' prompt, nessun token salvato.

Come si usano: nelle Impostazioni (settings.json, chiave «mcp_servers») colleghi una TUA frase a uno strumento dell'estensione:
    {"name": "Note", "command": "/usr/local/bin/node", "args": ["/percorso/server.js"], "env": {}, "on": true,
     "phrases": [{"phrase": "cerca nelle note", "tool": "search", "arg": "query", "fixed": {"limit": 5}, "ask": true}]}
«cerca nelle note pizza» -> strumento «search» con {"limit": 5, "query": "pizza"} (il resto della frase va nell'argomento «arg»; senza «arg» la
frase va detta da sola).

Le regole di sicurezza:
- il chatbot non le puo' MAI usare: partono solo da una frase collegata da te, riconosciuta qui (match) prima delle regole di intent.detect, che
  non cambiano; mai nelle catene (non sono in chains.CHAIN_SAFE) ne' da llmintent o dai tag del modello (non sono in ALLOWED ne' in MODEL_TOOLS);
- ogni frase chiede un «sì» pieno prima di partire (ESTENSIONE_OK e' in confirm.STRICT), a meno che TU non abbia scelto «senza chiedere» per
  quella frase («ask»: false): le «annotations» del server (readOnlyHint…) sono solo indizi e non bastano mai;
- la risposta e' testo scritto da altri: si dice, ma nella conversazione resta un segnaposto e nel registro solo quanto e' lunga (sono in
  macplus.UNTRUSTED_TOOLS); la domanda di conferma usa solo parole tue (il nome che hai dato all'estensione e la frase detta), mai il nome o la
  descrizione che manda il server;
- in modalita' privata non partono (quello che chiedi passerebbe a un altro programma), e il potere «Estensioni» e' spento di fabbrica;
- il programma parte senza shell, con un ambiente ridotto (PATH, HOME, LANG…) piu' le variabili che gli hai dato tu; quello che scrive sull'errore
  standard si butta; un problema e' sempre una frase fissa (mai il testo del server); un backup ripristinato le riporta tutte spente (backup.py).
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import shutil
import sys

from . import __version__, chains, i18n
from . import confirm as C
from .macos import MacError, real_mac_blocked
from .textutil import ToolCall, normalize

log = logging.getLogger("aria.estensioni")

PROTOCOL = "2025-11-25"                                     # la versione che chiede Aria; il server risponde con la sua (una di SUPPORTED)
SUPPORTED = ("2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25")
START_S, LIST_S, CALL_S, IDLE_S = 30.0, 15.0, 30.0, 300.0   # avvio (npx/uvx possono metterci), elenco, chiamata; chiusa dopo 5 minuti senza uso
MAX_LINE = 4 << 20                                          # un messaggio piu' lungo di 4 MB: errore (niente memoria infinita)
MAX_PAGES = 10
MAX_SPOKEN = 700
_ENV_KEY = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")
_BASE_ENV = ("HOME", "USER", "LOGNAME", "LANG", "LC_ALL", "LC_CTYPE", "TMPDIR", "SHELL", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "APPDATA",
             "LOCALAPPDATA", "USERPROFILE", "TEMP", "TMP", "PATHEXT", "COMSPEC", "PROGRAMFILES", "PROGRAMDATA")
_MAC_PATHS = ("/opt/homebrew/bin", "/usr/local/bin", "/usr/bin", "/bin", "/usr/sbin", "/sbin")   # (l'app parte con un PATH corto: node e npx di Homebrew stanno qui)
_LEAD = ("ehi", "hey", "ok", "okay", "ciao", "hi")
_FILLER = ("per favore", "grazie", "please", "thanks", "thank you", "aria")
_TAIL = re.compile(r"(?:[\s,;:.!?]+(?:per favore|grazie|please|thanks|thank you|aria))+[\s,;:.!?]*$", re.I)
_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f​-‏‪-‮⁦-⁩]")
_MD = [(re.compile(r"```.*?```", re.S), " "), (re.compile(r"`([^`]*)`"), r"\1"), (re.compile(r"!\[[^\]]*\]\([^)]*\)"), " "),
       (re.compile(r"\[([^\]]+)\]\([^)]*\)"), r"\1"), (re.compile(r"https?://\S+"), " "),
       (re.compile(r"^[ \t]{0,3}(?:#{1,6}|>|[-*+]|\d+[.)])[ \t]+", re.M), ""), (re.compile(r"[*_~|]{1,3}"), " ")]


def _label(name: str, cap: int = 40) -> str:
    t = re.sub(r"\s+", " ", _CTRL.sub(" ", str(name or ""))).strip()
    return t[:cap].rstrip() + ("…" if len(t) > cap else "")


def _msg(kind: str, name: str = "", phrase: str = "") -> str:
    n, p = _label(name), _label(phrase, 80)
    it, en = {
        "off": ("Le estensioni sono spente: accendile nelle Impostazioni, tra i poteri.", "Extensions are off: turn them on in Settings, among the powers."),
        "private": ("In modalità privata non uso le estensioni: quello che chiedi passerebbe a un altro programma.",
                    "In private mode I don't use extensions: what you ask would go to another program."),
        "gone": ("Non trovo più quell'estensione: guarda nelle Impostazioni.", "I can't find that extension anymore: check Settings."),
        "disabled": (f"L'estensione «{n}» è spenta: accendila nelle Impostazioni.", f"The \"{n}\" extension is off: turn it on in Settings."),
        "need_rest": (f"Dimmi la frase intera: «{p}» e poi quello che vuoi.", f"Say the whole sentence: \"{p}\" and then what you want."),
        "nocmd": (f"Non riesco ad avviare l'estensione «{n}»: controlla il programma scritto nelle Impostazioni.",
                  f"I can't start the \"{n}\" extension: check the program written in Settings."),
        "start": (f"L'estensione «{n}» non ha risposto quando l'ho avviata.", f"The \"{n}\" extension didn't answer when I started it."),
        "version": (f"L'estensione «{n}» parla una versione di MCP che non conosco.", f"The \"{n}\" extension speaks an MCP version I don't know."),
        "timeout": (f"L'estensione «{n}» ci mette troppo: ho lasciato perdere.", f"The \"{n}\" extension is taking too long: I gave up."),
        "closed": (f"L'estensione «{n}» si è chiusa all'improvviso.", f"The \"{n}\" extension closed unexpectedly."),
        "error": (f"L'estensione «{n}» ha risposto con un errore.", f"The \"{n}\" extension answered with an error."),
        "empty": (f"Fatto con «{n}».", f"Done with \"{n}\"."),
        "long": ("Mi fermo qui: il resto è troppo lungo da leggere.", "I'll stop here: the rest is too long to read out."),
        "blocked": ("(prova) estensione vera bloccata", "(test) real extension blocked"),
    }[kind]
    return i18n.pick(it, en)


class ExtError(MacError):
    """Un problema con un'estensione: sempre una frase fissa (tools.run la dice com'e', come gli altri MacError), mai il testo del server."""

    def __init__(self, kind: str, name: str = ""):
        self.kind = kind
        super().__init__(_msg(kind, name))


# ------------------------------------------------------------------------------------------------ le frasi collegate
def servers(cfg: dict) -> list[dict]:
    v = cfg.get("estensioni")
    return [s for s in v if isinstance(s, dict) and _name(s)] if isinstance(v, list) else []


def _name(server: dict) -> str:
    n = server.get("name")
    return n.strip() if isinstance(n, str) else ""


def bindings(cfg: dict):
    """(estensione, frase) valide: frase di almeno due parole che non si confonde con «sì», «no», «stop» (le stesse regole delle frasi tue),
    strumento indicato, «arg» (se c'e') un nome."""
    for s in servers(cfg):
        ph = s.get("phrases")
        if not isinstance(ph, list):
            continue
        for b in ph:
            if not (isinstance(b, dict) and isinstance(b.get("phrase"), str) and isinstance(b.get("tool"), str) and b["tool"].strip()):
                continue
            arg = b.get("arg")
            if arg is not None and not (isinstance(arg, str) and arg.strip()):
                continue
            if chains.macro_key_ok(b["phrase"]):
                yield s, b


def find(cfg: dict, name: str, phrase: str) -> tuple[dict, dict] | None:
    for s, b in bindings(cfg):
        if _name(s) == name and b["phrase"] == phrase:
            return s, b
    return None


def _only_filler(toks: list[str]) -> bool:
    t = " ".join(toks)
    changed = True
    while t and changed:
        changed = False
        for f in _FILLER:
            if t == f:
                return True
            if t.startswith(f + " "):
                t, changed = t[len(f) + 1:], True
            elif t.endswith(" " + f):
                t, changed = t[:-len(f) - 1], True
    return not t


def match(cfg: dict, text: str) -> ToolCall | None:
    """La frase detta e' una di quelle collegate a un'estensione? -> ToolCall("ESTENSIONE", ...). Vince la frase piu' lunga. Senza estensioni
    collegate non fa niente (None subito)."""
    if not isinstance(cfg.get("estensioni"), list) or not text or not text.strip():
        return None
    words = text.split()
    toks = [(t, i) for i, w in enumerate(words) for t in normalize(w).split()]
    k = 0
    if len(toks) > 1 and toks[0][0] in _LEAD and toks[1][0] == "aria":
        k = 2
    elif toks and toks[0][0] == "aria":
        k = 1
    best: tuple[int, dict, dict, str] | None = None
    for s, b in bindings(cfg):
        p = normalize(b["phrase"]).split()
        if not p or [t for t, _i in toks[k:k + len(p)]] != p:
            continue
        j = k + len(p)
        rest = toks[j:]
        if rest and rest[0][1] == toks[j - 1][1]:                                # la frase finisce a meta' di una parola: non e' lei
            continue
        if b.get("arg"):
            said = " ".join(words[rest[0][1]:]) if rest else ""
            said = _TAIL.sub("", said).strip(" \t,;:.!?") if said else ""
        else:
            if rest and not _only_filler([t for t, _i in rest]):
                continue
            said = ""
        if best is None or len(p) > best[0]:
            best = (len(p), s, b, said)
    if best is None:
        return None
    _n, s, b, said = best
    return ToolCall("ESTENSIONE", json.dumps({"s": _name(s), "p": b["phrase"], "r": said}, ensure_ascii=False))


def build_args(bind: dict, rest: str) -> dict:
    fixed = bind.get("fixed")
    args = json.loads(json.dumps(fixed)) if isinstance(fixed, dict) else {}
    if bind.get("arg"):
        args[bind["arg"].strip()] = rest
    return args


def _question(name: str, said: str) -> str:
    n, s = _label(name), _label(said, 120)
    return i18n.pick(f"Uso l'estensione «{n}» per «{s}»?", f"Shall I use the \"{n}\" extension for \"{s}\"?")


# ------------------------------------------------------------------------------------------------ il programma e il protocollo
def child_env(server: dict) -> dict[str, str]:
    env = {k: os.environ[k] for k in _BASE_ENV if os.environ.get(k)}
    parts = [p for p in os.environ.get("PATH", "").split(os.pathsep) if p]
    if sys.platform == "darwin":
        parts += [p for p in _MAC_PATHS if p not in parts]
    env["PATH"] = os.pathsep.join(dict.fromkeys(parts))
    extra = server.get("env")
    if isinstance(extra, dict):
        env.update({k: v for k, v in extra.items() if isinstance(k, str) and _ENV_KEY.match(k) and isinstance(v, str)})
    return env


def command_argv(server: dict, env: dict | None = None) -> list[str] | None:
    """Il programma da avviare e i suoi argomenti (una lista: mai una shell). None se il programma non c'e' o non si puo' eseguire."""
    cmd, args = server.get("command"), server.get("args", [])
    if args is None:
        args = []
    if not isinstance(cmd, str) or not cmd.strip() or not isinstance(args, list) or not all(isinstance(a, str) for a in args):
        return None
    cmd = os.path.expanduser(cmd.strip())
    path = cmd if os.path.isabs(cmd) else shutil.which(cmd, path=(env or child_env(server)).get("PATH"))
    if not path or not os.path.isfile(path) or not os.access(path, os.X_OK):
        return None
    return [path, *args]


async def _spawn(argv: list[str], env: dict, cwd: str | None):
    if real_mac_blocked(["estensione", argv[0]]):                                # durante le prove nessun programma vero
        raise ExtError("blocked")
    kw = {"creationflags": 0x08000000} if sys.platform == "win32" else {}         # (Windows: senza finestra nera)
    return await asyncio.create_subprocess_exec(*argv, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                                                stderr=asyncio.subprocess.DEVNULL, env=env, cwd=cwd, limit=MAX_LINE, **kw)


class McpStdio:
    """Un'estensione avviata: JSON-RPC 2.0 su ingresso/uscita standard, un messaggio per riga. Una richiesta alla volta. Alle richieste del server
    risponde solo a «ping» (le altre: «metodo sconosciuto»); le sue notifiche e le righe che non sono JSON si saltano."""

    def __init__(self, argv: list[str], env: dict, spawner=None, cwd: str | None = None):
        self.argv, self.env, self.spawner = argv, env, spawner
        self.cwd = cwd or env.get("HOME") or env.get("USERPROFILE") or None
        self.proc = None
        self.server_version: str | None = None
        self._id = 0
        self._lock = asyncio.Lock()
        self._idle = None

    def alive(self) -> bool:
        return self.proc is not None and self.proc.returncode is None

    async def start(self) -> None:
        try:
            self.proc = await (self.spawner or _spawn)(self.argv, self.env, self.cwd)
        except ExtError:
            raise
        except (OSError, ValueError):
            raise ExtError("nocmd") from None
        try:
            res = await self.request("initialize", {"protocolVersion": PROTOCOL, "capabilities": {},
                                                    "clientInfo": {"name": "Aria", "version": __version__}}, START_S, slow="start")
            ver = res.get("protocolVersion") if isinstance(res, dict) else None
            if ver not in SUPPORTED:
                raise ExtError("version")
            self.server_version = ver
            await self._send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        except BaseException:
            await self.close()
            raise

    async def list_tools(self) -> list[dict]:
        tools: list[dict] = []
        cursor = None
        for _ in range(MAX_PAGES):
            res = await self.request("tools/list", {"cursor": cursor} if cursor else {}, LIST_S)
            page = res.get("tools") if isinstance(res, dict) else None
            if not isinstance(page, list):
                break
            tools += [t for t in page if isinstance(t, dict) and isinstance(t.get("name"), str)]
            cursor = res.get("nextCursor")
            if not isinstance(cursor, str) or not cursor:
                break
        return tools

    async def call_tool(self, name: str, arguments: dict, timeout: float | None = None) -> dict:
        res = await self.request("tools/call", {"name": name, "arguments": arguments}, timeout or CALL_S)
        return res if isinstance(res, dict) else {}

    async def request(self, method: str, params: dict, timeout: float, slow: str = "timeout"):
        if not self.alive():
            raise ExtError("closed")
        async with self._lock:
            self._id += 1
            rid = self._id
            await self._send({"jsonrpc": "2.0", "id": rid, "method": method, "params": params})
            loop = asyncio.get_running_loop()
            end = loop.time() + timeout
            while True:
                left = end - loop.time()
                if left <= 0 or self.proc is None:
                    raise ExtError(slow if left <= 0 else "closed")
                try:
                    line = await asyncio.wait_for(self.proc.stdout.readline(), left)
                except asyncio.TimeoutError:
                    raise ExtError(slow) from None
                except (ValueError, asyncio.LimitOverrunError):                  # una riga piu' lunga di MAX_LINE
                    raise ExtError("error") from None
                if not line:
                    raise ExtError("closed")
                try:
                    msg = json.loads(line)
                except ValueError:                                               # (qualche server scrive messaggi sull'uscita: si saltano)
                    continue
                if not isinstance(msg, dict):
                    continue
                if "method" in msg:
                    if msg.get("id") is not None:                                # una richiesta del server
                        await self._answer(msg)
                    continue                                                     # una notifica: niente da fare
                if msg.get("id") != rid:
                    continue
                if "error" in msg:
                    err = msg.get("error")
                    code = err.get("code") if isinstance(err, dict) else None
                    log.info("(estensione: %s -> errore %s)", method, code if isinstance(code, int) else "?")
                    raise ExtError("error")
                self.touch()
                return msg.get("result")

    async def _answer(self, msg: dict) -> None:
        if msg.get("method") == "ping":
            await self._send({"jsonrpc": "2.0", "id": msg["id"], "result": {}})
        else:
            await self._send({"jsonrpc": "2.0", "id": msg["id"], "error": {"code": -32601, "message": "Method not found"}})

    async def _send(self, obj: dict) -> None:
        data = (json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
        try:
            self.proc.stdin.write(data)
            await self.proc.stdin.drain()
        except (BrokenPipeError, ConnectionResetError, RuntimeError, AttributeError):
            raise ExtError("closed") from None

    def touch(self) -> None:
        """Rimanda la chiusura: un'estensione che non si usa da IDLE_S secondi si chiude (si riavvia da sola alla prossima frase)."""
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        if self._idle is not None:
            self._idle.cancel()
        self._idle = loop.call_later(IDLE_S, lambda: asyncio.ensure_future(self.close()))

    async def close(self) -> None:
        if self._idle is not None:
            self._idle.cancel()
            self._idle = None
        p, self.proc = self.proc, None
        if p is None or p.returncode is not None:
            return
        try:
            if p.stdin is not None:
                p.stdin.close()                                                  # (stdio: chiuso l'ingresso, il server esce da solo)
            await asyncio.wait_for(p.wait(), 2.0)
        except (asyncio.TimeoutError, ProcessLookupError, OSError):
            try:
                p.terminate()
                await asyncio.wait_for(p.wait(), 2.0)
            except (asyncio.TimeoutError, ProcessLookupError, OSError):
                try:
                    p.kill()
                except ProcessLookupError:
                    pass


# ------------------------------------------------------------------------------------------------ la risposta da dire
def clean_text(text: str) -> str:
    t = _CTRL.sub(" ", text or "")
    for rx, rep in _MD:
        t = rx.sub(rep, t)
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in t.splitlines()]
    t = " ".join(ln if ln[-1] in ".!?…:;," else ln + "." for ln in lines if ln)
    return re.sub(r"\s+", " ", t).strip()


def speakable(name: str, result) -> str:
    """Il testo della risposta (solo le parti di testo), pulito dai segni del markdown e tagliato a MAX_SPOKEN caratteri a fine frase."""
    if not isinstance(result, dict) or result.get("isError") is True:
        return _msg("error", name)
    parts = []
    for c in result.get("content") or []:
        if not isinstance(c, dict):
            continue
        if c.get("type") == "text" and isinstance(c.get("text"), str):
            parts.append(c["text"])
        elif c.get("type") == "resource" and isinstance(c.get("resource"), dict) and isinstance(c["resource"].get("text"), str):
            parts.append(c["resource"]["text"])
    text = clean_text("\n".join(parts))
    if not text:
        return _msg("empty", name)
    if len(text) <= MAX_SPOKEN:
        return text
    cut = text[:MAX_SPOKEN]
    end = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
    cut = cut[:end + 1] if end > MAX_SPOKEN // 3 else cut.rsplit(" ", 1)[0] + "…"
    return cut + " " + _msg("long")


def describe_tools(tools: list[dict]) -> list[dict]:
    """Per le Impostazioni (mai detto a voce, mai al chatbot): nome, titolo, descrizione corta, se dice di solo leggere, argomenti di testo."""
    out = []
    for t in tools:
        schema = t.get("inputSchema") if isinstance(t.get("inputSchema"), dict) else {}
        props = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
        text_args = [k for k, v in props.items() if isinstance(k, str) and isinstance(v, dict)
                     and (v.get("type") == "string" or (isinstance(v.get("type"), list) and "string" in v["type"]))]
        req = schema.get("required") if isinstance(schema.get("required"), list) else []
        ann = t.get("annotations") if isinstance(t.get("annotations"), dict) else {}
        ro = ann.get("readOnlyHint")
        out.append({"name": _label(t["name"], 120), "title": _label(t.get("title") or ann.get("title") or "", 80),
                    "description": _label(clean_text(t.get("description") or ""), 300),
                    "read_only": ro if isinstance(ro, bool) else None, "text_args": text_args[:20],
                    "required": [r for r in req if isinstance(r, str)][:20]})
    return out


async def probe(server: dict, spawner=None) -> list[dict]:
    """Avvia l'estensione, chiede l'elenco degli strumenti e la chiude (per le Impostazioni)."""
    argv = command_argv(server)
    if argv is None:
        raise ExtError("nocmd", _name(server))
    c = McpStdio(argv, child_env(server), spawner=spawner)
    try:
        await c.start()
        return describe_tools(await c.list_tools())
    except ExtError as e:
        raise ExtError(e.kind, _name(server)) from None
    finally:
        await c.close()


# ------------------------------------------------------------------------------------------------ gli strumenti di Aria
class ExtTools:
    """Mixin di Tools: usa self.cfg, self._on (powers.py), self.memory, self._ask_yes e self.confirms (macplus.py)."""

    TOOLS = {"ESTENSIONE": "_estensione", "ESTENSIONE_OK": "_estensione_ok"}
    ext_spawner = None                                         # le prove lo sostituiscono: async (argv, env, cwd) -> processo
    _ext_pool: dict | None = None

    def _ext_refused(self) -> str | None:
        if not self._on("extensions"):
            return _msg("off")
        mem = getattr(self, "memory", None)
        if mem is not None and getattr(mem, "private", False):
            return _msg("private")
        return None

    async def _estensione(self, arg: str) -> str:
        try:
            req = json.loads(arg)
            name, phrase, rest = str(req["s"]), str(req["p"]), str(req.get("r") or "")
        except (ValueError, KeyError, TypeError):
            return _msg("gone")
        say = self._ext_refused()
        if say:
            return say
        found = find(self.cfg, name, phrase)
        if found is None:
            return _msg("gone")
        server, bind = found
        if server.get("on") is not True:
            return _msg("disabled", name)
        if bind.get("arg") and not rest:
            return _msg("need_rest", phrase=phrase)
        args = build_args(bind, rest)
        if bind.get("ask", True) is not False:                                  # di regola chiede: solo tu puoi dire «senza chiedere»
            return self._ask_yes("ESTENSIONE_OK", {"s": name, "p": phrase, "a": args}, _question(name, f"{phrase} {rest}".strip()))
        return await self._ext_run(server, bind, args)

    async def _estensione_ok(self, token: str) -> str:
        p = self.confirms.take("ESTENSIONE_OK", token)
        if p is None:
            return C.expired()
        say = self._ext_refused()
        if say:
            return say
        found = find(self.cfg, p["s"], p["p"])
        if found is None:
            return _msg("gone")
        server, bind = found
        if server.get("on") is not True:
            return _msg("disabled", p["s"])
        return await self._ext_run(server, bind, p["a"])

    async def _ext_client(self, server: dict) -> McpStdio:
        if self._ext_pool is None:
            self._ext_pool = {}
        key = json.dumps([_name(server), server.get("command"), server.get("args"), server.get("env")], sort_keys=True, default=str)
        c = self._ext_pool.get(key)
        if c is not None and c.alive():
            return c
        if c is not None:
            await c.close()
        env = child_env(server)
        argv = command_argv(server, env)
        if argv is None:
            raise ExtError("nocmd")
        c = McpStdio(argv, env, spawner=self.ext_spawner)
        await c.start()
        self._ext_pool[key] = c
        return c

    async def _ext_run(self, server: dict, bind: dict, args: dict) -> str:
        name, tool = _name(server), bind["tool"].strip()
        try:
            client = await self._ext_client(server)
            res = await client.call_tool(tool, args)
        except ExtError as e:
            log.info("(estensione %s: %s non riuscito: %s)", name, tool, e.kind)
            await self._ext_forget(server)
            raise ExtError(e.kind, name) from None
        except Exception as e:                                                   # noqa: BLE001 — mai il testo dell'errore: potrebbe venire dal server
            log.warning("(estensione %s: errore inatteso %s)", name, type(e).__name__)
            await self._ext_forget(server)
            raise ExtError("error", name) from None
        text = speakable(name, res)
        log.info("(estensione %s: %s -> %d caratteri)", name, tool, len(text))
        return text

    async def _ext_forget(self, server: dict) -> None:
        """Dopo un problema l'estensione si chiude: alla prossima frase riparte da capo."""
        if not self._ext_pool:
            return
        key = json.dumps([_name(server), server.get("command"), server.get("args"), server.get("env")], sort_keys=True, default=str)
        c = self._ext_pool.pop(key, None)
        if c is not None:
            await c.close()

    async def ext_close_all(self) -> None:
        for c in list((self._ext_pool or {}).values()):
            await c.close()
        self._ext_pool = {}
