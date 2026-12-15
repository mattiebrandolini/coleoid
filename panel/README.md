# Evidence-panel pipeline

Bash scripts and prompt templates that take one draft to publication through blind review. The scripts are machine-neutral: every place that touched one machine is an environment variable or a hook.

```
panel.sh <slug> <draft.md> [sources-dir]
  ├─ evidence/      lens-evidence.md       claim-by-claim against the primary record
  ├─ privacy/       lens-privacy.md        private details + the release bucket (NO-GATE | OWNER-YES)
  └─ practitioner/  lens-practitioner.md   an outside engineer, this folder only
tail.sh       waits for the three REPORT.md files (relaunches a lens that ended without one, ≤3 times)
stage.sh revise   → revise/draft-final.md + revise/review-note.md
stage.sh check    → check/CHECK.md   Verdict: PUBLISH | FIX FIRST | HOLD
  PUBLISH    → publish.sh
  FIX FIRST  → fixloop.sh: ≤3 rounds of (fix agent → a FRESH checker)
  HOLD/other → stop for the owner
publish.sh    the floor: refuses unless the verdict is PUBLISH; routes a non-NO-GATE bucket to the owner;
              grep + secret scan + link check (+ site build) → commit → owner-guard.sh → push
owner-guard.sh <remote|worktree|owner/repo>   exit 0 only for github.com/$PANEL_OWNER
matrix.sh     one status line per run under $PANEL_ROOT
```

## Rules the scripts enforce

- **Blind lenses.** Each lens has its own folder holding the draft, the sources and its TASK.md, and nothing else. Its prompt forbids looking for the others. The practitioner and privacy lenses may not open anything outside their folder. The evidence lens may read the primary records read-only, as described by `$PANEL_RECORDS_HINT`. Your launcher should make that folder the agent's only writable location.
- **Fresh checkers.** Each check runs in a new folder with a new agent. A later checker sees the earlier check's report only so it can confirm that the required fixes were made.
- **At most 3 fix rounds** (`MAX_FIX_ROUNDS` in `lib.sh`). If the verdict is still `FIX FIRST` after the third round, the loop stops for the owner.
- **Run folders.** The slug is checked (lowercase letters, digits and `-`) before it becomes part of a path, and each run gets a new folder: `panel.sh` refuses if `<slug>-<timestamp>/` already exists. A failed copy of the draft or the sources stops the run, as does a failed copy of a fix round's inputs.
- **Publish only on `PUBLISH`.** `publish.sh` exits 3 for any other verdict. Only the LAST `Verdict:` line of `CHECK.md` counts, and only when it is exactly `Verdict: PUBLISH`; a copied template line (`Verdict: PUBLISH | FIX FIRST ...`) is not. A `HOLD` or `OWNER-YES` on any line after it wins. There is no override that publishes anyway.
- **Routed-to-owner bucket.** A review note is published only if it has a `Bucket:` line and every `Bucket:` line is `NO-GATE` (followed by its reason). Anything else is never published. Neither is any panel folder holding a `FORCE-OWNER-YES` file, even an empty one. The post, the note, the reports and the final check are filed in `$PANEL_OUTBOX/waiting-for-you/<slug>/` with a `WHY-THIS-WAITS.md`. An "Owner's note" section that has content also blocks publishing, because the content is the owner's own voice.
- **The owner wall.** The site worktree's `origin` must have exactly one push URL (`git push origin` pushes to every one), and it must be `github.com/$PANEL_OWNER/...`, with the owner matched exactly and case-sensitively. The publisher pushes through `origin` only while it still resolves to that one URL. Otherwise the commit stays local and the script exits 7. An unset or malformed `$PANEL_OWNER` refuses every push. Every refusal is logged, with any credentials in a URL blanked.
- **Git scope.** The site commit holds only the post (`git commit -- <file>`), whatever else is staged. If the script stops before that commit, the post is unstaged and deleted. An outbox commit holds only that piece's folder (or `INDEX.md`).
- **Markers.** `COMMITTED` in the panel folder means the site commit exists. `PUBLISHED` is written only after the push succeeded. A fetch, rebase or push failure aborts the rebase, prints a `REFUSE` line and exits 7, with the commit local and no `PUBLISHED`; a later run on that folder refuses (exit 9), so push that commit by hand. A pushed post that never answers 200 at `$PANEL_SITE_URL` exits 6 and is not added to `INDEX.md`.

## The launcher contract (`$PANEL_LAUNCH`)

```
$PANEL_LAUNCH <prompt-file> <workdir>
```

The launcher must:

- **start one agent.** The agent's whole instruction is the prompt file: "Open <workdir>/TASK.md and do exactly what it says…".
- **confine it.** Give the agent `<workdir>` as its only writable folder. It must not be able to see the other lenses' folders.
- **exit 0 once the agent is launched.** It may return straight away (the agent runs in the background) or when the agent finishes. Any non-zero exit is retried, `$PANEL_LAUNCH_RETRIES` times.
- **optionally, write `<workdir>/.agent-exit` when the agent ends.** Then a run that ended without its output is relaunched, at most `$PANEL_RELAUNCHES` times. With `PANEL_EXIT_MARKER=1`, the reviser's and the fixer's files are read only after the marker exists, so a half-written file is never picked up.

`$PANEL_LAUNCH_PRACTITIONER`, if set, launches the practitioner lens instead. Use it to run that lens on a different model family. If the practitioner's folder is a git repository, its report may also be committed there instead of written to the folder.

`tests/stub-agent.sh` is a fake launcher that writes canned output. `tests/test-pipeline.sh` uses it to run every path. Its push scenarios fetch from a local bare repository and replace only `git push` with a logging stub, so nothing leaves the machine.

## Environment

| Variable | Required | Meaning |
|---|---|---|
| `PANEL_LAUNCH` | yes | The agent launcher (see the contract above). |
| `PANEL_ROOT` | yes | Where each panel run gets its folder (`<slug>-<timestamp>/`). |
| `PANEL_SITE` | publish | The site's git worktree. The post is committed here. |
| `PANEL_OUTBOX` | publish | Where routed-to-owner drafts and records of published posts are filed. It is committed to if it is a git worktree. |
| `PANEL_OWNER` | push | The one GitHub account a push may go to. |
| `PANEL_NOTES_SUBDIR` | no | The folder in the site that holds posts. Default: `content/notes`. |
| `PANEL_LAUNCH_PRACTITIONER` | no | A separate launcher for the practitioner lens. |
| `PANEL_GREP` | no | The prohibition grep, called as `$PANEL_GREP <file>`. Default: `coleoid-grep --file`. Exit 0 must mean clean. The prompts tell the reviser and the fixer to run it too. |
| `PANEL_SECRET_SCAN` | no | Called as `$PANEL_SECRET_SCAN <file>`. Default: `gitleaks dir --no-banner`. |
| `PANEL_LINK_CHECK` | no | Called as `$PANEL_LINK_CHECK <file>`; it must exit 0. Default: every http(s) link must answer 2xx or 3xx (uses the network), and a post whose links cannot be extracted is refused. `none` is the only way to skip the check; the skip is printed and recorded in the site commit's message. |
| `PANEL_SITE_BUILD` | no | Run inside `$PANEL_SITE` as `$PANEL_SITE_BUILD <slug>`. It must exit 0, for example after building the site and checking the page. |
| `PANEL_SITE_URL` | no | The public URL prefix of posts. After a push, the publisher waits for `<prefix><slug>/` to answer 200 and only then adds a line to `$PANEL_OUTBOX/INDEX.md`. |
| `PANEL_LIVE_TRIES`, `PANEL_LIVE_SECONDS` | no | How often, and how many seconds apart, the publisher checks that a pushed post is live. Defaults: 18 and 10. |
| `PANEL_PUSH` | no | `0` commits locally and never pushes. Default: `1`. |
| `PANEL_OWNER_NAME`, `PANEL_SYSTEM_NAME` | no | Names used in the prompts. Defaults: "the site owner", "Coleoid". |
| `PANEL_RECORDS_HINT` | no | One sentence telling the evidence lens, reviser and checkers where the primary records are. |
| `PANEL_OWNER_NOTE_HEADING` | no | The heading of the owner's-note section. Default: `## Owner's note`. |
| `PANEL_GIT_NAME`, `PANEL_GIT_EMAIL` | no | The commit identity for site commits. |
| `PANEL_POLL_SECONDS`, `PANEL_WAIT_TRIES` | no | Polling interval and the number of polls before a timeout. Defaults: 30 and 180. |
| `PANEL_LAUNCH_RETRIES`, `PANEL_RELAUNCHES` | no | Launch retries (default 6) and relaunches after a run with no output (default 3). |
| `PANEL_EXIT_MARKER` | no | `1` if your launcher writes `.agent-exit`. |
| `PANEL_OWNER_GUARD_LOG` | no | The refusal log. Default: `$XDG_STATE_HOME/coleoid-panel/owner-guard.log`. |
| `PANEL_LOCK` | no | The lock file that keeps to one publisher at a time. Default: `$PANEL_ROOT/.publish.lock`. |

## Prompts

`prompts/` holds the lens prompts and task templates. `{{OWNER_NAME}}`, `{{SYSTEM_NAME}}`, `{{GREP_COMMAND}}` and `{{RECORDS_HINT}}` are filled in from the variables above when a folder is prepared.

`task-check-condition.md` is not wired into the scripts. Use it when the owner has said yes on a condition ("publish it with X generalized"). Put the condition, verbatim, in `condition.md` next to the revised post, and put the earlier, checked version in `previous/`.
