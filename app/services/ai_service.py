"""Optional AI features (doc #55/#76/#77/#94). Must never be required for
core functionality — every function degrades gracefully when AI_ENABLED is
False (no API key configured), which is the default for this prototype."""
from flask import current_app


def is_enabled():
    return current_app.config.get("AI_ENABLED", False)


def suggest_product_from_image(image_path):
    """AI-assisted product entry (spec P3 #27).

    Returns a dict describing what was recognised, ALWAYS tagged with its
    source so the UI can be honest about it:
      - source="AI"   : a real vision API produced this (only when enabled)
      - source="DEMO" : no AI configured — this is a clearly-labelled
                        placeholder the merchant must correct, never
                        presented as a real recognition result.
    The merchant always confirms/edits before the product is saved, so a
    demo suggestion can never silently create wrong data.
    """
    if not is_enabled():
        return {
            "source": "DEMO",
            "name": "",
            "brand": "",
            "category": "",
            "note": "Photo added. Automatic recognition is not connected in this demo, "
                    "so please type the name and price.",
        }
    # Real implementation would call an external vision API here and return
    # source="AI" with the recognised fields.
    return {
        "source": "DEMO",
        "name": "",
        "brand": "",
        "category": "",
        "note": "Photo added. Please type the name and price.",
    }
