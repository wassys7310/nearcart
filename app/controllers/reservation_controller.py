from flask import Blueprint, render_template, request, redirect, url_for, flash, abort
from flask_login import login_required, current_user

from app.extensions import db
from app.constants import Role, ReservationStatus, FulfilmentType, ReportType
from app.models.shop import Shop
from app.models.product import Product
from app.models.reservation import Reservation
from app.models.report import Report
from app.services import (reservation_service, delivery_service, trending_service,
                          travel_service, preference_service)
from app.services.location_service import haversine_km
from app.controllers.helpers import role_required, customer_location

reservation_bp = Blueprint("reservation", __name__, url_prefix="/reservation")


@reservation_bp.route("/create", methods=["POST"])
@login_required
@role_required(Role.CUSTOMER)
def create():
    f = request.form
    shop = Shop.query.get_or_404(f.get("shop_id"))
    product = Product.query.get_or_404(f["product_id"]) if f.get("product_id") else None
    quantity = f.get("quantity", 1, type=int) or 1

    fallback = (url_for("product.product_detail", product_id=product.id) if product
                else url_for("product.shop_profile", shop_id=shop.id))

    if quantity < 1:
        flash("Enter a valid quantity.", "error")
        return redirect(fallback)

    try:
        reservation = reservation_service.create_reservation(
            current_user, shop, product=product,
            quantity=quantity, note=f.get("note", "").strip() or None,
            payment_method=f.get("payment_method"),
        )
    except reservation_service.NotReservable as e:
        flash(str(e), "error")
        return redirect(fallback)
    except reservation_service.InsufficientStock as e:
        flash(f"Only {e.available} left in stock. Choose a smaller quantity and try again.", "error")
        return redirect(fallback)

    trending_service.log_event(shop.id, "RESERVE", product_id=product.id if product else None)
    flash("Reservation requested. The shop will confirm shortly.", "success")
    return redirect(url_for("reservation.detail", reservation_id=reservation.id))


@reservation_bp.route("/<int:reservation_id>")
@login_required
def detail(reservation_id):
    reservation = Reservation.query.get_or_404(reservation_id)
    if not current_user.is_admin and reservation.customer_id != current_user.id:
        abort(403)
    # Show the pickup QR once ready (spec P2 #20). The QR encodes the token
    # the shopkeeper scan verifies; it's only rendered to the owning customer.
    qr = None
    if reservation.status == "READY" and reservation.pickup_token:
        from app.services.qr_service import qr_svg
        qr = qr_svg(reservation.pickup_token)
    shop = reservation.shop
    lat, lon = customer_location()
    distance = haversine_km(lat, lon, shop.latitude, shop.longitude)
    return render_template("customer/reservation_detail.html", reservation=reservation, pickup_qr=qr,
                           routes=travel_service.routes(distance), distance=distance,
                           directions_url=travel_service.directions_url(shop, preference_service.travel_mode(current_user)),
                           delivery_fee=delivery_service.BASE_DELIVERY_FEE)


@reservation_bp.route("/<int:reservation_id>/receipt")
@login_required
def receipt(reservation_id):
    reservation = Reservation.query.get_or_404(reservation_id)
    if not current_user.is_admin and reservation.customer_id != current_user.id:
        abort(403)
    if reservation.status != ReservationStatus.FULFILLED:
        flash("The digital receipt is available once this reservation is collected.", "error")
        return redirect(url_for("reservation.detail", reservation_id=reservation.id))
    return render_template("customer/receipt.html", reservation=reservation,
                           report_types=[(t, ReportType.LABELS[t]) for t in ReportType.ORDER_TYPES])


@reservation_bp.route("/<int:reservation_id>/fulfilment", methods=["POST"])
@login_required
@role_required(Role.CUSTOMER)
def choose_fulfilment(reservation_id):
    """Doc #31/#32/#81: pickup is free/default; delivery is optional and
    only offered when the shop has enabled it."""
    reservation = Reservation.query.get_or_404(reservation_id)
    if reservation.customer_id != current_user.id:
        abort(403)
    if reservation.status != ReservationStatus.CONFIRMED and reservation.status != ReservationStatus.READY:
        flash("This reservation is not ready for fulfilment choice yet.", "error")
        return redirect(url_for("reservation.detail", reservation_id=reservation.id))

    choice = request.form.get("choice")
    if choice not in (FulfilmentType.PICKUP, FulfilmentType.DELIVERY):
        abort(400)
    if reservation.delivery:
        flash("Delivery has already been requested for this reservation.", "error")
        return redirect(url_for("reservation.detail", reservation_id=reservation.id))
    if choice == FulfilmentType.DELIVERY and not reservation.shop.delivery_enabled:
        flash("This shop does not support delivery yet.", "error")
        return redirect(url_for("reservation.detail", reservation_id=reservation.id))

    reservation.fulfilment_type = choice
    db.session.commit()

    if choice == FulfilmentType.DELIVERY:
        drop_address = request.form.get("drop_address") or current_user.address or "Customer address"
        delivery_service.request_delivery(reservation, drop_address)
        flash("Delivery requested. A partner will be assigned shortly.", "success")
    else:
        flash("Pickup selected. Visit the shop once it's marked ready.", "success")

    return redirect(url_for("reservation.detail", reservation_id=reservation.id))


@reservation_bp.route("/<int:reservation_id>/report", methods=["POST"])
@login_required
@role_required(Role.CUSTOMER)
def report_problem(reservation_id):
    """A complaint that carries its receipt number, so the shop and the admin
    can find the purchase."""
    reservation = Reservation.query.get_or_404(reservation_id)
    if reservation.customer_id != current_user.id:
        abort(403)
    report_type = request.form.get("report_type")
    if report_type not in ReportType.ORDER_TYPES:
        abort(400)
    description = request.form.get("description", "").strip()
    if not description:
        flash("Please describe what went wrong.", "error")
        return redirect(url_for("reservation.receipt", reservation_id=reservation.id))
    db.session.add(Report(reported_by=current_user.id, shop_id=reservation.shop_id,
                          product_id=reservation.product_id, reservation_id=reservation.id,
                          report_type=report_type, description=description))
    db.session.commit()
    flash("Your complaint was sent with your receipt number. Our team will look into it.", "success")
    return redirect(url_for("reservation.detail", reservation_id=reservation.id))


@reservation_bp.route("/<int:reservation_id>/cancel", methods=["POST"])
@login_required
@role_required(Role.CUSTOMER)
def cancel(reservation_id):
    reservation = Reservation.query.get_or_404(reservation_id)
    if reservation.customer_id != current_user.id:
        abort(403)
    try:
        reservation_service.cancel(reservation)
        flash("Reservation cancelled.", "success")
    except reservation_service.InvalidTransition as e:
        flash(str(e), "error")
    return redirect(url_for("customer.reservations"))
