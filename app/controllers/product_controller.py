from flask import Blueprint, abort, render_template, request, session
from flask_login import current_user, login_required

from app.constants import ProductStatus, ReviewStatus
from app.controllers.helpers import customer_location
from app.models.notification import SavedItem
from app.models.product import Product
from app.models.review import Review
from app.models.service import Service
from app.models.shop import Shop
from app.services import (decision_service, offer_service, online_offer_service, preference_service,
                          query_service, reliability_service, review_service, score_service,
                          search_service, suggestion_service, travel_service, trending_service)
from app.services.location_service import haversine_km, parse_radius_km

product_bp = Blueprint("product", __name__, url_prefix="")


def _visible_shop_or_404(shop):
    """Customers only see approved shops. Its own people and admins can look
    at a shop that is still being checked."""
    staff = current_user.is_admin or current_user.id in (shop.owner_id, shop.business_owner_id)
    if not shop.is_verified and not staff:
        abort(404)
    return staff


def _visit_info(shop):
    """Distance and travel options shared by the shop and product pages."""
    lat, lon = customer_location()
    distance = haversine_km(lat, lon, shop.latitude, shop.longitude)
    mode = preference_service.travel_mode(current_user)
    return {"distance": distance, "routes": travel_service.routes(distance), "travel_mode": mode,
            "directions_url": travel_service.directions_url(shop, mode)}


@product_bp.route("/shop/<int:shop_id>")
@login_required
def shop_profile(shop_id):
    shop = Shop.query.get_or_404(shop_id)
    _visible_shop_or_404(shop)

    # Includes reviews of its products, because they count in the rating too.
    shop_reviews = shop.reviews.filter_by(status=ReviewStatus.ACTIVE).order_by(Review.created_at.desc()).all()
    is_saved = SavedItem.query.filter_by(user_id=current_user.id, item_type="SHOP",
                                         shop_id=shop.id).first() is not None
    if current_user.is_customer:
        trending_service.log_event(shop.id, "VIEW")

    return render_template(
        "shop/profile.html", shop=shop, products=shop.products.filter_by(status=ProductStatus.ACTIVE).all(),
        services=shop.services.all(), offerings=shop.offerings.all(), shop_reviews=shop_reviews,
        is_saved=is_saved, offers=offer_service.live_offers_for_shop(shop.id),
        reliability=reliability_service.shop_reliability(shop),
        can_review=review_service.is_eligible(current_user.id, shop.id),
        already_reviewed=review_service.already_reviewed(current_user.id, shop.id),
        **_visit_info(shop),
    )


@product_bp.route("/product/<int:product_id>")
@login_required
def product_detail(product_id):
    product = Product.query.get_or_404(product_id)
    staff = _visible_shop_or_404(product.shop)
    if product.status != ProductStatus.ACTIVE and not staff:
        abort(404)

    lat, lon = customer_location()
    reviews = product.reviews.filter_by(status=ReviewStatus.ACTIVE).order_by(
        Review.created_at.desc()).all()
    alternatives = [p for p in search_service.compare_product(product.name, lat=lat, lon=lon, radius_km=10.0)
                    if p.id != product.id][:6]
    is_saved = SavedItem.query.filter_by(user_id=current_user.id, item_type="PRODUCT",
                                         product_id=product.id).first() is not None
    if current_user.is_customer:
        trending_service.log_event(product.shop_id, "VIEW", product_id=product.id)
        suggestion_service.remember_view(session, product.id)

    return render_template(
        "product/detail.html", product=product, reviews=reviews, alternatives=alternatives,
        is_saved=is_saved, live_offer=product.live_offer,
        reliability=reliability_service.shop_reliability(product.shop),
        can_review=review_service.is_eligible(current_user.id, product.shop_id, product_id=product.id),
        already_reviewed=review_service.already_reviewed(current_user.id, product.shop_id, product_id=product.id),
        **_visit_info(product.shop),
    )


@product_bp.route("/service/<int:service_id>")
@login_required
def service_detail(service_id):
    service = Service.query.get_or_404(service_id)
    _visible_shop_or_404(service.shop)
    return render_template("product/service_detail.html", service=service, **_visit_info(service.shop))


#: Columns of the shop table: key, heading, and how its sort works.
COMPARE_SORTS = {"match": "Match", "price_low": "Price", "units": "In stock", "nearest": "Distance",
                 "rating": "Rating", "freshest": "Stock checked", "pickup": "Pickup time"}


@product_bp.route("/compare")
@login_required
def compare():
    """Shops side by side, then shops against online, with a suggestion."""
    name = request.args.get("q", "").strip()[:200]
    parsed = query_service.parse(name)
    lat, lon = customer_location(remember=True)
    radius = parse_radius_km(request.args.get("radius"), default=10.0)
    preference = preference_service.for_user(current_user)

    mode = request.args.get("mode")
    if mode not in decision_service.MODES:
        mode = preference.priority if preference and preference.priority else decision_service.DEFAULT_MODE
        picked = None
    else:
        picked = mode
    travel_mode = travel_service.clean_mode(
        request.args.get("travel") or preference_service.travel_mode(current_user))
    sort = request.args.get("sort") if request.args.get("sort") in COMPARE_SORTS else "match"

    products = (search_service.search_products(parsed["terms"], lat=lat, lon=lon, radius_km=radius)
                if parsed["terms"] else [])
    score_service.score_products(products, score_service.weights_for(preference, picked), radius, travel_mode)
    search_service.sort_products(products, sort)
    offers = online_offer_service.offers_for(parsed["terms"])
    local, online = decision_service.build_candidates(products, offers, travel_mode)

    return render_template(
        "product/compare.html", q=name, local_options=local, online_options=online,
        decision=decision_service.decide(local, online, mode), mode=mode, modes=decision_service.MODES,
        travel_mode=travel_mode, travel_modes=travel_service.MODES, sort=sort, sorts=COMPARE_SORTS,
        radius=radius, lat=lat, lon=lon, shows_demo_online=online_offer_service.has_demo_offers(offers),
    )
