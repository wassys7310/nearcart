import os

from flask import Blueprint, render_template, request, redirect, url_for, flash, abort, send_from_directory, send_file, current_app
from flask_login import login_required, current_user

from app.extensions import db
from app.constants import (Role, VerificationStatus, ReportStatus, ReviewStatus, NotificationType,
                           ProductStatus)
from app.models.user import User
from app.models.shop import Shop, ShopDocument, ShopImage
from app.models.product import Product
from app.models.review import Review
from app.models.report import Report
from app.models.reservation import Reservation
from app.models.conversation import Conversation
from app.models.notification import Notification
from app.services.notification_service import notify
from app.services import (product_request_service, analytics_report_service, audit_service,
                          report_export_service, reliability_service, insight_service, backup_service)
from app.controllers.helpers import role_required

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


@admin_bp.route("/")
@login_required
@role_required(Role.ADMIN)
def overview():
    stats = {
        "total_customers": User.query.filter_by(role=Role.CUSTOMER).count(),
        "total_businesses": Shop.query.count(),
        "pending_businesses": Shop.query.filter_by(verification_status=VerificationStatus.PENDING).count(),
        "verified_businesses": Shop.query.filter_by(verification_status=VerificationStatus.APPROVED).count(),
        "total_products": Product.query.count(),
        "total_reservations": Reservation.query.count(),
        "active_conversations": Conversation.query.count(),
        "open_reports": Report.query.filter_by(status=ReportStatus.OPEN).count(),
    }
    recent_shops = Shop.query.order_by(Shop.created_at.desc()).limit(6).all()
    return render_template("admin/overview.html", stats=stats, recent_shops=recent_shops,
                           activity=insight_service.daily_activity())


# ---------------------------------------------------------------- VERIFICATION

@admin_bp.route("/verification")
@login_required
@role_required(Role.ADMIN)
def verification():
    status = request.args.get("status", VerificationStatus.PENDING)
    shops = Shop.query.filter_by(verification_status=status).order_by(Shop.created_at.desc()).all()
    return render_template("admin/verification.html", shops=shops, status=status,
                            statuses=VerificationStatus.ALL)


@admin_bp.route("/verification/<int:shop_id>")
@login_required
@role_required(Role.ADMIN)
def verification_detail(shop_id):
    shop = Shop.query.get_or_404(shop_id)
    return render_template("admin/verification_detail.html", shop=shop)


@admin_bp.route("/verification/<int:shop_id>/document/<int:doc_id>")
@login_required
@role_required(Role.ADMIN)
def document(shop_id, doc_id):
    """The only route that can ever serve a verification document — it is
    stored outside static/ and requires an authenticated admin (doc #67/#80)."""
    doc = ShopDocument.query.filter_by(id=doc_id, shop_id=shop_id).first_or_404()
    folder = os.path.dirname(os.path.join(current_app.config["PRIVATE_UPLOAD_FOLDER"], doc.document_file))
    filename = os.path.basename(doc.document_file)
    return send_from_directory(folder, filename)


@admin_bp.route("/verification/<int:shop_id>/decide", methods=["POST"])
@login_required
@role_required(Role.ADMIN)
def verification_decide(shop_id):
    from datetime import datetime, timezone
    shop = Shop.query.get_or_404(shop_id)
    decision = request.form.get("decision")
    notes = request.form.get("notes", "").strip()

    if decision == "approve":
        shop.verification_status = VerificationStatus.APPROVED
        shop.verified_at = datetime.now(timezone.utc)
        notify(shop.owner_id, NotificationType.BUSINESS_VERIFIED,
               "Your business is verified", f"{shop.name} is now live on NearCart.")
        flash(f"{shop.name} approved.", "success")
    elif decision == "reject":
        shop.verification_status = VerificationStatus.REJECTED
        notify(shop.owner_id, NotificationType.BUSINESS_REJECTED,
               "Verification rejected", notes or "Your submission was rejected.")
        flash(f"{shop.name} rejected.", "success")
    elif decision == "correction":
        shop.verification_status = VerificationStatus.CORRECTION_REQUIRED
        notify(shop.owner_id, NotificationType.BUSINESS_REJECTED,
               "Correction needed", notes or "Please correct your submission.")
        flash(f"Correction requested for {shop.name}.", "success")
    else:
        abort(400)

    shop.verification_notes = notes
    audit_service.record("SHOP_VERIFICATION", f"{shop.name}: {shop.verification_status}", shop_id=shop.id)
    db.session.commit()
    if shop.is_verified:
        product_request_service.fulfil_for_shop(shop)
    return redirect(url_for("admin.verification"))


@admin_bp.route("/businesses/<int:shop_id>/suspend", methods=["POST"])
@login_required
@role_required(Role.ADMIN)
def suspend_business(shop_id):
    shop = Shop.query.get_or_404(shop_id)
    shop.verification_status = VerificationStatus.SUSPENDED
    audit_service.record("SHOP_SUSPENDED", shop.name, shop_id=shop.id)
    db.session.commit()
    flash(f"{shop.name} suspended.", "success")
    return redirect(url_for("admin.businesses"))


# ---------------------------------------------------------------- BUSINESSES / USERS

@admin_bp.route("/businesses")
@login_required
@role_required(Role.ADMIN)
def businesses():
    q = request.args.get("q", "").strip()
    query = Shop.query
    if q:
        query = query.filter(Shop.name.ilike(f"%{q}%"))
    shops = query.order_by(Shop.created_at.desc()).limit(200).all()
    owners = User.query.filter_by(role=Role.OWNER).order_by(User.name).all()
    return render_template("admin/businesses.html", shops=shops, q=q, owners=owners)


@admin_bp.route("/businesses/<int:shop_id>/owner", methods=["POST"])
@login_required
@role_required(Role.ADMIN)
def set_business_owner(shop_id):
    """Links a shop to a business owner as one of their branches."""
    shop = Shop.query.get_or_404(shop_id)
    owner = User.query.filter_by(id=request.form.get("owner_id", 0, type=int), role=Role.OWNER).first()
    shop.business_owner_id = owner.id if owner else None
    label = (owner.business_name or owner.name) if owner else "no business owner"
    audit_service.record("SHOP_OWNER_SET", f"{shop.name}: {label}", shop_id=shop.id)
    db.session.commit()
    flash(f"{shop.name} now belongs to {label}." if owner else f"{shop.name} is now an independent shop.", "success")
    return redirect(url_for("admin.businesses"))


@admin_bp.route("/users")
@login_required
@role_required(Role.ADMIN)
def users():
    q = request.args.get("q", "").strip()
    query = User.query
    if q:
        query = query.filter(User.name.ilike(f"%{q}%"))
    people = query.order_by(User.created_at.desc()).limit(200).all()
    return render_template("admin/users.html", users=people, q=q, roles=Role.LABELS)


@admin_bp.route("/users/<int:user_id>/role", methods=["POST"])
@login_required
@role_required(Role.ADMIN)
def set_role(user_id):
    user = User.query.get_or_404(user_id)
    role = request.form.get("role")
    if role not in Role.ALL:
        abort(400)
    runs_shop = Shop.query.filter_by(owner_id=user.id).first()
    has_branches = Shop.query.filter_by(business_owner_id=user.id).first()
    if user.id == current_user.id:
        flash("You can't change your own role.", "error")
    elif role == Role.SHOPKEEPER and not runs_shop:
        flash("A shopkeeper needs a shop. Ask them to use \"List your shop\" instead.", "error")
    elif runs_shop and role != Role.SHOPKEEPER:
        flash(f"{user.name} runs {runs_shop.name}, so they have to stay a shopkeeper.", "error")
    elif has_branches and role != Role.OWNER:
        flash(f"{user.name} still has branches. Unlink those on the Shops page first.", "error")
    elif role != user.role:
        audit_service.record("USER_ROLE", f"{user.name}: {Role.LABELS.get(user.role)} to {Role.LABELS[role]}")
        user.role = role
        db.session.commit()
        flash(f"{user.name} is now: {Role.LABELS[role]}.", "success")
    return redirect(url_for("admin.users"))


@admin_bp.route("/users/<int:user_id>/toggle", methods=["POST"])
@login_required
@role_required(Role.ADMIN)
def toggle_user(user_id):
    user = User.query.get_or_404(user_id)
    if user.id == current_user.id:
        flash("You cannot suspend your own account.", "error")
        return redirect(url_for("admin.users"))
    user.is_active_account = not user.is_active_account
    state = "active" if user.is_active_account else "suspended"
    audit_service.record("USER_STATUS", f"{user.name}: {state}")
    db.session.commit()
    flash(f"{user.name}'s account is now {state}.", "success")
    return redirect(url_for("admin.users"))


# ---------------------------------------------------------------- REVIEWS / REPORTS

@admin_bp.route("/reviews")
@login_required
@role_required(Role.ADMIN)
def reviews():
    status = request.args.get("status", ReviewStatus.REPORTED)
    items = Review.query.filter_by(status=status).order_by(Review.created_at.desc()).all()
    return render_template("admin/reviews.html", reviews=items, status=status)


@admin_bp.route("/reviews/<int:review_id>/<action>", methods=["POST"])
@login_required
@role_required(Role.ADMIN)
def review_action(review_id, action):
    review = Review.query.get_or_404(review_id)
    if action == "remove":
        review.status = ReviewStatus.REMOVED
        audit_service.record("REVIEW_REMOVED", f"Review #{review.id}", shop_id=review.shop_id)
    elif action == "restore":
        review.status = ReviewStatus.ACTIVE
        audit_service.record("REVIEW_RESTORED", f"Review #{review.id}", shop_id=review.shop_id)
    else:
        abort(400)
    db.session.commit()
    return redirect(url_for("admin.reviews"))


@admin_bp.route("/reports")
@login_required
@role_required(Role.ADMIN)
def reports():
    status = request.args.get("status", ReportStatus.OPEN)
    items = Report.query.filter_by(status=status).order_by(Report.created_at.desc()).all()
    return render_template("admin/reports.html", reports=items, status=status)


@admin_bp.route("/reports/<int:report_id>/<action>", methods=["POST"])
@login_required
@role_required(Role.ADMIN)
def report_action(report_id, action):
    from datetime import datetime, timezone
    report = Report.query.get_or_404(report_id)
    if action == "resolve":
        report.status = ReportStatus.RESOLVED
        report.resolved_at = datetime.now(timezone.utc)
    elif action == "dismiss":
        report.status = ReportStatus.DISMISSED
        report.resolved_at = datetime.now(timezone.utc)
    elif action == "review":
        report.status = ReportStatus.UNDER_REVIEW
    else:
        abort(400)
    audit_service.record("REPORT_UPDATED", f"Report #{report.id}: {report.status.lower()}", shop_id=report.shop_id)
    if action == "resolve":
        db.session.add(Notification(user_id=report.reported_by, type="REPORT_RESOLVED",
                                    title="Your report was resolved",
                                    message="Thank you for helping keep NearCart accurate."))
    db.session.commit()
    flash("Report updated.", "success")
    return redirect(url_for("admin.reports"))


# ---------------------------------------------------------------- CATEGORIES

@admin_bp.route("/price-monitoring")
@login_required
@role_required(Role.ADMIN)
def price_monitoring():
    """Recorded price changes across all shops (spec P2 #22 / admin price
    monitoring). Every row is a real PriceHistory record written when a
    shopkeeper changed a price — nothing is inferred, and unusual changes
    are flagged for review, never auto-accused of fraud."""
    from app.models.price_history import PriceHistory
    changes = (PriceHistory.query
               .order_by(PriceHistory.changed_at.desc())
               .limit(100).all())
    return render_template("admin/price_monitoring.html", changes=changes,
                           trends=insight_service.price_trends(),
                           unusual=insight_service.unusual_prices())


@admin_bp.route("/products")
@login_required
@role_required(Role.ADMIN)
def products():
    """Listing moderation: hide products that break the rules."""
    q = request.args.get("q", "").strip()
    only_hidden = request.args.get("hidden") == "1"
    query = Product.query.join(Shop, Product.shop_id == Shop.id)
    if q:
        query = query.filter(Product.name.ilike(f"%{q}%") | Shop.name.ilike(f"%{q}%"))
    if only_hidden:
        query = query.filter(Product.status == ProductStatus.BLOCKED)
    return render_template("admin/products.html", q=q, only_hidden=only_hidden,
                           products=query.order_by(Product.created_at.desc()).limit(200).all())


@admin_bp.route("/products/<int:product_id>/<action>", methods=["POST"])
@login_required
@role_required(Role.ADMIN)
def product_action(product_id, action):
    product = Product.query.get_or_404(product_id)
    if action == "hide":
        reason = request.form.get("reason", "").strip()[:150]
        product.status = ProductStatus.BLOCKED
        audit_service.record("LISTING_HIDDEN", f"{product.name}" + (f": {reason}" if reason else ""),
                             shop_id=product.shop_id)
        db.session.add(Notification(
            user_id=product.shop.owner_id, type="LISTING_HIDDEN", title="A product was hidden",
            message=f"{product.name} was hidden by NearCart." + (f" Reason: {reason}" if reason else ""),
            link="/shopkeeper/products"))
    elif action == "restore":
        product.status = ProductStatus.ACTIVE
        audit_service.record("LISTING_RESTORED", product.name, shop_id=product.shop_id)
    else:
        abort(400)
    db.session.commit()
    flash(f'"{product.name}" is now {"hidden" if action == "hide" else "visible again"}.', "success")
    return redirect(url_for("admin.products"))


@admin_bp.route("/trends")
@login_required
@role_required(Role.ADMIN)
def trends():
    """What people search for and can't find. Totals only, never who."""
    days = request.args.get("days", 30, type=int)
    days = days if days in (7, 30, 90) else 30
    return render_template(
        "admin/trends.html", days=days, searches=insight_service.top_searches(days),
        gaps=insight_service.search_gaps(days), categories=insight_service.popular_categories(days),
        activity=insight_service.daily_activity(), requests=product_request_service.top_requests(limit=8))


@admin_bp.route("/activity-log")
@login_required
@role_required(Role.ADMIN)
def activity_log():
    action = request.args.get("action")
    action = action if action in audit_service.LABELS else None
    return render_template("admin/activity_log.html", entries=audit_service.recent(200, action=action),
                           labels=audit_service.LABELS, action=action,
                           backups=backup_service.existing(), can_backup=backup_service.is_supported())


@admin_bp.route("/backup", methods=["POST"])
@login_required
@role_required(Role.ADMIN)
def backup():
    name = backup_service.create()
    if name:
        audit_service.record("BACKUP", name)
        db.session.commit()
        flash(f"Backup saved as {name}.", "success")
    else:
        flash("Backups here only cover SQLite. Use mysqldump for MySQL.", "error")
    return redirect(url_for("admin.activity_log"))


@admin_bp.route("/stock-reliability")
@login_required
@role_required(Role.ADMIN)
def stock_reliability():
    """Merchant reliability console — worst-performing shops surfaced first.

    Every band is derived from real signals (stock freshness, open accuracy
    reports, reservation fulfilment) and each record carries its component
    breakdown so a decision is never based on an unexplained score.
    """
    records = reliability_service.all_shop_reliability()
    return render_template("admin/stock_reliability.html",
                            records=records,
                            counts=reliability_service.band_counts(records),
                            window_days=reliability_service.WINDOW_DAYS)


@admin_bp.route("/product-requests")
@login_required
@role_required(Role.ADMIN)
def product_requests():
    """Demand/supply intelligence: what customers ask for vs what shops list.

    Aggregated by product name only — individual customers are never listed,
    per the market-intelligence privacy rule.
    """
    rows = product_request_service.top_requests(limit=50)
    gaps = product_request_service.supply_gaps(limit=15)
    return render_template("admin/product_requests.html", rows=rows, gaps=gaps)


@admin_bp.route("/categories")
@login_required
@role_required(Role.ADMIN)
def categories():
    from app.models.category import Category
    items = Category.query.order_by(Category.type, Category.name).all()
    return render_template("admin/categories.html", categories=items)


# ---------------------------------------------------------------- DEMAND / SUPPLY REPORTS

@admin_bp.route("/insights")
@login_required
@role_required(Role.ADMIN)
def insights():
    report_type = request.args.get("type", "demand")
    start = request.args.get("start") or None
    end = request.args.get("end") or None

    if report_type == "supply":
        rows = analytics_report_service.supply_report(start=start, end=end)
    else:
        report_type = "demand"
        rows = analytics_report_service.demand_report(start=start, end=end)

    return render_template("admin/insights.html", rows=rows, report_type=report_type,
                            start=start or "", end=end or "")


@admin_bp.route("/insights/export/<fmt>")
@login_required
@role_required(Role.ADMIN)
def insights_export(fmt):
    report_type = request.args.get("type", "demand")
    start = request.args.get("start") or None
    end = request.args.get("end") or None

    if report_type == "supply":
        rows = analytics_report_service.supply_report(start=start, end=end)
    else:
        report_type = "demand"
        rows = analytics_report_service.demand_report(start=start, end=end)

    filename = f"nearcart-{report_type}-report"
    if fmt == "pdf":
        buffer = report_export_service.build_pdf(report_type, rows, start=start, end=end)
        return send_file(buffer, mimetype="application/pdf",
                          as_attachment=True, download_name=f"{filename}.pdf")
    elif fmt == "excel":
        buffer = report_export_service.build_excel(report_type, rows, start=start, end=end)
        return send_file(buffer, mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                          as_attachment=True, download_name=f"{filename}.xlsx")
    abort(404)


@admin_bp.route("/categories/add", methods=["POST"])
@login_required
@role_required(Role.ADMIN)
def add_category():
    from app.models.category import Category
    import re
    name = request.form.get("name", "").strip()
    ctype = request.form.get("type", "SHOP")
    if name:
        slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
        if not slug or Category.query.filter_by(slug=slug).first():
            flash(f'Category "{name}" already exists or is not a valid name.', "error")
            return redirect(url_for("admin.categories"))
        db.session.add(Category(name=name, slug=slug, type=ctype))
        db.session.commit()
        flash(f'Category "{name}" added.', "success")
    return redirect(url_for("admin.categories"))
