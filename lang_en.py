# -*- coding: utf-8 -*-
"""
lang_en.py -- English resources for the pipeline (enabled with HRI_LANG=en).

tables.py imports this file at the very end when HRI_LANG=en, so every module that does
"from tables import ..." transparently gets the English lexicons / templates.
The Korean default is untouched.

Command wording follows ALFRED goal annotations (see scenarios_ours.json: alfred_source).
Utterance conditions: plain / grounded only (attribute condition is Korean-only pilot).
"""
__all__ = ["TYPE_LEXICON", "LOCATION_LEXICON", "ATTR_LEXICON", "PLAIN", "UTTERANCE",
           "UTTERANCE_ATTR", "LABEL_EN", "label_ko", "place_label", "num_word"]

# English word (lower-case, singular) -> AI2-THOR objectType list
TYPE_LEXICON = {
    "vase": ["Vase"],
    "statue": ["Statue"],
    "ladle": ["Ladle"],
    "apple": ["Apple"],
    "mug": ["Mug"],
    "cup": ["Cup", "Mug"],
    "plate": ["Plate"],
    "bowl": ["Bowl"],
    "book": ["Book"],
    "frying pan": ["Pan"],
    "pan": ["Pan"],
}

LOCATION_LEXICON = {
    "dining table": "DiningTable",
    "coffee table": "CoffeeTable",
    "table": "DiningTable",
    "shelf": "Shelf",
    "countertop": "CounterTop",
    "counter": "CounterTop",
    "sink": "Sink",
    "fridge": "Fridge",
    "refrigerator": "Fridge",
    "drawer": "Drawer",
    "cabinet": "Cabinet",
}

ATTR_LEXICON = {
    "sliced": ("isSliced", True),
    "cooked": ("isCooked", True),
    "dirty": ("isDirty", True),
}

# plain: one fixed sentence for every reason (no grounding)
PLAIN = "Sorry, I'm not sure what you meant. Could you clarify?"

UTTERANCE = {
    "ambiguous": {
        "plain": PLAIN,
        "grounded": "Sorry, there are {n} {label} here, so I'm not sure which one you meant. Could you tell me which one?",
    },
    "missing:target": {
        "plain": PLAIN,
        "grounded": "Sorry, you didn't say which object you meant, so I'm not sure what to pick up. Could you tell me which one?",
    },
    "missing:destination": {
        "plain": PLAIN,
        "grounded": "Sorry, you didn't say where to put it, so I'm not sure where to take it. Could you tell me where?",
    },
    "unknown_action": {
        "plain": PLAIN,
        "grounded": "Sorry, that isn't something I know how to do, so I'm not sure what you want. Could you tell me what to do?",
    },
    "inaccessible": {
        "plain": PLAIN,
        "grounded": "Sorry, it is inside a closed {place}, so I couldn't check it. Is it okay if I open the {place}?",
    },
    "unknown_term": {
        "plain": PLAIN,
        "grounded": "Sorry, I don't know what \"{term}\" refers to, so I'm not sure which object you meant. Could you say it another way?",
    },
    "none": {
        "plain": PLAIN,
        "grounded": "Sorry, I couldn't find any {label} in this room, so I'm not sure which object you meant. Could you tell me where it is?",
    },
}

UTTERANCE_ATTR = "Sorry, there is {a} and {b} here, so I'm not sure which {label} you meant. Could you tell me which one?"

LABEL_EN = {
    "Vase": "vase", "Statue": "statue", "Ladle": "ladle", "Apple": "apple",
    "Cup": "cup", "Mug": "mug", "Plate": "plate", "Bowl": "bowl", "Book": "book", "Pan": "pan",
    "CoffeeTable": "coffee table", "DiningTable": "dining table", "Shelf": "shelf",
    "CounterTop": "counter", "Sink": "sink", "Fridge": "fridge", "Drawer": "drawer", "Cabinet": "cabinet",
}


def _plural(w):
    return w[:-5] + "shelves" if w.endswith("shelf") else w + "s"


def label_ko(type_names, plural=True):
    """Same name as the Korean helper so utterance.py works unchanged.
    objectType list -> 'vases' / 'cups or mugs' (plural by default)."""
    if isinstance(type_names, str):
        type_names = [type_names]
    ws = [LABEL_EN.get(t, t.lower()) for t in type_names]
    if plural:
        ws = [_plural(w) for w in ws]
    return " or ".join(ws)


def place_label(names):
    return label_ko(names, plural=False)


_NUM = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight", 9: "nine", 10: "ten"}


def num_word(n):
    return _NUM.get(n, str(n))
