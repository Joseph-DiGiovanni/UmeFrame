#!/usr/bin/env bash
# UmeFrame uninstaller (Linux PC). Run in a terminal: ./uninstall.sh   Removes UmeFrame from the Frame and asks
# whether to keep your settings. Same as "./install.sh --uninstall" (options: --purge, --target steamos@<frame
# address>, --yes).
DIR=$(cd "$(dirname "$0")" && pwd)
exec "$DIR/bin/uv" run --no-project --python 3.12 --quiet "$DIR/app/fht_install.py" --uninstall "$@"
