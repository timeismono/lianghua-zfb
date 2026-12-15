# P01 encrypted PostgreSQL backup profile

The backup profile is an isolated, local-only maintenance utility. It is not started by the default application stack and exposes no network ports.

## Data path

1. The helper container is based on PostgreSQL 16 Alpine and installs Restic.
2. Restic invokes `pg_dump --format=custom --no-owner --no-acl` through `--stdin-from-command`.
3. The dump stream is encrypted into the local Restic repository mounted at `backups/restic/`; no plaintext dump file is written to the host.
4. Restore verification streams the selected snapshot to `pg_restore` in a newly created isolated database.
5. Each snapshot carries a small encrypted Restic metadata manifest: Alembic revision and users/accounts/funds row counts captured immediately before `pg_dump`. The verifier checks Restic pack integrity, restores to an isolated database, and compares the restored schema revision and core row counts with that snapshot manifest. It drops the isolated database by default and never targets the active application database. Run backups while the app is idle; writes concurrent with the pre-dump manifest capture may cause a safe verification failure rather than a false PASS.

## Windows operator commands

Initialize the repository once:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\p01-backup-init.ps1
```

Use a passphrase of at least 32 characters. The key is stored in `.secrets/restic-password` as a local plaintext key file protected by NTFS ACL for the current user and SYSTEM. Enable BitLocker and keep a separate offline recovery copy. Never commit or upload the key.

Create a backup and verify a snapshot:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\p01-backup.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\p01-restore-verify.ps1
```

To retain the isolated verification database for inspection, pass `-KeepDatabase` to the restore script. The script reports its generated database name.

After the first backup succeeds, install the daily/weekly local schedule:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\p01-install-backup-schedule.ps1
```

The default schedule is daily at 02:00 and Sunday at 03:00. Tasks run under the current interactive user; Docker Desktop must be available. Logs are written to `logs/backup/`.

## Repository safety and open operations

- `.secrets/`, `backups/`, and `logs/` are excluded from Git.
- Never run `docker compose down -v` to test persistence.
- The local encrypted repository is not an offsite copy.
- No automatic retention/pruning policy is enabled; no snapshot is deleted automatically. Retention and offsite destination must be selected before enabling automated pruning or remote sync.
- RPO <= 24 hours and RTO <= 4 hours are targets only until timed backup/restore drills prove them.
- The passphrase file is plaintext on the local disk; NTFS ACL and BitLocker reduce exposure but do not replace offline key escrow.
- Backup profile CI uses synthetic data only. It asserts a non-empty synthetic user, account and fund survive a full isolated restore, checks repository integrity, verifies that a deliberately failed pg_dump does not create an incomplete snapshot, and confirms the active database remains unchanged. The same CI job restarts the PostgreSQL and API containers and asserts the synthetic records persist in the named database volume. It does not certify the user's Windows backup repository or actual restore time. CI removes its root-owned temporary repository with elevated cleanup after the test.
