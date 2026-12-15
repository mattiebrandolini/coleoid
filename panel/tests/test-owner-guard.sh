#!/bin/bash
# Pins the publishing-path owner wall (owner-guard.sh). Run: bash panel/tests/test-owner-guard.sh
cd "$(dirname "$0")/.."; G=./owner-guard.sh; fail=0
export PANEL_OWNER_GUARD_LOG=$(mktemp) PANEL_OWNER=alex-example
ok(){ $G "$1" >/dev/null 2>&1 || { echo "FAIL: should allow $1"; fail=1; }; }
no(){ $G "$1" >/dev/null 2>&1; [ $? -eq 7 ] || { echo "FAIL: should refuse $1"; fail=1; }; }
ok https://github.com/alex-example/site.git
ok git@github.com:alex-example/tools.git
ok ssh://git@github.com/alex-example/tools
ok alex-example/tools
no https://github.com/example-org/site.git
no git@github.com:example-org/tools.git
no example-org/tools
no Alex-Example/tools          # case-sensitive
no https://github.com/someone-else/tools
no https://gitlab.com/alex-example/tools
no https://github.com/alex-example.evil.example/x
no https://github.com.evil.example/alex-example/x
no ""
no /nonexistent-dir
# a worktree: its PUSH url is what counts
W=$(mktemp -d); git -C "$W" init -q; git -C "$W" remote add origin https://github.com/alex-example/x.git
ok "$W"
git -C "$W" remote set-url --push origin https://github.com/example-org/x.git; no "$W"
# every push URL counts: `git push origin` pushes to all of them, so exactly one is allowed
git -C "$W" remote set-url --push origin https://github.com/alex-example/x.git; ok "$W"
git -C "$W" remote set-url --add --push origin https://github.com/example-org/x.git; no "$W"
git -C "$W" remote set-url --delete --push origin example-org
git -C "$W" remote set-url --add --push origin https://github.com/alex-example/y.git; no "$W"
grep -q "REFUSE origin has 2 push URLs; exactly one is allowed" "$PANEL_OWNER_GUARD_LOG" || { echo "FAIL: two push URLs not refused as such"; fail=1; }
# two fetch URLs and no push URL: git pushes to both, so that refuses too
git -C "$W" config --unset-all remote.origin.pushurl; ok "$W"
git -C "$W" remote set-url --add origin https://github.com/example-org/x.git; no "$W"
# a pushInsteadOf rewrite is what git really pushes to, and is what the guard reads
git -C "$W" remote set-url --delete origin example-org; ok "$W"
git -C "$W" config url./tmp/elsewhere.git.pushInsteadOf https://github.com/alex-example/x.git; no "$W"
rm -rf "$W"
# a URL's credentials are never echoed or logged
SECRET=zzsecret""passqq   # split, so no scanner reads this line as a real credential
$G "https://someone:$SECRET@github.com/example-org/x.git" 2>"$PANEL_OWNER_GUARD_LOG.err" >/dev/null
! grep -q "$SECRET" "$PANEL_OWNER_GUARD_LOG" "$PANEL_OWNER_GUARD_LOG.err" || { echo "FAIL: a URL's credentials were logged"; fail=1; }
grep -q "<credentials>@github.com" "$PANEL_OWNER_GUARD_LOG.err" || { echo "FAIL: the credentials test did not run"; fail=1; }
rm -f "$PANEL_OWNER_GUARD_LOG.err"
grep -q "REFUSE owner is .example-org." "$PANEL_OWNER_GUARD_LOG" || { echo "FAIL: refusal not logged"; fail=1; }
# no owner configured: everything is refused
PANEL_OWNER= $G alex-example/tools >/dev/null 2>&1; [ $? -eq 7 ] || { echo "FAIL: an unset PANEL_OWNER must refuse"; fail=1; }
PANEL_OWNER='alex-example|x' $G alex-example/tools >/dev/null 2>&1; [ $? -eq 7 ] || { echo "FAIL: a malformed PANEL_OWNER must refuse"; fail=1; }
# structural pin: the publisher's push goes through the guard first
python3 - <<'PY' || fail=1
s = open('publish.sh').read()
g = s.find('owner-guard.sh" "$S"'); u = s.find('get-url --push --all origin', g); p = s.find('push -q origin')
assert 0 <= g < p, 'FAIL: publish.sh pushes without the owner guard before it'
assert g < u < p and s.count('push -q') == 1, 'FAIL: publish.sh must re-check the one approved push URL, and push once'
PY
rm -f "$PANEL_OWNER_GUARD_LOG"
[ $fail -eq 0 ] && echo "owner guard: all checks passed" || exit 1
