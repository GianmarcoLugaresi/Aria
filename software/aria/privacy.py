"""Modalita' privata (MEMO-06) anche nei log: con l'interruttore acceso, nelle righe del registro le parti variabili (le frasi dette, quello che
risponde Aria, gli indirizzi chiesti a internet, gli errori) diventano «(…)»; restano solo i numeri (durate, livelli del microfono).

Il filtro va sui gestori del logging (main.py, dopo basicConfig): cosi' copre le righe di tutti i moduli, anche delle librerie (httpx scrive
gli indirizzi delle ricerche). Legge solo il valore gia' in memoria dell'interruttore (Memory._priv): mai il database da un altro thread.
"""
from __future__ import annotations

import logging

REDACTED = "(…)"
_mem = None


def bind(memory) -> None:
    """La memoria di cui guardare l'interruttore."""
    global _mem
    _mem = memory


def active() -> bool:
    m = _mem
    if m is None:
        return False
    try:
        return bool(getattr(m, "_priv", (0.0, False))[1])
    except Exception:                                                              # noqa: BLE001
        return False


def _keep(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


class RedactFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if record.args and active():
            if isinstance(record.args, dict):
                record.args = {k: (v if _keep(v) else REDACTED) for k, v in record.args.items()}
            else:
                record.args = tuple(v if _keep(v) else REDACTED for v in record.args)
        if active() and record.exc_info:                                          # (il testo di un errore puo' contenere la frase)
            record.exc_info, record.exc_text = None, None
        return True


class HostOnly(logging.Filter):
    """httpx scrive ogni indirizzo chiesto («HTTP Request: GET https://sito/percorso?domanda …»): nel registro resta solo il sito, sempre
    (il percorso di una pagina letta, SAPERE-10, o di una ricerca dice cosa stai leggendo o cercando)."""

    def filter(self, record: logging.LogRecord) -> bool:
        a = record.args
        if isinstance(a, tuple) and len(a) > 1 and str(record.msg).startswith("HTTP Request"):
            host = getattr(a[1], "host", None)
            if host:
                record.args = (a[0], f"{getattr(a[1], 'scheme', 'https')}://{host}/…") + tuple(a[2:])
        return True


def install(logger: logging.Logger | None = None) -> RedactFilter:
    """Mette il filtro su tutti i gestori del logger (di solito quello principale), e quello degli indirizzi sul logger di httpx."""
    lg = logger or logging.getLogger()
    for h in lg.handlers:
        for f in h.filters:
            if isinstance(f, RedactFilter):
                break
        else:
            h.addFilter(RedactFilter())
    hx = logging.getLogger("httpx")
    if not any(isinstance(f, HostOnly) for f in hx.filters):
        hx.addFilter(HostOnly())
    return RedactFilter()
