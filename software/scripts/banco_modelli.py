"""BASE-08, il banco di prova dei modelli: prima di cambiare un modello, confrontalo con quello di oggi sulle TUE frasi vere: tempi, memoria, voti alla cieca.

    python scripts/banco_modelli.py stt --a apple --b whisper:mlx-community/whisper-large-v3-turbo-q4 [--frasi CARTELLA_WAV] [--dir USCITA] [--limit N]
    python scripts/banco_modelli.py llm --a mlx-community/gemma-4-e4b-it-4bit --b mlx-community/gemma-4-12b-it-4bit [--frasi FILE] [--dir USCITA] [--limit N]
    python scripts/banco_modelli.py tts --a pocket --b zonos [--frasi FILE] [--dir USCITA] [--limit N]
    python scripts/banco_modelli.py voti CARTELLA                      # conta le scelte che hai fatto nella pagina

Le frasi sono le tue (nessuna viene mai stampata nel terminale, restano solo nella cartella di uscita sul tuo Mac):
  - stt: i WAV in ~/.aria/utterances (o --frasi CARTELLA);
  - llm: le tue richieste, prese dal registro di Aria (~/Library/Logs/Aria/backend.log; su Windows %LOCALAPPDATA%\\Aria\\Logs\\backend.log), righe «TU: ...»
         (le righe con solo «(12 caratteri)», la modalita' interprete, non contano); doppioni tolti; --frasi FILE (una frase per riga) al posto del registro;
  - tts: le risposte di Aria, righe «ARIA: ...» dello stesso registro, o --frasi FILE.
Con --limit N si prendono le ultime N.

Motori: stt «apple» (il riconoscimento del Mac, come lo usa Aria; solo su Mac) e «whisper:REPO» (mlx-whisper); llm «REPO» (mlx-lm, con il ciclo di conversazione VERO di Aria:
scripts/naturalezza.py run_scene, e una cartella ~/.aria temporanea: la tua memoria non si tocca); tts «pocket», «qwen» o «zonos» (anche «pocket:lola»: con la voce).
Il banco non scarica nulla: i modelli devono essere gia' sul Mac.

Per ogni motore misura i tempi (mediana e 90%), la memoria di picco e quante risposte sono vuote; poi scrive nella cartella di uscita
(di fabbrica ~/Desktop/banco-modelli/<stt|llm|tts>-<data>/): risultati.json, alla_cieca.html (la pagina del voto, A e B tirati a sorte da che parte stanno), chiave.json e l'audio.
Apri alla_cieca.html, scegli, premi «Salva le scelte» (scarica scelte.json nella stessa cartella), poi: python scripts/banco_modelli.py voti CARTELLA

Memoria: per i programmi a parte (riconoscimento di Apple, voci Qwen e ZONOS) e' il picco del loro processo; per i modelli dentro il banco (Whisper, chatbot) il picco di
MLX se c'e', altrimenti quello del processo del banco (che e' cumulativo: il secondo motore non risulta mai piu' leggero del primo).
"""
from __future__ import annotations

import argparse
import asyncio
import datetime
import inspect
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
import unicodedata
import wave

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import alla_cieca                                               # noqa: E402

try:
    import resource
except ImportError:                                             # Windows
    resource = None

SOGLIA_P = 0.05


# ---------------------------------------------------------------- frasi

RIGA_LOG = re.compile(r"\baria\.conv\b\s*:?\s*(?:INFO\b\s*:?\s*)?(TU|ARIA)\b(?:\s*\([^)]*\))?\s*:\s?(.*)$")
RIGA_NUDA = re.compile(r"^\s*(TU|ARIA)\b(?:\s*\([^)]*\))?\s*:\s?(.*)$")
SOLO_CONTO = re.compile(r"^\(.*\bcaratter[ie]\)$", re.I)        # «(12 caratteri)», «(testo scritto da altri, 12 caratteri)»: il testo non e' nel registro


def frasi_dal_log(righe, chi: str) -> list[str]:
    """Le frasi di «TU» (le tue richieste) o di «ARIA» (le sue risposte) dal registro, nell'ordine, senza vuote, senza i soli conteggi di caratteri e senza doppioni."""
    visti, out = set(), []
    for r in righe:
        m = RIGA_LOG.search(r) or RIGA_NUDA.match(r)
        if not m or m.group(1) != chi:
            continue
        t = m.group(2).strip()
        if not t or SOLO_CONTO.match(t) or t in visti:
            continue
        visti.add(t)
        out.append(t)
    return out


def percorso_log() -> str:
    """Dove Aria scrive il registro del cervello (app/Sources/Aria/Paths.swift su Mac, windows/aria_win/paths.py su Windows)."""
    if sys.platform == "win32":
        base = os.environ.get("ARIA_LOCAL") or os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/AppData/Local"), "Aria")
        return os.path.join(base, "Logs", "backend.log")
    return os.path.expanduser("~/Library/Logs/Aria/backend.log")


def frasi_da_file(path: str) -> list[str]:
    with open(os.path.expanduser(path), encoding="utf-8") as f:
        visti, out = set(), []
        for r in f:
            t = r.strip()
            if t and t not in visti:
                visti.add(t)
                out.append(t)
        return out


def carica_frasi(chi: str, frasi: str | None, limit: int | None) -> list[str]:
    """Le frasi per llm («TU») e tts («ARIA»): --frasi FILE oppure il registro. Un messaggio chiaro (e basta) se non ce ne sono."""
    if frasi:
        try:
            out = frasi_da_file(frasi)
        except OSError:
            raise SystemExit(f"Non riesco a leggere il file delle frasi: {frasi}")
    else:
        p = percorso_log()
        try:
            with open(p, encoding="utf-8", errors="replace") as f:
                out = frasi_dal_log(f, chi)
        except OSError:
            raise SystemExit(f"Non trovo il registro di Aria ({p}): usa --frasi FILE (una frase per riga).")
    if limit:
        out = out[-limit:]
    if not out:
        raise SystemExit("Non ci sono frasi da provare: il registro non ne ha, usa --frasi FILE (una frase per riga).")
    return out


def carica_clip(cartella: str | None, limit: int | None) -> list[str]:
    """I WAV delle tue frasi (di fabbrica ~/.aria/utterances), i piu' recenti per ultimi."""
    d = os.path.expanduser(cartella or "~/.aria/utterances")
    if not os.path.isdir(d):
        raise SystemExit(f"Non trovo la cartella delle frasi registrate: {d}")
    wavs = sorted((os.path.join(d, n) for n in os.listdir(d) if n.lower().endswith(".wav")), key=lambda p: (os.path.getmtime(p), p))
    if limit:
        wavs = wavs[-limit:]
    if not wavs:
        raise SystemExit(f"Nessun file WAV in {d}.")
    return wavs


# ---------------------------------------------------------------- numeri

def mediana(v) -> float | None:
    v = list(v)
    return float(statistics.median(v)) if v else None


def p90(v) -> float | None:
    """Il valore sotto il quale sta il 90% (rango piu' vicino)."""
    v = sorted(v)
    return float(v[max(0, -(-9 * len(v) // 10) - 1)]) if v else None


def tempi(v) -> dict:
    v = [x for x in v if x is not None]
    r = lambda x: None if x is None else round(x, 3)             # noqa: E731
    return {"n": len(v), "mediana": r(mediana(v)), "p90": r(p90(v))}


def parole_norm(t: str) -> list[str]:
    """Le parole senza maiuscole e punteggiatura (gli accenti restano)."""
    return re.findall(r"[\w']+", unicodedata.normalize("NFC", t or "").lower().replace("’", "'"))


def distanza(a: list[str], b: list[str]) -> int:
    d = list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        prev, d[0] = d[0], i
        for j in range(1, len(b) + 1):
            cur = d[j]
            d[j] = min(d[j] + 1, d[j - 1] + 1, prev + (a[i - 1] != b[j - 1]))
            prev = cur
    return d[len(b)]


def tasso_diff(a: str, b: str) -> float:
    """Quota di parole diverse tra due testi (0 = uguali parola per parola, 1 = tutto diverso)."""
    x, y = parole_norm(a), parole_norm(b)
    n = max(len(x), len(y))
    return distanza(x, y) / n if n else 0.0


def mb_da_rusage(v: int) -> float:
    """ru_maxrss: byte su macOS, kilobyte su Linux."""
    return v / (1024 * 1024) if sys.platform == "darwin" else v / 1024


def picco_processo_mb() -> float | None:
    return round(mb_da_rusage(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss), 1) if resource else None


def picco_figli_mb() -> float | None:
    return round(mb_da_rusage(resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss), 1) if resource else None


def rss_pid_mb(pid: int | None) -> float | None:
    """La memoria in uso ORA da un processo (ps)."""
    if not pid or sys.platform == "win32":
        return None
    try:
        out = subprocess.run(["ps", "-o", "rss=", "-p", str(pid)], capture_output=True, text=True, timeout=5).stdout.strip()
        return round(int(out) / 1024, 1) if out else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def _mx_fn(*nomi):
    try:
        import mlx.core as mx
    except Exception:                                           # noqa: BLE001
        return None
    for n in nomi:
        f = getattr(mx, n, None) or getattr(getattr(mx, "metal", None), n.split(".")[-1], None)
        if callable(f):
            return f
    return None


def picco_mlx_mb() -> float | None:
    f = _mx_fn("get_peak_memory")
    try:
        return round(f() / (1024 * 1024), 1) if f else None
    except Exception:                                           # noqa: BLE001
        return None


def azzera_picco_mlx() -> None:
    f = _mx_fn("reset_peak_memory")
    try:
        if f:
            f()
    except Exception:                                           # noqa: BLE001
        pass


def libera_mlx() -> None:
    import gc
    gc.collect()
    f = _mx_fn("clear_cache")
    try:
        if f:
            f()
    except Exception:                                           # noqa: BLE001
        pass


# ---------------------------------------------------------------- audio

def leggi_wav(path: str) -> tuple[np.ndarray, int]:
    """Un WAV -> (campioni int16 mono, frequenza)."""
    with wave.open(path, "rb") as w:
        sr, ch, sw = w.getframerate(), w.getnchannels(), w.getsampwidth()
        raw = w.readframes(w.getnframes())
    if sw == 2:
        x = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
    elif sw == 1:
        x = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128) * 256
    elif sw == 4:
        x = np.frombuffer(raw, dtype=np.int32).astype(np.float32) / 65536
    else:
        raise ValueError("WAV non supportato")
    if ch > 1:
        x = x[: len(x) // ch * ch].reshape(-1, ch).mean(axis=1)
    return np.clip(x, -32768, 32767).astype(np.int16), sr


def a_16k(pcm: np.ndarray, sr: int) -> np.ndarray:
    if sr == 16000 or len(pcm) == 0:
        return pcm
    n = int(len(pcm) * 16000 / sr)
    return np.clip(np.interp(np.linspace(0, len(pcm) - 1, n), np.arange(len(pcm)), pcm.astype(np.float32)), -32768, 32767).astype(np.int16)


def scrivi_wav(path: str, pcm, sr: int) -> float:
    """Scrive un WAV mono a 16 bit; ritorna la durata in secondi."""
    x = np.asarray(pcm).reshape(-1)
    if x.dtype.kind == "f":
        x = (np.clip(x, -1, 1) * 32767).astype(np.int16)
    else:
        x = x.astype(np.int16)
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(int(sr))
        w.writeframes(x.tobytes())
    return len(x) / float(sr)


# ---------------------------------------------------------------- scheletro comune

async def _chiama(f, *a):
    r = f(*a)
    return await r if inspect.isawaitable(r) else r


async def _gancio(obj, nome: str, *a):
    """Chiama obj.nome(...) se c'e' (anche asincrono): le prese per aprire/chiudere/misurare dei motori veri; i finti non le hanno."""
    f = getattr(obj, nome, None)
    return await _chiama(f, *a) if callable(f) else None


def _nome(obj, default: str) -> str:
    return str(getattr(obj, "nome", None) or default)


def cartella_uscita(tipo: str, out: str | None) -> str:
    d = os.path.expanduser(out) if out else os.path.join(os.path.expanduser("~/Desktop/banco-modelli"), f"{tipo}-{datetime.datetime.now():%Y%m%d-%H%M}")
    os.makedirs(d, exist_ok=True)
    return d


def _salva(out_dir: str, ris: dict) -> None:
    with open(os.path.join(out_dir, "risultati.json"), "w", encoding="utf-8") as f:
        json.dump(ris, f, ensure_ascii=False, indent=1)


# ---------------------------------------------------------------- stt

async def run_stt(clips: list[str], eng_a, eng_b, out_dir: str, seed: int | None = None, nome_a: str | None = None, nome_b: str | None = None) -> dict:
    """Ogni motore (oggetto con `async transcribe(pcm, sr)`; facoltativi warmup/picco_mb/close) ascolta tutte le frasi, una dopo l'altra; poi pagina alla cieca."""
    os.makedirs(out_dir, exist_ok=True)
    nomi = {"a": nome_a or _nome(eng_a, "A"), "b": nome_b or _nome(eng_b, "B")}
    voci = []
    for i, p in enumerate(clips):
        pcm, sr = leggi_wav(p)
        fn = f"frase{i + 1:03d}.wav"
        shutil.copyfile(p, os.path.join(out_dir, fn))
        voci.append({"id": i + 1, "clip": fn, "durata_s": round(len(pcm) / sr, 2), "_pcm": a_16k(pcm, sr)})
    riass = {}
    for k, eng in (("a", eng_a), ("b", eng_b)):
        await _gancio(eng, "warmup")                                      # il caricamento non conta nei tempi
        errori = 0
        for v in voci:
            t0 = time.perf_counter()
            try:
                testo = str(await eng.transcribe(v["_pcm"], 16000) or "").strip()
            except Exception:                                             # noqa: BLE001
                testo, errori = "", errori + 1
                v["errore_" + k] = True
            v["tempo_" + k] = round(time.perf_counter() - t0, 3)
            v[k] = testo
            await _gancio(eng, "campiona")
        riass[k] = {"motore": nomi[k], "tempo_s": tempi([v["tempo_" + k] for v in voci]), "vuote": sum(1 for v in voci if not v[k]), "errori": errori,
                    "memoria_mb": await _gancio(eng, "picco_mb")}
        await _gancio(eng, "close")
    for v in voci:
        v["uguali"] = parole_norm(v["a"]) == parole_norm(v["b"])
        v["diff_parole"] = round(tasso_diff(v["a"], v["b"]), 3)
        del v["_pcm"]
    da_votare = [v for v in voci if not v["uguali"]]
    riass.update({"frasi": len(voci), "identiche": sum(1 for v in voci if v["uguali"]), "da_votare": len(da_votare),
                  "differenza_parole_pct": round(100 * statistics.mean(v["diff_parole"] for v in voci), 1) if voci else 0.0})
    items = [{"id": v["id"], "prompt": None, "prompt_audio": v["clip"], "a": {"text": v["a"]}, "b": {"text": v["b"]}} for v in da_votare]
    html_path = alla_cieca.scrivi(items, out_dir, "Banco dei modelli: riconoscimento vocale", "Quale trascrizione è giusta?", seed=seed)
    ris = {"tipo": "stt", "data": datetime.datetime.now().isoformat(timespec="seconds"), "a": nomi["a"], "b": nomi["b"], "riassunto": riass, "voci": voci}
    _salva(out_dir, ris)
    ris.update({"cartella": out_dir, "html": html_path})
    return ris


def stampa_stt(ris: dict) -> None:
    r = ris["riassunto"]
    print(f"{r['frasi']} frasi | identiche parola per parola: {r['identiche']} | differenza media tra A e B: {r['differenza_parole_pct']}% delle parole | da votare: {r['da_votare']}")
    for k in ("a", "b"):
        e = r[k]
        print(f"{k.upper()} ({e['motore']}): tempo mediana {e['tempo_s']['mediana']} s, 90% entro {e['tempo_s']['p90']} s | memoria di picco {e['memoria_mb']} MB | vuote {e['vuote']} | errori {e['errori']}")


# ---------------------------------------------------------------- llm

async def run_llm(frasi: list[str], reply_a, reply_b, out_dir: str, seed: int | None = None, nome_a: str | None = None, nome_b: str | None = None) -> dict:
    """reply_x(frase) -> (testo, secondi alla prima frase) (anche asincrona). Un motore alla volta: se ha apri()/chiudi()/picco_mb() (i modelli veri) si caricano e si liberano qui."""
    os.makedirs(out_dir, exist_ok=True)
    nomi = {"a": nome_a or _nome(reply_a, "A"), "b": nome_b or _nome(reply_b, "B")}
    voci = [{"id": i + 1, "frase": f} for i, f in enumerate(frasi)]
    riass = {}
    for k, rep in (("a", reply_a), ("b", reply_b)):
        await _gancio(rep, "apri")
        errori = 0
        for v in voci:
            t0 = time.perf_counter()
            try:
                testo, prima = await _chiama(rep, v["frase"])
                testo = str(testo or "").strip()
            except Exception:                                             # noqa: BLE001
                testo, prima, errori = "", None, errori + 1
                v["errore_" + k] = True
            v["tempo_" + k] = round(time.perf_counter() - t0, 3)
            v["prima_frase_" + k] = None if prima is None else round(float(prima), 3)
            v[k] = testo
        riass[k] = {"motore": nomi[k], "tempo_totale_s": tempi([v["tempo_" + k] for v in voci]),
                    "prima_frase_s": tempi([v["prima_frase_" + k] for v in voci]), "vuote": sum(1 for v in voci if not v[k]), "errori": errori,
                    "parole_medie": round(statistics.mean(len(parole_norm(v[k])) for v in voci), 1) if voci else 0.0,
                    "memoria_mb": await _gancio(rep, "picco_mb")}
        await _gancio(rep, "chiudi")
    for v in voci:
        v["uguali"] = parole_norm(v["a"]) == parole_norm(v["b"])
    da_votare = [v for v in voci if not v["uguali"] and v["a"] and v["b"]]
    riass.update({"frasi": len(voci), "identiche": sum(1 for v in voci if v["uguali"]), "da_votare": len(da_votare)})
    items = [{"id": v["id"], "prompt": v["frase"], "prompt_audio": None, "a": {"text": v["a"]}, "b": {"text": v["b"]}} for v in da_votare]
    html_path = alla_cieca.scrivi(items, out_dir, "Banco dei modelli: chatbot", "Quale risposta suona più da persona?", seed=seed)
    ris = {"tipo": "llm", "data": datetime.datetime.now().isoformat(timespec="seconds"), "a": nomi["a"], "b": nomi["b"], "riassunto": riass, "voci": voci}
    _salva(out_dir, ris)
    ris.update({"cartella": out_dir, "html": html_path})
    return ris


def stampa_llm(ris: dict) -> None:
    r = ris["riassunto"]
    print(f"{r['frasi']} frasi | risposte identiche: {r['identiche']} | da votare: {r['da_votare']}")
    for k in ("a", "b"):
        e = r[k]
        print(f"{k.upper()} ({e['motore']}): prima frase mediana {e['prima_frase_s']['mediana']} s (90% entro {e['prima_frase_s']['p90']} s) | "
              f"risposta intera mediana {e['tempo_totale_s']['mediana']} s | parole medie {e['parole_medie']} | memoria di picco {e['memoria_mb']} MB | vuote {e['vuote']} | errori {e['errori']}")


# ---------------------------------------------------------------- tts

async def run_tts(testi: list[str], voice_a, voice_b, out_dir: str, seed: int | None = None, nome_a: str | None = None, nome_b: str | None = None) -> dict:
    """Ogni voce (oggetto con `async synthesize(testo) -> (pcm, sr)`; facoltativi warmup/picco_mb/close) legge tutti i testi; l'audio finisce in out_dir."""
    os.makedirs(out_dir, exist_ok=True)
    nomi = {"a": nome_a or _nome(voice_a, "A"), "b": nome_b or _nome(voice_b, "B")}
    voci = [{"id": i + 1, "testo": t} for i, t in enumerate(testi)]
    riass = {}
    for k, voce in (("a", voice_a), ("b", voice_b)):
        await _gancio(voce, "warmup")
        errori = 0
        for v in voci:
            t0 = time.perf_counter()
            try:
                pcm, sr = await voce.synthesize(v["testo"])
                dt = time.perf_counter() - t0
                fn = f"frase{v['id']:03d}_{os.urandom(3).hex()}.wav"      # (nessun «_a»/«_b» nel nome: dalla pagina non si deve capire quale voce e')
                dur = scrivi_wav(os.path.join(out_dir, fn), pcm, sr)
                v.update({"audio_" + k: fn, "tempo_" + k: round(dt, 3), "durata_" + k: round(dur, 2), "rtf_" + k: round(dt / dur, 3) if dur else None})
            except Exception:                                             # noqa: BLE001
                errori += 1
                v.update({"audio_" + k: None, "tempo_" + k: round(time.perf_counter() - t0, 3), "durata_" + k: None, "rtf_" + k: None, "errore_" + k: True})
            await _gancio(voce, "campiona")
        riass[k] = {"voce": nomi[k], "tempo_s": tempi([v["tempo_" + k] for v in voci if v["audio_" + k]]),
                    "tempo_reale": tempi([v["rtf_" + k] for v in voci]), "errori": errori, "memoria_mb": await _gancio(voce, "picco_mb")}
        await _gancio(voce, "close")
    da_votare = [v for v in voci if v["audio_a"] and v["audio_b"]]
    riass.update({"frasi": len(voci), "da_votare": len(da_votare)})
    items = [{"id": v["id"], "prompt": v["testo"], "prompt_audio": None, "a": {"audio": v["audio_a"]}, "b": {"audio": v["audio_b"]}} for v in da_votare]
    html_path = alla_cieca.scrivi(items, out_dir, "Banco dei modelli: voce", "Quale voce suona meglio?", seed=seed)
    ris = {"tipo": "tts", "data": datetime.datetime.now().isoformat(timespec="seconds"), "a": nomi["a"], "b": nomi["b"], "riassunto": riass, "voci": voci}
    _salva(out_dir, ris)
    ris.update({"cartella": out_dir, "html": html_path})
    return ris


def stampa_tts(ris: dict) -> None:
    r = ris["riassunto"]
    print(f"{r['frasi']} frasi | da votare: {r['da_votare']}")
    for k in ("a", "b"):
        e = r[k]
        print(f"{k.upper()} ({e['voce']}): sintesi mediana {e['tempo_s']['mediana']} s (90% entro {e['tempo_s']['p90']} s) | tempo reale {e['tempo_reale']['mediana']}x "
              f"(sotto 1 = piu' veloce del parlato) | memoria di picco {e['memoria_mb']} MB | errori {e['errori']}")


# ---------------------------------------------------------------- voti

def verdetto(c: dict, nomi: dict | None = None) -> str:
    """«A: 7, B: 3, uguali: 2, senza voto: 0 (p = 0,34: troppo poche scelte per dirlo)»."""
    base = f"A: {c['a']}, B: {c['b']}, uguali: {c['pari']}, senza voto: {c['senza_voto']}"
    if c["p"] is None:
        return f"{base} (nessuna scelta tra A e B: niente da confrontare)"
    p = f"{c['p']:.2f}".replace(".", ",")
    if c["p"] < SOGLIA_P:
        chi = "A" if c["a"] > c["b"] else "B"
        nome = f" ({nomi[chi.lower()]})" if nomi and nomi.get(chi.lower()) else ""
        return f"{base} (p = {p}: differenza vera, meglio {chi}{nome})"
    return f"{base} (p = {p}: troppo poche scelte per dirlo)"


def cmd_voti(cartella: str) -> int:
    cartella = os.path.expanduser(cartella)
    try:
        c = alla_cieca.conta_cartella(cartella)
    except (OSError, ValueError):
        print(f"In {cartella} mi servono scelte.json (lo scarica la pagina con «Salva le scelte») e chiave.json.", file=sys.stderr)
        return 1
    nomi = None
    try:
        with open(os.path.join(cartella, "risultati.json"), encoding="utf-8") as f:
            r = json.load(f)
        nomi = {"a": r.get("a"), "b": r.get("b")}
        print(f"A = {nomi['a']}, B = {nomi['b']}")
    except (OSError, ValueError):
        pass
    print(verdetto(c, nomi))
    return 0


# ---------------------------------------------------------------- motori veri

def _senza_rete() -> None:
    os.environ.setdefault("HF_HUB_OFFLINE", "1")                 # il banco non scarica nulla


def _in_cache(repo: str) -> bool:
    try:
        from huggingface_hub import snapshot_download
        snapshot_download(repo, local_files_only=True)
        return True
    except Exception:                                            # noqa: BLE001
        return False


def isola_home() -> str:
    """Il banco del chatbot fa girare la memoria vera di Aria: la «casa» diventa una cartella temporanea (la tua ~/.aria non si tocca) e la cache di Hugging Face
    resta quella vera. DA CHIAMARE PRIMA di importare qualsiasi cosa di aria."""
    vera = os.path.expanduser("~")
    hf = os.environ.get("HF_HOME") or os.path.join(vera, ".cache", "huggingface")
    os.environ.setdefault("HF_HOME", hf)
    os.environ.setdefault("HF_HUB_CACHE", os.path.join(os.environ["HF_HOME"], "hub"))
    nuova = tempfile.mkdtemp(prefix="banco-modelli-home-")
    os.environ["HOME"] = nuova
    if sys.platform == "win32":
        os.environ["USERPROFILE"] = nuova
    return nuova


class MotoreStt:
    """Un riconoscimento vero di Aria, con le prese per misurare la memoria."""

    def __init__(self, nome: str, eng, pid=None, in_processo: bool = True):
        self.nome, self.eng, self._pid, self.in_processo = nome, eng, pid, in_processo
        self._picco = 0.0
        self._figli0 = picco_figli_mb()

    async def warmup(self) -> None:
        azzera_picco_mlx()
        f = getattr(self.eng, "warmup", None)
        if f:
            await f()

    async def transcribe(self, pcm, sr=16000):
        return await self.eng.transcribe(pcm, sr)

    def campiona(self) -> None:
        if not self.in_processo:
            proc = getattr(self.eng, "proc", None)
            self._picco = max(self._picco, rss_pid_mb(getattr(proc, "pid", None)) or 0.0)

    def picco_mb(self):
        if self.in_processo:
            return picco_mlx_mb() or picco_processo_mb()
        return self._picco or None

    def close(self) -> None:
        f = getattr(self.eng, "close", None)
        if f:
            f()
        if not self.in_processo:                                 # (il picco dei processi figli, se questo e' piu' grande di tutti i precedenti)
            ora = picco_figli_mb()
            if ora and (self._figli0 is None or ora > self._figli0):
                self._picco = max(self._picco, ora)


def crea_stt(spec: str) -> MotoreStt:
    if spec == "apple":
        if sys.platform != "darwin":
            raise SystemExit("Il riconoscimento di Apple c'è solo sul Mac: qui puoi provare solo «whisper:REPO».")
        from aria import i18n
        from aria import stt as S
        i18n.set_language("it")
        eng = S.AppleSTT({})
        if not os.path.exists(eng.helper):
            raise SystemExit("Manca il programma di supporto per il riconoscimento di Apple (si installa con app/install.sh).")
        return MotoreStt("apple", eng, in_processo=False)
    if spec.startswith("whisper:") and spec[8:]:
        repo = spec[8:]
        if not _in_cache(repo):
            raise SystemExit(f"Il modello {repo} non è sul Mac e il banco non scarica nulla: scaricalo prima.")
        from aria import i18n
        from aria import stt as S
        i18n.set_language("it")
        return MotoreStt(spec, S.MLXWhisperSTT({"model": repo}), in_processo=True)
    raise SystemExit(f"Motore di riconoscimento sconosciuto: «{spec}» (usa «apple» oppure «whisper:REPO»).")


class RispondeLlm:
    """Un chatbot vero (mlx-lm) che risponde con il ciclo di conversazione VERO di Aria (naturalezza.run_scene). Si carica in apri() e si libera in chiudi()."""

    def __init__(self, repo: str, seed: int = 7):
        self.nome, self.repo, self.seed = repo, repo, seed
        self.llm = None
        self._picco = None

    async def apri(self) -> None:
        import random
        from aria import i18n
        from aria.llm import make_llm
        i18n.set_language("it")
        random.seed(self.seed)
        try:
            import mlx.core as mx
            mx.random.seed(self.seed)
        except Exception:                                        # noqa: BLE001
            pass
        azzera_picco_mlx()
        mcfg = {"kind": "mlx-lm", "model": self.repo, "temperature": 0.65, "top_p": 0.92, "min_p": 0.05, "repetition_penalty": 1.05, "max_tokens": 240}
        if "gemma-4" in self.repo or "qwen3" in self.repo.lower():
            mcfg["chat_template_kwargs"] = {"enable_thinking": False}
        self.llm = make_llm(mcfg)
        _ = "".join([t async for t in self.llm.stream([{"role": "user", "content": "ciao"}], max_tokens=4)])       # caricamento: non conta nei tempi

    async def __call__(self, frase: str):
        import naturalezza as N
        rows = await N.run_scene(self.llm, [frase])
        r = next((r for r in rows if r.get("aria")), None)
        return (r["aria"], r.get("latency")) if r else ("", None)

    def picco_mb(self):
        return self._picco

    def chiudi(self) -> None:
        self._picco = picco_mlx_mb() or picco_processo_mb()
        self.llm = None
        libera_mlx()


class VocePrima:
    """Una voce vera di Aria (pocket, qwen o zonos), con le prese per misurare la memoria."""

    def __init__(self, nome: str, eng, kind: str):
        self.nome, self.eng, self.kind = nome, eng, kind
        self._picco = 0.0
        self._figli0 = picco_figli_mb()

    async def warmup(self) -> None:
        if self.kind == "pocket":
            await self.eng.warmup()
        else:
            await self.eng._start()                                  # (il processo della voce: parte e compila i kernel, fuori dai tempi)
        self.campiona()

    async def synthesize(self, text: str):
        return await self.eng.synthesize(text)

    def campiona(self) -> None:
        if self.kind != "pocket":
            proc = getattr(self.eng, "proc", None)
            self._picco = max(self._picco, rss_pid_mb(getattr(proc, "pid", None)) or 0.0)

    def picco_mb(self):
        return picco_processo_mb() if self.kind == "pocket" else (self._picco or None)

    def close(self) -> None:
        f = getattr(self.eng, "close", None)
        if f:
            f()
        if self.kind != "pocket":
            ora = picco_figli_mb()
            if ora and (self._figli0 is None or ora > self._figli0):
                self._picco = max(self._picco, ora)


def crea_voce(spec: str) -> VocePrima:
    kind, _, voce = spec.partition(":")
    from aria import i18n
    from aria import tts as T
    i18n.set_language("it")
    if kind == "pocket":
        return VocePrima(spec, T.PocketTTS({"voice": voce} if voce else {}), "pocket")
    if kind in ("qwen", "zonos"):
        cfg = {"voice_natural": voce} if voce else {}
        if kind == "qwen":
            eng = T.QwenTTS(cfg)
            eng._large_wanted = lambda: False                    # il modello piccolo di sempre: niente scelta (e niente download) di quello grande
        else:
            eng = T.ZonosTTS(cfg)
            if not eng.supported():
                raise SystemExit("La voce ZONOS non è usabile qui: serve un mlx-audio che la contenga (0.6.6 o più recente).")
        eng.enabled = lambda: True                               # nel banco la voce scelta e' sempre accesa (di solito la accendono i «poteri»)
        if not eng.downloaded():
            raise SystemExit(f"Il modello della voce {kind} non è sul Mac e il banco non scarica nulla: accendila prima dalle Impostazioni di Aria.")
        return VocePrima(spec, eng, kind)
    raise SystemExit(f"Voce sconosciuta: «{spec}» (usa pocket, qwen o zonos, anche con la voce: pocket:lola).")


# ---------------------------------------------------------------- riga di comando

def costruisci_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="Banco di prova dei modelli: confronta due motori sulle tue frasi, con tempi, memoria e voti alla cieca.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for nome, aiuto, a_help in (("stt", "riconoscimento vocale", "apple | whisper:REPO"), ("llm", "chatbot", "REPO mlx-lm"), ("tts", "voce", "pocket | qwen | zonos (anche pocket:lola)")):
        p = sub.add_parser(nome, help=aiuto)
        p.add_argument("--a", required=True, help=a_help)
        p.add_argument("--b", required=True, help=a_help)
        p.add_argument("--frasi", help="cartella di WAV (stt) o file con una frase per riga (llm, tts)" if nome != "stt" else "cartella di WAV (di fabbrica ~/.aria/utterances)")
        p.add_argument("--dir", help="cartella di uscita (di fabbrica ~/Desktop/banco-modelli/<tipo>-<data>)")
        p.add_argument("--limit", type=int, help="solo le ultime N frasi")
    v = sub.add_parser("voti", help="conta le scelte fatte nella pagina")
    v.add_argument("cartella")
    return ap


def _fine(ris: dict) -> None:
    print(f"\nCartella: {ris['cartella']}")
    print(f"apri alla_cieca.html, poi: python scripts/banco_modelli.py voti {ris['cartella']}")


def main(argv=None) -> int:
    args = costruisci_parser().parse_args(argv)
    if args.cmd == "voti":
        return cmd_voti(args.cartella)
    _senza_rete()
    if args.a == args.b:
        raise SystemExit("A e B sono lo stesso motore: scegline due diversi.")
    if args.cmd == "stt":
        clips = carica_clip(args.frasi, args.limit)                  # (le frasi e la cartella prima di tutto)
        out = cartella_uscita("stt", args.dir)
        print(f"{len(clips)} frasi registrate")
        a, b = crea_stt(args.a), crea_stt(args.b)
        ris = asyncio.run(run_stt(clips, a, b, out))
        stampa_stt(ris)
    elif args.cmd == "llm":
        frasi = carica_frasi("TU", args.frasi, args.limit)
        out = cartella_uscita("llm", args.dir)
        print(f"{len(frasi)} frasi")
        isola_home()                                                 # prima di importare qualsiasi cosa di aria
        ris = asyncio.run(_llm_vero(frasi, args.a, args.b, out))
        stampa_llm(ris)
    else:
        testi = carica_frasi("ARIA", args.frasi, args.limit)
        out = cartella_uscita("tts", args.dir)
        print(f"{len(testi)} frasi")
        a, b = crea_voce(args.a), crea_voce(args.b)
        ris = asyncio.run(run_tts(testi, a, b, out))
        stampa_tts(ris)
    _fine(ris)
    return 0


async def _llm_vero(frasi: list[str], repo_a: str, repo_b: str, out: str) -> dict:
    for r in (repo_a, repo_b):
        if not _in_cache(r):
            raise SystemExit(f"Il modello {r} non è sul Mac e il banco non scarica nulla: scaricalo prima.")
    return await run_llm(frasi, RispondeLlm(repo_a), RispondeLlm(repo_b), out)


if __name__ == "__main__":
    sys.exit(main())
