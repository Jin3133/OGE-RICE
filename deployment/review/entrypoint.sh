#!/bin/sh
set -eu
# Intended only for a single instance and with a database role permitted to migrate.
# Compose uses a separate one-shot migration container instead.
if [ "${OGE_REVIEW_INIT_DB:-0}" = "1" ] && [ "${1:-}" = "uvicorn" ]; then
    python -m deployment.review.bootstrap
fi
exec "$@"
