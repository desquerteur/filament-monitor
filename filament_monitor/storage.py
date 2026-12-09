"""Validated, explicitly classified measurements stored in local SQLite."""
import csv
import math
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from typing import TextIO

FIELDS = ("timestamp", "temperature_c", "humidity_pct", "source", "kind")


def validate_kind(kind: str) -> str:
    if kind not in ("live", "demo"):
        raise ValueError("kind must be live or demo")
    return kind


def validate_limit(limit: int) -> int:
    if type(limit) is not int or not 1 <= limit <= 10000:
        raise ValueError("limit must be an integer from 1 to 10000")
    return limit


def validate_reading(timestamp, temperature_c, humidity_pct, source, kind):
    validate_kind(kind)
    if not isinstance(timestamp, str) or "T" not in timestamp:
        raise ValueError("timestamp must be an ISO 8601 UTC datetime")
    try:
        date = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("invalid timestamp") from exc
    if date.utcoffset() != timedelta(0):
        raise ValueError("timestamp must include UTC timezone (Z or +00:00)")
    values = []
    for name, value, low, high in [
        ("temperature_c", temperature_c, -80, 150),
        ("humidity_pct", humidity_pct, 0, 100),
    ]:
        if isinstance(value, bool):
            raise ValueError(f"{name} must be a finite number")
        try:
            number = float(value)
        except (ValueError, TypeError, OverflowError) as exc:
            raise ValueError(f"{name} must be a finite number") from exc
        if not math.isfinite(number) or not low <= number <= high:
            raise ValueError(f"{name} must be between {low} and {high}")
        values.append(number)
    if (not isinstance(source, str) or not source.strip() or len(source) > 128
            or any(ord(char) < 32 or ord(char) == 127 for char in source)):
        raise ValueError("source must contain 1..128 printable characters")
    if source.lstrip().startswith(("=", "+", "-", "@")):
        raise ValueError("source cannot start with a spreadsheet formula prefix")
    return (date.isoformat(timespec="microseconds").replace("+00:00", "Z"),
            *values, source.strip(), kind)


class Store:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as connection, connection:
            connection.executescript("""
                CREATE TABLE IF NOT EXISTS readings (
                    id INTEGER PRIMARY KEY,
                    timestamp TEXT NOT NULL,
                    temperature_c REAL NOT NULL CHECK(temperature_c BETWEEN -80 AND 150),
                    humidity_pct REAL NOT NULL CHECK(humidity_pct BETWEEN 0 AND 100),
                    source TEXT NOT NULL,
                    kind TEXT NOT NULL CHECK(kind IN ('live','demo'))
                );
                CREATE INDEX IF NOT EXISTS readings_kind_timestamp
                ON readings(kind, timestamp DESC);
            """)

    def connect(self):
        connection = sqlite3.connect(self.path, timeout=5)
        connection.row_factory = sqlite3.Row
        return connection

    def add(self, *, timestamp, temperature_c, humidity_pct, source, kind):
        row = validate_reading(timestamp, temperature_c, humidity_pct, source, kind)
        with closing(self.connect()) as connection, connection:
            connection.execute(
                "INSERT INTO readings(timestamp,temperature_c,humidity_pct,source,kind)"
                " VALUES (?,?,?,?,?)", row)

    def readings(self, *, kind="live", limit=500):
        validate_kind(kind)
        validate_limit(limit)
        with closing(self.connect()) as connection:
            rows = connection.execute(
                "SELECT timestamp,temperature_c,humidity_pct,source,kind FROM readings"
                " WHERE kind=? ORDER BY timestamp DESC,id DESC LIMIT ?", (kind, limit))
            return [dict(row) for row in rows]

    def stats(self, *, kind="live"):
        validate_kind(kind)
        with closing(self.connect()) as connection:
            row = connection.execute(
                "SELECT COUNT(*),MIN(temperature_c),MAX(temperature_c),AVG(temperature_c),"
                "MIN(humidity_pct),MAX(humidity_pct),AVG(humidity_pct)"
                " FROM readings WHERE kind=?", (kind,)).fetchone()
        return {
            "kind": kind, "count": row[0],
            "temperature_c": dict(zip(("min", "max", "mean"), row[1:4])),
            "humidity_pct": dict(zip(("min", "max", "mean"), row[4:7])),
        }

    def import_csv(self, stream: TextIO, *, kind: str) -> int:
        """Validate all rows within one transaction; roll back the whole bad import."""
        validate_kind(kind)
        reader = csv.DictReader(stream)
        required = set(FIELDS[:-1])
        if (reader.fieldnames is None or not required.issubset(reader.fieldnames)
                or len(reader.fieldnames) != len(set(reader.fieldnames))
                or not set(reader.fieldnames).issubset(FIELDS)):
            raise ValueError("CSV requires timestamp,temperature_c,humidity_pct,source; optional kind")
        count = 0
        with closing(self.connect()) as connection, connection:
            for line, row in enumerate(reader, 2):
                if count >= 100000:
                    raise ValueError("CSV import is limited to 100000 rows")
                if None in row or any(value is None for value in row.values()):
                    raise ValueError(f"CSV line {line}: incorrect column count")
                if "kind" in row and row["kind"] != kind:
                    raise ValueError(f"CSV line {line}: kind conflicts with explicit import kind")
                try:
                    validated = validate_reading(
                        row["timestamp"], row["temperature_c"], row["humidity_pct"],
                        row["source"], kind)
                except ValueError as exc:
                    raise ValueError(f"CSV line {line}: {exc}") from exc
                connection.execute(
                    "INSERT INTO readings(timestamp,temperature_c,humidity_pct,source,kind)"
                    " VALUES (?,?,?,?,?)", validated)
                count += 1
        return count

    def export_csv(self, stream: TextIO, *, kind="live", limit=None):
        validate_kind(kind)
        if limit is not None:
            validate_limit(limit)
        writer = csv.DictWriter(stream, fieldnames=FIELDS)
        writer.writeheader()
        query = ("SELECT timestamp,temperature_c,humidity_pct,source,kind FROM readings"
                 " WHERE kind=? ORDER BY timestamp DESC,id DESC")
        parameters = (kind,)
        if limit is not None:
            query += " LIMIT ?"
            parameters = (kind, limit)
        with closing(self.connect()) as connection:
            for row in connection.execute(query, parameters):
                writer.writerow(dict(row))
