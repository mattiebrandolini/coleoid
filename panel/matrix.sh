#!/bin/bash
# matrix.sh: one line per panel run under $PANEL_ROOT.
# Columns: panel dir | verdict of check, check2, check3, check4 (FIX = FIX FIRST, PUBL = PUBLISH, HOLD) | PUB if pushed, LOCAL if committed but not pushed | OWNER if routed to the owner.
set -uo pipefail
. "$(dirname "$0")/lib.sh"
need PANEL_ROOT
cd "$PANEL_ROOT" || exit 0
for P in */; do P=${P%/}; v=""
  for c in check check2 check3 check4; do
    [ -f "$P/$c/CHECK.md" ] && v="$v $(verdict "$P/$c/CHECK.md" | cut -c10-13)"
  done
  echo "$P |$v $([ -e "$P/PUBLISHED" ] && echo PUB || { [ -e "$P/COMMITTED" ] && echo LOCAL; }) $([ -e "$P/ROUTED-TO-OWNER" ] && echo OWNER)"
done
