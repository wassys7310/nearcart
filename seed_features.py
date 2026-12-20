"""Fills the demo market with the details the newer features need: stock
counts, product details, parking, offers, a business owner with branches,
past sales, searches and product requests.

    python seed_features.py

Run seed.py first. It only fills in what is empty, adds history once, and is
safe to repeat. Everything here is made-up demo data.
"""
import random
from datetime import datetime, timedelta, timezone

from app import create_app
from app.constants import PaymentMethod, PaymentStatus, ReservationStatus, Role, StockMovementType
from app.extensions import db
from app.models.offer import Offer
from app.models.online_offer import OnlineOffer
from app.models.product import Product
from app.models.product_request import ProductRequest
from app.models.reservation import Reservation
from app.models.search_log import SearchLog
from app.models.shop import Shop
from app.models.stock_movement import StockMovement
from app.models.user import User
from app.services import query_service, stock_service

OWNER_EMAIL = "owner@example.com"

# product name -> details; stock is per shop below
DETAILS = {
    "Samsung 25W Fast Charger": ("EP-TA800", "Power: 25W\nPort: USB-C\nColour: White", "6 months"),
    "Type-C Cable 1m": ("EP-DA705", "Length: 1m\nPort: USB-C\nSpeed: 480 Mbps", "3 months"),
    "Wired Earphones": ("BassHeads 100", "Type: In-ear\nJack: 3.5mm\nMicrophone: Yes", "1 year"),
    "Screen Protector": (None, "Material: Tempered glass\nHardness: 9H", None),
    "Arduino Uno R3 (Compatible)": ("Uno R3", "Chip: ATmega328P\nPort: USB-B\nVoltage: 5V", "7 days"),
    "A4 Notebook (Set of 5)": (None, "Size: A4\nPages: 180 each\nRuling: Single line", None),
}

# shop -> {product: (units, alert level, barcode)}
STOCK = {
    "Gupta Electronics": {"Samsung 25W Fast Charger": (12, 3, "8806094911206"),
                          "Type-C Cable 1m": (3, 5, "8806092981959"), "Wired Earphones": (8, 3, "8904130843877")},
    "Mobile Point": {"Samsung 25W Fast Charger": (5, 3, "8806094911206"), "Screen Protector": (40, 10, "8900000000991")},
    "XYZ Electronics": {"Samsung 25W Fast Charger": (2, 3, "8806094911206")},
    "New Tech Point": {"Samsung 25W Fast Charger": (10, 3, "8806094911206")},
    "Bansal Traditional Mithai": {"Besan Laddoo (500g)": (15, 5, None)},
    "Vikas Stationers": {"Arduino Uno R3 (Compatible)": (4, 2, "8900000001233"),
                         "A4 Notebook (Set of 5)": (0, 5, "8902519003118")},
}

# shop -> parking, note, car, bike, walking, entrance
ACCESS = {
    "Gupta Electronics": ("LIMITED", "Two-wheelers only", "DIFFICULT", "RECOMMENDED", "RECOMMENDED", "Blue shutter next to the bank"),
    "Mobile Point": ("PAID", "Paid, 150 m away", "AVAILABLE", "RECOMMENDED", "AVAILABLE", "First floor, stairs beside the bakery"),
    "XYZ Electronics": ("AVAILABLE", "Free, in front", "RECOMMENDED", "RECOMMENDED", "AVAILABLE", "Glass door facing the college gate"),
    "Raju Auto Works": ("AVAILABLE", "Space for bikes", "LIMITED", "RECOMMENDED", "AVAILABLE", None),
    "Sharma Momos": ("NONE", None, "DIFFICULT", "LIMITED", "RECOMMENDED", "Stall opposite the clock tower"),
    "Vikas Stationers": ("LIMITED", None, "LIMITED", "AVAILABLE", "RECOMMENDED", None),
}

SEARCHES = [("samsung 25w charger", "Electronics", 14, 3), ("usb cable", "Electronics", 9, 2),
            ("momos", "Street Food", 8, 2), ("mechanic", "Mechanic", 7, 3), ("notebook", "Stationery", 6, 0),
            ("wireless mouse", "Electronics", 6, 0), ("raspberry pi", "Electronics", 4, 0),
            ("earphones", "Electronics", 5, 1), ("umbrella", None, 3, 0)]
REQUESTS = ["Raspberry Pi 5", "Wireless Mouse", "Laptop Cooling Pad"]


def now():
    return datetime.now(timezone.utc)


def fill_products():
    for shop_name, items in STOCK.items():
        shop = Shop.query.filter_by(name=shop_name).first()
        for name, (units, alert, barcode) in items.items():
            product = Product.query.filter_by(shop_id=shop.id, name=name).first() if shop else None
            if not product:
                continue
            product.barcode = product.barcode or barcode
            if product.stock_quantity is None:
                product.low_stock_threshold = alert
                stock_service.set_stock(product, units, StockMovementType.OPENING, note="Demo stock")
    for name, (model, specs, warranty) in DETAILS.items():
        for product in Product.query.filter_by(name=name):
            product.model = product.model or model
            product.specifications = product.specifications or specs
            product.warranty = product.warranty or warranty


def fill_shops():
    for shop in Shop.query.all():
        # Open every day, so the demo works on a Sunday too.
        if shop.working_days == "Mon-Sat" and shop.name in {
                "Gupta Electronics", "Mobile Point", "Vikas Stationers", "Sharma Momos", "Gupta Chaat",
                "Raju Auto Works", "Kumar Motors", "Bansal Traditional Mithai"}:
            shop.working_days = "Mon-Sun"
        access = ACCESS.get(shop.name)
        if access and not shop.parking_type:
            (shop.parking_type, shop.parking_note, shop.vehicle_car, shop.vehicle_bike,
             shop.vehicle_walking, shop.entrance_note) = access


def add_owner():
    if User.query.filter_by(email=OWNER_EMAIL).first():
        return False
    owner = User(name="Meera Gupta", email=OWNER_EMAIL, phone="9811100020",
                 role=Role.OWNER, business_name="Gupta Retail Group")
    owner.set_password("password123")
    db.session.add(owner)
    db.session.flush()
    for shop in Shop.query.filter(Shop.name.in_(["Gupta Electronics", "Mobile Point", "Vikas Stationers"])):
        shop.business_owner_id = owner.id
    return True


def add_offers():
    if Offer.query.first():
        return
    today = datetime.now().date()
    for shop_name, product_name, title, percent in [
            ("Gupta Electronics", "Wired Earphones", "Student offer", 15),
            ("Vikas Stationers", "Arduino Uno R3 (Compatible)", "Project week", 10),
            ("Bansal Traditional Mithai", None, "Festival sweets", 10)]:
        shop = Shop.query.filter_by(name=shop_name).first()
        if not shop:
            continue
        product = Product.query.filter_by(shop_id=shop.id, name=product_name).first() if product_name else None
        db.session.add(Offer(shop_id=shop.id, product_id=product.id if product else None, title=title,
                             discount_percent=percent, start_date=today, end_date=today + timedelta(days=60)))


def add_history():
    """Past sales, so branch reports are not empty."""
    rng = random.Random(7)
    amit = User.query.filter_by(email="amit@example.com").first()
    if not amit:
        return
    serial = 0
    for shop_name, count in [("Gupta Electronics", 14), ("Mobile Point", 9), ("Vikas Stationers", 6)]:
        shop = Shop.query.filter_by(name=shop_name).first()
        products = shop.products.order_by(Product.id).all() if shop else []
        for _ in range(count if products else 0):
            serial += 1
            product = rng.choice(products)
            asked = now() - timedelta(days=rng.randint(1, 27), hours=rng.randint(0, 8))
            done = asked + timedelta(minutes=rng.randint(25, 170))
            sale = Reservation(
                customer_id=amit.id, shop_id=shop.id, product_id=product.id, quantity=rng.choice([1, 1, 1, 2]),
                status=ReservationStatus.FULFILLED, fulfilment_type="PICKUP", note="Demo history",
                unit_price_snapshot=product.price, payment_method=PaymentMethod.PAY_AT_SHOP,
                payment_status=PaymentStatus.NOT_APPLICABLE, receipt_number=f"NC-DEMO-{serial:04d}",
                requested_at=asked, confirmed_at=asked + timedelta(minutes=6),
                ready_at=asked + timedelta(minutes=15), completed_at=done, expires_at=asked + timedelta(hours=24))
            db.session.add(sale)
    db.session.flush()


def add_searches():
    if SearchLog.query.count() < 5:
        rng = random.Random(11)
        for words, category, count, in_stock in SEARCHES:
            # The same shortened form real searches are stored in.
            term = " ".join(query_service.parse(words)["terms"]) or words
            for _ in range(count):
                db.session.add(SearchLog(term=term, category_name=category, result_count=in_stock,
                                         in_stock_count=in_stock,
                                         created_at=now() - timedelta(days=rng.randint(0, 13), hours=rng.randint(0, 9))))
    if not ProductRequest.query.first():
        for email in ("priya@example.com", "amit@example.com"):
            person = User.query.filter_by(email=email).first()
            for name in REQUESTS[: 3 if email.startswith("priya") else 2]:
                if person:
                    db.session.add(ProductRequest(customer_id=person.id, product_name=name,
                                                  normalized_name=ProductRequest.normalize(name),
                                                  latitude=25.1417, longitude=85.5350, locality="Sheikhpura"))


def fill_online():
    for offer in OnlineOffer.query.filter_by(is_demo=True):
        offer.return_policy = offer.return_policy or "7 day return by courier"
        offer.warranty = offer.warranty or "Brand warranty"


def run():
    """Needs an application context. Commits once, at the end."""
    fill_shops()
    fill_products()
    add_offers()
    if add_owner():
        add_history()
    add_searches()
    fill_online()
    db.session.commit()
    print(f"Demo details ready: {StockMovement.query.count()} stock entries, {Offer.query.count()} offers.")


if __name__ == "__main__":
    app = create_app()
    with app.app_context():
        if not Shop.query.first():
            raise SystemExit("No shops yet. Run python seed.py first.")
        run()
