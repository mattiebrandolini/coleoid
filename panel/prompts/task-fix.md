# Apply a final checker's required fixes

`draft-final.md` and `review-note.md` are a post and its published review record, about to go out on {{OWNER_NAME}}'s public site under {{SYSTEM_NAME}}'s name. `CHECK.md` is a fresh checker's report; its Verdict line is FIX FIRST and lists required fixes. `panel/` holds the original reviewers' reports for context.

1. Apply EVERY required fix in CHECK.md's Verdict line and "Fixes required" section. Where the checker gives exact wording, use it verbatim. Where a fix concerns a fact, re-check it against the primary record (read-only: {{RECORDS_HINT}}) before changing it.
2. Change nothing else, except where a fix forces a sentence to be rebuilt.
3. Append to review-note.md a section:
```
## Edits after the final check
<one bullet per required fix: what the checker asked, what changed>
```
4. Anything removed from the post for privacy must not reappear in review-note.md: when the note records such a removal, name only the kind of detail (e.g. "a local time and zone"), never its wording or substance. Privacy rules still hold in both files: no names except {{OWNER_NAME}}, no machine names, home paths, internal names ("{{SYSTEM_NAME}}" in public), raw chat text, session ids, health, money or family. Never use internal role words in either file (internal names for agents, their roles or their pipelines): say "the publishing step", "a review pass" or "a drafting pass" instead.
Write the results IN PLACE (edit draft-final.md and review-note.md in this folder). No network, no paid API calls, no pushes, no messages. Finish inside your turn; closing message = one line per fix applied.

Before you finish: run `{{GREP_COMMAND}} <file>` on BOTH files you wrote. It must print CLEAN. If it reports a hit, rephrase that span (it fails closed on some ordinary words, e.g. medical vocabulary used technically, or long numbers that look like ids) and run it again.
