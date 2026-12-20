"""Customer product requests — "Can't find it? Request this product."

A request is a first-class demand signal: when several customers ask for the
same thing in the same area, shopkeepers see a restocking opportunity and
admin sees a supply gap. Demand is counted from these real rows only; no
figure here is synthetic.

Kept separate from ActivityEvent (which logs views/searches against an
EXISTING shop/product) because a request is precisely the case where no
matching product exists yet, so there is nothing to attach it to.
"""
from datetime import datetime, timezone

from app.extensions import db


def utcnow():
    return datetime.now(timezone.utc)


class RequestStatus:
    OPEN = "OPEN"
    FULFILLED = "FULFILLED"      # a shop has since listed a match
    CLOSED = "CLOSED"            # admin dismissed it

    ALL = [OPEN, FULFILLED, CLOSED]


#: How many open requests for the same normalized product name constitute
#: "high demand". Deliberately low for a local-market MVP, and configurable
#: here rather than sprinkled through templates.
HIGH_DEMAND_THRESHOLD = 3


class ProductRequest(db.Model):
    __tablename__ = "product_requests"

    id = db.Column(db.Integer, primary_key=True)
    customer_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)

    product_name = db.Column(db.String(150), nullable=False, index=True)
    #: Lower-cased, whitespace-collapsed product_name. Stored so demand can be
    #: grouped in SQL without relying on the database's collation rules.
    normalized_name = db.Column(db.String(150), nullable=False, index=True)

    category_id = db.Column(db.Integer, db.ForeignKey("categories.id"), nullable=True)
    description = db.Column(db.Text, nullable=True)

    # Where the customer was searching from, so demand can be read per area.
    latitude = db.Column(db.Float, nullable=True)
    longitude = db.Column(db.Float, nullable=True)
    locality = db.Column(db.String(120), nullable=True)

    status = db.Column(db.String(20), default=RequestStatus.OPEN, index=True)

    created_at = db.Column(db.DateTime, default=utcnow, index=True)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow)

    customer = db.relationship("User")
    category = db.relationship("Category")

    @staticmethod
    def normalize(name):
        return " ".join((name or "").lower().split())

    def __repr__(self):
        return f"<ProductRequest {self.product_name} by {self.customer_id}>"
