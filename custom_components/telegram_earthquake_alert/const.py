"""Constants for the Alerta Cutremur integration."""

from homeassistant.const import Platform

DOMAIN = "telegram_earthquake_alert"
PLATFORMS = [Platform.SENSOR]
ALERT_DEBOUNCE_SECONDS = 30
CONF_API_ID = "api_id"
CONF_API_HASH = "api_hash"
CONF_PHONE_NUMBER = "phone_number"
CONF_VERIFICATION_CODE = "verification_code"
CONF_SESSION_STRING = "session_string"
CONF_DIALOGS = "dialogs"


def signal_earthquake_details(entry_id: str) -> str:
    """Return the dispatcher signal carrying parsed details for an entry."""
    return f"{DOMAIN}_details_{entry_id}"
