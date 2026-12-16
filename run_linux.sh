#!/usr/bin/env bash
# Launcher WSL/Linux untuk windivert_redirect.py.
# iptables membutuhkan root, jadi script ini otomatis memakai sudo.
set -euo pipefail

cd "$(dirname "$0")"

if [ "$(id -u)" -eq 0 ]; then
    exec python3 windivert_redirect.py "$@"
fi

if ! command -v sudo >/dev/null 2>&1; then
    echo "sudo tidak ditemukan. Jalankan sebagai root:" >&2
    echo "  python3 windivert_redirect.py $*" >&2
    exit 1
fi

exec sudo python3 windivert_redirect.py "$@"
