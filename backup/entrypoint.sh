#!/bin/sh
set -eu
set -o pipefail

: "${RESTIC_REPOSITORY:=/repository}"
: "${RESTIC_PASSWORD_FILE:=/run/secrets/restic-password}"
: "${BACKUP_HOSTNAME:=pfm-local}"
: "${PGHOST:=db}"
: "${PGPORT:=5432}"
: "${PGDATABASE:?PGDATABASE is required}"
: "${PGUSER:?PGUSER is required}"
: "${PGPASSWORD:?PGPASSWORD is required}"
: "${RESTIC_CHECK_SUBSET:=10%}"

export RESTIC_REPOSITORY RESTIC_PASSWORD_FILE

fail() {
  printf 'P01 backup: ERROR: %s\n' "$*" >&2
  exit 2
}

# True when revision $1 is at least numeric prefix $2 (e.g. 0004).
# Revisions are zero-padded (0001_initial .. 0004_quant), so a lexical
# comparison of the 4-digit prefix is a version comparison.
schema_at_least() {
  prefix="$(printf '%s' "$1" | cut -c1-4)"
  case "$prefix" in ''|*[!0-9]*) return 1 ;; esac
  [ "$prefix" \> "$2" ] || [ "$prefix" = "$2" ]
}

[ -s "$RESTIC_PASSWORD_FILE" ] || fail "Backup password file is missing or empty. Run scripts/p01-backup-init.ps1."
[ -r "$RESTIC_PASSWORD_FILE" ] || fail "Backup password file is not readable."
mkdir -p "$RESTIC_REPOSITORY"

require_repository() {
  [ -f "$RESTIC_REPOSITORY/config" ] || fail "Encrypted repository is not initialized. Run scripts/p01-backup-init.ps1."
  restic cat config >/dev/null
}

restore_verify() {
  snapshot_id="${1:-latest}"
  keep_database="${2:-false}"

  case "$snapshot_id" in
    latest) ;;
    *[!0123456789abcdef]*|'') fail "Snapshot must be 'latest' or a hexadecimal snapshot ID." ;;
    *)
      [ "${#snapshot_id}" -ge 8 ] && [ "${#snapshot_id}" -le 64 ] ||
        fail "Snapshot ID must contain 8 to 64 hexadecimal characters."
      ;;
  esac
  case "$keep_database" in
    true|false) ;;
    *) fail "The keep-database option must be true or false." ;;
  esac

  require_repository
  printf 'Checking encrypted repository integrity (data subset %s)...\n' "$RESTIC_CHECK_SUBSET"
  restic check --read-data-subset="$RESTIC_CHECK_SUBSET"

  snapshot_json="$(restic snapshots --json --host "$BACKUP_HOSTNAME" --tag pfm)"
  if [ "$snapshot_id" = "latest" ]; then
    snapshot_record="$(printf '%s' "$snapshot_json" | jq -ce 'sort_by(.time) | last')"
  else
    snapshot_record="$(printf '%s' "$snapshot_json" | jq -ce --arg requested "$snapshot_id" '[.[] | select(.id | startswith($requested))] | if length == 1 then .[0] else error("snapshot ID is missing or ambiguous") end')"
  fi
  snapshot_tags="$(printf '%s' "$snapshot_record" | jq -er '.tags // [] | .[]')"
  tag_value() {
    key="$1"
    printf '%s\n' "$snapshot_tags" | sed -n "s/^$key=//p" | head -n 1
  }
  expected_schema="$(tag_value schema)"
  expected_users="$(tag_value users)"
  expected_accounts="$(tag_value accounts)"
  expected_funds="$(tag_value funds)"
  [ -n "$expected_schema" ] || fail "Snapshot has no schema manifest tag; create a new backup with the current utility."
  for expected_count in "$expected_users" "$expected_accounts" "$expected_funds"; do
    case "$expected_count" in ''|*[!0-9]*) fail "Snapshot has a missing or invalid row-count manifest." ;; esac
  done

  restore_db="pfm_restore_verify_$(date -u +%Y%m%d%H%M%S)_$$"
  start_time="$(date +%s)"
  createdb --template=template0 --encoding=UTF8 "$restore_db"

  cleanup_restore_db() {
    status=$?
    trap - EXIT INT TERM
    if [ "$keep_database" = "false" ]; then
      if ! dropdb --if-exists "$restore_db" >/dev/null 2>&1; then
        printf 'P01 backup: WARNING: could not remove isolated verification database %s\n' "$restore_db" >&2
        [ "$status" -ne 0 ] || status=1
      fi
    else
      printf 'Isolated verification database retained: %s\n' "$restore_db"
    fi
    exit "$status"
  }
  trap cleanup_restore_db EXIT INT TERM

  printf 'Restoring snapshot %s into isolated database %s...\n' "$snapshot_id" "$restore_db"
  restic dump --host "$BACKUP_HOSTNAME" --tag pfm "$snapshot_id" private-fund-manager.dump |
    pg_restore --exit-on-error --no-owner --no-acl --host "$PGHOST" --port "$PGPORT" \
      --username "$PGUSER" --dbname "$restore_db"

  schema_revision="$(psql -X -qAt -v ON_ERROR_STOP=1 --dbname "$restore_db" \
    --command 'SELECT version_num FROM alembic_version ORDER BY version_num LIMIT 1;')"
  [ -n "$schema_revision" ] || fail "Restored database has no Alembic revision."
  [ "$schema_revision" = "$expected_schema" ] || fail "Restored Alembic revision does not match the backup manifest."

  required_tables="$(psql -X -qAt -v ON_ERROR_STOP=1 --dbname "$restore_db" --command \
    "SELECT count(*) FROM information_schema.tables WHERE table_schema='public' AND table_name IN ('users','user_sessions','accounts','funds','alembic_version');")"
  [ "$required_tables" = "5" ] || fail "Restored database is missing one or more required P01 tables."

  users_count="$(psql -X -qAt -v ON_ERROR_STOP=1 --dbname "$restore_db" --command 'SELECT count(*) FROM users;')"
  accounts_count="$(psql -X -qAt -v ON_ERROR_STOP=1 --dbname "$restore_db" --command 'SELECT count(*) FROM accounts;')"
  funds_count="$(psql -X -qAt -v ON_ERROR_STOP=1 --dbname "$restore_db" --command 'SELECT count(*) FROM funds;')"
  [ "$users_count" = "$expected_users" ] || fail "Restored users count does not match the backup manifest."
  [ "$accounts_count" = "$expected_accounts" ] || fail "Restored accounts count does not match the backup manifest."
  if schema_at_least "$schema_revision" 0003; then
    for table in daily_quotes holding_entries; do
      case "$table" in daily_quotes) key=quotes ;; holding_entries) key=holdings ;; esac
      expected="$(tag_value "$key")"
      # Older manifests may lack these counts; only verify when present.
      [ -n "$expected" ] || continue
      actual="$(psql -X -qAt -v ON_ERROR_STOP=1 --dbname "$restore_db" --command "SELECT count(*) FROM $table;")"
      [ "$actual" = "$expected" ] || fail "Restored $table count does not match manifest."
    done
  fi
  if schema_at_least "$schema_revision" 0004; then
    quant_tables="$(psql -X -qAt -v ON_ERROR_STOP=1 --dbname "$restore_db" --command \
      "SELECT count(*) FROM information_schema.tables WHERE table_schema='public' AND table_name IN ('quant_model_versions','quant_jobs','quant_forecasts','benchmark_observations');")"
    [ "$quant_tables" = "4" ] || fail "Restored database is missing one or more 0004_quant tables."
    for table in quant_model_versions quant_jobs quant_forecasts benchmark_observations; do
      expected="$(tag_value "$table")"
      [ -n "$expected" ] || continue
      actual="$(psql -X -qAt -v ON_ERROR_STOP=1 --dbname "$restore_db" --command "SELECT count(*) FROM $table;")"
      [ "$actual" = "$expected" ] || fail "Restored $table count does not match manifest."
    done
  fi
  [ "$funds_count" = "$expected_funds" ] || fail "Restored funds count does not match the backup manifest."
  elapsed_seconds="$(( $(date +%s) - start_time ))"

  printf 'RESTORE_VERIFY_PASS manifest=verified snapshot=%s schema=%s users=%s accounts=%s funds=%s elapsed_seconds=%s\n' \
    "$snapshot_id" "$schema_revision" "$users_count" "$accounts_count" "$funds_count" "$elapsed_seconds"
  if [ "$keep_database" = "false" ]; then
    printf 'The isolated verification database will be removed; the active database was not modified.\n'
  fi
}

command="${1:-help}"
case "$command" in
  init)
    if [ -f "$RESTIC_REPOSITORY/config" ]; then
      restic cat config >/dev/null
      printf 'Encrypted restic repository is already initialized. Existing snapshots were not changed.\n'
    else
      restic init
    fi
    ;;
  backup)
    require_repository
    printf 'Creating encrypted PostgreSQL custom-format backup...\n'
    schema_revision="$(psql -X -qAt -v ON_ERROR_STOP=1 --command 'SELECT version_num FROM alembic_version ORDER BY version_num LIMIT 1;')"
    [ -n "$schema_revision" ] || fail "Active database has no Alembic revision."
    users_count="$(psql -X -qAt -v ON_ERROR_STOP=1 --command 'SELECT count(*) FROM users;')"
    accounts_count="$(psql -X -qAt -v ON_ERROR_STOP=1 --command 'SELECT count(*) FROM accounts;')"
    funds_count="$(psql -X -qAt -v ON_ERROR_STOP=1 --command 'SELECT count(*) FROM funds;')"
    for count in "$users_count" "$accounts_count" "$funds_count"; do
      case "$count" in ''|*[!0-9]*) fail "Could not produce a valid database row-count manifest." ;; esac
    done
    # One --tag per manifest entry: restore-verify reads key=value lines,
    # so counts must not be comma-joined into another tag's value.
    set -- --tag pfm --tag "schema=$schema_revision" --tag "users=$users_count" \
      --tag "accounts=$accounts_count" --tag "funds=$funds_count"
    if schema_at_least "$schema_revision" 0003; then
      quotes="$(psql -X -qAt -v ON_ERROR_STOP=1 --command 'SELECT count(*) FROM daily_quotes;')"
      holdings="$(psql -X -qAt -v ON_ERROR_STOP=1 --command 'SELECT count(*) FROM holding_entries;')"
      set -- "$@" --tag "quotes=$quotes" --tag "holdings=$holdings"
    fi
    if schema_at_least "$schema_revision" 0004; then
      for table in quant_model_versions quant_jobs quant_forecasts benchmark_observations; do
        count="$(psql -X -qAt -v ON_ERROR_STOP=1 --command "SELECT count(*) FROM $table;")"
        case "$count" in ''|*[!0-9]*) fail "Could not count $table for the backup manifest." ;; esac
        set -- "$@" --tag "$table=$count"
      done
    fi
    restic backup --stdin-from-command --stdin-filename private-fund-manager.dump \
      "$@" \
      --host "$BACKUP_HOSTNAME" -- \
      pg_dump --format=custom --no-owner --no-acl --host "$PGHOST" --port "$PGPORT" \
        --username "$PGUSER" --dbname "$PGDATABASE"
    restic check
    restic snapshots --latest 1 --host "$BACKUP_HOSTNAME" --tag pfm
    ;;
  snapshots)
    require_repository
    shift
    exec restic snapshots --host "$BACKUP_HOSTNAME" --tag pfm "$@"
    ;;
  check)
    require_repository
    shift
    exec restic check --read-data-subset="$RESTIC_CHECK_SUBSET" "$@"
    ;;
  restore-verify)
    shift
    restore_verify "${1:-latest}" "${2:-false}"
    ;;
  help|-h|--help)
    cat <<'HELP'
P01 encrypted backup commands:
  init                         Initialize the encrypted local restic repository.
  backup                       Stream a PostgreSQL custom dump into encrypted storage.
  snapshots                    List PFM backup snapshots.
  check                        Check repository integrity (default data sample: 10%).
  restore-verify [snapshot] [true|false]
                               Restore into a new isolated database, validate schema
                               and core tables, then drop it unless keep=true.
HELP
    ;;
  *)
    fail "Unknown command '$command'. Run the container with 'help'."
    ;;
esac
