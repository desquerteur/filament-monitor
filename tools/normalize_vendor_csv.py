"""Convert an offline FreeTec DataLogger export to normalized CSV."""

import argparse
import csv
from datetime import datetime, timedelta, timezone
import math
import os
from pathlib import Path
import re
import sys
import tempfile
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

HEADER = ["Nummer", "Aufzeichnungszeit", "Temperatur(°C)", "Luftfeuchtigkeit(%)"]
OUTPUT_HEADER = ["timestamp", "temperature_c", "humidity_pct", "source", "kind"]


def parse_timezone(value):
    """Resolve an explicitly supplied IANA zone or fixed numeric offset."""
    match = re.fullmatch(r"([+-])(\d{2}):(\d{2})", value)
    if match:
        hours, minutes = int(match[2]), int(match[3])
        if hours > 23 or minutes > 59:
            raise ValueError("Invalid fixed offset")
        delta = timedelta(hours=hours, minutes=minutes)
        return timezone(delta if match[1] == "+" else -delta)
    try:
        return ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError(f"Unknown timezone or missing timezone data: {value}") from exc


def utc_timestamp(value, zone):
    """Reject wall times with zero or multiple valid UTC interpretations."""
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}", value):
        raise ValueError("Invalid timestamp format")
    naive = datetime.strptime(value, "%Y-%m-%d %H:%M:%S")
    candidates = set()
    for fold in (0, 1):
        utc = naive.replace(tzinfo=zone, fold=fold).astimezone(timezone.utc)
        if utc.astimezone(zone).replace(tzinfo=None) == naive:
            candidates.add(utc)
    if len(candidates) != 1:
        raise ValueError("Ambiguous or nonexistent local timestamp")
    return candidates.pop().isoformat().replace("+00:00", "Z")


def convert(input_path, output_path, zone, kind):
    """Validate the entire export before atomically publishing a new output."""
    output_path = Path(output_path)
    temporary = None
    try:
        with open(input_path, "r", encoding="utf-16", newline="") as source:
            reader = csv.reader(source, delimiter="\t", strict=True)
            if next(reader, None) != HEADER:
                raise ValueError("Unexpected vendor CSV header")
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="", dir=output_path.parent, delete=False) as target:
                temporary = target.name
                writer = csv.writer(target, lineterminator="\n")
                writer.writerow(OUTPUT_HEADER)
                for line, row in enumerate(reader, 2):
                    try:
                        if len(row) != 4:
                            raise ValueError("Expected four columns")
                        number, timestamp, temperature, humidity = (item.strip() for item in row)
                        if not number.isdigit():
                            raise ValueError("Invalid record number")
                        temp, humid = float(temperature), float(humidity)
                        if not math.isfinite(temp) or not -80 <= temp <= 150:
                            raise ValueError("Temperature out of range")
                        if not math.isfinite(humid) or not 0 <= humid <= 100:
                            raise ValueError("Humidity out of range")
                        writer.writerow([utc_timestamp(timestamp, zone), temp, humid, "FreeTec vendor export", kind])
                    except ValueError as exc:
                        raise ValueError(f"Line {line}: {exc}") from exc
        # A hard link publishes a fully written file without replacing an existing path.
        os.link(temporary, output_path)
    finally:
        if temporary is not None:
            os.unlink(temporary)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", help="UTF-16 FreeTec export")
    parser.add_argument("output", help="New normalized CSV (must not already exist)")
    parser.add_argument("--timezone", required=True, help="IANA timezone or fixed offset, e.g. +01:00")
    parser.add_argument("--kind", required=True, choices=("live", "demo"))
    args = parser.parse_args()
    try:
        convert(args.input, args.output, parse_timezone(args.timezone), args.kind)
    except (OSError, UnicodeError, csv.Error, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
