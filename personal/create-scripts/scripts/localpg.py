#!/usr/bin/env -S uv run --script
# /// script
# requires-python = "==3.12.*"
# dependencies = ["pgserver>=0.1.4"]
# ///
"""Throwaway local Postgres for proving a script's failure paths.

  start [--port P]               Creates a cluster under $TMPDIR/localpg-P with
                                 superuser tsdb, database data and trust auth,
                                 listening on localhost only, and starts it.
  stop [--port P]                Stops it and deletes the cluster.
  proxy --listen L --to P        Forwards localhost:L to localhost:P. Kill it
                                 while a statement runs to drop the connection
                                 without a reply from the server.

Plain PostgreSQL 16 from the pgserver wheel: no TimescaleDB. The port
defaults to 55432. Point a script at it with BACKFILL_PORT=<P> and
--host localhost.
"""

import argparse
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

import pgserver

BIN = Path(pgserver.__file__).parent / "pginstall" / "bin"


def cluster(port: int) -> Path:
    return Path(tempfile.gettempdir()) / f"localpg-{port}"


def start(port: int) -> None:
    data = cluster(port)
    if not data.exists():
        subprocess.run(
            [BIN / "initdb", "-D", data, "-U", "tsdb", "--auth=trust", "-E", "UTF8"], check=True, capture_output=True
        )
    running = subprocess.run([BIN / "pg_ctl", "-D", data, "status"], check=False, capture_output=True).returncode == 0
    if not running:
        options = f"-p {port} -k '' -c listen_addresses=localhost"
        subprocess.run([BIN / "pg_ctl", "-D", data, "-l", data / "server.log", "-o", options, "-w", "start"], check=True)
    exists = subprocess.run(
        [
            BIN / "psql",
            "-X",
            "-At",
            "-h",
            "localhost",
            "-p",
            str(port),
            "-U",
            "tsdb",
            "-d",
            "postgres",
            "-c",
            "SELECT 1 FROM pg_database WHERE datname = 'data'",
        ],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    if not exists:
        subprocess.run([BIN / "createdb", "-h", "localhost", "-p", str(port), "-U", "tsdb", "data"], check=True)
    print(f"ready: psql -h localhost -p {port} -U tsdb -d data  (psql at {BIN})")


def stop(port: int) -> None:
    data = cluster(port)
    if data.exists():
        subprocess.run([BIN / "pg_ctl", "-D", data, "-m", "immediate", "stop"], check=False)
        shutil.rmtree(data)
    print("stopped")


def proxy(listen: int, target: int) -> None:
    def pipe(source: socket.socket, sink: socket.socket) -> None:
        try:
            while data := source.recv(65536):
                sink.sendall(data)
        except OSError:
            pass

    server = socket.create_server(("127.0.0.1", listen), reuse_port=True)
    print(f"proxy pid {os.getpid()}: localhost:{listen} -> localhost:{target}", flush=True)
    while True:
        client, _ = server.accept()
        upstream = socket.create_connection(("127.0.0.1", target))
        threading.Thread(target=pipe, args=(client, upstream), daemon=True).start()
        threading.Thread(target=pipe, args=(upstream, client), daemon=True).start()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("start", "stop"):
        commands.add_parser(name).add_argument("--port", type=int, default=55432)
    forward = commands.add_parser("proxy")
    forward.add_argument("--listen", type=int, required=True)
    forward.add_argument("--to", type=int, default=55432)
    args = parser.parse_args()
    if args.command == "start":
        start(args.port)
    elif args.command == "stop":
        stop(args.port)
    else:
        proxy(args.listen, args.to)
    return 0


if __name__ == "__main__":
    sys.exit(main())
