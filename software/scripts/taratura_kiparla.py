"""CONV-16: taratura sull'italiano parlato vero (KIParla, CC BY-NC-SA 4.0). Dalle trascrizioni ricava SOLO numeri: nessuna frase viene tenuta o stampata.

    python scripts/taratura_kiparla.py CARTELLA_KIPARLA              # stampa il rapporto
    python scripts/taratura_kiparla.py CARTELLA_KIPARLA --scrivi     # e scrive aria/data/parlato.json (letto da arbiter.py e da naturalezza.py)

CARTELLA_KIPARLA contiene linear-enriched/*.txt (una conversazione per file, una unita' di trascrizione per riga: «codice-parlante trascrizione»)
e, se c'e', metadata/conversations.tsv (colonne lette per nome: code, type).
Un TURNO = unita' consecutive dello stesso parlante (approssimazione: le righe sono in ordine di inizio). Le unita' senza parole (risate, xxx, solo pause) si saltano.
"""
from __future__ import annotations

import argparse
import csv
import datetime
import json
import math
import re
import statistics
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aria import arbiter  # noqa: E402
from aria.textutil import normalize  # noqa: E402

FONTE = "KIParla (CC BY-NC-SA 4.0): solo numeri, nessuna frase"
USCITA = Path(__file__).resolve().parent.parent / "aria" / "data" / "parlato.json"
LUNGO = 8                                                   # un turno «lungo» (come le risposte del chatbot): 8 parole o piu'
ALTRI = ("eh", "ah", "no", "si", "ok", "comunque", "niente", "praticamente", "tipo", "quindi", "pero", "ma", "e")
REAZIONI = {"ah", "eh", "mh", "si", "no", "ok", "certo", "davvero", "madai", "vabbe", "esatto", "infatti", "appunto", "bene", "perfetto"}
ALIAS = {"be": "beh", "okay": "ok", "mhm": "mh", "mmh": "mh", "mhh": "mh", "uhm": "mh"}


def marcatori_aria() -> set[str]:
    """Le parole del parlato di Aria (normalizzate): primo termine di ogni voce di MARKERS («Ma dai,» resta «ma dai») + EXTRA_MARKERS."""
    voci = {normalize(m) for pool in arbiter.MARKERS.values() for m in pool}
    return {v for v in voci | set(arbiter.EXTRA_MARKERS) if v}


# ------------------------------------------------------------------ pulizia di una unita'
def pulisci(testo: str) -> tuple[list[tuple[str, bool]], str]:
    """-> ([(parola, interrotta)], finale): finale = «.» discendente, «?» ascendente, «,» debolmente ascendente, «» nessuno."""
    t = re.sub(r"\(\([^)]*(\)\)|$)", " ", testo)                # ((risate)): non verbale
    t = re.sub(r"\(\s*[\d.,]*\s*\)", " ", t)                    # (.) e (0.5): pause
    t = re.sub(r"[\[\]°<>()=:@]", "", t)                        # sovrapposizioni, volume, ritmo, dubbio (le parole restano), legami, allungamenti, nomi
    t = t.rstrip()
    finale = t[-1] if t[-1:] in (".", "?", ",") else ""
    parole = []
    for w in re.sub(r"[^\w'’~]+", " ", t).split():
        interrotta = w.endswith("~")
        w = w.strip("~_").replace("’", "'").lower()
        if w != "è":
            w = "".join(c for c in unicodedata.normalize("NFKD", w) if not unicodedata.combining(c))
        w = ALIAS.get(w.strip("'"), w.strip("'"))
        if w and w != "xxx":
            parole.append((w, interrotta))
    return parole, finale


def leggi_riga(riga: str) -> tuple[str, str] | None:
    riga = riga.strip("\r\n")
    if not riga.strip():
        return None
    parti = riga.split("\t", 1) if "\t" in riga else riga.strip().split(None, 1)
    if len(parti) < 2 or not parti[1].strip() or len(parti[0].strip()) > 12:
        return None
    return parti[0].strip(), parti[1]


def turni_file(path: Path) -> tuple[list[dict], int]:
    """-> (turni, unita'): ogni turno = {"parole": [...], "interrotta": bool, "finale": str}."""
    turni, unita, ultimo = [], 0, None
    for riga in path.read_text(encoding="utf-8", errors="replace").splitlines():
        r = leggi_riga(riga)
        if not r:
            continue
        unita += 1
        parole, finale = pulisci(r[1])
        if not parole:
            continue
        if r[0] == ultimo and turni:
            t = turni[-1]
            t["parole"] += [w for w, _ in parole]
            t["interrotta"], t["finale"] = parole[-1][1], finale
        else:
            turni.append({"parole": [w for w, _ in parole], "interrotta": parole[-1][1], "finale": finale})
        ultimo = r[0]
    return turni, unita


# ------------------------------------------------------------------ numeri
def percentile(v: list[int], p: int) -> int:
    v = sorted(v)
    return v[max(0, math.ceil(p / 100 * len(v)) - 1)] if v else 0


def conta(parole: list[str], aria: set[str]) -> tuple[int, str | None]:
    """-> (quante parole del parlato di Aria ci sono, quella che apre il turno o None)."""
    n, prima, i = 0, None, 0
    while i < len(parole):
        due = " ".join(parole[i:i + 2])
        if len(parole[i:i + 2]) == 2 and due in aria:
            m, passo = due, 2
        elif parole[i] in aria:
            m, passo = parole[i], 1
        else:
            i += 1
            continue
        n += 1
        prima = m if i == 0 else prima
        i += passo
    return n, prima


def quota(a: int, b: int) -> float:
    return round(a / b, 4) if b else 0.0


def numeri(turni: list[dict], aria: set[str]) -> dict:
    n = len(turni)
    lunghezze = [len(t["parole"]) for t in turni]
    parole = sum(lunghezze)
    lunghi = [t for t in turni if len(t["parole"]) >= LUNGO]
    aperti, aperti_lunghi, altri_aperti = {}, 0, {}
    marcatori = 0
    for t in turni:
        c, prima = conta(t["parole"], aria)
        marcatori += c
        if prima:
            aperti[prima] = aperti.get(prima, 0) + 1
            aperti_lunghi += len(t["parole"]) >= LUNGO
        elif t["parole"][0] in ALTRI:
            altri_aperti[t["parole"][0]] = altri_aperti.get(t["parole"][0], 0) + 1

    def reazione(t: dict) -> bool:
        w = " ".join(t["parole"]).replace("ma dai", "madai").split()
        return len(t["parole"]) <= 3 and all(x in REAZIONI for x in w)

    return {
        "turni": n, "parole": parole,
        "parole_per_turno": {"mediana": statistics.median(lunghezze) if n else 0, "p25": percentile(lunghezze, 25), "p75": percentile(lunghezze, 75), "p90": percentile(lunghezze, 90)},
        "turni_lunghi_quota": quota(len(lunghi), n),
        "apertura_marcatore_quota": quota(sum(aperti.values()), n),
        "apertura_marcatore_lunghi_quota": quota(aperti_lunghi, len(lunghi)),
        "apertura_per_marcatore": {m: quota(c, n) for m, c in sorted(aperti.items(), key=lambda x: -x[1])},
        "apertura_altri_quota": quota(sum(altri_aperti.values()), n),
        "apertura_altri_per_parola": {m: quota(c, n) for m, c in sorted(altri_aperti.items(), key=lambda x: -x[1])},
        "marcatori_ogni_100": round(100 * marcatori / parole, 2) if parole else 0.0,
        "domande_quota": quota(sum(t["finale"] == "?" for t in turni), n),
        "reazioni_brevi_quota": quota(sum(reazione(t) for t in turni), n),
        "turni_interrotti_quota": quota(sum(t["interrotta"] for t in turni), n),
    }


def tipi_conversazioni(cartella: Path) -> dict[str, str]:
    p = cartella / "metadata" / "conversations.tsv"
    if not p.is_file():
        return {}
    try:
        with p.open(encoding="utf-8", errors="replace", newline="") as f:
            righe = list(csv.DictReader(f, delimiter="\t"))
    except (OSError, csv.Error):
        return {}
    return {(r.get("code") or "").strip(): (r.get("type") or "").strip() for r in righe if (r.get("code") or "").strip() and (r.get("type") or "").strip()}


def analizza(cartella) -> dict:
    cartella = Path(cartella)
    files = sorted((cartella / "linear-enriched").glob("*.txt"))
    aria, tipi = marcatori_aria(), tipi_conversazioni(cartella)
    tutti, per_tipo, unita = [], {}, 0
    for f in files:
        turni, u = turni_file(f)
        unita += u
        tutti += turni
        per_tipo.setdefault(tipi.get(f.stem, ""), []).extend(turni)
    out = {"fonte": FONTE, "file_letti": len(files), "data": datetime.date.today().isoformat(), "conversazioni": len(files), "unita": unita}
    out.update(numeri(tutti, aria))
    out["per_tipo"] = {}
    for tipo, turni in sorted(per_tipo.items()):
        if tipo and turni:
            nn = numeri(turni, aria)
            out["per_tipo"][tipo] = {k: nn[k] for k in ("turni", "parole", "apertura_marcatore_quota", "apertura_marcatore_lunghi_quota", "marcatori_ogni_100", "domande_quota", "reazioni_brevi_quota")}
    return out


def pct(x: float) -> str:
    return f"{100 * x:.1f}%".replace(".", ",")


def rapporto(d: dict) -> str:
    p = d["parole_per_turno"]
    r = [f"KIParla: {d['conversazioni']} conversazioni, {d['unita']} unita', {d['turni']} turni, {d['parole']} parole",
         f"parole per turno: mediana {p['mediana']}, p25 {p['p25']}, p75 {p['p75']}, p90 {p['p90']} | turni da {LUNGO}+ parole: {pct(d['turni_lunghi_quota'])}",
         f"turni che si aprono con una parola del parlato di Aria: {pct(d['apertura_marcatore_quota'])} (solo i turni lunghi: {pct(d['apertura_marcatore_lunghi_quota'])}  <- dose per le risposte)",
         "  per parola: " + (", ".join(f"{m} {pct(q)}" for m, q in d["apertura_per_marcatore"].items()) or "-"),
         f"aperture con le parole piu' larghe (eh, ah, ma, e…): {pct(d['apertura_altri_quota'])}: " + (", ".join(f"{m} {pct(q)}" for m, q in d["apertura_altri_per_parola"].items()) or "-"),
         f"parole del parlato ogni 100 parole: {d['marcatori_ogni_100']}".replace(".", ","),
         f"turni che finiscono con una domanda: {pct(d['domande_quota'])} | reazioni brevi: {pct(d['reazioni_brevi_quota'])} | turni interrotti: {pct(d['turni_interrotti_quota'])}"]
    for tipo, x in d["per_tipo"].items():
        r.append(f"  [{tipo}] {x['turni']} turni | apertura {pct(x['apertura_marcatore_quota'])} (lunghi {pct(x['apertura_marcatore_lunghi_quota'])}) | {x['marcatori_ogni_100']} ogni 100 parole | domande {pct(x['domande_quota'])}")
    return "\n".join(r)


def scrivi(d: dict, path=USCITA) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("cartella", help="cartella KIParla (con linear-enriched/ e metadata/)")
    ap.add_argument("--scrivi", action="store_true", help="scrive aria/data/parlato.json")
    ap.add_argument("--out", default=str(USCITA), help="dove scrivere con --scrivi (per le prove)")
    a = ap.parse_args(argv)
    d = analizza(a.cartella)
    if not d["file_letti"]:
        print(f"nessun file in {a.cartella}/linear-enriched/*.txt", file=sys.stderr)
        return 1
    print(rapporto(d))
    if a.scrivi:
        print(f"scritto {scrivi(d, a.out)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
