#!/usr/bin/env python3
"""dropdefs.py FILE NAME...: remove top-level definitions (functions, structs, classes)
named NAME from FILE in place, with comment/blank lines right above them.
A definition starts on an unindented line naming NAME as a function (`NAME(`) or as
`struct NAME`/`class NAME`, and ends at its matching closing brace (and `;`)."""
import re, sys
path, names = sys.argv[1], sys.argv[2:]
lines = open(path, encoding='utf-8', errors='surrogateescape').read().split('\n')
def find(name):
    rx = re.compile(r'^(?:struct|class)\s+' + re.escape(name) + r'\b|^[A-Za-z_][\w:<>\*&\s,]*?\b' + re.escape(name) + r'\s*\(')
    for i, l in enumerate(lines):
        if rx.match(l) and not l.rstrip().endswith(';'):
            return i
    return None
removed = []
for name in names:
    i = find(name)
    if i is None:
        print('not found', name); continue
    depth, j, opened = 0, i, False
    while j < len(lines):
        code = re.sub(r'//.*', '', re.sub(r'"(\\.|[^"\\])*"', '""', lines[j]))
        for ch in code:
            if ch == '{': depth += 1; opened = True
            elif ch == '}': depth -= 1
        if opened and depth == 0: break
        j += 1
    start = i
    while start > 0 and (lines[start-1].strip() == '' or lines[start-1].lstrip().startswith('//')):
        start -= 1
    del lines[start + (1 if start > 0 and lines[start].strip() == '' else 0): j + 1]
    removed.append(f'{name}({i+1}-{j+1})')
open(path, 'w', encoding='utf-8', errors='surrogateescape').write('\n'.join(lines))
print('removed', ' '.join(removed))
