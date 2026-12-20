"""Writes the audit trail. Callers own the commit, so an entry is only kept
when the action it describes is kept."""
from flask import has_request_context
from flask_login import current_user

from app.extensions import db
from app.models.audit_log import AuditLog

LABELS = {
    "RESERVATION_CONFIRMED": "Confirmed a reservation",
    "RESERVATION_REJECTED": "Rejected a reservation",
    "RESERVATION_READY": "Marked an order ready",
    "RESERVATION_COLLECTED": "Completed a collection",
    "RESERVATION_CANCELLED": "Cancelled a reservation",
    "RESERVATION_EXPIRED": "Reservation expired, stock released",
    "STOCK_CHANGED": "Changed stock",
    "PRICE_CHANGED": "Changed a price",
    "SHOP_VERIFICATION": "Decided a shop verification",
    "SHOP_SUSPENDED": "Suspended a shop",
    "SHOP_OWNER_SET": "Changed a shop's business owner",
    "BRANCH_ADDED": "Added a branch",
    "USER_STATUS": "Changed an account's status",
    "USER_ROLE": "Changed an account's role",
    "LISTING_HIDDEN": "Hid a product listing",
    "LISTING_RESTORED": "Restored a product listing",
    "REVIEW_REMOVED": "Removed a review",
    "REVIEW_RESTORED": "Restored a review",
    "REPORT_UPDATED": "Updated a report",
    "BACKUP": "Backed up the database",
}


def actor_id():
    if has_request_context() and current_user.is_authenticated:
        return current_user.id
    return None


def record(action, detail=None, shop_id=None, by_system=False):
    db.session.add(AuditLog(
        actor_id=None if by_system else actor_id(),
        action=action, detail=(detail or "")[:255] or None, shop_id=shop_id))


def recent(limit=100, shop_ids=None, action=None):
    q = AuditLog.query
    if shop_ids is not None:
        q = q.filter(AuditLog.shop_id.in_(shop_ids))
    if action:
        q = q.filter_by(action=action)
    return q.order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).limit(limit).all()
