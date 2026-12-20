"""Map-provider-specific logic lives here only (doc #18/#71). The prototype
uses Leaflet + OpenStreetMap tiles (no paid API key). To move to Google Maps
or Mapbox later, change MAP_PROVIDER in config and the values this module
returns — routes/templates never talk to the provider directly."""
from flask import current_app


def map_config():
    return {
        "provider": current_app.config.get("MAP_PROVIDER", "leaflet"),
        "api_key": current_app.config.get("MAP_API_KEY", ""),
        "tile_url": "https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png",
        "attribution": "&copy; OpenStreetMap contributors",
    }
