from datetime import date, datetime, timezone

from flask import (Blueprint, render_template, request, redirect, url_for, flash, abort, jsonify,
                   session)
from flask_login import login_user, current_user, login_required

from app.extensions import db
from app.constants import (
    Role, RegistrationMethod, VerificationStatus, ImageType, DocumentType,
    ReservationStatus, ProductStatus, AvailabilityStatus, CategoryType, CrowdStatus,
    StockMovementType, NotificationType,
)
from app.models.user import User
from app.models.shop import Shop, ShopImage, ShopDocument, ShopHoliday, BusinessOffering
from app.models.category import Category
from app.models.product import Product
from app.models.service import Service
from app.models.reservation import Reservation
from app.models.conversation import Conversation
from app.models.review import Review
from app.models.notification import Notification
from app.models.price_history import PriceHistory
from app.services import (file_service, reservation_service, ai_service, product_request_service,
                          offer_service, stock_service, insight_service, audit_service,
                          reliability_service)
from app.controllers.helpers import role_required, number

shopkeeper_bp = Blueprint("shopkeeper", __name__, url_prefix="/shopkeeper")


def _current_shop():
    shop = Shop.query.filter_by(owner_id=current_user.id).first()
    if not shop:
        abort(404)
    return shop


# ---------------------------------------------------------------- REGISTRATION

@shopkeeper_bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        flash("Log out of your current account before registering a business.", "error")
        return redirect(url_for("main.home"))

    all_shop_categories = Category.query.filter(Category.type.in_(CategoryType.REGISTRABLE)).all()
    other_category = Category.query.filter_by(type=CategoryType.OTHER, parent_id=None).first()

    if request.method == "POST":
        f = request.form
        errors = []

        owner_name = f.get("owner_name", "").strip()
        owner_email = f.get("owner_email", "").strip() or None
        owner_phone = f.get("owner_phone", "").strip() or None
        password = f.get("password", "")
        confirm_password = f.get("confirm_password", "")

        shop_name = f.get("shop_name", "").strip()
        category_id_raw = f.get("category_id", "").strip()
        subcategory_id_raw = f.get("subcategory_id", "").strip()
        custom_category_name = f.get("custom_category_name", "").strip()
        custom_subcategory_name = f.get("custom_subcategory_name", "").strip()
        description = f.get("description", "").strip()
        address = f.get("address", "").strip()
        locality = f.get("locality", "").strip()
        city = f.get("city", "").strip()
        pincode = f.get("pincode", "").strip()
        opening_time = f.get("opening_time", "").strip()
        closing_time = f.get("closing_time", "").strip()
        working_days = f.get("working_days", "").strip()
        latitude = f.get("latitude")
        longitude = f.get("longitude")
        registration_method = f.get("registration_method", RegistrationMethod.SELF)
        offerings_raw = f.get("offerings", "")

        # ---- Step 1: Owner ----
        if not owner_name:
            errors.append("Owner name is required.")
        if not owner_email and not owner_phone:
            errors.append("Provide an owner email or phone number.")

        # ---- Step 2: Shop ----
        if not shop_name:
            errors.append("Shop name is required.")

        # ---- Step 3: Category (never trust the frontend dropdown) ----
        category = None
        subcategory = None
        if not category_id_raw:
            errors.append("Choose a category.")
        else:
            category = Category.query.filter(
                Category.id == _safe_int(category_id_raw),
                Category.parent_id.is_(None),
            ).first()
            if not category:
                errors.append("Selected category is not valid.")

        is_other_category = bool(category and category.type == CategoryType.OTHER)
        if is_other_category and not custom_category_name:
            errors.append("Enter your business category.")

        if subcategory_id_raw == "other":
            if not custom_subcategory_name:
                errors.append("Enter your business subcategory.")
        elif subcategory_id_raw:
            subcategory = Category.query.filter_by(id=_safe_int(subcategory_id_raw)).first()
            if not subcategory or not category or subcategory.parent_id != category.id:
                errors.append("Selected subcategory does not belong to the selected category.")
                subcategory = None

        # ---- Step 7: Location ----
        latitude = number(latitude, low=-90, high=90)
        longitude = number(longitude, low=-180, high=180)
        if latitude is None or longitude is None:
            errors.append("Please set your business location on the map.")

        # ---- Step 8: Password ----
        if len(password) < 6:
            errors.append("Password must be at least 6 characters.")
        if password != confirm_password:
            errors.append("Passwords do not match.")

        if owner_email and User.query.filter_by(email=owner_email).first():
            errors.append("An account with this email already exists.")
        if owner_phone and User.query.filter_by(phone=owner_phone).first():
            errors.append("An account with this phone number already exists.")

        if errors:
            for e in errors:
                flash(e, "error")
            return render_template(
                "shopkeeper/register.html", form=f,
                categories=all_shop_categories, other_category=other_category,
            )

        owner = User(name=owner_name, email=owner_email, phone=owner_phone,
                      address=f.get("owner_address", "").strip() or None, role=Role.SHOPKEEPER)
        owner.set_password(password)
        db.session.add(owner)
        db.session.flush()

        shop = Shop(
            owner_id=owner.id,
            name=shop_name,
            description=description,
            category_id=category.id,
            subcategory_id=subcategory.id if subcategory else None,
            custom_category_name=custom_category_name if is_other_category else None,
            custom_subcategory_name=custom_subcategory_name if subcategory_id_raw == "other" else None,
            address=address, locality=locality, city=city, pincode=pincode,
            latitude=latitude, longitude=longitude,
            phone=owner_phone, email=owner_email,
            opening_time=opening_time, closing_time=closing_time, working_days=working_days,
            registration_method=registration_method,
            verification_status=VerificationStatus.PENDING,
        )
        db.session.add(shop)
        db.session.flush()

        for line in offerings_raw.splitlines():
            line = line.strip()
            if line:
                db.session.add(BusinessOffering(shop_id=shop.id, name=line, type="PRODUCT"))

        # Verification documents
        doc_type = f.get("document_type")
        doc_file = request.files.get("document_file")
        if doc_type and doc_file and doc_file.filename:
            try:
                path = file_service.save_document(doc_file)
                db.session.add(ShopDocument(shop_id=shop.id, document_type=doc_type,
                                             document_number=f.get("document_number", ""),
                                             document_file=path))
            except file_service.InvalidFile as e:
                flash(str(e), "error")

        # Images
        image_map = {
            ImageType.FRONT: "image_front",
            ImageType.INTERIOR: "image_interior",
            ImageType.OWNER: "image_owner",
            ImageType.SIGNBOARD: "image_signboard",
        }
        for image_type, field in image_map.items():
            file = request.files.get(field)
            if file and file.filename:
                try:
                    path = file_service.save_image(file, file_service.SHOP_SUBDIR)
                    db.session.add(ShopImage(shop_id=shop.id, image_type=image_type, image_path=path))
                except file_service.InvalidFile as e:
                    flash(str(e), "error")

        db.session.commit()
        login_user(owner)
        flash("Your business has been submitted for verification. You can add products while you wait.", "success")
        return redirect(url_for("shopkeeper.home"))

    return render_template(
        "shopkeeper/register.html", form={},
        categories=all_shop_categories, other_category=other_category,
    )


def _safe_int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------- DASHBOARD

@shopkeeper_bp.route("/")
@login_required
@role_required(Role.SHOPKEEPER)
def home():
    shop = _current_shop()
    unread_messages = sum(
        c.messages.filter_by(is_read=False).filter(Message_sender_is_customer(c)).count()
        for c in Conversation.query.filter_by(shop_id=shop.id).all())
    return render_template(
        "shopkeeper/home.html", shop=shop, today=insight_service.shop_today(shop),
        new_reservations=Reservation.query.filter_by(
            shop_id=shop.id, status=ReservationStatus.PENDING).count(),
        unread_messages=unread_messages,
        recent_reviews=(shop.reviews.filter_by(status="ACTIVE")
                        .order_by(Review.created_at.desc()).limit(3).all()),
        live_offer_count=len(offer_service.live_offers_for_shop(shop.id)),
        restock=stock_service.restock_suggestions(shop, limit=5),
        crowd_levels=CrowdStatus.LABELS,
    )


@shopkeeper_bp.route("/crowd", methods=["POST"])
@login_required
@role_required(Role.SHOPKEEPER)
def update_crowd():
    """The shop's own word on how busy it is. Used for two hours, after which
    customers see the automatic estimate again."""
    shop = _current_shop()
    level = request.form.get("level")
    if level == "AUTO":
        shop.crowd_level = shop.crowd_wait_minutes = shop.crowd_updated_at = None
        flash("Customers now see the automatic estimate.", "success")
    elif level in CrowdStatus.ALL:
        wait = number(request.form.get("wait_minutes"), low=0, high=240)
        shop.crowd_level = level
        shop.crowd_wait_minutes = int(wait) if wait is not None else None
        shop.crowd_updated_at = datetime.now(timezone.utc)
        flash("Updated. Customers will see this for the next 2 hours.", "success")
    else:
        abort(400)
    db.session.commit()
    return redirect(url_for("shopkeeper.home"))


def Message_sender_is_customer(conversation):
    from app.models.message import Message
    return Message.sender_id == conversation.customer_id


# ---------------------------------------------------------------- SHOP PROFILE

@shopkeeper_bp.route("/profile", methods=["GET", "POST"])
@login_required
@role_required(Role.SHOPKEEPER)
def profile():
    shop = _current_shop()
    if request.method == "POST":
        f = request.form
        shop.name = f.get("shop_name", "").strip()[:150] or shop.name
        shop.description = f.get("description", shop.description)
        shop.address = f.get("address", shop.address)
        shop.locality = f.get("locality", shop.locality)
        shop.city = f.get("city", shop.city)
        shop.pincode = f.get("pincode", shop.pincode)
        shop.opening_time = f.get("opening_time", shop.opening_time)
        shop.closing_time = f.get("closing_time", shop.closing_time)
        shop.working_days = f.get("working_days", shop.working_days)
        shop.phone = f.get("phone", shop.phone or "").strip()[:20] or None
        shop.email = f.get("email", shop.email or "").strip()[:120] or None
        shop.entrance_note = f.get("entrance_note", "").strip()[:160] or None
        logo = request.files.get("logo")
        if logo and logo.filename:
            try:
                shop.logo = file_service.save_image(logo, file_service.SHOP_SUBDIR)
            except file_service.InvalidFile as e:
                flash(str(e), "error")
        shop.parking_type = f.get("parking_type") or None
        shop.parking_note = f.get("parking_note", "").strip() or None
        shop.vehicle_car = f.get("vehicle_car") or None
        shop.vehicle_bike = f.get("vehicle_bike") or None
        shop.vehicle_walking = f.get("vehicle_walking") or None
        shop.delivery_enabled = f.get("delivery_enabled") == "on"
        lat = number(f.get("latitude"), low=-90, high=90)
        lon = number(f.get("longitude"), low=-180, high=180)
        if lat is not None and lon is not None:
            shop.latitude, shop.longitude = lat, lon
        db.session.commit()
        flash("Shop profile updated.", "success")
        return redirect(url_for("shopkeeper.profile"))

    return render_template(
        "shopkeeper/profile.html", shop=shop, today=date.today(),
        holidays=(shop.holidays.filter(ShopHoliday.date >= date.today())
                  .order_by(ShopHoliday.date).all()))


@shopkeeper_bp.route("/holidays/add", methods=["POST"])
@login_required
@role_required(Role.SHOPKEEPER)
def add_holiday():
    shop = _current_shop()
    try:
        day = datetime.strptime(request.form.get("date", ""), "%Y-%m-%d").date()
    except ValueError:
        day = None
    if not day or day < date.today():
        flash("Choose today or a later date.", "error")
    elif shop.holidays.filter_by(date=day).first():
        flash("That day is already marked as closed.", "error")
    else:
        db.session.add(ShopHoliday(shop_id=shop.id, date=day,
                                   reason=request.form.get("reason", "").strip()[:120] or None))
        db.session.commit()
        flash(f"Customers will see you are closed on {day.strftime('%d %b')}.", "success")
    return redirect(url_for("shopkeeper.profile") + "#holidays")


@shopkeeper_bp.route("/holidays/<int:holiday_id>/remove", methods=["POST"])
@login_required
@role_required(Role.SHOPKEEPER)
def remove_holiday(holiday_id):
    shop = _current_shop()
    db.session.delete(ShopHoliday.query.filter_by(id=holiday_id, shop_id=shop.id).first_or_404())
    db.session.commit()
    flash("Closed day removed.", "success")
    return redirect(url_for("shopkeeper.profile") + "#holidays")


# ---------------------------------------------------------------- PRODUCTS

@shopkeeper_bp.route("/products")
@login_required
@role_required(Role.SHOPKEEPER)
def products():
    shop = _current_shop()
    items = shop.products.order_by(Product.updated_at.desc()).all()
    return render_template("shopkeeper/products.html", shop=shop, products=items,
                           categories=Category.query.filter(Category.type != CategoryType.OTHER)
                           .order_by(Category.name).all())


def _product_fields(product, f):
    """Copies the shared Add/Edit form fields onto a product. Returns an error
    message, or None when everything is usable."""
    price_text = f.get("price", "").strip()
    price = number(price_text, low=0, high=10_000_000)
    if price_text and price is None:
        return "Enter the price as a number, for example 499."
    category_id = f.get("category_id", type=int)
    product.name = f.get("name", "").strip()[:150]
    product.brand = f.get("brand", "").strip()[:80] or None
    product.model = f.get("model", "").strip()[:80] or None
    product.description = f.get("description", "").strip() or None
    product.specifications = f.get("specifications", "").strip() or None
    product.warranty = f.get("warranty", "").strip()[:120] or None
    product.barcode = f.get("barcode", "").strip()[:64] or None
    if category_id and Category.query.get(category_id):
        product.category_id = category_id
    product.price = price
    return None


@shopkeeper_bp.route("/products/add", methods=["POST"])
@login_required
@role_required(Role.SHOPKEEPER)
def add_product():
    shop = _current_shop()
    f = request.form
    name = f.get("name", "").strip()
    if not name:
        flash("Product name is required.", "error")
        return redirect(url_for("shopkeeper.products"))

    product = Product(shop_id=shop.id, sku=f.get("sku", "").strip()[:64] or None,
                      availability_status=AvailabilityStatus.AVAILABLE)
    error = _product_fields(product, f)
    stock_text = f.get("stock_quantity", "").strip()
    stock = number(stock_text, low=0, high=1_000_000)
    if stock_text and stock is None:
        error = error or "Enter the stock as a whole number."
    if error:
        flash(error, "error")
        return redirect(url_for("shopkeeper.products"))

    file = request.files.get("image")
    if file and file.filename:
        try:
            product.image = file_service.save_image(file, file_service.PRODUCT_SUBDIR)
        except file_service.InvalidFile as e:
            flash(str(e), "error")
    elif f.get("photo_path"):
        # A photo already uploaded by "Add by photo" for this shopkeeper.
        if f["photo_path"] == session.pop("photo_path", None):
            product.image = f["photo_path"]

    db.session.add(product)
    if stock is not None:
        db.session.flush()
        stock_service.set_stock(product, stock, StockMovementType.MANUAL)
    db.session.commit()
    answered = product_request_service.fulfil_matching(product)
    flash(f'"{product.name}" was added.'
          + (f" We told {answered} customer{'s' if answered != 1 else ''} who asked for it." if answered else ""),
          "success")
    return redirect(url_for("shopkeeper.products"))


@shopkeeper_bp.route("/products/<int:product_id>/edit", methods=["POST"])
@login_required
@role_required(Role.SHOPKEEPER)
def edit_product(product_id):
    shop = _current_shop()
    product = Product.query.filter_by(id=product_id, shop_id=shop.id).first_or_404()
    f = request.form

    old_price = product.price
    if not f.get("name", "").strip():
        flash("The product needs a name.", "error")
        return redirect(url_for("shopkeeper.products"))
    error = _product_fields(product, f)
    if error:
        db.session.rollback()
        flash(error, "error")
        return redirect(url_for("shopkeeper.products"))
    if product.price != old_price:
        product.price_updated_at = datetime.now(timezone.utc)
        if product.price is not None:
            # Feeds the admin's price monitoring page.
            db.session.add(PriceHistory(product_id=product.id, shop_id=shop.id,
                                        old_price=old_price, new_price=product.price))
        audit_service.record("PRICE_CHANGED", f"{product.name}: {old_price or 'none'} to {product.price or 'none'}",
                             shop_id=shop.id)
    product.discount_percent = number(f.get("discount_percent"), low=1, high=90)
    product.sale_tag = f.get("sale_tag", "").strip()[:40] or None

    file = request.files.get("image")
    if file and file.filename:
        try:
            product.image = file_service.save_image(file, file_service.PRODUCT_SUBDIR)
        except file_service.InvalidFile as e:
            flash(str(e), "error")

    db.session.commit()
    flash("Product updated.", "success")
    return redirect(url_for("shopkeeper.products"))


@shopkeeper_bp.route("/products/<int:product_id>/availability", methods=["POST"])
@login_required
@role_required(Role.SHOPKEEPER)
def set_availability(product_id):
    shop = _current_shop()
    product = Product.query.filter_by(id=product_id, shop_id=shop.id).first_or_404()
    status = request.form.get("status")
    if status in AvailabilityStatus.ALL:
        product.availability_status = status
        db.session.commit()
        flash("Availability updated.", "success")
    return redirect(url_for("shopkeeper.products"))


@shopkeeper_bp.route("/products/<int:product_id>/update-stock", methods=["POST"])
@login_required
@role_required(Role.SHOPKEEPER)
def update_stock(product_id):
    """Shopkeeper-confirmed stock count (spec P0: real inventory). This is
    the only write path for stock_quantity outside a reservation/collection
    transaction, so every update here also refreshes stock_updated_at,
    which drives the customer-facing freshness badge."""
    shop = _current_shop()
    product = Product.query.filter_by(id=product_id, shop_id=shop.id).first_or_404()
    new_stock = number(request.form.get("stock_quantity"), low=0, high=1_000_000)
    if new_stock is None:
        flash("Enter a whole number for stock.", "error")
        return redirect(url_for("shopkeeper.products"))
    threshold = number(request.form.get("low_stock_threshold"), low=0, high=100_000)
    try:
        stock_service.set_stock(product, new_stock, StockMovementType.MANUAL,
                                note=request.form.get("note"))
    except stock_service.StockError as e:
        db.session.rollback()
        flash(str(e), "error")
        return redirect(url_for("shopkeeper.products"))
    if threshold is not None:
        product.low_stock_threshold = int(threshold)
    db.session.commit()
    flash(f'"{product.name}" now has {product.stock_quantity} in stock.', "success")
    return redirect(url_for("shopkeeper.products"))


# ---------------------------------------------------------------- STOCK

@shopkeeper_bp.route("/stock")
@login_required
@role_required(Role.SHOPKEEPER)
def stock():
    """Every stock change, with quick barcode add/remove at the top."""
    shop = _current_shop()
    product_id = request.args.get("product", type=int)
    return render_template(
        "shopkeeper/stock.html", shop=shop, product_id=product_id,
        products=shop.products.order_by(Product.name).all(),
        movements=stock_service.history(shop.id, product_id=product_id),
        restock=stock_service.restock_suggestions(shop))


@shopkeeper_bp.route("/stock/scan", methods=["POST"])
@login_required
@role_required(Role.SHOPKEEPER)
def stock_scan():
    """Adds or removes units for a scanned barcode (slide 26)."""
    shop = _current_shop()
    f = request.form
    code = f.get("barcode", "").strip()
    quantity = number(f.get("quantity", 1), low=1, high=100_000)
    product = Product.query.filter_by(shop_id=shop.id, barcode=code).first() if code else None
    if not code or quantity is None:
        flash("Scan or type a barcode and enter how many units.", "error")
    elif not product:
        flash(f"No product in your shop has the barcode {code}. "
              "Add it to the product first, from the Products page.", "error")
    else:
        change = -int(quantity) if f.get("direction") == "out" else int(quantity)
        try:
            stock_service.adjust_stock(product, change, StockMovementType.BARCODE)
            db.session.commit()
            flash(f'{product.name}: {change:+d}. Now {product.stock_quantity} in stock.', "success")
        except stock_service.StockError as e:
            db.session.rollback()
            flash(str(e), "error")
    return redirect(url_for("shopkeeper.stock"))


@shopkeeper_bp.route("/products/<int:product_id>/disable", methods=["POST"])
@login_required
@role_required(Role.SHOPKEEPER)
def disable_product(product_id):
    shop = _current_shop()
    product = Product.query.filter_by(id=product_id, shop_id=shop.id).first_or_404()
    if product.status == ProductStatus.BLOCKED:
        flash("NearCart's team has hidden this product, so it can't be shown again from here.", "error")
        return redirect(url_for("shopkeeper.products"))
    product.status = (ProductStatus.INACTIVE if product.status == ProductStatus.ACTIVE
                       else ProductStatus.ACTIVE)
    db.session.commit()
    flash(f'"{product.name}" is now {"visible to" if product.status == ProductStatus.ACTIVE else "hidden from"} '
          "customers.", "success")
    return redirect(url_for("shopkeeper.products"))


@shopkeeper_bp.route("/products/barcode-lookup")
@login_required
@role_required(Role.SHOPKEEPER)
def barcode_lookup():
    """Barcode workflow (doc #37/#79): look up an existing product by barcode
    within THIS shop's own catalogue (a real deployment would also query a
    public barcode database). Always falls back to manual entry."""
    shop = _current_shop()
    code = request.args.get("code", "").strip()
    product = Product.query.filter_by(shop_id=shop.id, barcode=code).first() if code else None
    if product:
        return jsonify({"found": True, "id": product.id, "name": product.name, "brand": product.brand,
                        "price": product.price, "stock": product.stock_quantity})
    return jsonify({"found": False})


@shopkeeper_bp.route("/demand")
@login_required
@role_required(Role.SHOPKEEPER)
def demand():
    """What customers in the area are asking for but can't find.

    Every row is a count of real customer requests; `local_shops` shows how
    many verified shops already list a match, so a merchant can spot a genuine
    supply gap rather than a crowded category. No predictions are made.
    """
    shop = _current_shop()
    requests = product_request_service.requests_for_shopkeeper(limit=25)
    gaps = product_request_service.supply_gaps(limit=10)
    return render_template("shopkeeper/demand.html", shop=shop, requests=requests, gaps=gaps,
                           searches=insight_service.top_searches(limit=10),
                           search_gaps=insight_service.search_gaps(limit=6),
                           categories=insight_service.popular_categories(),
                           restock=stock_service.restock_suggestions(shop))


@shopkeeper_bp.route("/products/ai-suggest", methods=["POST"])
@login_required
@role_required(Role.SHOPKEEPER)
def ai_suggest_product():
    """Photo -> product suggestion (spec P3 #27). Returns JSON the Add
    Product form prefills. The response is always tagged source AI/DEMO so
    the UI shows a demo banner when AI isn't configured — never a fake
    'recognised' result presented as real."""
    _current_shop()  # ownership/role guard
    file = request.files.get("image")
    image_path = None
    if file and file.filename:
        try:
            image_path = file_service.save_image(file, file_service.PRODUCT_SUBDIR)
        except file_service.InvalidFile as e:
            return jsonify({"ok": False, "error": str(e)}), 400
    session["photo_path"] = image_path      # add_product only accepts this one
    suggestion = ai_service.suggest_product_from_image(image_path)
    return jsonify({"ok": True, "suggestion": suggestion, "image": image_path})


# ---------------------------------------------------------------- OFFERS

@shopkeeper_bp.route("/offers")
@login_required
@role_required(Role.SHOPKEEPER)
def offers():
    shop = _current_shop()
    items = offer_service.shop_offers(shop.id)
    products = shop.products.filter_by(status=ProductStatus.ACTIVE).all()
    return render_template("shopkeeper/offers.html", shop=shop, offers=items, products=products)


@shopkeeper_bp.route("/offers/add", methods=["POST"])
@login_required
@role_required(Role.SHOPKEEPER)
def add_offer():
    shop = _current_shop()
    f = request.form
    title = f.get("title", "").strip()
    if not title:
        flash("Offer title is required.", "error")
        return redirect(url_for("shopkeeper.offers"))
    product_id = f.get("product_id") or None
    if product_id and not Product.query.filter_by(id=product_id, shop_id=shop.id).first():
        flash("That product doesn't belong to your shop.", "error")
        return redirect(url_for("shopkeeper.offers"))
    try:
        offer_service.create_offer(
            shop, title, f.get("discount_percent", 0),
            product_id=product_id,
            start_date=f.get("start_date"), end_date=f.get("end_date"))
    except ValueError as e:
        flash(str(e), "error")
        return redirect(url_for("shopkeeper.offers"))
    flash("Offer created.", "success")
    return redirect(url_for("shopkeeper.offers"))


@shopkeeper_bp.route("/offers/<int:offer_id>/toggle", methods=["POST"])
@login_required
@role_required(Role.SHOPKEEPER)
def toggle_offer(offer_id):
    from app.models.offer import Offer
    shop = _current_shop()
    offer = Offer.query.filter_by(id=offer_id, shop_id=shop.id).first_or_404()
    offer_service.toggle_offer(offer)
    flash("Offer updated.", "success")
    return redirect(url_for("shopkeeper.offers"))


# ---------------------------------------------------------------- SERVICES

@shopkeeper_bp.route("/services")
@login_required
@role_required(Role.SHOPKEEPER)
def services():
    shop = _current_shop()
    items = shop.services.order_by(Service.updated_at.desc()).all()
    return render_template("shopkeeper/services.html", shop=shop, services=items)


@shopkeeper_bp.route("/services/add", methods=["POST"])
@login_required
@role_required(Role.SHOPKEEPER)
def add_service():
    shop = _current_shop()
    f = request.form
    name = f.get("name", "").strip()
    if not name:
        flash("Service name is required.", "error")
        return redirect(url_for("shopkeeper.services"))
    service = Service(
        shop_id=shop.id, name=name, description=f.get("description", "").strip() or None,
        price=number(f.get("price"), low=0),
        price_type=f.get("price_type", "FIXED"),
        duration=f.get("duration", "").strip() or None,
    )
    db.session.add(service)
    db.session.commit()
    flash(f'"{service.name}" was added.', "success")
    return redirect(url_for("shopkeeper.services"))


@shopkeeper_bp.route("/services/<int:service_id>/edit", methods=["POST"])
@login_required
@role_required(Role.SHOPKEEPER)
def edit_service(service_id):
    shop = _current_shop()
    service = Service.query.filter_by(id=service_id, shop_id=shop.id).first_or_404()
    f = request.form
    service.name = f.get("name", service.name).strip()
    service.description = f.get("description", service.description)
    service.price = number(f.get("price"), service.price, low=0)
    service.price_type = f.get("price_type", service.price_type)
    service.duration = f.get("duration", service.duration)
    db.session.commit()
    flash("Service updated.", "success")
    return redirect(url_for("shopkeeper.services"))


# ---------------------------------------------------------------- RESERVATIONS

@shopkeeper_bp.route("/reservations")
@login_required
@role_required(Role.SHOPKEEPER)
def reservations():
    shop = _current_shop()
    tab = request.args.get("tab", "pending").upper()
    status_map = {
        "PENDING": [ReservationStatus.PENDING],
        "CONFIRMED": [ReservationStatus.CONFIRMED],
        "READY": [ReservationStatus.READY],
        "COMPLETED": [ReservationStatus.FULFILLED, ReservationStatus.CANCELLED, ReservationStatus.REJECTED, ReservationStatus.EXPIRED],
    }
    statuses = status_map.get(tab, status_map["PENDING"])
    items = (Reservation.query.filter_by(shop_id=shop.id)
             .filter(Reservation.status.in_(statuses))
             .order_by(Reservation.requested_at.desc()).all())
    return render_template("shopkeeper/reservations.html", shop=shop, reservations=items, tab=tab.lower(),
                           counts={key: Reservation.query.filter_by(shop_id=shop.id)
                                   .filter(Reservation.status.in_(group)).count()
                                   for key, group in status_map.items()})


@shopkeeper_bp.route("/reservations/<int:reservation_id>/<action>", methods=["POST"])
@login_required
@role_required(Role.SHOPKEEPER)
def reservation_action(reservation_id, action):
    shop = _current_shop()
    reservation = Reservation.query.filter_by(id=reservation_id, shop_id=shop.id).first_or_404()
    try:
        if action == "confirm":
            reservation_service.confirm(reservation)
            flash("Reservation confirmed.", "success")
        elif action == "reject":
            reservation_service.reject(reservation, reason=request.form.get("reason"))
            flash("Reservation rejected.", "success")
        elif action == "ready":
            reservation_service.mark_ready(reservation)
            flash("Marked ready for pickup/delivery.", "success")
        elif action == "complete":
            if reservation.delivery:
                raise reservation_service.InvalidTransition(
                    "The delivery partner completes this order when it arrives.")
            reservation_service.complete(reservation)
            flash("Collected. The customer now has a receipt.", "success")
        else:
            abort(404)
    except reservation_service.InvalidTransition as e:
        flash(str(e), "error")
    return redirect(url_for("shopkeeper.reservations", tab=request.form.get("tab", "pending")))


@shopkeeper_bp.route("/pickup")
@login_required
@role_required(Role.SHOPKEEPER)
def pickup():
    """QR pickup verification station (spec P2 #20). Camera scan with a
    manual code entry fallback; both submit to /pickup/verify."""
    shop = _current_shop()
    ready = (Reservation.query.filter_by(shop_id=shop.id, status=ReservationStatus.READY)
             .order_by(Reservation.ready_at.desc()).all())
    return render_template("shopkeeper/pickup.html", shop=shop, ready=ready)


@shopkeeper_bp.route("/pickup/verify", methods=["POST"])
@login_required
@role_required(Role.SHOPKEEPER)
def pickup_verify():
    shop = _current_shop()
    token = request.form.get("token", "").strip()
    try:
        reservation = reservation_service.collect_by_token(shop, token)
        flash(f"Collected: {reservation.quantity}× "
              f"{reservation.product.name if reservation.product else 'item'} "
              f"for {reservation.customer.name}. Receipt {reservation.receipt_number} generated.",
              "success")
    except reservation_service.InvalidPickupToken as e:
        flash(str(e), "error")
    return redirect(url_for("shopkeeper.pickup"))


# ---------------------------------------------------------------- MESSAGES

@shopkeeper_bp.route("/messages")
@login_required
@role_required(Role.SHOPKEEPER)
def messages():
    shop = _current_shop()
    conversations = (Conversation.query.filter_by(shop_id=shop.id)
                      .order_by(Conversation.last_message_at.desc()).all())
    return render_template("shopkeeper/messages.html", shop=shop, conversations=conversations)


# ---------------------------------------------------------------- REVIEWS

@shopkeeper_bp.route("/reviews")
@login_required
@role_required(Role.SHOPKEEPER)
def reviews():
    shop = _current_shop()
    shop_reviews = shop.reviews.filter_by(product_id=None, service_id=None).order_by(Review.created_at.desc()).all()
    product_reviews = (Review.query.join(Product, Review.product_id == Product.id)
                        .filter(Product.shop_id == shop.id).order_by(Review.created_at.desc()).all())
    return render_template("shopkeeper/reviews.html", shop=shop, shop_reviews=shop_reviews,
                           product_reviews=product_reviews,
                           reliability=reliability_service.shop_reliability(shop))


@shopkeeper_bp.route("/reviews/<int:review_id>/reply", methods=["POST"])
@login_required
@role_required(Role.SHOPKEEPER)
def reply_review(review_id):
    shop = _current_shop()
    review = Review.query.get_or_404(review_id)
    if review.shop_id != shop.id and not (review.product and review.product.shop_id == shop.id):
        abort(404)
    text = request.form.get("reply", "").strip()[:1000]
    first_reply = not review.reply_text
    review.reply_text = text or None
    review.replied_at = datetime.now(timezone.utc) if text else None
    if text and first_reply:
        link = url_for("product.product_detail", product_id=review.product_id) if review.product_id \
            else url_for("product.shop_profile", shop_id=shop.id)
        db.session.add(Notification(user_id=review.user_id, type=NotificationType.REVIEW_REPLY,
                                    title=f"{shop.name} replied to your review",
                                    message=text[:200], link=link))
    db.session.commit()
    flash("Your reply is now public." if text else "Your reply was removed.", "success")
    return redirect(url_for("shopkeeper.reviews"))
