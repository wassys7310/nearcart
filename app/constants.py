"""Controlled enums/constants for state machines used across the app."""


class Role:
    CUSTOMER = "customer"
    SHOPKEEPER = "shopkeeper"
    ADMIN = "admin"
    DELIVERY_PARTNER = "delivery_partner"
    OWNER = "owner"  # business owner overseeing several branches

    ALL = [CUSTOMER, SHOPKEEPER, OWNER, DELIVERY_PARTNER, ADMIN]

    LABELS = {
        CUSTOMER: "Customer",
        SHOPKEEPER: "Shopkeeper",
        OWNER: "Business owner",
        DELIVERY_PARTNER: "Delivery partner",
        ADMIN: "Admin",
    }


class RegistrationMethod:
    SELF = "SELF"
    AGENT = "AGENT"


class VerificationStatus:
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    CORRECTION_REQUIRED = "CORRECTION_REQUIRED"
    SUSPENDED = "SUSPENDED"

    ALL = [PENDING, APPROVED, REJECTED, CORRECTION_REQUIRED, SUSPENDED]


class ProductStatus:
    ACTIVE = "ACTIVE"
    INACTIVE = "INACTIVE"
    # Hidden by an administrator for breaking the rules. Public queries only
    # read ACTIVE rows, and the shop cannot re-enable a blocked listing.
    BLOCKED = "BLOCKED"


class AvailabilityStatus:
    UNKNOWN = "UNKNOWN"
    AVAILABLE = "AVAILABLE"
    UNAVAILABLE = "UNAVAILABLE"

    ALL = [UNKNOWN, AVAILABLE, UNAVAILABLE]


class StockConfidence:
    """How much a customer should trust a product's stock number, based on
    how long ago a shopkeeper last confirmed it (spec: "show how fresh stock
    information is rather than pretending every small shop has real-time
    inventory"). Purely a function of stock_updated_at — never a claim of
    live/real-time inventory."""
    HIGH = "HIGH"       # confirmed within the last hour
    MEDIUM = "MEDIUM"    # confirmed within the last day
    LOW = "LOW"          # confirmed within the last 3 days
    STALE = "STALE"      # older than 3 days, or never confirmed

    LABELS = {
        HIGH: "Updated recently",
        MEDIUM: "Updated a few hours ago",
        LOW: "Information may be outdated",
        STALE: "Needs confirmation",
    }

    #: Customer-facing three-level badge (presentation slide 14).
    BADGES = {
        HIGH: "High confidence",
        MEDIUM: "Medium confidence",
        LOW: "Low confidence",
        STALE: "Low confidence",
    }

    # (max age in minutes, confidence level) — first match wins.
    THRESHOLDS = [
        (60, HIGH),
        (24 * 60, MEDIUM),
        (3 * 24 * 60, LOW),
    ]


class ReservationStatus:
    PENDING = "PENDING"
    CONFIRMED = "CONFIRMED"
    READY = "READY"
    FULFILLED = "FULFILLED"
    CANCELLED = "CANCELLED"
    REJECTED = "REJECTED"
    EXPIRED = "EXPIRED"

    # Explicit allowed transitions (state machine, doc section 64/30/23).
    # CONFIRMED/READY -> EXPIRED is the automatic pickup-countdown timeout
    # (see reservation_service.expire_overdue).
    TRANSITIONS = {
        PENDING: {CONFIRMED, REJECTED, CANCELLED, EXPIRED},
        CONFIRMED: {READY, CANCELLED, EXPIRED},
        READY: {FULFILLED, CANCELLED, EXPIRED},
        FULFILLED: set(),
        CANCELLED: set(),
        REJECTED: set(),
        EXPIRED: set(),
    }


class PaymentMethod:
    PAY_AT_SHOP = "PAY_AT_SHOP"
    PAY_ONLINE_DEMO = "PAY_ONLINE_DEMO"

    ALL = [PAY_AT_SHOP, PAY_ONLINE_DEMO]


class PaymentStatus:
    NOT_APPLICABLE = "NOT_APPLICABLE"
    PENDING = "PENDING"
    PAID_DEMO = "PAID_DEMO"


class FulfilmentType:
    PICKUP = "PICKUP"
    DELIVERY = "DELIVERY"


class DeliveryStatus:
    REQUESTED = "REQUESTED"
    ASSIGNED = "ASSIGNED"
    ACCEPTED = "ACCEPTED"
    AT_SHOP = "AT_SHOP"
    PICKED_UP = "PICKED_UP"
    OUT_FOR_DELIVERY = "OUT_FOR_DELIVERY"
    DELIVERED = "DELIVERED"
    CANCELLED = "CANCELLED"

    TRANSITIONS = {
        REQUESTED: {ASSIGNED, CANCELLED},
        ASSIGNED: {ACCEPTED, CANCELLED},
        ACCEPTED: {AT_SHOP, CANCELLED},
        AT_SHOP: {PICKED_UP, CANCELLED},
        PICKED_UP: {OUT_FOR_DELIVERY},
        OUT_FOR_DELIVERY: {DELIVERED},
        DELIVERED: set(),
        CANCELLED: set(),
    }


class ImageType:
    FRONT = "FRONT"
    INTERIOR = "INTERIOR"
    OWNER = "OWNER"
    SIGNBOARD = "SIGNBOARD"
    OTHER = "OTHER"


class DocumentType:
    PAN = "PAN"
    GST = "GST"
    SHOP_REGISTRATION = "SHOP_REGISTRATION"
    OTHER = "OTHER"


class ReviewTargetType:
    SHOP = "SHOP"
    PRODUCT = "PRODUCT"
    SERVICE = "SERVICE"


class ReviewStatus:
    ACTIVE = "ACTIVE"
    REPORTED = "REPORTED"
    UNDER_REVIEW = "UNDER_REVIEW"
    REMOVED = "REMOVED"


class ReportStatus:
    OPEN = "OPEN"
    UNDER_REVIEW = "UNDER_REVIEW"
    RESOLVED = "RESOLVED"
    DISMISSED = "DISMISSED"


class ReportType:
    # Stock/price accuracy reports feed merchant reliability scoring
    # (see services/reliability_service.py), so they are first-class types
    # rather than free-text "other" reports.
    WRONG_STOCK = "WRONG_STOCK"
    SHOP_CLOSED = "SHOP_CLOSED"
    WRONG_BUSINESS = "WRONG_BUSINESS"
    WRONG_LOCATION = "WRONG_LOCATION"
    WRONG_PRICE = "WRONG_PRICE"
    INCORRECT_PRODUCT = "INCORRECT_PRODUCT"
    FAKE_LISTING = "FAKE_LISTING"
    SPAM = "SPAM"
    INAPPROPRIATE_REVIEW = "INAPPROPRIATE_REVIEW"
    DUPLICATE_LISTING = "DUPLICATE_LISTING"
    DEFECTIVE_ITEM = "DEFECTIVE_ITEM"
    WRONG_ITEM = "WRONG_ITEM"
    WARRANTY_ISSUE = "WARRANTY_ISSUE"

    #: Complaints about something the customer bought, sent from a receipt.
    ORDER_TYPES = [DEFECTIVE_ITEM, WRONG_ITEM, WARRANTY_ISSUE, WRONG_PRICE]

    ALL = [
        WRONG_STOCK, SHOP_CLOSED, WRONG_BUSINESS, WRONG_LOCATION, WRONG_PRICE,
        INCORRECT_PRODUCT, FAKE_LISTING, SPAM, INAPPROPRIATE_REVIEW,
        DUPLICATE_LISTING, DEFECTIVE_ITEM, WRONG_ITEM, WARRANTY_ISSUE,
    ]

    #: Types that count against a merchant's stock/price accuracy record.
    #: Only these affect reliability — spam or review complaints do not.
    ACCURACY_TYPES = [WRONG_STOCK, WRONG_PRICE, INCORRECT_PRODUCT]

    LABELS = {
        WRONG_STOCK: "Stock information is wrong",
        SHOP_CLOSED: "Shop was closed",
        WRONG_PRICE: "Price is wrong",
        INCORRECT_PRODUCT: "Product details are wrong",
        WRONG_BUSINESS: "Wrong business",
        WRONG_LOCATION: "Wrong location",
        FAKE_LISTING: "Fake listing",
        SPAM: "Spam",
        INAPPROPRIATE_REVIEW: "Inappropriate review",
        DUPLICATE_LISTING: "Duplicate listing",
        DEFECTIVE_ITEM: "Item is faulty or damaged",
        WRONG_ITEM: "I got the wrong item",
        WARRANTY_ISSUE: "Warranty problem",
    }


class CategoryType:
    SHOP = "SHOP"
    SERVICE = "SERVICE"
    FOOD = "FOOD"
    SPECIALTY = "SPECIALTY"
    OTHER = "OTHER"

    ALL = [SHOP, SERVICE, FOOD, SPECIALTY, OTHER]

    # Types shown as selectable business categories during registration.
    REGISTRABLE = [SHOP, SERVICE, FOOD, OTHER]


class NotificationType:
    RESERVATION_REQUESTED = "RESERVATION_REQUESTED"
    RESERVATION_CONFIRMED = "RESERVATION_CONFIRMED"
    RESERVATION_REJECTED = "RESERVATION_REJECTED"
    ORDER_READY = "ORDER_READY"
    MERCHANT_REPLIED = "MERCHANT_REPLIED"
    DELIVERY_ASSIGNED = "DELIVERY_ASSIGNED"
    DELIVERY_COMPLETED = "DELIVERY_COMPLETED"
    NEW_CHAT = "NEW_CHAT"
    NEW_REVIEW = "NEW_REVIEW"
    BUSINESS_VERIFIED = "BUSINESS_VERIFIED"
    BUSINESS_REJECTED = "BUSINESS_REJECTED"
    PRODUCT_AVAILABLE = "PRODUCT_AVAILABLE"
    REVIEW_REPLY = "REVIEW_REPLY"


class SavedItemType:
    SHOP = "SHOP"
    PRODUCT = "PRODUCT"
    SERVICE = "SERVICE"


class ParkingType:
    """Shop-provided parking info (spec P2 #18). Never auto-detected."""
    AVAILABLE = "AVAILABLE"
    LIMITED = "LIMITED"
    PAID = "PAID"
    NONE = "NONE"

    ALL = [AVAILABLE, LIMITED, PAID, NONE]
    LABELS = {
        AVAILABLE: "Parking available",
        LIMITED: "Limited parking",
        PAID: "Paid parking",
        NONE: "No nearby parking",
    }


class AccessLevel:
    """Vehicle accessibility per mode (spec P2 #19). Shop-provided."""
    RECOMMENDED = "RECOMMENDED"
    AVAILABLE = "AVAILABLE"
    LIMITED = "LIMITED"
    DIFFICULT = "DIFFICULT"

    ALL = [RECOMMENDED, AVAILABLE, LIMITED, DIFFICULT]
    LABELS = {
        RECOMMENDED: "Recommended",
        AVAILABLE: "Available",
        LIMITED: "Limited",
        DIFFICULT: "Difficult",
    }


class CrowdStatus:
    """Estimated crowd level from platform reservation signals (spec P2 #17).
    Thresholds are on the count of currently-held (CONFIRMED/READY)
    reservations. Always labelled 'Estimated' — not physical detection."""
    LOW = "LOW"
    MODERATE = "MODERATE"
    BUSY = "BUSY"

    MODERATE_THRESHOLD = 2
    BUSY_THRESHOLD = 5

    ALL = [LOW, MODERATE, BUSY]
    LABELS = {LOW: "Not busy", MODERATE: "Moderately busy", BUSY: "Busy"}

    #: Estimated minutes a customer waits at each level when the shop has not
    #: given its own figure.
    WAIT_MINUTES = {LOW: 5, MODERATE: 12, BUSY: 25}

    #: A shopkeeper's own status update is trusted for this long, then the
    #: estimate falls back to reservation activity.
    MANUAL_VALID_MINUTES = 120


class StockMovementType:
    """Why a stock count changed (presentation slide 26, stock history)."""
    OPENING = "OPENING"
    MANUAL = "MANUAL"
    STOCK_IN = "STOCK_IN"
    STOCK_OUT = "STOCK_OUT"
    PLATFORM_SALE = "PLATFORM_SALE"
    QR_COLLECTION = "QR_COLLECTION"
    BARCODE = "BARCODE"

    LABELS = {
        OPENING: "Opening stock",
        MANUAL: "Manual update",
        STOCK_IN: "Stock added",
        STOCK_OUT: "Stock removed",
        PLATFORM_SALE: "NearCart sale",
        QR_COLLECTION: "QR collection",
        BARCODE: "Barcode scan",
    }
