"""Sensor exposing the latest earthquake alert."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.sensor import RestoreSensor, SensorStateClass
from homeassistant.const import ATTR_LATITUDE, ATTR_LONGITUDE
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import TelegramEarthquakeAlertConfigEntry
from .const import DOMAIN, signal_earthquake_details
from .parser import EarthquakeDetails

_LOGGER = logging.getLogger(__name__)

PARALLEL_UPDATES = 0

ATTR_TIME = "time"
ATTR_MAGNITUDE_MIN = "magnitude_min"
ATTR_MAGNITUDE_MAX = "magnitude_max"
ATTR_DEPTH = "depth"
DETAIL_ATTRIBUTES = (
    ATTR_TIME,
    ATTR_MAGNITUDE_MIN,
    ATTR_MAGNITUDE_MAX,
    ATTR_LATITUDE,
    ATTR_LONGITUDE,
    ATTR_DEPTH,
)


def _attributes(details: EarthquakeDetails) -> dict[str, Any]:
    """Build the sensor attributes; unparsed fields are None."""
    return {
        ATTR_TIME: details.time.isoformat() if details.time else None,
        ATTR_MAGNITUDE_MIN: details.magnitude_min,
        ATTR_MAGNITUDE_MAX: details.magnitude_max,
        ATTR_LATITUDE: details.latitude,
        ATTR_LONGITUDE: details.longitude,
        ATTR_DEPTH: details.depth,
    }


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TelegramEarthquakeAlertConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the earthquake magnitude sensor."""
    async_add_entities([EarthquakeMagnitudeSensor(entry.entry_id)])


class EarthquakeMagnitudeSensor(RestoreSensor):
    """Magnitude of the latest earthquake alert, with details as attributes."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_translation_key = "magnitude"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 1

    def __init__(self, entry_id: str) -> None:
        """Initialize the sensor."""
        self._entry_id = entry_id
        self._attr_unique_id = f"{entry_id}_magnitude"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry_id)},
            entry_type=DeviceEntryType.SERVICE,
            name="Alerta Cutremur",
        )
        self._attr_extra_state_attributes = _attributes(EarthquakeDetails())

    async def async_added_to_hass(self) -> None:
        """Restore the last value and subscribe to new alerts."""
        await super().async_added_to_hass()

        try:
            if (last_data := await self.async_get_last_sensor_data()) is not None:
                self._attr_native_value = last_data.native_value
            if (last_state := await self.async_get_last_state()) is not None:
                self._attr_extra_state_attributes = {
                    key: last_state.attributes.get(key) for key in DETAIL_ATTRIBUTES
                }
        except Exception:  # A corrupt restore must not prevent setup.
            _LOGGER.debug("Unable to restore %s", self.entity_id, exc_info=True)

        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                signal_earthquake_details(self._entry_id),
                self._async_handle_details,
            )
        )

    @callback
    def _async_handle_details(self, details: EarthquakeDetails) -> None:
        """Update the sensor from a newly parsed alert."""
        try:
            self._attr_native_value = details.magnitude
            self._attr_extra_state_attributes = _attributes(details)
        except Exception:  # Fall back to an unknown state rather than failing.
            _LOGGER.debug("Unable to update %s", self.entity_id, exc_info=True)
            self._attr_native_value = None
            self._attr_extra_state_attributes = _attributes(EarthquakeDetails())
        self.async_write_ha_state()
