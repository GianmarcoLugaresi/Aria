"""Le mani, la parte che capisce: dalla frase alla lista di mosse (intent_mani.py), in italiano e in inglese. Niente Mac: solo testo."""
import json
import re

import pytest

from aria import intent
from aria import intent_mani as IM

IGNORA = {"forse", "mia", "l", "cx"}                         # chiavi che non interessano al confronto (indizi interni)


def call_of(text):
    return intent.detect(text, [], screen_on=False)


def moves(text):
    c = call_of(text)
    assert c is not None and c.name == "MANI", (text, c)
    return [{k: v for k, v in m.items() if k not in IGNORA} for m in IM.mosse_di(c.arg)]


def C(x, **k):
    return {"f": "clicca", "x": x, **k}


def W(x, c="", **k):
    return {"f": "scrivi", "x": x, "c": c, **k}


def T(x, n=1):
    return {"f": "tasti", "x": x, "n": n}


RET = T("return")
ENT = {"f": "apri", "x": ""}


def A(x):
    return {"f": "apri", "x": x}


IT = [
    # ---- clic
    ("clicca su Salva", [C("Salva")]),
    ("cliccami Annulla", [C("Annulla")]),
    ("premi il pulsante Invia", [C("Invia", k="pulsante")]),
    ("fai clic su Accedi con Google", [C("Accedi con Google")]),
    ("schiaccia Salva con nome", [C("Salva con nome")]),
    ("pigia il tasto Continua", [C("Continua", k="pulsante")]),
    ("clicca sulla casella Accetto i termini", [C("Accetto i termini", k="casella")]),
    ("clicca sul link Dimenticata la password?", [C("Dimenticata la password?", k="link")]),
    ("clicca sulla scheda Impostazioni", [C("Impostazioni", k="scheda")]),
    ("clicca sul menu File", [C("File", k="menu")]),
    ("clicca sul campo di ricerca", [C("@cerca", k="campo")]),
    ("clicca su Aggiungi al carrello", [C("Aggiungi al carrello")]),
    ("doppio clic su Documento senza titolo", [C("Documento senza titolo", n=2)]),
    ("clicca due volte su Mario", [C("Mario", n=2)]),
    ("tasto destro su Salva", [C("Salva", b="destro")]),
    ("fai tasto destro su Scrivania", [C("Scrivania", b="destro")]),
    ("clicca sull'icona di WhatsApp nel Dock", [C("WhatsApp", d="dock", k="icona")]),
    ("clicca due volte sull'icona di Finder nel Dock", [C("Finder", d="dock", k="icona", n=2)]),
    ("fai clic sull'icona di Spotify nel Dock", [C("Spotify", d="dock", k="icona")]),
    ("clicca sul primo risultato", [C("primo risultato", o=1)]),
    ("clicca sul secondo OK", [C("secondo OK", o=1)]),
    ("clicca sul terzo video", [C("terzo video", o=1)]),
    ("apri il primo risultato", [{"f": "apri_el", "o": 1, "x": "primo risultato"}]),
    ("clicca il sette", [C("#7")]),
    ("clicca il ventitré", [C("#23")]),
    ("clicca il 2", [C("#2")]),
    ("cliccaci sopra", [C("@qui")]),
    ("clicca qui", [C("@qui")]),
    ("premi la stellina", [C("stellina")]),
    ("clicca su Salva, poi su Annulla e poi su Esporta PDF", [C("Salva"), C("Annulla"), C("Esporta PDF")]),
    ("clicca sul secondo pulsante OK e poi sul primo OK", [C("secondo pulsante OK", o=1), C("primo OK", o=1)]),
    ("clicca su File e poi su Salva con nome", [C("File"), C("Salva con nome")]),
    ("premi Aggiungi al carrello", [C("Aggiungi al carrello")]),
    ("clicca su Contatti", [C("Contatti")]),
    ("clicca su Condividi", [C("Condividi")]),
    ("fai clic su Mostra altro", [C("Mostra altro")]),
    # ---- scrivere
    ("scrivi Mario nel campo nome", [W("Mario", "nome")]),
    ("nel campo nome scrivi Mario Rossi", [W("Mario Rossi", "nome")]),
    ("nel campo cognome scrivi Bianchi", [W("Bianchi", "cognome")]),
    ("scrivi nella barra di ricerca gatti neri e premi invio", [W("gatti neri", "@cerca"), RET]),
    ("digita pizza nella barra di ricerca", [W("pizza", "@cerca")]),
    ("digita Gmail nella barra degli indirizzi", [W("Gmail", "@url")]),
    ("scrivi nel campo codice cliente: 4521", [W("4521", "codice cliente")]),
    ("inserisci il codice 4521 nel campo codice", [W("4521", "codice")]),
    ("digita 1500 euro nel campo importo", [W("1500 euro", "importo")]),
    ("nella casella oggetto scrivi Riunione di lunedì", [W("Riunione di lunedì", "oggetto")]),
    ("scrivi luca chiocciola example punto com nel campo email", [W("luca@example.com", "email")]),
    ("scrivi pane, latte e uova e premi invio", [W("pane, latte e uova"), RET]),
    ("scrivi ciao Luca, come stai? e premi invio", [W("ciao Luca, come stai?"), RET]),
    ("scrivi ci vediamo alle otto e mezza e premi invio", [W("ci vediamo alle otto e mezza"), RET]),
    ("digita pasta, pane e vino nel campo note", [W("pasta, pane e vino", "note")]),
    ("scrivi qui che arrivo tardi", [W("arrivo tardi")]),
    ("scrivi ok, va bene, grazie", [W("ok, va bene, grazie")]),
    ("scrivi tre punti e a capo", [W("tre punti"), {"f": "capo"}]),
    ("inserisci Roma, Firenze, Napoli nel campo città", [W("Roma, Firenze, Napoli", "citta")]),
    ("digita Anna Verdi nel campo destinatario", [W("Anna Verdi", "destinatario")]),
    ("inserisci la mia email nella casella email", [W("la mia email", "email", mio="email")]),
    ("scrivi Luca nel campo nome e Rossi nel campo cognome", [W("Luca", "nome"), W("Rossi", "cognome")]),
    ("scrivi Anna nel campo nome e Torino nel campo città", [W("Anna", "nome"), W("Torino", "citta")]),
    ("compila il modulo con nome Luca, cognome Rossi ed email luca chiocciola example punto com e poi clicca su Invia",
     [W("Luca", "nome"), W("Rossi", "cognome"), W("luca@example.com", "email"), C("Invia")]),
    # ---- tasti
    ("premi invio", [RET]), ("dai invio", [RET]), ("premi esc", [T("esc")]), ("premi tab", [T("tab")]),
    ("freccia giù tre volte", [T("down", 3)]), ("premi la freccia su due volte", [T("up", 2)]),
    ("comando c", [T("cmd+c")]), ("cmd più v", [T("cmd+v")]), ("premi cmd z", [T("cmd+z")]), ("seleziona tutto", [T("cmd+a")]),
    ("premi shift tab", [T("shift+tab")]), ("premi cmd invio", [T("cmd+return")]), ("premi maiusc più freccia destra", [T("shift+right")]),
    ("premi cancella tre volte", [T("delete", 3)]), ("salva", [T("cmd+s")]), ("nuova scheda", [T("cmd+t")]), ("chiudi la scheda", [T("cmd+w")]),
    ("chiudi la finestra", [T("cmd+w")]), ("ricarica la pagina", [T("cmd+r")]), ("vai a capo", [{"f": "capo"}]), ("cancella l'ultima parola", [{"f": "togli", "x": "alt+delete", "n": 1}]),
    ("annulla l'ultima cosa", [T("cmd+z")]), ("schermo intero", [T("ctrl+cmd+f")]), ("apri Spotlight", [T("cmd+space")]),
    # ---- scorrere
    ("scorri giù", [{"f": "scorri", "x": "giu", "n": 7}]), ("scorri su", [{"f": "scorri", "x": "su", "n": 7}]),
    ("vai in fondo alla pagina", [{"f": "scorri", "x": "fondo", "n": 1}]), ("torna all'inizio", [{"f": "scorri", "x": "cima", "n": 1}]),
    ("scorri ancora un po'", [{"f": "scorri", "x": "giu", "n": 3}]), ("scorri a destra", [{"f": "scorri", "x": "destra", "n": 7}]),
    # ---- sequenze
    ("apri Note e scrivi comprare il latte", [A("Note"), W("comprare il latte")]),
    ("apri Note, scrivi lista della spesa, vai a capo e scrivi latte", [A("Note"), W("lista della spesa"), {"f": "capo"}, W("latte")]),
    ("apri Safari, cerca i voli per Roma e clicca sul primo risultato", [{"f": "web", "e": "google", "x": "i voli per Roma", "a": "Safari"}, C("primo risultato", o=1)]),
    ("apri Safari e poi Spotify", [A("Safari"), A("Spotify")]),
    ("apri Spotify e premi play", [A("Spotify"), {"f": "fai", "t": "MUSICA", "a": "play"}]),
    ("clicca sul campo di ricerca, scrivi gatti e premi invio", [C("@cerca", k="campo"), W("gatti"), RET]),
    ("seleziona tutto, copialo, apri Note e incollalo", [T("cmd+a"), T("cmd+c"), A("Note"), T("cmd+v")]),
    ("apri Word, scrivi Lista della spesa: pane, latte e uova, poi salva", [A("Word"), W("Lista della spesa: pane, latte e uova"), T("cmd+s")]),
    ("clicca su Salva, poi chiudi la finestra", [C("Salva"), T("cmd+w")]),
    ("scrivi ciao a Sara, poi premi invio e chiudi la finestra", [W("ciao a Sara"), RET, T("cmd+w")]),
    ("apri Note e scrivi ciao, come va, e poi premi invio", [A("Note"), W("ciao, come va"), RET]),
    ("apri Word, scrivi Ciao, e poi premi invio due volte", [A("Word"), W("Ciao"), T("return", 2)]),
    ("apri Calendar e crea un evento domani alle 15, poi salvalo", [A("Calendar"), {"f": "?", "x": "crea un evento domani alle 15"}, T("cmd+s")]),
    ("aspetta, indietro", [{"f": "aspetta", "n": 2}, {"f": "voce", "x": "indietro"}]),
    ("indietro", [{"f": "voce", "x": "indietro"}]),
]
EN = [
    ("click on Save", [C("Save")]), ("click the Cancel button", [C("Cancel", k="pulsante")]), ("press Sign in with Google", [C("Sign in with Google")]),
    ("double click on Untitled document", [C("Untitled document", n=2)]), ("right click on the desktop", [C("desktop", b="destro")]),
    ("click on the search field", [C("@cerca", k="campo")]), ("click the Reply All button", [C("Reply All", k="pulsante")]),
    ("press the Download link", [C("Download", k="link")]), ("double-click the Finder icon in the Dock", [C("Finder", d="dock", k="icona", n=2)]),
    ("open the Settings tab", [C("Settings", k="scheda")]), ("click on the first result", [C("first result", o=1)]),
    ("click the second OK button", [C("second OK", k="pulsante", o=1)]), ("click number twenty three", [C("#23")]), ("click number seven", [C("#7")]),
    ("click the Accept terms checkbox", [C("Accept terms", k="casella")]), ("click Add to cart", [C("Add to cart")]),
    ("type pizza in the search bar", [W("pizza", "@cerca")]), ("in the name field type Mario Rossi", [W("Mario Rossi", "name")]),
    ("type 1500 in the amount field", [W("1500", "amount")]), ("in the subject box write Monday meeting", [W("Monday meeting", "subject")]),
    ("type luca at example dot com in the email field", [W("luca@example.com", "email")]),
    ("type pasta, bread and wine in the notes field", [W("pasta, bread and wine", "notes")]),
    ("type see you at eight thirty and press enter", [W("see you at eight thirty"), RET]),
    ("type Luca in the name field and Rossi in the last name field", [W("Luca", "name"), W("Rossi", "last name")]),
    ("fill in the form with name Luca, last name Rossi and email luca at example dot com and then click Send",
     [W("Luca", "name"), W("Rossi", "last name"), W("luca@example.com", "email"), C("Send")]),
    ("press enter", [RET]), ("hit return", [RET]), ("press escape", [T("esc")]), ("press the down arrow three times", [T("down", 3)]),
    ("command c", [T("cmd+c")]), ("cmd plus v", [T("cmd+v")]), ("select all", [T("cmd+a")]), ("close the window", [T("cmd+w")]), ("reload the page", [T("cmd+r")]),
    ("scroll down", [{"f": "scorri", "x": "giu", "n": 7}]), ("scroll up", [{"f": "scorri", "x": "su", "n": 7}]),
    ("go to the bottom of the page", [{"f": "scorri", "x": "fondo", "n": 1}]), ("page down", [T("pagedown")]),
    ("open Notes and type buy milk", [A("Notes"), W("buy milk")]),
    ("click the search field, type cats and press enter", [C("@cerca", k="campo"), W("cats"), RET]),
    ("open Spotify and press play", [A("Spotify"), {"f": "fai", "t": "MUSICA", "a": "play"}]),
    ("click Save, then close the window", [C("Save"), T("cmd+w")]),
    ("open Word, type shopping list: bread, milk, and eggs, then save", [A("Word"), W("shopping list: bread, milk, and eggs"), T("cmd+s")]),
    ("open Chrome and search for restaurants in Rome, then click the second one", [{"f": "web", "e": "google", "x": "restaurants in Rome", "a": "Chrome"}, C("second one", o=1)]),
    ("now press enter", [RET]), ("wait, go back", [{"f": "aspetta", "n": 2}, {"f": "voce", "x": "indietro"}]),
]
NO_IT = [
    'come si scrive acqua?',
    'chi ha scritto i Promessi Sposi',
    'ho premuto il tasto sbagliato',
    'non cliccare niente',
    'la pressione sale quando premi troppo',
    'scrivi una poesia sul mare',
    'scrivimi la ricetta degli gnocchi in un file',
    'scrivi a Luca che arrivo tardi',
    'scrivi una mail a Marco',
    'scrivi un promemoria',
    'cerca un ristorante a Roma',
    'apri Safari',
    'apri la finestra che fa caldo',
    'metti un timer di dieci minuti',
    'vai a capo a fine riga si dice così?',
    'premi Nobel 2024',
    'il tasto del pianoforte',
    'seleziona un film per stasera',
    'torna indietro nel tempo',
    'copia da me',
    'che ore sono?',
    'qual è la capitale della Francia?',
    'mi spieghi come funziona un motore elettrico?',
    'quanto fa 15 per 12?',
    'ti ricordi cosa ti ho chiesto ieri?',
    'il clic del mouse si è rotto, perché?',
    'non premere quel pulsante, è pericoloso',
    'ho scritto un libro per bambini',
    'scrivi un tema sulla Rivoluzione francese',
    'raccontami una barzelletta',
    'come si fa la carbonara?',
    'il tasto Invio sulla tastiera è rotto da mesi, cosa faccio?',
    'sei più veloce di ieri',
    'che tempo fa domani a Torino?',
    'Napoli ha vinto ieri sera?',
    'apri la porta, per favore',
    'mi fa male la testa da stamattina',
    'chiudi gli occhi e conta fino a dieci',
    'ho chiuso la finestra prima di uscire, sono sicuro?',
    'il mouse non funziona bene, come lo pulisco?',
    'come si chiama il Dock di Mac in inglese?',
    'cosa significa cliccare su un link?',
    'perché il tasto Shift si chiama così?',
    "spiegami cos'è il copia incolla",
    'quante lettere ha la parola scrivania?',
    'traduci in inglese: buongiorno a tutti',
    'come si dice ci vediamo in inglese?',
    'ieri ho fatto il doppio turno al lavoro',
    'la schiena mi fa male a stare seduto',
    'ho ricevuto una mail strana da una banca, cosa faccio?',
    'scorrere la vita è una metafora bella',
    'il doppio clic si fa con due dita sul trackpad?',
    'ti è piaciuto il film di ieri?',
    'sto cercando lavoro come grafico',
    'il mio gatto si chiama Pallina',
    'cosa vuol dire tasto destro in senso figurato?',
    'la partita inizia alle nove, giusto?',
    'dimmi una frase in francese',
    'stai scrivendo un romanzo?',
    'ti ricordi il titolo di quel film sul mare?',
    'facciamo due chiacchiere',
    'come funziona il salvataggio automatico di Word?',
    "l'ultimo aggiornamento di Mac è stato lento",
    "che differenza c'è tra apri e scarica?",
    'il mio nome è Anna, piacere',
    'pensi che domani piova?',
    'non voglio scrivere niente oggi',
    'quanti tasti ha un pianoforte?',
    'sei un buon assistente?',
    'ieri ho cliccato su un annuncio strano sul telefono',
    'chi è il presidente della Repubblica?',
    'è più facile usare Excel o Numbers?',
    "vorrei ascoltare un po' di musica classica, non so quale",
    'la scrivania è in disordine, aiutami a pensare',
    'hai mangiato qualcosa oggi?',
    'come si cancella un account Instagram in generale?',
    'ti sei ricordato di comprare il pane?',
    'lo sai che il Dock di Mac è in basso?',
    'sono stanco, domani devo svegliarmi presto',
    'il tasto Esc serve per uscire dai giochi, giusto?',
    'cosa cucino per cena con le uova?',
    'il comando cmd-c copia, vero?',
    'spiegami la differenza tra salvare e salvare con nome',
    'quante schede si possono aprire in Chrome?',
    'buongiorno, come stai oggi?',
    'ho una lista di film da vedere, aiutami',
    "mi consigli un libro per l'estate?",
    'scrivi una lettera di scuse per Anna',
    'quanti anni ha il mio Mac?',
    'che bella giornata oggi',
]
NO_EN = [
    'how do you spell water?',
    'who wrote Pride and Prejudice?',
    'I pressed the wrong key',
    "don't click anything",
    'blood pressure goes up when you push too hard',
    'write me a poem about the sea',
    'write me a recipe for gnocchi in a file',
    'write an email to Marco',
    'write a reminder for tomorrow',
    'search for a restaurant in Rome',
    "open the window, it's hot in here",
    'set a ten minute timer',
    'is it correct to say go to the end of the line?',
    'Nobel prize 2024 winners',
    'the piano key is stuck',
    'pick a movie for tonight',
    'go back in time, what would you change?',
    'copy from me',
    'what time is it?',
    'what is the capital of France?',
    'can you explain how an electric motor works?',
    'what is 15 times 12?',
    'do you remember what I asked yesterday?',
    'the mouse click sound is annoying, why?',
    "don't press that button, it's dangerous",
    "I wrote a children's book",
    'tell me a joke',
    'how do I make carbonara?',
    'the Enter key on my keyboard has been broken for months, what do I do?',
    "you're faster than yesterday",
    "what's the weather tomorrow in Turin?",
    'did Napoli win last night?',
    'I have a headache since this morning',
    'close your eyes and count to ten',
    'I closed the window before leaving, am I sure?',
    "the mouse isn't working well, how do I clean it?",
    'what does clicking a link mean?',
    'why is it called the Shift key?',
    'explain what copy and paste is',
    'how many letters does the word scrivania have?',
    'translate into English: good morning everyone',
    'how do you say see you soon in English?',
    'I did a double shift at work yesterday',
    'my back hurts when I sit all day',
    'I got a weird email from a bank, what do I do?',
    'is scrolling through life a nice metaphor?',
    'do you like that film from yesterday?',
    "I'm looking for a job as a graphic designer",
    'my cat is called Pallina',
    'what does right click mean in a figurative sense?',
]


@pytest.mark.parametrize("text,expected", IT, ids=[t for t, _ in IT])
def test_italian_sentence_becomes_the_right_moves(text, expected):
    assert moves(text) == expected


@pytest.mark.parametrize("text,expected", EN, ids=[t for t, _ in EN])
def test_english_sentence_becomes_the_right_moves(english, text, expected):
    assert moves(text) == expected


@pytest.mark.parametrize("text", NO_IT)
def test_italian_chat_and_old_commands_never_become_hands_commands(text):
    c = call_of(text)
    assert c is None or c.name != "MANI", (text, c)


@pytest.mark.parametrize("text", NO_EN)
def test_english_chat_and_old_commands_never_become_hands_commands(english, text):
    c = call_of(text)
    assert c is None or c.name != "MANI", (text, c)


@pytest.mark.parametrize("text,name", [("apri Safari", "APRI_APP"), ("scrivi una poesia sul mare", "SCRIVI"), ("metti un timer di dieci minuti", "TIMER"), ("cerca i migliori ristoranti di Roma", "CERCA"),
                                       ("manda un messaggio a Luca che arrivo tardi", "MESSAGGIO")])
def test_old_commands_stay_with_the_old_tools(text, name):
    c = call_of(text)
    assert c is not None and c.name == name


def test_write_to_a_person_is_not_a_hands_command():
    c = call_of("scrivi a Luca che arrivo tardi")
    assert c is None or c.name != "MANI"


def test_a_dictated_word_for_punctuation_becomes_the_sign_not_the_words_around_it():
    assert moves("scrivi ciao punto") == [W("ciao.")]
    assert moves("scrivi ciao virgola come stai") == [W("ciao, come stai")]


def test_a_dictated_dot_before_the_at_sign_becomes_a_dot():
    assert moves("scrivi mario punto rossi chiocciola example punto com nel campo email") == [W("mario.rossi@example.com", "email")]


def test_and_then_period_after_a_text_writes_only_the_sign():
    assert "e poi" not in moves('scrivi "buongiorno a tutti" e poi punto')[0]["x"]


def test_then_comma_after_a_text_writes_only_the_sign():
    assert "poi" not in moves("scrivi 12 e 30, poi virgola")[0]["x"]


def test_english_and_then_a_period_writes_only_the_sign(english):
    assert "and then" not in moves('type "good morning everyone" and then a period')[0]["x"]


def test_search_then_enter_does_not_put_the_enter_into_the_query():
    c = call_of("vai su YouTube e cerca musica rilassante, poi premi invio")
    assert c is not None and "premi invio" not in c.arg


def test_weak_sentences_may_also_be_chat_and_strong_ones_may_not():
    for t in ("indietro", "scrivi ciao", "copia", "cancella tutto", "scegli Stampa"):
        assert IM.debole(call_of(t).arg), t
        assert intent.sure(t) is None, t
    for t in ("clicca su Salva", "premi invio", "scrivi nel campo nome Luca"):
        assert not IM.debole(call_of(t).arg), t
        assert intent.sure(t) is not None, t


def test_an_unknown_piece_in_the_middle_becomes_an_unknown_move_so_nothing_is_started():
    m = IM.mosse_di(call_of("apri Calendar e crea un evento domani alle 15, poi salvalo").arg)
    assert [x["f"] for x in m] == ["apri", "?", "tasti"]
    assert m[1]["x"] == "crea un evento domani alle 15"


def test_followups_right_after_a_hands_turn():
    ult = [C("Salva")]
    assert IM.followup("ancora", ult).arg == IM.call(ult).arg
    assert IM.followup("fallo ancora", [{"f": "scorri", "x": "giu", "n": 7}]).arg == IM.call([{"f": "scorri", "x": "giu", "n": 7}]).arg
    assert IM.mosse_di(IM.followup("più giù", ult).arg) == [{"f": "scorri", "x": "giu", "n": 7}]
    assert IM.mosse_di(IM.followup("annulla", ult).arg) == [T("cmd+z")]
    assert IM.mosse_di(IM.followup("invio", ult).arg) == [RET]
    assert IM.followup("ancora", [{"f": "apri", "x": "Note"}]) is None                     # aprire un'app non si ripete
    assert IM.followup("che ore sono", ult, lambda s: intent.detect_base(s, [], False)) is None


def test_followups_in_english(english):
    assert IM.mosse_di(IM.followup("a bit lower", [C("Save")]).arg) == [{"f": "scorri", "x": "giu", "n": 7}]
    assert IM.mosse_di(IM.followup("undo", [C("Save")]).arg) == [T("cmd+z")]
    assert IM.followup("again", [C("Save")]).arg == IM.call([C("Save")]).arg


def test_the_bare_followup_words_are_not_commands_on_their_own():
    for t in ("ancora", "più giù", "annulla", "cancella", "il secondo", "fallo ancora"):
        assert call_of(t) is None or call_of(t).name != "MANI", t


def test_anon_never_contains_the_dictated_words():
    c = call_of("scrivi Mario Rossi nel campo nome e premi invio")
    a = IM.anon(c.arg)
    assert "Mario" not in a and "Rossi" not in a and a.startswith("scrivi(…11)") and "return" in a
    c = call_of("scrivi luca chiocciola example punto com nel campo email")
    assert "luca" not in IM.anon(c.arg) and "example" not in IM.anon(c.arg)
    assert IM.anon("non e' json") == "-" and IM.anon(json.dumps({"m": []})) == "-"


def test_mosse_di_ignores_garbage():
    assert IM.mosse_di("") == [] and IM.mosse_di("{") == [] and IM.mosse_di('{"m":[1,{"x":2},{"f":"clicca","x":"A"}]}') == [{"f": "clicca", "x": "A"}]


def test_the_words_said_aloud_for_a_move_use_only_the_users_words():
    assert IM.dillo(C("Salva")) == "Clicco «Salva»" and IM.dillo(C("#3")) == "Clicco" and IM.dillo(W("segreto")) == "Scrivo"


def test_too_many_moves_and_too_long_texts_are_not_hands_commands():
    assert IM.parse("clicca su Salva " * 200) is None


# ---------------------------------------------------------------- le pause: dove chi parla si ferma, il riconoscimento mette una virgola o un punto (e la maiuscola dopo)
LUNGO = "ciao sono Francesco, mi piace molto Aria e controllerà il pc per qualche giorno"
PAUSE = [
    ("scrivi nel campo di testo " + LUNGO, [W(LUNGO)]),
    ("scrivi nel campo di testo, " + LUNGO, [W(LUNGO)]),
    ("scrivi nel campo di testo. Ciao sono Francesco, mi piace molto Aria e controllerà il pc per qualche giorno.", [W("Ciao sono Francesco, mi piace molto Aria e controllerà il pc per qualche giorno.")]),
    ("scrivi, nel campo di testo, " + LUNGO, [W(LUNGO)]),
    ("scrivi nel campo, di testo, " + LUNGO, [W(LUNGO)]),
    ("mi scrivi nel campo di testo: " + LUNGO, [W(LUNGO)]),
    ("scrivi qui, " + LUNGO, [W(LUNGO)]),
    ("scrivi qui. " + LUNGO, [W(LUNGO)]),
    ("scrivi in questo campo " + LUNGO, [W(LUNGO)]),
    ("scrivi " + LUNGO + " nel campo di testo", [W(LUNGO)]),
    ("scrivi " + LUNGO + ", nel campo di testo.", [W(LUNGO)]),
    ("scrivi sullo schermo " + LUNGO, [W(LUNGO)]),
    ("scrivi sul mio schermo, " + LUNGO, [W(LUNGO)]),
    ("scrivi nella chat, ciao come stai", [W("ciao come stai")]),
    ("scrivi questa frase: " + LUNGO, [W(LUNGO)]),
    ("scrivi questa frase nel campo di testo, " + LUNGO, [W(LUNGO)]),
    ("scrivi questa frase nel campo di testo: " + LUNGO, [W(LUNGO)]),
    ("scrivi nel campo di testo questa frase, " + LUNGO, [W(LUNGO)]),
    ("scrivi nel campo di testo che arrivo tardi", [W("arrivo tardi")]),
    ("scrivi nel campo di testo che bella giornata", [W("che bella giornata")]),
    ("scrivi ciao, nel campo nome", [W("ciao", "nome")]),
    ("scrivi nel campo, nome, Luca", [W("Luca", "nome")]),
    ("scrivi nel campo nome, Luca. E nel campo cognome, Rossi.", [W("Luca", "nome"), W("Rossi", "cognome")]),
    ("apri Note. Scrivi comprare il latte. Premi invio.", [{"f": "apri", "x": "Note"}, W("comprare il latte"), RET]),
    ("apri Note, scrivi, comprare il latte, e premi, invio", [{"f": "apri", "x": "Note"}, W("comprare il latte"), RET]),
    ("clicca, su Salva", [C("Salva")]),
    ("clicca su, Salva.", [C("Salva")]),
    ("clicca su Salva. E poi. Su Annulla", [C("Salva"), C("Annulla")]),
    ("vai, clicca su Salva", [C("Salva")]),
    ("scrivi nel campo email, luca chiocciola, example punto com", [W("luca@example.com", "email")]),
]


@pytest.mark.parametrize("text,expected", PAUSE, ids=[t[:60] for t, _ in PAUSE])
def test_a_pause_in_the_middle_changes_nothing(text, expected):
    assert moves(text) == expected


@pytest.mark.parametrize("text,campo", [("scrivi nel campo di testo", ""), ("scrivi nel campo di testo.", ""), ("scrivi qui.", ""), ("scrivi qui", ""), ("scrivi nel campo nome.", "nome"), ("scrivi questa frase.", ""), ("scrivi questa frase nel campo di testo", ""), ("scrivi sullo schermo", "")])
def test_a_place_without_the_words_asks_what_to_write(text, campo):
    assert moves(text) == [W("", campo)]


@pytest.mark.parametrize("text", ["mi iscrivi nel campo di testo ciao come va", "m'iscrivi nel campo di testo, ciao come va", "mi scriveresti nel campo di testo ciao come va", "riscrivi nel campo di testo ciao come va", "aggiungi nel campo di testo ciao come va",
                                  "metti nel campo di testo, ciao come va", "mi aggiungi ciao come va nel campo di testo", "potresti scrivermi nel campo di testo ciao come va", "scrivici dentro ciao come va", "puoi scrivere ciao come va nel campo di testo?"])
def test_other_ways_to_say_write_and_what_the_recogniser_hears(text):
    assert moves(text) == [W("ciao come va")]


@pytest.mark.parametrize("text", ["iscrivimi al corso", "aggiungi Luca alla chat", "riscrivi questo testo meglio", "trascrivi il video", "mi scrive sempre nella chat", "componi il numero di Luca", "metti sullo schermo il timer", "batti le mani", "mi scriveresti tutta la ricetta all'interno di un file?", "potresti scrivermi una ricetta facile"])
def test_similar_verbs_without_a_text_field_stay_what_they_were(text):
    c = call_of(text)
    assert c is None or c.name != "MANI", (text, c)


def _con_pausa(frase):
    for m in re.finditer(r"(?<=[^\s,.;:!?])\s+", frase):
        a, b = frase[:m.start()], frase[m.end():]
        if a.count('"') % 2 == 0 and a.count("«") <= a.count("»"):
            yield f"{a}, {b}"
            yield f"{a}. {b[:1].upper()}{b[1:]}"


def _liscio(text):
    c = call_of(text)
    if c is None or c.name != "MANI":
        return c.name if c else None
    return [{k: (re.sub(r"[\s.,;:!?]+", " ", v).strip().lower() if isinstance(v, str) and m["f"] != "tasti" else v) for k, v in m.items() if k not in IGNORA | {"tt"}} for m in IM.mosse_di(c.arg)]


def _rotte(frasi):
    return [v for t, _ in frasi for v in _con_pausa(t) if _liscio(v) != _liscio(t)], sum(len(list(_con_pausa(t))) for t, _ in frasi)


def test_a_pause_anywhere_in_any_known_sentence_gives_the_same_moves():
    """Prima della correzione ne cambiavano 628 su 858 (per questo una frase lunga con una pausa non veniva scritta). Le poche rimaste sono pause a meta' di una parola composta («a, capo»)."""
    rotte, tutte = _rotte(IT)
    assert tutte > 800 and len(rotte) <= 14, rotte


def test_a_pause_anywhere_in_any_known_english_sentence_gives_the_same_moves(english):
    rotte, tutte = _rotte(EN)
    assert tutte > 350 and len(rotte) <= 8, rotte


def test_chat_with_a_pause_anywhere_never_becomes_a_hands_command():
    male = [v for t in NO_IT for v in _con_pausa(t) if (c := call_of(v)) is not None and c.name == "MANI" and "cmd-c" not in v]
    assert male == []


def test_english_chat_with_a_pause_anywhere_never_becomes_a_hands_command(english):
    assert [v for t in NO_EN for v in _con_pausa(t) if (c := call_of(v)) is not None and c.name == "MANI"] == []


def test_a_half_click_never_clicks_where_the_mouse_is_before_the_name_comes():
    """«clicca, su Salva» cliccava dove stava il mouse e POI su Salva; «cliccami, Annulla» annullava con cmd+Z."""
    for t in ("clicca, su Salva", "clicca. Su Salva", "cliccami, Salva", "clicca su, Salva", "fai clic, su Salva"):
        assert moves(t) == [C("Salva")], t
    assert moves("clicca su. Annulla") == [C("Annulla")]


def test_words_to_copy_are_marked_and_things_to_make_up_are_not():
    """Senza un campo attivo: «scrivi ciao sono Luca» va detto che non si puo', «scrivi barzellette» e' una richiesta al chatbot."""
    for t in ("scrivi ciao", "scrivi ciao sono Luca, come stai", "mi scrivi ci vediamo domani"):
        assert IM.mosse_di(call_of(t).arg)[0].get("l") == 1, t
    for t in ("scrivi barzellette", "scrivi poesie", "scrivi codice python per ordinare una lista"):
        c = call_of(t)
        assert c is None or c.name != "MANI" or not IM.mosse_di(c.arg)[0].get("l"), t


def test_the_screen_keeps_its_questions_and_typing_on_the_screen_is_typing():
    for t in ("cosa c'è scritto sullo schermo?", "scrivi quello che vedi sullo schermo", "scrivi il testo che c'è sullo schermo in un file"):
        c = intent.detect(t, [], screen_on=True)
        assert c is None or c.name != "MANI", (t, c)
    for t in ("scrivi sullo schermo ciao come va", "scrivi ciao come va sullo schermo", "scrivi nel campo di testo questa frase: ciao come va"):
        c = intent.detect(t, [], screen_on=True)
        assert c.name == "MANI" and IM.mosse_di(c.arg)[0]["x"] == "ciao come va", (t, c)


def test_a_field_name_without_a_pause_keeps_the_raw_words_for_later():
    m = IM.mosse_di(call_of("scrivi nel campo targa AB123CD").arg)
    assert m[0]["cx"] == "targa AB123CD" and m[0]["x"] == ""
    assert moves("scrivi nel campo targa, AB123CD") == [W("AB123CD", "targa")]


def test_a_hands_command_it_cannot_read_is_admitted_not_left_to_the_chatbot():
    for t, q in (("clicca quella cosa là, hai presente, dai", None), ("scrivi nel campo un po' come ti pare tu su quel foglio a Luca", None)):
        c = call_of(t)
        assert c is None or c.name in ("MANI", "SCHERMO", "SCRIVI"), (t, c, q)
    assert IM.mosse_di(IM.quasi("clicca boh").arg) == [{"f": "?", "x": "", "q": "clicca"}]
    assert IM.mosse_di(IM.quasi("scrivi boh nel campo").arg) == [{"f": "?", "x": "", "q": "scrivi"}]
    assert IM.quasi("scrivi una poesia") is None and IM.quasi("ciao come stai") is None and IM.quasi("perché non hai scritto nel campo?") is None


@pytest.mark.parametrize("text", ["clicca su", "clicca sul", "clicca su.", "fai clic su", "clicca sul pulsante", "clicca sul pulsante con scritto", "cliccami su"])
def test_an_unfinished_click_has_no_name_and_never_looks_for_the_word_su(text):
    assert moves(text) == [C("")]


@pytest.mark.parametrize("text,expected", [
    ("Scrivi nel campo di tetto, ci vediamo domani e poi premi il via.", [W("ci vediamo domani"), RET]),
    ("Scrivi buongiorno a tutti nel campo di testo e premi in giro.", [W("buongiorno a tutti"), RET]),
    ("Apri Note, scrivi comprare il latte e premi il mio.", [{"f": "apri", "x": "Note"}, W("comprare il latte"), RET]),
    ("clicca su Via", [C("Via")]),
    ("scrivi mi prendi in giro", [W("mi prendi in giro")]),
])
def test_words_the_recogniser_often_mishears_are_put_right_only_where_they_cannot_mean_anything_else(text, expected):
    assert moves(text) == expected


def test_only_a_command_without_its_words_is_half_said():
    for t in ("scrivi nel campo di testo", "scrivi qui", "scrivi questa frase", "scrivi", "clicca su", "clicca sul pulsante", "apri Note e scrivi", "Scrivi nel campo nome."):
        assert IM.a_meta(t), t
    for t in ("scrivi ciao", "clicca su Salva", "clicca", "scrivi la mia email nel campo email", "che ore sono", "", "cosa scrivo?", "scrivi nel campo targa AB123CD", "clicca sul secondo"):
        assert not IM.a_meta(t), t


@pytest.mark.parametrize("text,expected", [
    ("vai sul campo di ricerca", [C("@cerca", k="campo")]), ("vai alla barra di ricerca, scrivi scarpe rosse e premi invio", [C("@cerca", k="campo"), W("scarpe rosse"), RET]), ("spostati nel campo nome", [C("nome", k="campo")]),
    ("vai al campo successivo", [T("tab")]), ("passa alla casella precedente", [T("shift+tab")]), ("vai nel campo targa e scrivi AB123CD", [C("targa", k="campo"), W("AB123CD")]),
])
def test_going_to_a_field_is_a_click_in_it(text, expected):
    assert moves(text) == expected


@pytest.mark.parametrize("text", ["vai al campo da calcio", "vai nel campo di grano", "vai a casa"])
def test_other_fields_are_not_text_fields(text):
    c = call_of(text)
    assert c is None or c.name != "MANI", (text, c)
