#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = ["psycopg[binary]>=3.2"]
# ///
"""Remove the later copy of the OKX funding rates written twice on 2026-10-03.

A replayer rerun on 2026-10-04 wrote every OKX funding rate of 2026-10-03 a
second time, with a later ingested_at, so the funding chart doubled.

  check    Read-only. Counts the later copies per hour.
  delete   Saves each hour's later copies to a CSV file under backups/,
           deletes them in one transaction that rolls back unless it
           matches the rows saved, and counts again. Stops unless the total
           equals --expect.
  restore  Puts the rows of one backup directory back, skipping rows that
           are already there. Can be run again.

Run it on one ore database at a time. Every statement runs in its own
connection. Each run writes a log under logs/ with one entry per statement
and stops at the first error. The password is read from ~/.pgpass only.
Exit status: 0 done, 1 stopped part way (the last log line says what changed
and what to run next), 2 bad arguments, 130 interrupted. See README.md.
"""

from __future__ import annotations

import argparse
import datetime as dt
import os
import re
import signal
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import psycopg
from psycopg import sql

APP_NAME = "ore-okx-funding-dup-fix"
# The day the rerun wrote twice. Every statement carries this window, so the
# script cannot touch another day.
WINDOW_START = dt.datetime(2026, 10, 3, tzinfo=dt.UTC)
WINDOW_END = dt.datetime(2026, 10, 4, tzinfo=dt.UTC)
# Later copies check counted on tsdb-0 on 2026-10-05; --expect overrides it
# for a database that differs.
EXPECTED_ROWS = 4416
HOST_PATTERN = re.compile(r"[A-Za-z0-9._-]+")
SCRIPT_DIR = Path(__file__).resolve().parent

# The later copies of one hour. The backup and the delete use the same
# condition, so they cannot disagree on which rows they mean.
LATER_COPIES = sql.SQL("""
    f.exchange = 'OKX'
    AND f.ts >= {hour} AND f.ts < {hour} + interval '1 hour'
    AND f.ts >= {start} AND f.ts < {end}
    AND EXISTS (SELECT 1 FROM funding_rate AS e
                 WHERE e.exchange = f.exchange AND e.symbol = f.symbol
                   AND e.ts = f.ts AND e.ingested_at < f.ingested_at)""")

COUNT = sql.SQL("""
SELECT date_trunc('hour', f.ts) AS hour, count(*)
  FROM funding_rate AS f
  JOIN funding_rate AS e
    ON e.exchange = f.exchange AND e.symbol = f.symbol AND e.ts = f.ts
   AND e.ingested_at < f.ingested_at
 WHERE f.exchange = 'OKX' AND f.ts >= {start} AND f.ts < {end}
 GROUP BY 1
 ORDER BY 1""")


@dataclass(frozen=True)
class Settings:
    """Connection and timing settings, from BACKFILL_* environment variables."""

    port: int
    dbname: str
    user: str
    lock_timeout: str
    statement_timeout: str
    read_attempts: int
    read_retry_seconds: int
    wait_seconds: int
    log_dir: Path
    backup_dir: Path
    # Rehearsal on shared-dev: a scratch schema first on the search path, and
    # the role write sessions take. Both empty on ore and cme.
    search_path: str
    write_role: str

    @classmethod
    def from_env(cls) -> Settings:
        """Reads the settings; raises ValueError on a value that is not valid."""
        env = os.environ.get

        def number(name: str, default: str) -> int:
            value = env(name, default)
            if not value.isdigit():
                raise ValueError(f"{name} must be a whole number, got {value!r}")
            return int(value)

        settings = cls(
            port=number("BACKFILL_PORT", "5432"),
            dbname=env("BACKFILL_DB", "data"),
            user=env("BACKFILL_USER", "tsdb"),
            lock_timeout=env("BACKFILL_LOCK_TIMEOUT", "5s"),
            statement_timeout=env("BACKFILL_STATEMENT_TIMEOUT", "2min"),
            read_attempts=number("BACKFILL_READ_ATTEMPTS", "3"),
            read_retry_seconds=number("BACKFILL_READ_RETRY_SECONDS", "30"),
            wait_seconds=number("BACKFILL_WAIT_SECONDS", "900"),
            log_dir=Path(env("BACKFILL_LOG_DIR", str(SCRIPT_DIR / "logs"))),
            backup_dir=Path(env("BACKFILL_BACKUP_DIR", str(SCRIPT_DIR / "backups"))),
            search_path=env("BACKFILL_SEARCH_PATH", ""),
            write_role=env("BACKFILL_WRITE_ROLE", ""),
        )
        name = r"[a-z_][a-z0-9_]*"
        if settings.search_path and not re.fullmatch(rf"{name}(,{name})*", settings.search_path):
            raise ValueError(f"BACKFILL_SEARCH_PATH must be a comma list of schema names, got {settings.search_path!r}")
        if settings.write_role and not re.fullmatch(name, settings.write_role):
            raise ValueError(f"BACKFILL_WRITE_ROLE must be a role name, got {settings.write_role!r}")
        if settings.read_attempts < 1:
            raise ValueError("BACKFILL_READ_ATTEMPTS must be at least 1")
        return settings


class Stop(Exception):
    """A run that failed part way. The message says what changed and what to run next."""


class Mismatch(Exception):
    """Raised inside a write's transaction to roll it back."""


def utc_now() -> str:
    return dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def lost_connection(error: psycopg.Error) -> bool:
    """True when the connection failed before the server answered.

    An error the server reported carries an SQLSTATE and its transaction
    rolled back. Without one, a write may have committed or may still be
    running on the server.
    """
    return error.sqlstate is None


class Run:
    """One run of one command against one database: its log, its numbered statements."""

    def __init__(self, settings: Settings, host: str, command: str) -> None:
        self.settings = settings
        self.host = host
        self.step = 0
        settings.log_dir.mkdir(parents=True, exist_ok=True)
        stamp = dt.datetime.now(dt.UTC).strftime("%Y%m%dT%H%M%SZ")
        self.log_path = settings.log_dir / f"{host}-{command}-{stamp}.log"
        self.log = self.log_path.open("a", encoding="utf-8")
        self.write_log(
            f"{utc_now()} START {command}\n"
            f"target: {settings.user}@{host}:{settings.port}/{settings.dbname}\n"
            f"options: {self.options('write')}\napplication_name: {APP_NAME}"
        )
        print(f"log: {self.log_path}", file=sys.stderr)

    def write_log(self, text: str) -> None:
        self.log.write(text + "\n")
        self.log.flush()

    def note(self, text: str) -> None:
        self.write_log(text)
        print(text, file=sys.stderr)

    def options(self, mode: str) -> str:
        s = self.settings
        options = f"-c lock_timeout={s.lock_timeout} -c statement_timeout={s.statement_timeout} -c timezone=UTC"
        if s.search_path:
            options += f" -c search_path={s.search_path}"
        if mode == "read":
            options += " -c default_transaction_read_only=on"
        elif s.write_role:
            options += f" -c role={s.write_role}"
        return options

    def connect(self, mode: str, app: str = APP_NAME) -> psycopg.Connection:
        s = self.settings
        return psycopg.connect(
            host=self.host,
            port=s.port,
            dbname=s.dbname,
            user=s.user,
            passfile=str(Path.home() / ".pgpass"),
            application_name=app,
            connect_timeout=15,
            options=self.options(mode),
            autocommit=True,
        )

    def entry(self, ok: bool, started: float, description: str, query: str, output: str) -> None:
        status = "ok" if ok else "failed"
        body = "\n".join("    " + line for line in f"{query}\n{output}".strip().splitlines())
        self.write_log(f"{utc_now()} #{self.step} {status} {time.monotonic() - started:.0f}s {description}\n{body}")

    def read(self, description: str, query: sql.Composable) -> list[tuple]:
        """Runs one read-only statement; a lost connection is retried up to read_attempts times."""
        self.step += 1
        for attempt in range(1, self.settings.read_attempts + 1):
            started = time.monotonic()
            text = ""
            try:
                with self.connect("read") as conn:
                    text = query.as_string(conn)
                    rows = conn.execute(query).fetchall()
            except psycopg.Error as error:
                self.entry(False, started, description, text, str(error))
                self.note(f"error: {error}".strip())
                if not lost_connection(error) or attempt == self.settings.read_attempts:
                    raise
                wait = self.settings.read_retry_seconds
                self.note(
                    f"{utc_now()} connection failed or lost on a read, attempt {attempt} of {self.settings.read_attempts}, next in {wait}s"
                )
                time.sleep(wait)
                continue
            self.entry(True, started, description, text, "\n".join("|".join(map(str, row)) for row in rows))
            return rows
        raise AssertionError("unreachable")

    def guard(self) -> None:
        """Waits until no earlier session of this script is running: a write whose connection dropped can still commit."""
        waited = 0
        query = (
            "SELECT string_agg(pid::text, ',') FROM pg_stat_activity WHERE application_name = %s AND state <> 'idle'"
        )
        while True:
            try:
                with self.connect("read", app=f"{APP_NAME}-guard") as conn:
                    pids = conn.execute(query, (APP_NAME,)).fetchone()[0]
            except psycopg.Error as error:
                raise Stop(f"could not read pg_stat_activity ({error}); nothing was written by this step") from error
            if not pids:
                return
            if waited >= self.settings.wait_seconds:
                raise Stop(
                    f"an earlier session (pid {pids}) is still running after {waited}s; wait for it or cancel it with pg_cancel_backend, then run check"
                )
            self.note(f"{utc_now()} waiting 30s: an earlier session (pid {pids}) is still running")
            time.sleep(30)
            waited += 30

    def write(self, description: str, work) -> int:
        """Runs work(conn) in one transaction after the guard. Never retried. Returns its row count."""
        self.step += 1
        self.guard()
        started = time.monotonic()
        try:
            with self.connect("write") as conn, conn.transaction():
                rows, text = work(conn)
        except Mismatch as error:
            self.entry(False, started, description, "", str(error))
            raise Stop(f"{description}: {error}; the transaction rolled back and changed nothing") from error
        except psycopg.Error as error:
            self.entry(False, started, description, "", str(error))
            self.note(f"error: {error}".strip())
            if lost_connection(error):
                raise Stop(
                    f"{description} lost its connection, so it may have committed or may still be running"
                ) from error
            raise Stop(f"{description} failed and changed nothing") from error
        self.entry(True, started, description, text, f"{rows} rows")
        return rows

    def copy_out(self, description: str, query: sql.Composable, path: Path) -> int:
        """Saves the rows of query to a CSV file on a read-only connection. Returns the rows written."""
        self.step += 1
        started = time.monotonic()
        copy = sql.SQL("COPY ({}) TO STDOUT WITH (FORMAT csv, HEADER)").format(query)
        with self.connect("read") as conn, conn.cursor() as cur, path.open("wb") as out:
            text = copy.as_string(conn)
            with cur.copy(copy) as rows:
                for chunk in rows:
                    out.write(chunk)
            saved = cur.rowcount
        self.entry(True, started, description, text, f"{saved} rows to {path}")
        return saved


def later_copies(hour: dt.datetime) -> sql.Composable:
    return LATER_COPIES.format(hour=sql.Literal(hour), start=sql.Literal(WINDOW_START), end=sql.Literal(WINDOW_END))


def count_query() -> sql.Composable:
    return COUNT.format(start=sql.Literal(WINDOW_START), end=sql.Literal(WINDOW_END))


def backup_query(hour: dt.datetime) -> sql.Composable:
    return sql.SQL("SELECT f.* FROM funding_rate AS f WHERE {}").format(later_copies(hour))


def delete_query(hour: dt.datetime) -> sql.Composable:
    return sql.SQL("DELETE FROM funding_rate AS f WHERE {}").format(later_copies(hour))


def print_count(rows: list[tuple]) -> None:
    for hour, count in rows:
        print(f"{hour:%Y-%m-%d %H:%M}|{count}")
    print(f"TOTAL {sum(count for _, count in rows)}", flush=True)


def command_check(run: Run, args: argparse.Namespace) -> None:
    try:
        rows = run.read("count the later copies per hour", count_query())
    except psycopg.Error as error:
        raise Stop("the count failed; nothing was changed") from error
    print_count(rows)
    run.note(f"{utc_now()} DONE")


def command_delete(run: Run, args: argparse.Namespace) -> None:
    try:
        rows = run.read("count the later copies per hour", count_query())
    except psycopg.Error as error:
        raise Stop("the count failed; nothing was changed") from error
    total = sum(count for _, count in rows)
    if total != args.expect:
        raise Stop(
            f"found {total} later copies, expected {args.expect}; nothing was changed. Run check and pass --expect if the difference is understood"
        )
    backup_dir = run.settings.backup_dir / f"{run.host}-{dt.datetime.now(dt.UTC):%Y%m%dT%H%M%SZ}"
    backup_dir.mkdir(parents=True)
    run.note(f"backups: {backup_dir}")
    deleted = 0
    for hour, count in rows:
        path = backup_dir / f"{hour:%Y-%m-%dT%H}.csv"
        try:
            saved = run.copy_out(f"save the later copies of {hour:%H:%M}", backup_query(hour), path)
        except psycopg.Error as error:
            run.note(f"error: {error}")
            raise Stop(
                f"saving {hour:%H:%M} failed; {deleted} rows of the hours before it are deleted and saved under {backup_dir}. Run check, then delete again with --expect set to its TOTAL"
            ) from error
        if saved != count:
            raise Stop(
                f"{path} holds {saved} rows, the count said {count}; {hour:%H:%M} was not deleted. Run check, then delete again"
            )

        def delete(conn: psycopg.Connection, hour: dt.datetime = hour, saved: int = saved) -> tuple[int, str]:
            query = delete_query(hour)
            matched = conn.execute(query).rowcount
            if matched != saved:
                raise Mismatch(f"expected {saved} rows, matched {matched}")
            return matched, query.as_string(conn)

        try:
            deleted += run.write(f"delete the later copies of {hour:%H:%M}", delete)
        except Stop as stop:
            raise Stop(
                f"{stop}. {deleted} rows of the hours before it are deleted. Run check before anything else, then delete again with --expect set to its TOTAL; to undo, restore --dir {backup_dir}"
            ) from stop
    try:
        left = run.read("count again", count_query())
    except psycopg.Error as error:
        raise Stop(f"the rows are deleted and saved under {backup_dir}; the count after failed. Run check") from error
    if left:
        raise Stop(f"later copies are still there after the delete: {left}. Run check")
    run.note(f"{utc_now()} DONE deleted {deleted} rows; to undo: fix.py restore --host {run.host} --dir {backup_dir}")


def command_restore(run: Run, args: argparse.Namespace) -> None:
    for path in sorted(args.dir.glob("*.csv")):

        def restore(conn: psycopg.Connection, path: Path = path) -> tuple[int, str]:
            conn.execute("CREATE TEMP TABLE restored (LIKE funding_rate) ON COMMIT DROP")
            with conn.cursor().copy("COPY restored FROM STDIN WITH (FORMAT csv, HEADER)") as copy:
                copy.write(path.read_bytes())
            insert = """INSERT INTO funding_rate
SELECT r.* FROM restored AS r
 WHERE NOT EXISTS (SELECT 1 FROM funding_rate AS f
                    WHERE f.exchange = r.exchange AND f.symbol = r.symbol
                      AND f.ts = r.ts AND f.ingested_at = r.ingested_at)"""
            return conn.execute(insert).rowcount, insert

        try:
            run.write(f"restore {path.name}", restore)
        except Stop as stop:
            raise Stop(f"{stop}. The files before it are restored; restore can be run again") from stop
    run.note(f"{utc_now()} DONE restored {args.dir}")


def dry_run(settings: Settings, args: argparse.Namespace) -> None:
    """Prints the target and the SQL. Connects to nothing."""
    print(f"target: {settings.user}@{args.host}:{settings.port}/{settings.dbname}\napplication_name: {APP_NAME}")
    hour = WINDOW_START
    if args.command in ("check", "delete"):
        print(f"-- 1. count the later copies per hour\n{count_query().as_string(None)};")
    if args.command == "delete":
        print(f"-- 2. stop unless the total is {args.expect}; then per hour, e.g. {hour:%H:%M}:")
        print(f"COPY ({backup_query(hour).as_string(None)}) TO STDOUT WITH (FORMAT csv, HEADER);")
        print(f"{delete_query(hour).as_string(None)};  -- rolls back unless it matches the rows saved")
        print("-- 3. count again; expect no rows")
    if args.command == "restore":
        for path in sorted(args.dir.glob("*.csv")):
            print(f"-- restore {path}: COPY into a temp table, INSERT the rows not already there")


def confirm(args: argparse.Namespace, settings: Settings) -> None:
    if args.yes or args.dry_run or args.command == "check":
        return
    try:
        with open("/dev/tty", "r+", encoding="utf-8") as tty:
            tty.write(f"Run {args.command} on {args.host}/{settings.dbname}? [y/N] ")
            tty.flush()
            answer = tty.readline().strip()
    except OSError:
        fail("confirmation required: no terminal, pass --yes")
    if answer not in ("y", "Y", "yes"):
        fail("not confirmed")


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="fix.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("command", choices=("check", "delete", "restore"))
    parser.add_argument("--host", required=True, help="database host")
    parser.add_argument(
        "--expect",
        type=int,
        default=EXPECTED_ROWS,
        help=f"later copies the delete must find [default: {EXPECTED_ROWS}]",
    )
    parser.add_argument("--dir", type=Path, help="backup directory a delete wrote (restore only)")
    parser.add_argument("--yes", action="store_true", help="confirm delete or restore without a prompt")
    parser.add_argument("--dry-run", action="store_true", help="print the target and the SQL, connect to nothing")
    args = parser.parse_args(argv)
    if not HOST_PATTERN.fullmatch(args.host):
        parser.error(f"invalid host {args.host!r}")
    if args.expect < 1:
        parser.error(f"--expect must be a positive number, got {args.expect}")
    if args.command == "restore" and args.dir is None:
        parser.error("restore needs --dir")
    if args.command != "restore" and args.dir is not None:
        parser.error("--dir is only for restore")
    if args.dir is not None and not args.dir.is_dir():
        parser.error(f"no backup directory {args.dir}")
    return args


def interrupted(signum: int, frame: object) -> None:
    """Turns SIGTERM into the same stop as Ctrl-C."""
    raise KeyboardInterrupt


def fail(message: str) -> None:
    """Exits 2 on a problem found before anything was touched."""
    print(f"error: {message}", file=sys.stderr)
    sys.exit(2)


def main(argv: list[str]) -> int:
    args = parse_args(argv)
    for name in ("PGPASSWORD", "PGSERVICE", "PGSERVICEFILE"):
        os.environ.pop(name, None)
    os.umask(0o077)
    try:
        settings = Settings.from_env()
    except ValueError as error:
        fail(str(error))
    if args.dry_run:
        dry_run(settings, args)
        return 0
    confirm(args, settings)
    run = Run(settings, args.host, args.command)
    signal.signal(signal.SIGTERM, interrupted)
    commands = {"check": command_check, "delete": command_delete, "restore": command_restore}
    try:
        commands[args.command](run, args)
    except Stop as stop:
        run.note(f"{utc_now()} STOPPED at #{run.step}: {stop}")
        return 1
    except KeyboardInterrupt:
        run.note(
            f"{utc_now()} INTERRUPTED at #{run.step}: a write may still be running on the server; the next run waits for it"
        )
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
