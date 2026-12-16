"""VOCE-01 (ZONOS3-Mini, spento di fabbrica) e VOCE-02 (Qwen3-TTS 1.7B, versione Pesante): tutto con server finti, nessun modello vero, nessuna rete."""
import asyncio
import json
import sys
import time

import numpy as np

from aria import profiles as P
from aria import tts as T
from aria.tts import AutoTTS, QwenTTS, ZonosTTS, large_voice_fits

# finto server Qwen: la lunghezza dell'audio dice con quale modello e' partito (1,7B = 4800 campioni, 0,6B = 2400)
QWEN_FAKE = r'''
import json, os, sys, tempfile, wave
import numpy as np
big = "1.7B" in json.loads(sys.argv[1])["repo"]
sys.stdout.write("READY\n"); sys.stdout.flush()
for line in sys.stdin:
    req = json.loads(line)
    fd, path = tempfile.mkstemp(suffix=".wav"); os.close(fd)
    with wave.open(path, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000); w.writeframes((np.ones(4800 if big else 2400) * 1000).astype(np.int16).tobytes())
    sys.stdout.write(json.dumps({"id": req["id"], "path": path, "sec": 0.1}) + "\n"); sys.stdout.flush()
'''

# finto server ZONOS: WAV a 44,1 kHz (1 s = 44100 campioni), registra le richieste in un file
ZONOS_FAKE = r'''
import json, os, sys, tempfile, wave
import numpy as np
log = os.environ["ZLOG"]
sys.stdout.write("rumore\n"); sys.stdout.write("READY\n"); sys.stdout.flush()
for line in sys.stdin:
    req = json.loads(line)
    open(log, "a").write(line)
    fd, path = tempfile.mkstemp(suffix=".wav"); os.close(fd)
    with wave.open(path, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(44100); w.writeframes((np.ones(44100) * 1000).astype(np.int16).tobytes())
    sys.stdout.write(json.dumps({"id": req["id"], "path": path, "sec": 1.0, "sr": 44100}) + "\n"); sys.stdout.flush()
'''


class StubPocket:
    voice = "lola"

    def __init__(self):
        self.said = []

    def set_voice(self, n):
        self.voice = n

    async def synthesize(self, text, lang=None):
        self.said.append(text)
        return np.zeros(100, dtype=np.int16), 24000

    async def warmup(self):
        pass


def setup(tmp_path, monkeypatch, powers=(), profile=None, llm=None, ram=32.0, cached=()):
    cfg = tmp_path / "config.yaml"
    cfg.write_text("brains: []\n")
    for p in powers:
        P.set_power(str(cfg), p, True)
    if profile:
        P.set_setting(str(cfg), "profile", profile)
    if llm:
        P.set_setting(str(cfg), "llm_model", llm)
    q, z = tmp_path / "q.py", tmp_path / "z.py"
    q.write_text(QWEN_FAKE)
    z.write_text(ZONOS_FAKE)
    monkeypatch.setenv("ZLOG", str(tmp_path / "zlog.txt"))
    monkeypatch.setattr(T, "_ram_total_gb", lambda: ram)
    have = set(cached)

    def fake_cache(repo, filename, **k):
        return "/cache/x" if repo in have else None
    import huggingface_hub
    monkeypatch.setattr(huggingface_hub, "try_to_load_from_cache", fake_cache)
    t = AutoTTS({"kind": "natural", "voice": "lola", "_config_path": str(cfg), "server_cmd": [sys.executable, str(q)], "zonos_server_cmd": [sys.executable, str(z)]})
    t.pocket = StubPocket()
    downloads = []
    t.qwen._download_bg = lambda repo=None: downloads.append(repo or t.qwen.repo)
    t.zonos._download_bg = lambda: downloads.append("zonos")
    t.zonos.supported = lambda: True
    return t, str(cfg), have, downloads


async def wait_for(cond, secs=10):
    for _ in range(int(secs * 10)):
        if cond():
            return True
        await asyncio.sleep(0.1)
    return False


# ---------------------------------------------------------------- VOCE-02
def test_ram_gate_is_pure_and_a_16gb_mac_does_not_get_the_large_voice():
    assert 10.0 + 6.9 + 2.0 == 18.9
    assert not large_voice_fits(16.0) and not large_voice_fits(18.0) and not large_voice_fits(None)
    assert large_voice_fits(24.0) and large_voice_fits(18.9)
    assert large_voice_fits(20.0, pesante_gb=10.0) and not large_voice_fits(20.0, pesante_gb=12.0)


def test_new_powers_exist_and_are_off_by_default(tmp_path):
    cfg = tmp_path / "config.yaml"
    cfg.write_text("brains: []\n")
    pw = P.get_powers(str(cfg))
    for k in ("voice_natural", "voice_natural_large", "voice_zonos", "smart_turn"):
        assert k in P.POWERS and k in P.POWERS_OFF_BY_DEFAULT and pw[k] is False
    assert P.POWERS["smart_turn"] == ("Capisce quando hai finito di parlare",
                                      "Un modello minuscolo (Smart Turn, 9 MB) ascolta come chiudi la frase: se hai finito risponde subito, senza aspettare quasi un secondo di silenzio; "
                                      "se stai pensando («e poi…»), aspetta ancora un po'. Ascolta l'intonazione più che le parole: se ti interrompe quando fai una pausa "
                                      "a metà frase, spegnilo. La prima volta lo scarica da solo e nel frattempo vale la regola di prima.")
    assert "3,1 GB" in P.POWERS["voice_natural_large"][1] and "6,9 GB" in P.POWERS["voice_natural_large"][1] and "Pesante" in P.POWERS["voice_natural_large"][1]
    assert "1,6 parole su 100" in P.POWERS["voice_zonos"][1] and "mlx-audio" in P.POWERS["voice_zonos"][1] and "1,4 GB" in P.POWERS["voice_zonos"][1]
    assert "~1,7 GB" in P.POWERS["voice_natural"][1] and "0,9" not in P.POWERS["voice_natural"][1]


def test_active_profile_reads_settings_with_the_same_rules_as_the_settings_screen(tmp_path):
    cfg = tmp_path / "config.yaml"
    cfg.write_text("brains: []\n")
    assert P.active_profile(str(cfg)) == "media"
    P.set_setting(str(cfg), "profile", "pesante")
    assert P.active_profile(str(cfg)) == "pesante"
    P.set_setting(str(cfg), "profile", "boh")
    assert P.active_profile(str(cfg)) == "media"
    P.set_setting(str(cfg), "profile", P.CUSTOM)
    assert P.active_profile(str(cfg)) == P.CUSTOM


async def test_large_chain_downloads_only_with_the_power_on_pesante_and_enough_ram(tmp_path, monkeypatch):
    for powers, profile, ram in ((("voice_natural",), "pesante", 32.0),                          # potere grande spento: niente
                                 (("voice_natural", "voice_natural_large"), "media", 32.0),      # versione sbagliata: niente
                                 (("voice_natural", "voice_natural_large"), "pesante", 16.0)):   # Mac da 16 GB: niente
        t, cfg, have, downloads = setup(tmp_path, monkeypatch, powers, profile, ram=ram)
        assert not t.qwen.usable() and t.qwen.repo == QwenTTS.REPO
        assert QwenTTS.REPO_LARGE not in downloads
        assert t.qwen._large_pending is False
    t, cfg, have, downloads = setup(tmp_path, monkeypatch, ("voice_natural", "voice_natural_large"), "pesante")
    assert not t.qwen.usable()
    assert downloads == [QwenTTS.REPO_LARGE]                                                    # parte solo il grande: il piccolo non si scarica in piu'
    await t.synthesize("ciao")
    assert t.pocket.said == ["ciao"]                                                            # niente scaricato: parla Pocket


async def test_switching_profile_alone_never_starts_the_large_download(tmp_path, monkeypatch):
    t, cfg, have, downloads = setup(tmp_path, monkeypatch, ("voice_natural",), "media")
    t.qwen.usable()
    P.set_setting(cfg, "profile", "pesante")
    t.qwen._large_cache = (-99.0, False)
    t.qwen._on_cache = (-99.0, False)
    t.qwen.usable()
    assert t.qwen.repo == QwenTTS.REPO and QwenTTS.REPO_LARGE not in downloads


async def test_chain_large_then_small_then_pocket_and_hot_switch_restarts_the_process(tmp_path, monkeypatch):
    t, cfg, have, downloads = setup(tmp_path, monkeypatch, ("voice_natural", "voice_natural_large"), "pesante", cached={QwenTTS.REPO})
    t.qwen.usable()
    assert await wait_for(t.qwen.usable)                                                        # il grande si scarica: nel frattempo il piccolo, che c'e'
    assert t.qwen.repo == QwenTTS.REPO and QwenTTS.REPO_LARGE in downloads
    pcm, sr = await t.synthesize("prima")
    assert len(pcm) == 2400 and t.pocket.said == []
    old = t.qwen.proc
    have.add(QwenTTS.REPO_LARGE)                                                                # finito il download del grande
    t.qwen._dl_large_cache = (-99.0, False)
    t.qwen._dl_cache = (-99.0, False)
    t.qwen._large_cache = (-99.0, False)
    assert not t.qwen.usable() and t.qwen.repo == QwenTTS.REPO_LARGE and t.qwen.proc is None   # riavvio pulito col modello nuovo
    assert await wait_for(t.qwen.usable)
    assert t.qwen.proc is not old and t.qwen._proc_repo == QwenTTS.REPO_LARGE
    pcm, sr = await t.synthesize("dopo")
    assert len(pcm) == 4800 and t.pocket.said == []
    P.set_power(cfg, "voice_natural_large", False)                                              # spento il potere: torna il piccolo
    t.qwen._large_cache = (-99.0, False)
    t.qwen._on_cache = (-99.0, False)
    assert not t.qwen.usable() and t.qwen.repo == QwenTTS.REPO
    assert await wait_for(t.qwen.usable)
    pcm, sr = await t.synthesize("ancora")
    assert len(pcm) == 2400
    t.qwen.close()


async def test_large_pending_and_small_missing_means_pocket(tmp_path, monkeypatch):
    t, cfg, have, downloads = setup(tmp_path, monkeypatch, ("voice_natural", "voice_natural_large"), "pesante")
    for _ in range(3):
        await t.synthesize("frase")
    assert t.pocket.said == ["frase"] * 3 and downloads == [QwenTTS.REPO_LARGE] * 3 and t.qwen.proc is None


# ---------------------------------------------------------------- VOCE-01
def test_voice_mapping_is_simple_female_or_male_by_language():
    z = ZonosTTS.zonos_voice
    assert z("lola", "it") == "ginevra" and z("aria", "it") == "ginevra" and z("marco", "it") == "lorenzo" and z("paul", "it") == "lorenzo"
    assert z("lola", "en") == "savannah" and z("giovanni", "en") == "wyatt"
    assert z("lola", "de") == "liesel" and z("marco", "es") == "rodrigo" and z("lola", "xx") == "ginevra"
    assert z(None, "it") == "ginevra"


def test_zonos_server_picks_voices_without_caring_for_case():
    from aria.zonostts_server import pick_voice
    voices = ["Ginevra", "Lorenzo", "jett"]
    assert pick_voice("lorenzo", voices) == "Lorenzo" and pick_voice("boh", voices) == "Ginevra" and pick_voice(None, ["jett"]) == "jett" and pick_voice("x", []) == "none"


def test_zonos_voices_come_out_at_the_same_volume():
    """Provato col modello vero: lorenzo e savannah uscivano ~12-14 dB sotto ginevra. Ora stesso volume, mai oltre il picco, il silenzio resta silenzio."""
    from aria.zonostts_server import level
    sr = 44100
    t = np.arange(sr) / sr
    speech = np.sin(2 * np.pi * 220 * t) * (np.sin(2 * np.pi * 3 * t) > 0)       # «parole» e pause
    gap = np.zeros(sr // 2)

    def voiced_rms(x):
        f = x[: x.size // 441 * 441].reshape(-1, 441)
        e = np.sqrt((f ** 2).mean(axis=1))
        v = e[e > e.max() * 0.1]
        return float(np.sqrt((v ** 2).mean()))
    loud = level(np.concatenate([speech * 0.30, gap]))
    soft = level(np.concatenate([speech * 0.05, gap]))
    assert abs(20 * np.log10(voiced_rms(loud) / voiced_rms(soft))) < 0.5
    assert abs(voiced_rms(loud) - 0.12) < 0.01 and np.abs(loud).max() <= 0.97 + 1e-6
    assert np.all(loud[-sr // 4:] == 0)                                     # la pausa non si alza
    spiky = level(np.concatenate([speech * 0.02, [0.9], gap]))             # un picco solo: mai oltre 0,97
    assert np.abs(spiky).max() <= 0.97 + 1e-6
    assert np.all(level(np.zeros(sr)) == 0) and level(np.zeros(10)).size == 10
    whisper = level(speech * 0.001)                                         # quasi muto: al massimo x8
    assert np.abs(whisper).max() <= 0.001 * 8 + 1e-6


async def test_off_by_default_nothing_changes(tmp_path, monkeypatch):
    t, cfg, have, downloads = setup(tmp_path, monkeypatch)
    pcm, sr = await t.synthesize("Ciao")
    assert (len(pcm), sr) == (100, 24000) and t.pocket.said == ["Ciao"] and t.chunk_chars == 30
    assert not t.zonos.armed() and t.zonos.proc is None and downloads == []


async def test_zonos_speaks_at_44khz_with_normal_speed_and_a_mapped_voice(tmp_path, monkeypatch):
    t, cfg, have, downloads = setup(tmp_path, monkeypatch, ("voice_zonos",), cached={ZonosTTS.REPO})
    await t.synthesize("Primo")                                                                 # parte il processo: intanto Pocket
    assert t.pocket.said == ["Primo"]
    assert await wait_for(t.zonos.usable)
    pcm, sr = await t.synthesize("Secondo")
    assert len(pcm) == 44100 and sr == 44100 and t.pocket.said == ["Primo"] and t.chunk_chars == ZonosTTS.CHUNK
    t.set_voice("marco")
    await t.synthesize("Terzo")
    reqs = [json.loads(x) for x in open(tmp_path / "zlog.txt")]
    assert reqs[0]["voice"] == "ginevra" and reqs[0]["speed"] == 1.0 and reqs[0]["lang"] == "it" and reqs[1]["voice"] == "lorenzo"
    # la velocita' scelta dall'utente la applica Aria dopo (audiofx): un WAV a 44,1 kHz si allunga e si porta in uscita senza cambiare tono
    from aria.audio import resample
    from aria.audiofx import adjust
    slow = adjust(pcm, sr, speed=0.5)
    assert abs(len(slow) - 2 * len(pcm)) < 2000
    assert len(resample(pcm, sr, 24000)) == 24000
    t.zonos.close()


async def test_zonos_falls_back_to_pocket_and_keeps_one_sample_rate(tmp_path, monkeypatch):
    t, cfg, have, downloads = setup(tmp_path, monkeypatch, ("voice_zonos",), cached={ZonosTTS.REPO})
    t.zonos.supported = lambda: True
    await t.synthesize("x")
    assert await wait_for(t.zonos.usable)
    t.zonos.proc.kill()
    await asyncio.sleep(0.2)
    pcm, sr = await t.synthesize("morto")                                                       # ZONOS e' morto: la frase la dice Pocket (24 kHz)…
    assert t.pocket.said[-1] == "morto" and sr == 44100 and len(pcm) == round(100 * 44100 / 24000)   # …ma esce alla frequenza di ZONOS: i pezzi di una frase non si mescolano
    await t.zonos._starting                                                                     # (il riavvio in corso finisce prima di chiudere: chiudere un avvio a meta' lascia il ciclo asyncio appeso)
    t.zonos.close()


async def test_zonos_unsupported_mlx_audio_means_pocket_and_no_download(tmp_path, monkeypatch, caplog):
    t, cfg, have, downloads = setup(tmp_path, monkeypatch, ("voice_zonos",), cached={ZonosTTS.REPO})
    del t.zonos.supported                                                                       # la vera rilevazione (nel venv di sviluppo non c'e' mlx_audio)
    t.zonos._support = None
    with caplog.at_level("WARNING", logger="aria.tts"):
        for _ in range(3):
            await t.synthesize("Ciao")
    assert not t.zonos.usable() and t.zonos.proc is None and downloads == [] and t.pocket.said == ["Ciao"] * 3
    assert sum("ZONOS" in r.message for r in caplog.records) <= 1                              # un avviso solo
    assert (len(await t.synthesize("x")) == 2) and t.chunk_chars == 30


def test_zonos_detection_looks_for_the_zonos3_folder_without_importing_mlx(tmp_path, monkeypatch):
    pkg = tmp_path / "site" / "mlx_audio"
    (pkg / "tts" / "models" / "zonos2").mkdir(parents=True)
    (pkg / "__init__.py").write_text("raise ImportError('non si deve importare')")
    monkeypatch.syspath_prepend(str(tmp_path / "site"))
    assert ZonosTTS({}).supported() is False                                                   # 0.5.8: c'e' zonos2, non zonos3
    (pkg / "tts" / "models" / "zonos3").mkdir()
    assert ZonosTTS({}).supported() is True


async def test_never_in_the_light_version(tmp_path, monkeypatch):
    t, cfg, have, downloads = setup(tmp_path, monkeypatch, ("voice_zonos",), "leggera")
    assert t.zonos.enabled() is False                                                          # (come dice il testo del potere: nella Leggera no)
    t, cfg, have, downloads = setup(tmp_path, monkeypatch, ("voice_zonos",), "leggera", llm="apple:foundation")
    assert t.zonos.enabled() is False                                                          # (Aria non ha un chatbot di Apple: nessuna eccezione)
    t, cfg, have, downloads = setup(tmp_path, monkeypatch, ("voice_zonos",), "media")
    assert t.zonos.enabled() is True


async def test_chain_is_qwen_then_zonos_then_pocket(tmp_path, monkeypatch):
    t, cfg, have, downloads = setup(tmp_path, monkeypatch, ("voice_natural", "voice_zonos"), cached={QwenTTS.REPO, ZonosTTS.REPO})
    await t.synthesize("x")
    assert await wait_for(lambda: t.qwen.usable() and t.zonos.usable())
    pcm, sr = await t.synthesize("tutti pronti")
    assert (len(pcm), sr) == (2400, 24000)                                                      # vince la voce naturale
    P.set_power(cfg, "voice_natural", False)
    t.qwen._on_cache = (-99.0, False)
    pcm, sr = await t.synthesize("solo zonos")
    assert (len(pcm), sr) == (44100, 44100)
    P.set_power(cfg, "voice_zonos", False)
    t.zonos._on_cache = (-99.0, False)
    pcm, sr = await t.synthesize("solo pocket")
    assert (len(pcm), sr) == (100, 24000) and t.pocket.said[-1] == "solo pocket"
    assert t.zonos.proc is None and t.qwen.proc is None                                         # tutto spento: processi liberati


async def test_pieces_from_voices_at_different_rates_keep_their_speed():
    """conversation._synth_parts unisce i pezzi di una frase alla frequenza del PRIMO: un pezzo a 24 kHz (Pocket) dopo uno a 44,1 (ZONOS) si
    ricampiona invece di suonare quasi il doppio piu' veloce. Con frequenze uguali non cambia niente."""
    from tests.test_conversation import build
    a, *_ = build([], [])
    for rates, want in (([44100, 24000], 44100), ([24000, 24000], 24000)):
        it = iter(rates)

        async def synth(part, lang=None):
            sr = next(it)
            return np.full(sr // 10, 3000, dtype=np.int16), sr                       # 0,1 s di suono per pezzo

        a._synth = synth
        pcm, sr = await a._synth_parts(["prima parte,", "seconda"])
        assert sr == want
        voiced = int(np.count_nonzero(pcm))
        assert abs(voiced - 2 * want // 10) <= want // 100                          # due pezzi da 0,1 s ciascuno, alla stessa velocita'
