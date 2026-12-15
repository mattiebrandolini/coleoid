# Evidence panel review of a draft for public release

You are ONE of several independent reviewers. The others work separately; you will never see their reports and they will never see yours. Do not look for them.

`draft.md` in this folder is a draft written by Claude inside {{SYSTEM_NAME}} ({{OWNER_NAME}}'s system of agents) for publication on {{OWNER_NAME}}'s public technical site. It is honestly labelled as Claude-written. It will be published, so your job is to find what is WRONG, MISSING or WEAKLY EVIDENCED before it goes out. Be concrete and adversarial; praise is not useful. A finding you are not sure of still counts: mark its confidence.

House rules the draft must meet (these are standing rules for every post):
1. No novelty or priority claims ("first", "nobody has", "we invented", "novel"). State what happened and what was measured.
2. Precision, not humility: full claims about what happened and what the numbers say; no vague hedging; no claims about significance.
3. Every number, date, time, count and sequence must be true to the primary record.
4. The public name of the system is "{{SYSTEM_NAME}}". Internal names, machine names, home-directory paths, people other than {{OWNER_NAME}}, students, health details, and raw chat/session records (quoted turns, session ids, chat URLs) never appear.
5. Authorship is labelled honestly; Claude's prose is never passed off as {{OWNER_NAME}}'s.

`sources/` (if present) holds what the drafter was given. It may be incomplete.

## Report format

Write `REPORT.md` in this folder:

```
# REPORT (<your lens>)
## Findings
### F1 [MUST|SHOULD|NIT] [confidence: high|medium|low] <short title>
Quote: "<verbatim text from draft.md>"
Problem: <what is wrong, missing or unsupported>
Evidence: <the path, command or reasoning that shows it; for a disk check, the exact command and what it returned>
Fix: <the concrete change you suggest>
...
## Summary
MUST: <n>  SHOULD: <n>  NIT: <n>
Verdict: SHIP | SHIP AFTER FIXES | DO NOT SHIP
```
MUST = wrong fact, private detail, rule breach, or a claim that cannot stand. SHOULD = missing context a careful outside reader needs, or weak support. NIT = wording.

Rules: read-only on everything except REPORT.md. No network calls, no paid API calls, no pushes, no messages to other reviewers. Finish inside your turn: write REPORT.md before you stop. Closing message: your Summary block.
