---
name: create-scripts
description: >-
  Use when a one-off data job on the ore or cme databases needs a script in
  the tsdb-scripts repo: deleting bad or duplicated rows, correcting
  candles, resetting a watermark or history floor, loading or fetching
  missing data from a vendor API, or the scripted steps of a backfill, ready
  to open as an MR. Trigger: /create-scripts [what it fixes], "write a
  script for tsdb-scripts", "script to fix X on ore", "add a fix script".
---

# create-scripts — Python scripts for one-off ore and cme jobs, in tsdb-scripts

## Overview

tsdb-scripts holds one folder per data job on the ore or cme databases.
Ryan runs each script by hand against production, one database at a time,
so it has to stop at its first error, say exactly what it changed and what
to run next, and be safe to run again. Scripts use the repo's Python 3.13+
uv project and its `tsdb_scripts` library. The repo's earlier bash MRs set
the folder, command line, logging and MR conventions kept here.

**Core principle: a script writes nothing it has not counted first, and
every way it can end tells Ryan what changed and what to run next.**

| The job also needs | Use |
| --- | --- |
| History a table or cagg does not hold yet: staging, fill, load, floor, expose | backfill-setup for the procedure and its gates; this skill for each script it calls for |
| A tsdb-gateway schema or retention change, a tsdb-move job, any merge | be-deploy |
| Its writes rehearsed on real data | shared-dev |
| The MR description | mr-markdown |
| Posting the MRs in OM Chat | mr-ready |

## Procedure

1. **Pin down the job** before any code: the plane and its databases, the
   exact rows as a window every statement will carry, the count of each
   from a read, what a rerun must do, and how to undo it. A read on ore or
   cme needs Ryan's go in this request: one short read-only statement per
   connection.
2. **Branch and folder.** `git -C ~/Documents/GitLab/tsdb-scripts fetch
   origin`, then a worktree at
   `~/Documents/GitLab/worktrees/<type>-<topic>/tsdb-scripts` on a new
   branch `<type>/<topic>` from `origin/main`. Type is `fix` for a repair,
   `feat` for anything that adds or builds data. The folder is
   `scripts/<plane>-<topic>/`, named for the data (`scripts/ore-fx-bad-quotes/`).
   Use the root `.gitignore` for `logs/`, `backups/` and `state/`. Omit a per-job `.gitignore`.
   A follow-up on the same job edits that folder; another job's folder and
   the root README stay untouched.

   | File | Holds |
   | --- | --- |
   | `<verb>.py` | The script: `fix.py`, `load.py`, `backfill.py`, `reset.py`, or the thing fixed (`fix-bar.py`) |
   | `README.md` | Step 5 |
   | `sql/*.sql` | Static DDL only, such as staging caggs |

3. **Start from the closest of `examples/fix.py`, `examples/load.py` and
   `examples/backfill.py` in tsdb-scripts.**
   Import the CLI, settings and database operations from `tsdb_scripts`.
   Keep the job's docstring, `JOB`, window, expected count, SQL and commands
   in `<verb>.py`. The project supplies psycopg. Use the standard library
   for other dependencies.
   - A module docstring that is both header and `--help`: what happened,
     with its date and numbers; each command; the safety rule; "one
     database at a time"; the log and `~/.pgpass` line; the exit statuses.
   - `uv run scripts/<job>/<verb>.py <command> --host <host> [--dry-run] [--yes]`
     from the repo root. A read-only `check` comes first, then the write,
     then `restore` when there is a backup. One host per run, never a list
     or a loop over databases.
   - Settings from `BACKFILL_*` environment variables only, defaults port
     5432, database `data`, user `tsdb`, each listed in the README.
   - A named constant for every number, with a comment saying where it
     came from (`# later copies check counted on tsdb-0 on 2026-10-05`).
   - Values reach SQL as parameters or `sql.Literal`, names as
     `sql.Identifier`, never by string formatting.
   - `--dry-run` prints the target and every statement and connects to
     nothing. When it must read to build the SQL, its help says so.
4. **Error handling**: every rule in the next section.
5. **README**, sentence-case `##` headings in this order, leaving out the
   ones the job has no content for:
   1. `# <Topic>`, then what the script does, for which databases, "one
      database at a time", and a step table when there are several commands.
   2. `## Before you start`: uv (it fetches Python 3.13), the login (`tsdb`,
      port 5432, database `data`, password in `~/.pgpass`), MRs that must be
      deployed first.
   3. `## The problem`: the incident, its date and its numbers.
   4. `## What the fix does`.
   5. `## Usage`: the command lines, run from the repo root
      (`uv run scripts/ore-x/fix.py check --host <host>`), that each takes `--dry-run`, and
      that each run writes a log under `logs/` and stops at its first error.
   6. `## Order`: the numbered runbook per database, with the output to
      expect (`TOTAL 4416`).
   7. `## Rollback`: the exact restore command.
   8. `## Rehearsal`: the `BACKFILL_SEARCH_PATH` and `BACKFILL_WRITE_ROLE`
      exports for shared-dev.
   9. `## Settings`: `| Variable | Default | Meaning |` for every `BACKFILL_*`.
   10. `## What was tested` and `## What this does not solve`.
6. **Prove it locally.** From the repo root, run `--help`, every command
   with `--dry-run`, and each argument error. Start plain PostgreSQL 16 with
   `uv run tools/localpg.py start`. Create the table's shape with the target
   rows and decoys the window must leave alone. Set `BACKFILL_PORT=55432`
   in the environment and pass `--host localhost` to each job command.
   Force every failure path and check the last log line and the rows each time:
   - a count that differs from `--expect`;
   - a lock timeout: hold a row lock in another session, set
     `BACKFILL_LOCK_TIMEOUT=1s`;
   - a lost connection before commit: run `uv run tools/localpg.py proxy --listen 55433`,
     point the job at `BACKFILL_PORT=55433` and kill the proxy while the write waits on a row lock;
   - the guard: rerun while that orphaned backend still waits, with
     `BACKFILL_PORT=55432` and `BACKFILL_WAIT_SECONDS=0`;
   - an uncertain commit: restart the proxy with `--drop-on-commit`, run the
     write through it and verify that the stop directs Ryan to run `check`;
   - a read that cannot connect (a closed port);
   - a rerun after success, and `restore` twice.

   Run `TSDB_SCRIPTS_LOCALPG_PORT=55432 task check` against the running
   server, then remove it with `uv run tools/localpg.py stop`.
7. **Rehearse on shared-dev** whenever the script writes or uses
   TimescaleDB: REQUIRED SUB-SKILL shared-dev, in a scratch schema through
   `BACKFILL_SEARCH_PATH` and `BACKFILL_WRITE_ROLE`.
8. **Commit and open the MR.** Commit with the commit skill:
   `<type>(<plane>): <imperative, lowercase>` with `- ` bullets. Push and
   open it as a draft: `glab mr create --draft`, titled
   `<type>(<plane>): add the <what it does> script`. Write the description
   with the mr-markdown skill, in its sections `## Summary`, `## Problem`,
   `## Solution`, `## Dependencies` and `## How to test`. Problem has the
   incident's date and numbers;
   Solution has one bullet per command and a last bullet on what the
   script does not touch; Dependencies has the MRs that go first, in merge
   order; How to test starts with `--dry-run` and `check` with the
   expected figures, and says plainly what ran where (local Postgres,
   shared-dev, nothing on ore or cme yet).
9. **Hand over the run.** Give Ryan the commands per database, in order.
   Run them yourself only on his go for that database in the current
   request, and report each run's last log line.

## Error handling

Use the shared library for connection handling, write outcomes and retries.

- **Exit statuses**: 0 done; 1 stopped part way; 2 a bad argument or
  setting, found before the first connection; 130 interrupted.
- **Validate before connecting**: every argument and setting, including
  anything that reaches SQL.
- **One unit, one transaction, one connection**: an hour, a day or a month,
  sized to finish well inside the statement timeout. Earlier committed
  units stay done when a later unit fails.
- **A write changes exactly what was counted.** Its transaction raises,
  and so rolls back, unless the rows it touched equal the rows counted or
  saved. Running a finished unit again changes nothing (`IS DISTINCT FROM`,
  `NOT EXISTS`, delete-then-insert per window).
- **Back up what cannot be rebuilt.** Reserve the host's backup directory
  with `run.backup_directory()`. For each counted delete, use
  `run.delete_with_backup()`. It checks the `DELETE … RETURNING` count
  against the expected count and syncs the backup before COMMIT in the
  same transaction. For an update, lock the old rows with `SELECT … FOR UPDATE`
  and sync their backup in the modifying transaction. Make `restore` safe to run twice.
- **Report a failed write by phase.** Failure to open a connection writes nothing.
  If the transaction fails before sending COMMIT, its changes roll back,
  even if the backend takes time to notice a lost connection. A confirmed
  rollback at COMMIT also changes nothing. An unclear COMMIT reply means
  the unit may have committed. Run `check` first. After a confirmed commit,
  a log or state-file failure leaves the unit committed. A `single` refresh
  that fails after dispatch can be partly done. Rerun that unit. See
  [Phases of a write in the tsdb-scripts README](https://gitlab.com/openmarketxyz/go-backend/tsdb-scripts/-/blob/main/README.md#phases-of-a-write).
- **Guard every write**: wait until no earlier session of the script
  (matched by `application_name`) is running, up to
  `BACKFILL_WAIT_SECONDS`, then stop.
- **Every stop says what changed and what to run next.** Raise `Stop` with
  the rows or units done, what did not happen, and the exact next command.
  The log's last line is `DONE …`, `STOPPED at #<n>: …` or
  `INTERRUPTED at #<n>: …`.
- **Failures are exceptions, not text**: no `except: pass`, no exception
  swallowed without becoming a `Stop`, no "no TOTAL line means it failed".
  stderr never mixes into output the script parses.
- **Every session** sets `lock_timeout`, `statement_timeout`,
  `timezone=UTC` and `application_name`; read sessions also set
  `default_transaction_read_only=on`.
- **One log per run** under `logs/`: START, target, options, then one entry
  per statement with its UTC time, number, ok or failed, seconds,
  description, and its SQL and output indented.
- **A fetch from an API** retries timeouts, 429 and 5xx with backoff, a
  bounded number of times, and stops on anything else. It never prints a
  response body or a token.

## Rules

- **Nothing runs on ore or cme without Ryan's go** for that database in
  the current request: reads, and each write step separately.
- **Credentials stay unread**: libpq reads `~/.pgpass`. The shared CLI clears
  every `PG*` environment variable. Never read or print
  `~/.pgpass`, `connections.env` or a token, and never put a database URL on
  a command line.
- **Leave retries to the library.** Reads have bounded connection retries.
  `Run.write` retries only confirmed rollbacks for lock timeout (`55P03`),
  serialization failure (`40001`) or deadlock (`40P01`).

## Common mistakes

- **Looping over every database in one run.** A failure halfway leaves
  databases in different states and one log for all of them. One `--host`
  per run; the README's Order lists the databases.
- **Treating a lost COMMIT reply as a rollback.** Run `check` on the same
  host before attempting another write.
- **Writing without the guard.** A rerun after a dropped connection can run
  next to the old backend, which is still working.
- **A shell script.** New scripts are Python. A shell wrapper around `psql`
  loses the SQLSTATE and costs a process per statement.
- **An MR in the generic shape.** The title is
  `<type>(<plane>): add the … script`, and the description follows
  mr-markdown's sections, not "Why / What / Testing".
- **A README without Order, Rollback or What was tested.** Ryan runs from
  the README; those are the sections he needs at 3am.
- **Refreshing a continuous aggregate as if it were a plain write.**
  Build each refresh with `units.refresh(..., refreshable_views=REFRESHABLE_VIEWS)`,
  using the job's permitted views and their UTC bucket widths. Dispatch
  it as a `single` unit through `run_units`. Refreshing a range after its
  source rows expire deletes that history. Follow backfill-setup's expose
  gates before adding a real view.
- **Settings without the `BACKFILL_` prefix,** or a number in the code with
  no comment saying where it came from.
