#!/usr/bin/env python3
"""Place TortoiseWoW's module hook calls (`ScriptRegistry<...>::ForEach...`) into
the fork's copy of a core file.

Usage (from the fork): hookport.py TORTOISE_REPO REF TORTOISE_PATH [FORK_PATH] [--dry]

For every statement of the Tortoise file that calls ScriptRegistry (with the
comment lines right above it, Eluna code removed), the context lines around it
in Tortoise (with all hook statements taken out) are looked up in the fork's
file: the last 3, 2 or 1 non-blank lines before the statement, or else the next
3, 2 or 1 after it, compared without indentation, must occur exactly once. The
statement goes there, re-indented to the indentation of the anchor. Statements
already in the fork file are skipped. Adds `#include "ScriptObjects.h"` after
the first `#include` block line that exists in both files when missing.
Prints one line per statement: placed (with the anchor used) or FAILED;
FAILED ones must be placed by hand. Review the result as a diff."""
import os, re, subprocess, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from strip_eluna import strip

args = [a for a in sys.argv[1:] if not a.startswith('--')]
dry = '--dry' in sys.argv
repo, ref, tpath = args[:3]
fpath = args[3] if len(args) > 3 else tpath

ttext = strip(subprocess.run(['git', '-C', repo, 'show', f'{ref}:{tpath}'],
                             capture_output=True, text=True, check=True).stdout)
tl = ttext.splitlines()
raw = open(fpath, encoding='utf-8', errors='surrogateescape', newline='').read()
nl = '\r\n' if '\r\n' in raw else '\n'
fl = raw.splitlines()


def statement_end(lines, start):
    """Index of the last line of the statement starting at `start`."""
    depth, seen_if = 0, lines[start].lstrip().startswith(('if ', 'if(', 'else if'))
    i = start
    closed_cond = False
    while i < len(lines):
        code = re.sub(r'//.*', '', lines[i])
        code = re.sub(r'"(\\.|[^"\\])*"', '""', code)
        for ch in code:
            if ch in '({[':
                depth += 1
            elif ch in ')}]':
                depth -= 1
                if depth == 0 and seen_if and not closed_cond and ch == ')':
                    closed_cond = True
            elif ch == ';' and depth == 0:
                return i
        if depth == 0 and seen_if and closed_cond and code.rstrip().endswith('}'):
            return i
        i += 1
    raise ValueError(f'unterminated statement at line {start + 1}')


blocks = []          # (first, last) line indexes in tl
i = 0
while i < len(tl):
    if 'ScriptRegistry<' in tl[i] and not tl[i].lstrip().startswith('//'):
        start = i
        # statement start: walk back over continuation lines (previous line ends without ; { } or :)
        while start > 0 and not re.search(r'[;{}:]\s*(//.*)?$', tl[start - 1].rstrip()) and tl[start - 1].strip() \
                and not tl[start - 1].lstrip().startswith(('#', '//')):
            start -= 1
        end = statement_end(tl, start)
        # a wrapper that holds only this statement: `if (...)` / `{` ... `}`
        while start >= 2 and tl[start - 1].strip() == '{' and end + 1 < len(tl) and tl[end + 1].strip() == '}' \
                and re.match(r'\s*(if|else|for|while)\b', tl[start - 2]):
            start, end = start - 2, end + 1
        while start > 0 and tl[start - 1].lstrip().startswith('//'):
            start -= 1
        blocks.append((start, end))
        i = end + 1
    else:
        i += 1

in_block = set()
for a, b in blocks:
    in_block.update(range(a, b + 1))


def norm(line):
    return re.sub(r'\s+', ' ', line.strip())


def context(a, b):
    before = [k for k in range(a - 1, -1, -1) if k not in in_block and tl[k].strip()][:3]
    after = [k for k in range(b + 1, len(tl)) if k not in in_block and tl[k].strip()][:3]
    return before[::-1], after


fnorm = [norm(x) for x in fl]
# a control statement head without braces: whatever follows it is its body
UNBRACED = re.compile(r'\s*(if|else if|for|while)\s*\(.*\)\s*(//.*)?$|\s*else\s*(//.*)?$')


FUNC = re.compile(r'^[A-Za-z_][\w:<>,*& ]*?\b((?:\w+::)*~?\w+)\s*\(')


def enclosing_function(lines, idx):
    """(name, start index) of the function definition around line idx (top-level line with a call-like head)."""
    for k in range(idx, -1, -1):
        m = FUNC.match(lines[k])
        if m and not lines[k].rstrip().endswith(';') and not lines[k].startswith(('if', 'else', 'return', '#')):
            return m.group(1), k
    return None, 0


def function_range(lines, name):
    """Index range of the first definition of `name` in lines (to the next top-level '}')."""
    for k, x in enumerate(lines):
        m = FUNC.match(x)
        if m and m.group(1) == name and not x.rstrip().endswith(';'):
            for e in range(k + 1, len(lines)):
                if lines[e].startswith('}'):
                    return k, e
            return k, len(lines) - 1
    return None


def find_seq(seq, lo=0, hi=None):
    hits = []
    n = len(seq)
    hi = len(fnorm) if hi is None else hi
    for k in range(lo, hi - n + 1):
        j, m, ok = k, 0, True
        # match the non-blank lines in order, skipping blank fork lines
        while m < n:
            while j < len(fnorm) and not fnorm[j]:
                j += 1
            if j >= len(fnorm) or fnorm[j] != seq[m]:
                ok = False
                break
            j += 1
            m += 1
        if ok and fnorm[k]:
            hits.append((k, j - 1))
    return hits


inserts = []   # (fork index to insert before, lines, report)
fork_joined = '\n'.join(fnorm)
for a, b in blocks:
    body = tl[a:b + 1]
    hook = re.search(r'ScriptRegistry<(\w+)>::\w+\(\s*(\w+)?', ' '.join(body))
    label = f'{hook.group(1)} {hook.group(2) or ""}'.strip() if hook else '?'
    if all(norm(x) in fork_joined for x in body if norm(x)) and \
            any(norm(body[-1]) == x for x in fnorm) and find_seq([norm(x) for x in body if norm(x)]):
        print(f'  already there: {label} (Tortoise line {a + 1})')
        continue
    before, after = context(a, b)
    placed = None
    fname, _ = enclosing_function(tl, a)
    rng = function_range(fl, fname) if fname else None
    scopes = [(0, len(fl))] + ([(rng[0], rng[1] + 1)] if rng else [])
    for lo, hi in scopes:
      if placed:
        break
      for k in (3, 2, 1):
        where = '' if lo == 0 else f' in {fname}'
        seq = [norm(tl[x]) for x in before[-k:]]
        if len(seq) == k and k:
            hits = find_seq(seq, lo, hi)
            if len(hits) == 1 and not UNBRACED.match(fl[hits[0][1]]):
                placed = (hits[0][1] + 1, tl[before[-1]], fl[hits[0][1]], f'after {k} line(s){where}')
                break
        seq = [norm(tl[x]) for x in after[:k]]
        if len(seq) == k and k:
            hits = find_seq(seq, lo, hi)
            prev = [x for x in fl[:hits[0][0]] if x.strip()][-1:] if len(hits) == 1 else []
            if len(hits) == 1 and not (prev and UNBRACED.match(prev[0])):
                placed = (hits[0][0], tl[after[0]], fl[hits[0][0]], f'before {k} line(s){where}')
                break
    if not placed:
        print(f'  FAILED: {label} (Tortoise line {a + 1}, in {fname}{"" if rng else " - not in fork"}): {norm(tl[before[-1]]) if before else ""!r}')
        continue
    at, tanchor, fanchor, how = placed
    tind = len(tanchor) - len(tanchor.lstrip())
    find_ = len(fanchor) - len(fanchor.lstrip())
    shift = find_ - tind
    lines = [(' ' * shift + x) if shift > 0 and x.strip() else (x[-shift:] if shift < 0 and x[:-shift].strip() == '' else x)
             for x in body]
    # keep a blank line between the hook and the code around it as Tortoise has it
    if a > 0 and not tl[a - 1].strip():
        lines = [''] + lines
    inserts.append((at, lines, f'  placed {label} (Tortoise line {a + 1}) at fork line {at + 1}, {how}'))

for at, lines, report in sorted(inserts, key=lambda x: -x[0]):
    fl[at:at] = lines
for _, _, report in sorted(inserts, key=lambda x: x[0]):
    print(report)

if blocks and not any('"ScriptObjects.h"' in x for x in fl):
    tinc = [norm(x) for x in tl if x.startswith('#include')]
    idx = None
    for k, x in enumerate(fl):
        if x.startswith('#include') and norm(x) in tinc:
            idx = k
    if idx is not None:
        fl.insert(idx + 1, '#include "ScriptObjects.h"')
        print('  added #include "ScriptObjects.h"')

if not dry:
    open(fpath, 'w', encoding='utf-8', errors='surrogateescape', newline='').write(nl.join(fl) + (nl if raw.endswith(('\n', '\r')) else ''))
