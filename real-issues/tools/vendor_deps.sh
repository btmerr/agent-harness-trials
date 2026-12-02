#!/bin/sh
# Usage: vendor_deps.sh OUTDIR PACKAGE...
# Downloads pure-Python wheels only (py3-none-any) and unpacks them into OUTDIR.
# Runs pip inside a container. Network is on for this step. No project code runs.
set -eu
out=$1; shift
mkdir -p "$out"
docker run --rm -v "$out":/deps python:3.14-slim-trixie \
  pip install --disable-pip-version-check --root-user-action=ignore --no-compile -q \
  --target /deps --only-binary=:all: --platform any --implementation py --abi none \
  --python-version 3.14 "$@"
# Drop console scripts; nothing here needs them.
rm -rf "$out/bin"
