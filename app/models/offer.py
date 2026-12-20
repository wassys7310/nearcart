"""Shopkeeper offers/discounts (spec P3 #25).

An offer is a time-bounded discount a merchant creates on one of their own
products. It is "active" only within its date window AND while flagged
active, so the customer-facing display never shows an expired or future
offer. Nothing here fabricates a discount — an offer exists only because a
merchant created it.
"""
from datetime import datetime, timezone, date

from app.extensions import db


def utcnow():
    return datetime.now(timezone.utc)


class Offer(db.Model):
    __tablename__ = "offers"

    id = db.Column(db.Integer, primary_key=True)
    shop_id = db.Column(db.Integer, db.ForeignKey("shops.id"), nullable=False, index=True)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id"), nullable=True, index=True)

    title = db.Column(db.String(120), nullable=False)
    discount_percent = db.Column(db.Float, nullable=False)

    start_date = db.Column(db.Date, nullable=True)
    end_date = db.Column(db.Date, nullable=True)

    is_active = db.Column(db.Boolean, default=True, nullable=False)

    created_at = db.Column(db.DateTime, default=utcnow)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow)

    shop = db.relationship("Shop")
    product = db.relationship("Product")

    @property
    def is_live(self):
        """True only when active AND today is within the date window.
        The customer UI shows offers where this is true — never expired or
        not-yet-started ones."""
        if not self.is_active:
            return False
        today = date.today()
        if self.start_date and today < self.start_date:
            return False
        if self.end_date and today > self.end_date:
            return False
        return True

    @property
    def status_label(self):
        if not self.is_active:
            return "Inactive"
        today = date.today()
        if self.start_date and today < self.start_date:
            return "Scheduled"
        if self.end_date and today > self.end_date:
            return "Ended"
        return "Live"

    def __repr__(self):
        return f"<Offer {self.title} {self.discount_percent}% shop={self.shop_id}>"
