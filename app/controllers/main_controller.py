from flask import Blueprint, redirect, render_template, url_for
from flask_login import current_user
from sqlalchemy import func

from app.models.shop import Shop
from app.models.category import Category
from app.constants import VerificationStatus, CategoryType

main_bp = Blueprint("main", __name__, url_prefix="")

@main_bp.route("/")
def home():
    # Signed-in people go straight to their own home page, except customers,
    # who may want to see the landing page again.
    if current_user.is_authenticated and not current_user.is_customer:
        return redirect(url_for("auth.login"))

    shop_count = Shop.query.filter_by(verification_status=VerificationStatus.APPROVED).count()

    category_counts = dict(
        db_session_query_category_counts()
    )
    categories = (
        Category.query.filter(Category.parent_id.is_(None))
        .filter(Category.type != CategoryType.OTHER)
        .order_by(Category.name)
        .all()
    )
    for cat in categories:
        cat.nearby_count = category_counts.get(cat.id, 0)
    # Types that have shops come first.
    categories = sorted(categories, key=lambda c: -c.nearby_count)[:8]

    featured_shops = (
        Shop.query.filter_by(verification_status=VerificationStatus.APPROVED)
        .order_by(Shop.created_at.desc())
        .limit(3)
        .all()
    )

    return render_template(
        "home.html",
        shop_count=shop_count,
        categories=categories,
        featured_shops=featured_shops,
    )


def db_session_query_category_counts():
    from app.extensions import db

    rows = (
        db.session.query(Shop.category_id, func.count(Shop.id))
        .filter(Shop.verification_status == VerificationStatus.APPROVED)
        .group_by(Shop.category_id)
        .all()
    )
    return rows


@main_bp.route("/about")
def about():
    return render_template("about.html")
