#!/bin/sh
# Launcher for the Spider Solitaire game (uses the dedicated venv).
exec "$HOME/spider-venv/bin/python" "$(dirname "$0")/spider_solitaire.py" "$@"
