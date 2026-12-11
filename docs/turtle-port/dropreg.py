#!/usr/bin/env python3
"""dropreg.py FILE NAME...: remove the `newscript = new Script; ... Name = "NAME"; ... RegisterSelf();`
blocks of the given script names from FILE (in place); prints what it removed."""
import re, sys
path, names = sys.argv[1], set(sys.argv[2:])
s = open(path, encoding='utf-8', errors='surrogateescape').read()
pat = re.compile(r'\n[ \t]*(\w+)\s*=\s*new Script;\s*\n(?:(?!\n[ \t]*\w+\s*=\s*new Script;).)*?\1->Name\s*=\s*"([^"]+)";.*?\1->RegisterSelf\([^)]*\);[^\n]*', re.S)
out, removed = [], []
pos = 0
for m in pat.finditer(s):
    if m.group(2) in names:
        out.append(s[pos:m.start()]); pos = m.end(); removed.append(m.group(2))
out.append(s[pos:])
open(path, 'w', encoding='utf-8', errors='surrogateescape').write(''.join(out))
print('removed', len(removed), sorted(removed))
missing = names - set(removed)
if missing: print('NOT FOUND', sorted(missing))
