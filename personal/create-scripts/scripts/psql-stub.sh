#!/usr/bin/env bash
# @file psql-stub.sh
# @brief Stand in for psql so a script's failure paths can be run without a database.
# @description
#   Link it as `psql` in a directory put first on PATH. Each call takes the
#   next line of the plan file named by PSQL_STUB_PLAN, tab separated:
#
#     <exit status> <TAB> <stdout, \n for a newline> <TAB> <rows for \copy TO>
#
#   A nonzero status also prints "stub: failed with <status>" to stderr. When
#   the SQL holds `\copy (...) TO '<file>'`, the stub writes a header line and
#   that many rows to the file. Every call is appended to
#   "$PSQL_STUB_PLAN.calls" (number, PGAPPNAME, PGOPTIONS, SQL), so a test can
#   check which statements ran and how often. A call past the end of the plan
#   exits 99.
set -euo pipefail

plan=${PSQL_STUB_PLAN:?PSQL_STUB_PLAN must name a plan file}
counter=$plan.n
calls=$plan.calls
n=$(($(cat "$counter" 2>/dev/null || printf 0) + 1))
printf '%s' "$n" >"$counter"

sql=''
while (($#)); do
    case "$1" in
        -c)
            sql=$2
            shift 2
            ;;
        -f)
            if [[ $2 == - ]]; then
                sql=$(cat)
            else
                sql=$(cat -- "$2")
            fi
            shift 2
            ;;
        *) shift ;;
    esac
done

printf '=== call %s app=%s options=%s\n%s\n' "$n" "${PGAPPNAME:-}" "${PGOPTIONS:-}" "$sql" >>"$calls"

line=$(sed -n "${n}p" "$plan")
if [[ -z $line ]]; then
    printf 'stub: no plan line for call %s\n' "$n" >&2
    exit 99
fi
# cut keeps empty fields, where read with a tab IFS would merge them.
rc=$(cut -f1 <<<"$line")
out=$(cut -f2 <<<"$line")
rows=$(cut -f3 <<<"$line")

copy_to="\\) TO '([^']+)'"
if [[ $sql == *'\copy ('* && $sql =~ $copy_to ]]; then
    file=${BASH_REMATCH[1]}
    printf 'header\n' >"$file"
    for ((i = 0; i < ${rows:-0}; i++)); do
        printf 'row %s\n' "$i" >>"$file"
    done
fi

if [[ -n ${out:-} ]]; then
    printf '%b\n' "$out"
fi
if ((rc != 0)); then
    printf 'stub: failed with %s\n' "$rc" >&2
fi
exit "$rc"
