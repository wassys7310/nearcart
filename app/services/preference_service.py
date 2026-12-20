"""Loads and saves a customer's shopping priorities."""
from app.extensions import db
from app.models.customer_preference import CustomerPreference
from app.services import score_service, travel_service


def for_user(user):
    if not user.is_authenticated:
        return None
    return CustomerPreference.query.filter_by(user_id=user.id).first()


def travel_mode(user):
    preference = for_user(user)
    return travel_service.clean_mode(preference.travel_mode if preference else None)


def save(user, priority=None, mode=None, weights=None):
    preference = for_user(user)
    if not preference:
        preference = CustomerPreference(user_id=user.id)
        db.session.add(preference)
    preference.priority = priority if priority in score_service.PRIORITIES else None
    preference.travel_mode = travel_service.clean_mode(mode)
    preference.custom_weights = weights
    db.session.commit()
    return preference
