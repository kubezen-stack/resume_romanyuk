#!/bin/sh
set -eu

flask --app 'app:create_app("production")' db upgrade

exec gunicorn \
    --bind 0.0.0.0:8000 \
    --workers "${GUNICORN_WORKERS:-2}" \
    --access-logfile - \
    --error-logfile - \
    'app:create_app("production")'
