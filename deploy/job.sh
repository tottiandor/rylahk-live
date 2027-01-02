#!/bin/bash
# Runs one job (live, injuries or bot) in its own copy of the repo, like a GitHub Actions run:
# start from the repo as it is on GitHub, run, and let commit_state() push state/ and ledger/.
# Usage: job.sh <name> <command...>
set -u
name=$1; shift
dir=$HOME/$name
cd "$dir" || exit 1
git fetch -q origin main && git reset -q --hard origin/main   # this copy only; nothing is pushed here
exec "$@"
