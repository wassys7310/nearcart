from functools import wraps

from urllib.parse import urlparse

from flask import abort, current_app, redirect, request, session
from flask_login import current_user

from app.services.location_service import parse_radius_km


def role_required(*roles):
    """Backend-enforced role check (doc #69/#79: never trust the browser)."""
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if not current_user.is_authenticated or current_user.role not in roles:
                abort(403)
            return view(*args, **kwargs)
        return wrapped
    return decorator


def owns_shop_or_403(shop):
    from flask_login import current_user
    if not current_user.is_authenticated:
        abort(403)
    if current_user.is_admin:
        return
    if not current_user.is_shopkeeper or shop.owner_id != current_user.id:
        abort(403)


def number(raw, default=None, low=None, high=None):
    """A float from user input, or `default` when it isn't a usable number."""
    try:
        value = float(str(raw).replace(",", "").strip())
    except (TypeError, ValueError):
        return default
    if value != value or value in (float("inf"), float("-inf")):
        return default
    if (low is not None and value < low) or (high is not None and value > high):
        return default
    return value


def customer_location(remember=True):
    """(lat, lon) from the address bar, else the one saved this session. A new one is saved for the next page."""
    lat = number(request.args.get("lat", session.get("lat")), low=-90, high=90)
    lon = number(request.args.get("lon", session.get("lon")), low=-180, high=180)
    if lat is None or lon is None:
        return None, None
    if remember and request.args.get("lat"):
        session["lat"], session["lon"] = str(lat), str(lon)
    return lat, lon


def search_radius():
    """The chosen radius, remembered for the next page."""
    default = current_app.config.get("DEFAULT_SEARCH_RADIUS_KM", 5.0)
    radius = parse_radius_km(request.args.get("radius", session.get("radius_km", default)), default=default)
    session["radius_km"] = radius
    return radius


def go_back(fallback):
    """Returns to the page named in the form, but only inside this site."""
    target = request.form.get("next") or ""
    parts = urlparse(target)
    if (target.startswith("/") and not target.startswith(("//", "/\\"))
            and not parts.netloc and not parts.scheme):
        return redirect(target)
    return redirect(fallback)
