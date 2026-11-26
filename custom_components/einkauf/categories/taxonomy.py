"""Category tree: 12 groups, most with sub-groups. Codes are stable ("me.kaes"), names are translated.

Principle: as fine as possible, but rather coarse than wrong. If the sub-group is not certain, an article gets
only the group code ("me").
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Group:
    code: str
    de: str
    en: str
    color: str
    icon: str
    subs: dict[str, tuple[str, str]] = field(default_factory=dict)  # code → (de, en)

    def name(self, lang: str) -> str:
        return self.de if lang.startswith("de") else self.en


GROUPS: dict[str, Group] = {g.code: g for g in (
    Group("og", "Obst & Gemüse", "Fruit & vegetables", "#43a047", "mdi:food-apple-outline", {
        "obst": ("Obst", "Fruit"), "gem": ("Gemüse", "Vegetables"), "sal": ("Salat & Kräuter", "Salad & herbs"),
        "kart": ("Kartoffeln & Zwiebeln", "Potatoes & onions")}),
    Group("bb", "Brot & Backwaren", "Bread & bakery", "#a1887f", "mdi:baguette", {
        "brot": ("Brot", "Bread"), "broe": ("Brötchen & Laugengebäck", "Rolls & pretzels"),
        "kuch": ("Kuchen & süßes Gebäck", "Cakes & pastries")}),
    Group("me", "Milchprodukte & Eier", "Dairy & eggs", "#42a5f5", "mdi:cheese", {
        "milch": ("Milch", "Milk"), "jog": ("Joghurt & Quark", "Yoghurt & quark"), "kaes": ("Käse", "Cheese"),
        "butt": ("Butter & Sahne", "Butter & cream"), "eier": ("Eier", "Eggs"),
        "pfl": ("Pflanzliche Alternativen", "Plant-based alternatives")}),
    Group("fw", "Fleisch, Wurst & Fisch", "Meat, sausage & fish", "#e57373", "mdi:food-steak", {
        "fl": ("Fleisch & Geflügel", "Meat & poultry"), "wurst": ("Wurst & Aufschnitt", "Sausage & cold cuts"),
        "fisch": ("Fisch", "Fish"), "ersatz": ("Fleischersatz", "Meat substitutes")}),
    Group("vr", "Vorrat", "Pantry", "#ffb300", "mdi:pasta", {
        "nud": ("Nudeln, Reis & Getreide", "Pasta, rice & grains"), "back": ("Backzutaten", "Baking"),
        "kons": ("Konserven", "Canned food"), "wuerz": ("Öl, Gewürze & Saucen", "Oil, spices & sauces"),
        "fruest": ("Frühstück & Aufstriche", "Breakfast & spreads")}),
    Group("tk", "Tiefkühl", "Frozen", "#26c6da", "mdi:snowflake", {
        "gem": ("Gemüse & Obst", "Vegetables & fruit"), "fert": ("Pizza & Fertiggerichte", "Pizza & ready meals"),
        "eis": ("Eis", "Ice cream")}),
    Group("fs", "Fertiges & Snacks (frisch)", "Ready meals & snacks (fresh)", "#ab47bc", "mdi:food-takeout-box-outline"),
    Group("sk", "Süßes & Knabbern", "Sweets & snacks", "#ec407a", "mdi:candy-outline", {
        "schoko": ("Schokolade & Süßwaren", "Chocolate & sweets"), "kek": ("Kekse", "Biscuits"),
        "chips": ("Chips & Nüsse", "Crisps & nuts")}),
    Group("gt", "Getränke", "Drinks", "#5c6bc0", "mdi:bottle-wine-outline", {
        "wasser": ("Wasser", "Water"), "saft": ("Saft & Limo", "Juice & soft drinks"),
        "kaffee": ("Kaffee & Tee", "Coffee & tea"), "alk": ("Bier, Wein & Spirituosen", "Beer, wine & spirits")}),
    Group("dh", "Drogerie & Haushalt", "Toiletries & household", "#78909c", "mdi:spray-bottle", {
        "koerp": ("Körperpflege", "Personal care"), "putz": ("Putzen & Waschen", "Cleaning & laundry"),
        "papier": ("Papier & Folien", "Paper & foil")}),
    Group("nf", "Non-Food", "Non-food", "#8d6e63", "mdi:tshirt-crew-outline"),
    Group("?", "Unklar", "Unclear", "#9e9e9e", "mdi:help-circle-outline"),
)}

# Pseudo group for articles without any assignment yet (never stored as an assignment).
UNASSIGNED = Group("neu", "Noch nicht zugeordnet", "Not assigned yet", "#9e9e9e", "mdi:new-box")


def is_valid(code: str) -> bool:
    main, _, sub = code.partition(".")
    return main in GROUPS and (not sub or sub in GROUPS[main].subs)


def main_code(code: str) -> str:
    return code.partition(".")[0]


def group(code: str) -> Group:
    return GROUPS.get(main_code(code), UNASSIGNED)


def sub_name(code: str, lang: str) -> str | None:
    main, _, sub = code.partition(".")
    if not sub or main not in GROUPS or sub not in GROUPS[main].subs:
        return None
    de, en = GROUPS[main].subs[sub]
    return de if lang.startswith("de") else en


def as_list(lang: str) -> list[dict]:
    """Tree for the card's assignment dialog."""
    return [{"code": g.code, "name": g.name(lang), "color": g.color, "icon": g.icon,
             "subs": [{"code": f"{g.code}.{s}", "name": de if lang.startswith("de") else en}
                      for s, (de, en) in g.subs.items()]}
            for g in GROUPS.values()]
