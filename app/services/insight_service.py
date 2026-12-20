"""Market intelligence from recorded activity (presentation slides 24, 29-31).

Everything here is a count or a sum of rows that exist. Search figures come
from SearchLog, which never stores who searched.
"""
from datetime import datetime, timezone, timedelta
from statistics import median

from sqlalchemy import func

from app.constants import ProductStatus, ReservationStatus, VerificationStatus
from app.extensions import db
from app.models.audit_log import AuditLog
from app.models.category import Category
from app.models.notification import ActivityEvent
from app.models.price_history import PriceHistory
from app.models.product import Product
from app.models.reservation import Reservation
from app.models.search_log import SearchLog
from app.models.shop import Shop
from app.models.stock_movement import StockMovement
from app.models.user import User

#: A price this far from the usual one for the same product is worth a look.
PRICE_ALERT_PERCENT = 40

ACTIVE_RESERVATIONS = [ReservationStatus.PENDING, ReservationStatus.CONFIRMED, ReservationStatus.READY]


def _since(days):
    return datetime.now(timezone.utc) - timedelta(days=days)


def start_of_today():
    """Midnight on the local clock, as UTC like the stored timestamps."""
    midnight = datetime.now().astimezone().replace(hour=0, minute=0, second=0, microsecond=0)
    return midnight.astimezone(timezone.utc)


# ---------------------------------------------------------------- SEARCHES

def log_search(parsed, products, other_results=0):
    """Keeps the words of a search, never the person."""
    term = " ".join(parsed["terms"])[:120]
    # A phone number or email typed here by mistake must not be kept.
    if not term or "@" in term or any(t.isdigit() and len(t) >= 7 for t in parsed["terms"]):
        return
    db.session.add(SearchLog(
        term=term, category_name=parsed["category"],
        result_count=len(products) + other_results,
        in_stock_count=sum(1 for p in products if p.is_in_stock) + other_results))
    db.session.commit()


def top_searches(days=30, limit=15):
    previous = dict(db.session.query(SearchLog.term, func.count(SearchLog.id))
                    .filter(SearchLog.created_at >= _since(days * 2),
                            SearchLog.created_at < _since(days))
                    .group_by(SearchLog.term).all())
    rows = (db.session.query(SearchLog.term, func.count(SearchLog.id),
                             func.max(SearchLog.created_at), func.avg(SearchLog.in_stock_count))
            .filter(SearchLog.created_at >= _since(days))
            .group_by(SearchLog.term).order_by(func.count(SearchLog.id).desc()).limit(limit).all())
    return [{"term": term, "count": count, "last": last, "in_stock": round(float(stock or 0), 1),
             "previous": previous.get(term, 0)} for term, count, last, stock in rows]


def search_gaps(days=30, limit=10):
    """Searched for, but at least half the time nothing was in stock."""
    missed = func.sum(db.case((SearchLog.in_stock_count == 0, 1), else_=0))
    rows = (db.session.query(SearchLog.term, func.count(SearchLog.id), missed)
            .filter(SearchLog.created_at >= _since(days))
            .group_by(SearchLog.term).having(missed * 2 >= func.count(SearchLog.id))
            .order_by(missed.desc()).limit(limit).all())
    return [{"term": term, "count": count, "missed": int(miss)} for term, count, miss in rows]


def popular_categories(days=30, limit=6):
    rows = (db.session.query(Category.name, func.count(ActivityEvent.id))
            .join(Shop, Shop.category_id == Category.id)
            .join(ActivityEvent, ActivityEvent.shop_id == Shop.id)
            .filter(ActivityEvent.created_at >= _since(days))
            .group_by(Category.name).order_by(func.count(ActivityEvent.id).desc()).limit(limit).all())
    return [{"name": name, "count": count} for name, count in rows]


def daily_activity(days=14):
    """Searches, reservations and collections for each of the last days."""
    first = start_of_today() - timedelta(days=days - 1)
    out = [{"day": (datetime.now() - timedelta(days=days - 1 - i)).strftime("%d %b"),
            "searches": 0, "reservations": 0, "collected": 0} for i in range(days)]
    for key, column in (("searches", SearchLog.created_at), ("reservations", Reservation.requested_at),
                        ("collected", Reservation.completed_at)):
        for (when,) in db.session.query(column).filter(column >= first):
            index = int((when.replace(tzinfo=timezone.utc) - first).total_seconds() // 86400)
            if 0 <= index < days:
                out[index][key] += 1
    return out


# ---------------------------------------------------------------- PRICES

def price_trends(days=90, limit=10):
    """Average recorded change per product name."""
    rows = PriceHistory.query.filter(PriceHistory.changed_at >= _since(days),
                                     PriceHistory.old_price > 0).all()
    grouped = {}
    for row in rows:
        if row.product:
            grouped.setdefault(row.product.name, []).append(row.change_percent)
    out = [{"name": name, "changes": len(values), "average": round(sum(values) / len(values), 1)}
           for name, values in grouped.items()]
    out.sort(key=lambda r: -abs(r["average"]))
    return out[:limit]


def unusual_prices():
    """Listings priced far from the middle price of the same product at other
    shops. A prompt to check, never an accusation. Needs three shops."""
    groups = {}
    for p in (Product.query.join(Shop, Product.shop_id == Shop.id)
              .filter(Product.status == ProductStatus.ACTIVE, Product.price > 0,
                      Shop.verification_status == VerificationStatus.APPROVED)):
        groups.setdefault(" ".join(p.name.lower().split()), []).append(p)
    out = []
    for listings in groups.values():
        if len({p.shop_id for p in listings}) < 3:
            continue
        usual = median(p.price for p in listings)
        for p in listings:
            percent = round((p.price - usual) / usual * 100)
            if abs(percent) >= PRICE_ALERT_PERCENT:
                out.append({"product": p, "usual": usual, "percent": percent})
    out.sort(key=lambda r: -abs(r["percent"]))
    return out


# ---------------------------------------------------------------- SHOPS

def _active_products(shop):
    return shop.products.filter(Product.status == ProductStatus.ACTIVE).all()


def shop_today(shop):
    """Today at a glance for the shopkeeper's home page."""
    today = start_of_today()
    active = _active_products(shop)
    reservations = Reservation.query.filter_by(shop_id=shop.id)
    collected = reservations.filter(Reservation.status == ReservationStatus.FULFILLED,
                                    Reservation.completed_at >= today).all()
    return {
        "products": len(active),
        "units": sum(p.available_quantity or 0 for p in active),
        "low_stock": [p for p in active if p.is_low_stock],
        "out_of_stock": [p for p in active if p.tracks_inventory and not p.available_quantity],
        "orders": reservations.filter(Reservation.requested_at >= today).count(),
        "collected": len(collected),
        "sales": sum(r.total_price or 0 for r in collected),
        "active": reservations.filter(Reservation.status.in_(ACTIVE_RESERVATIONS)).count(),
        "views": ActivityEvent.query.filter(ActivityEvent.shop_id == shop.id,
                                            ActivityEvent.event_type == "VIEW",
                                            ActivityEvent.created_at >= today).count(),
        "stock_updates": StockMovement.query.filter(StockMovement.shop_id == shop.id,
                                                    StockMovement.user_id.isnot(None),
                                                    StockMovement.created_at >= today).count(),
    }


def branch_summary(shop, days=30):
    """One row of the business owner's branch comparison."""
    active = _active_products(shop)
    collected = (Reservation.query.filter_by(shop_id=shop.id, status=ReservationStatus.FULFILLED)
                 .filter(Reservation.completed_at >= _since(days)).all())
    sold = {}
    for r in collected:
        if r.product:
            sold[r.product.name] = sold.get(r.product.name, 0) + (r.quantity or 1)
    minutes = [(r.completed_at - r.requested_at).total_seconds() / 60
               for r in collected if r.completed_at and r.requested_at]
    return {
        "shop": shop,
        "sales": sum(r.total_price or 0 for r in collected),
        "orders": len(collected),
        "units": sum(p.available_quantity or 0 for p in active),
        "products": len(active),
        "low_stock": sum(1 for p in active if p.is_low_stock
                         or (p.tracks_inventory and not p.available_quantity)),
        "active": Reservation.query.filter(Reservation.shop_id == shop.id,
                                           Reservation.status.in_(ACTIVE_RESERVATIONS)).count(),
        "top_product": max(sold, key=sold.get) if sold else None,
        "sold": sold,
        "fulfilment_minutes": round(sum(minutes) / len(minutes)) if minutes else None,
        "rating": shop.rating_average,
    }


def staff_activity(shop_ids, days=7, limit=20):
    """Stock updates and reservation actions per person and branch."""
    if not shop_ids:
        return []
    people = {}
    for model, user_column, key in ((StockMovement, StockMovement.user_id, "stock"),
                                    (AuditLog, AuditLog.actor_id, "reservations")):
        rows = (db.session.query(user_column, model.shop_id, func.count(model.id),
                                 func.max(model.created_at))
                .filter(model.shop_id.in_(shop_ids), user_column.isnot(None),
                        model.created_at >= _since(days)))
        if model is AuditLog:
            rows = rows.filter(AuditLog.action.like("RESERVATION%"))
        for user_id, shop_id, count, last in rows.group_by(user_column, model.shop_id):
            entry = people.setdefault((user_id, shop_id), {"stock": 0, "reservations": 0, "last": last})
            entry[key] += count
            entry["last"] = max(entry["last"], last)

    out = []
    for (user_id, shop_id), entry in people.items():
        user = db.session.get(User, user_id)
        # Customers also appear in reservation history; they are not staff.
        if user and not user.is_customer:
            out.append({"user": user, "shop": db.session.get(Shop, shop_id), **entry})
    out.sort(key=lambda r: r["last"], reverse=True)
    return out[:limit]
