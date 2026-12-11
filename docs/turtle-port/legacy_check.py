#!/usr/bin/env python3
"""Tell Turtle's own script changes from older VMaNGOS code in Turtle's copy.

legacy_check.py FORK_PATH TURTLE_PATH [--ref REF] [--all]

Run in the fork. Compares the fork's FORK_PATH (at REF, default HEAD; use
development to see everything Turtle differs in) with Tortoise's TURTLE_PATH
(origin/main of the checkout in $TORTOISE, default
../../../tortoise-wow/data/tortoise-wow) hunk by hunk, ignoring whitespace:

  legacy       every line Turtle has there occurs in some version of the file
               in VMaNGOS's history (development, following renames): Turtle just
               kept older VMaNGOS code; VMaNGOS's code stays (shown with --all)
  turtle       some Turtle line never existed in VMaNGOS: Turtle's own change
  removed-old  Turtle lacks lines VMaNGOS already had before 2020: removed by Turtle
  removed-new  Turtle lacks lines VMaNGOS added after 2019: VMaNGOS's code stays
"""
import difflib, os, re, subprocess, sys

args = [a for a in sys.argv[1:] if not a.startswith('--')]
ref = sys.argv[sys.argv.index('--ref') + 1] if '--ref' in sys.argv else 'HEAD'
if ref in args:
    args.remove(ref)
show_all = '--all' in sys.argv
dev, tp = args[:2]
tortoise = os.environ.get('TORTOISE', os.path.join('..', '..', '..', 'tortoise-wow', 'data', 'tortoise-wow'))


def sh(*a, cwd=None):
    return subprocess.run(a, capture_output=True, cwd=cwd).stdout.decode('utf-8', 'surrogateescape')


def w(l):
    return re.sub(r'\s+', '', l)


fork = sh('git', 'show', f'{ref}:{dev}').replace('\r', '').split('\n')
tw = sh('git', 'show', f'origin/main:{tp}', cwd=tortoise).replace('\r', '').split('\n')
if len(tw) < 2:
    sys.exit(f'{tp} not found in {tortoise} origin/main')
log = [l for l in sh('git', 'log', '--format=%H %cs', '--follow', '--name-only', 'development', '--', dev).split('\n')
       if l.strip()]
hist, old = set(), set()
for i in range(0, len(log) - 1, 2):
    sha, date = log[i].split()
    lines = set(w(l) for l in sh('git', 'show', f'{sha}:{log[i + 1]}').split('\n'))
    hist |= lines
    if date < '2020-01-01':
        old |= lines

counts = {}
for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, [w(l) for l in fork], [w(l) for l in tw],
                                                   autojunk=False).get_opcodes():
    if tag == 'equal':
        continue
    add = [k for k in range(j1, j2) if w(tw[k])]
    rem = [w(l) for l in fork[i1:i2] if w(l)]
    if add:
        new = [tw[k].strip() for k in add if w(tw[k]) not in hist]
        kind = 'turtle' if new else 'legacy'
    else:
        kind = 'removed-old' if all(l in old for l in rem) else 'removed-new'
        new = []
    counts[kind] = counts.get(kind, 0) + 1
    if kind == 'legacy' and not show_all:
        continue
    print(f'== {kind}: fork {i1 + 1}-{i2}, turtle {j1 + 1}-{j2}')
    for l in (new if kind == 'turtle' else [x.strip() for x in fork[i1:i2] if x.strip()] if kind.startswith('removed')
              else [x.strip() for x in tw[j1:j2] if x.strip()])[:12]:
        print(('   + ' if kind in ('turtle', 'legacy') else '   - ') + l[:150])
print(counts)
