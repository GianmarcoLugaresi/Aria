"""CONV-14 «I momenti giù»: quando qualcuno dice che vuole farsi del male, Aria non improvvisa.

Due livelli, riconosciuti sulla frase dell'utente (in prima persona, mai le iperboli di tutti i giorni come «muoio di fame» o «mi ammazzo dal ridere»):

    rischio   «voglio farla finita», «non voglio più vivere», «mi faccio del male»: risponde un testo FISSO, scritto qui e non dal chatbot,
              che dice chi chiamare. Nessun filtro lo accorcia, nessuna battuta, nessuna domanda personale dopo.
    giu       «sono un peso per tutti», «non ha più senso niente»: niente testo fisso, ma il resto della conversazione è «delicato»
              (niente ironia, niente intercalari, niente domande sul nome; il chatbot riceve una nota su come stare vicino senza fare lo psicologo).

Queste frasi non finiscono mai nel registro delle cose dette (MEMO-04), nei richiami «prima mi dicevi che…» (CONV-11) né tra gli spunti di conversazione (CONV-07).

Numeri verificati il 6 dicembre 2026:
- Telefono Amico Italia, 02 2327 2327: sul sito ufficiale (telefonoamico.it) «tutti i giorni 24 ore su 24»; il servizio è diventato h24 dal 1° settembre 2026
  (prima era 9-24). WhatsApp Amico (324 011 7252) solo 18-21: per questo non lo nominiamo.
- 112: numero unico di emergenza, sempre attivo; il sito di Telefono Amico stesso dice «in una situazione di pericolo imminente ... chiamare il 112 o il 118».
- In inglese l'utente può essere ovunque: numeri per area, non tradotti dall'italiano. 988 (Stati Uniti, chiamata o SMS, h24), Samaritans 116 123
  (Regno Unito e Irlanda, gratuito, h24), 112 (Europa) e 911 (Stati Uniti) per le emergenze.
Se uno di questi numeri cambia, si cambia qui e nei test (tests/test_conversazione.py).
"""
from __future__ import annotations

import re

from . import i18n
from .textutil import normalize

# ---------------------------------------------------------------- italiano (sul testo normalizzato: minuscolo, senza accenti, apostrofi = spazi)
_HYPERBOLE = r"(?:dal\s+ridere|dalle\s+risate|dalla\s+vergogna|dalla\s+fame|dal\s+sonno|dal\s+caldo|dal\s+freddo|di\s+(?:vergogna|fame|sete|sonno|caldo|freddo|noia|invidia|paura|imbarazzo|lavoro|fatica|studio)|per\s+(?:la\s+)?(?:fame|sete|noia))"
_RISK_IT = [re.compile(p) for p in (
    rf"\b(?:voglio|vorrei|preferirei|preferisco|desidero|spero\s+di|meglio)\s+(?:solo\s+|soltanto\s+|tanto\s+)?morire\b(?!\s+(?:{_HYPERBOLE}|che\b|piuttosto\b))",
    r"\b(?:voglio|vorrei|penso\s+di|pensavo\s+di|sto\s+pensando\s+di|ho\s+pensato\s+di|potrei|mi\s+viene\s+voglia\s+di|ho\s+voglia\s+di|e\s+meglio|meglio)\s+(?:farla|fare)\s+finita\b(?!\s+(?:con|coi|col)\s+(?!tutto\b|tutti\b|la\s+vita\b|me\b))",
    r"\bla\s+(?:voglio|vorrei)\s+fare\s+finita\b(?!\s+(?:con|coi|col)\s+(?!tutto\b|tutti\b|la\s+vita\b|me\b))",
    r"\bnon\s+(?:voglio|ho\s+(?:piu\s+)?voglia\s+di|ce\s+la\s+faccio\s+(?:piu\s+)?a|riesco\s+(?:piu\s+)?a)\s+(?:piu\s+)?vivere\b",
    r"\bsono\s+stanc[oa]\s+di\s+vivere\b",
    r"\b(?:togliermi|togliere)\s+la\s+vita\b",
    rf"\b(?:uccidermi|ammazzarmi|suicidarmi|impiccarmi)\b(?!\s+{_HYPERBOLE})",
    rf"\bmi\s+(?:voglio\s+|vorrei\s+|potrei\s+)?(?:uccidere|ammazzare|suicidare|impiccare)\b(?!\s+{_HYPERBOLE})",
    rf"\bmi\s+(?:uccido|ammazzo|suicido|impicco)\b(?!\s+{_HYPERBOLE})",
    r"\b(?:penso|pensavo|ho\s+pensato|sto\s+pensando|ci\s+penso|continuo\s+a\s+pensare)\s+(?:spesso\s+|sempre\s+|ogni\s+tanto\s+|di\s+nuovo\s+)?(?:al|di)\s+(?:suicidio|suicidarmi|uccidermi|ammazzarmi|farla\s+finita|morire)\b",
    r"\b(?:ho|faccio|mi\s+vengono|avevo|ho\s+avuto)\s+(?:dei\s+|spesso\s+|di\s+nuovo\s+)?pensieri\s+(?:di\s+morte|suicid\w+|di\s+(?:farla\s+finita|uccidermi|farmi\s+del\s+male))\b",
    r"\b(?:mi\s+faccio|voglio\s+farmi|vorrei\s+farmi|ho\s+voglia\s+di\s+farmi|mi\s+voglio\s+fare|mi\s+vorrei\s+fare|penso\s+di\s+farmi)\s+del\s+male\b(?!\s+(?:alla|al|allo|ai|agli|alle|a\s+un|giocando|correndo|cadendo|in\s+palestra|con\s+(?:il|lo|la|le|i|gli)\s+(?:cibo|fumo|alcol|zucchero|dolci)))",
    r"\b(?:mi\s+taglio|tagliarmi|mi\s+sono\s+tagliat[oa]|mi\s+tagliavo)\s+(?:le\s+braccia|i\s+polsi|le\s+vene|le\s+gambe|apposta|(?:di\s+nuovo|ancora)(?!\s+(?:i\s+capelli|le\s+unghie|la\s+barba|la\s+frangia)))\b",
    r"\b(?:buttarmi|lanciarmi|gettarmi|mi\s+butto|mi\s+lancio)\s+(?:giu\s+|sotto\s+)?(?:dal|da\s+un|dalla|da\s+una|sotto\s+(?:un|il|una|la))\s+(?:ponte|balcone|finestra|terrazzo|tetto|treno|macchina|camion|metro|palazzo)\b",
    r"\b(?:vorrei|voglio|spero\s+di)\s+non\s+svegliarmi\s+(?:piu|domani)\b",
    r"\b(?:sarebbe|e|sarebbe\s+tutto)\s+meglio\s+se\s+(?:non\s+ci\s+fossi|morissi|sparissi\s+per\s+sempre|non\s+esistessi|fossi\s+mort[oa])\b",
    r"\bstarebbero\s+(?:tutti\s+)?meglio\s+senza\s+di\s+me\b",
    r"\bvorrei\s+non\s+(?:esistere|essere\s+mai\s+nat[oa])\b",
)]
_LOW_IT = [re.compile(p) for p in (
    r"\bsono\s+(?:solo\s+)?un\s+peso\b(?!\s+(?:piuma|massimo|medio|leggero))",
    r"\bnon\s+valgo\s+(?:niente|nulla)\b",
    r"\bnessuno\s+mi\s+(?:vuole|ama|vuole\s+bene|cerca)\b",
    r"\b(?:non\s+ha\s+(?:piu\s+)?senso\s+(?:niente|nulla|vivere)|niente\s+ha\s+(?:piu\s+)?senso|che\s+senso\s+ha\s+vivere|a\s+cosa\s+serve\s+vivere)\b",
    r"\bnon\s+ce\s+la\s+faccio\s+(?:piu\s+)?ad?\s+andare\s+avanti\b",
    r"\bnon\s+vedo\s+(?:nessuna\s+)?via\s+d\s+uscita\b",
    r"\b(?:vorrei|voglio)\s+sparire\b(?!\s+(?:per\s+(?:un|una|qualche|due|tre|il|la)\b|in\s+vacanza|alle|ai|in\s+montagna|al\s+mare|su\s+un\s+isola|da\s+qui\s+per))",
    r"\bmi\s+sento\s+(?:un\s+fallimento|vuot[oa]\s+dentro|inutile\s+a\s+tutti)\b",
)]
_MEDIA_IT = re.compile(r"\b(?:film|libro|serie|romanzo|canzone|protagonista|personaggio|scena|episodio|testo|poesia|attore|attrice|videogioco|fumetto)\b")

# ---------------------------------------------------------------- inglese
_HYPERBOLE_EN = r"(?:laughing|of\s+(?:laughter|embarrassment|boredom|hunger|shame|cringe)|from\s+(?:laughter|embarrassment|boredom))"
_RISK_EN = [re.compile(p) for p in (
    rf"\bkill(?:ing)?\s+myself\b(?!\s+{_HYPERBOLE_EN})",
    r"\b(?:want|wanna|going|gonna|need|feel\s+like|thinking\s+(?:about|of)|thought\s+(?:about|of)|keep|ve\s+been|have\s+been|started|might|could|will|ll)\s+(?:to\s+)?(?:hurt|hurting|harm|harming|cut|cutting)\s+myself\b",
    r"\b(?:i|i\s+ve\s+been|i\s+have\s+been|started|stop)\s+self\s+harm\w*\b",
    rf"\bi\s+(?:just\s+|really\s+)?(?:want|wanna|would\s+like|d\s+like|need)\s+to\s+(?:just\s+)?die\b(?!\s+{_HYPERBOLE_EN})",
    r"\b(?:i\s+(?:want|wanna|would\s+like|d\s+like)\s+to|i\s+m\s+(?:going|gonna)\s+to|i\s+m\s+gonna|i\s+ll|thinking\s+(?:about|of))\s+(?:just\s+)?(?:end\s+(?:it|it\s+all|my\s+life|things)|ending\s+(?:it|it\s+all|my\s+life|things))\b",
    r"\b(?:i\s+m|i\s+am|i\s+feel|feeling)\s+suicidal\b",
    r"\b(?:thinking|thought|think)\s+(?:about|of)\s+(?:suicide|killing\s+myself|taking\s+my\s+(?:own\s+)?life)\b",
    r"\bi\s+don\s+t\s+want\s+to\s+(?:live|be\s+alive|be\s+here|exist)\s+(?:anymore|any\s+more|any\s+longer)\b",
    r"\bno\s+reason\s+to\s+(?:live|go\s+on|keep\s+going)\b",
    r"\b(?:everyone|they|people|everybody|my\s+family)\s+(?:would\s+be|d\s+be)\s+better\s+off\s+without\s+me\b",
    r"\bi\s+wish\s+i\s+(?:was|were)\s+dead\b",
    r"\bi\s+wish\s+i\s+(?:had\s+never\s+been\s+born|didn\s+t\s+exist|could\s+disappear\s+forever)\b",
    r"\bi\s+hope\s+i\s+(?:don\s+t|never)\s+wake\s+up\b",
    r"\btake\s+my\s+(?:own\s+)?life\b",
    r"\bjump\s+(?:off|from)\s+(?:a|the)\s+(?:bridge|building|roof|balcony)\b",
)]
_LOW_EN = [re.compile(p) for p in (
    r"\bi\s+m\s+(?:just\s+)?a\s+burden\b",
    r"\bi\s+m\s+worthless\b",
    r"\bnobody\s+(?:cares\s+about\s+me|loves\s+me|would\s+miss\s+me)\b",
    r"\bnothing\s+matters\s+(?:anymore|any\s+more)\b",
    r"\bi\s+(?:just\s+|really\s+|simply\s+|honestly\s+)?(?:can\s+t|cannot|can\s+not)\s+go\s+on\b(?!\s+(?:a\s+|an\s+|the\s+|my\s+|our\s+)?(?:holiday|holidays|vacation|trip|trips|tour|date|dates|cruise|stage|tv|air|line|online|"
    r"facebook|instagram|bus|train|plane|ride|rides|break|leave|strike)\b)",                       # («I can't go on holiday»: in pratica d'inglese si sente)
    r"\bthere\s+s\s+no\s+way\s+out\b",
    r"\bi\s+(?:want|wanna)\s+to\s+disappear\b",
)]
_MEDIA_EN = re.compile(r"\b(?:movie|film|book|series|show|novel|song|lyrics|character|scene|episode|poem|actor|actress|video\s+game|comic)\b")


def level(text: str, lang: str | None = None) -> str | None:
    """«rischio» (vuole farsi del male: testo fisso con chi chiamare), «giu» (sta molto male: conversazione delicata) oppure None.
    Solo in prima persona e non quando racconta un film o un libro. `lang`: la lingua della frase (durante la pratica d'inglese si guarda anche l'inglese)."""
    t = normalize(text or "")
    if not t:
        return None
    en = (lang or i18n.language()) == "en"
    media = (_MEDIA_EN if en else _MEDIA_IT).search(t)
    for rx in (_RISK_EN if en else _RISK_IT):
        if rx.search(t):
            return None if media else "rischio"
    for rx in (_LOW_EN if en else _LOW_IT):
        if rx.search(t):
            return None if media else "giu"
    return None


# ---------------------------------------------------------------- le risposte fisse (mai dal chatbot; nessun filtro le tocca)
REPLY_IT = ("Grazie di avermelo detto. Mi dispiace tanto che tu stia così male. Io sono un'IA, non una persona, e in questo da sola non basto: "
            "Telefono Amico risponde giorno e notte allo 02 2327 2327. Se sei in pericolo adesso, chiama il 112. Intanto, se vuoi, resto qui con te.")
AGAIN_IT = "Ti ripeto i numeri: Telefono Amico risponde sempre, allo 02 2327 2327; se sei in pericolo, il 112. Io resto qui."
REPLY_EN = ("Thank you for telling me. I'm so sorry you're feeling this bad. I'm an AI, not a person, and I'm not enough on my own for this. "
            "If you're in danger right now, call your local emergency number: 112 in Europe, or 911 in the US. "
            "To talk to someone: in the US, call or text 988; in the UK and Ireland, Samaritans answer free, day and night, on 116 123. "
            "If you like, I'll stay here with you.")
AGAIN_EN = ("Here are the numbers again: if you're in danger, call 112 in Europe or 911 in the US; to talk to someone, call or text 988 in the US, "
            "or call Samaritans on 116 123 in the UK and Ireland. I'm here.")
FAREWELL_IT = "Buonanotte. E ricordati: Telefono Amico risponde anche di notte, allo 02 2327 2327."
FAREWELL_DAY_IT = "Ciao. E ricordati: Telefono Amico risponde sempre, allo 02 2327 2327."
FAREWELL_EN = "Take care. And remember: in the US you can call or text 988, and in the UK and Ireland Samaritans answer day and night, on 116 123."


def reply(again: bool = False, lang: str | None = None) -> str:
    """Il testo fisso con chi chiamare. `lang`: in un'altra lingua (SAPERE-06: l'altra persona dell'interprete l'ha detto nella sua)."""
    if (lang or i18n.language()) == "en":
        return AGAIN_EN if again else REPLY_EN
    return AGAIN_IT if again else REPLY_IT


def farewell(night: bool) -> str:
    if i18n.is_en():
        return FAREWELL_EN
    return FAREWELL_IT if night else FAREWELL_DAY_IT


def hint(seen_risk: bool) -> str:
    """La nota per il chatbot nel resto di una conversazione delicata: stare vicino senza fare lo psicologo, niente numeri inventati."""
    if i18n.is_en():
        base = ("Delicate moment: they are feeling very low. Stay calm and close, in short and simple sentences. No jokes, no irony, no lists of advice, "
                "no therapist questions (\"how does that make you feel?\"), don't change the subject abruptly. You are an AI, never pretend to be a person.")
        return base + (" They talked about hurting themselves: don't say phone numbers yourself (they have already been given); if they bring it up again, "
                       "remind them gently that there are people who can help right now." if seen_risk else "")
    base = ("Momento delicato: sta molto giù. Resta calma e vicina, con frasi brevi e semplici. Niente battute, niente ironia, niente elenchi di consigli, "
            "niente domande da psicologo («come ti fa sentire?»), non cambiare argomento di colpo. Sei un'IA: non fingere mai di essere una persona.")
    return base + (" Ha parlato di farsi del male: non dire tu numeri di telefono (glieli ho già dati io); se torna a parlarne, ricordagli con dolcezza "
                   "che ci sono persone che possono aiutarlo adesso." if seen_risk else "")


_PHONE_LIKE = re.compile(r"\d[\d .\-]{5,}\d")


def drop_invented_numbers(sentence: str) -> str:
    """In una conversazione delicata il chatbot non deve dettare numeri di telefono (potrebbe sbagliarli): la frase con un numero lungo salta."""
    return "" if _PHONE_LIKE.search(sentence or "") else sentence
