#!/bin/bash
# End-to-end test of panel -> revise -> check -> fix loop -> publish floor, with a stub launcher
# (no agents, no network, nothing pushed). Run: bash panel/tests/test-pipeline.sh
set -uo pipefail
H=$(cd "$(dirname "$0")/.." && pwd); fail=0
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
export PANEL_LAUNCH=$H/tests/stub-agent.sh PANEL_POLL_SECONDS=0 PANEL_WAIT_TRIES=5 PANEL_EXIT_MARKER=1
export PANEL_GREP=true PANEL_SECRET_SCAN=true PANEL_LINK_CHECK=none PANEL_PUSH=0
export PANEL_OWNER=alex-example PANEL_OWNER_GUARD_LOG=$T/guard.log
export PANEL_GIT_NAME=Tester PANEL_GIT_EMAIL=tester@example.org
export GIT_ALLOW_PROTOCOL=file   # belt and braces: no git transport here may leave the machine
printf -- '---\ntitle: "A stub post about a test"\ndraft: true\n---\n\nBody text.\n' > "$T/draft.md"

setup() {  # fresh site, outbox and panel root for one scenario
  export PANEL_ROOT=$T/$1/runs PANEL_SITE=$T/$1/site PANEL_OUTBOX=$T/$1/outbox STUB_STATE=$T/$1/state
  mkdir -p "$PANEL_ROOT" "$PANEL_OUTBOX"; git -C "$T" init -q -b main "$1/site"; git -C "$PANEL_SITE" commit -q --allow-empty -m init
}
run() { "$H/panel.sh" "$1" "$T/draft.md" > "$T/$1.out" 2>&1; echo $? > "$T/$1.rc"; P=$(sed -n 's/^PANEL //p' "$T/$1.out"); }
check() { eval "$2" || { echo "FAIL [$1]: $2"; sed 's/^/    /' "$T/$1.out"; fail=1; }; }

setup publish; STUB_VERDICTS=PUBLISH run publish
check publish '[ -f "$PANEL_SITE/content/notes/publish.md" ] && [ -f "$P/COMMITTED" ] && [ ! -e "$P/PUBLISHED" ]'
check publish 'grep -q "^draft: false" "$PANEL_SITE/content/notes/publish.md" && grep -q "## How this post was checked" "$PANEL_SITE/content/notes/publish.md"'
check publish '[ -f "$PANEL_OUTBOX/published/publish/final-check.md" -o -f "$PANEL_OUTBOX/published/publish/panel/final-check.md" ]'
check publish 'git -C "$PANEL_SITE" log -1 --format=%s | grep -q "^Publish: A stub post"'
check publish 'grep -q "Link check skipped (PANEL_LINK_CHECK=none)" <<<"$(git -C "$PANEL_SITE" log -1 --format=%b)" && grep -q "LINK CHECK SKIPPED" "$T/publish.out"'

setup fixonce; STUB_VERDICTS="FIX FIRST (x),PUBLISH" run fixonce
check fixonce '[ -f "$P/COMMITTED" ] && [ -f "$P/fix/review-note.md" ] && [ -f "$P/check2/CHECK.md" ] && [ ! -e "$P/check3" ]'
check fixonce 'grep -q "Edits after the final check" "$PANEL_SITE/content/notes/fixonce.md"'
# round 2 starts from the copy check 2 examined (check2/), so both rounds' fixes reach the post
setup fixtwice; STUB_VERDICTS="FIX FIRST (a),FIX FIRST (b),PUBLISH" run fixtwice
check fixtwice '[ -f "$P/COMMITTED" ] && [ -f "$P/fix2/draft-final.md" ] && [ -f "$P/check3/CHECK.md" ] && [ ! -e "$P/check4" ]'
check fixtwice '[ "$(grep -c "Edits after the final check" "$PANEL_SITE/content/notes/fixtwice.md")" = 2 ]'
# a round whose inputs cannot be copied stops before any agent is launched
setup copyfail; STUB_VERDICTS="HOLD" run copyfail
"$H/fixloop.sh" "$P" copyfail 2 > "$T/copyfail.out" 2>&1; rc=$?
check copyfail '[ $rc -eq 2 ] && grep -q "round 2: cannot copy" "$T/copyfail.out" && [ ! -e "$P/fix2/prompt.md" ] && [ ! -e "$P/check3" ]'

setup bounded; STUB_VERDICTS="FIX FIRST (a),FIX FIRST (b),FIX FIRST (c),FIX FIRST (d),PUBLISH" run bounded
check bounded '[ ! -e "$P/PUBLISHED" ] && [ ! -e "$P/COMMITTED" ] && [ -f "$P/check4/CHECK.md" ] && [ ! -e "$P/check5" ] && [ ! -e "$P/fix4" ]'
check bounded 'grep -q "still FIX FIRST after 3 rounds" "$T/bounded.out"'

setup hold; STUB_VERDICTS="HOLD (why)" run hold
check hold '[ ! -e "$P/PUBLISHED" ] && grep -q "STOPPED for the owner: Verdict: HOLD" "$T/hold.out"'

setup owner; STUB_BUCKET=OWNER-YES STUB_VERDICTS=PUBLISH run owner
check owner '[ ! -e "$P/PUBLISHED" ] && [ -f "$PANEL_OUTBOX/waiting-for-you/owner/WHY-THIS-WAITS.md" ] && [ ! -e "$PANEL_SITE/content/notes/owner.md" ]'

setup relaunch; STUB_SKIP_LENS=privacy STUB_VERDICTS=PUBLISH run relaunch
check relaunch '[ -f "$P/COMMITTED" ] && grep -q "privacy lens ended without a report; relaunch 1" "$T/relaunch.out"'

# the floor, called directly
setup floor; STUB_VERDICTS="FIX FIRST (x),HOLD" run floor
"$H/publish.sh" "$P" floor check > "$T/floor.out" 2>&1; rc=$?
check floor '[ $rc -eq 3 ] && grep -q "verdict is not PUBLISH" "$T/floor.out" && [ ! -e "$P/PUBLISHED" ]'
setup grephit; STUB_VERDICTS="HOLD" run grephit; printf 'Verdict: PUBLISH\n' > "$P/check/CHECK.md"
PANEL_GREP=false "$H/publish.sh" "$P" grephit check > "$T/grephit.out" 2>&1; rc=$?
check grephit '[ $rc -eq 4 ] && [ ! -e "$PANEL_SITE/content/notes/grephit.md" ] && [ ! -e "$P/PUBLISHED" ]'
# a push to a site whose push URL belongs to another owner is refused by the wall; the commit stays local
setup wall; STUB_VERDICTS="HOLD" run wall; printf 'Verdict: PUBLISH\n' > "$P/check/CHECK.md"
git -C "$PANEL_SITE" remote add origin https://github.com/example-org/site.git
PANEL_PUSH=1 "$H/publish.sh" "$P" wall check > "$T/wall.out" 2>&1; rc=$?
check wall '[ $rc -eq 7 ] && grep -q "owner guard blocked the push" "$T/wall.out" && [ -f "$P/COMMITTED" ] && [ ! -e "$P/PUBLISHED" ]'
check wall '[ ! -e "$PANEL_OUTBOX/published/wall" ]'
# two push URLs: refused, even though the first one is the owner's
setup twourls; STUB_VERDICTS="HOLD" run twourls; printf 'Verdict: PUBLISH\n' > "$P/check/CHECK.md"
git -C "$PANEL_SITE" remote add origin https://github.com/alex-example/site.git
git -C "$PANEL_SITE" remote set-url --add --push origin https://github.com/alex-example/site.git
git -C "$PANEL_SITE" remote set-url --add --push origin https://github.com/example-org/site.git
PANEL_PUSH=1 "$H/publish.sh" "$P" twourls check > "$T/twourls.out" 2>&1; rc=$?
check twourls '[ $rc -eq 7 ] && grep -q "2 push URLs" "$T/twourls.out" && [ ! -e "$P/PUBLISHED" ]'

# --- fetch / rebase / push failures: exit 7, commit kept local, no PUBLISHED, no DONE --------------
# A git wrapper fakes ONLY `git push` (logged; exit $STUB_PUSH_RC), so nothing leaves the machine.
REALGIT=$(command -v git); mkdir -p "$T/bin"
printf '#!/bin/bash\nfor a in "$@"; do [ "$a" = push ] && { echo "$*" >> "$STUB_PUSH_LOG"; exit "${STUB_PUSH_RC:-0}"; }; done\nexec %s "$@"\n' "$REALGIT" > "$T/bin/git"
chmod +x "$T/bin/git"
pushsetup() {  # $1 scenario; origin fetches from a local bare copy (or $2) and pushes to the owner's URL
  setup "$1"; STUB_VERDICTS="HOLD" run "$1"; printf 'Verdict: PUBLISH\n' > "$P/check/CHECK.md"
  "$REALGIT" clone -q --bare "$PANEL_SITE" "$T/$1/up.git"
  git -C "$PANEL_SITE" remote add origin "${2:-$T/$1/up.git}"
  git -C "$PANEL_SITE" remote set-url --push origin https://github.com/alex-example/site.git
  export STUB_PUSH_LOG=$T/$1/pushes
}
pushrun() { PATH=$T/bin:$PATH PANEL_PUSH=1 "$H/publish.sh" "$P" "$1" check > "$T/$1.out" 2>&1; rc=$?; }
unpushed() { [ $rc -eq 7 ] && grep -q "^REFUSE: $2 failed" "$T/$1.out" && ! grep -q "^DONE" "$T/$1.out" \
  && [ -f "$P/COMMITTED" ] && [ ! -e "$P/PUBLISHED" ] && [ ! -e "$PANEL_OUTBOX/published/$1" ] \
  && [ ! -d "$PANEL_SITE/.git/rebase-merge" ] && [ ! -d "$PANEL_SITE/.git/rebase-apply" ]; }
pushsetup fetchfail "$T/fetchfail/no-such-repo.git"; pushrun fetchfail
check fetchfail 'unpushed fetchfail fetch && [ ! -e "$STUB_PUSH_LOG" ]'
pushsetup rebasefail
W=$T/rebasefail/other; "$REALGIT" clone -q "$T/rebasefail/up.git" "$W"; mkdir -p "$W/content/notes"; echo other > "$W/content/notes/rebasefail.md"
"$REALGIT" -C "$W" add -A; "$REALGIT" -C "$W" -c user.name=x -c user.email=x@example.org commit -qm other; "$REALGIT" -C "$W" push -q origin main
pushrun rebasefail
check rebasefail 'unpushed rebasefail "rebase onto origin/main" && [ ! -e "$STUB_PUSH_LOG" ] && [ -z "$(git -C "$PANEL_SITE" status --porcelain)" ]'
pushsetup pushfail; STUB_PUSH_RC=1 pushrun pushfail
check pushfail 'unpushed pushfail push && grep -q "push -q origin HEAD:main" "$STUB_PUSH_LOG"'
# a push that succeeds writes PUBLISHED; a post that never goes live is not added to the index
pushsetup notlive; PANEL_SITE_URL=file://$T/notlive/no-such-site PANEL_LIVE_TRIES=2 PANEL_LIVE_SECONDS=0 pushrun notlive
check notlive '[ $rc -eq 6 ] && grep -q "^PUSHED" "$T/notlive.out" && grep -q "^NOT LIVE" "$T/notlive.out" && [ -f "$P/PUBLISHED" ]'
check notlive '[ -f "$PANEL_OUTBOX/published/notlive/draft.md" ] && [ ! -e "$PANEL_OUTBOX/INDEX.md" ]'

# --- the publish decision is read strictly -------------------------------------------------------
setup strict; STUB_VERDICTS="HOLD" run strict
for v in 'Verdict: PUBLISH | FIX FIRST (list) | HOLD (why)' 'Verdict: PUBLISH\nVerdict: HOLD (later)' \
         'Verdict: PUBLISH\nThe bucket should be OWNER-YES.' 'Verdict: PUBLISH\nHOLD: see above' 'Verdict: PUBLISHED' ''; do
  printf "$v\n" > "$P/check/CHECK.md"; "$H/publish.sh" "$P" strict check > "$T/strict.out" 2>&1; rc=$?
  check strict '[ $rc -eq 3 ] && [ ! -e "$PANEL_SITE/content/notes/strict.md" ]'
done
printf 'Verdict: HOLD (first)\nVerdict: PUBLISH\n' > "$P/check/CHECK.md"; "$H/publish.sh" "$P" strict check > "$T/strict.out" 2>&1
check strict '[ -f "$PANEL_SITE/content/notes/strict.md" ]'   # the LAST verdict line decides
# the bucket: every Bucket: line must be NO-GATE, and an empty FORCE-OWNER-YES still routes
for b in 'Bucket: NO-GATE | OWNER-YES, with the reason.' 'Bucket: NO-GATE, a.\nBucket: OWNER-YES, b.' 'Written by: x' force; do
  setup bucket; STUB_VERDICTS="HOLD" run bucket; printf 'Verdict: PUBLISH\n' > "$P/check/CHECK.md"
  if [ "$b" = force ]; then : > "$P/FORCE-OWNER-YES"; else printf "# Review note: x\n$b\n" > "$P/revise/review-note.md"; fi
  "$H/publish.sh" "$P" bucket check > "$T/bucket.out" 2>&1; rc=$?
  check bucket '[ $rc -eq 0 ] && grep -q WAITING-FOR-OWNER "$T/bucket.out" && [ ! -e "$PANEL_SITE/content/notes/bucket.md" ]'
  [ "$b" = force ] && check bucket 'grep -q "no reason given" "$PANEL_OUTBOX/waiting-for-you/bucket/WHY-THIS-WAITS.md"'
  rm -rf "$T/bucket"
done
# the release checks are explicit errors, so python -O does not skip them
setup optimised; STUB_VERDICTS="HOLD" run optimised; printf 'Verdict: PUBLISH\n' > "$P/check/CHECK.md"
sed -i '/^panel_reviewed: true$/d' "$P/revise/draft-final.md"
PYTHONOPTIMIZE=1 "$H/publish.sh" "$P" optimised check > "$T/optimised.out" 2>&1; rc=$?
check optimised '[ $rc -eq 4 ] && grep -q "panel_reviewed" "$T/optimised.out" && [ ! -e "$PANEL_SITE/content/notes/optimised.md" ]'
printf -- "---\ntitle: \"x\"\ndraft: true\npanel_reviewed: true\n---\n*checked by an independent review panel*\n## Owner's note\nmine\n" > "$P/revise/draft-final.md"
PYTHONOPTIMIZE=1 "$H/publish.sh" "$P" optimised check > "$T/optimised.out" 2>&1; rc=$?
check optimised '[ $rc -eq 4 ] && grep -q "owner.s note section has content" "$T/optimised.out"'

# --- git scope: only the post is committed, only the piece's folder in the outbox ----------------
setup scope; STUB_VERDICTS="HOLD" run scope; printf 'Verdict: PUBLISH\n' > "$P/check/CHECK.md"
echo stray > "$PANEL_SITE/stray.txt"; git -C "$PANEL_SITE" add stray.txt
git -C "$T" init -q scope/outbox; echo stray > "$PANEL_OUTBOX/stray.txt"
"$H/publish.sh" "$P" scope check > "$T/scope.out" 2>&1
check scope '[ "$(git -C "$PANEL_SITE" show --name-only --format= HEAD)" = content/notes/scope.md ] && grep -qx stray.txt <<<"$(git -C "$PANEL_SITE" diff --cached --name-only)"'
check scope 'grep -q "^published: scope" <<<"$(git -C "$PANEL_OUTBOX" log -1 --format=%s)" && ! grep -q stray <<<"$(git -C "$PANEL_OUTBOX" ls-files)"'
# a commit that fails after `git add`: the post is unstaged as well as deleted
setup unstage; STUB_VERDICTS="HOLD" run unstage; printf 'Verdict: PUBLISH\n' > "$P/check/CHECK.md"
printf '#!/bin/sh\nexit 1\n' > "$PANEL_SITE/.git/hooks/pre-commit"; chmod +x "$PANEL_SITE/.git/hooks/pre-commit"
"$H/publish.sh" "$P" unstage check > "$T/unstage.out" 2>&1; rc=$?
check unstage '[ $rc -ne 0 ] && [ ! -e "$PANEL_SITE/content/notes/unstage.md" ] && [ -z "$(git -C "$PANEL_SITE" diff --cached --name-only)" ] && [ ! -e "$P/COMMITTED" ]'

# --- the link check: required when on; a link list that cannot be extracted refuses ---------------
setup links; STUB_VERDICTS="HOLD" run links; printf 'Verdict: PUBLISH\n' > "$P/check/CHECK.md"
cp -r "$H" "$T/links/panelcopy"; printf 'raise SystemExit(1)\n' > "$T/links/panelcopy/links.py"
( unset PANEL_LINK_CHECK; "$T/links/panelcopy/publish.sh" "$P" links check > "$T/links.out" 2>&1 ); rc=$?
check links '[ $rc -eq 4 ] && grep -q "could not extract the post.s links" "$T/links.out" && [ ! -e "$PANEL_SITE/content/notes/links.md" ]'
( unset PANEL_LINK_CHECK; "$H/publish.sh" "$P" links check > "$T/links.out" 2>&1 )   # no links in the post: passes
check links 'grep -q "Link check passed." <<<"$(git -C "$PANEL_SITE" log -1 --format=%b)"'
# slug from title
setup title; STUB_VERDICTS="HOLD" run title; printf 'Verdict: PUBLISH\n' > "$P/check/CHECK.md"
"$H/publish.sh" "$P" - check > "$T/title.out" 2>&1
check title '[ -f "$PANEL_SITE/content/notes/a-stub-post-about-a-test.md" ]'
# no launcher configured: refuse before doing anything
( unset PANEL_LAUNCH; "$H/panel.sh" x "$T/draft.md" > "$T/nolaunch.out" 2>&1 ); rc=$?
check nolaunch '[ $rc -eq 2 ] && grep -q "PANEL_LAUNCH is not set" "$T/nolaunch.out"'
# the slug is checked before it becomes a path, and a run folder is never reused
setup slugs; "$H/panel.sh" ../escape "$T/draft.md" > "$T/slugs.out" 2>&1; rc=$?
check slugs '[ $rc -eq 2 ] && grep -q "bad slug" "$T/slugs.out" && [ -z "$(ls -A "$PANEL_ROOT")" ] && [ ! -e "$T/slugs/escape-"* ]'
mkdir -p "$T/bin-date"; printf '#!/bin/bash\n[ "$1" = +%%Y%%m%%d-%%H%%M%%S ] && { echo 20260101-000000; exit; }; exec %s "$@"\n' "$(command -v date)" > "$T/bin-date/date"; chmod +x "$T/bin-date/date"
mkdir "$PANEL_ROOT/slugs-20260101-000000"; touch "$PANEL_ROOT/slugs-20260101-000000/stale"
PATH=$T/bin-date:$PATH STUB_VERDICTS=PUBLISH "$H/panel.sh" slugs "$T/draft.md" > "$T/slugs.out" 2>&1; rc=$?
check slugs '[ $rc -eq 2 ] && grep -q "already exists" "$T/slugs.out" && [ "$(ls -A "$PANEL_ROOT/slugs-20260101-000000")" = stale ]'

[ $fail -eq 0 ] && echo "pipeline: all checks passed" || exit 1
