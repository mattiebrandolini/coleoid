#!/bin/bash
# owner-guard.sh <target>: the publishing-path wall.
# <target> is a git remote URL, a local git worktree (its origin PUSH urls are checked: there must be
# exactly one, because `git push origin` pushes to every one of them), or owner/repo.
# Exits 0 ONLY when the GitHub owner is exactly $PANEL_OWNER (case-sensitive). Anything else (any
# other owner, a look-alike host, a non-GitHub host, an unparseable target, no $PANEL_OWNER at all)
# is refused loudly on stderr, logged, and exits 7. publish.sh runs it before every push.
set -uo pipefail
ALLOWED=${PANEL_OWNER:-}
LOG=${PANEL_OWNER_GUARD_LOG:-${XDG_STATE_HOME:-$HOME/.local/state}/coleoid-panel/owner-guard.log}
T=${1:-}
# A remote URL can carry credentials (https://user:password@host/...): never print or log them.
redact() { sed -E 's#(https?://)[^/@]+@#\1<credentials>@#g'; }
refuse() { local why target
  why=$(printf '%s' "$1" | redact); target=$(printf '%s' "${T:-<empty>}" | redact)
  echo "REFUSE (owner guard): $why  [target: $target]. Publishing goes ONLY to github.com/${ALLOWED:-<unset>}." >&2
  mkdir -p "$(dirname "$LOG")"
  printf '%s REFUSE %s target=%s caller=%s\n' "$(date -Is)" "$why" "$target" "${PANEL_CALLER:-$(ps -o args= -p $PPID 2>/dev/null | cut -c1-120)}" >> "$LOG"
  exit 7; }
[ -n "$ALLOWED" ] || refuse "PANEL_OWNER is not set"
[[ "$ALLOWED" =~ ^[A-Za-z0-9-]+$ ]] || refuse "PANEL_OWNER is not a GitHub account name"
[ -n "$T" ] || refuse "no target given"
URL=$T
if [ -d "$T" ]; then
  URL=$(git -C "$T" remote get-url --push --all origin 2>/dev/null) || refuse "no origin remote in $T"
  # count from git's raw output: $(...) would strip a trailing empty entry
  git -C "$T" remote get-url --push --all origin 2>/dev/null | grep -q '^[[:space:]]*$' && refuse "origin has an empty push URL entry"
  N=$(git -C "$T" remote get-url --push --all origin 2>/dev/null | wc -l)
  [ "$N" -eq 1 ] || refuse "origin has $N push URLs; exactly one is allowed"
fi
OWNER=$(python3 - "$URL" <<'PY'
import re, sys
u = sys.argv[1].strip()
m = (re.fullmatch(r'(?:https?://(?:[^@/]+@)?|ssh://git@|git@)github\.com[:/]([^/]+)/[^/]+?(?:\.git)?/?', u)
     or re.fullmatch(r'([A-Za-z0-9-]+)/[A-Za-z0-9._-]+', u))
print(m.group(1) if m else '')
PY
)
[ -n "$OWNER" ] || refuse "cannot read a GitHub owner from '$URL'"
[ "$OWNER" = "$ALLOWED" ] || refuse "owner is '$OWNER', not $ALLOWED"
echo "owner ok: $OWNER"
