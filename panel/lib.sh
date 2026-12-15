#!/bin/bash
# lib.sh: shared helpers for the evidence-panel scripts. Sourced, never run.
# Every machine-specific value is an environment variable (see config.example.sh).

PANEL_HOME=${PANEL_HOME:-$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)}
PROMPTS=$PANEL_HOME/prompts
PANEL_POLL_SECONDS=${PANEL_POLL_SECONDS:-30}
PANEL_WAIT_TRIES=${PANEL_WAIT_TRIES:-180}
PANEL_LAUNCH_RETRIES=${PANEL_LAUNCH_RETRIES:-6}
PANEL_RELAUNCHES=${PANEL_RELAUNCHES:-3}
PANEL_OWNER_NAME=${PANEL_OWNER_NAME:-the site owner}
PANEL_SYSTEM_NAME=${PANEL_SYSTEM_NAME:-Coleoid}
PANEL_GREP=${PANEL_GREP:-coleoid-grep --file}
DEFAULT_RECORDS_HINT="the project's own records: its git history, decision logs and run logs"
PANEL_RECORDS_HINT=${PANEL_RECORDS_HINT:-$DEFAULT_RECORDS_HINT}
# The fix loop is bounded: at most this many fix + fresh-check rounds, then it stops for the owner.
MAX_FIX_ROUNDS=3

die() { echo "$*" >&2; exit "${2:-1}"; }
need() { local v; for v in "$@"; do [ -n "${!v:-}" ] || die "panel: \$$v is not set (see config.example.sh)" 2; done; }

# verdict <CHECK.md>: the decision a check reached, read strictly. Only the LAST "Verdict:" line
# counts, and only an exact "Verdict: PUBLISH" is PUBLISH (a template line copied whole,
# "Verdict: PUBLISH | FIX FIRST ...", is not). A HOLD or an OWNER-YES on any later line wins.
verdict() {
  python3 - "$1" <<'PY'
import re, sys
try:
    lines = open(sys.argv[1], encoding="utf-8").read().splitlines()
except (OSError, UnicodeDecodeError):
    lines = None
at = [i for i, line in enumerate(lines or []) if line.startswith("Verdict:")]
if lines is None:
    out = "Verdict: (no readable CHECK.md)"
elif not at:
    out = "Verdict: (none)"
elif any(re.search(r"\b(?:HOLD|OWNER-YES)\b", line) for line in lines[at[-1] + 1:]):
    out = "Verdict: HOLD (a HOLD or OWNER-YES after the verdict line)"
else:
    v = lines[at[-1]].strip()
    out = "Verdict: PUBLISH" if v == "Verdict: PUBLISH" else v
print(out)
PY
}

# no_gate <review-note.md>: true only when the note has a Bucket: line and EVERY Bucket: line
# is NO-GATE (followed by its reason or nothing). Anything else is a referral to the owner.
NO_GATE_LINE='^Bucket: NO-GATE[[:space:]]*([,.;:(-]|$)'
no_gate() { grep -qE '^Bucket:' "$1" 2>/dev/null && ! grep -E '^Bucket:' "$1" | grep -qvE "$NO_GATE_LINE"; }

# render <template>...: concatenate prompt templates and fill the {{PLACEHOLDERS}}.
render() {
  python3 - "$@" <<'PY'
import os, sys
text = "".join(open(p, encoding="utf-8").read() for p in sys.argv[1:])
for key, env in (("OWNER_NAME", "PANEL_OWNER_NAME"), ("SYSTEM_NAME", "PANEL_SYSTEM_NAME"),
                 ("GREP_COMMAND", "PANEL_GREP"), ("RECORDS_HINT", "PANEL_RECORDS_HINT")):
    text = text.replace("{{" + key + "}}", os.environ.get(env, ""))
sys.stdout.write(text)
PY
}
export PANEL_OWNER_NAME PANEL_SYSTEM_NAME PANEL_GREP PANEL_RECORDS_HINT

# write_prompt <dir>: the one-line prompt every agent gets.
write_prompt() { printf 'Open %s/TASK.md and do exactly what it says. Your folder is %s. Write your output there before your turn ends.\n' "$1" "$1" > "$1/prompt.md"; }

# launch <dir> [launcher]: start one agent on <dir>/prompt.md with <dir> as its only working folder.
# The launcher is $PANEL_LAUNCH (or the one given), called as: <launcher> <prompt-file> <workdir>.
# Exit 0 means "launched" (the agent may still be running, or may already be done); anything else
# is retried. Optional convention: the launcher writes <workdir>/.agent-exit when the agent ends,
# so a run that ended without its output is relaunched (see wait_output).
launch() {
  local d=$1 launcher=${2:-$PANEL_LAUNCH} a
  rm -f "$d/.agent-exit"
  for a in $(seq 1 "$PANEL_LAUNCH_RETRIES"); do
    $launcher "$d/prompt.md" "$d" >> "$d/launch.log" 2>&1 && return 0
    echo "launch attempt $a failed for $d" >&2
    sleep $(( (RANDOM % 20 + 10) * (PANEL_POLL_SECONDS > 0) ))
  done
  die "LAUNCH FAILED: $d" 8
}

# wait_output <dir> <condition> [launcher]: poll until <condition> (a bash expression) holds.
# If the agent signalled it ended (<dir>/.agent-exit) and the output is still missing, relaunch,
# at most $PANEL_RELAUNCHES times.
wait_output() {
  local d=$1 cond=$2 launcher=${3:-$PANEL_LAUNCH} i tries=0
  for i in $(seq 1 "$PANEL_WAIT_TRIES"); do
    eval "$cond" && return 0
    if [ -e "$d/.agent-exit" ]; then
      sleep "$PANEL_POLL_SECONDS"; eval "$cond" && return 0
      tries=$((tries + 1)); [ $tries -gt "$PANEL_RELAUNCHES" ] && die "AGENT FAILED ${PANEL_RELAUNCHES}x without output: $d" 8
      echo "agent on $d ended without output; relaunch $tries" >&2; launch "$d" "$launcher"
    fi
    sleep "$PANEL_POLL_SECONDS"
  done
  die "TIMEOUT waiting for: $cond" 7
}

# practitioner_report <panel-dir>: the practitioner's REPORT.md, from its folder or, when that
# folder is a git repository the agent committed to, from the newest commit that holds it.
practitioner_report() {
  local d=$1/practitioner c
  if [ -s "$d/REPORT.md" ]; then cat "$d/REPORT.md"; return 0; fi
  [ -d "$d/.git" ] || return 1
  c=$(git -C "$d" log --all --format=%H -- REPORT.md 2>/dev/null | head -1)
  [ -n "$c" ] && git -C "$d" show "$c:REPORT.md"
}
