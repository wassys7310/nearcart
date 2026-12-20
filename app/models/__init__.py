"""Import every model so db.create_all() / Alembic can discover them."""
from app.models.user import User
from app.models.category import Category
from app.models.shop import Shop, ShopDocument, ShopImage, ShopHoliday, BusinessOffering
from app.models.product import Product
from app.models.service import Service
from app.models.review import Review
from app.models.recommendation import Recommendation
from app.models.conversation import Conversation
from app.models.message import Message
from app.models.reservation import Reservation
from app.models.delivery import Delivery
from app.models.report import Report
from app.models.notification import Notification, SavedItem, ActivityEvent
from app.models.online_offer import OnlineOffer
from app.models.product_request import ProductRequest
from app.models.price_history import PriceHistory
from app.models.offer import Offer
from app.models.stock_movement import StockMovement
from app.models.search_log import SearchLog
from app.models.audit_log import AuditLog
from app.models.customer_preference import CustomerPreference

__all__ = [
    "User", "Category", "Shop", "ShopDocument", "ShopImage", "BusinessOffering",
    "Product", "Service", "Review", "Recommendation", "Conversation", "Message",
    "Reservation", "Delivery", "Report", "Notification", "SavedItem", "ActivityEvent",
    "OnlineOffer", "ProductRequest", "PriceHistory", "Offer",
    "ShopHoliday", "StockMovement", "SearchLog", "AuditLog", "CustomerPreference",
]
