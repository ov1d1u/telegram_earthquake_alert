"""Test the Telegram handler with controlled time and mocked dependencies."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch


def load_integration():
    """Load the integration without requiring Home Assistant or Telegram."""
    dependencies = {
        "homeassistant": {},
        "homeassistant.config_entries": {"ConfigEntry": Mock()},
        "homeassistant.const": {"Platform": SimpleNamespace(SENSOR="sensor")},
        "homeassistant.core": {"HomeAssistant": Mock()},
        "homeassistant.helpers": {},
        "homeassistant.helpers.dispatcher": {"async_dispatcher_send": Mock()},
        "homeassistant.exceptions": {
            name: type(name, (Exception,), {})
            for name in (
                "ConfigEntryAuthFailed",
                "ConfigEntryError",
                "ConfigEntryNotReady",
            )
        },
        "telethon": {"TelegramClient": Mock(), "events": Mock()},
        "telethon.errors": {
            name: type(name, (Exception,), {})
            for name in ("RPCError", "UnauthorizedError")
        },
        "telethon.sessions": {"StringSession": Mock()},
    }
    modules = {}
    for name, attributes in dependencies.items():
        module = ModuleType(name)
        module.__dict__.update(attributes)
        modules[name] = module

    path = (
        Path(__file__).parents[1]
        / "custom_components"
        / "telegram_earthquake_alert"
        / "__init__.py"
    )
    spec = importlib.util.spec_from_file_location("debounce_test_integration", path)
    assert spec is not None and spec.loader is not None
    integration = importlib.util.module_from_spec(spec)
    modules[spec.name] = integration
    with patch.dict(sys.modules, modules):
        spec.loader.exec_module(integration)
    return integration


class HandlerTestCase(unittest.IsolatedAsyncioTestCase):
    """Set up an entry and drive its registered message handler."""

    async def asyncSetUp(self) -> None:
        self.integration = load_integration()
        self.client = Mock()
        self.client.connect = AsyncMock()
        self.client.is_user_authorized = AsyncMock(return_value=True)
        self.client.disconnect = AsyncMock()
        self.integration.TelegramClient.return_value = self.client
        self.hass = SimpleNamespace(
            bus=SimpleNamespace(async_fire=Mock()),
            config_entries=SimpleNamespace(
                async_forward_entry_setups=AsyncMock(),
                async_unload_platforms=AsyncMock(return_value=True),
            ),
        )
        self.entry = SimpleNamespace(
            entry_id="entry1",
            data={
                "api_id": 123,
                "api_hash": "test",
                "session_string": "test",
                "dialogs": [1, 2],
            },
        )
        self.dispatch = Mock()
        self.integration.async_dispatcher_send = self.dispatch
        self.clock = Mock(return_value=0.0)
        self.integration.monotonic = self.clock
        await self.integration.async_setup_entry(self.hass, self.entry)

    async def send(self, at: float, text="magnitudinea Mw=5.1", chat_id=1):
        self.clock.return_value = at
        await self.entry.runtime_data.message_handler(
            SimpleNamespace(chat_id=chat_id, raw_text=text)
        )


class AlertDebounceTest(HandlerTestCase):
    """Exercise debounce through the registered message handler."""

    async def test_first_alert_is_immediate_and_preserves_payload(self) -> None:
        text = "Cutremur cu magnitudinea Mw=5.1"
        await self.send(0, text)
        self.hass.bus.async_fire.assert_called_once_with(
            "telegram_earthquake_alert", {"magnitude": "5.1", "original_text": text}
        )

    async def test_burst_extends_quiet_period_and_accepts_exact_boundary(self) -> None:
        await self.send(0)
        await self.send(20)
        await self.send(49.999)
        self.assertEqual(self.hass.bus.async_fire.call_count, 1)
        await self.send(79.999)
        self.assertEqual(self.hass.bus.async_fire.call_count, 2)

    async def test_alert_after_quiet_period_is_accepted(self) -> None:
        await self.send(0)
        await self.send(31)
        self.assertEqual(self.hass.bus.async_fire.call_count, 2)

    async def test_chats_are_independent(self) -> None:
        await self.send(0, chat_id=1)
        await self.send(1, chat_id=2)
        await self.send(2, chat_id=1)
        self.assertEqual(self.hass.bus.async_fire.call_count, 2)

    async def test_invalid_messages_do_not_extend_quiet_period(self) -> None:
        await self.send(0)
        for text in ("unrelated message", "magnitudine necunoscută", "", None):
            await self.send(29, text)
        await self.send(30)
        self.assertEqual(self.hass.bus.async_fire.call_count, 2)

    async def test_unmonitored_chat_is_ignored(self) -> None:
        await self.send(0, chat_id=99)
        self.hass.bus.async_fire.assert_not_called()
        self.clock.assert_not_called()
        await self.send(1)
        self.hass.bus.async_fire.assert_called_once()

    async def test_magnitude_revision_is_suppressed_and_extends_quiet_period(
        self,
    ) -> None:
        await self.send(0)
        await self.send(10, "magnitudinea Mw=5.3")
        self.hass.bus.async_fire.assert_called_once_with(
            "telegram_earthquake_alert",
            {"magnitude": "5.1", "original_text": "magnitudinea Mw=5.1"},
        )
        await self.send(30)
        self.assertEqual(self.hass.bus.async_fire.call_count, 1)

    async def test_entries_have_independent_state(self) -> None:
        await self.send(0)
        other_entry = SimpleNamespace(entry_id="entry2", data=dict(self.entry.data))
        await self.integration.async_setup_entry(self.hass, other_entry)
        self.clock.return_value = 1
        await other_entry.runtime_data.message_handler(
            SimpleNamespace(chat_id=1, raw_text="magnitudinea Mw=5.1")
        )
        self.assertEqual(self.hass.bus.async_fire.call_count, 2)

    async def test_reload_resets_debounce_state(self) -> None:
        await self.send(0)
        await self.integration.async_unload_entry(self.hass, self.entry)
        await self.integration.async_setup_entry(self.hass, self.entry)
        await self.send(1)
        self.assertEqual(self.hass.bus.async_fire.call_count, 2)

    async def test_setup_and_unload_forward_sensor_platform(self) -> None:
        self.hass.config_entries.async_forward_entry_setups.assert_awaited_once_with(
            self.entry, ["sensor"]
        )
        await self.integration.async_unload_entry(self.hass, self.entry)
        self.hass.config_entries.async_unload_platforms.assert_awaited_once_with(
            self.entry, ["sensor"]
        )
        self.client.disconnect.assert_awaited_once()

    async def test_failed_platform_unload_keeps_client(self) -> None:
        self.hass.config_entries.async_unload_platforms.return_value = False
        self.assertFalse(
            await self.integration.async_unload_entry(self.hass, self.entry)
        )
        self.client.disconnect.assert_not_awaited()


class SensorUpdateTest(HandlerTestCase):
    """Sensor updates through the dispatcher must never affect the event."""

    async def test_every_alert_updates_sensors_including_debounced(self) -> None:
        await self.send(0, "magnitudinea Mw=5.1 LAT=45.7 LON=26.5 H=140")
        await self.send(10, "magnitudinea Mw=5.3")
        self.assertEqual(self.hass.bus.async_fire.call_count, 1)
        self.assertEqual(self.dispatch.call_count, 2)
        hass, signal, details = self.dispatch.call_args_list[0].args
        self.assertIs(hass, self.hass)
        self.assertEqual(signal, "telegram_earthquake_alert_details_entry1")
        self.assertEqual((details.magnitude, details.depth), (5.1, 140.0))
        self.assertEqual(self.dispatch.call_args.args[2].magnitude, 5.3)
        self.assertIsNone(self.dispatch.call_args.args[2].depth)

    async def test_magnitude_falls_back_to_event_value(self) -> None:
        await self.send(0, "Cutremur cu magnitudine 4,2")
        self.assertEqual(self.dispatch.call_args.args[2].magnitude, 4.2)

    async def test_non_alerts_do_not_update_sensors(self) -> None:
        await self.send(0, "LAT=45.7 LON=26.5 fără magnitudine valabilă")
        await self.send(1, chat_id=99)
        self.dispatch.assert_not_called()

    async def test_parse_failure_still_fires_event(self) -> None:
        self.integration.parse_details = Mock(side_effect=RuntimeError("boom"))
        text = "Cutremur cu magnitudinea Mw=5.1"
        with self.assertLogs(self.integration._LOGGER, "ERROR"):
            await self.send(0, text)
        self.hass.bus.async_fire.assert_called_once_with(
            "telegram_earthquake_alert", {"magnitude": "5.1", "original_text": text}
        )
        self.dispatch.assert_not_called()

    async def test_dispatch_failure_still_fires_event(self) -> None:
        self.dispatch.side_effect = RuntimeError("boom")
        with self.assertLogs(self.integration._LOGGER, "ERROR"):
            await self.send(0)
        self.hass.bus.async_fire.assert_called_once()


if __name__ == "__main__":
    unittest.main()
