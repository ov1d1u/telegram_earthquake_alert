"""Tests for earthquake alert parsing."""

from __future__ import annotations

from datetime import UTC, datetime
import importlib.util
from pathlib import Path
import sys
import unittest

_PARSER_PATH = (
    Path(__file__).parents[1]
    / "custom_components"
    / "telegram_earthquake_alert"
    / "parser.py"
)
_SPEC = importlib.util.spec_from_file_location(
    "telegram_earthquake_parser", _PARSER_PATH
)
assert _SPEC is not None and _SPEC.loader is not None
_PARSER = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = _PARSER  # Needed by dataclasses during exec.
_SPEC.loader.exec_module(_PARSER)

ALERT = (
    "La data si ora: 2026-11-18 00:48:50.98 UTC s-a produs un cutremur cu "
    "magnitudinea Mw=5.5, in intervalul de magnitudine Mmin=5.4 și Mmax=5.7. "
    "Coordonate eveniment: LAT=45.7036 și LON=26.5555, la adancimea "
    "H=145.678 km."
)


class FindMagnitudeTest(unittest.TestCase):
    """Test magnitude extraction."""

    def test_alert_with_magnitude_range_and_coordinates(self) -> None:
        text = (
            "La data si ora: 2026-10-19 08:51:53.71 UTC s-a produs un cutremur "
            "cu magnitudinea Mw=5.1, in intervalul de magnitudine Mmin=4.9 și "
            "Mmax=5.3. Coordonate eveniment: LAT=45.5357 și LON=26.2753, "
            "la adancimea H=148.769 km."
        )
        self.assertEqual(_PARSER.find_magnitude(text), "5.1")

    def test_decimal_magnitude(self) -> None:
        self.assertEqual(_PARSER.find_magnitude("Cutremur cu magnitudine 4.2"), "4.2")

    def test_decimal_comma_is_normalized(self) -> None:
        self.assertEqual(_PARSER.find_magnitude("Magnitudine estimată: 3,7."), "3.7")

    def test_integer_magnitude(self) -> None:
        self.assertEqual(_PARSER.find_magnitude("magnitudine de 4"), "4")

    def test_checks_only_nearby_words(self) -> None:
        self.assertIsNone(_PARSER.find_magnitude("magnitudine fără o valoare aici 5.1"))

    def test_finds_later_valid_keyword(self) -> None:
        self.assertEqual(
            _PARSER.find_magnitude("magnitudine necunoscută; apoi magnitudinea 2,8"),
            "2.8",
        )

    def test_missing_keyword(self) -> None:
        self.assertIsNone(_PARSER.find_magnitude("Cutremur detectat: 4.1"))


class ParseDetailsTest(unittest.TestCase):
    """Test full alert detail extraction."""

    def test_known_format(self) -> None:
        self.assertEqual(
            _PARSER.parse_details(ALERT),
            _PARSER.EarthquakeDetails(
                time=datetime(2026, 11, 18, 0, 48, 50, 980000, tzinfo=UTC),
                magnitude=5.5,
                magnitude_min=5.4,
                magnitude_max=5.7,
                latitude=45.7036,
                longitude=26.5555,
                depth=145.678,
            ),
        )

    def test_comma_decimals_and_spacing(self) -> None:
        details = _PARSER.parse_details("Mw = 4,2 Mmin=4,0 LAT = 45,1 LON=26,2 H=90")
        self.assertEqual(details.magnitude, 4.2)
        self.assertEqual(details.magnitude_min, 4.0)
        self.assertEqual((details.latitude, details.longitude), (45.1, 26.2))
        self.assertEqual(details.depth, 90.0)

    def test_missing_fields_are_none(self) -> None:
        details = _PARSER.parse_details("Cutremur cu magnitudinea 4.2, LAT=45.1")
        self.assertEqual(details.latitude, 45.1)
        for field in (
            "time",
            "magnitude",
            "magnitude_min",
            "magnitude_max",
            "longitude",
            "depth",
        ):
            self.assertIsNone(getattr(details, field), field)

    def test_garbage_and_empty_input(self) -> None:
        empty = _PARSER.EarthquakeDetails()
        for text in ("", None, "complet altceva", "Mw= LAT=abc H=-"):
            self.assertEqual(_PARSER.parse_details(text), empty, text)

    def test_invalid_time_is_none(self) -> None:
        details = _PARSER.parse_details("2026-13-45 99:99:99 UTC Mw=5.0")
        self.assertIsNone(details.time)
        self.assertEqual(details.magnitude, 5.0)

    def test_out_of_range_coordinates_are_none(self) -> None:
        details = _PARSER.parse_details("LAT=145.7 LON=226.5")
        self.assertIsNone(details.latitude)
        self.assertIsNone(details.longitude)

    def test_labels_do_not_match_inside_other_labels(self) -> None:
        details = _PARSER.parse_details("Mmin=4.9 Mmax=5.3")
        self.assertIsNone(details.magnitude)
        self.assertEqual(details.magnitude_min, 4.9)
        self.assertEqual(details.magnitude_max, 5.3)


if __name__ == "__main__":
    unittest.main()
