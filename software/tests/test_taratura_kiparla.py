"""CONV-16: la taratura sul parlato vero. Prove senza rete e senza il corpus: una mini-raccolta inventata, scritta in tmp_path."""
import importlib.util
import json
import sys
from pathlib import Path

import pytest

from aria import arbiter, arbiter_en

_SPEC = importlib.util.spec_from_file_location("taratura_kiparla", Path(__file__).resolve().parent.parent / "scripts" / "taratura_kiparla.py")
tk = importlib.util.module_from_spec(_SPEC)
sys.modules["taratura_kiparla"] = tk
_SPEC.loader.exec_module(tk)

A = ["BO026\tallo:ra (.) io direi che il treno parte domani mattina.",
     "BO026\t=presto ((ride)) sì.",
     "BO027\tdavvero?",
     "BO026\tbeh [vabbè]",
     "BO026\tmah, xxx non lo so~",
     "BO027\tma dai",
     "BO027\tguarda (0.5) il mio gatto dorme sempre sul divano di casa?"]
B = ["IN001 senti, cioè è la prima volta che lo faccio tipo.",
     "IN002 eh sì.",
     "IN001 ((tossisce)) comunque COSÌ va bene,",
     "??? ecco be' dai",
     "IN002 [no]"]
C = ["TO010\tla mia nonna fa il pane ogni sabato.",
     "TO011\txxx",
     "TO010\tmh",
     "",
     "TO012"]                                                     # solo il codice: non e' una unita'


@pytest.fixture
def corpus(tmp_path):
    lin = tmp_path / "linear-enriched"
    lin.mkdir()
    for nome, righe in (("AAA1001", A), ("BBB1002", B), ("CCC1003", C)):
        (lin / f"{nome}.txt").write_text("\n".join(righe) + "\n", encoding="utf-8")
    meta = tmp_path / "metadata"
    meta.mkdir()
    (meta / "conversations.tsv").write_text("code\ttype\tduration\tparticipants-number\nAAA1001\tconversazione\t10\t2\nBBB1002\tintervista\t5\t3\n", encoding="utf-8")
    return tmp_path


def parole(testo):
    return [w for w, _ in tk.pulisci(testo)[0]]


# ------------------------------------------------------------------ pulizia
@pytest.mark.parametrize("testo,atteso", [
    ("allo:ra", ["allora"]),                                      # allungamento
    ("ciao ((ride)) a tutti", ["ciao", "a", "tutti"]),            # non verbale
    ("ciao (.) a (0.5) tutti (1)", ["ciao", "a", "tutti"]),        # pause
    ("[ciao] a [tutti", ["ciao", "a", "tutti"]),                  # sovrapposizioni, anche sbilanciate
    ("ciao (forse) tutti", ["ciao", "forse", "tutti"]),           # dubbio: le parole restano
    ("°piano° FORTE", ["piano", "forte"]),                        # volume, maiuscole
    ("<veloce> va", ["veloce", "va"]),                            # ritmo
    ("ciao=poi sera=", ["ciaopoi", "sera"]),                      # legame
    ("sono @nome xxx e basta", ["sono", "nome", "e", "basta"]),    # nomi, xxx
    ("be' vabbè cioè perché", ["beh", "vabbe", "cioe", "perche"]),  # accenti e apostrofi
    ("è sì", ["è", "si"]),                                        # «è» non diventa «e»
])
def test_pulizia_simboli(testo, atteso):
    assert parole(testo) == atteso


def test_pulizia_parola_interrotta():
    assert tk.pulisci("non lo so~")[0] == [("non", False), ("lo", False), ("so", True)]


@pytest.mark.parametrize("testo,finale", [("fine.", "."), ("fine?", "?"), ("fine,", ","), ("fine", ""), ("fine=", ""), ("fine?°", "?"), ("fine ((ride))", ""), ("fine. (.)", ".")])
def test_pulizia_intonazione_finale(testo, finale):
    assert tk.pulisci(testo)[1] == finale


def test_lettura_righe_tab_o_spazi():
    assert tk.leggi_riga("BO026\tciao a tutti") == ("BO026", "ciao a tutti")
    assert tk.leggi_riga("BO026   ciao a tutti") == ("BO026", "ciao a tutti")
    assert tk.leggi_riga("BO026") is None and tk.leggi_riga("   ") is None


# ------------------------------------------------------------------ turni
def test_turni_stesso_parlante_si_uniscono(corpus):
    turni, unita = tk.turni_file(corpus / "linear-enriched" / "AAA1001.txt")
    assert unita == 7
    assert [len(t["parole"]) for t in turni] == [11, 1, 6, 12]
    assert [t["finale"] for t in turni] == [".", "?", "", "?"]
    assert [t["interrotta"] for t in turni] == [False, False, True, False]


def test_unita_senza_parole_non_spezzano_il_turno(corpus):
    turni, unita = tk.turni_file(corpus / "linear-enriched" / "CCC1003.txt")
    assert unita == 3 and len(turni) == 1 and len(turni[0]["parole"]) == 9       # «xxx» di un altro parlante e' saltato


def test_parlante_sconosciuto_e_tab_misti(corpus):
    turni, _ = tk.turni_file(corpus / "linear-enriched" / "BBB1002.txt")
    assert [len(t["parole"]) for t in turni] == [10, 2, 4, 3, 1]


# ------------------------------------------------------------------ numeri
def test_marcatori_di_aria_vengono_da_arbiter():
    m = tk.marcatori_aria()
    assert {"allora", "guarda", "beh", "mah", "boh", "dai", "vabbe", "eh", "ma dai", "senti", "cioe", "ecco"} <= m
    assert "ma" not in m


def test_numeri_sulla_raccolta(corpus):
    d = tk.analizza(corpus)
    assert (d["conversazioni"], d["file_letti"], d["unita"], d["turni"], d["parole"]) == (3, 3, 15, 10, 59)
    assert d["parole_per_turno"] == {"mediana": 5.0, "p25": 2, "p75": 10, "p90": 11}      # 1 1 2 3 4 6 9 10 11 12
    assert d["turni_lunghi_quota"] == 0.4
    assert d["apertura_marcatore_quota"] == 0.6                                            # allora, ma dai, beh, senti, eh, ecco
    assert d["apertura_marcatore_lunghi_quota"] == 0.75                                    # allora, ma dai, senti su 4 turni da 8+ parole
    assert d["apertura_per_marcatore"] == {m: 0.1 for m in ("allora", "beh", "ma dai", "senti", "eh", "ecco")}
    assert d["apertura_altri_per_parola"] == {"comunque": 0.1, "no": 0.1}
    assert d["apertura_altri_quota"] == 0.2
    assert d["marcatori_ogni_100"] == 20.34                                                # 12 su 59 parole
    assert d["domande_quota"] == 0.2
    assert d["reazioni_brevi_quota"] == 0.3                                                # davvero, eh si, no
    assert d["turni_interrotti_quota"] == 0.1


def test_numeri_per_tipo(corpus):
    pt = tk.analizza(corpus)["per_tipo"]
    assert set(pt) == {"conversazione", "intervista"}                                       # CCC1003 non e' nei metadati
    assert pt["conversazione"] == {"turni": 4, "parole": 30, "apertura_marcatore_quota": 0.75, "apertura_marcatore_lunghi_quota": 1.0,
                                   "marcatori_ogni_100": 20.0, "domande_quota": 0.5, "reazioni_brevi_quota": 0.25}
    assert pt["intervista"]["turni"] == 5 and pt["intervista"]["marcatori_ogni_100"] == 30.0 and pt["intervista"]["reazioni_brevi_quota"] == 0.4


def test_senza_metadati(corpus):
    (corpus / "metadata" / "conversations.tsv").unlink()
    d = tk.analizza(corpus)
    assert d["per_tipo"] == {} and d["turni"] == 10


def test_rapporto_e_solo_numeri(corpus):
    r = tk.rapporto(tk.analizza(corpus))
    assert "10 turni" in r and "75,0%" in r and "[intervista]" in r


# ------------------------------------------------------------------ scrittura
def test_scrivi_in_percorso_a_scelta(corpus, tmp_path, capsys):
    out = tmp_path / "fuori" / "parlato.json"
    assert tk.main([str(corpus), "--scrivi", "--out", str(out)]) == 0
    d = json.loads(out.read_text(encoding="utf-8"))
    assert d["fonte"] == "KIParla (CC BY-NC-SA 4.0): solo numeri, nessuna frase"
    assert d["file_letti"] == 3 and d["data"] and d["apertura_marcatore_lunghi_quota"] == 0.75 and d["marcatori_ogni_100"] == 20.34
    assert "turni" in capsys.readouterr().out
    assert not (Path(arbiter.__file__).parent / "data" / "parlato.json").exists()


def test_senza_scrivi_non_scrive(corpus, tmp_path):
    out = tmp_path / "x.json"
    assert tk.main([str(corpus), "--out", str(out)]) == 0 and not out.exists()


def test_cartella_vuota(tmp_path, capsys):
    assert tk.main([str(tmp_path)]) == 1


def test_il_json_non_contiene_frasi(corpus, tmp_path):
    out = tmp_path / "p.json"
    tk.main([str(corpus), "--scrivi", "--out", str(out)])
    testo = out.read_text(encoding="utf-8").lower()
    for riga in A + B + C:
        w = parole(riga.split(None, 1)[1]) if len(riga.split(None, 1)) > 1 else []
        for i in range(len(w) - 2):
            assert " ".join(w[i:i + 3]) not in testo
        if len(w) >= 3:
            assert riga.split(None, 1)[-1].lower() not in testo
    assert "treno" not in testo and "gatto" not in testo and "nonna" not in testo


# ------------------------------------------------------------------ arbiter: la dose
def test_dose_senza_file_resta_040():
    assert not (Path(arbiter.__file__).parent / "data" / "parlato.json").exists()
    assert arbiter.MARKER_DOSE == 0.4 and arbiter.dose_parlato() == 0.4
    assert arbiter_en.MARKER_DOSE == 0.4


def test_dose_dal_file(tmp_path):
    def con(v):
        p = tmp_path / "p.json"
        p.write_text(json.dumps({"apertura_marcatore_lunghi_quota": v}), encoding="utf-8")
        return arbiter.dose_parlato(p)
    assert con(0.3) == 0.3 and con(0.75) == 0.6 and con(0.02) == 0.1 and con(0) == 0.1


def test_dose_dal_file_scritto_dalla_taratura(corpus, tmp_path):
    out = tmp_path / "p.json"
    tk.main([str(corpus), "--scrivi", "--out", str(out)])
    assert arbiter.dose_parlato(out) == 0.6                                                # 0.75 tenuto a 0.6


@pytest.mark.parametrize("contenuto", ["{rotto", "", "[]", "{}", '{"apertura_marcatore_lunghi_quota": "alta"}', '{"apertura_marcatore_lunghi_quota": true}',
                                       '{"apertura_marcatore_lunghi_quota": null}', '{"apertura_marcatore_lunghi_quota": NaN}'])
def test_dose_file_rotto_resta_040(tmp_path, contenuto):
    p = tmp_path / "p.json"
    p.write_text(contenuto, encoding="utf-8")
    assert arbiter.dose_parlato(p) == 0.4
    assert arbiter.dose_parlato(tmp_path / "manca.json") == 0.4
