#!/usr/bin/env bash
# Double-click this file to start Easy 3D Repair. Close this window (or press Ctrl+C) to stop it.
cd "$(dirname "$0")" || exit 1

# Already running? Just open the page.
if curl -s -o /dev/null --max-time 1 http://127.0.0.1:8765/; then
  open http://127.0.0.1:8765
  exit 0
fi

./run.sh
status=$?
echo
echo "Easy 3D Repair stopped (exit code $status). You can close this window."
