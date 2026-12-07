#!/usr/bin/env bash
# Double-click-friendly launcher: sets itself up on first run, then starts the app.
cd "$(dirname "$0")" || exit 1

if [ ! -x venv/bin/python ]; then
  echo "First run: setting up (one-time, ~1 minute)…"
  python3 -m venv venv || { echo "Need Python 3 installed."; exit 1; }
  venv/bin/pip install -q --upgrade pip
  venv/bin/pip install -q -r requirements.txt || { echo "Install failed."; exit 1; }
fi

# Pick up any newly added file-format readers
venv/bin/python -c "import gmsh, pxr, assimp_py, collada, lxml" 2>/dev/null || {
  echo "Installing file-format support (one-time)…"
  venv/bin/pip install -q -r requirements.txt
}

exec venv/bin/python app.py
