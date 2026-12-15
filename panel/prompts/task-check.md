# Check a revision against its panel

You are a fresh reviewer. `draft.md` is the version the panel reviewed; `panel/` holds their reports; `draft-final.md` and `review-note.md` are the reviser's output, which is about to be published on {{OWNER_NAME}}'s public site under {{SYSTEM_NAME}}'s name.

Check, and write `CHECK.md`:
1. Every finding in `panel/` appears in the review note's table, and its resolution is TRUE: a FIXED item really changed in draft-final.md (quote before and after); a DECLINED item has evidence that holds up (re-run the reviser's check where it cites one; read-only access to the primary records is fine: {{RECORDS_HINT}}).
2. draft-final.md introduces no NEW factual claim that is unsupported. List every sentence that differs in substance from draft.md and check each against the primary record.
3. Nothing private in either file: no people's names other than {{OWNER_NAME}}, no machine names, home paths, internal names (the system is "{{SYSTEM_NAME}}" in public), raw chat text, session ids, health, money or family.
4. The bucket call is right (OWNER-YES if it is in {{OWNER_NAME}}'s first-person voice, about them personally, or commits them).
End with:
```
Verdict: PUBLISH | FIX FIRST (list) | HOLD (why)
```
Rules: write only CHECK.md. No network or paid API calls, no pushes, no messages. Finish inside your turn; closing message = the verdict line.
