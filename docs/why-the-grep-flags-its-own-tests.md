# Why the prohibition grep flags its own tests

This repo is checked before publishing by the same prohibition grep it contains. The grep fails closed: it refuses text that looks like it could hide a private detail. That includes encoded or invisible characters, layered escapes, malformed numeric references, look-alike escape characters, and anything shaped like an email address or a long ID number.

The grep's own source and tests have to contain exactly those things. A test that proves the grep catches layered percent-encoding has to contain a layered percent-encoded string. A test of the email rule has to contain an email-shaped string. So those files can never pass the grep they test.

Instead of exempting whole files, every such hit is pinned in [`GREP-SELF-HITS.json`](../GREP-SELF-HITS.json):
- the file, the line number, the SHA-256 of that line's exact text, and the rule that fired;
- only six rules may appear: the four escape and encoding rules (`encoded-invisible`, `layered-encoding`, `malformed-numeric-reference`, `lookalike-escape-character`) and the two generic shape rules (`identity-email-any`, `students-id-number`).

The pre-publish check passes only if the grep's hits match that list exactly. A new hit, a changed line, or a hit from any other rule (a name, a path, an internal name, health or student wording) fails it. Before the first publish, independent reviewers opened every pinned hit: two of them read the original set, and a third read every hit that was added or changed after their fixes. The email-shaped strings are of four kinds: addresses at reserved example domains (`example.org` and names under `.test`, one of them percent-encoded); `git@github.com`, GitHub's SSH transport user, in the owner guard's tests; a commented commit-identity placeholder (`you@users.noreply.github.com`) in `panel/config.example.sh`; and a made-up credential inside a remote URL in the owner guard's tests, which checks that credentials are blanked before anything is printed or logged. None is a person's address. All the numbers are invented.
