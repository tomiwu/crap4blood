#!/usr/bin/env bash
# CRAP gate for this repository. Every function must have a CRAP score below 6.
# Temporary bootstrap gate. The self-check issue replaces it with the crap4blood binary.
set -euo pipefail
cd "$(dirname "$0")/.."
exec python3 scripts/bootstrap_crap.py
