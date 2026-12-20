"""Menus for each role, in one place.

`menu` is the full list, `bottom` the few links kept within thumb reach on a
phone. Each entry is (endpoint, label, icon name from partials/icons.html).
"""
from app.constants import Role

CUSTOMER_MENU = [
    ("customer.dashboard", "Home", "home"),
    ("customer.explore", "Map", "map"),
    ("product.compare", "Compare", "tag"),
    ("customer.reservations", "Orders", "package"),
    ("customer.saved", "Saved", "heart"),
]
SHOP_MENU = [
    ("shopkeeper.home", "Home", "home"),
    ("shopkeeper.reservations", "Orders", "package"),
    ("shopkeeper.pickup", "Scan pickup", "scan"),
    ("shopkeeper.products", "Products", "basket"),
    ("shopkeeper.stock", "Stock", "box"),
    ("shopkeeper.messages", "Messages", "chat"),
    ("shopkeeper.offers", "Offers", "tag"),
    ("shopkeeper.services", "Services", "wrench"),
    ("shopkeeper.reviews", "Reviews", "star"),
    ("shopkeeper.demand", "What people want", "chart"),
    ("shopkeeper.profile", "My shop", "shop"),
]
OWNER_MENU = [
    ("owner.home", "All branches", "chart"),
    ("owner.add_branch", "Add branch", "plus"),
]
ADMIN_MENU = [
    ("admin.overview", "Overview", "home"),
    ("admin.verification", "Approve shops", "shield"),
    ("admin.businesses", "Shops", "shop"),
    ("admin.products", "Products", "basket"),
    ("admin.users", "People", "users"),
    ("admin.reports", "Reports", "flag"),
    ("admin.reviews", "Reviews", "star"),
    ("admin.trends", "Search trends", "chart"),
    ("admin.product_requests", "Requests", "heart"),
    ("admin.price_monitoring", "Prices", "tag"),
    ("admin.stock_reliability", "Reliability", "box"),
    ("admin.insights", "Report files", "receipt"),
    ("admin.categories", "Categories", "dots"),
    ("admin.activity_log", "Activity log", "clock"),
]
DELIVERY_MENU = [("delivery.home", "Deliveries", "route")]

MENUS = {
    Role.CUSTOMER: (CUSTOMER_MENU, [
        ("customer.dashboard", "Search", "search"),
        ("customer.explore", "Map", "map"),
        ("customer.reservations", "Orders", "package"),
        ("customer.profile", "Profile", "user"),
    ]),
    Role.SHOPKEEPER: (SHOP_MENU, [
        ("shopkeeper.home", "Home", "home"),
        ("shopkeeper.reservations", "Orders", "package"),
        ("shopkeeper.pickup", "Scan", "scan"),
        ("shopkeeper.products", "Products", "basket"),
        ("shopkeeper.messages", "Messages", "chat"),
    ]),
    Role.OWNER: (OWNER_MENU, []),
    Role.ADMIN: (ADMIN_MENU, []),
    Role.DELIVERY_PARTNER: (DELIVERY_MENU, []),
}

#: Pages that belong under a menu entry without having one of their own.
PARENTS = {
    "search.results": "customer.dashboard",
    "reservation.detail": "customer.reservations",
    "reservation.receipt": "customer.reservations",
    "customer.preferences": "customer.profile",
    "owner.branch": "owner.home",
    "admin.verification_detail": "admin.verification",
}


def for_user(user, endpoint):
    menu, bottom = MENUS.get(user.role, ([], [])) if user.is_authenticated else ([], [])
    return {"menu": menu, "bottom": bottom, "active": PARENTS.get(endpoint, endpoint)}
