# config.example.sh: copy, edit, and `source` it before running the panel scripts.
# Every machine-specific thing the pipeline needs is one of these variables.

# --- required -------------------------------------------------------------------------------
# The agent launcher: an executable called as  $PANEL_LAUNCH <prompt-file> <workdir>
# It must start ONE agent that reads <prompt-file>, may write only inside <workdir>, and is
# blind to every other workdir. Exit 0 = launched. See panel/README.md for the contract.
export PANEL_LAUNCH=/path/to/your-launcher
# Where panel runs are created (one folder per draft).
export PANEL_ROOT=$PWD/panel-runs
# The site worktree the publisher commits into, and the folder in it that holds posts.
export PANEL_SITE=/path/to/site-worktree
export PANEL_NOTES_SUBDIR=content/notes
# Where drafts routed to the owner (and records of published ones) are filed.
export PANEL_OUTBOX=/path/to/outbox
# The ONE GitHub account a push may go to (the owner wall). Anything else is refused.
export PANEL_OWNER=your-github-account

# --- optional -------------------------------------------------------------------------------
# A different launcher for the outside-practitioner lens (e.g. another model family).
# export PANEL_LAUNCH_PRACTITIONER=/path/to/other-launcher
# The prohibition grep, called as  $PANEL_GREP <file>  (exit 0 = clean).
# export PANEL_GREP="coleoid-grep --lists-dir /path/to/lists --private-list /path/outside/repo.yaml --project my-site --file"
# The secret scan, called as  $PANEL_SECRET_SCAN <file>  (exit 0 = clean).
# export PANEL_SECRET_SCAN="gitleaks dir --no-banner"
# Link check, called as  $PANEL_LINK_CHECK <file>. Default: every http(s) link must answer 2xx/3xx.
# "none" is the only way to skip it; the skip is printed and recorded in the site commit.
# export PANEL_LINK_CHECK=none
# Site build check, run inside $PANEL_SITE as  $PANEL_SITE_BUILD <slug>  (exit 0 = page built correctly).
# export PANEL_SITE_BUILD=/path/to/build-and-check.sh
# Public URL prefix of a post, used to confirm it went live:  ${PANEL_SITE_URL}<slug>/
# export PANEL_SITE_URL=https://example.org/notes/  PANEL_LIVE_TRIES=18 PANEL_LIVE_SECONDS=10
# PANEL_PUSH=0 commits locally and never pushes.
# export PANEL_PUSH=1
# Names used inside the prompts.
# export PANEL_OWNER_NAME="Alex Example"
# export PANEL_SYSTEM_NAME=Coleoid
# Where the evidence lens should look for primary records (one sentence, shown in its prompt).
# export PANEL_RECORDS_HINT="the repository's git history and the decision log in docs/decisions/"
# Commit identity for site commits.
# export PANEL_GIT_NAME=Coleoid PANEL_GIT_EMAIL=you@users.noreply.github.com
# Polling (seconds between checks, number of checks before a timeout).
# export PANEL_POLL_SECONDS=30 PANEL_WAIT_TRIES=180
