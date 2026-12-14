#!/usr/bin/env bash
# One command: ./run.sh            -> starts all three services (Knowledge Brain :8000, Inbox Agent :3000, Meeting-to-Scope :8100)
#              ./run.sh --demo     -> Knowledge Brain seeded from the bundled demo corpus (no internet needed)
#              ./run.sh --test     -> run all three test suites
set -euo pipefail
cd "$(dirname "$0")"
[ -f .env ] && set -a && . ./.env && set +a
if [ "${1:-}" = "--test" ]; then
  (cd task1-knowledge-brain && python -m pytest -q)
  (cd task2-inbox-agent && npm install --silent && npx tsc --noEmit && npx vitest run)
  (cd task3-meeting-to-scope && python -m pytest -q)
  exit 0
fi
pip install -q -r task1-knowledge-brain/requirements.txt -r task3-meeting-to-scope/requirements.txt
(cd task2-inbox-agent && npm install --silent)
export KB_URL="http://localhost:8000"
pids=()
trap 'kill ${pids[@]} 2>/dev/null || true' EXIT INT TERM
if [ "${1:-}" = "--demo" ]; then
  (cd task1-knowledge-brain && python seed_demo.py) & pids+=($!)
else
  (cd task1-knowledge-brain && python main.py) & pids+=($!)
fi
sleep 3
(cd task2-inbox-agent && npx tsx src/server.ts) & pids+=($!)
(cd task3-meeting-to-scope && python main.py) & pids+=($!)
echo "Knowledge Brain: http://localhost:8000   Inbox Agent: http://localhost:3000   Meeting-to-Scope: http://localhost:8100"
wait
