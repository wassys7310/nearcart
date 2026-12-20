"""Turns a customer's own words into a structured search.

"I need a Samsung 25W fast charger near me under 600" becomes brand Samsung,
specification 25W, product charger, up to 600 rupees, close by. It is
rule-based: brands, categories and product words come from the live catalogue,
and every extracted field is shown to the customer so nothing is hidden.
An AI model could replace parse() later without changing its callers.
"""
import re
from difflib import get_close_matches

from app.constants import ProductStatus, VerificationStatus
from app.extensions import db
from app.models.category import Category
from app.models.product import Product
from app.models.service import Service
from app.models.shop import Shop, BusinessOffering

#: Words that mean the same thing in a local market, Hindi words included.
SYNONYM_GROUPS = [
    {"charger", "adapter", "adaptor"},
    {"earphone", "headphone", "earbud", "headset"},
    {"mobile", "phone", "smartphone"},
    {"cable", "wire", "cord", "taar"},
    {"notebook", "copy", "register"},
    {"mechanic", "garage", "motor"},
    {"repair", "fix", "service", "servicing"},
    {"bike", "motorcycle", "scooter", "two-wheeler"},
    {"tailor", "darzi", "stitching"},
    {"sweet", "mithai", "dessert"},
    {"laddoo", "laddu", "ladoo"},
    {"golgappe", "golgappa", "panipuri", "gupchup"},
    {"grocery", "kirana", "ration"},
    {"cloth", "clothing", "garment", "kapda", "kapde"},
    {"protector", "glass", "guard"},
    {"medicine", "dawai", "pharmacy"},
]

STOPWORDS = set("""
i im we me my a an the some any one is are am be to of for from in on at with and or
need want wants looking look find search show get buy purchase give please pls can could
you where which who that this there have has would like available availability shop shops
store stores nearby near around close here area local chahiye mujhe ka ki ke hai kahan
milega do lena dukaan dukan rupees rupee rs inr price cost best good original new
product products item items
""".split())

_CHEAP = r"\b(?:cheap(?:est)?|sasta|sasti|low(?:est)? price|budget|affordable|low cost)\b"
_RATED = r"\b(?:best rated|top rated|highest rated|good reviews?|trusted|reliable)\b"
_NEAR = r"\b(?:near(?:est|by)?(?: me| by)?|close(?:st)?(?: to me)?|around me|paas)\b"
_TODAY = r"\b(?:today|now|right now|urgent(?:ly)?|immediately|asap|abhi|aaj|jaldi|in stock)\b"
_OPEN = r"\b(?:open now|open today|currently open|is open)\b"
_MONEY = r"(?:rs\.?|inr|₹)?\s*(\d[\d,]*)\s*(?:rs\b|rupees?|/-|₹)?"
_SPEC = re.compile(
    r"\b\d+(?:\.\d+)?\s?(?:w|watts?|gb|tb|mb|mah|inch(?:es)?|kg|g|gm|l|ml|mm|cm|m|mp|v|hz)\b", re.I)
_SPEC_WORDS = re.compile(
    r"\b(?:type[- ]?c|usb[- ]?c|micro usb|lightning|bluetooth|wireless|wired|fast|"
    r"4g|5g|a4|a3|ruled|steamed|fried|veg|chicken)\b", re.I)


def stem(word):
    """Just enough to make plural and singular words meet."""
    word = word.lower()
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def expand(word):
    """The word plus everything that means the same."""
    base = stem(word)
    for group in SYNONYM_GROUPS:
        if base in group:
            return sorted(group)
    return [base]


def _vocabulary():
    """Every word the live catalogue uses, for spelling correction."""
    words = set()
    rows = [
        db.session.query(Product.name, Product.brand).join(Shop, Product.shop_id == Shop.id)
        .filter(Product.status == ProductStatus.ACTIVE,
                Shop.verification_status == VerificationStatus.APPROVED),
        db.session.query(Service.name, Service.name),
        db.session.query(Category.name, Category.name),
        db.session.query(Shop.name, Shop.locality)
        .filter(Shop.verification_status == VerificationStatus.APPROVED),
        db.session.query(BusinessOffering.name, BusinessOffering.name),
    ]
    for query in rows:
        for row in query.limit(3000):
            for text in row:
                words.update(stem(w) for w in re.findall(r"[a-z]{3,}", (text or "").lower()))
    for group in SYNONYM_GROUPS:
        words.update(group)
    return words


def _price(text):
    """Returns (min, max, remaining text)."""
    number = lambda raw: float(raw.replace(",", ""))
    m = re.search(rf"\bbetween\s+{_MONEY}\s+(?:and|to|-)\s+{_MONEY}", text)
    if m:
        low, high = sorted((number(m[1]), number(m[2])))
        return low, high, text.replace(m[0], " ")
    m = re.search(rf"\b(?:under|below|less than|upto|up to|within|max(?:imum)?|not more than)\s+{_MONEY}(?!\s*(?:km|m|min)\b)", text)
    if m:
        return None, number(m[1]), text.replace(m[0], " ")
    m = re.search(rf"\b(?:above|over|more than|min(?:imum)?|at least)\s+{_MONEY}(?!\s*(?:km|m|min)\b)", text)
    if m:
        return number(m[1]), None, text.replace(m[0], " ")
    return None, None, text


def parse(raw):
    """Structured search for `raw`. `terms` are the words left to match."""
    text = " ".join((raw or "").lower().split())
    out = {
        "raw": (raw or "").strip(), "terms": [], "brand": None, "category": None,
        "product": None, "specs": [], "price_min": None, "price_max": None,
        "prefer_low_price": False, "prefer_rating": False, "near_me": False,
        "needs_today": False, "open_now": False, "radius_km": None, "locality": None,
        "corrections": [], "fields": [],
    }
    if not text:
        return out

    m = re.search(r"\b(?:within|under|in)\s+(\d+(?:\.\d+)?)\s*(km|kms|kilometers?|m|metres?|meters?)\b", text)
    if m:
        value = float(m[1])
        out["radius_km"] = value if m[2].startswith("k") else value / 1000
        text = text.replace(m[0], " ")
    out["price_min"], out["price_max"], text = _price(text)

    for key, pattern in (("open_now", _OPEN), ("needs_today", _TODAY), ("prefer_low_price", _CHEAP),
                         ("prefer_rating", _RATED), ("near_me", _NEAR)):
        text, hits = re.subn(pattern, " ", text)
        out[key] = bool(hits)

    for (locality,) in (db.session.query(Shop.locality).distinct()
                        .filter(Shop.locality.isnot(None),
                                Shop.verification_status == VerificationStatus.APPROVED)):
        if locality.strip() and re.search(rf"\b{re.escape(locality.lower())}\b", text):
            out["locality"] = locality
            text = re.sub(rf"\b(?:in|at|on|near)?\s*{re.escape(locality.lower())}\b", " ", text)
            break

    # "25 w" and "25W" are the same thing.
    for m in _SPEC.finditer(text):
        out["specs"].append(re.sub(r"\s+", "", m[0]).upper().replace("WATTS", "W").replace("WATT", "W"))
    text = _SPEC.sub(lambda m: re.sub(r"watts?$", "w", re.sub(r"\s+", "", m[0])), text)
    out["specs"] += [m[0].replace(" ", "-").title() if m[0][0].isalpha() else m[0].upper()
                     for m in _SPEC_WORDS.finditer(text)]

    words = [w for w in re.findall(r"[^\s,;!?\"']+", text)]
    words = [w.strip(".()") for w in words]
    words = [w for w in words if w and w not in STOPWORDS]

    vocabulary = _vocabulary()
    for word in words:
        base = stem(word)
        known = (not base.isalpha() or len(base) < 4
                 or any(base in v or (len(v) > 3 and v in base) for v in vocabulary))
        if not known:
            match = get_close_matches(base, vocabulary, n=1, cutoff=0.75)
            if match:
                out["corrections"].append((word, match[0]))
                base = match[0]
        out["terms"].append(base)
    out["terms"] = list(dict.fromkeys(out["terms"]))

    brands = {b.lower(): b for (b,) in db.session.query(Product.brand).distinct() if b}
    out["brand"] = next((brands[t] for t in out["terms"] if t in brands), None)
    categories = Category.query.all()
    for term in out["terms"]:
        meanings = set(expand(term))
        match = next((c for c in categories
                      if meanings & {stem(w) for w in re.findall(r"[a-z]+", c.name.lower())}), None)
        if match:
            out["category"] = match.name
            break

    spec_terms = {s.lower().replace("-", " ") for s in out["specs"]} | {s.lower() for s in out["specs"]}
    product_words = [t for t in out["terms"]
                     if t != (out["brand"] or "").lower() and t not in spec_terms]
    out["product"] = " ".join(product_words) or None
    out["fields"] = _fields(out)
    return out


def _fields(p):
    """What we understood, in the customer's language."""
    fields = []
    add = lambda label, value: fields.append({"label": label, "value": value})
    if p["product"]:
        add("Looking for", p["product"].title())
    if p["brand"]:
        add("Brand", p["brand"])
    if p["specs"]:
        add("Details", ", ".join(dict.fromkeys(p["specs"])))
    if p["category"]:
        add("Category", p["category"])
    if p["price_min"] is not None and p["price_max"] is not None:
        add("Price", f"₹{p['price_min']:,.0f} to ₹{p['price_max']:,.0f}")
    elif p["price_max"] is not None:
        add("Price", f"Up to ₹{p['price_max']:,.0f}")
    elif p["price_min"] is not None:
        add("Price", f"From ₹{p['price_min']:,.0f}")
    elif p["prefer_low_price"]:
        add("Price", "Lowest first")
    if p["locality"]:
        add("Where", p["locality"])
    elif p["radius_km"]:
        add("Where", f"Within {p['radius_km']:g} km")
    elif p["near_me"]:
        add("Where", "Near you")
    if p["prefer_rating"]:
        add("Priority", "Best rated")
    if p["needs_today"]:
        add("When", "Needed today")
    if p["open_now"]:
        add("Shops", "Open now")
    return fields
