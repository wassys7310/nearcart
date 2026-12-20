"""What people search for, kept without any link to who searched.

Only the words, the result count and the area are stored, so demand trends
can be shown without personal records (presentation slides 30 and 31).
"""
from datetime import datetime, timezone

from app.extensions import db


def utcnow():
    return datetime.now(timezone.utc)


class SearchLog(db.Model):
    __tablename__ = "search_logs"

    id = db.Column(db.Integer, primary_key=True)
    term = db.Column(db.String(120), nullable=False, index=True)
    category_name = db.Column(db.String(80), nullable=True)
    result_count = db.Column(db.Integer, nullable=False, default=0)
    in_stock_count = db.Column(db.Integer, nullable=False, default=0)
    created_at = db.Column(db.DateTime, default=utcnow, index=True)
