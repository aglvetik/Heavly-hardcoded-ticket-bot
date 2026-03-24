#!/bin/bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")" && pwd)"
PID_FILE="$ROOT_DIR/.bot.pid"
LOG_FILE="$ROOT_DIR/bot.log"

cd "$ROOT_DIR"

if [ -f .env ]; then
  set -a
  . ./.env
  set +a
fi

if [ -f .venv/bin/activate ]; then
  . ./.venv/bin/activate
elif [ -f venv/bin/activate ]; then
  . ./venv/bin/activate
fi

: "${DATABASE_URL:=sqlite:///./tickets.db}"
export DATABASE_URL

if [ "${1:-}" = "--foreground" ]; then
  exec python -m bot.discord_app.bootstrap
fi

if [ -f "$PID_FILE" ]; then
  EXISTING_PID="$(cat "$PID_FILE" 2>/dev/null || true)"
  if [ -n "${EXISTING_PID:-}" ] && kill -0 "$EXISTING_PID" 2>/dev/null; then
    echo "Bot is already running with PID $EXISTING_PID"
    exit 0
  fi
  rm -f "$PID_FILE"
fi

nohup python -m bot.discord_app.bootstrap >> "$LOG_FILE" 2>&1 &
NEW_PID=$!
echo "$NEW_PID" > "$PID_FILE"
echo "Bot started with PID $NEW_PID"
echo "Log file: $LOG_FILE"
