"""Le mani: quale elemento dell'app ha nominato l'utente (bersagli.py). Solo elenchi inventati di elementi, niente Mac."""
import pytest

from aria import bersagli as B


def el(i, r, nome, x=100, y=100, w=80, h=24, **k):
    return {"i": i, "r": r, "t": [nome] if isinstance(nome, str) else list(nome), "f": [x, y, w, h], **k}


def btn(i, nome, **k):
    return el(i, "AXButton", nome, **k)


def pick(elementi, x, **m):
    c, spento = B.trova(elementi, {"x": x, **m}, [0, 0, 800, 600])
    return [e["i"] for e in c], spento


def test_the_exact_name_wins_over_a_partial_one():
    e = [btn(1, "Salva con nome", y=50), btn(2, "Salva", y=100), btn(3, "Salva tutto", y=150)]
    assert pick(e, "Salva") == ([2], False)
    assert pick(e, "Salva con nome") == ([1], False)


def test_an_italian_name_finds_the_english_label_and_back():
    assert pick([btn(1, "Save As…"), btn(2, "Cancel", y=200)], "salva con nome") == ([1], False)
    assert pick([btn(1, "Annulla"), btn(2, "Salva", y=200)], "cancel") == ([1], False)


def test_a_plural_or_one_wrong_letter_still_finds_it():
    assert pick([btn(1, "Impostazioni"), btn(2, "Altro", y=200)], "impostazione") == ([1], False)
    assert pick([btn(1, "Condividi"), btn(2, "Altro", y=200)], "condivide") == ([1], False)
    assert pick([btn(1, "Preferenze")], "prefernze") == ([1], False)


def test_something_that_is_not_there_gives_nothing():
    assert pick([btn(1, "Salva"), btn(2, "Annulla", y=200)], "Pippo") == ([], False)


@pytest.mark.parametrize("detto,nome", [("la stellina", "Aggiungi ai preferiti"), ("stellina", "Favorite"), ("la lente", "Cerca"), ("l'ingranaggio", "Impostazioni"), ("il cestino", "Elimina"),
                                        ("la graffetta", "Allega file"), ("tre puntini", "Altre azioni")])
def test_icons_are_found_by_their_shape(detto, nome):
    e = [btn(1, nome), btn(2, "Chiudi", y=300), btn(3, "Indietro", y=400)]
    assert pick(e, detto.replace("la ", "", 1).replace("l'", "", 1).replace("il ", "", 1)) == ([1], False)


def test_two_equal_names_give_two_candidates_in_reading_order():
    e = [btn(1, "OK", x=300, y=300), btn(2, "OK", x=100, y=100), btn(3, "Annulla", y=500)]
    assert pick(e, "OK") == ([2, 1], False)


def test_a_disabled_one_is_reported_not_pressed():
    assert pick([btn(1, "Stampa", off=True), btn(2, "Salva", y=200)], "Stampa") == ([], True)
    assert pick([btn(1, "Stampa", off=True), btn(2, "Stampa", y=300)], "Stampa") == ([2], False)


def test_a_button_is_preferred_over_a_text_and_over_a_closed_menu_item():
    e = [el(1, "AXStaticText", "Esporta", y=50), btn(2, "Esporta", y=100), el(3, "AXMenuItem", "Esporta", y=150, m=["File"])]
    assert pick(e, "Esporta") == ([2], False)
    assert pick(e, "Esporta", k="pulsante") == ([2], False)
    assert pick([el(1, "AXMenuItem", "Esporta", m=["File"])], "Esporta") == ([1], False)                    # se c'e' solo la voce del menu, e' quella


def test_a_search_button_comes_before_the_search_field_with_the_same_name():
    e = [el(1, "AXTextField", "Cerca", y=50), btn(2, "Cerca", y=100)]
    assert pick(e, "Cerca") == ([2], False)


def test_a_position_picks_among_equal_names():
    e = [btn(1, "Chiudi", x=50, y=500), btn(2, "Chiudi", x=700, y=20), btn(3, "Chiudi", x=50, y=20)]
    assert pick(e, "Chiudi", p="in alto a destra") == ([2], False)
    assert pick(e, "Chiudi", p="in basso") == ([1], False)
    assert pick(e, "Chiudi", p="a sinistra in alto") == ([3], False)


def test_password_fields_are_never_found():
    e = [el(1, "AXTextField", "Password", pw=True), el(2, "AXTextField", "Nome", y=200)]
    assert pick(e, "Password") == ([], False)
    assert pick(e, "Password", k="campo") == ([], False)
    assert [x["i"] for x in B.campi(e, "password")] == []
    assert [x["i"] for x in B.campi(e, "")] == [2] or B.campi(e, "") == []          # il campo senza nome: solo se uno e uno solo, e mai la password


def test_ordinals_without_a_name():
    assert B.ordinale("primo risultato") == (1, "", "") and B.ordinale("ultimo file") == (-1, "riga", "")
    assert B.ordinale("terzo pulsante") == (3, "pulsante", "") and B.ordinale("secondo OK") == (2, "", "ok")
    assert B.ordinale("primo messaggio di Sara") == (1, "riga", "sara") and B.ordinale("Salva") == (0, "", "")
    assert B.ordinale("first search result") == (1, "", "") and B.ordinale("the second OK button")[0] == 2


def _risultati():
    return [el(i, "AXLink", f"Titolo numero {i} della pagina", x=40, y=60 + 90 * i, w=500, h=30, web=True, h_=1, u=i) | {"h": 1} for i in range(1, 6)]


def test_first_second_and_last_result_of_a_page():
    e = _risultati()
    assert pick(e, "primo risultato", o=1) == ([1], False)
    assert pick(e, "terzo risultato", o=1) == ([3], False)
    assert pick(e, "ultimo risultato", o=1) == ([5], False)
    assert pick(e, "decimo risultato", o=1) == ([], False)


def test_the_second_ok_among_the_ones_called_ok():
    e = [btn(1, "OK", x=100, y=100), btn(2, "OK", x=100, y=300), btn(3, "Annulla", y=500)]
    assert pick(e, "secondo OK", o=1) == ([2], False)
    assert pick(e, "primo OK", o=1) == ([1], False)
    assert pick(e, "terzo pulsante", o=1, k="pulsante")[0] == [3]


def test_the_nth_button_counts_only_buttons():
    e = [el(1, "AXStaticText", "Titolo", y=10), btn(2, "Uno", y=100), btn(3, "Due", y=200), el(4, "AXTextField", "Nome", y=250), btn(5, "Tre", y=300)]
    assert pick(e, "terzo pulsante", o=1) == ([5], False)


def test_a_button_called_first_page_wins_over_the_ordinal():
    e = [btn(1, "Prima pagina", x=10), btn(2, "Pagina 2", x=100), btn(3, "Pagina 3", x=200)]
    assert pick(e, "Prima pagina", o=1) == ([1], False)


def test_fields_by_name_and_by_synonym():
    e = [el(1, "AXTextField", "Nome", y=50), el(2, "AXTextField", "Last name", y=100), el(3, "AXTextField", "E-mail", y=150), el(4, "AXTextField", "Subject", y=200), el(5, "AXSearchField", "", y=250)]
    for detto, i in (("nome", 1), ("name", 1), ("cognome", 2), ("email", 3), ("e-mail", 3), ("oggetto", 4)):
        assert [x["i"] for x in B.campi(e, detto)] == [i], detto
    assert [x["i"] for x in B.campi(e, "@cerca")] == [5]
    assert B.campi(e, "telefono") == []


def test_the_search_field_by_name_and_inside_a_web_page_first():
    e = [el(1, "AXTextField", "Cerca nel sito", y=50), el(2, "AXTextField", "Search", y=100, web=True), el(3, "AXTextField", "Altro", y=150)]
    assert [x["i"] for x in B.campi(e, "@cerca")] == [2, 1]


def test_the_empty_name_is_the_one_big_text_and_never_ambiguous():
    e = [el(1, "AXTextArea", "", w=600, h=400), el(2, "AXTextField", "Cerca", y=10)]
    assert [x["i"] for x in B.campi(e, "")] == [1]
    assert B.campi([el(1, "AXTextField", "Nome"), el(2, "AXTextField", "Cognome", y=200)], "") == []


def test_the_address_bar():
    e = [el(1, "AXTextField", "Indirizzo e ricerca"), el(2, "AXTextField", "Nome", y=200, web=True)]
    assert [x["i"] for x in B.campi(e, "@url")] == [1]


def test_numbers_follow_the_reading_order_and_skip_what_cannot_be_clicked():
    e = [btn(1, "D", x=300, y=300), btn(2, "A", x=10, y=10), btn(3, "B", x=200, y=12), btn(4, "C", x=10, y=300), btn(5, "Spento", x=500, y=500, off=True),
         el(6, "AXTextField", "Pass", x=600, y=10, pw=True), el(7, "AXStaticText", "Testo", x=400, y=400), btn(8, "Fuori", x=900, y=900, fuori=True), btn(9, "Mini", x=1, y=1, w=3, h=3)]
    assert [x["i"] for x in B.da_numerare(e)] == [2, 3, 4, 1]
    assert [x["i"] for x in B.da_numerare(e, 2)] == [2, 3]


def test_the_same_element_is_found_after_a_small_shift_but_not_after_a_big_one():
    prima = btn(1, "Salva", x=100, y=100)
    assert B.lo_stesso([btn(7, "Salva", x=110, y=108), btn(8, "Altro", x=100, y=100)], prima)["i"] == 7
    assert B.lo_stesso([btn(7, "Salva", x=400, y=400)], prima) is None
    assert B.lo_stesso([btn(7, "Annulla", x=100, y=100)], prima) is None
    assert B.lo_stesso([el(7, "AXLink", "Salva", x=100, y=100)], prima) is None


def test_similarity_scores_are_ordered():
    assert B.somiglia("Salva", "Salva") == 1.0 and B.somiglia("salva con nome", "Save As…") > B.SOGLIA
    assert B.somiglia("Salva", "Salva con nome") > B.somiglia("Salva", "Salva con password e altro ancora") > 0
    assert B.somiglia("Salva", "Elimina") < B.SOGLIA and B.somiglia("", "x") == 0.0


def test_a_menu_entry_inside_a_named_menu():
    e = [el(1, "AXMenuItem", "Nuovo", m=["File"]), el(2, "AXMenuItem", "Nuovo", m=["Modifica"], y=300)]
    c, _ = B.trova(e, {"x": "Nuovo", "d": "menu:File"}, None)
    assert [x["i"] for x in c] == [1]


def test_the_dock_is_searched_only_when_asked():
    e = [el(1, "AXDockItem", "Finder", dock=True), btn(2, "Finder", y=300)]
    assert pick(e, "Finder", d="dock") == ([1], False) and pick(e, "Finder") == ([2], False)
