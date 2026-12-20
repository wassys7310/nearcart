"""Lookup for online/marketplace offers shown beside local options.

Isolated behind this module so an authorized marketplace API can replace
the query later without touching controllers or templates. Today it reads
only the seeded DEMO rows in `online_offers` (see the model docstring) —
NearCart does not scrape retailers and has no live marketplace feed.
"""
from sqlalchemy import or_, and_

from app.models.online_offer import OnlineOffer
from app.services import query_service


def offers_for(terms, limit=6):
    """Online offers matching the search words, cheapest total cost first."""
    if not terms:
        return []
    columns = [OnlineOffer.product_name, OnlineOffer.brand]
    offers = OnlineOffer.query.filter(and_(*[
        or_(*[col.ilike(f"%{word}%") for word in query_service.expand(term) for col in columns])
        for term in terms])).limit(limit * 3).all()
    offers.sort(key=lambda o: o.effective_price)
    return offers[:limit]


def has_demo_offers(offers):
    """True when any shown offer is seeded demo data, so the UI can label it."""
    return any(o.is_demo for o in offers)
