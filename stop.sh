#!/bin/bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")" && pwd)"
PID_FILE="$ROOT_DIR/.bot.pid"

cd "$ROOT_DIR"

stop_pid() {
  local pid="$1"
  if ! kill -0 "$pid" 2>/dev/null; then
    return 1
  fi

  kill "$pid" 2>/dev/null || true
  for _ in $(seq 1 10); do
    if ! kill -0 "$pid" 2>/dev/null; then
      return 0
    fi
    sleep 1
  done

  kill -9 "$pid" 2>/dev/null || true
  return 0
}

if [ -f "$PID_FILE" ]; then
  PID="$(cat "$PID_FILE" 2>/dev/null || true)"
  if [ -n "${PID:-}" ] && stop_pid "$PID"; then
    rm -f "$PID_FILE"
    echo "Bot stopped (PID $PID)"
    exit 0
  fi
  rm -f "$PID_FILE"
fi

FALLBACK_PIDS="$(pgrep -f "python -m bot.discord_app.bootstrap" || true)"
if [ -n "${FALLBACK_PIDS:-}" ]; then
  for PID in $FALLBACK_PIDS; do
    stop_pid "$PID" || true
  done
  echo "Bot stopped using fallback process search"
  exit 0
fi

echo "Bot is not running"
