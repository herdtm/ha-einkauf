"""General keyword rules: article name → category code, used when the household has no own assignment.

Written by hand from common German product words – no article numbers, no brands. Principle: rather
coarse than wrong. Receipt names usually read "<brand> <flavour>" ("… Orange 1,5L", "… Paprika", "… Salami"
on a pizza), so a flavour word must not decide the category. Therefore:

* A plain word only counts as the **first word** of the name (after generic words like "Bio", "frische").
* Words marked ``*`` are product nouns that are safe anywhere in the name ("croissant").
* Phrases (with a space, "passierte tomaten") count anywhere.
* A volume ("0,75L", "6x1,5l") means a drink: only drink rules may answer, and only from the first word.
* Fruit/vegetable rules are skipped for processed forms ("getr.", "Scheiben", "gemahlen", "Dose", …).
* Code ``""`` marks words that are known to be ambiguous – the article stays "not assigned".

The first matching rule wins. Names are normalised first: lower case, umlauts spelled out (ä → ae),
punctuation → space, so "AEPFEL" and "Äpfel" both become "aepfel".
"""
from __future__ import annotations

import re

_UMLAUTS = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss", "é": "e", "è": "e", "â": "a"})
_GENERIC = {"bio", "frisch", "frische", "frischer", "frisches", "feine", "feiner", "gemischte", "gemischtes",
            "junge", "junger", "rote", "roter", "gelbe", "gruene", "gruener", "weisse", "weisser", "schwarze",
            "deutsche", "regionale", "kleine", "grosse", "mini", "premium", "neue", "neuer", "echte", "zarte"}
_VOLUME = re.compile(r" (?:\d+x)?\d*l(?= )| \d+ \d+l(?= )| \d+ \d+ ?l(?= )| \d+x\d")
_PROCESSED = {"getr", "getrocknet", "getrocknete", "scheiben", "gemahlen", "granuliert", "dose", "glas",
              "konserve", "mark", "passiert", "edels", "edelsuess", "rosenscharf", "pulver", "chips", "saft",
              "nektar", "sirup", "geschaelt", "geschaelte", "stueckig"}


def normalise(name: str) -> str:
    text = name.casefold().translate(_UMLAUTS)
    return " " + re.sub(r"[^a-z0-9%]+", " ", text).strip() + " "


# (code, words). "~" at the end of a word allows anything after it, otherwise only a plural ending (n/e/en/s).
_RULES: list[tuple[str, list[str]]] = [
    # --- known traps
    ("", ["flammkuchen", "salat", "filet", "kotelett", "fisch", "*pizza~", "*~pizza~", "snack~"]),
    ("fw.wurst", ["leberkaese", "*~leberkaese", "fleischkaese", "~salami", "*~pastete"]),
    ("me.kaes", ["toastkaese", "scheibenkaese", "*brie", "*camembert"]),
    ("dh.koerp", ["fluessigs~"]),
    ("sk.kek", ["lebkuchen", "spekulatius", "printen"]),
    ("sk.chips", ["salzbrezel~", "salzstangen"]),
    ("vr.back", ["schokostreu~", "schoko streu~", "streusel", "mandeln gemahlen", "haselnuesse gemahlen", "haselnusskerne",
                 "mandelstifte", "mandelblaettchen"]),
    ("vr.wuerz", ["roestzwiebel~", "~bruehe", "gemuesebruehe"]),
    ("bb.broe", ["baguette broetch~", "*broetchen", "*brioche~", "kaese brezel"]),
    ("bb.kuch", ["*croissan~", "*donut~"]),
    ("bb.brot", ["*toast"]),
    # --- drinks
    ("gt.alk", ["bier", "pils~", "weizenbier", "radler", "wein", "rotwein", "weisswein", "rosewein", "sekt",
                "prosecco", "secco", "likoer~", "eierlikoer", "wodka", "vodka", "rum", "gin", "whisky", "whiskey",
                "cidre", "gluehwein", "aperitivo"]),
    ("gt.saft", ["~saft", "saft~", "~schorle", "schorle", "limo", "limonade", "~limonade", "cola", "eistee",
                 "~nektar", "nektar", "smoothie", "energy drink", "energydrink", "tonic"]),
    ("gt.wasser", ["mineralwasser", "tafelwasser", "sprudel", "wasser", "heilwasser"]),
    ("gt.kaffee", ["kaffee~", "espresso", "cappuccino", "kaffeepads", "kaffeekapseln", "tee", "kraeutertee",
                   "fruechtetee", "gruentee", "schwarztee", "kakaogetraenk~", "trinkschokolade"]),
    # --- composed dishes
    ("fs", ["fleischsalat", "wurstsalat", "nudelsalat", "kartoffelsalat", "eiersalat", "thunfischsalat",
            "hummus", "antipasti", "maultasche~", "sandwich", "sushi", "krautsalat", "tzatziki"]),
    ("tk.eis", ["eis", "eiscreme", "speiseeis", "eis am stiel"]),
    ("tk", ["tk"]),
    # --- bakery
    ("bb.kuch", ["~kuchen", "kuchen", "muffin", "donut", "berliner", "plunder~", "~schnecke", "stollen",
                 "hefezopf", "brownie"]),
    ("bb.broe", ["broetchen", "~broetchen", "semmel", "laugenbrezel", "brezel", "laugen~", "kaisersemmel"]),
    ("bb.brot", ["~brot", "brot", "baguette", "ciabatta", "toastbrot", "knaeckebrot", "fladenbrot", "wraps",
                 "wrap", "tortilla wraps"]),
    # --- sweets and snacks
    ("sk.schoko", ["schokolade", "~schokolade", "praline~", "gummibaer~", "fruchtgummi", "bonbon~", "lakritz~",
                   "marzipan", "schokoriegel"]),
    ("sk", ["schoko~"]),
    ("sk.kek", ["keks~", "~keks", "kekse", "cookie~", "butterkeks~", "zwieback", "loeffelbiskuit~"]),
    ("sk.chips", ["chips", "~chips", "flips", "popcorn", "cracker~", "nuesse", "~nuesse", "erdnuesse", "cashew~",
                  "mandeln", "walnuesse", "pistazien", "studentenfutter", "trockenobst", "rosinen", "datteln"]),
    # --- breakfast
    ("vr.fruest", ["muesli", "~muesli", "musli", "cornflakes", "haferflocken", "marmelade", "konfituere", "honig",
                   "erdnussbutter", "nussnougatcreme", "brotaufstrich", "granola", "porridge"]),
    # --- dairy
    ("me.pfl", ["haferdrink", "hafer drink", "sojadrink", "soja drink", "mandeldrink", "pflanzendrink",
                "sojajoghurt"]),
    ("me.jog", ["joghurt~", "~joghurt", "jogurt~", "quark", "~quark", "skyr", "kefir", "ayran", "dickmilch"]),
    ("me.kaes", ["kaese", "gouda", "emmentaler", "mozzarella", "feta", "camembert", "brie", "parmesan",
                 "grana padano", "frischkaese", "hirtenkaese", "cheddar", "halloumi", "ricotta", "mascarpone",
                 "bergkaese", "edamer", "tilsiter", "butterkaese", "raeucherkaese", "reibekaese"]),
    ("me.butt", ["butter", "~butter", "sahne", "schlagsahne", "kochsahne", "schmand", "creme fraiche",
                 "saure sahne", "margarine"]),
    ("me.eier", ["eier", "freilandeier", "bioeier"]),
    ("me.milch", ["milch", "vollmilch", "h milch", "frischmilch", "weidemilch", "buttermilch"]),
    ("me", ["milchreis", "pudding", "mousse", "griesspudding"]),
    # --- meat and fish
    ("fw.ersatz", ["veggie~", "vegan~", "vegetarisch~", "tofu", "seitan", "tempeh"]),
    ("fw.wurst", ["salami", "schinken", "~schinken", "wurst", "~wurst", "wuerstchen", "lyoner", "leberwurst",
                  "aufschnitt", "mortadella", "chorizo", "speck", "kassler", "mett", "fleischwurst"]),
    ("fw.fisch", ["lachs~", "thunfisch", "garnele~", "forelle~", "hering~", "matjes", "seelachs~",
                  "fischstaebchen", "kabeljau", "dorade", "makrele~", "shrimps", "scampi"]),
    ("fw.fl", ["rind~", "rinderhack~", "schwein~", "hackfleisch", "hack", "gulasch", "schnitzel", "steak~",
               "braten", "geschnetzeltes", "lamm~", "nackensteak"]),
    ("fw", ["haehnchen~", "huhn", "pute~", "puten~", "ente", "entenbrust"]),
    # --- pantry (preserves before spices: "Gewürzgurken")
    ("vr.kons", ["passierte tomaten", "tomatenmark", "gehackte tomaten", "pizzatomaten", "kidneybohnen",
                 "gewuerzgurken", "cornichons", "sauerkraut", "eintopf"]),
    ("vr.back", ["mehl", "~mehl", "zucker", "puderzucker", "rohrzucker", "vanillezucker", "backpulver", "hefe",
                 "trockenhefe", "backkakao", "speisestaerke", "pizzateig", "blaetterteig", "hefeteig",
                 "kuvertuere"]),
    ("vr.nud", ["nudeln", "~nudeln", "spaghetti", "penne", "fusilli", "spirelli", "farfalle", "tagliatelle",
                "lasagneplatten", "makkaroni", "reis", "basmatireis", "jasminreis", "risottoreis", "couscous",
                "bulgur", "quinoa", "spaetzle"]),
    ("vr", ["kichererbsen", "linsen", "rote linsen"]),
    ("vr.wuerz", ["oel", "olivenoel", "rapsoel", "sonnenblumenoel", "essig", "~essig", "balsamico", "salz",
                  "meersalz", "pfeffer", "ketchup", "~ketchup", "senf", "mayonnaise", "mayo", "remoulade",
                  "~gewuerz", "bruehe", "bouillon", "sosse", "~sosse", "sauce", "~sauce", "pesto",
                  "paprikapulver", "curry", "oregano", "zimt", "sojasauce", "dressing"]),
    # --- household and drugstore
    ("dh.papier", ["toilettenpapier", "klopapier", "kuechenrolle~", "kuechentuecher", "taschentuecher",
                   "alufolie", "frischhaltefolie", "backpapier", "muellbeutel", "gefrierbeutel", "~tragetasche",
                   "tragetasche~", "servietten", "kosmetiktuecher"]),
    ("dh.putz", ["spuelmittel", "waschmittel", "vollwaschmittel", "colorwaschmittel", "reiniger", "~reiniger",
                 "weichspueler", "spuelmaschinentabs", "geschirrspueltabs", "klarspueler", "spuelmaschinensalz",
                 "entkalker", "spuelschwamm~"]),
    ("dh.koerp", ["shampoo", "duschgel", "zahnpasta", "zahncreme", "zahnbuerste~", "deo~", "seife",
                  "fluessigseife", "handseife", "bodylotion", "rasier~", "windeln", "feuchttuecher", "wattepads",
                  "wattestaebchen", "sonnencreme", "haarspuelung"]),
    ("nf", ["blumenstrauss", "blumen", "tulpen", "topfpflanze", "orchidee", "kerze~", "batterie~", "socken"]),
    # --- fruit and vegetables (exact words, no compounds)
    ("og.kart", ["kartoffeln", "speisekartoffeln", "drillinge", "suesskartoffel~", "zwiebeln", "speisezwiebeln",
                 "schalotten"]),
    ("og.sal", ["eisbergsalat", "kopfsalat", "rucola", "feldsalat", "romana", "salatherz~", "kraeuter",
                "petersilie", "basilikum", "schnittlauch"]),
    ("og.gem", ["tomate", "tomaten", "rispentomaten", "cherrytomaten", "gurke", "salatgurke", "paprika",
                "zucchini", "karotte", "karotten", "moehre", "moehren", "brokkoli", "broccoli", "blumenkohl",
                "aubergine", "champignons", "pilze", "lauch", "porree", "spinat", "kohlrabi", "weisskohl",
                "wirsing", "rosenkohl", "knoblauch", "ingwer", "radieschen", "sellerie", "kuerbis", "hokkaido",
                "suppengruen", "fenchel", "spargel", "zuckerschoten", "rote bete", "rettich", "lauchzwiebeln",
                "bundzwiebeln", "fruehlingszwiebeln"]),
    ("og.obst", ["apfel", "aepfel", "banane", "bananen", "birne", "birnen", "orange", "orangen", "mandarine",
                 "mandarinen", "clementine", "clementinen", "zitrone", "zitronen", "limette", "limetten", "kiwi",
                 "ananas", "mango", "trauben", "weintrauben", "erdbeeren", "himbeeren", "heidelbeeren",
                 "blaubeeren", "nektarine", "nektarinen", "pfirsich", "pfirsiche", "pflaumen", "zwetschgen",
                 "melone", "wassermelone", "avocado", "avocados", "granatapfel", "grapefruit", "kirschen",
                 "aprikosen", "physalis", "feigen"]),
]


def _pattern(word: str) -> tuple[str, bool]:
    """(regex, anywhere)"""
    anywhere = word.startswith("*") or " " in word
    w = word.lstrip("*")
    head = r"(?<=[a-z])" if w.startswith("~") else r"(?<= )"
    tail = r"[a-z]*" if w.endswith("~") else r"(?:n|e|en|s)?(?= )"
    return head + re.escape(w.strip("~")).replace(r"\ ", " +") + tail, anywhere


def _build():
    out = []
    for code, words in _RULES:
        anywhere = [p for p, a in map(_pattern, words) if a]
        first = [p for p, a in map(_pattern, words) if not a]
        out.append((code, re.compile("|".join(anywhere)) if anywhere else None,
                    re.compile("|".join(first)) if first else None))
    return out


_COMPILED = _build()


def match(name: str) -> str | None:
    """Category code for an article name, or None if no rule is sure enough."""
    text = normalise(name)
    words = text.split()
    while len(words) > 1 and words[0] in _GENERIC:
        words = words[1:]
    first = f" {words[0]} " if words else " "
    drink = bool(_VOLUME.search(text))
    processed = bool(_PROCESSED & set(words))
    for code, anywhere, at_start in _COMPILED:
        if drink and code and not code.startswith("gt"):
            continue
        if processed and code.startswith("og"):
            continue
        if (anywhere and anywhere.search(text)) or (at_start and at_start.search(first)):
            return code or None
    return None
