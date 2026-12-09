"""Explicit foreground CLI; only capture-usb opens a device transport."""
import argparse
import csv
import os
import sqlite3
import sys
from pathlib import Path

from .server import make_server
from .storage import Store


def default_db_path() -> Path:
    local = os.environ.get("LOCALAPPDATA")
    if local:
        return Path(local) / "FilamentMonitor" / "readings.sqlite3"
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "filament-monitor" / "readings.sqlite3"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Local-only filament measurement archive")
    parser.add_argument("--db", type=Path, default=default_db_path())
    subcommands = parser.add_subparsers(dest="command", required=True)
    serve = subcommands.add_parser("serve", help="Run the read-only loopback web UI/API")
    serve.add_argument("--host", choices=("127.0.0.1", "localhost"), default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8766)
    importer = subcommands.add_parser("import", help="Import CSV with an explicit data classification")
    importer.add_argument("input", type=Path)
    importer.add_argument("--kind", choices=("live", "demo"), required=True)
    exporter = subcommands.add_parser("export", help="Export all rows of one kind to a new CSV")
    exporter.add_argument("output", type=Path)
    exporter.add_argument("--kind", choices=("live", "demo"), required=True)
    capture = subcommands.add_parser("capture-usb", help="Read one bounded FreeTec USB latest-page snapshot")
    capture.add_argument("--watch", action="store_true", help="Poll in the foreground until Ctrl+C")
    capture.add_argument("--interval", type=int, help="Seconds after each watch attempt (60..86400, default 60)")
    import_snapshot = subcommands.add_parser(
        "import-usb-snapshot", help="Decode a saved capture offline, without opening USB",
    )
    import_snapshot.add_argument("input", type=Path)
    import_snapshot.add_argument("--observed-at", required=True, help="Original host capture time in ISO 8601 UTC")
    export_snapshots = subcommands.add_parser(
        "export-usb-snapshots", help="Export sanitized USB capture history to a new JSONL file",
    )
    export_snapshots.add_argument("output", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "import" and args.input.stat().st_size > 20 * 1024 * 1024:
            raise ValueError("CSV import is limited to 20 MiB")
        store = Store(args.db)
        if args.command == "import":
            with args.input.open("r", encoding="utf-8-sig", newline="") as stream:
                count = store.import_csv(stream, kind=args.kind)
            print(f"Imported {count} {args.kind} readings.")
        elif args.command == "export":
            # Never overwrite the database, an existing export, or an unrelated file.
            with args.output.open("x", encoding="utf-8", newline="") as stream:
                store.export_csv(stream, kind=args.kind)
            print(f"Exported {args.kind} readings to {args.output}")
        elif args.command == "capture-usb":
            from .device_capture import run_collector

            return run_collector(store, watch=args.watch, interval=args.interval)
        elif args.command == "import-usb-snapshot":
            from .device_capture import import_usb_snapshot

            count = import_usb_snapshot(store, args.input, observed_at=args.observed_at)
            print(f"Imported {count} USB stored records from an offline capture.")
        elif args.command == "export-usb-snapshots":
            with args.output.open("x", encoding="utf-8", newline="\n") as stream:
                count = store.export_usb_snapshots(stream)
            print(f"Exported {count} sanitized USB snapshots.")
        else:
            if not 1 <= args.port <= 65535:
                raise ValueError("port must be between 1 and 65535")
            with make_server(store, host=args.host, port=args.port) as server:
                print(f"Local-only dashboard: http://127.0.0.1:{args.port}", flush=True)
                print("The web server does not acquire sensor data. Ctrl+C stops it.", flush=True)
                server.serve_forever()
        return 0
    except KeyboardInterrupt:
        return 0
    except (OSError, ValueError, UnicodeError, csv.Error, sqlite3.Error) as exc:
        if args.command == "capture-usb" and isinstance(exc, (OSError, sqlite3.Error)):
            print("Error: local capture database unavailable.", file=sys.stderr)
        else:
            print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
