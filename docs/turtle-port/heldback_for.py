#!/usr/bin/env python3
"""Print the held-back script SQL for the script names registered in the given
fork folders (paths below src/scripts), for the test server until the next dump.

usage: heldback_for.py DIR... | mariadb mangos
"""
import os, re, sys

FORK = "src/scripts"  # run in the fork
HELD = "sql/turtle/heldback/scripts.sql"

names = set()
for d in sys.argv[1:]:
    for root, _, files in os.walk(os.path.join(FORK, d)):
        for f in files:
            if f.endswith(('.cpp', '.h', '.hpp')):
                t = open(os.path.join(root, f), errors='replace').read()
                names |= set(re.findall(r'->Name\s*=\s*"([^"]+)"', t))
                names |= set(re.findall(r'Register\w*\(\s*"([^"]+)"', t))

entries = set()
out = []
found = set()
for line in open(HELD):
    m = re.match(r"UPDATE `(\w+)` SET `script_name`='([^']+)' WHERE `(?:entry|id)`='(\d+)';", line)
    if m and m.group(2) in names:
        out.append(line)
        found.add(m.group(2))
        if m.group(1) == 'creature_template':
            entries.add(m.group(3))
for line in open(HELD):
    m = re.match(r"INSERT INTO `script_waypoint` \(`entry`.*VALUES \('(\d+)'", line)
    if m and m.group(1) in entries:
        out.append(line.replace("INSERT INTO", "REPLACE INTO", 1))
sys.stdout.write(''.join(out))
missing = sorted(names - found)
sys.stderr.write(f"{len(found)} of {len(names)} names held back; not in heldback: {' '.join(missing)}\n")
