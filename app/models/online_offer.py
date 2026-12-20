"""Online/marketplace offers used by the local-vs-online comparison.

IMPORTANT — data provenance (spec: "ONLINE MARKETPLACE DATA"):
NearCart has no authorized marketplace API integration and does not scrape
any retailer. Every row in this table is seeded DEMO data and carries
`is_demo=True`, which the UI surfaces as an explicit "Demo data" label.
The model is shaped like a real marketplace response so an authorized
integration can populate it later without a schema change — at that point
those rows would be written with `is_demo=False` and a real `source`.
"""
from datetime import datetime, timezone

from app.extensions import db


def utcnow():
    return datetime.now(timezone.utc)


class OnlineOffer(db.Model):
    __tablename__ = "online_offers"

    id = db.Column(db.Integer, primary_key=True)

    # Free-text product name this offer is matched against. Kept as text
    # (rather than a Product FK) because an online listing is not one of a
    # shop's own products — matching is by name, same as product search.
    product_name = db.Column(db.String(150), nullable=False, index=True)
    brand = db.Column(db.String(80), nullable=True)

    marketplace = db.Column(db.String(80), nullable=False)
    seller_rating = db.Column(db.Float, nullable=True)

    price = db.Column(db.Float, nullable=False)
    delivery_fee = db.Column(db.Float, default=0.0)
    # Whole days until delivery; 1 = tomorrow. Used for the "fastest" and
    # "need it today" decision modes.
    delivery_days = db.Column(db.Integer, default=2)

    return_policy = db.Column(db.String(120), nullable=True)
    warranty = db.Column(db.String(120), nullable=True)

    url = db.Column(db.String(255), nullable=True)

    #: Always True for seeded rows. The comparison UI must label any offer
    #: with this flag as demo data rather than presenting it as live.
    is_demo = db.Column(db.Boolean, default=True, nullable=False)
    source = db.Column(db.String(40), default="SEED_DEMO")

    created_at = db.Column(db.DateTime, default=utcnow)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow)

    @property
    def effective_price(self):
        """What the customer actually pays: listed price + delivery fee.
        This is the number the comparison ranks on, not the sticker price."""
        return round((self.price or 0) + (self.delivery_fee or 0), 2)

    @property
    def delivery_label(self):
        days = self.delivery_days if self.delivery_days is not None else 2
        if days <= 0:
            return "Today"
        if days == 1:
            return "Tomorrow"
        return f"{days} days"

    def __repr__(self):
        return f"<OnlineOffer {self.product_name} @ {self.marketplace}>"
