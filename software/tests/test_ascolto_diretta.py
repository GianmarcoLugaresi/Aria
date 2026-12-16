"""VOCE-06, l'ascolto in diretta col riconoscimento di Apple: un programma di supporto finto che parla il protocollo --stream
(«S», «A\\t<base64>», «E» -> «R\\t...», «X» -> «C»). Ogni intoppo deve far riconoscere la frase col file intero, come prima."""
import asyncio
import stat
import sys

import numpy as np
import pytest

from aria.stt import AppleLive, AppleSTT

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="solo sul Mac (il riconoscimento di Apple; il programma finto e' uno script con #!)")

FAKE = r'''
import base64, sys
MODE = "{mode}"
live = "--stream" in sys.argv and MODE != "old"
print("READY\tstream" if live else "READY", flush=True)
buf = None
for line in sys.stdin:
    line = line.rstrip("\n")
    if live and line == "S":
        buf = b""
        continue
    if live and line.startswith("A\t"):
        if buf is not None:
            buf += base64.b64decode(line[2:])
        continue
    if live and line == "X":
        buf = None
        print("C", flush=True)
        continue
    if live and line == "E":
        if MODE == "hang":
            continue
        if MODE == "crash":
            sys.exit(1)
        print("R\t" if MODE == "empty" else "R\tdal vivo %d\tdal=0.90|vivo=0.80" % (len(buf or b"") // 2), flush=True)
        buf = None
        continue
    print("R\tdal file\tdal=0.50|file=0.50", flush=True)
'''


def helper(tmp_path, mode="ok"):
    p = tmp_path / f"aria-apple-stt-{mode}"
    p.write_text(f"#!{sys.executable}\n" + FAKE.replace("{mode}", mode))
    p.chmod(p.stat().st_mode | stat.S_IEXEC)
    return str(p)


def frames(n=20, seed=0):
    rng = np.random.default_rng(seed)
    return [(rng.standard_normal(512) * 2000).astype(np.int16) for _ in range(n)]


async def ready(stt, wait=5.0):
    stt.live_warm()
    for _ in range(int(wait / 0.02)):
        if stt.live_ready() or (stt._live is not None and stt._live.old):
            return stt.live_ready()
        await asyncio.sleep(0.02)
    return stt.live_ready()


async def say_live(stt, fr, pre=3):
    assert stt.live_begin(fr[:pre])
    for f in fr[pre:]:
        stt.live_feed(f)
    audio = np.concatenate(fr)
    stt.live_finish(audio)
    return audio


async def test_the_live_text_is_used_for_the_same_phrase(tmp_path):
    stt = AppleSTT({"helper": helper(tmp_path)})
    assert await ready(stt)
    audio = await say_live(stt, frames())
    text = await stt.transcribe(audio, 16000)
    assert text == f"dal vivo {len(audio) + 8000}"               # tutto l'audio (pre-ascolto compreso) + mezzo secondo di silenzio in coda
    assert stt.last_conf and stt.last_conf["words"][0][0] == "dal"
    stt.close()


async def test_a_different_audio_is_recognized_from_the_whole_file(tmp_path):
    stt = AppleSTT({"helper": helper(tmp_path)})
    assert await ready(stt)
    await say_live(stt, frames(seed=1))
    other = np.concatenate(frames(seed=2))
    assert await stt.transcribe(other, 16000) == "dal file"         # (non e' la frase ascoltata dal vivo: quel testo si butta)
    assert stt._live.result is None
    stt.close()


async def test_the_old_helper_stays_on_the_whole_file(tmp_path):
    stt = AppleSTT({"helper": helper(tmp_path, "old")})
    assert not await ready(stt)
    assert stt._live.old and not stt.live_begin(frames()[:3])
    stt.live_warm()                                                   # (non si riprova: va aggiornato con app/install.sh)
    assert stt._live._starting is None or stt._live._starting.done()
    assert await stt.transcribe(np.concatenate(frames()), 16000) == "dal file"
    stt.close()


async def test_a_cancelled_phrase_does_not_steal_the_next_answer(tmp_path):
    stt = AppleSTT({"helper": helper(tmp_path)})
    assert await ready(stt)
    stt.live_begin(frames(seed=3)[:2])
    stt.live_cancel()                                                 # (un clic: la frase si butta, la risposta «C» arriva lo stesso)
    audio = await say_live(stt, frames(n=10, seed=4))
    assert await stt.transcribe(audio, 16000) == f"dal vivo {len(audio) + 8000}"
    stt.close()


async def test_two_phrases_in_a_row_each_get_their_own_answer(tmp_path):
    stt = AppleSTT({"helper": helper(tmp_path)})
    assert await ready(stt)
    await say_live(stt, frames(n=6, seed=5))                          # la prima non si trascrive (es. l'accordatore)
    audio = await say_live(stt, frames(n=9, seed=6))
    assert await stt.transcribe(audio, 16000) == f"dal vivo {len(audio) + 8000}"
    stt.close()


@pytest.mark.parametrize("mode", ["hang", "crash", "empty"])
async def test_any_trouble_falls_back_to_the_whole_file(tmp_path, monkeypatch, mode):
    monkeypatch.setattr(AppleLive, "END_TIMEOUT", 0.3)
    stt = AppleSTT({"helper": helper(tmp_path, mode)})
    assert await ready(stt)
    audio = await say_live(stt, frames())
    assert await stt.transcribe(audio, 16000) == "dal file"
    if mode != "empty":
        assert not stt.live_ready()                                   # caduto o muto: si spegne e si riprova piu' tardi
    stt.close()


async def test_another_language_ignores_the_live_text(tmp_path):
    stt = AppleSTT({"helper": helper(tmp_path)})
    assert await ready(stt)
    audio = await say_live(stt, frames())
    assert await stt.transcribe(audio, 16000, lang="en") == "dal file"     # (la pratica d'inglese: il gemello in inglese, col file intero)
    assert stt._live.result is None
    stt.close()


async def test_nothing_starts_when_the_live_listening_is_never_asked(tmp_path):
    stt = AppleSTT({"helper": helper(tmp_path)})
    assert not stt.live_begin(frames()[:3]) and not stt.live_ready()
    stt.live_feed(frames()[0])
    stt.live_finish(np.concatenate(frames()))
    stt.live_cancel()
    assert stt._live is None
    assert await stt.transcribe(np.concatenate(frames()), 16000) == "dal file"
    stt.close()


async def test_a_missing_helper_never_breaks_the_listening(tmp_path):
    stt = AppleSTT({"helper": str(tmp_path / "manca")})
    assert not await ready(stt, 0.5)
    assert not stt.live_begin(frames()[:3])
    stt.live_feed(frames()[0])
    stt.live_finish(np.concatenate(frames()))
