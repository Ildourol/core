#!/usr/bin/env python3
"""migclash.py MIGRATION.sql: list keys a VMaNGOS migration inserts that already
exist in the test DB (Turtle's converted world) and that the migration does not
delete first. Key = first column of each inserted row."""
import re, subprocess, sys
src = open(sys.argv[1], errors='replace').read()
body = src.split('-- Add your query below.', 1)[-1]
stmts = re.split(r';[ \t]*(?:--[^\n]*)?\n', body)
deleted = set()   # (table, key)
inserts = {}      # table -> (col, set(keys))
for s in stmts:
    s = re.sub(r'^\s*--[^\n]*\n', '', s.strip(), flags=re.M).strip()
    m = re.match(r'DELETE FROM `?(\w+)`? WHERE `?(\w+)`?\s*(=|IN)\s*\(?([^)]*)\)?', s, re.I)
    if m:
        t, c, _, vals = m.groups()
        for v in re.findall(r"'?(-?\d+)'?", vals):
            deleted.add((t, v))
        continue
    m = re.match(r'(?:INSERT|REPLACE)(?: IGNORE)? INTO `?(\w+)`?\s*(?:\(([^)]*)\))?\s*VALUES\s*(.*)', s, re.I | re.S)
    if m:
        t, cols, vals = m.groups()
        col = re.sub(r'[`\s]', '', cols.split(',')[0]) if cols else None
        keys = re.findall(r"\(\s*'?(-?\d+)'?\s*,", vals)
        c0, ks = inserts.get(t, (col, set()))
        inserts[t] = (c0 or col, ks | set(keys))
def q(sql):
    p = subprocess.run(['docker', 'exec', '-i', 'vmangos-1181-database-1', 'sh', '-c',
                        'exec mariadb -N -uroot -p"$MYSQL_ROOT_PASSWORD" mangos'],
                       input=sql.encode(), capture_output=True)
    return p.stdout.decode(errors='replace')
for t, (col, keys) in sorted(inserts.items()):
    if t == 'migrations' or not keys:
        continue
    if not col:
        col = q(f"SELECT COLUMN_NAME FROM information_schema.COLUMNS WHERE TABLE_SCHEMA='mangos' AND TABLE_NAME='{t}' ORDER BY ORDINAL_POSITION LIMIT 1;").strip()
    live = [k for k in keys if (t, k) not in deleted]
    if not live:
        print(f'{t}: {len(keys)} keys, all deleted first'); continue
    hit = q(f"SELECT DISTINCT `{col}` FROM `{t}` WHERE `{col}` IN ({','.join(live)});").split()
    print(f'{t}.{col}: {len(keys)} keys, {len(live)} not deleted first, {len(hit)} exist: {" ".join(sorted(hit, key=int)[:15])}')
