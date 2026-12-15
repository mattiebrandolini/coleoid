#!/bin/bash
# tail.sh <panel-dir> <slug>: wait for the three blind reports -> revise -> fresh check ->
# PUBLISH: publish.sh | FIX FIRST: fixloop.sh (at most 3 rounds) | anything else: stop for the owner.
set -uo pipefail
. "$(dirname "$0")/lib.sh"
P=${1:?panel dir}; P=${P%/}; SLUG=${2:?slug}
# The three reports. A lens whose agent ended without its report is relaunched (at most 3 times).
declare -A relaunched=([evidence]=0 [privacy]=0 [practitioner]=0)
reports() { [ -s "$P/evidence/REPORT.md" ] && [ -s "$P/privacy/REPORT.md" ] && practitioner_report "$P" >/dev/null; }
for i in $(seq 1 "$PANEL_WAIT_TRIES"); do
  reports && break
  for l in evidence privacy practitioner; do
    if [ "$l" = practitioner ]; then have() { practitioner_report "$P" >/dev/null; }; else have() { [ -s "$P/$l/REPORT.md" ]; }; fi
    if [ -e "$P/$l/.agent-exit" ] && ! have && [ "${relaunched[$l]}" -lt "$PANEL_RELAUNCHES" ]; then
      relaunched[$l]=$(( ${relaunched[$l]} + 1 )); echo "$l lens ended without a report; relaunch ${relaunched[$l]}"
      if [ "$l" = practitioner ]; then launch "$P/$l" "${PANEL_LAUNCH_PRACTITIONER:-$PANEL_LAUNCH}"; else launch "$P/$l"; fi
    fi
  done
  sleep "$PANEL_POLL_SECONDS"
done
reports || die "TIMEOUT waiting for panel reports" 7
"$PANEL_HOME/stage.sh" revise "$P"
wait_output "$P/revise" '[ -s "$P/revise/draft-final.md" ] && [ -s "$P/revise/review-note.md" ] && [ -e "$P/revise/.agent-exit" -o -z "${PANEL_EXIT_MARKER:-}" ]'
"$PANEL_HOME/stage.sh" check "$P"
wait_output "$P/check" '[ -f "$P/check/CHECK.md" ] && grep -qE "^Verdict" "$P/check/CHECK.md"'
V=$(verdict "$P/check/CHECK.md"); echo "$V"
case "$V" in
  "Verdict: PUBLISH") cp "$P/check/draft-final.md" "$P/check/review-note.md" "$P/revise/" || die "cannot copy the checked post" 2
                      exec "$PANEL_HOME/publish.sh" "$P" "$SLUG" check;;
  "Verdict: FIX FIRST"*) exec "$PANEL_HOME/fixloop.sh" "$P" "$SLUG";;
  *) echo "STOPPED for the owner: $V";;
esac
