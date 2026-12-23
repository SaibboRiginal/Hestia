#!/usr/bin/env bash
# Atlas by hand (Microsoft Edge needed). Log: data/atlas.log
set -euo pipefail
cd "$(dirname "$0")"
exec python3 host.py
