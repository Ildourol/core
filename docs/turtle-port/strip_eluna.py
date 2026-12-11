#!/usr/bin/env python3
"""Remove TortoiseWoW's Eluna code from C++ text (the fork does not build Eluna).

`#ifdef ENABLE_ELUNA ... [#else ...] #endif` keeps only the #else part;
`#ifndef ENABLE_ELUNA ... [#else ...] #endif` keeps only the first part.
Nested conditionals inside are copied as they are. Reads FILE (or stdin),
writes stdout; with -i, rewrites FILE in place."""
import re, sys

def strip(text):
    out, stack = [], []   # stack of [kind, keep_now] for conditionals; kind 'eluna' or 'other'
    for line in text.splitlines(keepends=True):
        s = line.strip()
        m = re.match(r'#\s*(ifdef|ifndef|if|else|elif|endif)\b\s*(.*)', s)
        keeping = all(k for _, k in stack)
        if m:
            d, arg = m.group(1), m.group(2).strip()
            if d in ('ifdef', 'ifndef') and arg == 'ENABLE_ELUNA':
                stack.append(['eluna', d == 'ifndef'])
                continue
            if d in ('if', 'ifdef', 'ifndef'):
                stack.append(['other', True])
            elif d in ('else', 'elif') and stack and stack[-1][0] == 'eluna':
                stack[-1][1] = not stack[-1][1]
                continue
            elif d == 'endif' and stack:
                kind, _ = stack.pop()
                if kind == 'eluna':
                    continue
        if keeping:
            out.append(line)
    if stack:
        raise SystemExit('unbalanced conditionals')
    return ''.join(out)

if __name__ == '__main__':
    args = [a for a in sys.argv[1:] if a != '-i']
    text = open(args[0]).read() if args else sys.stdin.read()
    res = strip(text)
    if '-i' in sys.argv:
        open(args[0], 'w').write(res)
    else:
        sys.stdout.write(res)
