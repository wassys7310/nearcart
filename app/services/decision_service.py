"""Online or nearby? The comparison behind the Compare page.

Design rules from the product spec (presentation slides 19-23):

* Decision support, not a verdict machine. Nothing here prefers local or
  online; each priority states what it sorts on, and every suggestion ships
  with its reasons and with what the customer gives up.
* Effective cost is money only: price + travel there and back for a shop,
  price + delivery fee for online. Waiting time is shown beside it and is
  never converted into rupees.
* Ordinary, repeatable rules. An AI layer can wrap this later without
  changing the contract.

A candidate is a plain dict so shops and online offers can be ranked together.
"""
from app.services import score_service, travel_service
from app.services.delivery_service import BASE_DELIVERY_FEE
from app.services.location_service import format_distance

MODES = {key: label for key, (label, _) in score_service.PRIORITIES.items()}
DEFAULT_MODE = "cheapest"

_BIG = 1e12


def _local_candidate(product, travel_mode):
    shop, price, distance = product.shop, product.discounted_price, product.distance_km
    travel_cost = travel_service.trip_cost(distance, travel_mode)
    travel_minutes = travel_service.minutes(distance, travel_mode)
    wait = shop.wait_minutes
    return {
        "kind": "local",
        "id": product.id,
        "title": shop.name,
        "subtitle": product.name,
        "price": price,
        "extra_cost": travel_cost,
        "extra_label": "Travel there and back",
        "effective_price": price + travel_cost if price is not None else None,
        "days": 1 if shop.closed_today else 0,
        "when": "Opens another day" if shop.closed_today
                else "Today" if shop.is_open_now is not False else "When the shop opens",
        "open_now": shop.is_open_now,
        "distance_km": distance,
        "travel_minutes": travel_minutes,
        "wait_minutes": wait,
        "pickup_minutes": (travel_minutes + (wait or 0)
                           if travel_minutes and shop.is_open_now is not False else None),
        "rating": product.rating_average or shop.rating_average,
        "verified": shop.is_verified,
        "in_stock": product.is_in_stock,
        "available_quantity": product.available_quantity,
        "stock_confidence": product.stock_confidence,
        "stock_confidence_label": product.stock_confidence_label,
        "delivers": bool(shop.delivery_enabled),
        "warranty": product.warranty,
        "return_policy": None,
        "is_demo": False,
        "match": getattr(product, "match", None),
        "product": product,
    }


def _online_candidate(offer):
    """`is_demo` rides along so the page can label sample listings."""
    return {
        "kind": "online",
        "id": offer.id,
        "title": offer.marketplace,
        "subtitle": offer.product_name,
        "price": offer.price,
        "extra_cost": offer.delivery_fee or 0.0,
        "extra_label": "Delivery fee",
        "effective_price": offer.effective_price,
        "days": offer.delivery_days if offer.delivery_days is not None else 2,
        "when": offer.delivery_label,
        "open_now": None,
        "distance_km": None,
        "travel_minutes": None,
        "wait_minutes": None,
        "pickup_minutes": None,
        "rating": offer.seller_rating,
        "verified": False,
        "in_stock": True,
        "available_quantity": None,
        "stock_confidence": None,
        "stock_confidence_label": None,
        "delivers": True,
        "warranty": offer.warranty,
        "return_policy": offer.return_policy,
        "is_demo": bool(offer.is_demo),
        "match": None,
        "offer": offer,
    }


def build_candidates(products, offers, travel_mode=travel_service.DEFAULT_MODE):
    return ([_local_candidate(p, travel_mode) for p in products],
            [_online_candidate(o) for o in offers])


def _cost(c):
    return c["effective_price"] if c["effective_price"] is not None else _BIG


def _delivered_cost(c):
    """Cost when the customer stays home."""
    if c["kind"] == "online":
        return _cost(c)
    return c["price"] + BASE_DELIVERY_FEE if c["price"] is not None else _BIG


def _or_big(value):
    return value if value is not None else _BIG


_FRESHNESS = {"HIGH": 0, "MEDIUM": 1, "LOW": 2, "STALE": 3, None: 3}

#: Lower sorts first. The order of each tuple is the explanation.
_SORT_KEYS = {
    "cheapest": lambda c: (_cost(c), c["days"]),
    "fastest": lambda c: (c["days"], c["open_now"] is False, _or_big(c["pickup_minutes"]), _cost(c)),
    "nearest": lambda c: (_or_big(c["distance_km"]), _cost(c)),
    "trusted": lambda c: (not c["verified"], -(c["rating"] or 0), not c["return_policy"], _cost(c)),
    "no_travel": lambda c: (not c["delivers"], c["days"], _delivered_cost(c)),
    "immediate": lambda c: (c["days"], c["open_now"] is False, _FRESHNESS[c["stock_confidence"]],
                            _or_big(c["pickup_minutes"]), _cost(c)),
}


def _money(value):
    return f"₹{value:,.0f}"


def _reasons_for(c, mode):
    """Why this option came first, each tied to a real field."""
    reasons = []
    if c["kind"] == "local":
        if c["available_quantity"] is not None:
            reasons.append(f"{c['available_quantity']} in stock")
        elif c["in_stock"]:
            reasons.append("Listed as available")
        if c["distance_km"] is not None:
            reasons.append(f"{format_distance(c['distance_km'])} away, about {c['travel_minutes']} min")
        if mode == "no_travel" and c["delivers"]:
            reasons.append(f"The shop delivers for {_money(BASE_DELIVERY_FEE)}")
        if c["stock_confidence"] in ("HIGH", "MEDIUM"):
            reasons.append("Stock was checked recently")
        if c["verified"]:
            reasons.append("Verified shop")
    else:
        reasons.append(f"Arrives: {c['when'].lower()}")
        reasons.append("Free delivery" if not c["extra_cost"] else f"{_money(c['extra_cost'])} delivery")
        reasons.append("No travel needed")
        if c["return_policy"]:
            reasons.append(c["return_policy"])
    if c["warranty"]:
        reasons.append(f"Warranty: {c['warranty']}")
    if c["rating"]:
        reasons.append(f"Rated {c['rating']} out of 5")
    return reasons


def _headline(winner, others):
    """One plain sentence, like the example on slide 22."""
    online = [c for c in others if c["kind"] == "online"]
    if winner["kind"] == "local":
        where = f", {format_distance(winner['distance_km'])} away" if winner["distance_km"] is not None else ""
        text = {"Today": f"Available today at {winner['title']}{where}.",
                "When the shop opens": f"In stock at {winner['title']}{where}. The shop is closed right now."
                }.get(winner["when"], f"In stock at {winner['title']}{where}. The shop is closed today.")
        if online:
            days = min(c["days"] for c in online)
            text += (" Online delivery could arrive today." if days <= 0 else
                     f" Online delivery takes {days} day{'s' if days != 1 else ''}.")
        return text
    when = {"Today": "today", "Tomorrow": "tomorrow"}.get(winner["when"], f"in {winner['when']}")
    return f"{winner['title']} delivers {when} for {_money(winner['effective_price'])} in total."


def _tradeoff(winner, others):
    """What the customer gives up by choosing `winner`."""
    priced = [c for c in others if c["effective_price"] is not None]
    if not priced or winner["effective_price"] is None:
        return None
    cheapest = min(priced, key=_cost)
    soonest = min(others, key=lambda c: c["days"])
    saving = winner["effective_price"] - cheapest["effective_price"]
    if saving >= 1:
        wait = cheapest["days"] - winner["days"]
        text = f"{cheapest['title']} would cost {_money(saving)} less"
        if wait > 0:
            return f"{text}, but you would wait {wait} more day{'s' if wait != 1 else ''}."
        if cheapest["distance_km"] and winner["distance_km"] and cheapest["distance_km"] > winner["distance_km"]:
            return f"{text}, but it is {format_distance(cheapest['distance_km'])} away."
        return f"{text}."
    if soonest["days"] < winner["days"]:
        return f"This has the lowest total cost, but {soonest['title']} could get it to you sooner."
    if winner["kind"] == "local" and any(c["kind"] == "online" for c in others):
        return "You need to go to the shop. Ordering online saves the trip but takes longer."
    return None


def decide(local_candidates, online_candidates, mode=DEFAULT_MODE):
    """The suggestion with its reasoning, or None when nothing can be bought."""
    mode = mode if mode in MODES else DEFAULT_MODE
    # Never suggest something the customer can't get.
    available = [c for c in [*local_candidates, *online_candidates]
                 if c["in_stock"] and c["effective_price"] is not None]
    if not available:
        return None
    ranked = sorted(available, key=_SORT_KEYS[mode])
    winner, others = ranked[0], ranked[1:]
    return {
        "mode": mode,
        "mode_label": MODES[mode],
        "winner": winner,
        "headline": _headline(winner, others),
        "reasons": _reasons_for(winner, mode),
        "tradeoff": _tradeoff(winner, others),
    }
