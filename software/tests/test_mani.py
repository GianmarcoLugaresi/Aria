"""Il programma delle mani finto per le prove (stesso protocollo di helpers/aria_ax.swift): una finestra in memoria, ogni comando ricevuto finisce in un file JSONL,
e un file «scenario» (JSON, riletto a ogni comando) dice cosa rispondere: errori, lentezza, «ascolto», permesso, «preso». Nessun mouse, nessuna tastiera."""
import json
import os
import stat
import sys

SCRIPT = r'''#!@@PY@@
import json, os, queue, sys, threading, time
D = "@@DIR@@"
LOG, SCEN, STATE = os.path.join(D, "log.jsonl"), os.path.join(D, "scenario.json"), os.path.join(D, "state.json")
Q = queue.Queue()
ABORT = threading.Event()


def reader():
    for line in sys.stdin:
        line = line.strip()
        if line == "!":
            ABORT.set()
            note({"fai": "!"})
        elif line:
            Q.put(line)
    Q.put(None)


def note(o):
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(json.dumps(o, ensure_ascii=False) + "\n")


def load(p, d):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return d


def say(o):
    sys.stdout.write(json.dumps(o, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def davanti(s, st):
    w = s["win"]
    els = {e["i"]: e for e in w["elements"]}
    foc = st.get("focus", w.get("focus"))
    campo = None
    if foc is not None and foc in els:
        e = els[foc]
        campo = {"r": e["r"], "t": e.get("t", []), "testo": e["r"] in ("AXTextField", "AXTextArea", "AXSearchField"), "pw": bool(e.get("pw")), "web": bool(e.get("web"))}
    return {"ok": True, "app": w["app"], "bid": w["bid"], "pid": w["pid"], "win": w["win"], "f": w["f"], "campo": campo or {}, "ascolto": s.get("ascolto", "eventi")}


def main():
    threading.Thread(target=reader, daemon=True).start()
    sys.stdout.write("READY\n")
    sys.stdout.flush()
    while True:
        line = Q.get()
        if line is None:
            return
        s, st = load(SCEN, {}), load(STATE, {})
        if not line.startswith("{"):
            note({"semplice": line})
            say({"ax": bool(s.get("perm", True))})
            continue
        q = json.loads(line)
        note(q)
        fai = q.get("fai")
        ABORT.clear()
        slow = (s.get("slow") or {}).get(fai)
        if slow:
            if ABORT.wait(slow):
                say({"ok": False, "why": "fermo"})
                continue
        err = (s.get("err") or {}).get(fai)
        if err:
            say({"ok": False, "why": err})
            continue
        w = s.get("win") or {}
        els = {e["i"]: e for e in w.get("elements", [])}
        if fai == "ciao":
            say({"ok": True, "ax": bool(s.get("perm", True)), "ascolto": s.get("ascolto", "eventi")})
        elif fai == "inizio":
            say(davanti(s, st) if s.get("perm", True) else {"ok": False, "why": "perm"})
        elif fai == "fine":
            say({"ok": True, **({"preso": s["preso"]} if s.get("preso") else {})})
        elif fai in ("davanti", "segui"):
            say(davanti(s, st))
        elif fai in ("pagina", "tasti", "scorri", "premi", "trascina"):
            if fai == "premi" or fai == "trascina":
                e = els.get(q.get("i"))
                if e and e.get("off"):
                    say({"ok": False, "why": "spento"}); continue
            say({"ok": True})
        elif fai == "finestre":
            say({"ok": True, "finestre": s.get("finestre", [])})
        elif fai == "elenco":
            out = []
            for e in w.get("elements", []):
                if q.get("soltanto") == "menu":
                    if not e.get("m"):
                        continue
                elif e.get("m") and not q.get("menu"):
                    continue
                if bool(e.get("dock")) != bool(q.get("dock")):
                    continue
                out.append(e)
            say({"ok": True, "elementi": out})
        elif fai == "clic":
            e = els.get(q.get("i"))
            if e is not None and e.get("off"):
                say({"ok": False, "why": "spento"})
            else:
                say({"ok": True})
        elif fai == "scrivi":
            i = q.get("i")
            foc = i if i is not None else st.get("focus", w.get("focus"))
            if foc is None or foc not in els or els[foc]["r"] not in ("AXTextField", "AXTextArea", "AXSearchField"):
                say({"ok": False, "why": "nocampo"}); continue
            if els[foc].get("pw"):
                say({"ok": False, "why": "password"}); continue
            vals = st.setdefault("valori", {})
            old = vals.get(str(foc), "")
            vals[str(foc)] = (old + q.get("testo", "")) if q.get("modo") == "aggiungi" else q.get("testo", "")
            st["focus"] = foc
            with open(STATE, "w", encoding="utf-8") as f:
                json.dump(st, f)
            say({"ok": True, "letto": s.get("letto", "si")})
        elif fai == "punto":
            say({"ok": True})
        else:
            say({"ok": False, "why": "fallito"})


main()
'''


def window(elements, **k):
    return {"app": "Pagine", "bid": "com.example.finestra", "pid": 4242, "win": "Documento", "f": [0, 0, 800, 600], "elements": elements, **k}


def b(i, nome, x, y, r="AXButton", w=80, h=24, **k):
    return {"i": i, "r": r, "t": [nome], "f": [x, y, w, h], **k}


class Fake:
    """Il programma finto in una cartella: `path` = il programma, `scenario(**)` cambia le risposte, `log()` = i comandi ricevuti, `valori()` = quello che e' stato scritto."""

    def __init__(self, folder):
        self.dir = str(folder)
        self.path = os.path.join(self.dir, "aria-ax-finto")
        with open(self.path, "w", encoding="utf-8") as f:
            f.write(SCRIPT.replace("@@PY@@", sys.executable).replace("@@DIR@@", self.dir))
        os.chmod(self.path, os.stat(self.path).st_mode | stat.S_IXUSR)
        self.s = {}

    def scenario(self, **k):
        self.s.update(k)
        with open(os.path.join(self.dir, "scenario.json"), "w", encoding="utf-8") as f:
            json.dump(self.s, f)

    def log(self):
        try:
            with open(os.path.join(self.dir, "log.jsonl"), encoding="utf-8") as f:
                return [json.loads(x) for x in f if x.strip()]
        except OSError:
            return []

    def cmds(self, *nomi):
        return [x for x in self.log() if x.get("fai") in nomi]

    def valori(self):
        try:
            with open(os.path.join(self.dir, "state.json"), encoding="utf-8") as f:
                return json.load(f).get("valori", {})
        except (OSError, ValueError):
            return {}


# ================================================================================= le prove
import asyncio
import logging
import sys as _sys

import pytest

from aria import confirm as C
from aria import intent
from aria import intent_mani as IM
from aria import mani as MANI
from aria.textutil import ToolCall
from test_powers import make

pytestmark = pytest.mark.skipif(os.name == "nt", reason="funzioni del Mac")


def finestra(**k):
    el = [b(1, "Salva", 100, 50), b(2, "Annulla", 200, 50), b(3, "Invia", 300, 50), b(4, "Elimina", 400, 50), b(5, "Compra ora", 500, 50), b(6, "Stampa", 600, 50, off=True),
          b(7, "OK", 100, 400), b(8, "OK", 500, 395), b(10, "Nome", 100, 150, r="AXTextField", w=200), b(11, "Cognome", 100, 200, r="AXTextField", w=200),
          b(12, "Password", 100, 250, r="AXTextField", w=200, pw=True), b(13, "Email", 100, 300, r="AXTextField", w=200)]
    return window(el, **k)


class World:
    def __init__(self, t, fake, runner):
        self.t, self.fake, self.r = t, fake, runner

    async def say(self, text):
        c = intent.detect(text, [], screen_on=False)
        assert c is not None and c.name == "MANI", (text, c)
        return await self.t.run(c)

    async def run(self, *mosse, debole=False):
        return await self.t.run(IM.call(list(mosse), debole))


@pytest.fixture
def w(tmp_path, monkeypatch, request):
    monkeypatch.setattr(_sys, "platform", "darwin")
    t, r = make(tmp_path, powers={"screen_mac": False})
    fake = Fake(tmp_path)
    fake.scenario(win=finestra())
    t.cfg["screen"] = {"ax_helper": fake.path}
    t.mani_attesa = 0.01
    opened = []

    async def segna(self, c, secondi):
        return True

    async def pannello(self):
        opened.append(1)

    monkeypatch.setattr(MANI.HandsTools, "_segna", segna)
    monkeypatch.setattr(MANI.HandsTools, "_apri_pannello", pannello)
    monkeypatch.setattr(MANI, "_pick", lambda *coppie: i18n.pick(*coppie[0]))
    world = World(t, fake, r)
    world.panel = opened
    request.addfinalizer(lambda: (t._hands().close(), t.ax and t.ax.close()))
    return world


from aria import i18n  # noqa: E402


def clicks(w):
    return [x for x in w.fake.cmds("clic")]


def typed(w):
    return [x["testo"] for x in w.fake.cmds("scrivi")]


def tok_of(out):
    parts = out.split("|", 3)
    assert parts[0] in ("@CONFERMA", "@CHIEDI"), out
    return parts[1], parts[2], parts[3]


# ---------------------------------------------------------------- cliccare
async def test_a_click_goes_to_the_named_button_and_is_reported(w):
    assert await w.say("clicca su Salva") == "Cliccato."
    assert [(x["i"], x["n"]) for x in clicks(w)] == [(1, 1)]
    assert [x["fai"] for x in w.fake.log()][:2] == ["inizio", "elenco"] and w.fake.log()[-1]["fai"] == "fine"
    assert w.t.mani_ultime == [{"f": "clicca", "x": "Salva"}]


async def test_double_and_right_click_are_passed_on(w):
    await w.say("doppio clic su Salva")
    await w.say("tasto destro su Annulla")
    assert [(x["i"], x["n"], x.get("b")) for x in clicks(w)] == [(1, 2, None), (2, 1, "destro")]


@pytest.mark.parametrize("nome", ["Invia", "Elimina", "Compra ora"])
async def test_a_click_that_cannot_be_undone_asks_a_full_yes_and_does_nothing_before_it(w, nome):
    out = await w.run({"f": "clicca", "x": nome})
    tool, tok, q = tok_of(out)
    assert out.startswith("@CONFERMA|MANI_OK|") and nome in q and clicks(w) == []
    assert (await w.t.run(ToolCall("MANI_OK", tok))) == "Cliccato."
    assert [x["i"] for x in clicks(w)] == [{"Invia": 3, "Elimina": 4, "Compra ora": 5}[nome]]


def test_a_button_whose_name_ends_with_now_keeps_its_name():
    assert IM.mosse_di(intent.detect("clicca su Compra ora", [], False).arg) == [{"f": "clicca", "x": "Compra ora"}]


async def test_a_confirmation_token_works_only_once(w):
    _t, tok, _q = tok_of(await w.say("clicca su Invia"))
    await w.t.run(ToolCall("MANI_OK", tok))
    assert await w.t.run(ToolCall("MANI_OK", tok)) == C.expired() and len(clicks(w)) == 1
    assert await w.t.run(ToolCall("MANI_OK", "inventato")) == C.expired()


async def test_the_app_changed_between_the_question_and_the_yes_stops_everything(w):
    _t, tok, _q = tok_of(await w.say("clicca su Invia"))
    w.fake.scenario(win=finestra() | {"pid": 999})
    out = await w.t.run(ToolCall("MANI_OK", tok))
    assert out.startswith("Nel frattempo è cambiata l'app davanti") and clicks(w) == []
    assert w.fake.log()[-1]["fai"] == "fine"


async def test_a_disabled_button_is_not_pressed(w):
    out = await w.say("clicca su Stampa")
    assert out == "«Stampa» adesso è disattivato: non si può premere." and clicks(w) == []


async def test_what_is_not_there_is_said_with_the_users_words_only(w):
    out = await w.say("clicca su Pippo")
    assert out.startswith("Non vedo «Pippo» nella finestra davanti.") and clicks(w) == []
    for etichetta in ("Salva", "Annulla", "Invia", "Elimina", "Nome", "Cognome", "Password", "Email", "OK"):
        assert etichetta not in out


async def test_a_numbered_click_and_a_name_that_is_not_a_number(w):
    out = await w.say("clicca il sette")
    assert out.startswith("Non vedo un 7 da cliccare") and clicks(w) == []
    assert (await w.say("clicca sul secondo OK")) == "Cliccato." and [x["i"] for x in clicks(w)] == [8]       # (il secondo in ordine di lettura: stessa riga, a destra)


# ---------------------------------------------------------------- due uguali: quale?
@pytest.mark.parametrize("risposta,atteso", [("il due", 8), ("il secondo", 8), ("il primo", 7), ("quello in alto", 8), ("quello in basso", 7), ("l'ultimo", 8), ("il 2", 8)])
async def test_two_equal_buttons_ask_which_one_and_the_answer_picks_it(w, risposta, atteso):
    out = await w.say("clicca su OK")
    tool, tok, q = tok_of(out)
    assert out.startswith("@CHIEDI|MANI_SCELTA|") and "due uguali" in q and clicks(w) == []
    assert await w.t.run(ToolCall("MANI_SCELTA", f"{tok}|{risposta}")) == "Cliccato."
    assert [x["i"] for x in clicks(w)] == [atteso]


async def test_a_nonsense_answer_to_which_one_clicks_nothing(w):
    _t, tok, _q = tok_of(await w.say("clicca su OK"))
    out = await w.t.run(ToolCall("MANI_SCELTA", f"{tok}|boh forse mela"))
    assert out.startswith("Non ho capito quale, quindi non ho cliccato niente") and clicks(w) == []
    assert await w.t.run(ToolCall("MANI_SCELTA", f"{tok}|il due")) == C.expired()


async def test_a_different_command_as_the_answer_to_which_one_is_done_instead(w):
    _t, tok, _q = tok_of(await w.say("clicca su OK"))
    assert await w.t.run(ToolCall("MANI_SCELTA", f"{tok}|clicca su Salva")) == "Cliccato."
    assert [x["i"] for x in clicks(w)] == [1]


# ---------------------------------------------------------------- scrivere
async def test_typing_in_a_named_field(w):
    assert await w.say("scrivi Luca nel campo nome") == "Scritto."
    assert w.fake.valori() == {"10": "Luca"} and w.fake.cmds("scrivi")[0]["i"] == 10


async def test_typing_in_the_current_field_and_the_same_text_twice(w):
    w.fake.scenario(win=finestra(focus=11))
    await w.say("scrivi ciao a tutti nel campo di testo")
    await w.run({"f": "scrivi", "x": "ciao a tutti", "c": ""})
    cmds = w.fake.cmds("scrivi")
    assert [x["testo"] for x in cmds] == ["ciao a tutti", "ciao a tutti"] and all("i" not in x for x in cmds)
    assert w.fake.valori() == {"11": "ciao a tutti"}                                              # (sostituisce, non raddoppia)


async def test_the_same_text_in_two_named_fields(w):
    await w.run({"f": "scrivi", "x": "Luca", "c": "nome"}, {"f": "scrivi", "x": "Luca", "c": "cognome"})
    assert w.fake.valori() == {"10": "Luca", "11": "Luca"}


async def test_typing_with_no_field_and_no_cursor_says_so_and_does_not_guess(w):
    out = await w.run({"f": "scrivi", "x": "ciao", "c": ""})
    assert out.startswith("Non vedo un campo di testo attivo") and w.fake.valori() == {}


async def test_typing_in_a_field_that_does_not_exist(w):
    out = await w.run({"f": "scrivi", "x": "ciao", "c": "telefono"})
    assert out == "Non vedo un campo che si chiami «telefono»: cliccaci tu e dimmi «scrivi qui…»." and w.fake.cmds("scrivi") == []


async def test_a_password_field_is_refused_by_name_and_by_the_cursor(w):
    out = await w.say("scrivi segreto nel campo password")
    assert out == "È un campo per password: quello compilalo tu." and w.fake.cmds("scrivi") == []
    w.fake.scenario(win=finestra(focus=12))
    out = await w.run({"f": "scrivi", "x": "segreto", "c": ""})
    assert out == "È un campo per password: quello compilalo tu." and w.fake.valori() == {}


async def test_the_loose_form_falls_back_to_the_whole_text_when_the_field_does_not_exist(w):
    w.fake.scenario(win=finestra(focus=11))
    assert await w.say("scrivi grazie nel messaggio") == "Scritto."
    assert [x["testo"] for x in w.fake.cmds("scrivi")] == ["grazie nel messaggio"] and "i" not in w.fake.cmds("scrivi")[0]
    assert (await w.say("scrivi Luca nel nome")) == "Scritto." and w.fake.cmds("scrivi")[-1]["i"] == 10          # …ma se il campo c'e', ci va solo il nome


async def test_my_email_is_asked_not_guessed_and_the_answer_is_typed(w):
    out = await w.say("inserisci la mia email nella casella email")
    tool, tok, q = tok_of(out)
    assert out.startswith("@CHIEDI|MANI_TESTO|") and q.startswith("Dimmi cosa ci scrivo") and w.fake.cmds("scrivi") == []
    assert await w.t.run(ToolCall("MANI_TESTO", f"{tok}|luca chiocciola example punto com")) == "Scritto."
    assert w.fake.valori() == {"13": "luca@example.com"}


async def test_a_password_that_is_mine_is_never_typed_by_aria(w):
    out = await w.run({"f": "scrivi", "x": "la mia password", "c": "password", "mio": "password"})
    assert out.startswith("Password, carte e conti non li scrivo io") and w.fake.cmds("scrivi") == []


# ---------------------------------------------------------------- invio nelle chat, cancellare
@pytest.mark.parametrize("bid", ["com.apple.MobileSMS", "net.whatsapp.WhatsApp"])
async def test_return_in_a_chat_app_asks_before_sending_and_quotes_what_was_typed(w, bid):
    w.fake.scenario(win=finestra(bid=bid, focus=10))
    out = await w.say("scrivi ci vediamo alle nove e premi invio")
    tool, tok, q = tok_of(out)
    assert out.startswith("@CONFERMA|MANI_OK|") and q == "Ho scritto «ci vediamo alle nove»: lo invio?"
    assert [x for x in w.fake.cmds("tasti") if x["combo"] == "return"] == []
    assert await w.t.run(ToolCall("MANI_OK", tok)) == "Fatto."
    assert [x["combo"] for x in w.fake.cmds("tasti")] == ["return"]


async def test_return_in_a_normal_app_does_not_ask(w):
    w.fake.scenario(win=finestra(focus=10))
    assert await w.say("scrivi ci vediamo alle nove e premi invio") == "Fatto."
    assert [x["combo"] for x in w.fake.cmds("tasti")] == ["return"]


async def test_clear_all_asks_first_and_outside_a_text_field_does_nothing(w):
    w.fake.scenario(win=finestra(focus=10))
    out = await w.say("cancella tutto")
    tool, tok, q = tok_of(out)
    assert q == "Cancello tutto il testo del campo in cui c'è il cursore?" and w.fake.cmds("tasti") == []
    await w.t.run(ToolCall("MANI_OK", tok))
    assert [x["combo"] for x in w.fake.cmds("tasti")] == ["cmd+a", "delete"]


async def test_delete_outside_a_text_field_is_refused(w):
    out = await w.say("cancella l'ultima parola")
    assert out == "Il cursore non è in un testo: non cancello niente." and w.fake.cmds("tasti") == []
    assert await w.say("cancella tutto") == "@PASSA"                                                    # (debole: se non c'e' niente da fare ne parla il chatbot)


# ---------------------------------------------------------------- piu' mosse
async def test_several_steps_are_done_in_order_and_the_user_is_told_once(w):
    w.fake.scenario(win=finestra(focus=10))
    out = await w.say("clicca su Salva, scrivi ciao nel campo nome e premi invio")
    assert out == "Fatto."
    seq = [(x["fai"], x.get("i") or x.get("combo")) for x in w.fake.log() if x["fai"] in ("clic", "scrivi", "tasti")]
    assert seq == [("clic", 1), ("scrivi", 10), ("tasti", "return")]
    assert [x["fai"] for x in w.fake.log() if x["fai"] == "inizio"] == ["inizio"] and w.fake.log()[0] == {"fai": "inizio", "attento": True}


async def test_it_stops_at_the_first_problem_and_says_how_many_steps_were_done(w):
    out = await w.say("clicca su Salva, poi su Pippo e poi su Annulla")
    assert out.startswith("Ho fatto il primo passo, poi mi sono fermata. Non vedo «Pippo»") and [x["i"] for x in clicks(w)] == [1]
    out = await w.run({"f": "clicca", "x": "Salva"}, {"f": "clicca", "x": "Annulla"}, {"f": "clicca", "x": "Pippo"})
    assert out.startswith("Ho fatto i primi 2 passi, poi mi sono fermata.")


async def test_an_unknown_piece_means_nothing_at_all_is_sent_to_the_helper(w):
    out = await w.say("clicca su Salva, sgranocchia la tastiera e poi clicca su Annulla") if False else await w.run(
        {"f": "clicca", "x": "Salva"}, {"f": "?", "x": "sgranocchia la tastiera"}, {"f": "clicca", "x": "Annulla"})
    assert out == "Ho capito quasi tutto, ma non «sgranocchia la tastiera»: dimmelo in un altro modo e lo faccio. Per ora non ho toccato niente."
    assert w.fake.log() == [] and w.t.mani_ultime is None


async def test_the_user_taking_over_the_mouse_stops_the_job_and_says_so(w):
    w.fake.scenario(preso="mouse")
    out = await w.say("clicca su Salva, poi su Annulla")
    assert out.startswith("Hai ripreso tu il comando, quindi mi fermo qui.")
    w.fake.scenario(preso=None, err={"clic": "utente"})
    out = await w.say("clicca su Salva, poi su Annulla")
    assert out.startswith("Hai ripreso tu il comando, quindi mi fermo qui.")


async def test_several_steps_in_a_row_are_refused_when_the_helper_cannot_notice_the_user(w):
    w.fake.scenario(ascolto="no")
    out = await w.say("clicca su Salva, poi su Annulla")
    assert out.startswith("Più cose di fila non le faccio") and clicks(w) == []
    assert await w.say("clicca su Salva") == "Cliccato."                                                  # una cosa sola si puo'


@pytest.mark.parametrize("why,frase", [("cambiata", "Davanti è comparsa un'altra app"), ("vietata", "Qui non clicco e non scrivo"), ("coperto", "è coperto da un'altra finestra"),
                                       ("sparito", "è cambiato proprio mentre lo cliccavo"), ("fuori", "è fuori dallo schermo"), ("fermo", "Mi sono fermata."), ("boh", "Non ci sono riuscita")])
async def test_helper_errors_are_told_in_plain_words(w, why, frase):
    w.fake.scenario(err={"inizio": why} if why in ("vietata", "cambiata", "fermo", "boh") else {"clic": why})
    out = await w.say("clicca su Salva")
    assert frase in out
    for etichetta in ("Salva", "AXButton"):
        assert etichetta not in out.replace("«Salva»", "")


# ---------------------------------------------------------------- permessi e poteri
async def test_missing_permission_asks_once_opens_the_panel_and_a_weak_sentence_is_not_asked_again(w):
    w.fake.scenario(perm=False)
    out = await w.say("scrivi ciao")
    assert out.startswith("Per cliccare e scrivere al posto tuo mi serve il permesso «Accessibilità»") and len(w.panel) == 1
    out = await w.say("scrivi ciao")                                                                    # parole da copiare: lo ridice, ma il pannello non si riapre ogni volta
    assert out.startswith("Per scriverlo mi serve il permesso «Accessibilità»") and len(w.panel) == 1
    assert await w.say("copia") == "@PASSA" and len(w.panel) == 1
    out = await w.say("clicca su Salva")                                                                # una frase sicura: lo ridice, in un altro modo
    assert out.startswith("macOS dice che il permesso «Accessibilità» manca ancora") and len(w.panel) == 2 and clicks(w) == []


async def test_the_power_press_type_off_and_not_a_mac(w, tmp_path, monkeypatch):
    t2, _r = make(tmp_path, powers={"press_type": False})
    out = await t2.run(IM.call([{"f": "clicca", "x": "Salva"}]))
    assert out.startswith("Cliccare e scrivere nelle app è spento") and "Poteri" in out
    assert await t2.run(IM.call([{"f": "scrivi", "x": "ciao", "c": ""}], True)) == "@PASSA"
    monkeypatch.setattr(_sys, "platform", "linux")
    assert await w.say("clicca su Salva") == "Cliccare e scrivere al posto tuo lo so fare solo sul Mac."
    assert await w.say("indietro") == "@PASSA" and w.fake.log() == []


async def test_a_weak_sentence_with_nothing_to_do_goes_back_to_the_chatbot(w):
    assert await w.say("scegli rosso") == "@PASSA"                                                       # nessun elemento si chiama cosi'
    assert clicks(w) == []


# ---------------------------------------------------------------- annullare a meta'
async def test_a_job_cancelled_in_the_middle_sends_the_stop_line_then_ends_and_the_next_command_works(w):
    w.fake.scenario(slow={"scorri": 30})
    job = asyncio.ensure_future(w.say("clicca su Salva, scorri giù e poi clicca su Annulla"))
    for _ in range(300):
        if w.fake.cmds("scorri"):
            break
        await asyncio.sleep(0.02)
    assert w.fake.cmds("scorri")
    job.cancel()
    with pytest.raises(asyncio.CancelledError):
        await job
    fai = [x["fai"] for x in w.fake.log()]
    assert fai[-2:] == ["!", "fine"] and fai.index("!") > fai.index("scorri") and [x["i"] for x in clicks(w)] == [1]
    w.fake.scenario(slow={})
    assert await w.say("clicca su Annulla") == "Cliccato." and [x["i"] for x in clicks(w)] == [1, 2]


# ---------------------------------------------------------------- registro e memoria dell'ultimo lavoro
async def test_the_log_never_contains_the_dictated_text_or_the_labels(w, caplog):
    with caplog.at_level(logging.INFO):
        await w.say("scrivi Luca Rossi nel campo nome e premi invio")
        await w.say("clicca su Salva")
        await w.say("clicca su Pippo")
        await w.say("scrivi segreto nel campo password")
    testo = "\n".join(r.getMessage() for r in caplog.records)
    assert "mani:" in testo
    for parola in ("Luca", "Rossi", "segreto", "Salva", "Annulla", "Pippo", "password"):
        assert parola not in testo, parola


async def test_after_a_job_the_last_moves_are_remembered_and_after_a_refusal_they_are_not(w):
    await w.say("clicca su Salva")
    assert w.t.mani_ultime == [{"f": "clicca", "x": "Salva"}]
    await w.run({"f": "?", "x": "boh"}, {"f": "clicca", "x": "Salva"})
    assert w.t.mani_ultime is None
    await w.say("clicca su Annulla")
    assert w.t.mani_ultime
    w.t.cfg["powers"]["press_type"] = False
    await w.say("clicca su Annulla")
    assert w.t.mani_ultime is None


async def test_the_tools_are_not_in_the_hands_of_the_chatbot_and_the_helper_is_never_a_real_one(w):
    from aria.tools import MODEL_TOOLS
    assert MANI.STRUMENTI == {"MANI", "MANI_OK", "MANI_SCELTA", "MANI_TESTO"} and not (MANI.STRUMENTI & set(MODEL_TOOLS))
    assert w.t.hands is None or w.t.hands.helper == w.fake.path


# ---------------------------------------------------------------- «torna indietro» e «cerca… e premi invio»
def con_menu(bid, indietro_spento=False):
    return finestra(bid=bid) | {"elements": [*finestra()["elements"], b(20, "Indietro", 0, 0, r="AXMenuItem", m="Cronologia", off=indietro_spento), b(21, "Cerca", 100, 20, r="AXSearchField", w=200)]}


@pytest.fixture
def musica(w, monkeypatch):
    fatte = []
    vero = w.t.run

    async def run(call):
        if call.name == "MUSICA":
            fatte.append(call.arg)
            return "Ecco la canzone di prima."
        return await vero(call)

    monkeypatch.setattr(w.t, "run", run)
    return fatte


async def test_go_back_in_a_browser_uses_the_menu_item_and_not_the_music(w, musica):
    w.fake.scenario(win=con_menu("com.apple.Safari"))
    await w.say("torna indietro")
    assert [x["i"] for x in w.fake.cmds("premi")] == [20] and musica == []


@pytest.mark.parametrize("bid,spento", [("com.apple.finder", False), ("com.apple.Safari", True), ("com.example.finestra", False)])
async def test_go_back_without_a_page_to_go_back_to_is_the_previous_song_as_before(w, musica, bid, spento):
    w.fake.scenario(win=con_menu(bid, spento))
    assert await w.say("torna indietro") == "Ecco la canzone di prima."
    assert musica == ["previous"] and w.fake.cmds("premi", "tasti", "clic") == []


@pytest.mark.parametrize("bid", ["com.apple.Safari", "com.example.finestra", "net.whatsapp.WhatsApp"])
async def test_search_and_press_return_presses_it_once_and_asks_nothing(w, bid):
    w.fake.scenario(win=con_menu(bid))
    out = await w.say("cerca gatti neri nella barra di ricerca e premi invio")
    assert [x["combo"] for x in w.fake.cmds("tasti")] == ["return"] and w.fake.valori() == {"21": "gatti neri"} and not out.startswith("@")


# ---------------------------------------------------------------- l'app non dice come si chiamano le cose: si leggono le scritte della finestra
class OcrFinto:
    def __init__(self, righe):
        self.righe, self.foto = righe, []

    def available(self):
        return True

    async def permission(self, ask=False):
        return True

    async def read(self, path):
        self.foto.append(path)
        return self.righe


@pytest.fixture
def scritte(w, monkeypatch, tmp_path):
    """`await scritte(poteri, righe)`: accende i poteri, e nella finestra ci sono (solo per l'OCR) quelle scritte: [(testo, x, y)] da 0 a 1."""
    from aria import screen as S
    foto = tmp_path / "finestra.png"

    async def cattura(window_id, timeout=8.0):
        assert window_id == 77                                                                           # solo la finestra davanti
        foto.write_bytes(b"x")
        return str(foto)

    monkeypatch.setattr(S, "capture_window", cattura)
    w.fake.scenario(finestre=[{"id": 77, "f": [100, 100, 800, 600], "l": 0}])

    def prepara(righe, **poteri):
        vero = w.t._on
        monkeypatch.setattr(w.t, "_on", lambda n: poteri[n] if n in poteri else vero(n))
        w.t.ocr = OcrFinto([S.Line(t, x, y, 0.1, 0.03) for t, x, y in righe])
        return w.t.ocr, foto
    return prepara


@pytest.mark.parametrize("poteri", [{"screen_mac": True, "screen_model": False}, {"screen_mac": False, "screen_model": True}])
async def test_a_writing_the_app_does_not_name_is_found_by_reading_the_front_window(w, scritte, poteri):
    ocr, foto = scritte([("Nuova partita", 0.5, 0.25), ("Opzioni", 0.5, 0.5)], **poteri)
    assert await w.say("clicca su Nuova partita") == "Cliccato."
    assert [(x["x"], x["y"]) for x in clicks(w)] == [(500.0, 250.0)]                                      # 100 + 0,5 x 800, 100 + 0,25 x 600
    assert len(ocr.foto) == 1 and not foto.exists()                                                      # la foto si cancella subito


async def test_without_screen_reading_or_in_private_mode_no_photo_is_taken(w, scritte):
    ocr, _ = scritte([("Nuova partita", 0.5, 0.25)], screen_mac=False, screen_model=False)
    assert (await w.say("clicca su Nuova partita")).startswith("Non vedo «Nuova partita»") and ocr.foto == [] and clicks(w) == []


async def test_in_private_mode_no_photo_is_taken(w, scritte, monkeypatch):
    ocr, _ = scritte([("Nuova partita", 0.5, 0.25)], screen_mac=True)
    monkeypatch.setattr(w.t, "memory", type("M", (), {"private": True})())
    assert (await w.say("clicca su Nuova partita")).startswith("Non vedo") and ocr.foto == []


async def test_two_equal_writings_are_not_clicked_at_random_she_asks_which_one(w, scritte):
    scritte([("Gioca", 0.2, 0.2), ("Gioca", 0.8, 0.8)], screen_mac=True)
    tool, token, domanda = tok_of(await w.say("clicca su Gioca"))
    assert tool == "MANI_SCELTA" and domanda == "Ne vedo due uguali e ci ho messo i numeri: quale?" and clicks(w) == []
    assert await w.t.run(ToolCall("MANI_SCELTA", f"{token}|il secondo")) == "Cliccato."
    assert [(x["x"], x["y"]) for x in clicks(w)] == [(740.0, 580.0)]


async def test_if_the_window_moved_between_the_question_and_the_answer_nothing_is_clicked(w, scritte):
    scritte([("Gioca", 0.2, 0.2), ("Gioca", 0.8, 0.8)], screen_mac=True)
    _tool, token, _ = tok_of(await w.say("clicca su Gioca"))
    w.fake.scenario(win=finestra() | {"f": [40, 40, 800, 600]})
    assert (await w.t.run(ToolCall("MANI_SCELTA", f"{token}|il secondo"))).startswith("Nel frattempo la finestra è cambiata") and clicks(w) == []


async def test_a_risky_writing_is_asked_first(w, scritte):
    scritte([("Elimina partita", 0.5, 0.9)], screen_mac=True)
    out = await w.say("clicca su Elimina partita")
    tool, token, domanda = tok_of(out)
    assert tool == "MANI_OK" and "Elimina partita" in domanda and clicks(w) == []
    await w.t.run(ToolCall("MANI_OK", token))
    assert [(x["x"], x["y"]) for x in clicks(w)] == [(500.0, 640.0)]


# ---------------------------------------------------------------- il testo lungo, detto con le pause
async def test_the_long_sentence_with_a_pause_is_typed_whole(w):
    testo = "ciao sono Francesco, mi piace molto Aria e controllerà il pc per qualche giorno"
    w.fake.scenario(win=window([b(21, "Messaggio", 100, 400, r="AXTextArea", w=400)], focus=21))
    for t in (f"scrivi nel campo di testo, {testo}", f"scrivi nel campo di testo {testo}", f"mi iscrivi nel campo di testo: {testo}", f"scrivi qui. {testo}"):
        n = len(typed(w))
        assert await w.say(t) in ("Scritto.", "Ecco, l'ho scritto."), t
        assert typed(w)[n:] == [testo], t


async def test_words_to_copy_without_a_field_say_so_instead_of_chatting(w):
    w.fake.scenario(win=window([b(1, "Salva", 100, 400)]))
    out = await w.say("scrivi ciao sono Francesco")
    assert out.startswith("Non vedo un campo di testo attivo") and "scrivi qui" in out and w.fake.valori() == {}
    assert await w.run({"f": "scrivi", "x": "ciao", "c": ""}, debole=True) == "@PASSA" and w.fake.valori() == {}            # (senza il segno «alla lettera» resta una chiacchiera)


async def test_a_field_name_said_without_a_pause_is_split_with_the_real_fields(w):
    w.fake.scenario(win=window([b(10, "Targa", 100, 150, r="AXTextField", w=200), b(11, "Codice cliente", 100, 200, r="AXTextField", w=200)], focus=10))
    await w.say("scrivi nel campo targa AB123CD")
    assert typed(w)[-1:] == ["AB123CD"]
    await w.say("scrivi nel campo codice cliente 4521")
    assert typed(w)[-1:] == ["4521"]
    await w.say("scrivi nel campo targa ciao, come va")
    assert typed(w)[-1:] == ["ciao, come va"]
    await w.say("scrivi nel campo codice cliente, 4521")
    assert typed(w)[-1:] == ["4521"]


async def test_a_command_it_cannot_read_says_it_did_nothing(w):
    out = await w.t.run(IM.quasi("clicca boh"))
    assert out.startswith("Non ho capito cosa devo cliccare, quindi non ho cliccato niente") and clicks(w) == []
    out = await w.t.run(IM.quasi("scrivi boh nel campo"))
    assert out.startswith("Non ho capito bene cosa scrivere, o dove: non ho scritto niente")
