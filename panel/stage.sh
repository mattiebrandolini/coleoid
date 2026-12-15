#!/bin/bash
# stage.sh revise|check <panel-dir>: prepare and launch the reviser or the fresh checker.
# Each gets the draft the panel saw and all three reports; the checker also gets the reviser's output.
set -euo pipefail
. "$(dirname "$0")/lib.sh"
need PANEL_LAUNCH
STAGE=${1:?revise|check}; P=${2:?panel dir}; P=${P%/}
case "$STAGE" in revise|check) ;; *) die "stage must be revise or check" 2;; esac
D=$P/$STAGE; mkdir -p "$D/panel"
cp "$P/draft-under-review.md" "$D/draft.md"
for l in evidence privacy; do cp "$P/$l/REPORT.md" "$D/panel/$l-REPORT.md"; done
practitioner_report "$P" > "$D/panel/practitioner-REPORT.md" || true
[ -s "$D/panel/practitioner-REPORT.md" ] || die "no practitioner report" 3
if [ "$STAGE" = check ]; then cp "$P/revise/draft-final.md" "$P/revise/review-note.md" "$D/"; fi
render "$PROMPTS/task-$STAGE.md" > "$D/TASK.md"
write_prompt "$D"
launch "$D"
