"""General keyword rules – with invented article names."""
import pytest

from custom_components.einkauf.categories import rules
from custom_components.einkauf.categories.taxonomy import is_valid


@pytest.mark.parametrize(("name", "code"), [
    ("Bananen", "og.obst"),
    ("AEPFEL ROT", "og.obst"),
    ("Bio Äpfel Elstar", "og.obst"),
    ("Joghurt Natur 3,5%", "me.jog"),
    ("Gouda jung Scheiben", "me.kaes"),
    ("Apfelsaft klar", "gt.saft"),
    ("Mineralwasser still 6x1,5l", "gt.wasser"),
    ("Spaghetti No.5", "vr.nud"),
    ("Butter Croissant", "bb.kuch"),
    ("Käsekuchen", "bb.kuch"),
    ("Leberkäse fein", "fw.wurst"),
    ("Erdnussbutter crunchy", "vr.fruest"),
    ("Toilettenpapier 3-lagig", "dh.papier"),
    ("Hähnchenbrust", "fw"),
])
def test_rules_hit(name, code):
    assert rules.match(name) == code


@pytest.mark.parametrize("name", [
    "Markenlimo Orange 1,0L",      # flavour of a drink, not fruit
    "Knabberzeug Paprika",          # flavour of crisps
    "Steinofenpizza Salami",        # pizza topping
    "Mango getr.",                  # dried fruit is not fresh fruit
    "Salat Bowl Hellas",            # prepared salad
    "Fantasiename Kräuter",         # flavour
])
def test_rules_stay_silent_when_unsure(name):
    assert rules.match(name) is None


def test_all_rule_codes_exist():
    assert all(code == "" or is_valid(code) for code, _ in rules._RULES)
