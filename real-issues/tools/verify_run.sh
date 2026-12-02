#!/bin/sh
# Usage: verify_run.sh TREE DEPS PYTHONPATH_REL -- PYTEST_ARGS...
# Runs pytest on TREE inside a container with no network. TREE and DEPS are mounted read-only.
set -u
tree=$1; deps=$2; pp=$3; shift 4
path=/deps
for p in $(echo "$pp" | tr ':' ' '); do path="$path:/src/$p"; done
exec docker run --rm --network none -v "$tree":/src:ro -v "$deps":/deps:ro -w /src \
  -e PYTHONPATH="$path" -e PYTHONDONTWRITEBYTECODE=1 -e HOME=/tmp \
  --tmpfs /tmp:exec python:3.14-slim-trixie python3 -m pytest -p no:cacheprovider "$@"
