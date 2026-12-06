#!/usr/bin/env bash
# Nightly database backup to Oracle Object Storage (see DEPLOY.md).
#
#   ./deploy/backup.sh                       dump + upload
#   BACKUP_SKIP_UPLOAD=1 ./deploy/backup.sh  dump only (for testing)
#
# Run from the repo directory on the server, by cron. Uploads with a
# write-only pre-authenticated request (OCI_BACKUP_PAR_URL in .env), so the
# VM holds no Oracle credentials. The bucket's lifecycle rule deletes
# backups after 14 days.
set -euo pipefail
cd "$(dirname "$0")/.."

OCI_BACKUP_PAR_URL="${OCI_BACKUP_PAR_URL:-$(grep -E '^OCI_BACKUP_PAR_URL=' .env | cut -d= -f2- || true)}"
file="jobmatch-$(date -u +%F).dump.gz"

docker compose exec -T postgres pg_dump -U jobmatch -d jobmatch -Fc | gzip > "$file"
# A dump of a working database is never tiny; an empty file means pg_dump failed.
[ "$(wc -c < "$file")" -gt 1000 ] || { echo "backup: dump looks empty" >&2; exit 1; }

if [ "${BACKUP_SKIP_UPLOAD:-0}" = "1" ]; then
    echo "backup: wrote $file (upload skipped)"
    exit 0
fi
[ -n "$OCI_BACKUP_PAR_URL" ] || { echo "backup: OCI_BACKUP_PAR_URL is not set" >&2; exit 1; }
curl -fsS --retry 3 -T "$file" "${OCI_BACKUP_PAR_URL}${file}"
rm -f "$file"
echo "backup: uploaded $file"
