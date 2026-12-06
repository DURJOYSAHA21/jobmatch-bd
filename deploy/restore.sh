#!/usr/bin/env bash
# Restore a backup made by backup.sh (or a gzipped pg_dump -Fc of the old
# Neon database) into the running stack's Postgres.
#
#   ./deploy/restore.sh jobmatch-2026-12-06.dump.gz
#
# This REPLACES the current database contents. Run from the repo directory.
set -euo pipefail
cd "$(dirname "$0")/.."
file="${1:?usage: deploy/restore.sh <backup.dump.gz>}"

docker compose up -d postgres
docker compose stop api worker
# Start from an empty schema: pg_restore --clean only drops what is in the
# dump, so tables the running app created (alembic_version, newer tables)
# would survive and make Alembic believe the old data is up to date.
docker compose exec -T postgres psql -U jobmatch -d jobmatch -v ON_ERROR_STOP=1 -q \
    -c "DROP SCHEMA public CASCADE; CREATE SCHEMA public;"
gunzip -c "$file" | docker compose exec -T postgres \
    pg_restore -U jobmatch -d jobmatch --no-owner --no-acl

# A dump from before Alembic (the Neon database) has no alembic_version
# table: mark it as the baseline so the upgrade adds only what's new.
has_version=$(docker compose exec -T postgres psql -U jobmatch -d jobmatch -tAc \
    "select count(*) from information_schema.tables where table_name = 'alembic_version'")
if [ "$has_version" = "0" ]; then
    docker compose run --rm -e RUN_MIGRATIONS=0 api alembic stamp 0001
fi
docker compose up -d api worker   # the api runs `alembic upgrade head` as it starts
echo "restore: done"
