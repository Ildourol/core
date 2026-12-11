#!/usr/bin/env python3
"""guardlambdas.py FILE [--dry]: make delayed lambdas safe.

For every `DoAfterTime(OWNER, TIME, [CAPTURES]...{BODY})` and every
`OWNER->m_Events.AddLambdaEventAtOffset([CAPTURES]...{BODY}, TIME)`, each captured
world-object pointer other than the event's owner (whose queue runs the event, so
it is alive) is captured as its guid instead, and looked up on the owner's map at
the start of the body; the event does nothing when it is gone (despawned, logged
out, or on another map). Pointer types come from the capture's expression: common
names (pPlayer, pCreature, ...) or a declaration `Type* name` earlier in the file.
Captures it cannot type are reported and left alone. Prints a summary."""
import re, sys

path = sys.argv[1]
dry = '--dry' in sys.argv
s = open(path, encoding='utf-8', errors='surrogateescape').read()

KNOWN = {
    'pPlayer': 'Player', 'player': 'Player', 'pQuestGiver': 'Creature', 'pCreature': 'Creature',
    'm_creature': 'Creature', 'me': None, 'pGo': 'GameObject', 'pGameObject': 'GameObject',
    'playerOnQuest': 'Player', 'pTarget': 'Unit', 'pUnit': 'Unit', 'pSummoned': 'Creature',
    'creature': 'Creature', 'pNpc': 'Creature', 'npc': 'Creature', 'go': 'GameObject',
}
LOOKUP = {'Player': 'GetPlayer', 'Creature': 'GetCreature', 'GameObject': 'GetGameObject', 'Unit': 'GetUnit'}
NONPTR = re.compile(r'(Guid|guid|GUID|Id|ID|id|phase|Phase|count|Count|timer|Timer|index|Index|entry|Entry)\w*$|^\d')


def match_brace(text, i, open_ch='{', close_ch='}'):
    """Index of the bracket matching text[i] (skipping strings, chars and comments)."""
    depth, j, n = 0, i, len(text)
    while j < n:
        c = text[j]
        if c == '"' or c == "'":
            q = c; j += 1
            while j < n and text[j] != q:
                j += 2 if text[j] == '\\' else 1
        elif text.startswith('//', j):
            j = text.index('\n', j) if '\n' in text[j:] else n
            continue
        elif text.startswith('/*', j):
            j = text.index('*/', j) + 2
            continue
        elif c == open_ch:
            depth += 1
        elif c == close_ch:
            depth -= 1
            if depth == 0:
                return j
        j += 1
    raise ValueError('unbalanced at %d' % i)


def ptr_type(expr, before):
    expr = expr.strip()
    if expr == 'this':
        return 'this'
    m = re.match(r'^(\w+)$', expr)
    if not m:
        if expr.endswith('->ToPlayer()'):
            return 'Player'
        if expr.endswith('->ToCreature()'):
            return 'Creature'
        return None
    name = m.group(1)
    decl = list(re.finditer(r'\b(Player|Creature|GameObject|Unit|TemporarySummon|WorldObject)\s*\*\s*(?:const\s+)?' + re.escape(name) + r'\b', before))
    if decl:
        t = decl[-1].group(1)
        return 'Creature' if t == 'TemporarySummon' else t
    if name in KNOWN:
        return KNOWN[name]
    if NONPTR.search(name) or re.match(r'^[A-Z_0-9]+$', name):
        return 'value'
    return None


def norm(e):
    return re.sub(r'\s+', '', e)


edits, report, unknown = [], [], []
pat = re.compile(r'DoAfterTime\(|([\w\.\->\(\)]+?)->m_Events\.AddLambdaEventAtOffset\(')
for m in pat.finditer(s):
    line_start = s.rfind('\n', 0, m.start()) + 1
    if '//' in s[line_start:m.start()] or s.rfind('/*', 0, m.start()) > s.rfind('*/', 0, m.start()):
        continue
    call_open = m.end() - 1
    call_close = match_brace(s, call_open, '(', ')')
    inner = s[call_open + 1:call_close]
    if m.group(0).startswith('DoAfterTime'):
        owner = inner.split(',', 1)[0].strip()
    else:
        owner = m.group(1).strip()
    lb = s.find('[', call_open, call_close)
    if lb < 0:
        continue
    rb = match_brace(s, lb, '[', ']')
    caps = [c.strip() for c in s[lb + 1:rb].split(',') if c.strip()]
    body_open = s.find('{', rb, call_close)
    if body_open < 0:
        continue
    head = s[rb + 1:body_open]
    if '->' in head and 'void' not in head:
        report.append(f'{s.count(chr(10), 0, m.start()) + 1}: lambda with a return type, skipped')
        continue
    before = s[:m.start()]
    new_caps, prefix, owner_name = [], [], None
    for c in caps:
        if '=' in c and not c.startswith('&') and c != '=':
            name, expr = [x.strip() for x in c.split('=', 1)]
        else:
            name, expr = c.lstrip('&').strip(), c.lstrip('&').strip()
        if norm(expr) == norm(owner) or (expr == 'this' and owner in ('m_creature', 'me')):
            owner_name = name
            new_caps.append(c)
            continue
        if expr.endswith('GetObjectGuid()') or expr.endswith('GetGUID()'):
            new_caps.append(c)
            continue
        t = ptr_type(expr, before)
        if t in ('value',):
            new_caps.append(c)
            continue
        if t is None or t == 'this':
            unknown.append(f'{s.count(chr(10), 0, m.start()) + 1}: owner {owner}, capture {c}')
            new_caps.append(c)
            continue
        if t == 'WorldObject':
            unknown.append(f'{s.count(chr(10), 0, m.start()) + 1}: WorldObject capture {c}')
            new_caps.append(c)
            continue
        # null-safe: Tortoise's code often captured a pointer that may be null and checked it later
        new_caps.append(f'{name}Guid = {expr} ? {expr}->GetObjectGuid() : ObjectGuid()' if re.match(r'^\w+$', expr)
                        else f'{name}Guid = ({expr}) ? ({expr})->GetObjectGuid() : ObjectGuid()')
        prefix.append((t, name))
    if not prefix:
        continue
    if owner_name is None:
        owner_name = 'eventOwner'
        new_caps.insert(0, f'eventOwner = {owner}')
    lookups = ''.join(f'\n{{IND}}{t}* {n} = {owner_name}->GetMap()->{LOOKUP[t]}({n}Guid);' for t, n in prefix)
    cond = ' || '.join(f'!{n}' for _, n in prefix)
    edits.append((lb, rb + 1, '[' + ', '.join(new_caps) + ']'))
    # indentation of the first body line
    nl = s.find('\n', body_open)
    ind = re.match(r'[ \t]*', s[nl + 1:]).group(0) if nl >= 0 else '    '
    edits.append((body_open + 1, body_open + 1, lookups.replace('{IND}', ind) + f'\n{ind}if ({cond})\n{ind}    return;'))
    report.append(f'{s.count(chr(10), 0, m.start()) + 1}: {owner}: ' + ', '.join(n for _, n in prefix))

for a, b, t in sorted(edits, key=lambda e: (e[0], e[1]), reverse=True):
    s = s[:a] + t + s[b:]
if not dry:
    open(path, 'w', encoding='utf-8', errors='surrogateescape').write(s)
print(f'guarded {len([r for r in report if "skipped" not in r])} lambdas')
for r in report:
    if 'skipped' in r:
        print(r)
print(f'unknown captures: {len(unknown)}')
for u in unknown:
    print('  ' + u)
