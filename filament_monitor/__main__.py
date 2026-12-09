"""Explicit foreground CLI; never opens device transports or changes networking."""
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
        else:
            if not 1 <= args.port <= 65535:
                raise ValueError("port must be between 1 and 65535")
            with make_server(store, host=args.host, port=args.port) as server:
                print(f"Local-only dashboard: http://127.0.0.1:{args.port}", flush=True)
                print("No sensor acquisition is active. Ctrl+C stops the server.", flush=True)
                server.serve_forever()
        return 0
    except KeyboardInterrupt:
        return 0
    except (OSError, ValueError, UnicodeError, csv.Error, sqlite3.Error) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
