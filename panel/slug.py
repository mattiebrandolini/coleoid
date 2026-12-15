"""slug.py <post.md>: a URL slug from the post's title (at most 80 characters, no trailing stop word)."""
import re, sys
t = re.search(r'(?m)^title:\s*"?(.*?)"?\s*$', open(sys.argv[1]).read()).group(1)
s = re.sub(r'[^a-z0-9]+', '-', t.lower()).strip('-').split('-')
while len('-'.join(s)) > 80: s = s[:-1]
while s and s[-1] in ('a', 'an', 'the', 'to', 'of', 'and', 'or', 'in', 'on', 'for', 'with', 'at', 'by', 'from', 'its', 's'): s = s[:-1]
print('-'.join(s))
