"""Helpers for parsing Telegram earthquake alerts."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
import logging
import re

_LOGGER = logging.getLogger(__name__)

MAX_WORD_DISTANCE = 3

_MAGNITUDE_WORD = re.compile(r"magnitudine", re.IGNORECASE)
_NUMBER = re.compile(r"(?<!\d)[+-]?(?:\d+(?:[.,]\d+)?|[.,]\d+)(?!\d)")
_TIME = re.compile(
    r"(\d{4}-\d{2}-\d{2})[ T](\d{2}:\d{2}:\d{2}(?:\.\d+)?)\s*UTC", re.IGNORECASE
)
_LABELED_NUMBER = r"(?<![A-Za-z]){label}\s*=\s*([+-]?\d+(?:[.,]\d+)?)"


@dataclass(frozen=True, slots=True)
class EarthquakeDetails:
    """Details extracted from an earthquake alert. Unparsable fields are None."""

    time: datetime | None = None
    magnitude: float | None = None
    magnitude_min: float | None = None
    magnitude_max: float | None = None
    latitude: float | None = None
    longitude: float | None = None
    depth: float | None = None


def find_magnitude(text: str) -> str | None:
    """Extract and normalize a magnitude near the Romanian keyword."""
    words = text.split()

    for index, word in enumerate(words):
        if not _MAGNITUDE_WORD.search(word):
            continue

        for candidate in words[index + 1 : index + 1 + MAX_WORD_DISTANCE]:
            if match := _NUMBER.search(candidate):
                magnitude = match.group().replace(",", ".")
                if magnitude.startswith("."):
                    magnitude = f"0{magnitude}"
                elif magnitude.startswith("-."):
                    magnitude = magnitude.replace("-.", "-0.", 1)
                elif magnitude.startswith("+."):
                    magnitude = magnitude.replace("+.", "+0.", 1)
                return magnitude

    return None


def _parse_time(text: str) -> datetime | None:
    if not (match := _TIME.search(text)):
        return None
    return datetime.fromisoformat(f"{match[1]}T{match[2]}").replace(tzinfo=UTC)


def _labeled_float(text: str, label: str) -> float | None:
    pattern = _LABELED_NUMBER.format(label=re.escape(label))
    if not (match := re.search(pattern, text, re.IGNORECASE)):
        return None
    return float(match[1].replace(",", "."))


def _in_range(value: float | None, limit: float) -> float | None:
    if value is None or not -limit <= value <= limit:
        return None
    return value


def _safe(func, *args):
    """Run a single-field parser; a failure only affects that field."""
    try:
        return func(*args)
    except Exception:  # Never let a malformed field break the whole parse.
        _LOGGER.debug("Unable to parse earthquake field", exc_info=True)
        return None


def parse_details(text: str | None) -> EarthquakeDetails:
    """Extract all known fields from an alert, tolerating partial messages."""
    text = text or ""
    return EarthquakeDetails(
        time=_safe(_parse_time, text),
        magnitude=_safe(_labeled_float, text, "Mw"),
        magnitude_min=_safe(_labeled_float, text, "Mmin"),
        magnitude_max=_safe(_labeled_float, text, "Mmax"),
        latitude=_in_range(_safe(_labeled_float, text, "LAT"), 90),
        longitude=_in_range(_safe(_labeled_float, text, "LON"), 180),
        depth=_safe(_labeled_float, text, "H"),
    )
