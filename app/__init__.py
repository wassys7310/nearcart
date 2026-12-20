from datetime import timezone
import logging
import os

from flask import Flask, render_template

from config import Config
from migrate import add_missing_columns
from app.extensions import db, login_manager, socketio, csrf


def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)

    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
    os.makedirs(app.config["PRIVATE_UPLOAD_FOLDER"], exist_ok=True)

    db.init_app(app)
    login_manager.init_app(app)
    login_manager.login_view = "auth.login"
    login_manager.login_message = "Please log in to continue."
    login_manager.login_message_category = "error"

    csrf.init_app(app)
    socketio.init_app(app, async_mode="threading")

    @login_manager.user_loader
    def load_user(user_id):
        from app.models.user import User
        return User.query.get(int(user_id))

    from app.routes import register_blueprints
    register_blueprints(app)

    # Socket event handlers register themselves on import.
    from app.sockets import chat_events  # noqa: F401

    register_error_handlers(app)
    register_template_helpers(app)
    register_housekeeping(app)

    if not app.debug:
        logging.basicConfig(level=logging.INFO)

    with app.app_context():
        from app import models  # noqa: F401
        db.create_all()
        add_missing_columns(db)

    return app


STATUS_LABELS = {
    "PENDING": "Waiting for the shop", "CONFIRMED": "Confirmed", "READY": "Ready to collect",
    "FULFILLED": "Collected", "REJECTED": "Not accepted", "EXPIRED": "Time ran out",
    "UNDER_REVIEW": "Being checked", "ASSIGNED": "Partner assigned", "ACCEPTED": "Partner accepted",
    "AT_SHOP": "Partner at the shop", "PICKED_UP": "Picked up",
    "OUT_FOR_DELIVERY": "On the way", "DELIVERED": "Delivered", "MORE_INFO_REQUIRED": "More details needed",
}

CATEGORY_EMOJI = {
    "electronics": "🔌", "grocery": "🛒", "clothing": "👕", "hardware": "🔩", "stationery": "✏️",
    "mechanic": "🔧", "mobile-repair": "📱", "tailor": "🧵", "restaurants": "🍽️",
    "street-food": "🥟", "bakeries": "🧁", "local-specialties": "🍬", "other": "🏬",
    "chargers": "🔌", "mobile-accessories": "📱", "cables": "🔌",
}


def register_housekeeping(app):
    """Jobs a background worker would do in a bigger deployment."""
    from datetime import date
    from flask import request
    from app.services import backup_service, reservation_service
    state = {"backup_day": None}

    @app.before_request
    def release_expired_reservations():
        if request.endpoint != "static":
            reservation_service.expire_overdue()

    @app.before_request
    def daily_backup():
        if request.endpoint == "static" or state["backup_day"] == date.today():
            return
        state["backup_day"] = date.today()
        try:
            backup_service.create_if_due()
        except Exception:
            # A failed backup is worth logging but must never block a page.
            app.logger.exception("Daily backup failed")


def register_error_handlers(app):
    @app.errorhandler(403)
    def forbidden(e):
        return render_template("errors/403.html"), 403

    @app.errorhandler(404)
    def not_found(e):
        return render_template("errors/404.html"), 404

    @app.errorhandler(500)
    def server_error(e):
        # Never leak stack traces to the browser (doc #83/#100).
        app.logger.exception("Unhandled server error")
        # A failed flush leaves the session unusable, and the error page itself
        # queries the database (unread notifications), so reset it first.
        db.session.rollback()
        return render_template("errors/500.html"), 500


def register_template_helpers(app):
    from datetime import datetime, timezone
    from app.services.location_service import format_distance, format_radius
    from app.services import notification_service

    @app.template_filter("timeago")
    def timeago(value):
        if value is None:
            return ""
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        delta = datetime.now(timezone.utc) - value
        seconds = int(delta.total_seconds())
        if seconds < 60:
            return "just now"
        minutes = seconds // 60
        if minutes < 60:
            return f"{minutes} minute{'s' if minutes != 1 else ''} ago"
        hours = minutes // 60
        if hours < 24:
            return f"{hours} hour{'s' if hours != 1 else ''} ago"
        days = hours // 24
        if days < 30:
            return f"{days} day{'s' if days != 1 else ''} ago"
        months = days // 30
        return f"{months} month{'s' if months != 1 else ''} ago"

    @app.template_filter("distance")
    def distance_filter(value):
        return format_distance(value)

    @app.template_filter("status_label")
    def status_label(value):
        """Stored status codes in words people use."""
        return STATUS_LABELS.get(value) or (value or "").replace("_", " ").capitalize()

    @app.template_filter("category_emoji")
    def category_emoji(slug):
        return CATEGORY_EMOJI.get(slug, "🛍️")

    @app.template_filter("localtime")
    def localtime(value, fmt="%d %b %Y, %I:%M %p"):
        """Times are stored in UTC; people read them on the local clock."""
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone().strftime(fmt)

    @app.template_filter("money")
    def money(value):
        """Indian digit grouping: 1,23,456."""
        if value is None:
            return "Ask for price"
        digits = f"{abs(value):.0f}"
        head, tail = digits[:-3], digits[-3:]
        while len(head) > 2:
            head, tail = head[:-2], f"{head[-2:]},{tail}"
        return f"{'-' if value < 0 else ''}₹{head + ',' if head else ''}{tail}"

    @app.template_filter("radius_label")
    def radius_label_filter(value):
        return format_radius(value)

    @app.context_processor
    def inject_globals():
        from flask import request
        from flask_login import current_user
        from app import navigation
        unread = 0
        if current_user.is_authenticated:
            unread = notification_service.unread_count(current_user.id)
        return {"unread_notifications": unread,
                "nav": navigation.for_user(current_user, request.endpoint)}
