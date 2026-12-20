"""Best Match Score: one 0-100 number built from eight visible factors.

score = sum(weight x factor) / sum(weights). Each factor is first scaled to
0..1 so rupees and kilometres can be compared fairly. Customers see every
factor and can change the weights (presentation slides 13 and 23).
"""
from app.services import reliability_service, travel_service
from app.services.reliability_service import ReliabilityBand

FACTORS = {
    "price": "Price",
    "availability": "In stock",
    "distance": "Distance",
    "rating": "Rating",
    "freshness": "Fresh stock info",
    "trust": "Trusted shop",
    "pickup": "Quick pickup",
    "access": "Easy to reach",
}

DEFAULT_WEIGHTS = {"price": 20, "availability": 20, "distance": 15, "rating": 10,
                   "freshness": 10, "trust": 10, "pickup": 10, "access": 5}

#: What the customer says matters most, and which factors that lifts.
PRIORITIES = {
    "cheapest": ("Lowest total price", {"price": 50}),
    "fastest": ("Fastest to get", {"pickup": 35, "availability": 25}),
    "nearest": ("Nearest shop", {"distance": 45, "pickup": 15}),
    "trusted": ("Trusted seller", {"rating": 25, "trust": 35}),
    "no_travel": ("No travel", {"availability": 30, "price": 25}),
    "immediate": ("Available right now", {"availability": 40, "freshness": 25}),
}

MAX_WEIGHT = 50


def clean_weights(source):
    """Whole numbers 0..MAX_WEIGHT from form data, or None if unusable."""
    weights = {}
    for key in FACTORS:
        try:
            weights[key] = max(0, min(MAX_WEIGHT, int(source.get(key, DEFAULT_WEIGHTS[key]))))
        except (TypeError, ValueError):
            return None
    return weights if sum(weights.values()) else None


def weights_for(preference=None, priority=None):
    """A priority picked on the page wins, then saved settings, then defaults."""
    if not priority and preference:
        if preference.custom_weights:
            return clean_weights(preference.custom_weights) or dict(DEFAULT_WEIGHTS)
        priority = preference.priority
    weights = dict(DEFAULT_WEIGHTS)
    if priority in PRIORITIES:
        weights.update(PRIORITIES[priority][1])
    return weights


def _availability(p):
    if not p.is_in_stock:
        return 0.0
    if p.tracks_inventory:
        return 1.0 if p.available_quantity >= 3 else 0.8
    return 0.6 if p.availability_status == "AVAILABLE" else 0.3


def _availability_note(p):
    if not p.is_in_stock:
        return "Out of stock"
    if p.tracks_inventory:
        return f"{p.available_quantity} available"
    return "Available" if p.availability_status == "AVAILABLE" else "Ask the shop"


def _access(shop, mode):
    levels = {"RECOMMENDED": 1.0, "AVAILABLE": 0.8, "LIMITED": 0.4, "DIFFICULT": 0.1}
    level = {"walk": shop.vehicle_walking, "bike": shop.vehicle_bike, "car": shop.vehicle_car}[mode]
    value = levels.get(level, 0.5)
    if mode != "walk":
        parking = {"AVAILABLE": 1.0, "LIMITED": 0.6, "PAID": 0.6, "NONE": 0.1}.get(shop.parking_type, 0.5)
        value = (value + parking) / 2
    return value


def _ratio(value, low, high):
    """1 at `low`, falling to 0 at `high`."""
    if high <= low:
        return 1.0
    return max(0.0, min(1.0, 1 - (value - low) / (high - low)))


def score_products(products, weights, radius_km=5.0, travel_mode="bike"):
    """Attaches .match = {score, factors, reasons} to every product."""
    prices = [p.discounted_price for p in products if p.discounted_price is not None]
    cheapest = min(prices) if prices else None
    reliability, total_weight = {}, sum(weights.values()) or 1
    mode = travel_service.clean_mode(travel_mode)

    for p in products:
        shop = p.shop
        if shop.id not in reliability:
            reliability[shop.id] = reliability_service.shop_reliability(shop)["band"]
        band = reliability[shop.id]
        price, distance = p.discounted_price, p.distance_km
        rating = p.rating_average or shop.rating_average
        travel, wait = travel_service.minutes(distance, mode), shop.wait_minutes
        pickup = (travel or 0) + (wait or 0)
        confidence = p.stock_confidence

        values = {
            # Twice the cheapest price or more scores zero.
            "price": (0.0 if price is None else _ratio(price, cheapest, cheapest * 2) if cheapest else 1.0,
                      "Price not listed" if price is None else
                      "Lowest price here" if price == cheapest else f"₹{price - cheapest:,.0f} more than the lowest"),
            "availability": (_availability(p), _availability_note(p)),
            "distance": (0.5 if distance is None else _ratio(distance, 0, max(radius_km, 0.5)),
                         "Share your location to compare" if distance is None else
                         f"{distance * 1000:.0f} m away" if distance < 1 else f"{distance:.1f} km away"),
            "rating": ((rating / 5) if rating else 0.5, f"{rating} out of 5" if rating else "No ratings yet"),
            "freshness": ({"HIGH": 1.0, "MEDIUM": 0.7, "LOW": 0.35, "STALE": 0.1}.get(confidence, 0.2),
                          p.stock_confidence_label or "Shop doesn't share stock counts"),
            "trust": ((0.4 if shop.is_verified else 0) + 0.6 * {
                ReliabilityBand.HIGH: 1.0, ReliabilityBand.MEDIUM: 0.6,
                ReliabilityBand.UNKNOWN: 0.5, ReliabilityBand.LOW: 0.1}[band],
                ("Verified shop, " if shop.is_verified else "Not verified, ")
                + ReliabilityBand.LABELS[band].lower()),
            "pickup": (0.0 if shop.is_open_now is False else _ratio(pickup, 0, 60),
                       "Closed right now" if shop.is_open_now is False else
                       f"About {pickup} min including waiting" if travel else
                       f"About {wait} min waiting" if wait else "Pickup time unknown"),
            "access": (_access(shop, mode), shop.parking_label or "Parking not listed"),
        }
        factors = [{"key": key, "label": FACTORS[key], "value": round(values[key][0] * 100),
                    "weight": weights[key], "points": weights[key] * values[key][0] / total_weight * 100,
                    "note": values[key][1]} for key in FACTORS]
        score = sum(f["points"] for f in factors)
        p.match = {"score": round(score), "factors": factors,
                   "reasons": [f["note"] for f in sorted(factors, key=lambda f: -f["points"])
                               if f["value"] >= 60 and f["weight"]][:3]}
        p.pickup_minutes = pickup if travel and shop.is_open_now is not False and p.is_in_stock else None
    return products
