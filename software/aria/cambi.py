"""Cambio valute con i tassi ufficiali della Banca Centrale Europea (GIORNO-14): niente ricerca sul web, niente numeri inventati.

La BCE pubblica ogni giorno lavorativo (verso le 16) quanto vale un euro in ~30 valute: un file XML pubblico, senza chiave, che si tiene in
cache in data_dir. Se internet non c'e' si usano gli ultimi tassi salvati e si dice di che giorno sono.
Bitcoin e rublo non sono tra i tassi BCE: quelle domande vanno ancora alla ricerca web (lo decide intent con `supported`).
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import time
import xml.etree.ElementTree as ET

from . import i18n
from .textutil import normalize

ECB_URL = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml"

# codice -> (singolare, plurale) a voce
NAMES_IT = {
    "EUR": ("euro", "euro"), "USD": ("dollaro americano", "dollari americani"), "GBP": ("sterlina", "sterline"), "JPY": ("yen", "yen"),
    "CHF": ("franco svizzero", "franchi svizzeri"), "CNY": ("yuan", "yuan"), "INR": ("rupia indiana", "rupie indiane"), "SEK": ("corona svedese", "corone svedesi"),
    "NOK": ("corona norvegese", "corone norvegesi"), "DKK": ("corona danese", "corone danesi"), "CZK": ("corona ceca", "corone ceche"), "ISK": ("corona islandese", "corone islandesi"),
    "CAD": ("dollaro canadese", "dollari canadesi"), "AUD": ("dollaro australiano", "dollari australiani"), "NZD": ("dollaro neozelandese", "dollari neozelandesi"),
    "HKD": ("dollaro di Hong Kong", "dollari di Hong Kong"), "SGD": ("dollaro di Singapore", "dollari di Singapore"), "BRL": ("real brasiliano", "real brasiliani"),
    "MXN": ("peso messicano", "pesos messicani"), "PLN": ("zloty", "zloty"), "HUF": ("fiorino ungherese", "fiorini ungheresi"), "RON": ("leu rumeno", "lei rumeni"),
    "TRY": ("lira turca", "lire turche"), "KRW": ("won", "won"), "ZAR": ("rand", "rand"), "ILS": ("shekel", "shekel"), "THB": ("baht", "baht"),
    "MYR": ("ringgit", "ringgit"), "PHP": ("peso filippino", "pesos filippini"), "IDR": ("rupia indonesiana", "rupie indonesiane"),
}
NAMES_EN = {
    "EUR": ("euro", "euros"), "USD": ("US dollar", "US dollars"), "GBP": ("pound", "pounds"), "JPY": ("yen", "yen"), "CHF": ("Swiss franc", "Swiss francs"),
    "CNY": ("yuan", "yuan"), "INR": ("Indian rupee", "Indian rupees"), "SEK": ("Swedish krona", "Swedish kronor"), "NOK": ("Norwegian krone", "Norwegian kroner"),
    "DKK": ("Danish krone", "Danish kroner"), "CZK": ("Czech koruna", "Czech korunas"), "ISK": ("Icelandic krona", "Icelandic kronur"), "CAD": ("Canadian dollar", "Canadian dollars"),
    "AUD": ("Australian dollar", "Australian dollars"), "NZD": ("New Zealand dollar", "New Zealand dollars"), "HKD": ("Hong Kong dollar", "Hong Kong dollars"),
    "SGD": ("Singapore dollar", "Singapore dollars"), "BRL": ("Brazilian real", "Brazilian reais"), "MXN": ("Mexican peso", "Mexican pesos"), "PLN": ("zloty", "zlotys"),
    "HUF": ("forint", "forints"), "RON": ("Romanian leu", "Romanian lei"), "TRY": ("Turkish lira", "Turkish lira"), "KRW": ("won", "won"), "ZAR": ("rand", "rand"),
    "ILS": ("shekel", "shekels"), "THB": ("baht", "baht"), "MYR": ("ringgit", "ringgit"), "PHP": ("Philippine peso", "Philippine pesos"), "IDR": ("rupiah", "rupiah"),
}
_NO_CENTS = {"JPY", "KRW", "IDR", "HUF", "ISK"}                                    # valute senza centesimi (o quasi): si arrotonda all'unita'

# come si dicono (senza accenti, minuscolo) -> codice; i nomi piu' lunghi prima («dollari canadesi» prima di «dollari»)
_ALIASES_IT = {
    "euro": "EUR", "eur": "EUR",
    "dollari americani": "USD", "dollaro americano": "USD", "dollari usa": "USD", "dollaro usa": "USD", "dollari statunitensi": "USD",
    "dollari canadesi": "CAD", "dollaro canadese": "CAD", "dollari australiani": "AUD", "dollaro australiano": "AUD",
    "dollari neozelandesi": "NZD", "dollaro neozelandese": "NZD", "dollari di hong kong": "HKD", "dollaro di hong kong": "HKD",
    "dollari di singapore": "SGD", "dollaro di singapore": "SGD", "dollari": "USD", "dollaro": "USD", "usd": "USD",
    "sterline": "GBP", "sterlina": "GBP", "sterline inglesi": "GBP", "sterlina inglese": "GBP", "pound": "GBP", "sterline britanniche": "GBP",
    "yen": "JPY", "yen giapponesi": "JPY", "franchi svizzeri": "CHF", "franco svizzero": "CHF", "franchi": "CHF", "franco": "CHF",
    "yuan": "CNY", "renminbi": "CNY", "rupie indiane": "INR", "rupia indiana": "INR", "rupie": "INR", "rupia": "INR",
    "rupie indonesiane": "IDR", "rupia indonesiana": "IDR",
    "corone svedesi": "SEK", "corona svedese": "SEK", "corone norvegesi": "NOK", "corona norvegese": "NOK", "corone danesi": "DKK", "corona danese": "DKK",
    "corone ceche": "CZK", "corona ceca": "CZK", "corone islandesi": "ISK", "corona islandese": "ISK",
    "real": "BRL", "real brasiliani": "BRL", "real brasiliano": "BRL", "pesos messicani": "MXN", "peso messicano": "MXN", "pesos filippini": "PHP", "peso filippino": "PHP",
    "zloty": "PLN", "fiorini": "HUF", "fiorino": "HUF", "fiorini ungheresi": "HUF", "fiorino ungherese": "HUF", "lei": "RON", "leu": "RON", "lei rumeni": "RON", "leu rumeno": "RON",
    "lire turche": "TRY", "lira turca": "TRY", "won": "KRW", "won coreani": "KRW", "rand": "ZAR", "shekel": "ILS", "baht": "THB", "ringgit": "MYR",
}
_ALIASES_EN = {
    "euros": "EUR", "euro": "EUR", "eur": "EUR",
    "us dollars": "USD", "us dollar": "USD", "american dollars": "USD", "american dollar": "USD",
    "canadian dollars": "CAD", "canadian dollar": "CAD", "australian dollars": "AUD", "australian dollar": "AUD", "new zealand dollars": "NZD", "new zealand dollar": "NZD",
    "hong kong dollars": "HKD", "hong kong dollar": "HKD", "singapore dollars": "SGD", "singapore dollar": "SGD", "dollars": "USD", "dollar": "USD", "bucks": "USD", "usd": "USD",
    "pounds sterling": "GBP", "pound sterling": "GBP", "british pounds": "GBP", "british pound": "GBP", "pounds": "GBP", "pound": "GBP", "quid": "GBP", "sterling": "GBP", "gbp": "GBP",
    "yen": "JPY", "swiss francs": "CHF", "swiss franc": "CHF", "francs": "CHF", "franc": "CHF", "yuan": "CNY", "renminbi": "CNY",
    "indian rupees": "INR", "indian rupee": "INR", "rupees": "INR", "rupee": "INR", "rupiah": "IDR",
    "swedish kronor": "SEK", "swedish krona": "SEK", "norwegian kroner": "NOK", "norwegian krone": "NOK", "danish kroner": "DKK", "danish krone": "DKK",
    "czech korunas": "CZK", "czech koruna": "CZK", "icelandic kronur": "ISK", "icelandic krona": "ISK",
    "brazilian reais": "BRL", "brazilian real": "BRL", "reais": "BRL", "mexican pesos": "MXN", "mexican peso": "MXN", "philippine pesos": "PHP", "philippine peso": "PHP",
    "zlotys": "PLN", "zloty": "PLN", "forints": "HUF", "forint": "HUF", "lei": "RON", "leu": "RON", "turkish lira": "TRY", "lira": "TRY",
    "won": "KRW", "rand": "ZAR", "shekels": "ILS", "shekel": "ILS", "baht": "THB", "ringgit": "MYR",
}
_NOT_ECB = re.compile(r"\b(?:bitcoin|bitcoins|btc|ethereum|ether|crypto|cripto\w*|rubli|rublo|rubles?|roubles?|pesos argentini|peso argentino|argentine pesos?)\b")


def _aliases() -> dict[str, str]:
    return _ALIASES_EN if i18n.is_en() else _ALIASES_IT


def _alias_rx() -> str:
    return "|".join(sorted((re.escape(a) for a in _aliases()), key=len, reverse=True))


def _light(text: str) -> str:
    """Minuscolo e senza accenti, ma con la virgola e il punto dei decimali («12,50») e con i simboli diventati parole."""
    s = text.replace("€", " euro ").replace("$", " dollars " if i18n.is_en() else " dollari ").replace("£", " pounds " if i18n.is_en() else " sterline ").replace("¥", " yen ")
    s = re.sub(r"(?<=\d)[.](?=\d{3}(?!\d))", "", s) if not i18n.is_en() else re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", s)     # migliaia: 1.000 (it) / 1,000 (en)
    s = re.sub(r"(?<=\d)[,.](?=\d)", "§", s)
    s = normalize(s.replace("§", "SEPDOT")).replace("sepdot", ".")
    return re.sub(r"\s+", " ", s).strip()


def _amount(word: str) -> float | None:
    if re.fullmatch(r"\d+(?:\.\d+)?", word):
        return float(word)
    if i18n.is_en():
        from .everyday_en import num as num_en
        return num_en(word)
    from .everyday import num
    return num(word)


def supported(text: str) -> bool:
    """True se la domanda di cambio riguarda solo valute che la BCE pubblica (altrimenti si cerca sul web)."""
    t = _light(text)
    if _NOT_ECB.search(t):
        return False
    found = re.findall(rf"\b(?:{_alias_rx()})\b", t)
    return bool(found)


def parse(text: str) -> tuple[float | None, str, str] | None:
    """«quanti dollari sono 50 euro» -> (50, EUR, USD); «a quanto sta il dollaro» -> (None, EUR, USD); None se non si capisce."""
    t = _light(text)
    al = _aliases()
    cur = _alias_rx()
    n = r"(\d+(?:\.\d+)?|[a-z]+(?: e [a-z]+)?)"
    en = i18n.is_en()
    pats = ([rf"\bhow (?:many|much) (?P<to>{cur}) (?:is|are|do i get for|for|would i get for|will i get for|in) (?P<n>{n}) (?P<fr>{cur})\b",
             rf"\b(?:convert|change|exchange) (?P<n>{n}) (?P<fr>{cur}) (?:in|into|to) (?P<to>{cur})\b",
             rf"\b(?P<n>{n}) (?P<fr>{cur}) (?:in|into|to) (?P<to>{cur})\b",
             rf"\bhow much (?:is|are) (?P<n>{n}) (?P<fr>{cur}) (?:in|worth in) (?P<to>{cur})\b"] if en else
            [rf"\bquant[ioe]? (?P<to>{cur}) (?:sono|fanno|fa|e|vengono|ottengo|mi danno|danno|corrispondono a|valgono) (?:per |con )?(?P<n>{n}) (?P<fr>{cur})\b",
             rf"\b(?:converti|convertimi|cambia|cambiami|trasforma) (?P<n>{n}) (?P<fr>{cur}) in (?P<to>{cur})\b",
             rf"\b(?P<n>{n}) (?P<fr>{cur}) (?:in|a quanti|quanti) (?P<to>{cur})\b",
             rf"\bquanto (?:fanno|sono|valgono|vengono) (?P<n>{n}) (?P<fr>{cur}) in (?P<to>{cur})\b"])
    for p in pats:
        m = re.search(p, t)
        if m:
            a = _amount(m.group("n"))
            if a is None:
                continue
            return a, al[m.group("fr")], al[m.group("to")]
    # «a quanto sta il dollaro», «quanto vale la sterlina», «cambio euro dollaro», «tasso di cambio con lo yen»
    hits = list(re.finditer(rf"\b(?:{cur})\b", t))
    names = [al[x.group(0)] for x in hits]
    names = [c for i, c in enumerate(names) if c not in names[:i]]
    if len(names) == 1:                                                          # una valuta sola: deve essere lei la cosa di cui si chiede il valore
        first = hits[0]
        if re.search(r"\b(?:in|into|to|of|di|del|della|dello|degli|delle|al|alla)\s*$", t[:first.start()]) or re.match(r"\s+(?:of|di|d)\b", t[first.end():]):
            return None                                                          # «quanto vale l'oro in euro», «how much is a pound of butter»: si cerca
    if names and (re.search(r"\b(?:cambio|tasso|quanto vale|quanto sta|a quanto sta|a quanto e|quotazione|exchange rate|rate|worth|how much is|how strong is)\b", t)
                  or re.search(rf"^(?:what s|what is|how s|how is) the (?:{cur})(?: at| doing| worth| today| rate)*$", t)):
        if len(names) == 1:                                                          # «a quanto sta il dollaro» = un euro in dollari; «quanto vale l'euro» = un euro in dollari
            return (None, "EUR", names[0]) if names[0] != "EUR" else (None, "EUR", "USD")
        return None, names[0], names[1]
    return None


def parse_rates(xml_text: str) -> tuple[str, dict[str, float]]:
    root = ET.fromstring(xml_text)
    day, rates = "", {}
    for el in root.iter():
        if el.tag.endswith("Cube"):
            if el.get("time"):
                day = el.get("time")
            if el.get("currency") and el.get("rate"):
                try:
                    rates[el.get("currency")] = float(el.get("rate"))
                except ValueError:
                    continue
    if not day or not rates:
        raise ValueError("tassi BCE non riconosciuti")
    return day, rates


def convert(amount: float, fr: str, to: str, rates: dict[str, float]) -> float:
    r = {"EUR": 1.0, **rates}
    return amount / r[fr] * r[to]


def _say_money(x: float, code: str) -> str:
    """54,06 dollari -> «54 dollari americani e 6 centesimi»; gli yen senza centesimi; sopra i mille si arrotonda."""
    names = NAMES_EN if i18n.is_en() else NAMES_IT
    sing, plur = names.get(code, (code, code))
    if code in _NO_CENTS or x >= 1000:
        n = int(round(x))
        return f"{n} {sing if n == 1 else plur}"
    whole = int(x)
    cents = int(round((x - whole) * 100))
    if cents == 100:
        whole, cents = whole + 1, 0
    if whole == 0 and cents:
        return f"{cents} {'cents' if cents != 1 else 'cent'} of a {sing}" if i18n.is_en() else f"{cents} centesim{'i' if cents != 1 else 'o'} di {sing}"
    head = f"{whole} {sing if whole == 1 else plur}"
    if not cents:
        return head
    return head + (f" and {cents} cent{'s' if cents != 1 else ''}" if i18n.is_en() else f" e {cents} centesim{'i' if cents != 1 else 'o'}")


def _say_day(day: str, today: dt.date) -> str:
    try:
        d = dt.date.fromisoformat(day)
    except ValueError:
        return day
    if i18n.is_en():
        if d == today:
            return "at today's official ECB rate"
        if d == today - dt.timedelta(days=1):
            return "at yesterday's official ECB rate"
        from .speech_en import MONTHS
        return f"at the official ECB rate from {MONTHS[d.month - 1]} {d.day}"
    if d == today:
        return "di oggi"
    if d == today - dt.timedelta(days=1):
        return "di ieri"
    from .tools import MESI
    return f"del {'primo' if d.day == 1 else d.day} {MESI[d.month - 1]}"


def answer(parsed: tuple[float | None, str, str], day: str, rates: dict[str, float], today: dt.date, stale: bool = False) -> str:
    amount, fr, to = parsed
    if fr not in rates and fr != "EUR" or to not in rates and to != "EUR":
        return i18n.pick("Questa valuta non è tra i cambi ufficiali della BCE.", "That currency isn't among the ECB's official rates.")
    when = _say_day(day, today)
    tail = (i18n.pick(f", al cambio ufficiale BCE {when}", f", {when}") +
            (i18n.pick(": non riesco a collegarmi, quindi è l'ultimo che ho", ": I can't connect, so it's the latest one I have") if stale else "") + ".")
    if fr == to:
        return i18n.pick("È la stessa valuta.", "That's the same currency.")
    if amount is None:
        one = convert(1.0, fr, to, rates)
        if i18n.is_en():
            return f"One {NAMES_EN[fr][0]} is worth {_say_money(one, to)}{tail}"
        art = "Una" if NAMES_IT[fr][0].startswith(("sterlina", "rupia", "corona", "lira")) else "Un"
        return f"{art} {NAMES_IT[fr][0]} vale {_say_money(one, to)}{tail}"
    out = convert(amount, fr, to, rates)
    src = _say_money(amount, fr)
    if i18n.is_en():
        return f"{src} is about {_say_money(out, to)}{tail}"
    return f"{src[:1].upper() + src[1:]} sono circa {_say_money(out, to)}{tail}"


class RateCache:
    """I tassi BCE su disco (data_dir/cambi_bce.json): si riscaricano se sono di un giorno vecchio o dopo 6 ore."""

    def __init__(self, data_dir: str | None):
        self.path = os.path.join(data_dir, "cambi_bce.json") if data_dir else None
        self.mem: dict | None = None

    def load(self) -> dict | None:
        if self.mem is not None:
            return self.mem
        if self.path and os.path.exists(self.path):
            try:
                with open(self.path, encoding="utf-8") as f:
                    d = json.load(f)
                if isinstance(d, dict) and isinstance(d.get("rates"), dict) and d.get("day"):
                    self.mem = d
            except (OSError, ValueError):
                pass
        return self.mem

    def fresh(self, today: dt.date) -> bool:
        d = self.load()
        return bool(d) and d.get("day") == today.isoformat() or bool(d) and time.time() - float(d.get("fetched", 0)) < 6 * 3600

    def save(self, day: str, rates: dict[str, float]) -> None:
        self.mem = {"day": day, "rates": rates, "fetched": time.time()}
        if not self.path:
            return
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.mem, f)
            os.replace(tmp, self.path)
        except OSError:
            pass
