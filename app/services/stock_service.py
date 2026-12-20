"""The one place a product's physical stock count changes.

Every change writes a StockMovement, so the history always explains the
current number. Callers own the commit.
"""
from datetime import datetime, timezone, timedelta

from sqlalchemy import func

from app.extensions import db
from app.constants import (AvailabilityStatus, ProductStatus, StockMovementType,
                           ReservationStatus)
from app.models.product import Product
from app.models.reservation import Reservation
from app.models.stock_movement import StockMovement
from app.services import audit_service


class StockError(ValueError):
    """The change can't be made; the message is safe to show."""


def set_stock(product, new_stock, source, note=None, reservation=None):
    """Sets the count, refreshes the freshness clock and records the change."""
    new_stock = int(new_stock)
    reserved = product.reserved_quantity or 0
    if new_stock < 0:
        raise StockError("Stock can't go below zero.")
    if new_stock < reserved:
        raise StockError(f"Stock can't be lower than the {reserved} kept aside for reservations.")

    was_tracked = product.tracks_inventory
    change = new_stock - (product.stock_quantity or 0)
    product.inventory_enabled = True
    product.stock_quantity = new_stock
    product.stock_updated_at = datetime.now(timezone.utc)
    product.stock_update_source = source
    product.availability_status = (AvailabilityStatus.AVAILABLE if new_stock > 0
                                   else AvailabilityStatus.UNAVAILABLE)
    # Confirming an unchanged count still refreshes the badge, but is not a
    # stock movement.
    if change or not was_tracked:
        db.session.flush()
        db.session.add(StockMovement(
            product_id=product.id, shop_id=product.shop_id, change=change,
            stock_after=new_stock,
            source=source if was_tracked else StockMovementType.OPENING,
            note=(note or "").strip()[:160] or None,
            user_id=audit_service.actor_id(),
            reservation_id=reservation.id if reservation else None))
    return change


def adjust_stock(product, change, source, note=None, reservation=None):
    return set_stock(product, (product.stock_quantity or 0) + int(change), source,
                     note=note, reservation=reservation)


def history(shop_id, product_id=None, limit=100):
    q = StockMovement.query.filter_by(shop_id=shop_id)
    if product_id:
        q = q.filter_by(product_id=product_id)
    return q.order_by(StockMovement.created_at.desc(), StockMovement.id.desc()).limit(limit).all()


#: Restocking advice looks at this many past days and aims to cover this many.
LOOKBACK_DAYS = 30
COVER_DAYS = 14


def restock_suggestions(shop, limit=8):
    """Products worth refilling, with the figures behind each suggestion.

    Plain arithmetic on recorded collections, not a forecast: keep enough for
    two weeks at the recent pace, and never less than twice the alert level.
    """
    since = datetime.now(timezone.utc) - timedelta(days=LOOKBACK_DAYS)
    sold = dict(
        db.session.query(Reservation.product_id, func.sum(Reservation.quantity))
        .filter(Reservation.shop_id == shop.id,
                Reservation.status == ReservationStatus.FULFILLED,
                Reservation.completed_at >= since,
                Reservation.product_id.isnot(None))
        .group_by(Reservation.product_id).all())

    out = []
    for product in shop.products.filter(Product.status == ProductStatus.ACTIVE).all():
        if not product.tracks_inventory:
            continue
        available = product.available_quantity
        recent = int(sold.get(product.id) or 0)
        threshold = product.low_stock_threshold if product.low_stock_threshold is not None else 3
        target = max(threshold * 2, -(-recent * COVER_DAYS // LOOKBACK_DAYS), 1)
        if available >= target:
            continue
        out.append({"product": product, "available": available, "sold": recent,
                    "suggested": target - available})
    out.sort(key=lambda r: (r["available"] > 0, -r["sold"], r["available"]))
    return out[:limit]
