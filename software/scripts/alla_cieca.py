"""Il kit del confronto alla cieca A/B, in comune tra i banchi di prova (banco_modelli.py, naturalezza.py...): solo la libreria standard.

    from alla_cieca import scrivi, conta, conta_cartella
    scrivi(items, cartella, "Titolo", "Quale e' meglio?", seed=None)     # scrive alla_cieca.html + chiave.json, ritorna il percorso della pagina
    conta_cartella(cartella)                                               # legge scelte.json + chiave.json e conta

Ogni elemento: {"id": ..., "prompt": testo|None, "prompt_audio": file|None, "a": {"text": ...} o {"audio": file}, "b": {...}}.
Per ogni elemento si tira a sorte da che parte sta A (sinistra o destra): chi vota non lo sa, la chiave (chiave.json: id -> «a» o «b» = cosa sta a SINISTRA) resta nel file.
La pagina e' un file solo: nessun invio da nessuna parte (niente rete, niente script esterni). Le scelte restano nel browser (localStorage) e il bottone
«Salva le scelte» scarica scelte.json ({id: «sinistra» | «destra» | «uguali»}), da mettere nella stessa cartella.
"""
from __future__ import annotations

import hashlib
import html
import json
import math
import os
import random
from urllib.parse import quote

VOTI = ("sinistra", "destra", "uguali")


def _file(nome: str) -> str:
    return html.escape(quote(os.path.basename(str(nome))), quote=True)


def _opzione(o: dict) -> str:
    if o.get("audio"):
        return f'<audio controls preload="none" src="{_file(o["audio"])}"></audio>'
    testo = str(o.get("text") or "").strip()
    return f'<p class="t">{html.escape(testo) if testo else "(niente)"}</p>'


def _scheda(n: int, it: dict, a_a_sinistra: bool) -> str:
    sid = html.escape(str(it["id"]), quote=True)
    lati = [it["a"], it["b"]] if a_a_sinistra else [it["b"], it["a"]]
    prompt = ""
    if it.get("prompt"):
        prompt += f'<p class="prompt">{html.escape(str(it["prompt"]))}</p>'
    if it.get("prompt_audio"):
        prompt += f'<audio controls preload="none" src="{_file(it["prompt_audio"])}"></audio>'
    scelte = "".join(f'<label><input type="radio" name="c{n}" value="{v}"> {v}</label>' for v in VOTI)
    return (f'<section class="it" data-id="{sid}"><h3>{n + 1}</h3>{prompt}'
            f'<div class="lati"><div><b>Sinistra</b>{_opzione(lati[0])}</div><div><b>Destra</b>{_opzione(lati[1])}</div></div>'
            f'<div class="voto">{scelte}</div></section>')


_CSS = ("body{font:15px -apple-system,system-ui,sans-serif;margin:24px auto;max-width:960px;padding:0 16px}"
        ".it{margin:16px 0;padding:12px 14px;border:1px solid #ccc;border-radius:10px}.prompt{font-style:italic;color:#555}"
        ".lati{display:flex;gap:16px}.lati>div{flex:1}.t{white-space:pre-wrap;margin:6px 0}.voto label{margin-right:16px}"
        "button{font-size:15px;padding:8px 16px}audio{width:100%}")

_JS = """(function(){
var chiave=document.body.dataset.chiave;
function leggi(){try{return JSON.parse(localStorage.getItem(chiave)||"{}")}catch(e){return {}}}
function scrivi(o){try{localStorage.setItem(chiave,JSON.stringify(o))}catch(e){}}
function schede(){return Array.prototype.slice.call(document.querySelectorAll("section.it"))}
function scelte(){var o={};schede().forEach(function(s){var r=s.querySelector("input:checked");if(r){o[s.dataset.id]=r.value}});return o}
function conta(){var n=Object.keys(scelte()).length;document.getElementById("stato").textContent=n+" scelte su "+schede().length}
var salvate=leggi();
schede().forEach(function(s){
 var v=salvate[s.dataset.id];
 if(v){var r=s.querySelector('input[value="'+v+'"]');if(r){r.checked=true}}
 s.addEventListener("change",function(){scrivi(scelte());conta()});
});
conta();
document.getElementById("salva").addEventListener("click",function(){
 var a=document.createElement("a");
 a.href=URL.createObjectURL(new Blob([JSON.stringify(scelte(),null,1)],{type:"application/json"}));
 a.download="scelte.json";a.click();
});
})();"""


def scrivi(items: list[dict], out_dir: str, titolo: str, domanda: str, seed: int | None = None) -> str:
    """Scrive alla_cieca.html e chiave.json in out_dir; ritorna il percorso della pagina. I file audio vanno messi nella stessa cartella (nomi relativi)."""
    os.makedirs(out_dir, exist_ok=True)
    rng = random.Random(seed)
    chiave: dict[str, str] = {}
    schede = []
    for n, it in enumerate(items):
        a_sinistra = rng.random() < 0.5
        chiave[str(it["id"])] = "a" if a_sinistra else "b"
        schede.append(_scheda(n, it, a_sinistra))
    firma = hashlib.sha1(("|".join([titolo] + list(chiave))).encode("utf-8")).hexdigest()[:16]
    pagina = (f'<!doctype html>\n<html lang="it"><head><meta charset="utf-8"><title>{html.escape(titolo)}</title><style>{_CSS}</style></head>'
              f'<body data-chiave="alla_cieca_{firma}"><h1>{html.escape(titolo)}</h1><h2>{html.escape(domanda)}</h2>'
              "<p>Per ogni voce scegli «sinistra», «destra» o «uguali». Le scelte restano in questa pagina anche se la ricarichi; alla fine premi "
              "«Salva le scelte»: scarica scelte.json, da mettere nella stessa cartella. Non viene inviato nulla da nessuna parte.</p>"
              f'{"".join(schede)}<p><button id="salva" type="button">Salva le scelte</button> <span id="stato"></span></p>'
              f"<script>{_JS}</script></body></html>\n")
    with open(os.path.join(out_dir, "chiave.json"), "w", encoding="utf-8") as f:
        json.dump(chiave, f, ensure_ascii=False, indent=1)
    path = os.path.join(out_dir, "alla_cieca.html")
    with open(path, "w", encoding="utf-8") as f:
        f.write(pagina)
    return path


def _p_segni(a: int, b: int) -> float | None:
    """Prova dei segni esatta a due code (binomiale con p = 1/2) su a contro b, i pari esclusi."""
    n = a + b
    if n == 0:
        return None
    k = min(a, b)
    coda = sum(math.comb(n, i) for i in range(k + 1))
    return min(1.0, 2 * coda / 2 ** n)


def conta(scelte: dict, chiave: dict) -> dict:
    """{"a", "b", "pari", "senza_voto", "p"}: chiave = cosa sta a sinistra per ogni id; scelte = cosa ha scelto chi ascolta."""
    sc = {str(k): v for k, v in (scelte or {}).items()}
    a = b = pari = senza = 0
    for sid, sinistra in (chiave or {}).items():
        v = sc.get(str(sid))
        if v == "uguali":
            pari += 1
        elif v in ("sinistra", "destra") and sinistra in ("a", "b"):
            vinto = sinistra if v == "sinistra" else ("b" if sinistra == "a" else "a")
            a += vinto == "a"
            b += vinto == "b"
        else:
            senza += 1
    return {"a": a, "b": b, "pari": pari, "senza_voto": senza, "p": _p_segni(a, b)}


def conta_cartella(cartella: str) -> dict:
    """Legge scelte.json e chiave.json di una cartella e conta."""
    def carica(nome: str) -> dict:
        with open(os.path.join(cartella, nome), encoding="utf-8") as f:
            return json.load(f)
    return conta(carica("scelte.json"), carica("chiave.json"))
