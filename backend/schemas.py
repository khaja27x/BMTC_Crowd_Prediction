"""Shared Pydantic models and GTFS time/validation helpers for BMTC routing."""

import re
from typing import Optional
from pydantic import BaseModel

VALID_DAYS = {"monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"}
TIME_PATTERN = re.compile(r"^(\d+):([0-5]\d)(?::([0-5]\d))?$")


class StopDetail(BaseModel):
    stop_id: str
    stop_name: str
    stop_lat: float
    stop_lon: float


def parse_gtfs_time_to_seconds(time_str: str) -> int:
    """Parse GTFS time (HH:MM or HH:MM:SS, where HH can exceed 24) to total seconds.

    Raises ValueError on invalid formats or out-of-range minutes/seconds.
    """
    match = TIME_PATTERN.match(time_str.strip())
    if not match:
        raise ValueError(f"Invalid time format: '{time_str}'. Expected HH:MM or HH:MM:SS.")
    hours = int(match.group(1))
    minutes = int(match.group(2))
    seconds = int(match.group(3)) if match.group(3) is not None else 0
    return hours * 3600 + minutes * 60 + seconds


def format_seconds_to_gtfs_time(seconds: int, raw_text: Optional[str] = None) -> tuple[str, str, int]:
    """Convert integer seconds to (raw_time, normalized_time, day_offset).

    Preserves raw GTFS hours (even when >= 24) and provides normalized 24h clock with day offset.
    """
    hours = seconds // 3600
    minutes = (seconds % 3600) // 60
    secs = seconds % 60
    raw = raw_text if raw_text else f"{hours:02d}:{minutes:02d}:{secs:02d}"
    day_offset = hours // 24
    norm_hours = hours % 24
    normalized = f"{norm_hours:02d}:{minutes:02d}:{secs:02d}"
    return raw, normalized, day_offset
