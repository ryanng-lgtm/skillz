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
to run next, and be safe to run again. Scripts are Python 3.13 single files
run by uv, with psycopg 3 declared inline. The repo's earlier bash MRs set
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
   `<plane>-<topic>/`, naming the data, not the verb (`ore-fx-bad-quotes`).
   A follow-up on the same job edits that folder; another job's folder and
   the root README stay untouched.

   | File | Holds |
   | --- | --- |
   | `<verb>.py` | The script: `fix.py`, `load.py`, `backfill.py`, `reset.py`, or the thing fixed (`fix-bar.py`) |
   | `README.md` | Step 5 |
   | `.gitignore` | `logs/`, plus `backups/` and `state/` when the script writes them, one per line |
   | `sql/*.sql` | Static DDL only, such as staging caggs |

3. **Write the script from `references/fix.py`.** Copy it and keep its
   plumbing (`Settings`, `Run`, `read`, `write`, `guard`, `copy_out`,
   `Stop`, `main`); replace the job: docstring, `APP_NAME`, window, expected
   count, queries and commands. It must have:
   - The PEP 723 header and the `uv run --script` shebang; psycopg is the
     only dependency, everything else is stdlib.
   - A module docstring that is both header and `--help`: what happened,
     with its date and numbers; each command; the safety rule; "one
     database at a time"; the log and `~/.pgpass` line; the exit statuses.
   - `<script> <command> --host <host> [--dry-run] [--yes]`. A read-only
     `check` comes first, then the write, then `restore` when there is a
     backup. One host per run, never a list or a loop over databases.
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
      (`ore-x/fix.py check --host <host>`), that each takes `--dry-run`, and
      that each run writes a log under `logs/` and stops at its first error.
   6. `## Order`: the numbered runbook per database, with the output to
      expect (`TOTAL 4416`).
   7. `## Rollback`: the exact restore command.
   8. `## Rehearsal`: the `BACKFILL_SEARCH_PATH` and `BACKFILL_WRITE_ROLE`
      exports for shared-dev.
   9. `## Settings`: `| Variable | Default | Meaning |` for every `BACKFILL_*`.
   10. `## What was tested` and `## What this does not solve`.
6. **Prove it locally.** Run `--help`, every command with `--dry-run`, and
   each argument error. Then start a throwaway Postgres with
   `uv run ${CLAUDE_SKILL_DIR}/scripts/localpg.py start` (plain
   PostgreSQL 16, no TimescaleDB; `stop` removes it), create the table's
   shape with the target rows and decoys the window must leave alone, and
   run each command with `BACKFILL_PORT=55432 --host localhost`. Force
   every failure path and check the last log line and the rows each time:
   - a count that differs from `--expect`;
   - a lock timeout: hold a row lock in another session, set
     `BACKFILL_LOCK_TIMEOUT=1s`;
   - a lost connection mid-write: run through `localpg.py proxy --listen
     55433`, hold a row lock, kill the proxy while the write waits;
   - the guard: rerun while that orphaned backend still waits, with
     `BACKFILL_WAIT_SECONDS=0`;
   - a read that cannot connect (a closed port);
   - a rerun after success, and `restore` twice.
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

`references/fix.py` implements each rule; a new script keeps all of them.

- **Exit statuses**: 0 done; 1 stopped part way; 2 a bad argument or
  setting, found before the first connection; 130 interrupted.
- **Validate before connecting**: every argument and setting, including
  anything that reaches SQL.
- **One unit, one transaction, one connection**: an hour, a day or a month,
  sized to finish well inside the statement timeout. A failure leaves the
  units before it done and its own rolled back, or unknown.
- **A write changes exactly what was counted.** Its transaction raises,
  and so rolls back, unless the rows it touched equal the rows counted or
  saved. Running a finished unit again changes nothing (`IS DISTINCT FROM`,
  `NOT EXISTS`, delete-then-insert per window).
- **Back up what cannot be rebuilt**: COPY the rows to `backups/` before
  they change, check the file's row count against the count, and give
  `restore` a way back that can itself run twice.
- **Classify a failure by its SQLSTATE.** With one, the server answered
  and the transaction rolled back: "failed and changed nothing". Without
  one, the connection failed before an answer: a read is retried a bounded
  number of times; a write is never retried, and the stop says it "may have
  committed or may still be running" and to run `check` first.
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
- **Credentials stay unread**: libpq reads `~/.pgpass`; the script removes
  `PGPASSWORD` and `PGSERVICE` from its environment. Never read or print
  `~/.pgpass`, `connections.env` or a token, and never put a database URL on
  a command line.
- **No write is ever retried** after its connection failed.

## Common mistakes

- **Looping over every database in one run.** A failure halfway leaves
  databases in different states and one log for all of them. One `--host`
  per run; the README's Order lists the databases.
- **Treating a failed write as "nothing changed".** Without an SQLSTATE it
  may have committed. Say so, and send Ryan to `check`.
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
  `CALL refresh_continuous_aggregate` cannot run in a transaction, so it
  gets its own guarded autocommit connection. Over a range whose source
  tier no longer holds the rows, a refresh deletes them: that is
  backfill-setup's territory (its Rules), not a fix script's.
- **Settings without the `BACKFILL_` prefix,** or a number in the code with
  no comment saying where it came from.
