#!/bin/bash
# stub-agent.sh <prompt-file> <workdir>: a FAKE $PANEL_LAUNCH for the pipeline test. It reads the
# TASK.md in <workdir>, writes the output that task asks for, then the .agent-exit marker.
# Check verdicts are taken in order from $STUB_VERDICTS (comma-separated), one per check.
set -euo pipefail
d=$2; t=$d/TASK.md
if grep -q '^## Your lens:' "$t"; then
  [ "${STUB_SKIP_LENS:-}" = "$(basename "$d")" ] && [ ! -e "$d/.skipped" ] && { touch "$d/.skipped"; echo 1 > "$d/.agent-exit"; exit 0; }
  printf '# REPORT (%s)\n## Findings\n### F1 [NIT] [confidence: high] stub\n## Summary\nMUST: 0  SHOULD: 0  NIT: 1\nVerdict: SHIP\n' "$(basename "$d")" > "$d/REPORT.md"
elif grep -q '^# Revise a draft' "$t"; then
  python3 - "$d" <<'PY'
import sys
d = sys.argv[1]; s = open(d + '/draft.md').read()
s = s.replace('draft: true', 'draft: true\npanel_reviewed: true', 1)
s = s.replace('\n---\n', '\n---\n\n*Checked by an independent review panel. Not reviewed by the owner.*\n', 1)
open(d + '/draft-final.md', 'w').write(s.replace('Checked by', 'checked by'))
PY
  printf '# Review note: Stub\nWritten by: stub.\nBucket: %s, stub reason.\n## Findings and resolutions\n| a | b | c | d |\n' "${STUB_BUCKET:-NO-GATE}" > "$d/review-note.md"
elif grep -q '^# Check a revision' "$t"; then
  n=$(cat "$STUB_STATE" 2>/dev/null || echo 0); n=$((n + 1)); echo $n > "$STUB_STATE"
  v=$(echo "$STUB_VERDICTS" | cut -d, -f$n); [ -n "$v" ] || v=HOLD
  printf '# CHECK\nVerdict: %s\n' "$v" > "$d/CHECK.md"
elif grep -q '^# Apply a final checker' "$t"; then
  printf '\n## Edits after the final check\n- stub fix\n' >> "$d/review-note.md"
else
  echo "stub: unknown task" >&2; exit 1
fi
echo 0 > "$d/.agent-exit"
