"""CONV-01: Smart Turn (fine del turno dall'audio). Tutto offline: sessione finta, nessuna rete, nessun modello vero."""
import threading
import time

import numpy as np
import pytest

from aria import smart_turn as S


def _chirp(n: int = 24000) -> np.ndarray:
    rng = np.random.default_rng(0)
    t = np.arange(n) / 16000
    return (0.3 * np.sin(2 * np.pi * (200 * t + 600 * t * t / (n / 16000))) + 0.02 * rng.standard_normal(n)).astype(np.float32)


# ---- log_mel
def test_shape_dtype():
    f = S.log_mel(_chirp())
    assert f.shape == (80, 800) and f.dtype == np.float32 and np.isfinite(f).all()


def test_front_padding():
    f = S.log_mel(_chirp(24000))                       # 1,5 s: davanti ci sono solo zeri
    assert np.allclose(f[:, 0:1], f[:, 100:101], atol=1e-6) and np.allclose(f[:, 0], f[:, 500], atol=1e-6)
    assert not np.allclose(f[:, 0], f[:, -1], atol=1e-3)
    assert not np.allclose(f[:, -2], f[:, 0], atol=1e-3)


def test_truncation_keeps_last_8s():
    a = _chirp(160000)
    assert np.array_equal(S.log_mel(a), S.log_mel(a[-128000:]))


def test_int16_equals_float():
    a16 = (_chirp(48000) * 20000).astype(np.int16)
    assert np.allclose(S.log_mel(a16), S.log_mel(a16.astype(np.float32) / 32768.0), atol=1e-6)


def test_golden_fingerprint():
    """Valori presi da transformers 5.18 (WhisperFeatureExtractor(chunk_length=8)) sullo stesso segnale."""
    gold = np.array([
        [-0.08777, 0.85456, 0.94459, 0.83949, 0.76466, 0.73886, 0.67523, 0.73462],
        [-0.14087, 0.85982, 0.53458, 0.84428, 1.79665, 0.83659, 0.81995, 0.64252],
        [-0.14087, 0.87781, 0.82936, 0.54401, 0.71570, 0.80098, 0.90070, 0.67825],
        [-0.14087, 0.88051, 0.78698, 0.71198, 0.84142, 0.77839, 0.72479, 0.81410]], dtype=np.float32)
    assert np.allclose(S.log_mel(_chirp())[::20, 640::20], gold, atol=1e-4)


def test_log_mel_speed():
    a = _chirp(128000)
    S.log_mel(a)
    t0 = time.perf_counter()
    for _ in range(5):
        S.log_mel(a)
    ms = (time.perf_counter() - t0) / 5 * 1000
    print(f"log_mel 8 s: {ms:.1f} ms")
    assert ms < 200                                    # (soglia larga per macchine cariche; atteso ben sotto 30 ms)


# ---- SmartTurn
class FakeSession:
    def __init__(self, p=0.9, boom=False):
        self.p, self.boom, self.calls = p, boom, []

    def run(self, names, feeds):
        self.calls.append(feeds)
        if self.boom:
            raise RuntimeError("onnx esploso")
        return [np.array([[self.p]], dtype=np.float32)]


def _st(p=0.9, power=True, boom=False, cfg=None):
    sess = FakeSession(p, boom)
    return S.SmartTurn(cfg or {}, session=sess, power_fn=lambda: power), sess


def test_complete_and_incomplete():
    st, sess = _st(0.9)
    assert st.is_complete(_chirp()) is True
    x = sess.calls[0]["input_features"]
    assert x.shape == (1, 80, 800) and x.dtype == np.float32
    assert st.last_ms > 0
    st, _ = _st(0.2)
    assert st.is_complete(_chirp()) is False
    assert st.probability(_chirp()) == pytest.approx(0.2)


def test_custom_threshold():
    st, _ = _st(0.6, cfg={"turn": {"smart_threshold": 0.8}})
    assert st.is_complete(_chirp()) is False
    st, _ = _st(0.6, cfg={"turn": {"smart_threshold": 0.3}})
    assert st.is_complete(_chirp()) is True


def test_session_error_gives_none_and_cooldown():
    st, sess = _st(boom=True)
    assert st.is_complete(_chirp()) is None
    assert len(sess.calls) == 1
    assert st.ready() is False and st._bad_until > time.monotonic() + 50
    assert st.is_complete(_chirp()) is None and len(sess.calls) == 1    # in pausa: non riprova
    st._bad_until = 0.0
    sess.boom = False
    assert st.is_complete(_chirp()) is True


def test_power_off_none_and_no_download(monkeypatch):
    called = []
    monkeypatch.setattr(S.SmartTurn, "_download_bg", lambda self: called.append(1))
    st, sess = _st(power=False)
    assert st.enabled() is False and st.ready() is False
    assert st.is_complete(_chirp()) is None and not sess.calls and not called


def test_onnxruntime_missing(monkeypatch):
    import builtins
    real = builtins.__import__

    def fake(name, *a, **k):
        if name.startswith("onnxruntime"):
            raise ImportError("no ort")
        return real(name, *a, **k)
    monkeypatch.setattr(builtins, "__import__", fake)
    st = S.SmartTurn({}, power_fn=lambda: True)
    assert st.enabled() is False and st.ready() is False
    assert st.is_complete(_chirp()) is None


def test_not_downloaded_starts_one_background_download(monkeypatch):
    import huggingface_hub
    started, gate = [], threading.Event()

    def fake_dl(repo, filename, **k):
        started.append((repo, filename))
        gate.wait(5)                                   # resta "in corso": un secondo ready() non deve avviarne un altro
        raise OSError("rete finta")
    monkeypatch.setattr(huggingface_hub, "hf_hub_download", fake_dl)
    monkeypatch.setattr(huggingface_hub, "try_to_load_from_cache", lambda *a, **k: None)
    st = S.SmartTurn({}, power_fn=lambda: True)
    monkeypatch.setattr(st, "_has_ort", lambda: True)
    assert st.ready() is False
    assert st.ready() is False
    st._dl_cache = (-99.0, False)
    assert st.is_complete(_chirp()) is None
    deadline = time.time() + 2
    while not started and time.time() < deadline:
        time.sleep(0.01)
    gate.set()
    st._dl.join(2)
    assert started == [(S.REPO, S.FILENAME)]
    assert st.ready() is False and len(started) == 1   # dopo l'errore: pausa di 300 s, niente nuovo tentativo
    assert st._dl_retry_at > time.monotonic() + 250
