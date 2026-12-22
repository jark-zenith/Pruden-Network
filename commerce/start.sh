#!/bin/sh
# Start PRUDEN NETWORK. Creates config.ini from the example on first run.
cd "$(dirname "$0")"
[ -f config.ini ] || cp config.example.ini config.ini
exec python3 run.py
