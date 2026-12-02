#!/bin/sh
# Make a fresh start repository for one arm: copy start-repo/ and commit it once.
# The commit has a fixed author, date and message, so its id is the same on every machine.
# Usage: make_start_repo.sh DEST
# Paths: KIT is this kit's folder (default: the parent of this script's folder).
set -eu
dest=${1:?usage: make_start_repo.sh DEST}
kit=${KIT:-$(cd "$(dirname "$0")/.." && pwd)}
if [ -e "$dest" ]; then echo "$dest exists" >&2; exit 1; fi
mkdir -p "$dest"
cp -R "$kit/start-repo/." "$dest/"
find "$dest" -name __pycache__ -prune -exec rm -rf {} +
cd "$dest"
export GIT_AUTHOR_NAME="Trial Setup" GIT_AUTHOR_EMAIL="setup@trial.invalid"
export GIT_COMMITTER_NAME="Trial Setup" GIT_COMMITTER_EMAIL="setup@trial.invalid"
export GIT_AUTHOR_DATE="2026-11-28T00:00:00+0000" GIT_COMMITTER_DATE="2026-11-28T00:00:00+0000"
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_SYSTEM=/dev/null GIT_CONFIG_NOSYSTEM=1
git init -q -b main .
git add -A -f .
git commit -q -m "jqclone start"
git rev-parse HEAD
