#!/bin/bash
# fixloop.sh <panel-dir> <slug> [start-round]: after a FIX FIRST verdict, at most 3 rounds of
# (fix agent applies the checker's required fixes -> a FRESH checker) until PUBLISH.
# PUBLISH => publish.sh. HOLD or anything else => stop for the owner. Still FIX FIRST after
# 3 rounds => stop for the owner. Never publishes on anything but a PUBLISH verdict.
set -uo pipefail
. "$(dirname "$0")/lib.sh"
need PANEL_LAUNCH
P=${1:?panel dir}; P=${P%/}; SLUG=${2:?slug}; START=${3:-1}
publish() { cp "$1/draft-final.md" "$1/review-note.md" "$P/revise/" || die "cannot copy $1's post for publishing" 2
  exec "$PANEL_HOME/publish.sh" "$P" "$SLUG" "$(basename "$1")"; }
for r in $(seq "$START" "$MAX_FIX_ROUNDS"); do
  # Round r fixes the copy that check r examined: check/ for round 1, check<r>/ after that.
  if [ "$r" = 1 ]; then F=$P/fix; PREVCHECK=$P/check; else F=$P/fix$r; PREVCHECK=$P/check$r; fi
  C=$P/check$((r+1))
  [ "$(verdict "$PREVCHECK/CHECK.md")" = "Verdict: PUBLISH" ] && publish "$PREVCHECK"
  if [ -f "$F/review-note.md" ] && ! cmp -s "$F/review-note.md" "$PREVCHECK/review-note.md" \
     && grep -q "Edits after the final check" "$F/review-note.md"; then
    echo "round $r: fixes already applied in $F; skipping to check"
  else
    mkdir -p "$F/panel"
    cp "$PREVCHECK/draft-final.md" "$PREVCHECK/review-note.md" "$PREVCHECK/CHECK.md" "$F/" \
      && cp "$P/check/panel/"* "$F/panel/" || die "round $r: cannot copy the fixer's inputs into $F" 2
    render "$PROMPTS/task-fix.md" > "$F/TASK.md"
    before=$(cksum < "$F/review-note.md")
    write_prompt "$F"; launch "$F"
    wait_output "$F" '[ "$(cksum < "$F/review-note.md")" != "$before" ] && [ -e "$F/.agent-exit" -o -z "${PANEL_EXIT_MARKER:-}" ]'
  fi
  mkdir -p "$C/panel"
  { cp "$P/check/panel/"* "$C/panel/" && cp "$PREVCHECK/CHECK.md" "$C/panel/previous-check-CHECK.md" \
    && cp "$P/check/draft.md" "$C/" && cp "$F/draft-final.md" "$F/review-note.md" "$C/"; } \
    || die "round $r: cannot copy the checker's inputs into $C" 2
  { render "$PROMPTS/task-check.md"
    printf '\nNOTE: an earlier checker already ran; its report is panel/previous-check-CHECK.md. Confirm each of its required fixes is now done, then run your own full check as above. Flag only real problems; do not invent new wording preferences.\n'; } > "$C/TASK.md"
  write_prompt "$C"; launch "$C"
  wait_output "$C" '[ -f "$C/CHECK.md" ] && grep -qE "^Verdict" "$C/CHECK.md"'
  V=$(verdict "$C/CHECK.md"); echo "round $r: $V"
  case "$V" in
    "Verdict: PUBLISH") publish "$C";;
    "Verdict: FIX FIRST"*) continue;;
    *) echo "STOPPED for the owner: $V"; exit 0;;
  esac
done
echo "STOPPED for the owner: still FIX FIRST after $MAX_FIX_ROUNDS rounds"
