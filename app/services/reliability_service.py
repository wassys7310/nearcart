"""Merchant stock reliability — the metric behind NearCart's trust promise.

Deliberately EXPLAINABLE (spec: "Avoid meaningless mysterious scores").
A shop's band is derived from three signals that are all real database
counts, and every component is returned alongside the band so the UI can
show the customer/admin exactly why a shop scored what it did:

  1. Stock freshness    — how recently the shop confirmed its stock counts
  2. Accuracy reports   — customer reports of wrong stock/price/product
  3. Fulfilment rate    — reservations collected vs. rejected/expired

Nothing here predicts or infers. A shop with no history is reported as
"Not enough data" rather than being given a default score, because
inventing a rating for a new merchant would be exactly the fake-data
problem the spec forbids.
"""
from datetime import datetime, timezone, timedelta

from sqlalchemy import func

from app.extensions import db
from app.constants import (ReportType, ReportStatus, ReservationStatus,
                           ProductStatus, VerificationStatus)
from app.models.report import Report
from app.models.product import Product
from app.models.shop import Shop
from app.models.reservation import Reservation


class ReliabilityBand:
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"
    UNKNOWN = "UNKNOWN"          # not enough history to judge

    LABELS = {
        HIGH: "High reliability",
        MEDIUM: "Medium reliability",
        LOW: "Low reliability",
        UNKNOWN: "Not enough data",
    }


#: Window over which reports and reservations are counted.
WINDOW_DAYS = 90

#: A shop needs at least this much activity before we assign a band at all.
MIN_SIGNALS = 3


def _window_start():
    return datetime.now(timezone.utc) - timedelta(days=WINDOW_DAYS)


def _stock_freshness(shop):
    """Share of the shop's inventory-tracked products confirmed recently.

    Returns (fresh_count, tracked_count, ratio|None). ratio is None when the
    shop tracks no inventory — that is an absence of data, not a low score.
    """
    tracked = [p for p in shop.products.filter(Product.status == ProductStatus.ACTIVE).all()
               if p.inventory_enabled and p.stock_quantity is not None]
    if not tracked:
        return 0, 0, None
    fresh = sum(1 for p in tracked if p.stock_confidence in ("HIGH", "MEDIUM"))
    return fresh, len(tracked), fresh / len(tracked)


def _accuracy_reports(shop_id):
    """Open/unresolved customer reports about stock, price or product data."""
    return (Report.query
            .filter(Report.shop_id == shop_id)
            .filter(Report.report_type.in_(ReportType.ACCURACY_TYPES))
            .filter(Report.status.in_([ReportStatus.OPEN, ReportStatus.UNDER_REVIEW]))
            .filter(Report.created_at >= _window_start())
            .count())


def _fulfilment(shop_id):
    """(collected, total_decided, rate|None) for reservations in the window.

    "Decided" excludes reservations still in flight, and excludes customer
    cancellations — a shop shouldn't be penalised for a customer changing
    their mind. Rejections and expiries do count against it.
    """
    counted = [ReservationStatus.FULFILLED, ReservationStatus.REJECTED,
               ReservationStatus.EXPIRED]
    rows = dict(
        db.session.query(Reservation.status, func.count(Reservation.id))
        .filter(Reservation.shop_id == shop_id)
        .filter(Reservation.status.in_(counted))
        .filter(Reservation.requested_at >= _window_start())
        .group_by(Reservation.status).all()
    )
    collected = rows.get(ReservationStatus.FULFILLED, 0)
    total = sum(rows.values())
    if total == 0:
        return 0, 0, None
    return collected, total, collected / total


def shop_reliability(shop):
    """Full, explainable reliability record for one shop."""
    fresh_count, tracked_count, freshness_ratio = _stock_freshness(shop)
    report_count = _accuracy_reports(shop.id)
    collected, decided, fulfilment_rate = _fulfilment(shop.id)

    # How much evidence do we actually have?
    signals = tracked_count + decided + report_count

    components = []
    if freshness_ratio is not None:
        components.append({
            "label": "Stock freshness",
            "detail": f"{fresh_count} of {tracked_count} tracked products confirmed recently",
            "ok": freshness_ratio >= 0.6,
        })
    else:
        components.append({
            "label": "Stock freshness",
            "detail": "No inventory-tracked products",
            "ok": None,
        })

    components.append({
        "label": "Accuracy reports",
        "detail": (f"{report_count} open report{'s' if report_count != 1 else ''} "
                   f"in the last {WINDOW_DAYS} days"),
        "ok": report_count == 0,
    })

    if fulfilment_rate is not None:
        components.append({
            "label": "Reservation fulfilment",
            "detail": f"{collected} of {decided} reservations collected",
            "ok": fulfilment_rate >= 0.7,
        })
    else:
        components.append({
            "label": "Reservation fulfilment",
            "detail": "No completed reservations yet",
            "ok": None,
        })

    band = _band(freshness_ratio, report_count, fulfilment_rate, signals)

    return {
        "shop": shop,
        "band": band,
        "band_label": ReliabilityBand.LABELS[band],
        "components": components,
        "freshness_ratio": freshness_ratio,
        "tracked_products": tracked_count,
        "report_count": report_count,
        "fulfilment_rate": fulfilment_rate,
        "reservations_decided": decided,
    }


def _band(freshness_ratio, report_count, fulfilment_rate, signals):
    """Rule-based banding. Written as explicit rules, not a weighted score,
    so the reason for a band can always be read off the components."""
    if signals < MIN_SIGNALS:
        return ReliabilityBand.UNKNOWN

    # Repeated accuracy complaints dominate — this is the trust proposition.
    if report_count >= 3:
        return ReliabilityBand.LOW
    if fulfilment_rate is not None and fulfilment_rate < 0.5:
        return ReliabilityBand.LOW
    if freshness_ratio is not None and freshness_ratio < 0.3:
        return ReliabilityBand.LOW

    if report_count >= 1:
        return ReliabilityBand.MEDIUM
    if fulfilment_rate is not None and fulfilment_rate < 0.7:
        return ReliabilityBand.MEDIUM
    if freshness_ratio is not None and freshness_ratio < 0.6:
        return ReliabilityBand.MEDIUM

    return ReliabilityBand.HIGH


def all_shop_reliability(limit=200):
    """Reliability for every approved shop, worst first so admin triages
    the problem merchants rather than scrolling past the healthy ones."""
    shops = (Shop.query
             .filter(Shop.verification_status == VerificationStatus.APPROVED)
             .limit(limit).all())
    records = [shop_reliability(s) for s in shops]
    order = {ReliabilityBand.LOW: 0, ReliabilityBand.MEDIUM: 1,
             ReliabilityBand.HIGH: 2, ReliabilityBand.UNKNOWN: 3}
    records.sort(key=lambda r: (order[r["band"]], -r["report_count"]))
    return records


def band_counts(records):
    counts = {b: 0 for b in
              (ReliabilityBand.HIGH, ReliabilityBand.MEDIUM,
               ReliabilityBand.LOW, ReliabilityBand.UNKNOWN)}
    for r in records:
        counts[r["band"]] += 1
    return counts
