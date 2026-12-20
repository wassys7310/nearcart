"""Price history — one row per price change on a product (spec P2 #22 / admin
price monitoring). Written by the shopkeeper edit-product path whenever a
price actually changes, so the admin price-monitoring view is built from real
recorded changes, never reconstructed or guessed.
"""
from datetime import datetime, timezone

from app.extensions import db


def utcnow():
    return datetime.now(timezone.utc)


class PriceHistory(db.Model):
    __tablename__ = "price_history"

    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id"), nullable=False, index=True)
    shop_id = db.Column(db.Integer, db.ForeignKey("shops.id"), nullable=False, index=True)

    old_price = db.Column(db.Float, nullable=True)
    new_price = db.Column(db.Float, nullable=False)
    changed_at = db.Column(db.DateTime, default=utcnow, index=True)

    product = db.relationship("Product")
    shop = db.relationship("Shop")

    @property
    def direction(self):
        if self.old_price is None:
            return "SET"
        if self.new_price > self.old_price:
            return "UP"
        if self.new_price < self.old_price:
            return "DOWN"
        return "SAME"

    @property
    def change_amount(self):
        if self.old_price is None:
            return None
        return round(self.new_price - self.old_price, 2)

    @property
    def change_percent(self):
        if not self.old_price:
            return None
        return round(100 * (self.new_price - self.old_price) / self.old_price, 1)

    def __repr__(self):
        return f"<PriceHistory product={self.product_id} {self.old_price}->{self.new_price}>"
