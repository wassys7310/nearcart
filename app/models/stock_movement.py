"""Stock history: one row for every change to a product's physical count.

Rows are only ever added, so the list doubles as an audit trail of who
changed what, when and how (presentation slides 26 and 37).
"""
from datetime import datetime, timezone

from app.extensions import db
from app.constants import StockMovementType


def utcnow():
    return datetime.now(timezone.utc)


class StockMovement(db.Model):
    __tablename__ = "stock_movements"

    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id"), nullable=False, index=True)
    shop_id = db.Column(db.Integer, db.ForeignKey("shops.id"), nullable=False, index=True)
    change = db.Column(db.Integer, nullable=False)
    stock_after = db.Column(db.Integer, nullable=False)
    source = db.Column(db.String(20), nullable=False)
    note = db.Column(db.String(160), nullable=True)
    # Empty for changes made by the system itself.
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    reservation_id = db.Column(db.Integer, db.ForeignKey("reservations.id"), nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, index=True)

    product = db.relationship("Product")
    shop = db.relationship("Shop")
    user = db.relationship("User")

    @property
    def source_label(self):
        return StockMovementType.LABELS.get(self.source, self.source)
