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

from . import history
from .freetec import inspect_latest_snapshot, inspect_native_snapshot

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


def _estimate_batch(previous, additions, lower, upper, interval):
    """Estimate a contiguous batch without rescaling its logger interval."""
    if len(additions) < 2 or not previous or previous[-1]["interval_seconds"] != interval:
        return
    address = previous[-1]["address"]
    for record in additions:
        address += 4
        if record["address"] != address or record["interval_seconds"] != interval:
            return

    start = datetime.fromisoformat(lower)
    elapsed = datetime.fromisoformat(upper) - start
    step = timedelta(seconds=interval)
    # First slot must follow the earlier read by at most one interval.
    # Last slot must precede the later read by less than one interval.
    slack = elapsed - (len(additions) - 1) * step
    earliest = max(timedelta(0), slack - step)
    latest = min(step, slack)
    if earliest < latest:
        first = start + (earliest + latest) / 2
    elif (len(additions) * step >= timedelta(days=1)
          and step <= elapsed - len(additions) * step <= step + timedelta(minutes=1)):
        # A slightly late read can invalidate the entire second window.
        # Keep the earlier phase estimate; never stretch the series to fit.
        first = start + step / 2
    else:
        return
    for index, record in enumerate(additions):
        record["estimated_at"] = (first + index * step).isoformat(timespec="microseconds")
        record["estimate_basis"] = "device_interval"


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
        "latestpage_only": not (snapshot and snapshot.get("catchup_records")),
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
                CREATE TABLE IF NOT EXISTS usb_reset (
                    id INTEGER PRIMARY KEY CHECK(id=1), page INTEGER NOT NULL,
                    slots INTEGER NOT NULL, awaiting INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS usb_boundary (
                    id INTEGER PRIMARY KEY CHECK(id=1), observed_at TEXT NOT NULL
                );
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

            history.initialize(connection)
            connection.execute("BEGIN IMMEDIATE")
            history.sync(connection, self._additions)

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
        native = provenance == "native_usb_capture"
        pages = inspect_native_snapshot(payload) if native else (inspect_latest_snapshot(payload),)
        decoded = pages[-1]
        page = decoded.config.active_page
        first_page = page - len(pages) + 1
        records = [
            {
                "address": record.address,
                "temperature_c": record.temperature_c,
                "humidity_rh": record.humidity_pct,
                "interval_seconds": record.interval_minutes * 60,
                "recorded_at": None,
            }
            for part in pages for record in part.records
        ]
        with closing(self.connect()) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            marker = connection.execute("SELECT * FROM usb_reset").fetchone()
            boundary = connection.execute("SELECT observed_at FROM usb_boundary").fetchone()
            if marker and marker["awaiting"]:
                # Only a native return to the first bank releases a physical reset hold.
                if (not native or first_page != 1 or page >= marker["page"]
                        or decoded.config.page_mirror != page):
                    raise ValueError("Waiting for the logger to reset to page one")
                connection.execute("DELETE FROM usb_reset")
                marker = None
            if native and marker:
                if first_page == marker["page"] and len(records) >= marker["slots"]:
                    records = records[marker["slots"]:]
                if page != marker["page"] or len(decoded.records) < marker["slots"]:
                    connection.execute("DELETE FROM usb_reset")
            current = [r for r in records if r["address"] // 256 == page]
            document = {
                "page": page,
                "configuration": {"interval_seconds": decoded.config.interval_minutes * 60},
                "records": current,
            }
            if native:
                previous = self._last_native(connection)
                older = records[:len(records) - len(current)]
                if older and previous and previous["page"] == first_page:
                    prefix = previous["records"]
                    if older[:len(prefix)] != prefix:
                        raise ValueError("Previous page changed during offline collection")
                    older = older[len(prefix):]
                if older:
                    document["catchup_records"] = older
                if page != first_page:
                    document["continued_from_page"] = first_page
                if boundary:
                    document["cleared_after"] = boundary[0]
                    connection.execute("DELETE FROM usb_boundary")
            connection.execute(
                "INSERT INTO usb_snapshots(observed_at,sha256,provenance,snapshot_json)"
                " VALUES (?,?,?,?)",
                (observed_at, hashlib.sha256(payload).hexdigest(), provenance,
                 json.dumps(document, allow_nan=False, separators=(",", ":"))),
            )
            history.sync(connection, self._additions)
        return len(current)

    @staticmethod
    def _last_native(connection):
        row = connection.execute(
            "SELECT snapshot_json FROM usb_snapshots WHERE provenance='native_usb_capture'"
            " ORDER BY id DESC LIMIT 1"
        ).fetchone()
        return json.loads(row[0]) if row else None

    def awaiting_reset(self):
        with closing(self.connect()) as connection:
            return bool(connection.execute("SELECT 1 FROM usb_reset WHERE awaiting=1").fetchone())

    def usb_resume_page(self):
        with closing(self.connect()) as connection:
            marker = connection.execute("SELECT * FROM usb_reset").fetchone()
            if marker:
                return None if marker["awaiting"] else marker["page"]
            last = self._last_native(connection)
            return last["page"] if last else None

    def clear_usb(self):
        """Clear USB only. Keep an address cursor, never the cleared measurements."""
        with closing(self.connect()) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            latest = self._last_native(connection)
            if latest:
                rows = latest["records"]
                if rows:
                    slots = (rows[-1]["address"] % 256) // 4 + 1
                    connection.execute("INSERT OR REPLACE INTO usb_reset VALUES (1,?,?,0)",
                                       (latest["page"], slots))
                elif not connection.execute("SELECT 1 FROM usb_reset").fetchone():
                    connection.execute("INSERT INTO usb_reset VALUES (1,?,0,0)", (latest["page"],))
                last = connection.execute(
                    "SELECT observed_at FROM usb_snapshots WHERE provenance='native_usb_capture'"
                    " ORDER BY id DESC LIMIT 1"
                ).fetchone()
                connection.execute("INSERT OR REPLACE INTO usb_boundary VALUES(1,?)", (last[0],))
            connection.execute("DELETE FROM usb_plot")
            connection.execute("DELETE FROM usb_plot_head")
            return connection.execute("DELETE FROM usb_snapshots").rowcount

    def usb_snapshot(self) -> dict:
        """Return the latest capture and its own metrics, never aggregate repeated pages."""
        with closing(self.connect()) as connection:
            rows = connection.execute(
                _SNAPSHOT_QUERY + " ORDER BY observed_at DESC,id DESC LIMIT 2",
            ).fetchall()
        previous_records = json.loads(rows[1]["snapshot_json"])["records"] if len(rows) == 2 else None
        return _snapshot_response(rows[0] if rows else None, previous_records)

    def usb_observations(self, *, limit: int = 500) -> dict:
        """Keep PC observations distinct from optional interval-based batch estimates."""
        if type(limit) is not int or not 1 <= limit <= 2000:
            raise ValueError("limit must be an integer from 1 to 2000")
        with closing(self.connect()) as connection:
            rows = connection.execute(
                "SELECT id,observed_at,provenance,snapshot_json FROM usb_snapshots"
                " ORDER BY observed_at DESC,id DESC LIMIT ?", (USB_OBSERVATION_CAPTURE_LIMIT,),
            ).fetchall()

        observations = deque(maxlen=limit)
        observations.extend(record for _, record in self._additions(reversed(rows)))

        return {
            "source": "FreeTec observed record additions",
            "recorded_at_known": False,
            "timestamp_basis": _USB_OBSERVATION_BASIS,
            "observations": list(observations),
            "inspected_capture_limit": USB_OBSERVATION_CAPTURE_LIMIT,
            "incomplete_history": True,
            "coverage_note": (
                "Includes verified forward page transitions and post-clear additions. "
                "Baselines and ambiguous wraps may hide records. "
                "Bounds compare host captures. Optional estimates assume continuous logging."
            ),
        }

    @staticmethod
    def _additions(rows):
        previous_row = previous_page = previous_records = None
        for row in rows:
            if row["provenance"] != "native_usb_capture":
                previous_row = None
                continue
            document = json.loads(row["snapshot_json"])
            page, records = document["page"], document["records"]
            observed_at = row["observed_at"]
            # ID adjacency also rejects comparisons across captures reordered by a clock step.
            additions = []
            lower = document.get("cleared_after")
            if lower and lower < observed_at:
                additions = document.get("catchup_records", []) + records
            elif (previous_row is not None
                  and row["id"] == previous_row["id"] + 1
                  and observed_at > previous_row["observed_at"]):
                lower = previous_row["observed_at"]
                if document.get("continued_from_page") == previous_page:
                    additions = document.get("catchup_records", []) + records
                elif page == previous_page and records[:len(previous_records)] == previous_records:
                    additions = records[len(previous_records):]
                # Annotate copies only: the original records remain the next prefix.
                if len(additions) > 1:
                    additions = [record.copy() for record in additions]
                    _estimate_batch(previous_records, additions, lower, observed_at,
                                    document["configuration"]["interval_seconds"])
            for record in additions:
                yield row["id"], {
                    **record,
                    "first_observed_at": observed_at,
                    "observed_after": lower,
                    "observed_before_or_at": observed_at,
                    "timestamp_basis": _USB_OBSERVATION_BASIS,
                }
            previous_row, previous_page, previous_records = row, page, records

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

    def count(self, kind):
        # A heartbeat does not need to aggregate all imported measurements.
        validate_kind(kind)
        with closing(self.connect()) as db:
            return db.execute("SELECT COUNT(*) FROM readings WHERE kind=?", (kind,)).fetchone()[0]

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

    def export_csv(self, stream: TextIO, *, kind="live", limit=None, excel=False):
        validate_kind(kind)
        if limit is not None:
            validate_limit(limit)
        writer = csv.DictWriter(stream, fieldnames=FIELDS, delimiter=";" if excel else ",")
        writer.writeheader()
        query = ("SELECT timestamp,temperature_c,humidity_pct,source,kind FROM readings"
                 " WHERE kind=? ORDER BY timestamp DESC,id DESC")
        parameters = (kind,)
        if limit is not None:
            query += " LIMIT ?"
            parameters = (kind, limit)
        with closing(self.connect()) as connection:
            for row in connection.execute(query, parameters):
                values = dict(row)
                if excel:
                    for key in ("temperature_c", "humidity_pct"):
                        values[key] = str(values[key]).replace(".", ",")
                writer.writerow(values)
