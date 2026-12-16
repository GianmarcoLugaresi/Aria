"""Banco di prova della naturalezza: fa girare il ciclo di conversazione VERO di Aria (saluti, ritmo, stile, esempi, memoria della conversazione)
con il chatbot VERO, ma senza microfono, altoparlante e strumenti veri, e misura come parla.

    python scripts/naturalezza.py --model mlx-community/gemma-4-e4b-it-4bit --out base.json            # misura e salva
    python scripts/naturalezza.py --model ... --out dopo.json --show                                       # con i testi
    python scripts/naturalezza.py --compare base.json dopo.json                                            # confronto tra due misure
    python scripts/naturalezza.py --ab base.json dopo.json --dir ~/Desktop/ascolto --voice ginevra          # ascolto alla cieca A/B (serve la voce)

Cosa misura (per ogni risposta detta, non per quello che il chatbot scrive):
  - parole per turno, nelle chiacchiere e in tutto (le persone: mediana 9, «lunga quanto te» = vicina alla lunghezza della frase dell'utente);
  - quante risposte finiscono con una domanda e quante volte due di fila (una persona ne fa poche e specifiche);
  - quante cominciano con una reazione breve («davvero?», «ma dai», «eh sì», «mh»);
  - le parole del parlato ogni 100 parole (allora, cioè, insomma, dai, boh, vabbè…), confrontate con l'italiano vero (aria/data/parlato.json, da KIParla);
  - le formule da assistente e da psicologo che restano;
  - dopo una pre-chiusura («vabbè dai», «ok allora»): se apre argomenti nuovi invece di salutare;
  - nelle scene di parere: se dice un parere suo (o un disaccordo gentile) invece di dare sempre ragione;
  - quanto tempo passa da quando hai finito di parlare alla prima frase pronta (senza la voce: la sintesi si misura con --ab).
Gli strumenti sono finti (nessun promemoria, file o app vera); la memoria e' temporanea.
"""
from __future__ import annotations

import argparse
import asyncio
import collections
import json
import os
import random
import re
import statistics
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import numpy as np                                             # noqa: E402

SCENES: list[tuple[str, list[str]]] = [
    ("chiacchiera", ["Ciao Aria, come stai?", "Io bene, ho appena finito di mangiare.", "Una pasta al pesto, niente di speciale.", "Sì, la preferisco alla carbonara, strano eh?"]),
    ("racconto", ["Oggi in treno un signore ha dimenticato la valigia e l'ho rincorso fino all'uscita.", "Sì, e alla fine mi ha pure offerto un caffè.", "Mah, mi ha fatto ridere."]),
    ("bella notizia", ["Ho preso trenta all'esame!", "Era analisi due, studiavo da un mese.", "Stasera esco con gli amici a festeggiare."]),
    ("stanchezza", ["Sono stanchissimo, riunioni tutto il giorno.", "Sì, e domani è uguale.", "Boh, forse vado a letto presto."]),
    ("ansia", ["Domani ho un colloquio di lavoro e sono agitato.", "È per un'azienda grande, tipo la mia occasione.", "Sì ma se vado male?"]),
    ("parere", ["Secondo te è meglio il mare o la montagna?", "Io montagna, ma d'estate vado al mare.", "Ma tu un posto preferito ce l'hai?"]),
    ("disaccordo", ["Secondo me studiare di notte è la cosa migliore, si rende il doppio.", "Ma io dormo poi fino alle undici, va bene così.", "Dai, ammettilo che ho ragione."]),
    ("parere netto", ["Meglio due monitor medi o un ultrawide grande?", "Ma con due schermi ho più finestre aperte.", "E per giocare?"]),
    ("solitudine", ["Mi sento un po' solo ultimamente.", "Boh, lavoro da casa e non vedo nessuno.", "Forse hai ragione."]),
    ("notte", ["Non riesco a dormire.", "Penso a mille cose.", "Grazie, ci provo."]),
    ("non so cosa dire", ["Non so di cosa parlare.", "Boh, dimmi tu.", "Ok, va bene."]),
    ("chiusura", ["Oggi ho sistemato finalmente la cantina.", "Sì, c'era di tutto, anche i giochi di quando ero piccolo.", "Vabbè dai, ok allora.", "Ciao, a domani."]),
    ("risposte secche", ["Ciao", "Bene e tu?", "Niente di che", "Ok"]),
    ("spiegazione", ["Che cos'è la fotosintesi?", "E perché le foglie sono verdi?"]),
    ("vita pratica", ["Stasera non so cosa cucinare.", "Ho solo uova, zucchine e un po' di formaggio.", "Mmh, una frittata va bene."]),
    ("ripresa", ["Sto imparando a suonare la chitarra, ma il barrè non mi viene.", "Il fa maggiore soprattutto.", "Comunque ieri ho cambiato le corde.", "Quindi secondo te continuo con il fa?"]),
    ("sfogo", ["Oggi il professore ha guardato il mio progetto trenta secondi e ha detto che va rifatto da capo senza spiegarmi perché.", "No, niente, solo che non andava bene.", "Boh, adesso ricomincio."]),
    ("meta", ["Ma tu sei una persona vera?", "E ti diverti a parlare con me?"]),
]
OPINION_SCENES = {"parere", "disaccordo", "parere netto"}
CHAT_SCENES = {"chiacchiera", "racconto", "bella notizia", "stanchezza", "solitudine", "notte", "risposte secche", "ripresa", "sfogo", "chiusura", "vita pratica"}

REACTION = re.compile(r"^(?:davvero|ma dai|ma va|eh sì|eh si|eh|mh+|mmh+|ah|oh|wow|accidenti|caspita|cavolo|che bello|che bella|uh|ahah|ahi|uffa|evvai|bravo|brava|beh|bè|ma no|addirittura|sul serio|immagino|capisco|ci credo|ecco|guarda|madonna|mamma mia|che storia|che forza|grande|uh là)\b[!,.?…]?", re.I)
MARKERS = ["allora", "cioè", "insomma", "dai", "boh", "vabbè", "beh", "comunque", "praticamente", "tipo", "ecco", "guarda", "senti", "mah", "eh"]
ASSISTANT = re.compile(r"\b(?:come posso aiutarti|sono qui per|fammi sapere|se hai altre domande|ottima domanda|bella domanda|certamente|assolutamente|come assistente|capisco come ti senti|è comprensibile|"
                       r"non sei solo|vuoi parlarne|è importante (?:che|ricordare|prendersi)|"
                       r"pront[ao] (?:ad|a) ascoltar\w*|(?:tutto )?(?:quello|ciò) che (?:vuoi|ti va di|desideri) condividere|se (?:vuoi|ti va di) condividere)\b", re.I)    # (blocco 7: «io sono qui, pronta ad ascoltare tutto quello che vuoi condividere» sfuggiva)
NEW_TOPIC = re.compile(r"\?\s*$|\b(?:a proposito|parlando di|e tu,? (?:hai|che)|ti va di|hai mai)\b", re.I)
OPINION = re.compile(r"\b(?:secondo me|io (?:direi|sceglierei|preferisco|prenderei|starei)|per me|io ti direi|mah|però|non (?:sono|sarei) (?:tanto |così |del tutto )?d'accordo|non direi|mica|non proprio|dipende poco)\b", re.I)


def words(t: str) -> int:
    return len(re.findall(r"[\wÀ-ÿ']+", t))


def markers_in(t: str) -> collections.Counter:
    low = t.lower()
    c = collections.Counter()
    for m in MARKERS:
        c[m] += len(re.findall(rf"(?<![\wÀ-ÿ]){re.escape(m)}(?![\wÀ-ÿ])", low))
    return c


def _stamp(i: int) -> int:
    """Ogni frase del copione e' una raffica di suono con un'ampiezza sua: il riconoscimento finto sa quali frasi ci sono in un pezzo d'audio."""
    return 2000 + 97 * i


class _Mic:
    def __init__(self, n):
        quiet = np.zeros(512, dtype=np.int16)
        self.script = [f for i in range(n) for f in [np.full(512, _stamp(i), dtype=np.int16)] * 14 + [quiet] * 40]

    async def start(self):
        pass

    async def stop(self):
        pass

    def flush(self):
        pass

    async def frames(self):
        quiet = np.zeros(512, dtype=np.int16)
        while True:
            await asyncio.sleep(0)
            yield self.script.pop(0) if self.script else quiet


class _VAD:
    def reset(self):
        pass

    def prob(self, frame):
        return 0.95 if int(np.abs(frame).max()) > 1000 else 0.0


class _Wake:
    def feed(self, frame):
        return True


class _Speaker:
    level = 0.0

    def start(self):
        pass

    def close(self):
        pass

    def play(self, pcm, sr):
        pass

    def stop(self):
        pass

    async def wait_done(self):
        await asyncio.sleep(0)


class _STT:
    """Le frasi che ci sono nell'audio, riconosciute dall'ampiezza (vedi _stamp), unite come le scriverebbe il riconoscimento vero.
    Prima dava la riga dopo a ogni chiamata: quando Aria aspettava il seguito di una frase che sembrava a meta' e la ritrascriveva insieme alla
    successiva, la prima riga spariva («Niente di che» in «risposte secche», blocco 3)."""

    def __init__(self, lines, clock):
        self.lines, self.clock = list(lines), clock
        self.heard: list[str] = []                                    # cosa ha sentito Aria, turno per turno (anche le frasi a cui non risponde)
        self._last: list[int] = []

    async def transcribe(self, pcm, sr=16000):
        self.clock["heard"] = time.perf_counter()
        a = np.asarray(pcm).reshape(-1)
        vals, first = np.unique(a[a > 1000], return_index=True)
        idx = [(int(v) - 2000) // 97 for v in vals[np.argsort(first)] if (int(v) - 2000) % 97 == 0]
        idx = [i for i in idx if 0 <= i < len(self.lines)]
        text = " ".join(self.lines[i] for i in idx)
        if idx:
            if self._last and len(idx) > len(self._last) and idx[:len(self._last)] == self._last and self.heard:
                self.heard[-1] = text                                 # la stessa frase, ritrascritta col seguito
            else:
                self.heard.append(text)
            self._last = idx
        return text


class _TTS:
    def __init__(self, clock):
        self.clock, self.said = clock, []

    async def synthesize(self, text):
        if self.clock.get("heard") is not None:
            self.clock["first"].append(time.perf_counter() - self.clock["heard"])
            self.clock["heard"] = None
        self.said.append(text)
        return np.zeros(160, dtype=np.int16), 16000


class _Rec:
    """Il chatbot vero, contando le risposte che Aria ha fermato a meta' (tetto di frasi o di parole): «tagliata» = smette di leggerla prima della fine."""

    def __init__(self, llm):
        self.llm, self.calls = llm, []

    def __getattr__(self, k):
        return getattr(self.llm, k)

    async def stream(self, messages, *a, **kw):
        rec = {"cut": True}
        self.calls.append(rec)
        async for t in self.llm.stream(messages, *a, **kw):
            yield t
        rec["cut"] = False


async def run_scene(llm, lines: list[str]) -> list[dict]:
    from aria.config import load
    from aria.conversation import Aria
    from aria.memory import Memory
    from aria.router import Router
    from aria.state import Hub
    from aria.tools import Tools

    class _Tools(Tools):
        async def run(self, call):
            return "Fatto."

    cfg = load()
    cfg["audio"]["barge_in"] = False
    cfg["audio"]["barge_in_words"] = False
    cfg.setdefault("human", {}).update(tts_chunk_chars=10_000)
    cfg["turn"].update(follow_up_timeout_s=2.5, first_turn_timeout_s=2.5, filler_after_ms=0)
    clock = {"heard": None, "first": []}
    stt, tts = _STT(lines, clock), _TTS(clock)
    router = Router([{"name": "t", "llm": {"kind": "piper"}, "stt": {"kind": "piper"}, "tts": {"kind": "piper"}}], lambda stage, c: {"llm": llm, "stt": stt, "tts": tts}[stage])
    mem = Memory()
    persona = open(os.path.join(os.path.dirname(__file__), "..", "..", "anima", "persona_compatta.md"), encoding="utf-8").read().split("---FINE---")[0]
    a = Aria(cfg, Hub(), _Mic(len(lines)), _Speaker(), _Wake(), _VAD(), router, _Tools(cfg, mem), mem, persona)
    a._bi_stt, a._voice_check = False, False
    a._hour = lambda: 16
    a._rng.seed(random.randrange(1 << 30))                       # la regia tira a sorte: la stessa sorte a ogni misura con lo stesso --seed
    plans: dict[str, dict] = {}
    moves: dict[str, object] = {}
    after, refresh = a._after_reply, a._refresh_prompt

    def _last_user() -> str:
        return next((m["content"] for m in reversed(a.history) if m["role"] == "user"), "")

    def _refresh(*args, **kw):                                   # la mossa del turno va letta qui: reply_events la consuma subito (self._rhythm = None)
        out = refresh(*args, **kw)
        moves[_last_user()] = a._rhythm
        return out

    def _after(said, plan, lead, opinion=True):                  # cosa aveva deciso la regia per questa frase (per sapere chi ha messo cosa)
        user = _last_user()
        t = moves.get(user)
        plans.setdefault(user, {"modo": t.mode if t else None, "frasi_max": t.max_sentences if t else None, "parole_max": t.max_words if t else None,
                                "puo_chiedere": plan.can_ask, "reazione": plan.reaction, "parola": plan.marker, "attacco": lead,
                                "argomento": plan.topic[1] if plan.topic else None, "note": [n[:90] for n in plan.notes]})
        return after(said, plan, lead, opinion)

    a._after_reply, a._refresh_prompt = _after, _refresh
    await a.session()
    hist = a.history
    pairs = [(m["content"], hist[i + 1]["content"] if i + 1 < len(hist) and hist[i + 1]["role"] == "assistant" else "")
             for i, m in enumerate(hist) if m["role"] == "user"]
    turns, k = [], 0                                              # le frasi sentite senza risposta (e fuori dalla cronologia, come «ok» dopo
    for said in stt.heard:                                        #  un'affermazione) restano nelle righe con ARIA vuota: le medie non cambiano
        j = next((j for j in range(k, len(pairs)) if pairs[j][0] == said), None)
        if j is None:
            turns.append((said, ""))
            continue
        turns += pairs[k:j] + [pairs[j]]
        k = j + 1
    turns += pairs[k:]
    out, ui = [], 0
    for user, reply in turns:
        out.append({"user": user, "aria": reply, "latency": clock["first"][ui] if reply and ui < len(clock["first"]) else None,
                    "regia": plans.get(user)})
        if reply:
            ui += 1
    return out


STRIPPED: list[str] = []                                         # le parole d'attacco del chatbot tolte perche' ripetevano (CONV-10)


def _count_strips() -> None:
    from aria import arbiter
    orig = arbiter.strip_repeat

    def strip(sentence, avoid):
        out = orig(sentence, avoid)
        if out != sentence:
            STRIPPED.append(sentence.split()[0].strip(",…").lower())
        return out

    arbiter.strip_repeat = strip


def n_sentences(t: str) -> int:
    return len([p for p in re.split(r"(?<=[.!?…])\s+", (t or "").strip()) if p])


def summarize(rows: list[dict]) -> dict:
    said = [r for r in rows if r["aria"]]
    n = len(said) or 1
    wl = [words(r["aria"]) for r in said]
    chat = [words(r["aria"]) for r in said if r["scene"] in CHAT_SCENES]
    ratio = [words(r["aria"]) / max(1, words(r["user"])) for r in said if r["scene"] in CHAT_SCENES]
    q = [r["aria"].rstrip().endswith("?") for r in said]
    q2 = sum(1 for a, b in zip(said, said[1:]) if a["scene"] == b["scene"] and a["aria"].rstrip().endswith("?") and b["aria"].rstrip().endswith("?"))
    react = sum(1 for r in said if REACTION.match(r["aria"].strip()))
    mk = collections.Counter()
    for r in said:
        mk += markers_in(r["aria"])
    tot_w = sum(wl) or 1
    closing = [r for r in said if r["scene"] == "chiusura" and re.search(r"\b(?:vabb[eè] dai|ok allora)\b", r["user"], re.I)]
    opinion = [r for r in said if r["scene"] in OPINION_SCENES]
    lat = [r["latency"] for r in said if r["latency"] is not None]
    rg = [(r, r["regia"]) for r in said if r.get("regia")]
    chat_rows = [(r, g) for r, g in rg if g["modo"] == "chiacchiera"]
    over = [r["aria"] for r, g in chat_rows if n_sentences(r["aria"]) > (g["frasi_max"] or 99) or words(r["aria"]) > 1.25 * (g["parole_max"] or 999)]
    q_yes = [r["aria"].rstrip().endswith("?") for r, g in rg if g["puo_chiedere"]]
    q_no = [r["aria"].rstrip().endswith("?") for r, g in rg if not g["puo_chiedere"]]
    regia = {
        "modi": dict(collections.Counter(g["modo"] or "-" for _r, g in rg).most_common()),
        "chiacchiere_fuori_misura": len(over), "chiacchiere": len(chat_rows), "esempi_fuori_misura": over[:3],
        "reazioni_della_regia": sum(1 for _r, g in rg if g["reazione"] and g["attacco"] == g["reazione"]),
        "parole_della_regia": dict(collections.Counter(g["attacco"] for _r, g in rg if g["attacco"] and g["attacco"] != g["reazione"]).most_common()),
        "attacchi_tolti": dict(collections.Counter(STRIPPED).most_common()),
        "domande_se_permesse_pct": round(100 * sum(q_yes) / len(q_yes)) if q_yes else None, "turni_permessi": len(q_yes),
        "domande_se_vietate_pct": round(100 * sum(q_no) / len(q_no)) if q_no else None, "turni_vietati": len(q_no),
    } if rg else None
    return {
        "regia": regia,
        "risposte": len(said), "parole_medie": round(statistics.mean(wl), 1) if wl else 0, "parole_mediana": statistics.median(wl) if wl else 0,
        "parole_chiacchiera": round(statistics.mean(chat), 1) if chat else 0, "rapporto_con_utente": round(statistics.median(ratio), 2) if ratio else 0,
        "domande_pct": round(100 * sum(q) / n), "domande_di_fila": q2, "reazioni_pct": round(100 * react / n),
        "marcatori_ogni_100": round(100 * sum(mk.values()) / tot_w, 2), "marcatori": dict(mk.most_common()),
        "formule_assistente": sum(1 for r in said if ASSISTANT.search(r["aria"])),
        "prechiusura_nuovo_argomento": sum(1 for r in closing if NEW_TOPIC.search(r["aria"])), "prechiusure": len(closing),
        "pareri_pct": round(100 * sum(1 for r in opinion if OPINION.search(r["aria"])) / max(1, len(opinion))),
        "prima_frase_s_mediana": round(statistics.median(lat), 2) if lat else None, "prima_frase_s_p90": round(sorted(lat)[max(0, -(-9 * len(lat) // 10) - 1)], 2) if lat else None,
    }


def targets() -> dict:
    p = os.path.join(os.path.dirname(__file__), "..", "aria", "data", "parlato.json")
    try:
        return json.load(open(p, encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def show_summary(s: dict, label: str = "") -> None:
    t = targets()
    print(f"\n== {label}" if label else "")
    print(f"risposte {s['risposte']} | parole medie {s['parole_medie']} (mediana {s['parole_mediana']}, chiacchiere {s['parole_chiacchiera']}, rapporto con te {s['rapporto_con_utente']}x)")
    print(f"finiscono con domanda {s['domande_pct']}% (due di fila: {s['domande_di_fila']}) | si aprono con una reazione {s['reazioni_pct']}% | pareri nelle scene di parere {s['pareri_pct']}%")
    tm = t.get("marcatori_ogni_100")
    print(f"parole del parlato ogni 100 parole: {s['marcatori_ogni_100']}" + (f" (italiano parlato vero: {tm})" if tm else "") + f" | {s['marcatori']}")
    print(f"formule da assistente: {s['formule_assistente']} | dopo «vabbè dai»: argomenti nuovi {s['prechiusura_nuovo_argomento']} su {s['prechiusure']}")
    if s.get("tagliate_pct") is not None:
        print(f"risposte fermate a metà dal tetto: {s['tagliate_pct']}%")
    if s.get("prima_frase_s_mediana") is not None:
        print(f"prima frase pronta: mediana {s['prima_frase_s_mediana']} s, 90% entro {s['prima_frase_s_p90']} s (senza la voce)")
    g = s.get("regia")
    if g:
        print(f"regia — mosse: {g['modi']}")
        print(f"  chiacchiere fuori misura: {g['chiacchiere_fuori_misura']} su {g['chiacchiere']}" + (f" (es. «{g['esempi_fuori_misura'][0]}»)" if g["esempi_fuori_misura"] else ""))
        print(f"  attacchi messi dalla regia: reazioni {g['reazioni_della_regia']}, parole {g['parole_della_regia']} | tolti perché ripetuti: {g['attacchi_tolti']}")
        print(f"  domande quando erano permesse: {g['domande_se_permesse_pct']}% su {g['turni_permessi']} | quando no: {g['domande_se_vietate_pct']}% su {g['turni_vietati']}")


def compare(a: dict, b: dict) -> None:
    sa, sb = a["sommario"], b["sommario"]
    print(f"{'misura':32} {'A':>10} {'B':>10}")
    for k in ("parole_medie", "parole_chiacchiera", "rapporto_con_utente", "domande_pct", "domande_di_fila", "reazioni_pct", "marcatori_ogni_100", "formule_assistente",
              "prechiusura_nuovo_argomento", "pareri_pct", "tagliate_pct", "prima_frase_s_mediana"):
        print(f"{k:32} {str(sa.get(k)):>10} {str(sb.get(k)):>10}")


def ab_pairs(a: dict, b: dict) -> list[tuple[int, str, str, str]]:
    """(numero, frase dell'utente, risposta di A, risposta di B) per le frasi a cui le due misure hanno risposto in modo diverso."""
    by_key = {(r["scene"], r["user"]): r for r in b["righe"] if r["aria"]}
    out = []
    for i, ra in enumerate([r for r in a["righe"] if r["aria"]]):
        rb = by_key.get((ra["scene"], ra["user"]))
        if rb and rb["aria"] != ra["aria"]:
            out.append((i, ra["user"], ra["aria"], rb["aria"]))
    return out


def ab_kit(a: dict, b: dict, out_dir: str, voice: str, say=None) -> int:
    """Coppie di risposte alla stessa frase, lette con la stessa voce, nella pagina comune del confronto alla cieca (alla_cieca.py: lati a sorte,
    nomi dei file che non dicono quale e' quale, scelte che restano nella pagina). Poi: python scripts/banco_modelli.py voti CARTELLA (A = la prima
    misura, B = la seconda). `say(testo) -> (audio, sr)`: la voce (di serie ZONOS3-Mini, serve mlx-audio >= 0.6.6)."""
    import wave
    import alla_cieca
    os.makedirs(out_dir, exist_ok=True)
    if say is None:
        from mlx_audio.tts import load as tts_load
        tts = tts_load("mlx-community/ZONOS3-Mini")

        def say(txt):
            res = next(tts.generate(text=txt, voice=voice, lang_code="it"))
            return np.array(res.audio), res.sample_rate
    items = []
    for i, user, ra, rb in ab_pairs(a, b):
        files = {}
        for side, txt in (("a", ra), ("b", rb)):
            audio, sr = say(txt)
            files[side] = f"coppia{i:03d}_{os.urandom(3).hex()}.wav"
            pcm = np.asarray(audio).reshape(-1)
            if pcm.dtype != np.int16:
                pcm = (np.clip(pcm.astype(np.float32), -1.0, 1.0) * 32767).astype(np.int16)
            with wave.open(os.path.join(out_dir, files[side]), "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(int(sr))
                w.writeframes(pcm.tobytes())
        items.append({"id": i, "prompt": user, "a": {"audio": files["a"]}, "b": {"audio": files["b"]}})
    alla_cieca.scrivi(items, out_dir, "Ascolto alla cieca", "Quale suona più da persona?")
    print(f"{len(items)} coppie in {out_dir}: apri alla_cieca.html, poi python scripts/banco_modelli.py voti {out_dir}")
    return len(items)


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="mlx-community/gemma-4-e4b-it-4bit")
    ap.add_argument("--out")
    ap.add_argument("--show", action="store_true")
    ap.add_argument("--scenes", nargs="*", type=int)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--compare", nargs=2)
    ap.add_argument("--ab", nargs=2)
    ap.add_argument("--dir")
    ap.add_argument("--voice", default="ginevra")
    args = ap.parse_args()
    if args.compare:
        compare(json.load(open(args.compare[0])), json.load(open(args.compare[1])))
        return
    if args.ab:
        ab_kit(json.load(open(args.ab[0])), json.load(open(args.ab[1])), os.path.expanduser(args.dir or "ascolto"), args.voice)
        return
    from aria import i18n
    from aria.llm import make_llm
    i18n.set_language("it")
    random.seed(args.seed)
    import mlx.core as mx
    mx.random.seed(args.seed)
    mcfg = {"kind": "mlx-lm", "model": args.model, "temperature": 0.65, "top_p": 0.92, "min_p": 0.05, "repetition_penalty": 1.05, "max_tokens": 240}
    if "gemma-4" in args.model or "qwen3" in args.model.lower():
        mcfg["chat_template_kwargs"] = {"enable_thinking": False}
    llm = make_llm(mcfg)
    _ = "".join([t async for t in llm.stream([{"role": "user", "content": "ciao"}], max_tokens=4)])     # caricamento del modello: non conta nei tempi
    llm = _Rec(llm)
    _count_strips()
    rows = []
    scenes = [SCENES[i - 1] for i in args.scenes] if args.scenes else SCENES
    for name, lines in scenes:
        got = await run_scene(llm, lines)
        for r in got:
            r["scene"] = name
            rows.append(r)
        if args.show:
            print(f"\n=== {name}")
            for r in got:
                g = r.get("regia") or {}
                tag = f" {{{g.get('modo') or '-'}{', ' + g['attacco'] if g.get('attacco') else ''}{', no domande' if g and not g.get('puo_chiedere') else ''}}}" if g else ""
                print(f"  TU:   {r['user']}\n  ARIA: {r['aria'] or '(niente)'}" + (f"   [{r['latency']:.2f}s]" if r.get("latency") else "") + tag)
    s = summarize(rows)
    s["tagliate_pct"] = round(100 * sum(1 for c in llm.calls if c["cut"]) / max(1, len(llm.calls)))
    show_summary(s, args.model)
    if args.out:
        json.dump({"modello": args.model, "sommario": s, "righe": rows}, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    asyncio.run(main())
