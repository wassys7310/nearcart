from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required

from app.constants import Role, SavedItemType, VerificationStatus
from app.controllers.helpers import (customer_location, go_back, number, role_required,
                                     search_radius)
from app.extensions import db
from app.models.category import Category
from app.models.notification import Notification, SavedItem
from app.models.product import Product
from app.models.reservation import Reservation
from app.models.shop import Shop
from app.services import (notification_service, offer_service, preference_service, score_service,
                          search_service, suggestion_service, travel_service, trending_service)
from app.services.location_service import SEARCH_RADIUS_OPTIONS_KM

customer_bp = Blueprint("customer", __name__, url_prefix="/customer")

@customer_bp.route("/")
@login_required
@role_required(Role.CUSTOMER)
def dashboard():
    lat, lon = customer_location(remember=True)
    radius = search_radius()
    nearby = search_service.nearby_shops(lat, lon, radius_km=radius, limit=6) if lat is not None else []
    approved = Shop.query.filter_by(verification_status=VerificationStatus.APPROVED)
    trending = [s for s in trending_service.trending_shops(limit=8) if s.is_verified][:3]

    return render_template(
        "customer/dashboard.html", nearby=nearby,
        categories=(Category.query.filter(Category.parent_id.is_(None))
                    .order_by(Category.id).limit(12).all()),
        offers=offer_service.live_offers({s.id for s in nearby} if nearby else None, limit=4),
        recommended=suggestion_service.for_customer(
            current_user, session.get("recent_products", []), lat, lon, radius_km=max(radius, 5)),
        trending=trending or approved.order_by(Shop.created_at.desc()).limit(3).all(),
        active_orders=(Reservation.query.filter_by(customer_id=current_user.id)
                       .filter(Reservation.status.in_(["PENDING", "CONFIRMED", "READY"]))
                       .order_by(Reservation.requested_at.desc()).limit(3).all()),
        has_location=lat is not None, radius=radius, radius_options=SEARCH_RADIUS_OPTIONS_KM,
        lat=lat, lon=lon, radius_extra={"lat": lat, "lon": lon} if lat is not None else {},
    )


@customer_bp.route("/explore")
@login_required
@role_required(Role.CUSTOMER)
def explore():
    lat, lon = customer_location(remember=True)
    radius = search_radius()
    category_type = request.args.get("category") or None
    category = Category.query.get(request.args.get("category_id", 0, type=int))
    q = request.args.get("q", "").strip()
    open_now = request.args.get("open_now") == "1"

    shops = search_service.nearby_shops(lat, lon, radius_km=radius, category_type=category_type, query=q,
                                        category_id=category.id if category else None, open_now=open_now)
    state = {k: v for k, v in {"lat": lat, "lon": lon, "category": category_type, "q": q,
                               "category_id": category.id if category else None,
                               "open_now": "1" if open_now else None}.items() if v}
    return render_template("customer/explore.html", shops=shops, lat=lat, lon=lon, category=category_type,
                           chosen_category=category, open_now=open_now, q=q, radius=radius, state=state,
                           radius_options=SEARCH_RADIUS_OPTIONS_KM, radius_extra=state)


@customer_bp.route("/set-location", methods=["POST"])
@login_required
def set_location():
    lat = number(request.form.get("lat"), low=-90, high=90)
    lon = number(request.form.get("lon"), low=-180, high=180)
    if lat is not None and lon is not None:
        session["lat"], session["lon"] = str(lat), str(lon)
    return go_back(url_for("customer.dashboard"))


@customer_bp.route("/saved")
@login_required
@role_required(Role.CUSTOMER)
def saved():
    items = SavedItem.query.filter_by(user_id=current_user.id).order_by(
        SavedItem.created_at.desc()).all()
    return render_template("customer/saved.html", items=items)


@customer_bp.route("/save", methods=["POST"])
@login_required
@role_required(Role.CUSTOMER)
def save_item():
    shop_id = request.form.get("shop_id", type=int)
    product_id = request.form.get("product_id", type=int)
    if request.form.get("item_type") == SavedItemType.PRODUCT:
        item_type, shop_id = SavedItemType.PRODUCT, None
        Product.query.get_or_404(product_id or 0)
    else:
        item_type, product_id = SavedItemType.SHOP, None
        Shop.query.get_or_404(shop_id or 0)

    existing = SavedItem.query.filter_by(user_id=current_user.id, item_type=item_type,
                                         shop_id=shop_id, product_id=product_id).first()
    if existing:
        db.session.delete(existing)
        db.session.commit()
        flash("Removed from your saved list.", "success")
    else:
        db.session.add(SavedItem(user_id=current_user.id, item_type=item_type,
                                 shop_id=shop_id, product_id=product_id))
        db.session.commit()
        if shop_id:
            trending_service.log_event(shop_id, "SAVE")
        flash("Saved.", "success")
    return go_back(url_for("customer.saved"))


@customer_bp.route("/reservations")
@login_required
@role_required(Role.CUSTOMER)
def reservations():
    """Orders: what is on the go, and everything bought before."""
    items = Reservation.query.filter_by(customer_id=current_user.id).order_by(
        Reservation.requested_at.desc()).all()
    collected = [r for r in items if r.status == "FULFILLED"]
    return render_template(
        "customer/reservations.html",
        active=[r for r in items if r.status in ("PENDING", "CONFIRMED", "READY")],
        collected=collected, spent=sum(r.total_price or 0 for r in collected),
        ended=[r for r in items if r.status in ("CANCELLED", "REJECTED", "EXPIRED")])


@customer_bp.route("/notifications")
@login_required
def notifications():
    items = Notification.query.filter_by(user_id=current_user.id).order_by(
        Notification.created_at.desc()).limit(50).all()
    fresh = {n.id for n in items if not n.is_read}
    notification_service.mark_all_read(current_user.id)
    return render_template("customer/notifications.html", notifications=items, fresh=fresh)


@customer_bp.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        if not name:
            flash("Your name can't be empty.", "error")
            return redirect(url_for("customer.profile"))
        current_user.name = name[:120]
        current_user.address = request.form.get("address", "").strip()[:255] or None
        db.session.commit()
        flash("Your details were saved.", "success")
        return redirect(url_for("customer.profile"))
    return render_template("customer/profile.html")


@customer_bp.route("/preferences", methods=["GET", "POST"])
@login_required
@role_required(Role.CUSTOMER)
def preferences():
    """What matters most to this customer when shops are ranked."""
    if request.method == "POST":
        f = request.form
        weights = None
        if f.get("customise") == "1":
            weights = score_service.clean_weights(f)
            if not weights:
                flash("At least one slider has to be above zero.", "error")
                return redirect(url_for("customer.preferences"))
        preference_service.save(current_user, f.get("priority"), f.get("travel_mode"), weights)
        flash("Saved. Search results now follow your choices.", "success")
        return redirect(url_for("customer.preferences"))

    preference = preference_service.for_user(current_user)
    return render_template(
        "customer/preferences.html", preference=preference,
        weights=score_service.weights_for(preference), factors=score_service.FACTORS,
        max_weight=score_service.MAX_WEIGHT,
        priorities={k: label for k, (label, _) in score_service.PRIORITIES.items()},
        travel_modes=travel_service.MODES, travel_mode=preference_service.travel_mode(current_user))
