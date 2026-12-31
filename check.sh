#!/usr/bin/env bash
# Runs the checks of every part and shows the output of those that fail:
#   ./check.sh          everything but the browser tests and those of the sandbox image
#   ./check.sh quick    the same without the backend's tests, which take most of the time
set -um # -m gives every part a process group, so that Ctrl+C ends all of it and tests tidy up
cd "$(dirname "$0")"
logs=$(mktemp -d)
trap 'for each in $(jobs -p); do kill -INT -- "-$each" 2>/dev/null; done; rm -rf "$logs"' EXIT
trap 'exit 130' INT TERM
names=() pids=() failed=0

start() { # name, folder, command
  (cd "$2" && eval "$3") >"$logs/$1" 2>&1 &
  names+=("$1") pids+=("$!")
}

finish() {
  for i in "${!pids[@]}"; do
    if wait "${pids[$i]}"; then
      echo "passed  ${names[$i]}"
    else
      failed=1
      echo "FAILED  ${names[$i]}"
      tail -n 40 "$logs/${names[$i]}" | sed 's/^/    /'
    fi
  done
  names=() pids=()
}

python="uv run ruff check . && uv run ruff format --check . && uv run ty check"
start backend backend "$python"
start mock_gateway mock_gateway "$python && uv run pytest -q"
start sandbox sandbox "$python && uv run pytest -q"
start shelf sandbox/shelf "npm run -s check"
start frontend frontend "npm run -s check && npm run -s check:api"
finish

if [ "${1:-}" != quick ]; then
  start backend-tests backend "uv run pytest -q -n auto --dist loadfile"
  finish
fi
exit "$failed"
