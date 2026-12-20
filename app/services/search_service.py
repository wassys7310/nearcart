"""Finding shops, products and services (doc #57, #70).

Matching works on the words query_service.parse() returns. Every word has to
appear somewhere in the listing, in any order, and a word also matches its
synonyms. A dedicated search engine can replace this module later without
touching the controllers.
"""
from sqlalchemy import or_, and_

from app.constants import VerificationStatus, ProductStatus
from app.models.category import Category
from app.models.product import Product
from app.models.service import Service
from app.models.shop import Shop, BusinessOffering
from app.services import query_service
from app.services.location_service import haversine_km, bounding_box

SORTS = {
    "match": "Best match",
    "price_low": "Lowest price",
    "nearest": "Nearest",
    "rating": "Highest rated",
    "freshest": "Freshest stock",
}


def _like(term, columns):
    return or_(*[col.ilike(f"%{word}%") for word in query_service.expand(term) for col in columns])


def _all_terms(terms, columns):
    return and_(*[_like(term, columns) for term in terms])


def _as_terms(query):
    """Accepts a parsed word list or plain text."""
    if not query:
        return []
    return query_service.parse(query)["terms"] if isinstance(query, str) else list(query)


def _with_distance(items, shop_of, lat, lon, radius_km):
    """Sets .distance_km and drops anything outside the radius."""
    kept = []
    for item in items:
        shop = shop_of(item)
        distance = haversine_km(lat, lon, shop.latitude, shop.longitude) if lat is not None else None
        if distance is not None and radius_km and distance > radius_km:
            continue
        item.distance_km = distance
        kept.append(item)
    return kept


def by_distance(item):
    return item.distance_km if item.distance_km is not None else 1e9


def nearby_shops(lat, lon, radius_km=5.0, category_type=None, query=None, limit=100,
                 category_id=None, locality=None, open_now=False):
    """Approved shops within the radius, nearest first."""
    q = (Shop.query.join(Category, Shop.category_id == Category.id)
         .filter(Shop.verification_status == VerificationStatus.APPROVED))
    if lat is not None and lon is not None:
        lat_min, lat_max, lon_min, lon_max = bounding_box(lat, lon, radius_km)
        q = q.filter(Shop.latitude.between(lat_min, lat_max), Shop.longitude.between(lon_min, lon_max))
    if category_type:
        q = q.filter(Category.type == category_type)
    if category_id:
        q = q.filter(or_(Shop.category_id == category_id, Shop.subcategory_id == category_id))
    if locality:
        q = q.filter(Shop.locality == locality)
    terms = _as_terms(query)
    if terms:
        columns = [Shop.name, Shop.description, Category.name]
        q = q.filter(and_(*[or_(_like(term, columns),
                                Shop.offerings.any(_like(term, [BusinessOffering.name])))
                            for term in terms]))
    shops = _with_distance(q.limit(500).all(), lambda s: s, lat, lon, radius_km)
    if open_now:
        shops = [s for s in shops if s.is_open_now]
    shops.sort(key=by_distance)
    return shops[:limit]


def _product_query():
    return (Product.query.join(Shop, Product.shop_id == Shop.id)
            .outerjoin(Category, Product.category_id == Category.id)
            .filter(Product.status == ProductStatus.ACTIVE)
            .filter(Shop.verification_status == VerificationStatus.APPROVED))


_PRODUCT_COLUMNS = [Product.name, Product.brand, Product.model, Product.specifications,
                    Product.description, Category.name]


def search_products(query, lat=None, lon=None, radius_km=5.0, sort="nearest", limit=100,
                    price_min=None, price_max=None, min_rating=None, in_stock=False,
                    open_now=False, locality=None, category_id=None):
    """Products across approved shops, filtered and sorted."""
    q = _product_query()
    terms = _as_terms(query)
    if terms:
        q = q.filter(_all_terms(terms, _PRODUCT_COLUMNS))
    elif isinstance(query, str) and query.strip():
        return []       # only filler words: nothing meaningful to match
    if locality:
        q = q.filter(Shop.locality == locality)
    if category_id:
        q = q.filter(Product.category_id == category_id)

    products = _with_distance(q.limit(500).all(), lambda p: p.shop, lat, lon, radius_km)
    # Prices include offers and ratings are averages, so these are applied here.
    products = [p for p in products if _passes(p, price_min, price_max, min_rating, in_stock, open_now)]
    sort_products(products, sort)
    return products[:limit]


def _passes(p, price_min, price_max, min_rating, in_stock, open_now):
    price = p.discounted_price
    if price_min is not None and (price is None or price < price_min):
        return False
    if price_max is not None and (price is None or price > price_max):
        return False
    if min_rating and (p.rating_average or p.shop.rating_average or 0) < min_rating:
        return False
    if in_stock and not (p.available_quantity if p.tracks_inventory
                         else p.availability_status == "AVAILABLE"):
        return False
    return not (open_now and not p.shop.is_open_now)


def sort_products(products, sort):
    keys = {
        "price_low": lambda p: p.discounted_price if p.discounted_price is not None else 1e18,
        "price_high": lambda p: -(p.discounted_price or 0),
        "nearest": by_distance,
        "rating": lambda p: -(p.rating_average or p.shop.rating_average or 0),
        "units": lambda p: -(p.available_quantity or 0),
        "freshest": lambda p: -(p.stock_updated_at.timestamp() if p.stock_updated_at else 0),
        "pickup": lambda p: getattr(p, "pickup_minutes", None) or 1e9,
        "match": lambda p: -p.match["score"] if getattr(p, "match", None) else 0,
    }
    products.sort(key=keys.get(sort, by_distance))
    return products


def similar_products(terms, lat=None, lon=None, radius_km=5.0, limit=6):
    """Listings sharing at least one search word, most words first. Offered
    as alternatives when nothing matches everything."""
    if not terms:
        return []
    found = _product_query().filter(or_(*[_like(t, _PRODUCT_COLUMNS) for t in terms])).limit(300).all()
    found = _with_distance(found, lambda p: p.shop, lat, lon, radius_km)

    def hits(p):
        text = " ".join(filter(None, [p.name, p.brand, p.model, p.specifications, p.description,
                                      p.category.name if p.category else ""])).lower()
        return sum(any(word in text for word in query_service.expand(t)) for t in terms)

    found.sort(key=lambda p: (-hits(p), by_distance(p)))
    return found[:limit]


def compare_product(name, lat=None, lon=None, radius_km=10.0):
    """The same or a similar product across several shops, cheapest first."""
    return search_products(name, lat=lat, lon=lon, radius_km=radius_km, sort="price_low")


def search_services(query, lat=None, lon=None, radius_km=5.0, limit=100, locality=None,
                    open_now=False, price_max=None):
    """Also matches the shop's category, so "mechanic near me" finds "Puncture
    Repair" at a shop listed as Mechanic (doc #57)."""
    q = (Service.query.join(Shop, Service.shop_id == Shop.id)
         .outerjoin(Category, Shop.category_id == Category.id)
         .filter(Shop.verification_status == VerificationStatus.APPROVED))
    terms = _as_terms(query)
    if terms:
        q = q.filter(_all_terms(terms, [Service.name, Service.description, Category.name, Shop.name]))
    elif isinstance(query, str) and query.strip():
        return []
    if locality:
        q = q.filter(Shop.locality == locality)
    services = _with_distance(q.limit(500).all(), lambda s: s.shop, lat, lon, radius_km)
    if open_now:
        services = [s for s in services if s.shop.is_open_now]
    if price_max is not None:
        services = [s for s in services if s.price is not None and s.price <= price_max]
    services.sort(key=by_distance)
    return services[:limit]
