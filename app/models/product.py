from datetime import datetime, timezone

from app.extensions import db
from app.constants import ProductStatus, AvailabilityStatus, StockConfidence


def utcnow():
    return datetime.now(timezone.utc)


class Product(db.Model):
    __tablename__ = "products"

    distance_km = None  # set dynamically by search_service; see Shop.distance_km

    id = db.Column(db.Integer, primary_key=True)
    shop_id = db.Column(db.Integer, db.ForeignKey("shops.id"), nullable=False, index=True)
    name = db.Column(db.String(150), nullable=False, index=True)
    brand = db.Column(db.String(80), nullable=True)
    category_id = db.Column(db.Integer, db.ForeignKey("categories.id"), nullable=True, index=True)
    description = db.Column(db.Text, nullable=True)
    image = db.Column(db.String(255), nullable=True)
    model = db.Column(db.String(80), nullable=True)
    # One "Name: value" pair per line, e.g. "Power: 25W".
    specifications = db.Column(db.Text, nullable=True)
    warranty = db.Column(db.String(120), nullable=True)

    price = db.Column(db.Float, nullable=True)
    discount_percent = db.Column(db.Float, nullable=True)
    sale_tag = db.Column(db.String(40), nullable=True)

    barcode = db.Column(db.String(64), nullable=True, index=True)
    sku = db.Column(db.String(64), nullable=True)

    inventory_enabled = db.Column(db.Boolean, default=False)
    availability_status = db.Column(db.String(20), default=AvailabilityStatus.UNKNOWN)
    status = db.Column(db.String(20), default=ProductStatus.ACTIVE)

    # Real inventory (only meaningful when inventory_enabled=True). NULL
    # stock_quantity means "not tracked" — every read path must treat that
    # as "fall back to availability_status" rather than "zero stock".
    stock_quantity = db.Column(db.Integer, nullable=True)
    reserved_quantity = db.Column(db.Integer, nullable=False, default=0)
    stock_updated_at = db.Column(db.DateTime, nullable=True)
    stock_update_source = db.Column(db.String(20), nullable=True)  # SHOPKEEPER / SYSTEM
    # Below this available quantity the product shows a low-stock alert to the
    # merchant (spec P3 #24). Merchant-configurable; default 3.
    low_stock_threshold = db.Column(db.Integer, nullable=False, default=3)

    price_updated_at = db.Column(db.DateTime, default=utcnow)
    created_at = db.Column(db.DateTime, default=utcnow)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow)

    category = db.relationship("Category")
    reviews = db.relationship("Review", backref="product", lazy="dynamic")

    @property
    def discounted_price(self):
        """The price a customer pays today. This is the only place discounts
        are applied, so search, comparison, reservations and receipts agree."""
        if self.price is None:
            return None
        percent = self.effective_discount_percent
        if percent:
            return round(self.price * (1 - percent / 100), 2)
        return self.price

    @property
    def live_offer(self):
        """Best offer running today for this product, or None."""
        from app.services.offer_service import best_live_offer
        return best_live_offer(self)

    @property
    def effective_discount_percent(self):
        """The product's own discount or its live offer, whichever is larger.
        They are never added together."""
        offer = self.live_offer
        return max(self.discount_percent or 0, offer.discount_percent if offer else 0)

    @property
    def spec_list(self):
        """Specifications as (name, value) pairs."""
        pairs = []
        for line in (self.specifications or "").splitlines():
            name, sep, value = line.partition(":")
            if sep and name.strip() and value.strip():
                pairs.append((name.strip(), value.strip()))
            elif line.strip():
                pairs.append(("", line.strip()))
        return pairs

    @property
    def tracks_inventory(self):
        return bool(self.inventory_enabled) and self.stock_quantity is not None

    @property
    def available_quantity(self):
        """Available = stock - reserved, floored at 0. None when this
        product doesn't track real inventory (caller should fall back to
        availability_status in that case)."""
        if not self.tracks_inventory:
            return None
        return max(0, (self.stock_quantity or 0) - (self.reserved_quantity or 0))

    @property
    def stock_confidence(self):
        """None when there's nothing to be confident about (not tracked)."""
        if not self.tracks_inventory or not self.stock_updated_at:
            return StockConfidence.STALE if self.tracks_inventory else None
        updated = self.stock_updated_at
        if updated.tzinfo is None:
            updated = updated.replace(tzinfo=timezone.utc)
        age_minutes = (utcnow() - updated).total_seconds() / 60.0
        for max_age, level in StockConfidence.THRESHOLDS:
            if age_minutes <= max_age:
                return level
        return StockConfidence.STALE

    @property
    def stock_confidence_label(self):
        level = self.stock_confidence
        return StockConfidence.LABELS.get(level) if level else None

    @property
    def stock_confidence_badge(self):
        level = self.stock_confidence
        return StockConfidence.BADGES.get(level) if level else None

    @property
    def is_in_stock(self):
        """Single source of truth for "can this be reserved right now?"
        used by search, product detail and reservation creation alike."""
        if self.tracks_inventory:
            return (self.available_quantity or 0) > 0
        return self.availability_status != AvailabilityStatus.UNAVAILABLE

    @property
    def is_low_stock(self):
        """True when tracked and available is at/below the merchant's
        threshold but not zero. Zero is out-of-stock, handled separately."""
        if not self.tracks_inventory:
            return False
        avail = self.available_quantity or 0
        return 0 < avail <= (self.low_stock_threshold or 3)

    @property
    def rating_average(self):
        from app.constants import ReviewStatus
        ratings = [r.rating for r in self.reviews.filter_by(status=ReviewStatus.ACTIVE)]
        if not ratings:
            return None
        return round(sum(ratings) / len(ratings), 1)

    @property
    def review_count(self):
        from app.constants import ReviewStatus
        return self.reviews.filter_by(status=ReviewStatus.ACTIVE).count()

    def __repr__(self):
        return f"<Product {self.name} @ shop {self.shop_id}>"
