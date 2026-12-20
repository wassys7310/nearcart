"""Business owner: several branches on one dashboard (presentation slide 29).

A branch is an ordinary shop with its own shopkeeper account that runs it day
to day. The owner sees every branch but does not handle its orders.
"""
from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user

from app.constants import CategoryType, Role, VerificationStatus
from app.controllers.helpers import number, role_required
from app.extensions import db
from app.models.category import Category
from app.models.shop import Shop
from app.models.user import User
from app.services import audit_service, insight_service, reliability_service, stock_service

owner_bp = Blueprint("owner", __name__, url_prefix="/owner")

#: Column heading and sort direction (True puts the highest first).
SORTS = {
    "sales": ("Sales", True), "orders": ("Orders", True), "units": ("Units in stock", True),
    "low_stock": ("Low stock", True), "active": ("Open orders", True),
    "fulfilment_minutes": ("Order to pickup", False), "rating": ("Rating", True),
}
PERIODS = {7: "Last 7 days", 30: "Last 30 days", 90: "Last 90 days"}


def _branches():
    return Shop.query.filter_by(business_owner_id=current_user.id).order_by(Shop.name).all()


def _categories():
    return (Category.query.filter(Category.type.in_(CategoryType.REGISTRABLE),
                                  Category.parent_id.is_(None)).order_by(Category.name).all())


def _account_errors(email, phone, password):
    """Shared checks for a new login."""
    errors = []
    if not email and not phone:
        errors.append("Enter an email or a phone number.")
    if len(password) < 6:
        errors.append("The password needs at least 6 characters.")
    if email and User.query.filter_by(email=email).first():
        errors.append("This email is already used by another account.")
    if phone and User.query.filter_by(phone=phone).first():
        errors.append("This phone number is already used by another account.")
    return errors


@owner_bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        flash("Log out first to register a new business.", "error")
        return redirect(url_for("main.home"))
    f = request.form
    if request.method == "POST":
        name, business = f.get("name", "").strip(), f.get("business_name", "").strip()
        email, phone = f.get("email", "").strip() or None, f.get("phone", "").strip() or None
        password = f.get("password", "")
        errors = _account_errors(email, phone, password)
        if not name or not business:
            errors.insert(0, "Enter your name and your business name.")
        if password != f.get("confirm_password", ""):
            errors.append("The two passwords don't match.")
        if not errors:
            user = User(name=name[:120], business_name=business[:150], email=email, phone=phone, role=Role.OWNER)
            user.set_password(password)
            db.session.add(user)
            db.session.commit()
            login_user(user)
            flash(f"Welcome, {name.split()[0]}! Add your first branch to get started.", "success")
            return redirect(url_for("owner.home"))
        for e in errors:
            flash(e, "error")
    return render_template("owner/register.html", form=f)


@owner_bp.route("/")
@login_required
@role_required(Role.OWNER)
def home():
    days = request.args.get("days", 30, type=int)
    days = days if days in PERIODS else 30
    sort = request.args.get("sort") if request.args.get("sort") in SORTS else "sales"
    branches = _branches()
    rows = [insight_service.branch_summary(shop, days) for shop in branches]
    descending = SORTS[sort][1]
    # Branches without a value (no rating yet, say) always go last.
    rows.sort(key=lambda r: (r[sort] is None, -(r[sort] or 0) if descending else (r[sort] or 0)))

    sold = {}
    for row in rows:
        for name, count in row["sold"].items():
            sold[name] = sold.get(name, 0) + count
    return render_template(
        "owner/home.html", rows=rows, sort=sort, sorts=SORTS, days=days, periods=PERIODS,
        totals={key: sum(r[key] for r in rows) for key in ("sales", "orders", "units", "low_stock", "active")},
        top_products=sorted(sold.items(), key=lambda kv: -kv[1])[:5],
        staff=insight_service.staff_activity([s.id for s in branches]))


@owner_bp.route("/branch/<int:shop_id>")
@login_required
@role_required(Role.OWNER)
def branch(shop_id):
    shop = Shop.query.filter_by(id=shop_id, business_owner_id=current_user.id).first_or_404()
    return render_template(
        "owner/branch.html", shop=shop, today=insight_service.shop_today(shop),
        summary=insight_service.branch_summary(shop),
        reliability=reliability_service.shop_reliability(shop),
        movements=stock_service.history(shop.id, limit=15),
        actions=audit_service.recent(15, shop_ids=[shop.id]), labels=audit_service.LABELS,
        restock=stock_service.restock_suggestions(shop))


@owner_bp.route("/branches/add", methods=["GET", "POST"])
@login_required
@role_required(Role.OWNER)
def add_branch():
    """Creates the branch and its shopkeeper login. Like any new shop, it only
    goes public once an admin approves it."""
    f = request.form
    if request.method == "POST":
        name, manager = f.get("shop_name", "").strip(), f.get("manager_name", "").strip()
        email, phone = f.get("email", "").strip() or None, f.get("phone", "").strip() or None
        lat = number(f.get("latitude"), low=-90, high=90)
        lon = number(f.get("longitude"), low=-180, high=180)
        category = Category.query.get(f.get("category_id", 0, type=int))
        errors = _account_errors(email, phone, f.get("password", ""))
        if not name or not manager:
            errors.insert(0, "Enter the branch name and the manager's name.")
        if not category:
            errors.append("Choose a category.")
        if lat is None or lon is None:
            errors.append("Set the branch location on the map.")
        if not errors:
            user = User(name=manager[:120], email=email, phone=phone, role=Role.SHOPKEEPER)
            user.set_password(f["password"])
            db.session.add(user)
            db.session.flush()
            shop = Shop(owner_id=user.id, business_owner_id=current_user.id, name=name[:150],
                        category_id=category.id, address=f.get("address", "").strip() or None,
                        locality=f.get("locality", "").strip() or None, city=f.get("city", "").strip() or None,
                        latitude=lat, longitude=lon, phone=phone, email=email,
                        opening_time=f.get("opening_time") or None, closing_time=f.get("closing_time") or None,
                        working_days=f.get("working_days", "").strip() or None,
                        verification_status=VerificationStatus.PENDING)
            db.session.add(shop)
            db.session.flush()
            audit_service.record("BRANCH_ADDED", shop.name, shop_id=shop.id)
            db.session.commit()
            flash(f"{shop.name} was added and is waiting for approval. "
                  f"{manager.split()[0]} can log in and add products now.", "success")
            return redirect(url_for("owner.home"))
        for e in errors:
            flash(e, "error")
    return render_template("owner/add_branch.html", form=f, categories=_categories())
