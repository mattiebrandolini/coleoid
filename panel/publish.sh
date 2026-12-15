#!/bin/bash
# publish.sh <panel-dir> <slug> [checkdir=check2]: the publish floor.
# Refuses unless <checkdir>/CHECK.md's verdict is PUBLISH (its LAST Verdict: line, exactly; see
# verdict in lib.sh). Then:
#  - bucket not NO-GATE (or a FORCE-OWNER-YES file in the panel dir): never published; the post,
#    its note, the reports and the final check are filed in $PANEL_OUTBOX/waiting-for-you/<slug>;
#  - NO-GATE: assemble the post + its review note, run the floor (prohibition grep, secret scan,
#    link check, optional site build), commit ONLY the post into $PANEL_SITE, file a record in the outbox, and
#    push ONLY through owner-guard.sh, to the one push URL it approved.
# Markers in the panel dir: COMMITTED once the site commit exists, PUBLISHED only after the push
# succeeded. Any fetch/rebase/push failure exits 7 with the commit kept local and no PUBLISHED.
# Slug "-" derives the slug from the post's title.
set -euo pipefail
. "$(dirname "$0")/lib.sh"
need PANEL_SITE PANEL_OUTBOX
P=${1:?panel dir}; P=${P%/}; SLUG=${2:?slug}; CK=${3:-check2}; R=$P/revise; S=$PANEL_SITE
NOTES=${PANEL_NOTES_SUBDIR:-content/notes}
exec 9>"${PANEL_LOCK:-$P/../.publish.lock}"; flock 9   # one publisher at a time
[ -e "$P/PUBLISHED" ] && die "REFUSE: already published ($(cat "$P/PUBLISHED"))" 9
[ -e "$P/COMMITTED" ] && die "REFUSE: already committed to the site, not pushed ($(cat "$P/COMMITTED")); push it by hand" 9
[ "$(verdict "$P/$CK/CHECK.md")" = "Verdict: PUBLISH" ] || die "REFUSE: $CK verdict is not PUBLISH" 3
if [ "$SLUG" = - ]; then
  SLUG=$(python3 "$PANEL_HOME/slug.py" "$R/draft-final.md"); echo "slug from title: $SLUG"
fi
[[ "$SLUG" =~ ^[a-z0-9][a-z0-9-]*$ ]] || die "REFUSE: bad slug '$SLUG'" 2
# outbox_commit <message> <path>: commit ONE piece's folder (or file) in the outbox, nothing else.
outbox_commit() { if git -C "$PANEL_OUTBOX" rev-parse --git-dir >/dev/null 2>&1; then
  git -C "$PANEL_OUTBOX" add -- "$2" && git -C "$PANEL_OUTBOX" commit -qm "$1" -- "$2" || true; fi; }
file_record() { local D=$1; mkdir -p "$D/panel"; cp "$2" "$D/draft.md"; cp "$R/review-note.md" "$D/"
  for f in "$P/$CK/panel/"*REPORT.md; do cp "$f" "$D/panel/"; done; cp "$P/$CK/CHECK.md" "$D/panel/final-check.md"; }

# --- the routed-to-owner bucket -------------------------------------------------------------
# An operator override: a FORCE-OWNER-YES file (even an empty one) routes to the owner whatever the note says.
FORCE=""; [ -e "$P/FORCE-OWNER-YES" ] && FORCE=1
if [ -n "$FORCE" ] || ! no_gate "$R/review-note.md"; then
  D=$PANEL_OUTBOX/waiting-for-you/$SLUG; file_record "$D" "$R/draft-final.md"
  if [ -n "$FORCE" ]; then WHY=$(cat "$P/FORCE-OWNER-YES"); [ -n "$WHY" ] || WHY="FORCE-OWNER-YES is set (no reason given)."
  else WHY=$(grep -E '^Bucket:' "$R/review-note.md" | grep -vE "$NO_GATE_LINE" | head -1 || true); [ -n "$WHY" ] || WHY="Bucket: unclear"; fi
  printf '# Needs your yes\n\n%s\n\nSay yes, no, or change X. Nothing here is public.\n' "$WHY" > "$D/WHY-THIS-WAITS.md"
  outbox_commit "waiting-for-you: $SLUG" "waiting-for-you/$SLUG"; echo "$SLUG $(date +%FT%T)" > "$P/ROUTED-TO-OWNER"
  echo "WAITING-FOR-OWNER $SLUG"; exit 0
fi

# --- assemble: post + its review note ---------------------------------------------------------
OUT=$S/$NOTES/$SLUG.md
[ -e "$OUT" ] && die "REFUSE: $OUT already exists" 9
mkdir -p "$(dirname "$OUT")"
# Until the commit exists, any exit takes the post back out: unstaged from the site's index, then deleted.
unstage() { git -C "$S" reset -q -- "$NOTES/$SLUG.md" 2>/dev/null || git -C "$S" rm -q --cached --ignore-unmatch -- "$NOTES/$SLUG.md" 2>/dev/null || true; }
trap '[ -n "${DONE:-}" ] || { unstage; rm -f "$OUT"; }' EXIT
DEFAULT_HEADING="## Owner's note"
# Explicit refusals, not asserts: these are release checks and must hold under python -O too.
OWNER_NOTE_HEADING=${PANEL_OWNER_NOTE_HEADING:-$DEFAULT_HEADING} python3 - "$R/draft-final.md" "$R/review-note.md" "$OUT" <<'PY' || die "REFUSE: the post is not in publishable form" 4
import os, re, sys
d, n, o = sys.argv[1:]
def refuse(why):
    sys.exit('REFUSE: ' + why)
s = open(d).read(); note = open(n).read()
if not s.startswith('---\n') or '\n---\n' not in s[4:]:
    refuse('no frontmatter')
fm, body = s[4:].split('\n---\n', 1)
fm = re.sub(r'(?m)^draft:\s*true\s*$', 'draft: false', fm)
if not ('draft: false' in fm and 'panel_reviewed: true' in fm):
    refuse('frontmatter needs draft and panel_reviewed: true')
# An owner's-note section may ship only EMPTY (it is then dropped): one with content is the owner's
# own voice, so the post is not no-gate.
heading = re.escape(os.environ['OWNER_NOTE_HEADING']).replace("'", "(?:'|&rsquo;|’)")
m = re.search(r'(?m)^' + heading + r'\s*$', body)
if m:
    rest = body[m.end():]
    nxt = re.search(r'(?m)^## ', rest)
    content = re.sub(r'<!--.*?-->', '', (rest[:nxt.start()] if nxt else rest), flags=re.S).strip()
    if content:
        refuse("an owner's note section has content: this post is not no-gate")
    body = body[:m.start()] + (rest[nxt.start():] if nxt else '')
if 'checked by an independent review panel' not in body:
    refuse('authorship line does not say the panel checked it')
note = re.sub(r'(?m)^# Review note:.*\n', '', note, count=1).strip()
note = re.sub(r'(?m)^## ', '### ', note)
open(o, 'w').write('---\n' + fm + '\n---\n' + body.rstrip() + '\n\n## How this post was checked\n\n' + note + '\n')
PY

# --- the floor ---------------------------------------------------------------------------------
$PANEL_GREP "$OUT" >/dev/null || die "REFUSE: prohibition grep did not pass $OUT" 4
${PANEL_SECRET_SCAN:-gitleaks dir --no-banner} "$OUT" >/dev/null 2>&1 || die "REFUSE: secret scan did not pass" 4
# The link check is required. PANEL_LINK_CHECK=none is the one, explicit opt-out, and it is logged
# here and in the site commit's message.
if [ "${PANEL_LINK_CHECK:-}" = none ]; then
  echo "LINK CHECK SKIPPED (PANEL_LINK_CHECK=none)" >&2; LINKS="Link check skipped (PANEL_LINK_CHECK=none)."
elif [ -n "${PANEL_LINK_CHECK:-}" ]; then
  $PANEL_LINK_CHECK "$OUT" || die "REFUSE: link check failed" 4; LINKS="Link check passed."
else
  URLS=$(python3 "$PANEL_HOME/links.py" "$OUT") || die "REFUSE: could not extract the post's links" 4
  for u in $URLS; do
    c=$(curl -sL -o /dev/null -w '%{http_code}' --max-time 25 "$u" || echo 000)
    case $c in 2*|3*) echo "link ok $c $u";; *) die "REFUSE: link $u -> $c" 4;; esac
  done
  LINKS="Link check passed."
fi
if [ -n "${PANEL_SITE_BUILD:-}" ]; then ( cd "$S" && $PANEL_SITE_BUILD "$SLUG" ) || die "REFUSE: site build check failed" 5; fi

# --- commit, record, push through the wall -----------------------------------------------------
TITLE=$(sed -n 's/^title: "\(.*\)"/\1/p' "$OUT" | head -1)
git -C "$S" add -- "$NOTES/$SLUG.md"
# Commit ONLY the post: `commit -- <file>` leaves anything else already in the index out of it.
git -C "$S" ${PANEL_GIT_NAME:+-c user.name="$PANEL_GIT_NAME"} ${PANEL_GIT_EMAIL:+-c user.email="$PANEL_GIT_EMAIL"} commit -qm "Publish: $TITLE

Claude-written, checked by an independent evidence panel, not reviewed by $PANEL_OWNER_NAME.
Prohibition grep and secret scan clean. $LINKS" -- "$NOTES/$SLUG.md"
DONE=1
echo "$SLUG (site commit $(git -C "$S" rev-parse --short HEAD), $(date +%FT%T))" > "$P/COMMITTED"
published() { file_record "$PANEL_OUTBOX/published/$SLUG" "$OUT"; outbox_commit "published: $SLUG" "published/$SLUG"; }
if [ "${PANEL_PUSH:-1}" != 1 ]; then published; echo "READY $SLUG (committed; PANEL_PUSH=0, not pushed)"; exit 0; fi
PANEL_CALLER="publish $SLUG" "$PANEL_HOME/owner-guard.sh" "$S" || die "REFUSE: owner guard blocked the push (commit stays local)" 7
# The guard approved origin's one push URL. Push through origin (so git resolves it exactly as the
# guard read it), and only while it still resolves to that one URL.
PUSH_URL=$(git -C "$S" remote get-url --push --all origin)
push_failed() { git -C "$S" rebase --abort >/dev/null 2>&1 || true
  die "REFUSE: $1 failed; nothing was published (the commit stays local)" 7; }
git -C "$S" fetch -q origin || push_failed "fetch"
git -C "$S" rebase -q origin/main || push_failed "rebase onto origin/main"
[ "$(git -C "$S" remote get-url --push --all origin)" = "$PUSH_URL" ] || push_failed "the push URL check"
git -C "$S" push -q origin HEAD:main || push_failed "push"
echo "PUSHED $(git -C "$S" rev-parse --short HEAD)"
echo "$SLUG (site commit $(git -C "$S" rev-parse --short HEAD), pushed $(date +%FT%T))" > "$P/PUBLISHED"
published
if [ -n "${PANEL_SITE_URL:-}" ]; then
  URL=${PANEL_SITE_URL%/}/$SLUG/; LIVE=""
  for i in $(seq 1 "${PANEL_LIVE_TRIES:-18}"); do
    [ "$(curl -s -o /dev/null -w '%{http_code}' "$URL")" = 200 ] && { LIVE=1; echo "LIVE $URL"; break; }
    sleep "${PANEL_LIVE_SECONDS:-10}"
  done
  # The index lists live posts only: a post that never answered 200 is pushed but not indexed.
  [ -n "$LIVE" ] || die "NOT LIVE: $URL never answered 200 (pushed; INDEX.md not updated)" 6
  python3 "$PANEL_HOME/outbox_index.py" "$PANEL_OUTBOX/INDEX.md" "$URL" "$SLUG"
  outbox_commit "INDEX: $SLUG live" INDEX.md
fi
echo "DONE $SLUG"
