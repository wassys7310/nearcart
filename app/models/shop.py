import re
from datetime import datetime, timezone

from app.extensions import db
from app.constants import RegistrationMethod, VerificationStatus, ImageType, DocumentType


def utcnow():
    return datetime.now(timezone.utc)


_WEEK = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def _clock(value):
    try:
        return datetime.strptime(value, "%H:%M").time()
    except (TypeError, ValueError):
        return None


def _clock_label(value):
    # lstrip instead of %-I, which Windows does not support.
    return datetime.strptime(value, "%H:%M").strftime("%I:%M %p").lstrip("0")


def _works_today(working_days):
    """Reads "Mon-Sat" or "Mon, Wed, Fri". None when it can't be understood."""
    text = (working_days or "").lower()
    found = re.findall("|".join(_WEEK), text)
    if not found:
        return None
    today = _WEEK[datetime.now().weekday()]
    if len(found) == 2 and re.search(r"-|\u2013|\bto\b", text):
        start, end = _WEEK.index(found[0]), _WEEK.index(found[1])
        span = [_WEEK[(start + i) % 7] for i in range((end - start) % 7 + 1)]
        return today in span
    return today in found


class Shop(db.Model):
    __tablename__ = "shops"

    # Not a column — set dynamically by search_service for distance-ranked
    # results. Declared here so templates can read it unconditionally on
    # shops that were never distance-annotated (e.g. "Discover" listings).
    distance_km = None

    id = db.Column(db.Integer, primary_key=True)
    # The person who runs this shop day to day.
    owner_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    # Set when the shop is one branch of a larger business (Role.OWNER user).
    business_owner_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True, index=True)
    logo = db.Column(db.String(255), nullable=True)
    name = db.Column(db.String(150), nullable=False, index=True)
    description = db.Column(db.Text, nullable=True)
    category_id = db.Column(db.Integer, db.ForeignKey("categories.id"), nullable=False)
    subcategory_id = db.Column(db.Integer, db.ForeignKey("categories.id"), nullable=True)
    # Free-text names used when the merchant picks the "Other" category/subcategory
    # option instead of one of the predefined Category rows (see shopkeeper_controller.register).
    custom_category_name = db.Column(db.String(120), nullable=True)
    custom_subcategory_name = db.Column(db.String(120), nullable=True)

    address = db.Column(db.String(255), nullable=True)
    locality = db.Column(db.String(120), nullable=True, index=True)
    city = db.Column(db.String(120), nullable=True, index=True)
    pincode = db.Column(db.String(10), nullable=True, index=True)
    latitude = db.Column(db.Float, nullable=False, index=True)
    longitude = db.Column(db.Float, nullable=False, index=True)

    phone = db.Column(db.String(20), nullable=True)
    email = db.Column(db.String(120), nullable=True)

    opening_time = db.Column(db.String(10), nullable=True)   # "09:00"
    closing_time = db.Column(db.String(10), nullable=True)   # "21:00"
    working_days = db.Column(db.String(120), nullable=True)  # "Mon-Sat"

    # Merchant/admin-provided convenience info (spec P2 #18/#19). These are
    # NOT auto-detected — the UI labels them as shop-provided. NULL means
    # "not specified" and the UI hides the row rather than guessing.
    parking_type = db.Column(db.String(20), nullable=True)     # see ParkingType
    parking_note = db.Column(db.String(120), nullable=True)    # e.g. "Paid · 150m"
    vehicle_car = db.Column(db.String(20), nullable=True)      # see AccessLevel
    vehicle_bike = db.Column(db.String(20), nullable=True)
    vehicle_walking = db.Column(db.String(20), nullable=True)
    entrance_note = db.Column(db.String(160), nullable=True)   # "Blue shutter next to the bank"

    # Shopkeeper's own "how busy are we" update; see crowd_status.
    crowd_level = db.Column(db.String(20), nullable=True)
    crowd_wait_minutes = db.Column(db.Integer, nullable=True)
    crowd_updated_at = db.Column(db.DateTime, nullable=True)

    registration_method = db.Column(db.String(10), default=RegistrationMethod.SELF)
    verification_status = db.Column(
        db.String(30), default=VerificationStatus.PENDING, index=True
    )
    verification_notes = db.Column(db.Text, nullable=True)
    verified_at = db.Column(db.DateTime, nullable=True)

    delivery_enabled = db.Column(db.Boolean, default=False)

    created_at = db.Column(db.DateTime, default=utcnow)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow)

    owner = db.relationship("User", back_populates="shops", foreign_keys=[owner_id])
    business_owner = db.relationship("User", foreign_keys=[business_owner_id])
    holidays = db.relationship("ShopHoliday", backref="shop", lazy="dynamic",
                               cascade="all, delete-orphan")
    category = db.relationship("Category", foreign_keys=[category_id])
    subcategory = db.relationship("Category", foreign_keys=[subcategory_id])

    offerings = db.relationship("BusinessOffering", backref="shop", lazy="dynamic",
                                 cascade="all, delete-orphan")
    products = db.relationship("Product", backref="shop", lazy="dynamic",
                                cascade="all, delete-orphan")
    services = db.relationship("Service", backref="shop", lazy="dynamic",
                                cascade="all, delete-orphan")
    documents = db.relationship("ShopDocument", backref="shop", lazy="dynamic",
                                 cascade="all, delete-orphan")
    images = db.relationship("ShopImage", backref="shop", lazy="dynamic",
                              cascade="all, delete-orphan")
    reviews = db.relationship("Review", backref="shop", lazy="dynamic",
                               cascade="all, delete-orphan")
    recommendations = db.relationship("Recommendation", backref="shop", lazy="dynamic",
                                       cascade="all, delete-orphan")

    @property
    def is_verified(self):
        return self.verification_status == VerificationStatus.APPROVED

    @property
    def rating_average(self):
        from app.models.review import Review
        from app.constants import ReviewStatus
        ratings = [r.rating for r in self.reviews.filter_by(status=ReviewStatus.ACTIVE)]
        if not ratings:
            return None
        return round(sum(ratings) / len(ratings), 1)

    @property
    def review_count(self):
        from app.constants import ReviewStatus
        return self.reviews.filter_by(status=ReviewStatus.ACTIVE).count()

    @property
    def recommendation_percentage(self):
        recs = self.recommendations.all()
        if len(recs) < 3:
            # Not enough verified sample size to show a confident number (doc #76).
            return None
        recommended = sum(1 for r in recs if r.recommended)
        return round(100 * recommended / len(recs))

    @property
    def todays_holiday(self):
        """The holiday row for today, or None."""
        from datetime import date
        return self.holidays.filter_by(date=date.today()).first()

    @property
    def closed_today(self):
        """True on a declared holiday or outside the working days."""
        if self.todays_holiday:
            return True
        return _works_today(self.working_days) is False

    @property
    def is_open_now(self):
        """None when hours aren't set (unknown), else True/False. Parses the
        simple "HH:MM" strings the merchant enters — no timezone handling
        beyond the server's local clock, which matches the rest of this
        prototype's opening_time/closing_time usage."""
        opens, closes = _clock(self.opening_time), _clock(self.closing_time)
        if not opens or not closes:
            return None
        if self.closed_today:
            return False
        now = datetime.now().time()
        if opens <= closes:
            return opens <= now <= closes
        # Overnight hours, e.g. 20:00 - 02:00
        return now >= opens or now <= closes

    @property
    def hours_label(self):
        """Human 'Closes at 9:00 PM' / 'Opens at 9:00 AM' line, or None."""
        is_open = self.is_open_now
        if is_open is None:
            return None
        if is_open:
            return f"Closes at {_clock_label(self.closing_time)}"
        if self.closed_today:
            holiday = self.todays_holiday
            return f"Closed today ({holiday.reason})" if holiday and holiday.reason else "Closed today"
        return f"Opens at {_clock_label(self.opening_time)}"

    @property
    def hours_range_label(self):
        if not _clock(self.opening_time) or not _clock(self.closing_time):
            return None
        return f"{_clock_label(self.opening_time)} to {_clock_label(self.closing_time)}"

    @property
    def parking_label(self):
        """Combined parking display, or None when not specified."""
        from app.constants import ParkingType
        if not self.parking_type:
            return None
        base = ParkingType.LABELS.get(self.parking_type)
        if not base:
            return None
        if self.parking_note:
            return f"{base} · {self.parking_note}"
        return base

    @property
    def vehicle_access(self):
        """List of (mode, level, label) tuples for set modes only."""
        from app.constants import AccessLevel
        out = []
        for mode, value in (("Car", self.vehicle_car), ("Bike", self.vehicle_bike),
                            ("Walking", self.vehicle_walking)):
            if value and value in AccessLevel.LABELS:
                out.append((mode, value, AccessLevel.LABELS[value]))
        return out

    @property
    def crowd_is_manual(self):
        """True while the shopkeeper's own status update is recent enough."""
        from app.constants import CrowdStatus
        if self.crowd_level not in CrowdStatus.ALL or not self.crowd_updated_at:
            return False
        updated = self.crowd_updated_at
        if updated.tzinfo is None:
            updated = updated.replace(tzinfo=timezone.utc)
        return (utcnow() - updated).total_seconds() <= CrowdStatus.MANUAL_VALID_MINUTES * 60

    @property
    def crowd_status(self):
        """Estimated busyness: LOW / MODERATE / BUSY, or None when closed.

        A recent update from the shopkeeper wins. Otherwise it is worked out
        from reservations waiting for pickup. Either way it is an ESTIMATE,
        never a count of people, and the UI labels it that way."""
        from app.constants import CrowdStatus
        if self.is_open_now is False:
            return None
        if self.crowd_is_manual:
            return self.crowd_level
        active = self._crowd_active_count(self.id)
        if active >= CrowdStatus.BUSY_THRESHOLD:
            return CrowdStatus.BUSY
        if active >= CrowdStatus.MODERATE_THRESHOLD:
            return CrowdStatus.MODERATE
        return CrowdStatus.LOW

    @property
    def crowd_label(self):
        from app.constants import CrowdStatus
        return CrowdStatus.LABELS.get(self.crowd_status)

    @property
    def wait_minutes(self):
        """Estimated minutes of waiting at the counter, or None when closed."""
        from app.constants import CrowdStatus
        level = self.crowd_status
        if level is None:
            return None
        if self.crowd_is_manual and self.crowd_wait_minutes is not None:
            return self.crowd_wait_minutes
        return CrowdStatus.WAIT_MINUTES[level]

    @staticmethod
    def _crowd_active_count(shop_id):
        from app.constants import ReservationStatus
        from app.models.reservation import Reservation
        return (Reservation.query
                .filter(Reservation.shop_id == shop_id)
                .filter(Reservation.status.in_([ReservationStatus.CONFIRMED,
                                                ReservationStatus.READY]))
                .count())

    @property
    def display_category_name(self):
        if self.custom_category_name:
            return self.custom_category_name
        return self.category.name if self.category else None

    @property
    def display_subcategory_name(self):
        if self.custom_subcategory_name:
            return self.custom_subcategory_name
        return self.subcategory.name if self.subcategory else None

    @property
    def front_image(self):
        img = self.images.filter_by(image_type=ImageType.FRONT).first()
        return img.image_path if img else None

    def __repr__(self):
        return f"<Shop {self.name}>"


class ShopHoliday(db.Model):
    """A day the shop stays closed regardless of its usual hours."""
    __tablename__ = "shop_holidays"

    id = db.Column(db.Integer, primary_key=True)
    shop_id = db.Column(db.Integer, db.ForeignKey("shops.id"), nullable=False, index=True)
    date = db.Column(db.Date, nullable=False, index=True)
    reason = db.Column(db.String(120), nullable=True)


class ShopDocument(db.Model):
    __tablename__ = "shop_documents"

    id = db.Column(db.Integer, primary_key=True)
    shop_id = db.Column(db.Integer, db.ForeignKey("shops.id"), nullable=False)
    document_type = db.Column(db.String(30), default=DocumentType.OTHER)
    document_number = db.Column(db.String(80), nullable=True)
    document_file = db.Column(db.String(255), nullable=False)
    uploaded_at = db.Column(db.DateTime, default=utcnow)
    verified_at = db.Column(db.DateTime, nullable=True)


class ShopImage(db.Model):
    __tablename__ = "shop_images"

    id = db.Column(db.Integer, primary_key=True)
    shop_id = db.Column(db.Integer, db.ForeignKey("shops.id"), nullable=False)
    image_type = db.Column(db.String(20), default=ImageType.OTHER)
    image_path = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow)


class BusinessOffering(db.Model):
    """Lightweight 'what does this shop sell' entry — exists independently of
    a detailed, priced Product row (doc section 22: catalogue vs. detailed listing)."""
    __tablename__ = "business_offerings"

    id = db.Column(db.Integer, primary_key=True)
    shop_id = db.Column(db.Integer, db.ForeignKey("shops.id"), nullable=False)
    name = db.Column(db.String(120), nullable=False)
    type = db.Column(db.String(20), default="PRODUCT")  # PRODUCT / SERVICE
    category = db.Column(db.String(80), nullable=True)
    description = db.Column(db.String(255), nullable=True)
