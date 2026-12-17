"""Preview and atomically merge CSV files into the separate readings archive."""
import csv
import hashlib
import io
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone

from .storage import FIELDS, validate_reading

MAX_BYTES = 128 * 1024 * 1024
MAX_ROWS = 600_000
_USB = ("estimated_at_utc", "first_seen_utc", "address", "temperature_c", "humidity_rh", "interval_seconds")
_VENDOR = ("Nummer", "Aufzeichnungszeit", "Temperatur(°C)", "Luftfeuchtigkeit(%)")
_UTC = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}(?::[0-9]{2}(?:\.[0-9]{1,6})?)?(?:Z|\+00:00)")
_WALL = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}")
_NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")


class InputError(ValueError):
    """Report only a stable error category and optional line, never uploaded data."""

    def __init__(self, code, line=None):
        super().__init__(code)
        self.code = code
        self.line = line


def _zone(offset):
    if offset is None:
        return None
    if not re.fullmatch(r"[+-](?:[01][0-9]|2[0-3]):[0-5][0-9]", offset):
        raise InputError("time")
    delta = timedelta(hours=int(offset[1:3]), minutes=int(offset[4:]))
    return timezone(delta if offset[0] == "+" else -delta)


def _timestamp(value, line, *, vendor=False, zone=None):
    try:
        if not (_WALL if vendor else _UTC).fullmatch(value):
            raise ValueError
        stamp = datetime.fromisoformat(value)
        if vendor:
            # Naive astimezone consults the system rules for *this date*, not
            # today's UTC offset. Check both folds and round-trip through UTC.
            wall = stamp
            stamp = wall.replace(tzinfo=zone).astimezone(timezone.utc)
            if zone is None and (
                stamp != wall.replace(fold=1).astimezone(timezone.utc)
                or stamp.astimezone().replace(tzinfo=None) != wall
            ):
                raise ValueError
        if not 1970 <= stamp.year <= 9998:
            raise ValueError
        return stamp.isoformat(timespec="microseconds").replace("+00:00", "Z")
    except (ValueError, OverflowError, OSError) as exc:
        raise InputError("vendor_time" if vendor and zone is None else "time", line) from exc


def _number(value, delimiter):
    if delimiter != ",":
        value = value.replace(",", ".")
    if not _NUMBER.fullmatch(value):
        raise ValueError
    return value


def _reading(fmt, fields, delimiter, zone, line):
    if fmt == "vendor":
        if not re.fullmatch("[0-9]+", fields["Nummer"]):
            raise ValueError
        stamp = _timestamp(fields["Aufzeichnungszeit"], line, vendor=True, zone=zone)
        temp, rh = fields["Temperatur(°C)"], fields["Luftfeuchtigkeit(%)"]
        source = "FreeTec vendor export"  # Same identity as the offline converter.
    elif fmt == "usb":
        seen = _timestamp(fields["first_seen_utc"], line)
        estimate = fields["estimated_at_utc"]
        stamp = _timestamp(estimate, line) if estimate else seen
        if stamp > seen:
            raise InputError("time", line)
        address, interval = fields["address"], fields["interval_seconds"]
        if not all(re.fullmatch("[0-9]{1,5}", n) for n in (address, interval)):
            raise ValueError
        if int(address) > 65535 or not 1 <= int(interval) <= 14400:
            raise ValueError
        basis = "estimated" if estimate else "first seen"
        source = f"USB CSV {basis} | address {int(address)} | {int(interval)} s"
        if estimate:
            source += f" | first seen {seen}"
        temp, rh = fields["temperature_c"], fields["humidity_rh"]
    else:
        stamp = _timestamp(fields["timestamp"], line)
        temp, rh = fields["temperature_c"], fields["humidity_pct"]
        source = fields["source"]
    return validate_reading(stamp, _number(temp, delimiter), _number(rh, delimiter),
                            source, fields.get("kind", "live"))


def _lines(stream):
    # No supported field can contain a newline. Bound each physical record
    # before csv.reader can allocate millions of columns for a single bad line.
    line = 0
    while raw := stream.readline(4097):
        line += 1
        if len(raw) > 4096:
            raise InputError("row", line)
        yield raw


def _stage(db, stream, offset, digest):
    lines = _lines(stream)
    header = next(lines, None)
    if header is None:
        raise InputError("empty")
    delimiter = "\t" if "\t" in header else ";" if ";" in header else ","
    try:
        names = tuple(next(csv.reader([header], delimiter=delimiter, strict=True)))
    except csv.Error as exc:
        raise InputError("format", 1) from exc
    if names == _USB:
        fmt = "usb"
    elif names == _VENDOR:
        fmt = "vendor"
    elif len(names) == len(set(names)) and set(names) in (set(FIELDS), set(FIELDS[:-1])):
        fmt = "normalized"
    else:
        raise InputError("format", 1)
    if offset is not None and fmt != "vendor":
        raise InputError("time")
    zone = _zone(offset)
    digest.update(b"\0" + (offset or "local").encode("ascii") + b"\0")
    count = 0
    kind = None
    reader = csv.reader(lines, delimiter=delimiter, strict=True)
    try:
        for values in reader:
            line = reader.line_num + 1
            if not values:
                continue
            if count >= MAX_ROWS:
                raise InputError("size", line)
            if len(values) != len(names):
                raise InputError("row", line)
            fields = {k: v if k == "source" else v.strip() for k, v in zip(names, values)}
            try:
                row = _reading(fmt, fields, delimiter, zone, line)
            except InputError:
                raise
            except ValueError as exc:
                raise InputError("row", line) from exc
            if kind is not None and kind != row[4]:
                raise InputError("mixed", line)
            kind = row[4]
            if fmt == "vendor":
                digest.update(row[0].encode("ascii"))
            db.execute("INSERT OR IGNORE INTO pending VALUES (?,?,?,?,?)", (*row[:4], line))
            count += 1
    except csv.Error as exc:
        raise InputError("row", reader.line_num + 1) from exc
    if not count:
        raise InputError("empty")
    return fmt, kind, count


def _merge(db, fmt, kind, count, digest, confirm):
    first = db.execute("SELECT MIN(timestamp) FROM pending").fetchone()[0]
    last = db.execute("SELECT MAX(timestamp) FROM pending").fetchone()[0]
    # Only now lock the main database. Scan the matching time range once
    # and look up complete keys, even when many records share one timestamp.
    db.execute("BEGIN" if confirm is None else "BEGIN IMMEDIATE")
    db.execute("""
        DELETE FROM pending WHERE (timestamp,temperature_c,humidity_pct,source) IN (
            SELECT timestamp,temperature_c,humidity_pct,source FROM readings
            WHERE kind=? AND timestamp BETWEEN ? AND ?
        )
    """, (kind, first, last))
    # Bind confirmation to exactly the missing rows, not just their count.
    added = 0
    for (line,) in db.execute("SELECT line FROM pending ORDER BY timestamp,temperature_c,humidity_pct,source"):
        digest.update(line.to_bytes(4, "big"))
        added += 1
    token = digest.hexdigest()
    if confirm is not None:
        if confirm != token:
            raise InputError("preview")
        db.execute("""
            INSERT INTO readings(timestamp,temperature_c,humidity_pct,source,kind)
            SELECT timestamp,temperature_c,humidity_pct,source,? FROM pending
        """, (kind,))
    return dict(format=fmt, kind=kind, rows=count, duplicates=count-added, added=added,
                first=first, last=last, digest=token)


def read_csv(store, payload: bytes, *, offset=None, confirm=None) -> dict:
    """Preview without changing main, or commit a matching preview in one transaction."""
    if len(payload) > MAX_BYTES:
        raise InputError("size")
    encoding = "utf-16" if payload.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
    digest = hashlib.sha256(payload)
    try:
        with closing(store.connect()) as db, db:
            db.row_factory = None
            db.execute("""
                CREATE TEMP TABLE pending (
                    timestamp TEXT, temperature_c REAL, humidity_pct REAL, source TEXT,
                    line INTEGER, PRIMARY KEY(timestamp,temperature_c,humidity_pct,source)
                ) WITHOUT ROWID
            """)
            with io.TextIOWrapper(io.BytesIO(payload), encoding=encoding, newline="") as stream:
                info = _stage(db, stream, offset, digest)
            db.commit()  # Only connection-local staging; no main database changes.
            return _merge(db, *info, digest, confirm)
    except UnicodeError as exc:
        raise InputError("format") from exc
    except sqlite3.OperationalError as exc:
        if (getattr(exc, "sqlite_errorcode", 0) & 255) in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
            raise InputError("busy") from exc
        raise
