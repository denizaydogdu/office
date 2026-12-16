#!/bin/bash
# The old name of install.sh (kept so existing notes and habits still work): runs it with the same arguments.
exec bash "$(cd "$(dirname "$0")" && pwd)/install.sh" "$@"
