"""Products a customer may like, with the reason shown next to each one.

Compares what they saved, reserved and recently opened with the rest of the
catalogue by category and brand. New customers see what is popular nearby.
"""
from sqlalchemy import func

from app.constants import ProductStatus, VerificationStatus
from app.extensions import db
from app.models.notification import ActivityEvent, SavedItem
from app.models.product import Product
from app.models.reservation import Reservation
from app.models.shop import Shop
from app.services.location_service import haversine_km

MAX_RECENT = 12


def remember_view(session, product_id):
    """Recently opened products live in the customer's own session cookie."""
    recent = [i for i in session.get("recent_products", []) if i != product_id]
    session["recent_products"] = ([product_id] + recent)[:MAX_RECENT]


def _signals(user, recent_ids):
    """{product id: (strength, reason)} for everything this customer liked."""
    reserved = [pid for (pid,) in db.session.query(Reservation.product_id)
                .filter(Reservation.customer_id == user.id, Reservation.product_id.isnot(None))
                .order_by(Reservation.requested_at.desc()).limit(20)]
    saved = [pid for (pid,) in db.session.query(SavedItem.product_id)
             .filter(SavedItem.user_id == user.id, SavedItem.product_id.isnot(None))]
    signals = {}
    # Strongest last, so it replaces a weaker signal for the same product.
    for ids, strength, reason in ((recent_ids, 1, "you viewed"), (saved, 2, "you saved"),
                                  (reserved, 3, "you reserved")):
        for pid in ids:
            signals[pid] = (strength, reason)
    return signals


def for_customer(user, recent_ids=(), lat=None, lon=None, radius_km=10.0, limit=6):
    signals = _signals(user, recent_ids)
    liked = ({p.id: p for p in Product.query.filter(Product.id.in_(list(signals))).all()}
             if signals else {})
    liked_names = {p.name.lower() for p in liked.values()}
    popular = dict(db.session.query(ActivityEvent.product_id, func.count(ActivityEvent.id))
                   .filter(ActivityEvent.product_id.isnot(None))
                   .group_by(ActivityEvent.product_id).all())

    ranked = []
    for p in (Product.query.join(Shop, Product.shop_id == Shop.id)
              .filter(Product.status == ProductStatus.ACTIVE,
                      Shop.verification_status == VerificationStatus.APPROVED).limit(500)):
        if p.name.lower() in liked_names or not p.is_in_stock:
            continue
        p.distance_km = (haversine_km(lat, lon, p.shop.latitude, p.shop.longitude)
                         if lat is not None else None)
        if p.distance_km is not None and p.distance_km > radius_km:
            continue
        best, reason = 0, "Popular near you"
        for pid, other in liked.items():
            strength, why = signals[pid]
            same_kind = 2 if other.category_id and other.category_id == p.category_id else 0
            same_brand = 1 if other.brand and other.brand == p.brand else 0
            gain = strength * (same_kind + same_brand)
            if gain > best:
                best, reason = gain, f"Because {why} {other.name}"
        p.suggestion_reason = reason
        ranked.append((best, popular.get(p.id, 0), p))
    ranked.sort(key=lambda r: (-r[0], -r[1], r[2].distance_km or 0))

    # One listing per product name, so the row isn't five copies of a charger.
    seen, picks = set(), []
    for _, _, p in ranked:
        if p.name.lower() not in seen:
            seen.add(p.name.lower())
            picks.append(p)
    return picks[:limit]
