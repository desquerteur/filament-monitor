"""Indexed projection of confirmed additions and bounded, peak-preserving plots."""
from contextlib import closing
from datetime import datetime, timedelta, timezone

DAY_MS = 86_400_000
_PLOT_VERSION = "anchor-v2:"


def micros(stamp):
    return round(datetime.fromisoformat(stamp).timestamp() * 1_000_000)


def stamp(us):
    return (datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(microseconds=us)).isoformat(timespec="microseconds")


def initialize(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS usb_plot (
            moment INTEGER, capture INTEGER, address INTEGER, temperature REAL, rh INTEGER,
            seconds INTEGER, lower_us INTEGER, upper_us INTEGER, estimated INTEGER,
            PRIMARY KEY(moment, capture, address)
        ) WITHOUT ROWID;
        CREATE TABLE IF NOT EXISTS usb_plot_head (
            singleton INTEGER PRIMARY KEY CHECK(singleton=1), capture INTEGER, digest TEXT, observed TEXT
        );
        CREATE TRIGGER IF NOT EXISTS usb_plot_invalidate AFTER DELETE ON usb_snapshots
        BEGIN
            DELETE FROM usb_plot_head;
        END;
    """)


def sync(db, additions):
    """Call inside the capture transaction. Rebuild once on upgrade or clock reversal."""
    head = db.execute("SELECT capture,digest,observed FROM usb_plot_head").fetchone()
    last = db.execute("SELECT id,sha256,observed_at FROM usb_snapshots ORDER BY id DESC LIMIT 1").fetchone()
    # Version only the derived cache. Older builds also rebuild on a mismatch.
    if last:
        last = (last[0], _PLOT_VERSION + last[1], last[2])
    if head and last and tuple(head) == tuple(last):
        return
    latest = db.execute("SELECT id,observed_at FROM usb_snapshots ORDER BY observed_at DESC,id DESC LIMIT 2").fetchall()
    if (head and last and (head[1] or "").startswith(_PLOT_VERSION) and last[0] == head[0]+1 and last[2] > head[2]
            and len(latest) == 2 and latest[0][0] == last[0] and latest[1][0] == head[0]):
        # Include the preceding snapshot as context, but never emit its records twice.
        rows = db.execute("SELECT * FROM usb_snapshots WHERE id>=? ORDER BY id", (head[0],))
        skip = head[0]
    else:
        db.execute("DELETE FROM usb_plot")
        db.execute("DELETE FROM usb_plot_head")
        if not last:
            return
        rows = db.execute("SELECT * FROM usb_snapshots ORDER BY observed_at,id")
        skip = 0

    def values():
        for capture, r in additions(rows):
            if capture <= skip:
                continue
            upper = micros(r["first_observed_at"])
            yield (micros(r["estimated_at"]) if "estimated_at" in r else upper,
                   capture, r["address"], r["temperature_c"], r["humidity_rh"],
                   r["interval_seconds"], micros(r["observed_after"]), upper, int("estimated_at" in r))

    db.executemany("INSERT INTO usb_plot VALUES(?,?,?,?,?,?,?,?,?)", values())
    db.execute("INSERT OR REPLACE INTO usb_plot_head VALUES(1,?,?,?)", tuple(last))


def validate_window(start, end):
    if not 0 <= start < end <= 253402300799999 or end-start > 367*DAY_MS:
        raise ValueError("invalid plot window")


def export_rows(store, start, end):
    """Yield every confirmed addition, not the decimated chart or repeated USB pages."""
    validate_window(start, end)
    with closing(store.connect()) as db:
        rows = db.execute("SELECT moment,estimated,upper_us,address,temperature,rh,seconds "
                          "FROM usb_plot WHERE moment BETWEEN ? AND ? ORDER BY moment,capture,address",
                          (start * 1000, end * 1000 + 999))
        yield ("estimated_at_utc", "first_seen_utc", "address", "temperature_c", "humidity_rh", "interval_seconds")
        for moment, estimated, upper, address, temp, rh, interval in rows:
            yield (stamp(moment) if estimated else "", stamp(upper), address, temp, rh, interval)


def window(store, start, end):
    """Return real paired samples, not averages. Never join across a hidden gap."""
    validate_window(start, end)
    with closing(store.connect()) as db:
        db.row_factory = None
        rows = db.execute("SELECT * FROM usb_plot WHERE moment BETWEEN ? AND ? "
                          "ORDER BY moment,capture,address", (start*1000, end*1000 + 999))
        return _summarize(rows, start, end)


def csv_window(store, kind, start=None, end=None):
    """Plot only imported rows. The default extent includes older files too."""
    if start is not None and not 0 <= start < end <= 253402300799999:
        raise ValueError("invalid CSV window")
    with closing(store.connect()) as db:
        db.execute("BEGIN")
        if start is None:
            limits = [db.execute(
                "SELECT timestamp FROM readings WHERE kind=? ORDER BY timestamp " + order + " LIMIT 1",
                (kind,)).fetchone() for order in ("ASC", "DESC")]
            if not limits[0]:
                return _summarize([], 0, 900000)
            start, end = [micros(row[0])//1000 for row in limits]
            if end - start < 900000:
                start = max(0, min(253402300799999-900000, (start+end-900000)//2))
                end = start + 900000
        # The validated readings archive uses fixed-width UTC microseconds.
        lo = stamp(start*1000).replace("+00:00", "Z")
        hi = stamp(end*1000+999).replace("+00:00", "Z")
        rows = db.execute(
            "SELECT timestamp,id,temperature_c,humidity_pct FROM readings "
            "WHERE kind=? AND timestamp BETWEEN ? AND ? ORDER BY timestamp,id",
            (kind, lo, hi))

        def samples():
            for value, row_id, temp, rh in rows:
                t = micros(value)
                yield (t, 0, row_id, temp, rh, 0, t, t, 0)

        return _summarize(samples(), start, end)


def _summarize(rows, start, end):
    first = start * 1000
    width = max(1, ((end-start)*1000 + 479)//480)
    count = estimates = gaps = segment = 0
    total_t = total_h = 0.0
    previous = None
    samples, group = [], []
    bucket = -1
    raw = []
    for row in rows:
        t, _, _, temp, rh, seconds, _, _, estimated = row
        # Allow PC read jitter on slower USB logs. CSV has no verified cadence.
        tolerance = max(180_000_000, seconds * 1_500_000)
        if previous is not None and (t == previous or t-previous > tolerance):
            segment += 1
            gaps += int(t != previous)
        previous = t
        item = (count, segment, row)
        if count < 2000:
            raw.append(item)
        count += 1
        total_t += temp
        total_h += rh
        estimates += estimated
        key = min(479, (t-first)//width)
        if key != bucket:
            samples.extend(group)
            group = [item]*6
            bucket = key
        group[1] = item
        if temp < group[2][2][3]:
            group[2] = item
        if temp > group[3][2][3]:
            group[3] = item
        if rh < group[4][2][4]:
            group[4] = item
        if rh > group[5][2][4]:
            group[5] = item
    samples.extend(group)
    chosen = raw if count <= 2000 else sorted(set(samples))
    points = []
    prior = None
    for _, part, row in chosen:
        time, _, address, temp, rh, seconds, lower, upper, estimated = row
        point = dict(address=address, temperature_c=temp, humidity_rh=rh,
                     interval_seconds=seconds, first_observed_at=stamp(upper),
                     observed_after=stamp(lower), break_before=part != prior)
        if estimated:
            point["estimated_at"] = stamp(time)
        points.append(point)
        prior = part
    return dict(start=start, end=end, count=count, estimates=estimates, gaps=gaps,
                mean_t=total_t/count if count else None, mean_h=total_h/count if count else None,
                points=points)
