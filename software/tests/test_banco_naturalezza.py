"""CONV-15: il banco della naturalezza (scripts/naturalezza.py) senza il modello vero. «Niente di che» in «risposte secche» spariva: Aria lo
prendeva per una frase a meta' (finisce con «che») e aspettava il seguito; il riconoscimento finto del banco, ritrascrivendo l'audio unito,
dava la riga dopo e la prima si perdeva."""
import os
import sys

import numpy as np

from aria import dialog

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
import naturalezza as N  # noqa: E402


def unfinished(text):
    return dialog.looks_unfinished_in(text, "it")


def test_sayings_that_end_with_a_linking_word_are_already_finished():
    for t in ("Niente di che", "Nulla di che", "Non c'è di che", "Ma che", "Non so perché", "Ma non so come", "Ecco perché",
              "Dai su", "Ok allora", "Va bene allora", "Ciao allora", "Bello eh", "Mi raccomando eh"):
        assert not unfinished(t), t


def test_real_half_sentences_still_wait_for_the_rest():
    for t in ("E poi", "Volevo dirti che", "Metti un timer di", "Non so se", "Dimmi che", "Niente di che,", "Ok allora,", "Ho visto che niente di"):
        assert unfinished(t), t
    assert not unfinished("Niente di che.") and not unfinished("E poi?")


class _FakeLLM:
    async def stream(self, messages, *a, **kw):
        for t in ("Tutto ", "bene, ", "grazie."):
            yield t


def _burst(i, n=14):
    return [np.full(512, N._stamp(i), dtype=np.int16)] * n


async def test_the_bench_recognizer_returns_the_lines_that_are_in_the_audio():
    stt = N._STT(["Ciao", "Volevo dirti che", "domani parto"], {"heard": None, "first": []})
    quiet = [np.zeros(512, dtype=np.int16)] * 6
    assert await stt.transcribe(np.concatenate(quiet + _burst(1) + quiet)) == "Volevo dirti che"
    merged = np.concatenate(quiet + _burst(1) + quiet + [np.zeros(3200, dtype=np.int16)] + _burst(2) + quiet)
    assert await stt.transcribe(merged) == "Volevo dirti che domani parto"          # come la scriverebbe il riconoscimento vero
    assert await stt.transcribe(np.concatenate(quiet)) == ""
    assert await stt.transcribe(np.full(512, 1500, dtype=np.int16)) == ""            # un suono che non e' del copione: niente


async def test_short_answers_scene_loses_no_line():
    rows = await N.run_scene(N._Rec(_FakeLLM()), ["Ciao", "Bene e tu?", "Niente di che", "Ok"])
    assert [r["user"] for r in rows] == ["Ciao", "Bene e tu?", "Niente di che", "Ok"]
    assert rows[2]["aria"]                                                            # e gli risponde


async def test_a_real_half_sentence_is_joined_to_the_next_one_and_nothing_is_lost():
    rows = await N.run_scene(N._Rec(_FakeLLM()), ["Ciao", "Volevo dirti che", "domani parto per Roma"])
    assert [r["user"] for r in rows] == ["Ciao", "Volevo dirti che domani parto per Roma"]


def test_the_ab_kit_uses_the_shared_blind_page_and_file_names_do_not_tell(tmp_path):
    def row(scene, user, aria):
        return {"scene": scene, "user": user, "aria": aria}
    a = {"righe": [row("s", "Ciao <b>", "Ciao!"), row("s", "Come va?", "Bene."), row("s", "Ok", ""), row("t", "Boh", "Uguale.")]}
    b = {"righe": [row("s", "Ciao <b>", "Ehi, ciao!"), row("s", "Come va?", "Tutto bene, tu?"), row("t", "Boh", "Uguale.")]}
    said = []

    def say(txt):
        said.append(txt)
        return np.zeros(1600, dtype=np.float32), 16000
    out = tmp_path / "ab"
    assert N.ab_kit(a, b, str(out), "ginevra", say=say) == 2                     # le risposte uguali e quelle mancanti non si votano
    assert sorted(said) == sorted(["Ciao!", "Ehi, ciao!", "Bene.", "Tutto bene, tu?"])
    page = (out / "alla_cieca.html").read_text(encoding="utf-8")
    assert "Ciao &lt;b&gt;" in page and "Ciao <b>" not in page                   # la frase dell'utente e' testo, mai HTML
    assert "_a.wav" not in page and "_b.wav" not in page and len(list(out.glob("coppia*.wav"))) == 4
    import json
    assert len(json.loads((out / "chiave.json").read_text(encoding="utf-8"))) == 2
