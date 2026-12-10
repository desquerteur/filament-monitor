"""Validated, explicitly classified measurements stored in local SQLite."""
import csv
import hashlib
import json
import math
import sqlite3
from collections import deque
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from statistics import mean
from typing import TextIO

from .freetec import inspect_latest_snapshot

FIELDS = ("timestamp", "temperature_c", "humidity_pct", "source", "kind")
USB_SNAPSHOT_PROVENANCES = ("operator_imported_capture", "native_usb_capture")
USB_OBSERVATION_CAPTURE_LIMIT = 2049
_USB_OBSERVATION_BASIS = "pc_observed_new_record"
_SNAPSHOT_QUERY = "SELECT observed_at,sha256,provenance,snapshot_json FROM usb_snapshots"


def canonical_observed_at(value: str) -> str:
    """Normalize an explicitly UTC host capture time, not a sensor sample time."""
    if not isinstance(value, str) or "T" not in value or not value.endswith(("Z", "+00:00")):
        raise ValueError("observed-at must be an ISO 8601 UTC datetime (Z or +00:00)")
    try:
        observed_at = datetime.fromisoformat(value)
    except ValueError as exc:
        raise ValueError("observed-at must be an ISO 8601 UTC datetime (Z or +00:00)") from exc
    # Do not let fromisoformat's broader offset syntax weaken validation.
    if observed_at.utcoffset() != timedelta(0):
        raise ValueError("observed-at must include UTC timezone")
    return observed_at.isoformat(timespec="microseconds")


def _snapshot_metrics(records: list[dict]) -> dict:
    result = {"count": len(records)}
    for field in ("temperature_c", "humidity_rh"):
        values = [record[field] for record in records]
        result[field] = {
            "min": min(values, default=None),
            "max": max(values, default=None),
            "average": mean(values) if values else None,
        }
    return result


def _snapshot_response(row: sqlite3.Row | None, previous_records: list[dict] | None = None) -> dict:
    snapshot = None
    if row is not None:
        document = json.loads(row["snapshot_json"])
        records = document["records"]
        snapshot = {
            **document,
            "observed_at": row["observed_at"],
            "sha256": row["sha256"],
            "provenance": row["provenance"],
            "transport_verified": row["provenance"] == "native_usb_capture",
            "stored_records_changed_since_previous_capture": (
                None if previous_records is None else records != previous_records
            ),
            "metrics": _snapshot_metrics(records),
        }
    return {
        "source": "FreeTec USB stored records",
        "latestpage_only": True,
        "recorded_at_known": False,
        "timestamp_basis": "host_capture_time_only",
        "snapshot": snapshot,
    }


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
                CREATE TABLE IF NOT EXISTS usb_snapshots (
                    id INTEGER PRIMARY KEY,
                    observed_at TEXT NOT NULL,
                    sha256 TEXT NOT NULL CHECK(length(sha256) = 64),
                    provenance TEXT NOT NULL CHECK(provenance IN (
                        'operator_imported_capture', 'native_usb_capture'
                    )),
                    snapshot_json TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS usb_snapshots_observed_at
                ON usb_snapshots(observed_at DESC, id DESC);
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

    def add_usb_snapshot(self, payload: bytes, *, observed_at: str, provenance: str) -> int:
        """Decode and store only allowlisted fields of one latest-page capture."""
        observed_at = canonical_observed_at(observed_at)
        if provenance not in USB_SNAPSHOT_PROVENANCES:
            raise ValueError("invalid USB snapshot provenance")
        decoded = inspect_latest_snapshot(payload)
        records = [
            {
                "address": record.address,
                "temperature_c": record.temperature_c,
                "humidity_rh": record.humidity_pct,
                "interval_seconds": record.interval_minutes * 60,
                "recorded_at": None,
            }
            for record in decoded.records
        ]
        document = {
            "page": decoded.config.active_page,
            "configuration": {"interval_seconds": decoded.config.interval_minutes * 60},
            "records": records,
        }
        with closing(self.connect()) as connection, connection:
            connection.execute(
                "INSERT INTO usb_snapshots(observed_at,sha256,provenance,snapshot_json)"
                " VALUES (?,?,?,?)",
                (observed_at, hashlib.sha256(payload).hexdigest(), provenance,
                 json.dumps(document, allow_nan=False, separators=(",", ":"))),
            )
        return len(records)

    def usb_snapshot(self) -> dict:
        """Return the latest capture and its own metrics, never aggregate repeated pages."""
        with closing(self.connect()) as connection:
            rows = connection.execute(
                _SNAPSHOT_QUERY + " ORDER BY observed_at DESC,id DESC LIMIT 2",
            ).fetchall()
        previous_records = json.loads(rows[1]["snapshot_json"])["records"] if len(rows) == 2 else None
        return _snapshot_response(rows[0] if rows else None, previous_records)

    def usb_observations(self, *, limit: int = 500) -> dict:
        """Derive PC observation times from consecutive native captures, never sample times."""
        if type(limit) is not int or not 1 <= limit <= 2000:
            raise ValueError("limit must be an integer from 1 to 2000")
        with closing(self.connect()) as connection:
            rows = connection.execute(
                "SELECT id,observed_at,provenance,snapshot_json FROM usb_snapshots"
                " ORDER BY observed_at DESC,id DESC LIMIT ?", (USB_OBSERVATION_CAPTURE_LIMIT,),
            ).fetchall()

        observations = deque(maxlen=limit)
        previous_row = previous_page = previous_records = None
        for row in reversed(rows):
            if row["provenance"] != "native_usb_capture":
                previous_row = None
                continue
            document = json.loads(row["snapshot_json"])
            page, records = document["page"], document["records"]
            observed_at = row["observed_at"]
            # ID adjacency also rejects comparisons across captures reordered by a clock step.
            if (previous_row is not None
                    and row["id"] == previous_row["id"] + 1
                    and observed_at > previous_row["observed_at"]
                    and page == previous_page
                    and len(records) > len(previous_records)
                    and records[:len(previous_records)] == previous_records):
                for record in records[len(previous_records):]:
                    observations.append({
                        "address": record["address"],
                        "temperature_c": record["temperature_c"],
                        "humidity_rh": record["humidity_rh"],
                        "interval_seconds": record["interval_seconds"],
                        "first_observed_at": observed_at,
                        "observed_after": previous_row["observed_at"],
                        "observed_before_or_at": observed_at,
                        "recorded_at": None,
                        "timestamp_basis": _USB_OBSERVATION_BASIS,
                    })
            previous_row, previous_page, previous_records = row, page, records

        return {
            "source": "FreeTec observed record additions",
            "recorded_at_known": False,
            "timestamp_basis": _USB_OBSERVATION_BASIS,
            "observations": list(observations),
            "inspected_capture_limit": USB_OBSERVATION_CAPTURE_LIMIT,
            "incomplete_history": True,
            "coverage_note": (
                "Only confirmed additions in consecutive native captures of the same selected "
                "page are included. Baseline records and page changes may hide records. "
                "The bounds compare host captures, not measurement times."
            ),
        }

    def export_usb_snapshots(self, stream: TextIO) -> int:
        """Export sanitized capture envelopes, earliest host observation first."""
        previous_records = None
        count = 0
        with closing(self.connect()) as connection:
            for row in connection.execute(_SNAPSHOT_QUERY + " ORDER BY observed_at,id"):
                envelope = _snapshot_response(row, previous_records)
                previous_records = envelope["snapshot"]["records"]
                stream.write(json.dumps(envelope, allow_nan=False, separators=(",", ":")) + "\n")
                count += 1
        return count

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
