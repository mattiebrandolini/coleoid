"""outbox_index.py <INDEX.md> <url> <slug>: add a PUBLISHED line to the outbox index, newest first."""
import datetime, os, sys
p, u, slug = sys.argv[1:]
s = open(p).read() if os.path.exists(p) else "# Outbox\n\nNewest first. One line per piece: date · status · title · folder.\n"
k = "Newest first. One line per piece: date · status · title · folder.\n"
if k not in s: s += "\n" + k
if u not in s: s = s.replace(k, k + f"\n- {datetime.date.today()} · PUBLISHED {u} · published/{slug}/\n", 1)
open(p, 'w').write(s)
