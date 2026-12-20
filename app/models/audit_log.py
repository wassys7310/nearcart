"""Who did what: reservation, shop, role and moderation actions."""
from datetime import datetime, timezone

from app.extensions import db


def utcnow():
    return datetime.now(timezone.utc)


class AuditLog(db.Model):
    __tablename__ = "audit_logs"

    id = db.Column(db.Integer, primary_key=True)
    # Empty when the system acted on its own, e.g. an expired reservation.
    actor_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True, index=True)
    shop_id = db.Column(db.Integer, db.ForeignKey("shops.id"), nullable=True, index=True)
    action = db.Column(db.String(40), nullable=False, index=True)
    detail = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, index=True)

    actor = db.relationship("User")
    shop = db.relationship("Shop")
