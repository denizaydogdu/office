#!/bin/bash
# One-command setup (README "Install and first run"): checks what the office needs and starts it. On the first start
# there is no office.json yet, so the server opens the setup page (bin/first_run.py): language and names, memberships,
# who works first and second, the notes folder, the projects, limits, privacy, start at login. An existing office.json
# (or the older ofis.json) is personal and stays as it is: the office simply starts. bash 3.2 (macOS) compatible.
#
# Usage:  bash install.sh        (kurulum.sh, the old name, runs this file)

set -u
cd "$(dirname "$0")" || exit 1

say() { printf '%s\n' "$1" "$2"; }  # English, then Turkish: the language itself is chosen on the page

if ! command -v python3 >/dev/null 2>&1; then
  say "ERROR: python3 was not found. Python 3.9 or newer is required (README: Requirements)." \
      "HATA: python3 bulunamadı. Python 3.9 ya da üstü gerekli (README.tr.md: Gereksinimler)."
  exit 1
fi
if ! python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)'; then
  VERSION="$(python3 -V 2>&1 | cut -d' ' -f2)"
  say "ERROR: python3 is $VERSION; Python 3.9 or newer is required (README: Requirements)." \
      "HATA: python3 sürümü $VERSION; Python 3.9 ya da üstü gerekli (README.tr.md: Gereksinimler)."
  exit 1
fi
if [ "$(uname -s)" != "Darwin" ]; then
  say "WARNING: this is not macOS. The office is built and tested on macOS." \
      "UYARI: bu bilgisayar macOS değil. Ofis macOS'ta yazılıp sınandı."
fi
# Claude Code's installer uses ~/.local/bin; the server looks there too
if ! command -v claude >/dev/null 2>&1 && [ ! -x "$HOME/.local/bin/claude" ]; then
  say "WARNING: the 'claude' command was not found; without it no job starts. Install: https://code.claude.com/docs/en/setup" \
      "UYARI: 'claude' komutu bulunamadı; o olmadan hiçbir iş başlamaz. Kurulum: https://code.claude.com/docs/en/setup"
fi

say "Starting the office. Open the address below; Ctrl-C stops it." \
    "Ofis başlıyor. Aşağıdaki adresi aç; Ctrl-C durdurur."
exec python3 bin/server.py
