from flask import Blueprint, flash, render_template, request, url_for
from flask_login import current_user, login_required

from app.constants import Role, CategoryType
from app.controllers.helpers import (customer_location, go_back, number, role_required,
                                     search_radius)
from app.models.category import Category
from app.services import (insight_service, preference_service, product_request_service,
                          query_service, score_service, search_service)
from app.services.location_service import SEARCH_RADIUS_OPTIONS_KM

search_bp = Blueprint("search", __name__, url_prefix="/search")


def _filters(parsed):
    """Filters picked on the page win over what we read from the sentence."""
    args = request.args
    return {
        "price_min": number(args.get("price_min"), parsed["price_min"], low=0),
        "price_max": number(args.get("price_max"), parsed["price_max"], low=0),
        "min_rating": number(args.get("min_rating"), None, low=0, high=5),
        "in_stock": args.get("in_stock") == "1",
        "open_now": args.get("open_now") == "1" or parsed["open_now"],
        "locality": parsed["locality"],
    }


def _default_sort(parsed):
    if parsed["prefer_low_price"]:
        return "price_low"
    if parsed["prefer_rating"]:
        return "rating"
    return "match"


@search_bp.route("/")
@login_required
def results():
    raw = request.args.get("q", "").strip()[:200]
    parsed = query_service.parse(raw)
    lat, lon = customer_location(remember=True)
    radius = search_radius()
    if parsed["radius_km"] and "radius" not in request.args:
        radius = parsed["radius_km"]
    filters = _filters(parsed)
    sort = request.args.get("sort")
    if sort not in search_service.SORTS:
        sort = _default_sort(parsed)

    preference = preference_service.for_user(current_user)
    weights = score_service.weights_for(preference, "immediate" if parsed["needs_today"] else None)

    products, services, shops = [], [], []
    if raw:
        # "open now" or "near me" alone lists shops; products need real words.
        if parsed["terms"]:
            products = search_service.search_products(
                parsed["terms"], lat=lat, lon=lon, radius_km=radius, **filters)
            services = search_service.search_services(
                parsed["terms"], lat=lat, lon=lon, radius_km=radius, locality=filters["locality"],
                open_now=filters["open_now"], price_max=filters["price_max"])
        shops = search_service.nearby_shops(
            lat, lon, radius_km=radius, query=parsed["terms"], limit=20,
            locality=filters["locality"], open_now=filters["open_now"])
        score_service.score_products(products, weights, radius, preference_service.travel_mode(current_user))
        search_service.sort_products(products, sort)

    similar = []
    if parsed["terms"] and not products and not services:
        similar = search_service.similar_products(parsed["terms"], lat, lon, radius)

    # Counted once per search, not again when someone changes a filter.
    if raw and current_user.is_customer and set(request.args) <= {"q", "lat", "lon"}:
        insight_service.log_search(parsed, products, len(services) + len(shops))

    # Everything on the page that should survive the next click.
    state = {k: v for k, v in {
        "q": raw, "lat": lat, "lon": lon, "sort": request.args.get("sort"),
        "price_min": request.args.get("price_min"), "price_max": request.args.get("price_max"),
        "min_rating": request.args.get("min_rating"), "in_stock": request.args.get("in_stock"),
        "open_now": request.args.get("open_now")}.items() if v}
    wanted = " ".join(parsed["terms"]) and raw
    return render_template(
        "customer/search_results.html", q=raw, parsed=parsed, products=products, services=services,
        shops=shops, similar=similar, sort=sort, sorts=search_service.SORTS, filters=filters,
        lat=lat, lon=lon, radius=radius, radius_options=SEARCH_RADIUS_OPTIONS_KM, state=state,
        radius_extra=state, request_count=product_request_service.request_count(wanted or ""),
        categories=Category.query.filter(Category.type == CategoryType.SHOP,
                                         Category.parent_id.is_(None)).all(),
    )


@search_bp.route("/request-product", methods=["POST"])
@login_required
@role_required(Role.CUSTOMER)
def request_product():
    """Records a customer's request for a product nobody nearby lists yet."""
    f = request.form
    name = f.get("product_name", "").strip()
    back = url_for("search.results", q=name)

    if not name:
        flash("Enter the product you're looking for.", "error")
        return go_back(back)

    lat, lon = customer_location()
    category_id = f.get("category_id", type=int)
    try:
        product_request_service.create_request(
            current_user, name,
            category_id=category_id if category_id and Category.query.get(category_id) else None,
            description=f.get("description", "").strip() or None, lat=lat, lon=lon)
    except product_request_service.DuplicateRequest:
        flash(f'You have already asked for "{name}". We will tell you when a shop adds it.', "info")
        return go_back(back)

    flash(f'Done! Shops near you can now see that you want "{name}". '
          "We will tell you when one adds it.", "success")
    return go_back(back)
