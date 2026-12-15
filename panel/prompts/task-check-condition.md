# Check a revised post against the owner's publishing condition

You are a fresh reviewer. `previous/draft-final.md` and `previous/review-note.md` are a post and its public review record. Both passed the evidence checks (`previous/CHECK.md` is the last one). `draft-final.md` and `review-note.md` here are a REVISED version, changed to meet a condition {{OWNER_NAME}} set for publishing; it is about to be published on {{OWNER_NAME}}'s public site under {{SYSTEM_NAME}}'s name. The review note is published too.

`condition.md` holds {{OWNER_NAME}}'s condition verbatim, and the terms it is about.

Check, and write `CHECK.md`:
1. CONDITION: quote every line in either file that touches the subject of the condition (the terms condition.md lists). FAIL if any of them says or implies what the condition says must not be said.
2. HONESTY: diff previous/draft-final.md against draft-final.md. For every sentence that changed in substance, say whether it is still TRUE against the primary record (read-only: {{RECORDS_HINT}}). previous/CHECK.md lists which records were used. Flag anything now false or misleading. Is the story still coherent: what happened, why it failed, how it was recovered, and what the post's lesson rests on? Is everything the condition said to keep still there? If the honest story no longer holds together, the verdict is HOLD.
3. No NEW factual claim is unsupported.
4. Nothing private in either file: no names except {{OWNER_NAME}}, no machine names, home paths, internal names (the system is "{{SYSTEM_NAME}}" in public), raw chat text, session ids, health, money or family. No internal role words. The review note must not quote removed wording.
5. The byline line and the note's "Written by" line credit {{SYSTEM_NAME}} and disclose that Claude generated the prose. The bucket line is NO-GATE and cites the owner's conditional yes.
End with:
```
Verdict: PUBLISH | FIX FIRST (list) | HOLD (why)
```
Rules: write only CHECK.md. No network, no paid API calls, no pushes, no messages. Finish inside your turn. Closing message: the verdict line.
