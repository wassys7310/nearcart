"""Reservation state-machine transitions (doc #23/#30/#64). Every mutation
goes through here so a client can never push an arbitrary status."""
from datetime import datetime, timezone, timedelta

from app.extensions import db
from app.constants import (ReservationStatus, NotificationType, PaymentMethod, PaymentStatus,
                           FulfilmentType, ProductStatus, StockMovementType, DeliveryStatus)
from app.models.reservation import Reservation, RESERVATION_HOLD_MINUTES
from app.models.product import Product
from app.models.notification import Notification
from app.services import recommendation_service, stock_service, audit_service


class InvalidTransition(Exception):
    pass


class NotReservable(Exception):
    """The item can't be reserved right now; the message is safe to show."""


class InsufficientStock(Exception):
    """Raised when a reservation would exceed a product's tracked available
    quantity. Callers must show this to the customer, never silently clamp
    the requested quantity."""
    def __init__(self, available):
        self.available = available
        super().__init__(f"Only {available} left in stock.")


def _lock_product_for_update(product_id):
    """Row-level lock so two concurrent reservations against the last unit
    of stock can't both pass the availability check (spec: "Reservation
    must be atomic... never allow both to succeed"). SQLite (this
    prototype's DB) serializes writers, so this degrades gracefully there
    too, but the code is written for a real row lock on Postgres/MySQL."""
    return Product.query.filter_by(id=product_id).with_for_update().first()


def create_reservation(customer, shop, product=None, quantity=1, note=None, payment_method=None):
    if payment_method not in PaymentMethod.ALL:
        payment_method = PaymentMethod.PAY_AT_SHOP
    quantity = max(1, int(quantity or 1))
    if not shop.is_verified:
        raise NotReservable("This shop is not taking reservations right now.")
    if product and (product.shop_id != shop.id or product.status != ProductStatus.ACTIVE
                    or (not product.tracks_inventory and not product.is_in_stock)):
        raise NotReservable("This item is not available right now.")

    if product and product.id:
        locked_product = _lock_product_for_update(product.id)
        if locked_product and locked_product.tracks_inventory:
            available = locked_product.available_quantity or 0
            if quantity > available:
                db.session.rollback()
                raise InsufficientStock(available)
            locked_product.reserved_quantity = (locked_product.reserved_quantity or 0) + quantity
            product = locked_product

    reservation = Reservation(
        customer_id=customer.id,
        shop_id=shop.id,
        product_id=product.id if product else None,
        quantity=quantity,
        note=note,
        status=ReservationStatus.PENDING,
        unit_price_snapshot=product.discounted_price if product else None,
        payment_method=payment_method,
        # The demo online flow "pays" immediately on request; pay-at-shop
        # payment status stays PENDING until the customer actually collects.
        payment_status=(
            PaymentStatus.PAID_DEMO if payment_method == PaymentMethod.PAY_ONLINE_DEMO
            else PaymentStatus.PENDING
        ),
        # A shop that never responds to a pending request shouldn't sit
        # forever — pending requests auto-expire after 24h. The real,
        # customer-visible pickup countdown only starts once confirmed
        # (see confirm() below), overwriting this value.
        expires_at=datetime.now(timezone.utc) + timedelta(hours=24),
    )
    db.session.add(reservation)
    db.session.commit()

    from app.services.notification_service import notify
    notify(shop.owner_id, NotificationType.RESERVATION_REQUESTED,
           "New reservation request",
           f"{customer.name} requested {product.name if product else 'an item'}",
           link=f"/shopkeeper/reservations")
    return reservation


def _transition(reservation, new_status):
    if not reservation.can_transition_to(new_status):
        raise InvalidTransition(f"This reservation is already {reservation.status.lower()}, "
                                f"so it can't be changed to {new_status.lower()}.")
    reservation.status = new_status


def _release_reserved_stock(reservation):
    """Gives tracked stock back to the shop's available pool. Called on
    every path that ends a reservation without a sale: reject, cancel,
    expire (spec: "When reservation expires: units are released")."""
    if not reservation.product_id:
        return
    product = _lock_product_for_update(reservation.product_id)
    if product and product.tracks_inventory:
        product.reserved_quantity = max(0, (product.reserved_quantity or 0) - (reservation.quantity or 1))


def expire_overdue():
    """Ends every reservation past its deadline and frees the stock it held.

    There is no background worker in this prototype, so this runs before each
    page is served (see app/__init__.py). Stock held for someone who never
    came back is then free for the next customer, whichever page they open.
    The stored expires_at decides; the browser countdown is only a display."""
    overdue = (Reservation.query
               .filter(Reservation.status.in_([ReservationStatus.PENDING,
                                               ReservationStatus.CONFIRMED,
                                               ReservationStatus.READY]),
                       Reservation.expires_at.isnot(None),
                       Reservation.expires_at <= datetime.now(timezone.utc),
                       # The hold is a pickup deadline, so it stops mattering
                       # once a delivery is under way.
                       ~Reservation.delivery.has())
               .limit(100).all())
    for reservation in overdue:
        waiting = reservation.status == ReservationStatus.PENDING
        reservation.status = ReservationStatus.EXPIRED
        _release_reserved_stock(reservation)
        audit_service.record("RESERVATION_EXPIRED", f"Reservation #{reservation.id}",
                             shop_id=reservation.shop_id, by_system=True)
        db.session.add(Notification(
            user_id=reservation.customer_id, type=NotificationType.RESERVATION_REJECTED,
            title="Reservation expired",
            message=(f"{reservation.shop.name} did not answer in time." if waiting else
                     f"The pickup time at {reservation.shop.name} has ended."),
            link=f"/reservation/{reservation.id}"))
    if overdue:
        db.session.commit()
    return len(overdue)


def confirm(reservation):
    _transition(reservation, ReservationStatus.CONFIRMED)
    now = datetime.now(timezone.utc)
    reservation.confirmed_at = now
    reservation.expires_at = now + timedelta(minutes=RESERVATION_HOLD_MINUTES)
    _audit(reservation, "RESERVATION_CONFIRMED")
    db.session.commit()
    from app.services.notification_service import notify
    notify(reservation.customer_id, NotificationType.RESERVATION_CONFIRMED,
           "Reservation confirmed",
           f"Your reservation at {reservation.shop.name} was confirmed. "
           f"Pick it up within {RESERVATION_HOLD_MINUTES} minutes.",
           link=f"/customer/reservations")
    return reservation


def reject(reservation, reason=None):
    _transition(reservation, ReservationStatus.REJECTED)
    reservation.rejection_reason = reason
    _release_reserved_stock(reservation)
    _audit(reservation, "RESERVATION_REJECTED")
    db.session.commit()
    from app.services.notification_service import notify
    notify(reservation.customer_id, NotificationType.RESERVATION_REJECTED,
           "Reservation could not be confirmed",
           f"{reservation.shop.name} could not confirm this item.",
           link=f"/customer/reservations")
    return reservation


def mark_ready(reservation):
    _transition(reservation, ReservationStatus.READY)
    reservation.ready_at = datetime.now(timezone.utc)
    # Generate the single-use pickup token now that the item is ready
    # (spec P2 #20). secrets.token_urlsafe gives an unguessable value; the
    # unique DB column plus pickup_token_used guarantees no reuse.
    if not reservation.pickup_token:
        import secrets
        reservation.pickup_token = secrets.token_urlsafe(24)
        reservation.pickup_code = f"{secrets.randbelow(10**6):06d}"
        reservation.pickup_token_used = False
    _audit(reservation, "RESERVATION_READY")
    db.session.commit()
    from app.services.notification_service import notify
    notify(reservation.customer_id, NotificationType.ORDER_READY,
           "Your order is ready",
           f"Your item at {reservation.shop.name} is ready. Show your pickup QR at the shop.",
           link=f"/customer/reservations")
    return reservation


class InvalidPickupToken(Exception):
    """Raised when a scanned/entered pickup token is unknown, already used,
    or belongs to a reservation not in READY state."""


def collect_by_token(shop, token):
    """Shopkeeper-side QR verification + collection (spec P2 #20).

    Verifies the token belongs to one of THIS shop's READY reservations and
    hasn't been used, then completes the reservation. Rejects reused tokens
    and tokens for other shops so a QR can never be replayed or cross-used.
    """
    token = (token or "").strip()
    if not token:
        raise InvalidPickupToken("No pickup code provided.")
    reservation = Reservation.query.filter_by(pickup_token=token).first()
    if not reservation and token.isdigit():
        # The six-digit code is short, so it only ever matches this shop's
        # own orders that are waiting for pickup.
        reservation = Reservation.query.filter_by(
            pickup_code=token, shop_id=shop.id, status=ReservationStatus.READY).first()
    if not reservation or reservation.shop_id != shop.id:
        raise InvalidPickupToken("This pickup code is not valid for your shop.")
    if reservation.pickup_token_used:
        raise InvalidPickupToken("This pickup code has already been used.")
    if reservation.status != ReservationStatus.READY:
        raise InvalidPickupToken(f"This reservation is {reservation.status.lower()}, not ready for pickup.")
    if reservation.delivery:
        raise InvalidPickupToken("This order is being delivered, so it can't be collected here.")
    reservation.pickup_token_used = True
    reservation.fulfilment_type = FulfilmentType.PICKUP
    complete(reservation, source=StockMovementType.QR_COLLECTION)
    return reservation


def _generate_receipt_number(reservation):
    return f"NC-{reservation.id:06d}"


def _convert_reserved_to_sold(reservation, source):
    """On collection, reserved stock is realised as a sale: both
    stock_quantity and reserved_quantity drop together (spec: "When order
    is collected: reserved quantity is converted into sold quantity")."""
    if not reservation.product_id:
        return
    product = _lock_product_for_update(reservation.product_id)
    if product and product.tracks_inventory:
        qty = reservation.quantity or 1
        product.reserved_quantity = max(0, (product.reserved_quantity or 0) - qty)
        stock_service.adjust_stock(product, -min(qty, product.stock_quantity or 0), source,
                                   note=f"Reservation #{reservation.id}", reservation=reservation)


def _audit(reservation, action):
    item = reservation.product.name if reservation.product else "item"
    audit_service.record(action, f"#{reservation.id}: {reservation.quantity} x {item}",
                         shop_id=reservation.shop_id)


def complete(reservation, source=StockMovementType.PLATFORM_SALE):
    _transition(reservation, ReservationStatus.FULFILLED)
    reservation.completed_at = datetime.now(timezone.utc)
    reservation.receipt_number = _generate_receipt_number(reservation)
    if reservation.payment_method == PaymentMethod.PAY_AT_SHOP:
        reservation.payment_status = PaymentStatus.PAID_DEMO
    _convert_reserved_to_sold(reservation, source)
    _audit(reservation, "RESERVATION_COLLECTED")
    db.session.commit()
    recommendation_service.prompt_eligible(reservation)
    return reservation


def cancel(reservation):
    delivery = reservation.delivery
    if delivery and not delivery.can_transition_to(DeliveryStatus.CANCELLED):
        raise InvalidTransition("Your order is already on its way, so it can't be cancelled.")
    _transition(reservation, ReservationStatus.CANCELLED)
    if delivery:
        delivery.status = DeliveryStatus.CANCELLED
    _release_reserved_stock(reservation)
    _audit(reservation, "RESERVATION_CANCELLED")
    db.session.commit()
    return reservation
