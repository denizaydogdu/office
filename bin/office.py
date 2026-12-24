#!/usr/bin/env python3
"""The office's job commands under their English file name: `python3 bin/office.py <command> …` runs exactly what
`python3 bin/ofis.py <command> …` runs (phase 1 of the English names, bin/names.py). The code stays in bin/ofis.py, so
the module every other part of the office imports keeps its identity; every command and flag takes both spellings
(`office.py add --project …` = `ofis.py ekle --proje …`). Project sessions are denied both files (launch.deny_rules)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import autostart  # noqa: E402
import ofis  # noqa: E402

if __name__ == "__main__":
    autostart.local_programs()
    sys.exit(ofis.main(sys.argv))
