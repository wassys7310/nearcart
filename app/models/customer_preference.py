"""A customer's saved shopping priorities (presentation slides 13 and 23)."""
import json

from app.extensions import db


class CustomerPreference(db.Model):
    __tablename__ = "customer_preferences"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, unique=True)
    priority = db.Column(db.String(20), nullable=True)      # key of score_service.PRIORITIES
    travel_mode = db.Column(db.String(10), nullable=False, default="bike")
    weights_json = db.Column(db.Text, nullable=True)        # only when customised by hand

    @property
    def custom_weights(self):
        try:
            return json.loads(self.weights_json) if self.weights_json else None
        except ValueError:
            return None

    @custom_weights.setter
    def custom_weights(self, value):
        self.weights_json = json.dumps(value) if value else None
