#!/bin/sh
# Bring the schema up to date, then start the given command (the API by
# default). Only the api service migrates; the worker sets RUN_MIGRATIONS=0
# and waits for the api to be healthy, so two migrations never race.
set -e
if [ "${RUN_MIGRATIONS:-1}" = "1" ]; then
    alembic upgrade head
fi
exec "$@"
