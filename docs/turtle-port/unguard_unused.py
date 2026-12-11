#!/usr/bin/env python3
"""unguard_unused.py FILE [--dry]: undo guardlambdas.py's guid lookups whose
variable the lambda body never uses (the capture was unused in Tortoise too):
drops the `XGuid = ...` capture, the lookup line and X from the `if (!X ...)` check."""
import re, sys
path = sys.argv[1]; dry = '--dry' in sys.argv
s = open(path, encoding='utf-8', errors='surrogateescape').read()
lookup = re.compile(r'\n([ \t]*)(?:Player|Creature|GameObject|Unit)\* (\w+) = (\w+)->GetMap\(\)->Get\w+\(\2Guid\);')
count = 0
while True:
    changed = False
    for m in lookup.finditer(s):
        name = m.group(2)
        # the lambda body: from the lookup to the closing brace of the enclosing block
        start = s.rfind('{', 0, m.start())
        depth, j = 0, start
        while True:
            c = s[j]
            if c == '{': depth += 1
            elif c == '}':
                depth -= 1
                if depth == 0: break
            j += 1
        body = s[m.end():j]
        cond = re.search(r'\n[ \t]*if \(([^)]*)\)\n[ \t]*return;', body)
        rest = body[cond.end():] if cond else body
        if re.search(r'\b' + re.escape(name) + r'\b', rest):
            continue
        # capture list just before the body
        cap_end = s.rfind(']', 0, start)
        cap_start = s.rfind('[', 0, cap_end)
        caps = [c.strip() for c in s[cap_start + 1:cap_end].split(',')]
        caps = [c for c in caps if not c.startswith(name + 'Guid =')]
        # condition
        new_body = body
        if cond:
            terms = [t.strip() for t in cond.group(1).split('||') if t.strip() != '!' + name]
            if terms:
                new_body = body[:cond.start()] + cond.group(0).replace(cond.group(1), ' || '.join(terms)) + body[cond.end():]
            else:
                new_body = body[:cond.start()] + body[cond.end():]
        s = s[:cap_start] + '[' + ', '.join(caps) + ']' + s[cap_end + 1:m.start()] + new_body + s[j:] if False else \
            s[:cap_start] + '[' + ', '.join(caps) + ']' + s[cap_end + 1:m.start()] + new_body + s[j:]
        count += 1; changed = True
        break
    if not changed: break
if not dry:
    open(path, 'w', encoding='utf-8', errors='surrogateescape').write(s)
print('unguarded', count)
