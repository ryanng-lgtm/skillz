#!/usr/bin/env bash
# @file fix.sh
# @brief Remove the later copy of the OKX funding rates written twice on 2026-10-03 from one ore database.
# @description
#   A replayer rerun on 2026-10-04 wrote every OKX funding rate of 2026-10-03
#   a second time, with a later ingested_at, so the funding chart doubled.
#   check counts the later copies per hour. delete saves each hour's copies
#   to a CSV file under backups/, deletes them in one statement that raises
#   and changes nothing unless it matches the rows saved, and counts again.
#   restore puts saved rows back.
#   Every statement runs in its own psql connection. Each run writes a log
#   under logs/ with one entry per statement and stops at the first error.
#   The password is read from ~/.pgpass only. See README.md.
set -euo pipefail

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
readonly SCRIPT_DIR
readonly BACKFILL_PORT=${BACKFILL_PORT:-5432}
readonly BACKFILL_DB=${BACKFILL_DB:-data}
readonly BACKFILL_USER=${BACKFILL_USER:-tsdb}
readonly BACKFILL_LOCK_TIMEOUT=${BACKFILL_LOCK_TIMEOUT:-5s}
readonly BACKFILL_STATEMENT_TIMEOUT=${BACKFILL_STATEMENT_TIMEOUT:-2min}
readonly BACKFILL_READ_ATTEMPTS=${BACKFILL_READ_ATTEMPTS:-3}
readonly BACKFILL_READ_RETRY_SECONDS=${BACKFILL_READ_RETRY_SECONDS:-30}
readonly BACKFILL_WAIT_SECONDS=${BACKFILL_WAIT_SECONDS:-900}
readonly BACKFILL_LOG_DIR=${BACKFILL_LOG_DIR:-$SCRIPT_DIR/logs}
readonly BACKFILL_BACKUP_DIR=${BACKFILL_BACKUP_DIR:-$SCRIPT_DIR/backups}
readonly APP_NAME=ore-okx-funding-dup-fix
# psql's exit status when the connection failed or was lost. A write that
# ends this way may have committed, or may still be running on the server.
readonly PSQL_CONNECTION_LOST=2
# The day the rerun wrote twice. Every statement carries this window, so the
# script cannot touch another day.
readonly WINDOW_START='2026-10-03 00:00:00+00'
readonly WINDOW_END='2026-10-04 00:00:00+00'
# Later copies check counted on tsdb-0 on 2026-10-05; --expect overrides it
# for a database that differs.
readonly EXPECTED_ROWS=4416

HOST=''
LOG=''
TMP=''
STEP=0
RESULT=''

:usage() {
    cat <<'EOF'
Usage:
    fix.sh check   --host <host> [--dry-run]
    fix.sh delete  --host <host> [--expect <n>] [--yes] [--dry-run]
    fix.sh restore --host <host> --dir <backup dir> [--yes] [--dry-run]
    fix.sh -h | --help

Commands:
    check    Read-only. Counts, per hour of 2026-10-03, the later copies of
             the OKX funding rates.
    delete   Saves each hour's later copies under backups/, deletes them,
             and counts again. Stops unless the total equals --expect.
    restore  Puts the rows of one backup directory back, skipping rows
             that are already there. Can be run again.

Options:
    --host <host>     Database host. Required.
    --expect <n>      Later copies the delete must find. [default: 4416]
    --dir <dir>       Backup directory a delete wrote.
    --yes             Confirm delete or restore without a prompt.
    --dry-run         Print the target and the SQL, connect to nothing.
    -h --help         Show this help.
EOF
}

# Prints a message to stderr.
:log() { printf '%s\n' "$*" >&2; }

# Stops on a bad argument or environment, before anything was written.
:die() {
    :log "error: $*"
    exit 2
}

:utc-now() { date -u +%Y-%m-%dT%H:%M:%SZ; }

# Writes a line to the run's log and to stderr.
:note() {
    printf '%s\n' "$*" >>"$LOG"
    :log "$*"
}

# Ends a run that failed part way. The reason says what changed and what to
# run next; exit 1 tells the caller the run did not finish.
:stop() {
    :note "$(:utc-now) STOPPED at #$STEP: $1"
    exit 1
}

# Runs on every exit. An interrupt can leave a write running on the server,
# so the log says how the next run deals with it.
:cleanup() {
    local rc=$?
    if [[ -n $LOG ]] && ((rc == 130 || rc == 143)); then
        :note "$(:utc-now) INTERRUPTED at #$STEP: a write may still be running on the server; the next run waits for it"
    fi
    if [[ -n $TMP ]]; then
        rm -rf -- "$TMP"
    fi
}

# Prints the PGOPTIONS of a session: read-only sessions cannot write.
:pgoptions() {
    local options="-c lock_timeout=$BACKFILL_LOCK_TIMEOUT -c statement_timeout=$BACKFILL_STATEMENT_TIMEOUT -c timezone=UTC"
    if [[ $1 == read ]]; then
        options+=' -c default_transaction_read_only=on'
    fi
    printf '%s' "$options"
}

# Runs SQL in its own connection. stdout is psql's output, stderr goes to a
# file, and the status is psql's own: 0 done, 2 connection failed or lost,
# 3 the SQL failed and its transaction rolled back.
:psql() {
    local mode=$1 sql=$2 app=${3:-$APP_NAME} rc=0
    PGAPPNAME=$app PGOPTIONS=$(:pgoptions "$mode") PGPASSFILE="$HOME/.pgpass" PGCONNECT_TIMEOUT=15 \
        psql -X -w -q -v ON_ERROR_STOP=1 -At -F '|' \
        -h "$HOST" -p "$BACKFILL_PORT" -U "$BACKFILL_USER" -d "$BACKFILL_DB" \
        -f - <<<"$sql" 2>"$TMP/stderr" || rc=$?
    return "$rc"
}

# Waits until no earlier session of this script is still running, since a
# write whose connection dropped can still commit. Stops after
# BACKFILL_WAIT_SECONDS.
:guard() {
    local waited=0 pids
    while :; do
        pids=$(:psql read "SELECT string_agg(pid::text, ',') FROM pg_stat_activity WHERE application_name = '$APP_NAME' AND state <> 'idle'" "$APP_NAME-guard") ||
            :stop "could not read pg_stat_activity: $(<"$TMP/stderr"); nothing was written by this step"
        if [[ -z $pids ]]; then
            return 0
        fi
        if ((waited >= BACKFILL_WAIT_SECONDS)); then
            :stop "an earlier session (pid $pids) is still running after ${waited}s; wait for it or cancel it with pg_cancel_backend, then run check"
        fi
        :note "$(:utc-now) waiting 30s: an earlier session (pid $pids) is still running"
        sleep 30
        waited=$((waited + 30))
    done
}

# Runs one numbered statement and logs it. Its output is left in RESULT.
# A read whose connection dropped is run again, up to
# BACKFILL_READ_ATTEMPTS times. A write is never run again: it waits for
# earlier sessions first, and a failure is returned to the caller.
:run() {
    local mode=$1 description=$2 sql=$3 attempt=0 started rc
    STEP=$((STEP + 1))
    if [[ $mode == write ]]; then
        :guard
    fi
    while :; do
        attempt=$((attempt + 1))
        started=$SECONDS
        rc=0
        RESULT=$(:psql "$mode" "$sql") || rc=$?
        {
            printf '%s #%d rc=%d %ds %s\n' "$(:utc-now)" "$STEP" "$rc" "$((SECONDS - started))" "$description"
            printf '%s\n' "$sql" "$RESULT" | sed 's/^/    /'
        } >>"$LOG"
        if ((rc == 0)); then
            return 0
        fi
        if [[ -s $TMP/stderr ]]; then
            :note "$(<"$TMP/stderr")"
        fi
        if [[ $mode != read ]] || ((rc != PSQL_CONNECTION_LOST)) || ((attempt >= BACKFILL_READ_ATTEMPTS)); then
            return "$rc"
        fi
        :note "$(:utc-now) connection lost on a read, attempt $attempt of $BACKFILL_READ_ATTEMPTS, next in ${BACKFILL_READ_RETRY_SECONDS}s"
        sleep "$BACKFILL_READ_RETRY_SECONDS"
    done
}

# Prints what a failed write (status, then its name) means for the database.
:write-outcome() {
    if (($1 == PSQL_CONNECTION_LOST)); then
        printf 'the connection was lost, so the %s may have committed or may still be running' "$2"
    else
        printf 'the %s failed and changed nothing' "$2"
    fi
}

# Prints the later copies, one hour per line: hour|rows.
:sql:count() {
    cat <<EOF
SELECT date_trunc('hour', f.ts), count(*)
  FROM funding_rate AS f
  JOIN funding_rate AS e
    ON e.exchange = f.exchange AND e.symbol = f.symbol AND e.ts = f.ts
   AND e.ingested_at < f.ingested_at
 WHERE f.exchange = 'OKX' AND f.ts >= '$WINDOW_START' AND f.ts < '$WINDOW_END'
 GROUP BY 1
 ORDER BY 1;
EOF
}

# The later copies of one hour; the backup and the delete use this condition.
:sql:later-copies() {
    cat <<EOF
f.exchange = 'OKX' AND f.ts >= '$1' AND f.ts < timestamptz '$1' + interval '1 hour'
   AND f.ts >= '$WINDOW_START' AND f.ts < '$WINDOW_END'
   AND EXISTS (SELECT 1 FROM funding_rate AS e
                WHERE e.exchange = f.exchange AND e.symbol = f.symbol AND e.ts = f.ts
                  AND e.ingested_at < f.ingested_at)
EOF
}

:sql:backup() {
    printf "\\\\copy (SELECT f.* FROM funding_rate AS f WHERE %s) TO '%s' WITH (FORMAT csv, HEADER)\n" \
        "$(:sql:later-copies "$1")" "$2"
}

# Deletes one hour's later copies, raising unless it matches the rows saved.
:sql:delete() {
    cat <<EOF
DO \$\$
DECLARE
    n bigint;
BEGIN
    DELETE FROM funding_rate AS f WHERE $(:sql:later-copies "$1");
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n <> $2 THEN
        RAISE EXCEPTION 'expected % rows, matched %, nothing deleted', $2, n;
    END IF;
END
\$\$;
EOF
}

# Puts one file's rows back, skipping rows already there. One transaction.
:sql:restore() {
    cat <<EOF
BEGIN;
CREATE TEMP TABLE restored (LIKE funding_rate) ON COMMIT DROP;
\\copy restored FROM '$1' WITH (FORMAT csv, HEADER)
INSERT INTO funding_rate
SELECT r.* FROM restored AS r
 WHERE NOT EXISTS (SELECT 1 FROM funding_rate AS f
                    WHERE f.exchange = r.exchange AND f.symbol = r.symbol
                      AND f.ts = r.ts AND f.ingested_at = r.ingested_at);
COMMIT;
EOF
}

# Prints the total of an hour|rows list.
:total() { awk -F'|' '{ n += $2 } END { print n + 0 }' <<<"$1"; }

# Asks before a write unless --yes or --dry-run was given.
:confirm() {
    local answer
    if ((YES || DRY_RUN)); then
        return 0
    fi
    { : </dev/tty; } 2>/dev/null || :die 'confirmation required: no terminal, pass --yes'
    printf 'Run %s on %s/%s? [y/N] ' "$COMMAND" "$HOST" "$BACKFILL_DB" >&2
    IFS= read -r answer </dev/tty || :die 'not confirmed'
    [[ $answer == [yY] || $answer == yes ]] || :die 'not confirmed'
}

:open-log() {
    mkdir -p "$BACKFILL_LOG_DIR"
    LOG=$BACKFILL_LOG_DIR/$HOST-$COMMAND-$(date -u +%Y%m%dT%H%M%SZ).log
    printf '%s START %s\ntarget: %s@%s:%s/%s\noptions: %s\napplication_name: %s\n' \
        "$(:utc-now)" "$COMMAND" "$BACKFILL_USER" "$HOST" "$BACKFILL_PORT" "$BACKFILL_DB" \
        "$(:pgoptions write)" "$APP_NAME" >"$LOG"
    :log "log: $LOG"
}

:command:check() {
    if ((DRY_RUN)); then
        printf -- '-- 1. count the later copies per hour (read-only)\n%s\n' "$(:sql:count)"
        return 0
    fi
    :run read 'count the later copies per hour' "$(:sql:count)" ||
        :stop 'the count failed; nothing was changed'
    printf '%s\nTOTAL %s\n' "$RESULT" "$(:total "$RESULT")"
    :note "$(:utc-now) DONE"
}

:command:delete() {
    local counts total hour rows dir file saved rc deleted=0
    if ((DRY_RUN)); then
        printf -- '-- 1. count the later copies per hour; stop unless the total is %s\n%s\n' "$EXPECT" "$(:sql:count)"
        printf -- '-- 2. per hour: save the rows, then delete them, expecting the rows saved\n%s\n%s\n' \
            "$(:sql:backup '<hour>' '<file>')" "$(:sql:delete '<hour>' '<rows saved>')"
        printf -- '-- 3. count again; expect no rows\n'
        return 0
    fi
    :run read 'count the later copies per hour' "$(:sql:count)" ||
        :stop 'the count failed; nothing was changed'
    counts=$RESULT
    total=$(:total "$counts")
    ((total == EXPECT)) ||
        :stop "found $total later copies, expected $EXPECT; nothing was changed. Run check and pass --expect if the difference is understood"
    dir=$BACKFILL_BACKUP_DIR/$HOST-$(date -u +%Y%m%dT%H%M%SZ)
    mkdir -p "$dir"
    :note "backups: $dir"
    while IFS='|' read -r hour rows; do
        file=$dir/${hour:0:10}T${hour:11:2}.csv
        :run read "save the later copies of $hour" "$(:sql:backup "$hour" "$file")" ||
            :stop "saving $hour failed; $deleted rows of the hours before it are deleted and saved under $dir. Run check, then delete again with --expect set to its TOTAL"
        # One header line, then one line per row: funding rows hold no newlines.
        saved=$(($(wc -l <"$file") - 1))
        ((saved == rows)) ||
            :stop "$file holds $saved rows, the count said $rows; $hour was not deleted. Run check, then delete again"
        rc=0
        :run write "delete the later copies of $hour" "$(:sql:delete "$hour" "$saved")" || rc=$?
        ((rc == 0)) ||
            :stop "$(:write-outcome "$rc" "delete of $hour"). $deleted rows of the hours before it are deleted. Run check before anything else, then delete again with --expect set to its TOTAL; to undo, restore --dir $dir"
        deleted=$((deleted + saved))
    done <<<"$counts"
    :run read 'count again' "$(:sql:count)" ||
        :stop "the rows are deleted and saved under $dir; the count after failed. Run check"
    [[ -z $RESULT ]] ||
        :stop "later copies are still there after the delete: $RESULT. Run check"
    :note "$(:utc-now) DONE deleted $total rows; to undo: fix.sh restore --host $HOST --dir $dir"
}

:command:restore() {
    local file rc
    [[ -d $DIR ]] || :die "no backup directory $DIR"
    if ((DRY_RUN)); then
        for file in "$DIR"/*.csv; do
            printf -- '-- restore %s\n%s\n' "$file" "$(:sql:restore "$file")"
        done
        return 0
    fi
    for file in "$DIR"/*.csv; do
        rc=0
        :run write "restore $file" "$(:sql:restore "$file")" || rc=$?
        ((rc == 0)) ||
            :stop "$(:write-outcome "$rc" "restore of $file"). The files before it are restored; restore can be run again"
    done
    :note "$(:utc-now) DONE restored $DIR"
}

:parse() {
    COMMAND=${1:-}
    [[ -n $COMMAND ]] || {
        :usage >&2
        exit 2
    }
    shift
    HOST='' EXPECT=$EXPECTED_ROWS DIR='' YES=0 DRY_RUN=0
    while (($#)); do
        case "$1" in
            --host | --expect | --dir)
                [[ $# -ge 2 && -n $2 ]] || :die "$1 needs a value"
                case "$1" in
                    --host) HOST=$2 ;;
                    --expect) EXPECT=$2 ;;
                    --dir) DIR=$2 ;;
                esac
                shift 2
                ;;
            --yes)
                YES=1
                shift
                ;;
            --dry-run)
                DRY_RUN=1
                shift
                ;;
            *) :die "unknown argument '$1' (see --help)" ;;
        esac
    done
    case "$COMMAND" in
        check | delete | restore) ;;
        *) :die "unknown command '$COMMAND' (see --help)" ;;
    esac
    [[ -n $HOST ]] || :die '--host is required'
    [[ $HOST =~ ^[A-Za-z0-9._-]+$ ]] || :die "invalid host '$HOST'"
    [[ $EXPECT =~ ^[1-9][0-9]*$ ]] || :die "--expect must be a positive number, got '$EXPECT'"
    EXPECT=$((10#$EXPECT))
    if [[ $COMMAND == restore ]]; then
        [[ -n $DIR ]] || :die 'restore needs --dir'
        [[ $DIR != *"'"* && $DIR != *$'\n'* ]] || :die "--dir must not hold a quote or a newline"
    else
        [[ -z $DIR ]] || :die '--dir is only for restore'
    fi
    [[ $BACKFILL_BACKUP_DIR != *"'"* && $BACKFILL_BACKUP_DIR != *$'\n'* ]] ||
        :die 'BACKFILL_BACKUP_DIR must not hold a quote or a newline'
}

:main() {
    case " $* " in
        *' -h '* | *' --help '*)
            :usage
            return 0
            ;;
    esac
    :parse "$@"
    unset PGPASSWORD PGSERVICE PGSERVICEFILE
    umask 077
    TMP=$(mktemp -d)
    trap :cleanup EXIT
    trap 'exit 130' INT
    trap 'exit 143' TERM HUP
    if ((DRY_RUN)); then
        printf 'target: %s@%s:%s/%s\napplication_name: %s\n' "$BACKFILL_USER" "$HOST" "$BACKFILL_PORT" "$BACKFILL_DB" "$APP_NAME"
    else
        command -v psql >/dev/null || :die 'psql not found in PATH'
        if [[ $COMMAND != check ]]; then
            :confirm
        fi
        :open-log
    fi
    ":command:$COMMAND"
}

:main "$@"
