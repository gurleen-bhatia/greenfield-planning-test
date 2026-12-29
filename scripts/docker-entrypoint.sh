#!/bin/sh
# Migrate and seed the database, then serve. Any failure stops the start.
set -eu

python -m app check-config
alembic upgrade head
python -m app seed
exec python -m app serve
