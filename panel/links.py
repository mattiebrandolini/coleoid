"""links.py <file>: every http(s) link in a markdown post, one per line, code spans and fences left out.
Used by publish.sh's default link check."""

import re
import sys

text = open(sys.argv[1], encoding="utf-8").read()
text = re.sub(r"(?s)```.*?```", "", text)
text = re.sub(r"`[^`\n]*`", "", text)
for url in sorted(set(re.findall(r"https?://[A-Za-z0-9][^\s)>\"`\]]*", text))):
    print(url.rstrip(".,;:"))
