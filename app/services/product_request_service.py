"""Product-request creation and demand aggregation.

Every number this module returns is a COUNT OF REAL ROWS (requests that
customers actually submitted, searches actually logged). Nothing is
projected, smoothed or predicted — the spec asks for simple statistical
trends rather than pretend predictive AI, so "demand" here means exactly
"how many people asked for this".
"""
from datetime import datetime, timezone, timedelta

from sqlalchemy import func

from app.extensions import db
from app.models.product_request import ProductRequest, RequestStatus, HIGH_DEMAND_THRESHOLD
from app.models.product import Product
from app.models.shop import Shop
from app.models.notification import Notification
from app.constants import VerificationStatus, ProductStatus, NotificationType


class DuplicateRequest(Exception):
    """The same customer already has this request open — asking twice does
    not create a second demand signal (spec: no duplicate-request abuse)."""


def create_request(customer, product_name, category_id=None, description=None,
                   lat=None, lon=None, locality=None):
    name = (product_name or "").strip()
    if not name:
        raise ValueError("Product name is required.")
    normalized = ProductRequest.normalize(name)

    existing = ProductRequest.query.filter_by(
        customer_id=customer.id, normalized_name=normalized,
        status=RequestStatus.OPEN).first()
    if existing:
        raise DuplicateRequest()

    req = ProductRequest(
        customer_id=customer.id,
        product_name=name[:150],
        normalized_name=normalized[:150],
        category_id=category_id,
        description=(description or "").strip() or None,
        latitude=lat, longitude=lon, locality=locality,
        status=RequestStatus.OPEN,
    )
    db.session.add(req)
    db.session.commit()
    return req


def request_count(product_name):
    """How many customers currently have an open request for this name."""
    normalized = ProductRequest.normalize(product_name)
    if not normalized:
        return 0
    return ProductRequest.query.filter_by(
        normalized_name=normalized, status=RequestStatus.OPEN).count()


def is_high_demand(product_name):
    return request_count(product_name) >= HIGH_DEMAND_THRESHOLD


def top_requests(limit=20, days=None):
    """Most-requested product names, with a real count and local supply.

    `local_shops` counts shops that currently list a matching active product,
    so admin/shopkeepers can see demand-vs-supply gaps rather than demand
    alone. Returns plain dicts — no model objects — so callers can render or
    export them without extra queries.
    """
    q = db.session.query(
        ProductRequest.normalized_name,
        func.min(ProductRequest.product_name).label("display_name"),
        func.count(ProductRequest.id).label("request_count"),
        func.max(ProductRequest.created_at).label("last_requested"),
    ).filter(ProductRequest.status == RequestStatus.OPEN)

    if days:
        since = datetime.now(timezone.utc) - timedelta(days=days)
        q = q.filter(ProductRequest.created_at >= since)

    rows = (q.group_by(ProductRequest.normalized_name)
             .order_by(func.count(ProductRequest.id).desc())
             .limit(limit).all())

    results = []
    for row in rows:
        results.append({
            "name": row.display_name,
            "normalized_name": row.normalized_name,
            "request_count": row.request_count,
            "last_requested": row.last_requested,
            "local_shops": _shops_supplying(row.display_name),
            "high_demand": row.request_count >= HIGH_DEMAND_THRESHOLD,
        })
    return results


def _shops_supplying(product_name):
    """Verified shops with an active product matching this name."""
    tokens = [t for t in (product_name or "").split() if t]
    if not tokens:
        return 0
    q = (db.session.query(func.count(func.distinct(Product.shop_id)))
         .join(Shop, Product.shop_id == Shop.id)
         .filter(Product.status == ProductStatus.ACTIVE)
         .filter(Shop.verification_status == VerificationStatus.APPROVED))
    for token in tokens:
        q = q.filter(Product.name.ilike(f"%{token}%"))
    return q.scalar() or 0


def supply_gaps(limit=10):
    """Requested products that no verified shop currently lists at all."""
    return [r for r in top_requests(limit=limit * 3) if r["local_shops"] == 0][:limit]


def requests_for_shopkeeper(limit=20):
    """Demand view for merchants: what people want, and how thin supply is."""
    return top_requests(limit=limit)


def fulfil_matching(product):
    """Closes open requests this new listing answers and tells the people who
    asked. A request matches when all of its words are in the product's name
    or brand."""
    if not product.shop.is_verified:
        return 0        # customers can't see the listing yet
    listing = f"{product.name} {product.brand or ''}".lower()
    matched = [r for r in ProductRequest.query.filter_by(status=RequestStatus.OPEN).all()
               if all(word in listing for word in r.normalized_name.split())]
    for request in matched:
        request.status = RequestStatus.FULFILLED
        db.session.add(Notification(
            user_id=request.customer_id, type=NotificationType.PRODUCT_AVAILABLE,
            title="Now available near you",
            message=f"{product.shop.name} now has {product.name}, which you asked for.",
            link=f"/product/{product.id}"))
    if matched:
        db.session.commit()
    return len(matched)


def fulfil_for_shop(shop):
    """Runs when a shop is approved and its whole catalogue becomes visible."""
    for product in shop.products.filter_by(status=ProductStatus.ACTIVE).all():
        fulfil_matching(product)
