"""Travel time and cost estimates for walking, bike and car.

NearCart has no routing provider, so these start from the straight-line
distance, stretched by a typical road factor. The UI always calls them
estimates and links out for turn-by-turn directions.
"""
from app.services.location_service import haversine_km

#: Roads are rarely straight.
ROAD_FACTOR = 1.3

#: speed in km/h inside a town, running cost in rupees per km.
MODES = {
    "walk": {"label": "Walk", "icon": "🚶", "speed": 4.5, "cost_per_km": 0.0, "maps": "walking"},
    "bike": {"label": "Bike", "icon": "🛵", "speed": 18.0, "cost_per_km": 2.5, "maps": "two-wheeler"},
    "car": {"label": "Car", "icon": "🚗", "speed": 22.0, "cost_per_km": 8.0, "maps": "driving"},
}
DEFAULT_MODE = "bike"


def clean_mode(mode):
    return mode if mode in MODES else DEFAULT_MODE


def minutes(distance_km, mode=DEFAULT_MODE):
    if distance_km is None:
        return None
    return max(1, round(distance_km * ROAD_FACTOR / MODES[clean_mode(mode)]["speed"] * 60))


def trip_cost(distance_km, mode=DEFAULT_MODE):
    """Cost of going there and back, in whole rupees."""
    if distance_km is None:
        return 0.0
    return float(round(distance_km * ROAD_FACTOR * 2 * MODES[clean_mode(mode)]["cost_per_km"]))


def routes(distance_km):
    """Every mode side by side, or an empty list when distance is unknown."""
    if distance_km is None:
        return []
    return [{"mode": key, "label": m["label"], "icon": m["icon"],
             "minutes": minutes(distance_km, key), "cost": trip_cost(distance_km, key)}
            for key, m in MODES.items()]


def route_between(origin, destination, mode=DEFAULT_MODE):
    distance = haversine_km(*origin, *destination)
    if distance is None:
        return None
    mode = {"walking": "walk"}.get(mode, mode)
    return {"distance_km": round(distance * ROAD_FACTOR, 2), "mode": clean_mode(mode),
            "eta_minutes": minutes(distance, mode), "trip_cost": trip_cost(distance, mode),
            "estimated": True}


def directions_url(shop, mode=DEFAULT_MODE):
    """Opens the customer's own maps app. Only the shop's position is sent."""
    return ("https://www.google.com/maps/dir/?api=1"
            f"&destination={shop.latitude},{shop.longitude}"
            f"&travelmode={MODES[clean_mode(mode)]['maps']}")
