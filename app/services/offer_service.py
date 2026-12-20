"""Offer management and lookup.

Kept thin: the model's is_live/status_label already encode the date-window
rules, so this module just does the create/toggle and the "offers a customer
should see" queries.
"""
from datetime import datetime

from flask import g, has_request_context

from app.extensions import db
from app.models.offer import Offer


def _parse_date(value):
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError:
        return None


def create_offer(shop, title, discount_percent, product_id=None,
                 start_date=None, end_date=None):
    discount_percent = float(discount_percent)
    if not (0 < discount_percent <= 90):
        raise ValueError("Discount must be between 1% and 90%.")
    offer = Offer(
        shop_id=shop.id,
        product_id=int(product_id) if product_id else None,
        title=title.strip()[:120],
        discount_percent=discount_percent,
        start_date=_parse_date(start_date),
        end_date=_parse_date(end_date),
        is_active=True,
    )
    db.session.add(offer)
    db.session.commit()
    return offer


def toggle_offer(offer):
    offer.is_active = not offer.is_active
    db.session.commit()
    return offer


def shop_offers(shop_id):
    return (Offer.query.filter_by(shop_id=shop_id)
            .order_by(Offer.created_at.desc()).all())


def live_offers_for_shop(shop_id):
    """Offers a customer should see on this shop right now."""
    return [o for o in shop_offers(shop_id) if o.is_live]


def _live_offers_by_shop():
    """All running offers grouped by shop. Every price on a page needs this,
    so it is read once per request."""
    if has_request_context() and "live_offers" in g:
        return g.live_offers
    grouped = {}
    with db.session.no_autoflush:
        for offer in Offer.query.filter_by(is_active=True).all():
            if offer.is_live:
                grouped.setdefault(offer.shop_id, []).append(offer)
    if has_request_context():
        g.live_offers = grouped
    return grouped


def best_live_offer(product):
    """Highest running discount covering a product, or None. Covers offers on
    the product itself and shop-wide ones (no product set)."""
    candidates = [o for o in _live_offers_by_shop().get(product.shop_id, [])
                  if o.product_id in (None, product.id)]
    return max(candidates, key=lambda o: o.discount_percent) if candidates else None


def live_offers(shop_ids=None, limit=12):
    """Offers running today at approved shops, biggest saving first."""
    from app.constants import ProductStatus
    offers = [o for group in _live_offers_by_shop().values() for o in group
              if o.shop.is_verified and (shop_ids is None or o.shop_id in shop_ids)
              and (o.product is None or o.product.status == ProductStatus.ACTIVE)]
    offers.sort(key=lambda o: -o.discount_percent)
    return offers[:limit]
