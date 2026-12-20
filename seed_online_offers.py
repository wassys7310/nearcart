"""Seeds clearly-labelled DEMO online marketplace offers.

NearCart has no authorized marketplace API and does not scrape retailers.
Every row written here is `is_demo=True` / `source="SEED_DEMO"`, and the
comparison page renders an explicit "Demo data" banner for them. Marketplace
names are deliberately generic ("Marketplace A/B") rather than real brands,
and no URLs are fabricated — a demo row carries no link.

Safe to re-run: rows are matched on (product_name, marketplace).
"""
from app import create_app
from app.extensions import db
from app.models.online_offer import OnlineOffer

# (product_name, brand, marketplace, price, delivery_fee, delivery_days, seller_rating)
DEMO_OFFERS = [
    ("Samsung 25W Fast Charger", "Samsung", "Marketplace A", 449.0, 40.0, 1, 4.3),
    ("Samsung 25W Fast Charger", "Samsung", "Marketplace B", 465.0, 0.0, 2, 4.1),
    ("Type-C Cable 1m", "Samsung", "Marketplace A", 199.0, 40.0, 2, 4.2),
    ("Type-C Cable 1m", "Samsung", "Marketplace B", 229.0, 0.0, 3, 3.9),
    ("Wired Earphones", "boAt", "Marketplace A", 299.0, 40.0, 1, 4.4),
    ("Wired Earphones", "boAt", "Marketplace B", 329.0, 0.0, 2, 4.0),
    ("Arduino Uno R3 (Compatible)", "Generic", "Marketplace A", 359.0, 49.0, 3, 4.0),
    ("Arduino Uno R3 (Compatible)", "Generic", "Marketplace B", 389.0, 0.0, 4, 4.2),
    ("A4 Notebook (Set of 5)", "Classmate", "Marketplace A", 179.0, 40.0, 2, 4.1),
    ("Screen Protector", "Generic", "Marketplace A", 89.0, 40.0, 2, 3.8),
]


def add_offers():
    """Needs an application context."""
    created = 0
    for (name, brand, marketplace, price, fee, days, rating) in DEMO_OFFERS:
        if OnlineOffer.query.filter_by(product_name=name, marketplace=marketplace).first():
            continue
        db.session.add(OnlineOffer(
            product_name=name, brand=brand, marketplace=marketplace,
            price=price, delivery_fee=fee, delivery_days=days, seller_rating=rating,
            url=None,          # no fabricated marketplace links
            is_demo=True, source="SEED_DEMO",
        ))
        created += 1
    db.session.commit()
    print(f"Created {created} demo online offers. Total in table: {OnlineOffer.query.count()}")


if __name__ == "__main__":
    app = create_app()
    with app.app_context():
        add_offers()
