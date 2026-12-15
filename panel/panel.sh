#!/bin/bash
# panel.sh <slug> <draft.md> [sources-dir]: start an evidence panel on one draft.
# Makes one BLIND folder per lens (evidence, privacy, practitioner), each holding only the draft,
# the sources it was written from, and its TASK.md; launches one agent per folder; then runs
# tail.sh (revise -> fresh check -> publish or fix loop). Prints the panel folder.
set -uo pipefail
. "$(dirname "$0")/lib.sh"
need PANEL_LAUNCH PANEL_ROOT
SLUG=${1:?usage: panel.sh <slug> <draft.md> [sources-dir]}; DRAFT=${2:?draft}; SRC=${3:-}
# The slug is checked BEFORE it becomes part of a path ("-": publish.sh derives it from the title).
[[ "$SLUG" =~ ^[a-z0-9][a-z0-9-]*$ ]] || [ "$SLUG" = - ] || die "bad slug '$SLUG' (lowercase letters, digits and -)" 2
[ -s "$DRAFT" ] || die "no draft at $DRAFT" 2
[ -z "$SRC" ] || [ -d "$SRC" ] || die "no sources folder at $SRC" 2
# A fresh run folder, never a reused one: mkdir (no -p) refuses one that exists.
mkdir -p "$PANEL_ROOT" || die "cannot create $PANEL_ROOT" 2
P=$PANEL_ROOT/${SLUG/#-/from-title}-$(date +%Y%m%d-%H%M%S)
mkdir "$P" 2>/dev/null || die "REFUSE: run folder $P already exists (another run of '$SLUG' this second?)" 2
cp "$DRAFT" "$P/draft-under-review.md" || die "cannot copy the draft into $P" 2
for l in evidence privacy practitioner; do
  d=$P/$l; mkdir "$d" && cp "$DRAFT" "$d/draft.md" || die "cannot copy the draft into $d" 2
  [ -z "$SRC" ] || cp -r "$SRC" "$d/sources" || die "cannot copy the sources into $d" 2
  render "$PROMPTS/task-common.md" "$PROMPTS/lens-$l.md" > "$d/TASK.md"
  write_prompt "$d"
done
echo "PANEL $P"
launch "$P/evidence"; launch "$P/privacy"
launch "$P/practitioner" "${PANEL_LAUNCH_PRACTITIONER:-$PANEL_LAUNCH}"
exec "$PANEL_HOME/tail.sh" "$P" "$SLUG"
