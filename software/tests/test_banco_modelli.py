"""BASE-08: il banco di prova dei modelli (scripts/banco_modelli.py, scripts/alla_cieca.py) con motori finti, senza rete e senza modelli veri.
Le frasi dei test sono inventate; nessuna deve finire nel terminale."""
import json
import os
import re
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
import alla_cieca as AC  # noqa: E402
import banco_modelli as BM  # noqa: E402

SEGRETA = "il mio segreto è la torta di mele"


# ---------------------------------------------------------------- registro

LOG = """\
2026-12-01 10:00:00,100 aria.conv INFO TU (0.9s, picco -3 dB, rms -20 dB): che ore sono
2026-12-01 10:00:01,100 aria.conv INFO ARIA: Sono le dieci.
2026-12-01 10:00:02,100 aria.conv INFO TU (it): (12 caratteri)
2026-12-01 10:00:03,100 aria.conv INFO ARIA: (testo scritto da altri, 40 caratteri)
2026-12-01 10:00:04,100 aria.conv INFO TU: mettimi un timer
2026-12-01 10:00:05,100 aria.conv INFO TU (1.2s, picco -3 dB, rms -20 dB): che ore sono
2026-12-01 10:00:06,100 aria.conv INFO TU (it): 
2026-12-01 10:00:07,100 aria.stt INFO TU: frase di un altro modulo
2026-12-01 10:00:08,100 aria.conv: TU (it): senza livello
2026-12-01 10:00:09,100 aria.conv INFO ARIA: Fatto, timer messo.
2026-12-01 10:00:10,100 aria.conv INFO STRUMENTO (a monte) timer -> (3 caratteri)
2026-12-01 10:00:11,100 aria.conv INFO ARIA: Sono le dieci.
TU: riga nuda
"""


def test_log_tu_lines():
    tu = BM.frasi_dal_log(LOG.splitlines(), "TU")
    assert tu == ["che ore sono", "mettimi un timer", "senza livello", "riga nuda"]           # niente conteggi, vuote, doppioni, altri moduli


def test_log_aria_lines():
    assert BM.frasi_dal_log(LOG.splitlines(), "ARIA") == ["Sono le dieci.", "Fatto, timer messo."]


def test_carica_frasi_da_file_e_limit(tmp_path):
    f = tmp_path / "frasi.txt"
    f.write_text("uno\n\ndue\nuno\ntre\n", encoding="utf-8")
    assert BM.carica_frasi("TU", str(f), None) == ["uno", "due", "tre"]
    assert BM.carica_frasi("TU", str(f), 2) == ["due", "tre"]
    with pytest.raises(SystemExit):
        BM.carica_frasi("TU", str(tmp_path / "manca.txt"), None)


def test_carica_frasi_dal_log_vero_del_percorso(tmp_path, monkeypatch):
    log = tmp_path / "backend.log"
    log.write_text(LOG, encoding="utf-8")
    monkeypatch.setattr(BM, "percorso_log", lambda: str(log))
    assert BM.carica_frasi("TU", None, 1) == ["riga nuda"]


def test_percorso_log_per_sistema(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    assert BM.percorso_log().endswith("Library/Logs/Aria/backend.log")
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("ARIA_LOCAL", "C:/x/Aria")
    assert BM.percorso_log().replace("\\", "/").endswith("Aria/Logs/backend.log")


# ---------------------------------------------------------------- statistiche

def test_mediana_e_p90():
    assert BM.mediana([3, 1, 2]) == 2 and BM.mediana([1, 2, 3, 4]) == 2.5 and BM.mediana([]) is None
    assert BM.p90(list(range(1, 11))) == 9 and BM.p90([5]) == 5 and BM.p90([]) is None
    assert BM.tempi([1, 2, 3, None]) == {"n": 3, "mediana": 2.0, "p90": 3.0}


def test_differenza_di_parole():
    assert BM.parole_norm("Ciao, Mondo!") == ["ciao", "mondo"]
    assert BM.tasso_diff("Ciao, mondo!", "ciao mondo") == 0.0
    assert BM.tasso_diff("uno due tre quattro", "uno due tre cinque") == 0.25
    assert BM.tasso_diff("", "") == 0.0 and BM.tasso_diff("", "ciao") == 1.0


# ---------------------------------------------------------------- alla cieca

def _items(n=20, extra=""):
    return [{"id": i, "prompt": f"domanda {i}{extra}", "prompt_audio": None, "a": {"text": f"testo A{i}{extra}"}, "b": {"text": f"testo B{i}"}} for i in range(n)]


def test_scrivi_esegue_escape_e_non_ha_indirizzi(tmp_path):
    veleno = "<script>alert(1)</script>"
    items = _items(3, veleno)
    items[0]["prompt_audio"] = "clip<1>.wav"
    p = AC.scrivi(items, str(tmp_path), "Titolo <b>", "Quale? <i>", seed=1)
    h = open(p, encoding="utf-8").read()
    assert veleno not in h and "&lt;script&gt;alert(1)&lt;/script&gt;" in h
    assert "<b>Titolo" not in h and "clip<1>" not in h
    assert "http://" not in h and "https://" not in h and "fetch(" not in h and "XMLHttpRequest" not in h
    assert "localStorage" in h and "Salva le scelte" in h and "scelte.json" in h
    assert h.count('value="sinistra"') == 3 and h.count('value="destra"') == 3 and h.count('value="uguali"') == 3
    assert "<audio" in h
    assert (tmp_path / "chiave.json").exists()


def test_scrivi_audio_e_testo(tmp_path):
    items = [{"id": "x", "prompt": None, "prompt_audio": "clip.wav", "a": {"audio": "a.wav"}, "b": {"audio": "b me.wav"}}]
    h = open(AC.scrivi(items, str(tmp_path), "T", "D", seed=0), encoding="utf-8").read()
    assert 'src="a.wav"' in h and 'src="b%20me.wav"' in h and 'src="clip.wav"' in h


def test_scrivi_chiave_e_casualita(tmp_path):
    items = _items(30)
    AC.scrivi(items, str(tmp_path / "x"), "T", "D", seed=5)
    AC.scrivi(items, str(tmp_path / "y"), "T", "D", seed=5)
    AC.scrivi(items, str(tmp_path / "z"), "T", "D", seed=6)
    k = lambda d: json.load(open(tmp_path / d / "chiave.json"))             # noqa: E731
    assert k("x") == k("y") and k("x") != k("z")
    assert set(k("x")) == {str(i) for i in range(30)} and set(k("x").values()) == {"a", "b"}


def test_scrivi_a_sinistra_coerente_con_la_chiave(tmp_path):
    AC.scrivi(_items(10), str(tmp_path), "T", "D", seed=3)
    h = open(tmp_path / "alla_cieca.html", encoding="utf-8").read()
    chiave = json.load(open(tmp_path / "chiave.json"))
    for i, lato in chiave.items():
        sez = re.search(rf'data-id="{i}">.*?</section>', h, re.S).group(0)
        sinistra = re.search(r"<b>Sinistra</b><p class=\"t\">(.*?)</p>", sez).group(1)
        assert sinistra == f"testo {lato.upper()}{i}"


def test_conta_pari_e_senza_voto():
    chiave = {"1": "a", "2": "b", "3": "a", "4": "b", "5": "a"}
    scelte = {"1": "sinistra", "2": "sinistra", "3": "destra", "4": "uguali"}
    c = AC.conta(scelte, chiave)
    # 1: sinistra=a -> a; 2: sinistra=b -> b; 3: destra, sinistra=a -> b; 4: uguali; 5: senza voto
    assert (c["a"], c["b"], c["pari"], c["senza_voto"]) == (1, 2, 1, 1)
    assert 0 < c["p"] <= 1


def test_conta_nove_a_uno():
    chiave = {str(i): "a" for i in range(10)}
    scelte = {str(i): "sinistra" for i in range(9)} | {"9": "destra"}
    c = AC.conta(scelte, chiave)
    assert (c["a"], c["b"]) == (9, 1) and c["p"] == pytest.approx(0.02148, abs=1e-4)


def test_conta_senza_scelte_p_nullo():
    c = AC.conta({"1": "uguali"}, {"1": "a", "2": "b"})
    assert c == {"a": 0, "b": 0, "pari": 1, "senza_voto": 1, "p": None}
    assert AC.conta({}, {"1": "a", "2": "a"})["a"] == 0
    assert AC.conta({"1": "sinistra", "2": "destra"}, {"1": "a", "2": "a"})["p"] == 1.0          # 1 a 1: nessuna differenza


def test_voti_su_cartella(tmp_path, capsys):
    chiave = {str(i): "a" for i in range(10)}
    scelte = {str(i): "sinistra" for i in range(9)} | {"9": "destra"}
    (tmp_path / "chiave.json").write_text(json.dumps(chiave))
    (tmp_path / "scelte.json").write_text(json.dumps(scelte))
    assert AC.conta_cartella(str(tmp_path))["a"] == 9
    assert BM.main(["voti", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "A: 9, B: 1, uguali: 0, senza voto: 0" in out and "p = 0,02" in out and "differenza vera" in out


def test_verdetto_poche_scelte():
    c = AC.conta({str(i): "sinistra" for i in range(7)} | {"7": "destra", "8": "destra", "9": "destra", "10": "uguali", "11": "uguali"},
                 {str(i): "a" for i in range(12)})
    assert BM.verdetto(c).startswith("A: 7, B: 3, uguali: 2, senza voto: 0 (p = 0,34") and "troppo poche scelte per dirlo" in BM.verdetto(c)


def test_voti_senza_scelte(tmp_path, capsys):
    assert BM.main(["voti", str(tmp_path)]) == 1


# ---------------------------------------------------------------- stt

def _wav(path, valore, n=1600, sr=16000):
    BM.scrivi_wav(str(path), np.full(n, valore, dtype=np.int16), sr)


class FakeSTT:
    def __init__(self, nome, testi, memoria=None):
        self.nome, self.testi, self.memoria, self.chiamate = nome, testi, memoria, 0
        self.chiuso = False

    async def transcribe(self, pcm, sr):
        assert sr == 16000
        t = self.testi[int(pcm[0]) - 1]
        self.chiamate += 1
        return t

    def picco_mb(self):
        return self.memoria

    def close(self):
        self.chiuso = True


async def test_run_stt_con_motori_finti(tmp_path, capsys):
    clips = []
    for i in range(3):
        p = tmp_path / f"u{i}.wav"
        _wav(p, i + 1)
        clips.append(str(p))
    a = FakeSTT("motore-a", [f"{SEGRETA} uno", "ciao a tutti", ""], memoria=100.0)
    b = FakeSTT("motore-b", [f"{SEGRETA} uno", "Ciao, a tutti!", "tre"], memoria=250.0)
    out = tmp_path / "uscita"
    ris = await BM.run_stt(clips, a, b, str(out), seed=1)
    BM.stampa_stt(ris)
    r = json.load(open(out / "risultati.json", encoding="utf-8"))
    s = r["riassunto"]
    assert (a.chiamate, b.chiamate) == (3, 3) and a.chiuso and b.chiuso
    assert s["frasi"] == 3 and s["identiche"] == 2 and s["da_votare"] == 1
    assert s["a"]["tempo_s"]["mediana"] is not None and s["a"]["tempo_s"]["p90"] is not None
    assert s["a"]["memoria_mb"] == 100.0 and s["b"]["memoria_mb"] == 250.0
    assert s["a"]["vuote"] == 1 and s["b"]["vuote"] == 0
    assert s["differenza_parole_pct"] == pytest.approx(33.3, abs=0.1)                       # (0 + 0 + 1) / 3
    assert [v["uguali"] for v in r["voci"]] == [True, True, False]
    assert all("tempo_a" in v and "tempo_b" in v for v in r["voci"])
    assert r["a"] == "motore-a"
    for f in ("alla_cieca.html", "chiave.json", "frase001.wav", "frase003.wav"):
        assert (out / f).exists()
    chiave = json.load(open(out / "chiave.json"))
    assert list(chiave) == ["3"]                                                            # solo la frase su cui i due motori non sono d'accordo
    h = open(out / "alla_cieca.html", encoding="utf-8").read()
    assert 'src="frase003.wav"' in h and "Quale trascrizione è giusta?" in h
    out_term = capsys.readouterr().out
    assert SEGRETA not in out_term and "ciao a tutti" not in out_term.lower() and "motore-a" in out_term


async def test_run_stt_un_errore_non_ferma_il_banco(tmp_path):
    p = tmp_path / "u.wav"
    _wav(p, 1)

    class Rotto:
        async def transcribe(self, pcm, sr):
            raise RuntimeError("guasto")

    ris = await BM.run_stt([str(p)], Rotto(), FakeSTT("b", ["ok"]), str(tmp_path / "o"))
    assert ris["riassunto"]["a"]["errori"] == 1 and ris["riassunto"]["a"]["vuote"] == 1 and ris["voci"][0]["errore_a"]


def test_leggi_wav_e_ricampiona(tmp_path):
    p = tmp_path / "x.wav"
    BM.scrivi_wav(str(p), np.arange(8000, dtype=np.int16), 8000)
    pcm, sr = BM.leggi_wav(str(p))
    assert sr == 8000 and len(pcm) == 8000 and len(BM.a_16k(pcm, sr)) == 16000


# ---------------------------------------------------------------- llm

async def test_run_llm_con_risposte_finte(tmp_path, capsys):
    eventi = []

    class Finto:
        def __init__(self, nome, prefisso):
            self.nome, self.prefisso = nome, prefisso

        async def apri(self):
            eventi.append(("apri", self.nome))

        async def __call__(self, frase):
            return f"{self.prefisso} {frase}", 0.25

        def picco_mb(self):
            return 4096.0

        def chiudi(self):
            eventi.append(("chiudi", self.nome))

    frasi = [f"{SEGRETA} {i}" for i in range(4)]
    ris = await BM.run_llm(frasi, Finto("m1", "bene"), Finto("m2", "ok"), str(tmp_path / "o"), seed=2)
    BM.stampa_llm(ris)
    assert eventi == [("apri", "m1"), ("chiudi", "m1"), ("apri", "m2"), ("chiudi", "m2")]       # un modello alla volta
    r = json.load(open(tmp_path / "o" / "risultati.json", encoding="utf-8"))
    s = r["riassunto"]
    assert s["frasi"] == 4 and s["da_votare"] == 4 and s["a"]["prima_frase_s"]["mediana"] == 0.25 and s["b"]["memoria_mb"] == 4096.0
    assert s["a"]["tempo_totale_s"]["p90"] is not None
    h = open(tmp_path / "o" / "alla_cieca.html", encoding="utf-8").read()
    assert "Quale risposta suona più da persona?" in h and SEGRETA in h                       # nella pagina sì (resta sul tuo Mac)
    assert SEGRETA not in capsys.readouterr().out


async def test_run_llm_funzioni_semplici(tmp_path):
    def a(frase):
        return "uguale", None

    async def b(frase):
        return "uguale", 0.1

    ris = await BM.run_llm(["uno"], a, b, str(tmp_path / "o"))
    assert ris["riassunto"]["identiche"] == 1 and ris["riassunto"]["da_votare"] == 0


def test_isola_home(monkeypatch, tmp_path):
    vera = tmp_path / "vera"
    vera.mkdir()
    for k in ("HF_HOME", "HF_HUB_CACHE"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("HOME", str(vera))
    monkeypatch.setenv("USERPROFILE", str(vera))
    nuova = BM.isola_home()
    assert os.environ["HOME"] == nuova != str(vera) and os.path.isdir(nuova)
    assert os.environ["HF_HOME"] == str(vera / ".cache" / "huggingface") and os.environ["HF_HUB_CACHE"] == str(vera / ".cache" / "huggingface" / "hub")
    monkeypatch.setenv("HF_HOME", "/altrove")
    monkeypatch.delenv("HF_HUB_CACHE")
    BM.isola_home()
    assert os.environ["HF_HOME"] == "/altrove"


# ---------------------------------------------------------------- tts

class FakeVoce:
    def __init__(self, nome, sr, secondi, rotta_su=None):
        self.nome, self.sr, self.secondi, self.rotta_su = nome, sr, secondi, rotta_su

    async def synthesize(self, text):
        if self.rotta_su and self.rotta_su in text:
            raise RuntimeError("no")
        return np.zeros(int(self.sr * self.secondi), dtype=np.int16), self.sr

    def picco_mb(self):
        return 777.0


async def test_run_tts_con_voci_finte(tmp_path, capsys):
    testi = [f"{SEGRETA} {i}" for i in range(3)]
    out = tmp_path / "o"
    ris = await BM.run_tts(testi, FakeVoce("v1", 24000, 1.0), FakeVoce("v2", 44100, 2.0, rotta_su="2"), str(out), seed=3)
    BM.stampa_tts(ris)
    r = json.load(open(out / "risultati.json", encoding="utf-8"))
    s = r["riassunto"]
    assert s["frasi"] == 3 and s["da_votare"] == 2 and s["a"]["errori"] == 0 and s["b"]["errori"] == 1
    assert s["a"]["memoria_mb"] == 777.0 and s["a"]["tempo_reale"]["mediana"] is not None and s["a"]["tempo_s"]["p90"] is not None
    v = {x["id"]: x for x in r["voci"]}
    for f in (v[1]["audio_a"], v[1]["audio_b"], v[3]["audio_a"], "alla_cieca.html", "chiave.json"):
        assert (out / f).exists()
    assert v[3]["audio_b"] is None and len(list(out.glob("frase003_*.wav"))) == 1
    pcm, sr = BM.leggi_wav(str(out / v[1]["audio_b"]))
    assert sr == 44100 and len(pcm) == 88200
    h = open(out / "alla_cieca.html", encoding="utf-8").read()
    assert "Quale voce suona meglio?" in h and f'src="{v[1]["audio_a"]}"' in h and f'src="{v[1]["audio_b"]}"' in h
    assert "_a.wav" not in h and "_b.wav" not in h                             # alla cieca davvero: il nome del file non dice quale voce e'
    assert SEGRETA not in capsys.readouterr().out


# ---------------------------------------------------------------- riga di comando

def test_cli_help_e_scelte_sbagliate(capsys):
    with pytest.raises(SystemExit) as e:
        BM.main(["--help"])
    assert e.value.code == 0
    out = capsys.readouterr().out
    assert all(cmd in out for cmd in ("stt", "llm", "tts", "voti"))
    with pytest.raises(SystemExit):
        BM.main(["stt", "--a", "apple", "--b", "apple", "--frasi", "/non/esiste"])


def test_apple_solo_su_mac(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    with pytest.raises(SystemExit) as e:
        BM.crea_stt("apple")
    assert "Mac" in str(e.value)
    with pytest.raises(SystemExit):
        BM.crea_stt("pippo")
