"""Opt-in annual load test; run from the project root using python -m tests.year_archive."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import json
import sqlite3
import sys
import time

from filament_monitor.storage import Store
from filament_monitor.history import window


def seed(path):
    # Simulate the app's overlapping page snapshots rather than assuming a
    # specific logger can wrap. Each synthetic cycle starts with a new baseline.
    if path.exists():
        raise FileExistsError(path)
    Store(path)
    end = datetime(2026, 12, 15, 15, tzinfo=timezone.utc)
    start = end - timedelta(days=365)
    n = 525600
    db = sqlite3.connect(path)
    db.execute("PRAGMA synchronous=OFF")  # Disposable benchmark database only.
    values = []
    t = time.perf_counter()
    for i in range(n):
        page, slot = divmod(i % (254*64), 64)
        page += 1
        at = start + timedelta(seconds=60*i+30)
        if slot == 0:
            rows = []
            doc = dict(page=page, records=rows, configuration={"interval_seconds":60})
            if page == 1:
                values.append(((at-timedelta(seconds=1)).isoformat(timespec="microseconds"),
                               json.dumps(doc)))
            else:
                doc["continued_from_page"] = page - 1
        rows.append(dict(address=page*256+slot*4, temperature_c=37.5 if i==1234 else 20+i%3,
                         humidity_rh=85 if i==5678 else 32+i%15, interval_seconds=60, recorded_at=None))
        values.append((at.isoformat(timespec="microseconds"), json.dumps(doc,separators=(',',':'))))
        doc.pop("continued_from_page",None)
        if len(values)>=1000 or i==n-1:
            db.executemany("INSERT INTO usb_snapshots(observed_at,sha256,provenance,snapshot_json)"
                           " VALUES(?,printf('%064d',0),'native_usb_capture',?)",values)
            values.clear()
    db.commit()
    db.close()
    print("Source bytes",path.stat().st_size,"seed seconds",time.perf_counter()-t,flush=True)
    t = time.perf_counter()
    store = Store(path)
    print("With projection",path.stat().st_size,"migration seconds",time.perf_counter()-t,flush=True)
    for days in [1/24, 6/24, 1, 7, 30, 365]:
        t = time.perf_counter()
        until = int(end.timestamp()*1000)
        data = window(store,until-int(days*86400000),until)
        assert data['count'] == int(days*1440), data['count']
        assert len(data['points']) <= 2880
        if days==365:
            assert max(r['temperature_c'] for r in data['points']) == 37.5
            assert max(r['humidity_rh'] for r in data['points']) == 85
            assert abs(data['mean_t'] - (21 + (37.5-21)/n)) < 1e-8
        print(days,"days",data['count'],"rows",len(data['points']),"plotted",
              len(json.dumps(data)),"bytes",time.perf_counter()-t,"s",flush=True)


if __name__ == "__main__":
    seed(Path(sys.argv[1]))
