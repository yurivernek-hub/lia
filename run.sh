#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
if [[ ! -x .venv/bin/python ]]; then
    printf 'Run ./install.sh first.\n' >&2
    exit 1
fi
if [[ "${1:-}" == "--settings" ]]; then
    shift
    exec .venv/bin/python interface/settings_ui.py "$@"
fi
exec .venv/bin/python interface/settings_ui.py --launch "$@"
