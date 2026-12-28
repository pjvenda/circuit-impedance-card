#!/bin/sh
# Gets the test Home Assistant and the card ready to use. Safe to run again.
set -e
cd "$(dirname "$0")/.."
PORT=8123

[ -d node_modules ] || npm ci

# Docker can take a moment after a codespace starts
i=0
until docker info >/dev/null 2>&1; do
  i=$((i + 1))
  [ "$i" -le 30 ] || { echo "Docker is not running."; exit 1; }
  sleep 1
done
docker compose up -d

echo "Waiting for Home Assistant..."
i=0
until curl -sf -m 2 "http://localhost:$PORT/manifest.json" >/dev/null; do
  i=$((i + 1))
  [ "$i" -le 150 ] || { echo "No answer yet. See: docker compose logs"; exit 1; }
  sleep 1
done

if [ -n "$CODESPACE_NAME" ]; then
  # VS Code forwards a port when it sees its address in the terminal
  echo "Ready: http://localhost:$PORT, then Impedance dev in the sidebar."
  echo "If the link does not open, add port $PORT in the Ports tab."
else
  echo "Ready: http://localhost:$PORT, then Impedance dev in the sidebar."
fi
if curl -s "http://localhost:$PORT/api/onboarding" | grep -q '"step": *"user", *"done": *false'; then
  echo "First run: create a throwaway user when asked."
fi

if pgrep -f "$PWD/node_modules/.bin/vite build --watch" >/dev/null; then
  echo "The card is already being rebuilt on change in another terminal."
else
  echo "Rebuilding the card on change. Leave this running; Ctrl+C stops it."
  exec npm run dev
fi
