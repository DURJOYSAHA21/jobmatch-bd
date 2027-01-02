# Backups

The database holds every profile, saved CV and tracker entry. Losing it
loses the product, so backups are manual-checked, not assumed.

## Today: Render API + Neon database

Neon's free plan keeps only a short restore history. That covers an
accidental delete noticed quickly; it is not a backup.

Manual backup workflow (recommended next step):

1. In GitHub: **Settings -> Secrets and variables -> Actions -> Secrets**,
   add:
   - `DATABASE_URL` — the Neon connection string (same value as Render's).
     Prefer a separate Neon role that can only read, if your plan allows
     creating one; pg_dump needs SELECT on every table plus sequence use.
   - `BACKUP_PASSPHRASE` — a long random passphrase. Store a copy in your
     password manager: without it the encrypted dump is useless.
   - Optional, for object storage instead of a workflow artifact:
     `BACKUP_S3_BUCKET`, `BACKUP_S3_ENDPOINT`, `AWS_ACCESS_KEY_ID`,
     `AWS_SECRET_ACCESS_KEY` (Cloudflare R2 or any S3-compatible store).
2. Copy `docs/operations/backup-workflow.yml.txt` to
   `.github/workflows/backup.yml` in a normal commit. It is kept as a
   `.txt` template on purpose: nothing runs, and no secret is needed,
   until a human does this step.
3. **Actions -> Backup (manual) -> Run workflow.** Check the run is green
   and the artifact (or bucket object) exists and is not tiny.
4. Download one backup and do a restore drill into a throwaway database
   (below). A backup that has never been restored is a hope, not a backup.
5. Re-run it by hand before risky changes (migrations, bulk deletes).
   Only add a schedule after the manual run + restore drill pass, and
   keep retention short: every copy is a copy of users' CVs.

Why encrypted: a dump contains personal data. The template encrypts with
the passphrase (gpg symmetric, AES256) before upload, and the artifact
retention is 7 days. Never commit a dump, encrypted or not, to the repo.

## Later: Oracle VM

`deploy/backup.sh` + `deploy/restore.sh` already exist (DEPLOY.md
section 9): nightly dump to Oracle Object Storage with a write-only
pre-authenticated request URL (`OCI_BACKUP_PAR_URL` in `.env`), 14-day
lifecycle rule, restore drill before launch. Keep the GitHub workflow
off in that setup, or keep it as a second, independent copy.

## Restore drill (throwaway database)

```bash
# Decrypt (asks for BACKUP_PASSPHRASE), then restore into a NEW database.
gpg --decrypt jobmatch-YYYY-MM-DD.dump.gz.gpg > jobmatch.dump.gz
gunzip jobmatch.dump.gz
createdb jobmatch_restore_test
pg_restore --dbname=jobmatch_restore_test --no-owner jobmatch.dump
psql jobmatch_restore_test -c "select count(*) from profiles;"
psql jobmatch_restore_test -c "select count(*) from jobs;"
```

Check the counts look like production, then drop the test database and
delete the local dump files. For the real restore into production, stop
the API first, restore, run `alembic upgrade head`, start the API, and
check `/readyz` plus one real sign-in.
