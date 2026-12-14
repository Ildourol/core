"""Three-way merge of quest data, run by convert.py on `out`.

TortoiseWoW's world keeps VMaNGOS's quest data of 2019 for most old quests,
while VMaNGOS corrected chains, texts, rewards and objectives since. For each
quest in all three worlds (Turtle's `out`, VMaNGOS at Turtle's fork `v19`,
VMaNGOS today `vm`, latest patch rows), a value Turtle left at the 2019 value
takes today's; a value Turtle changed stays Turtle's.

Quest chains (previous, next, exclusive group, next in chain, breadcrumb,
condition, the repeatable and exploration bits) move as one: a quest takes
VMaNGOS's chain when Turtle left it alone, or when a field by field merge
gives exactly VMaNGOS's, or when it was reviewed (TAKE_REVIEWED). Conditions
it names come along (VMaNGOS's id where free). Method and minimum level merge
field by field, quest givers and enders by row.

The other columns merge in groups that belong together (an objective slot, a
reward slot, a reputation pair, ...), only where Turtle left the whole group
alone, and only with values whose references exist in `out`. Race masks
merge by meaning (77 is Turtle's 589 with the High Elves, 178 is 434 with
the Goblins, 255 is 0), class masks and quest flags bit by bit.

Quests with Turtle's yearly reset flag (0x100) keep everything: Turtle runs
its own seasonal events. Migrations 20261214111511 and 20261214115543 of
tortoise-1181 did this on the dump of 11 December 2026, and migration
20261214124900 the quest scripts (VMaNGOS's script rows the merged quests name,
the ones VMaNGOS deleted); this module gives the same result on a new dump.

A second pass looks at the quest scripts both worlds have. One Turtle left as
it was in 2019, or of which it has an older copy (each of its rows is in
VMaNGOS's), becomes VMaNGOS's, with what that names; a spawn VMaNGOS changed
into another object at the same place is replaced, a condition whose id Turtle
uses for another one gets a new id. A script both changed stays Turtle's and
is named in the build report, until it is reviewed (SCRIPTS_TAKE, SCRIPTS_KEEP)
or its new content is ported on top of VMaNGOS's by hand. Generic scripts are
parts of scenes, so only the reviewed ones (GENERIC_REVIEWED) are replaced. A
scene of which Turtle has an early VMaNGOS version (SCENES_TAKE) comes over
whole: its conditions, AI events and scripts. Migration 20261214182827 did this.
"""
import json

# Quests both sides changed whose Turtle values are an older or partial copy of a VMaNGOS fix, or where
# both fixed the same bug differently (reviewed 2026-12-14): VMaNGOS's chain wins.
TAKE_REVIEWED = {1442, 1655, 1948, 1952, 2851, 2852, 2858, 2859, 4493, 4494,
                 7791, 7793, 7794, 7795, 7798, 7799, 7800, 7802, 7803, 7804, 7805, 7807, 7808, 7809, 7811,
                 7813, 7814, 7817, 7818, 7820, 7821, 7822, 7823, 7824, 7826, 7827, 7831, 7833, 7834, 7835,
                 7836}
# Breadcrumbs the rule cannot see (the core's "should not be unlocked by breadcrumb quest" check).
BY_HAND = ["UPDATE quest_template SET NextQuestId=0, ExclusiveGroup=0, NextQuestInChain=0, "
           "BreadcrumbForQuestId=2238 WHERE entry=2218 AND BreadcrumbForQuestId=0;",
           "UPDATE quest_template SET PrevQuestId=0 WHERE entry=2206 AND PrevQuestId=2205;"]
# Quests whose completion works differently in Turtle's world than VMaNGOS's objectives say.
KEEP_OBJECTIVES = {
    6124: "Curing the Sick: VMaNGOS credits the cured deer (12299), the port's script never does",
    6129: "Curing the Sick: VMaNGOS credits the cured gazelle (12297), the port's script never does",
    7631: "Dreadsteed of Xoroth: VMaNGOS dropped the kill of the summoned steed the ritual asks for",
}
# Scenes VMaNGOS rewrote around a quest script it added, reviewed by hand: when the quest's
# script comes in, the creature's waypoint path, its waypoint scripts and the generic scripts
# those start come from VMaNGOS too, replacing what Turtle's world has under the same ids
# (the 2019 version: Turtle changed nothing but VMaNGOS's own later "Make Way!" line), and
# the old path's waypoint scripts go.
SCENES = {
    401: {'creature': 1436, 'generic_scripts': [1436], 'old_movement_scripts': [17, 18, 19, 20],
          'why': "Wait for Sirra to Finish: VMaNGOS spawns Watcher Cutford here instead of at the end of "
                 "Translation to Ello (252), on a new 57-point path with its texts"},
}
# Generic scripts where Turtle's world has an older copy of VMaNGOS's (reviewed 2026-12-14): the
# second pass takes VMaNGOS's, with what it names.
GENERIC_REVIEWED = {
    2608: "The Touch of Zanzil: Doc Mixilpixil is no quest giver during his scene",
    4974: "For The Horde!: Rend's head gets its timer, and pets get Warchief's Blessing too",
    7496: "Celebrating Good Times: pets get the Rallying Cry too",
    7782: "The Lord of Blackrock: pets get the Rallying Cry too",
    10001: "Blackrock Depths' bar patrons: the mug's removal no longer stops the script",
    21002: "Rallying Cry of the Dragonslayer on the zone: only for players friendly to the caster",
    21003: "Warchief's Blessing on the zone: only for players friendly to the caster",
    566101: "Brother Malach's scene: Edward and Tyler can be attacked by the summoned undead",
}
# Quest scripts both worlds changed since 2019, reviewed 2026-12-14. SCRIPTS_TAKE: Turtle's change
# is small beside VMaNGOS's rewrite, VMaNGOS's wins. SCRIPTS_KEEP: Turtle's is VMaNGOS's with
# Turtle's own change on top already, or belongs to something Turtle changed on purpose.
SCRIPTS_TAKE = {
    ('quest_start_scripts', 100): "Call of Water: Turtle has VMaNGOS's version of 2020-04-17; the scene is "
                                  "generic script 100 now, and a second player cannot start it again",
    ('quest_end_scripts', 709): "Solution to Doom: Theldurin kneels and stands up again",
    ('quest_end_scripts', 931): "The Shimmering Frond: Denalan's lines and the sprouted fronds, from sniffs",
}
SCRIPTS_KEEP = {
    ('quest_end_scripts', 771): "Rite of Vision: Turtle takes the quest giver flag off during the scene",
    ('quest_end_scripts', 1708): "Iron Coral: Turtle moved Klockmort Spannerspan",
    ('quest_end_scripts', 3364): "Scalding Mornbrew Delivery: Turtle takes Durnan's flags off during the scene",
    ('quest_end_scripts', 5087): "Winterfall Runners: Turtle's map event lasts a minute",
    ('quest_end_scripts', 5154): "The Annals of Darrowshire: Turtle takes Chromie's flags off during the scene",
}
# Scenes of which Turtle's world has an early VMaNGOS version unchanged (reviewed 2026-12-14): the
# conditions, the creatures' AI events with their scripts, the generic scripts and the quest's
# script all come from VMaNGOS, as long as nothing else in Turtle's world names the conditions.
SCENES_TAKE = {
    452: {'conditions': [45201, 45202, 45203], 'creatures': [2060, 2061, 2062, 2063, 2064, 2065, 2066, 2067, 2068],
          'generic_scripts': [45201, 45202, 45203, 45204, 45205, 45207], 'quest_start_scripts': [452],
          'why': "Pyrewood Ambush: Turtle has VMaNGOS's first version of 2022-05-29. Since then the council "
                 "only runs its scene while the event is active, and the event's success script completes "
                 "the quest whoever lands the last blow"},
}
CHAIN = ['PrevQuestId', 'NextQuestId', 'ExclusiveGroup', 'NextQuestInChain', 'BreadcrumbForQuestId',
         'RequiredCondition', 'SpecialFlags']
NOT_MERGED = {'entry', 'patch', 'Method', 'MinLevel'} | set(CHAIN)
BITS = {'RequiredClasses', 'QuestFlags'}
RELATIONS = [('creature_questrelation', 'creature_template'), ('creature_involvedrelation', 'creature_template'),
             ('gameobject_questrelation', 'gameobject_template'),
             ('gameobject_involvedrelation', 'gameobject_template')]


def _unbatch(s):
    """Undo mariadb --batch escaping (\\\\, \\n, \\t, \\0)."""
    out, i = [], 0
    while i < len(s):
        if s[i] == '\\' and i + 1 < len(s):
            out.append({'n': '\n', 't': '\t', '0': '\0', '\\': '\\'}.get(s[i + 1], s[i + 1]))
            i += 2
        else:
            out.append(s[i])
            i += 1
    return ''.join(out)


def near(a, b, floats):
    """Two rows are the same, their last `floats` values within 0.06 (a dump rounds coordinates)."""
    n = len(a) - floats
    return a[:n] == b[:n] and all(abs(float(x or 0) - float(y or 0)) < 0.06 for x, y in zip(a[n:], b[n:]))


def same_rows(mine, theirs, floats):
    theirs = list(theirs)
    for row in mine:
        for i, other in enumerate(theirs):
            if near(row, other, floats):
                del theirs[i]
                break
        else:
            return False
    return not theirs


def races(mask):
    return {0: 0, 255: 0, 77: 589, 178: 434}.get(mask, mask)


def sqlval(v):
    if v is None:
        return 'NULL'
    if isinstance(v, (int, float)):
        return repr(v)
    return "'" + v.replace('\\', '\\\\').replace("'", "\\'").replace('\n', '\\n').replace('\r', '\\r') + "'"


def merge(sql, note, out='out', v19='v19', vm='vm'):
    def fetch(stmt):
        return sql(stmt, fetch=True)

    def cols(db, table):
        return [r[0] for r in fetch(f"SELECT column_name FROM information_schema.columns WHERE table_schema='{db}' "
                                    f"AND table_name='{table}' ORDER BY ordinal_position")]

    def ids(stmt):
        return {int(r[0]) for r in fetch(stmt) if r and r[0] not in ('', 'NULL')}

    common = [c for c in cols(out, 'quest_template') if c in cols(v19, 'quest_template') + CHAIN
              and c in cols(vm, 'quest_template') and c != 'patch']
    ix = {c: i for i, c in enumerate(common)}

    def quests(db, latest):
        sel = 'JSON_ARRAY(' + ', '.join(f'`{c}`' if c in cols(db, 'quest_template') else '0' for c in common) + ')'
        src = (f'(SELECT q.* FROM `{db}`.quest_template q WHERE q.patch=(SELECT MAX(q2.patch) FROM '
               f'`{db}`.quest_template q2 WHERE q2.entry=q.entry AND q2.patch<=10))') if latest \
            else f'`{db}`.quest_template'
        return {r[0]: r for r in (json.loads(_unbatch(x[0])) for x in fetch(f'SELECT {sel} FROM {src} z'))}

    T, O, V = quests(out, False), quests(v19, True), quests(vm, True)
    both = sorted(set(T) & set(O) & set(V))
    yearly = {e for e in T if T[e][ix['SpecialFlags']] & 0x100}
    stmts = []

    # ---- chains
    TC = {int(r[0]): tuple(int(x) for x in r[1:]) for r in fetch(
        f'SELECT condition_entry, type, value1, value2, value3, value4, flags FROM `{out}`.conditions')}
    VC = {int(r[0]): tuple(int(x) for x in r[1:]) for r in fetch(
        f'SELECT condition_entry, type, value1, value2, value3, value4, flags FROM `{vm}`.conditions')}
    TCrev = {v: k for k, v in TC.items()}

    def cf(d, year=False):
        sf = d[ix['SpecialFlags']] & 3
        return tuple(d[ix[c]] for c in CHAIN[:-1]) + (sf,)

    def vchain(e):
        v = list(cf(V[e]))
        if e in yearly:   # the repeatable bit of a yearly quest stays Turtle's
            v[-1] = cf(T[e])[-1]
        return tuple(v)

    take, kept, skipped = [], 0, []
    for e in both:
        t, o, v = cf(T[e]), cf(O[e]), vchain(e)
        if v == t:
            continue
        if e not in TAKE_REVIEWED:
            if v == o:
                continue
            if t != o and tuple(a if b == c else b for a, b, c in zip(v, t, o)) != v:
                kept += 1
                continue
        refs = [abs(x) for x in (v[0], v[1], v[3], v[4]) if x]
        if any(r not in T for r in refs):
            skipped.append(e)
            continue
        take.append(e)
    newcond, condmap = {}, {}
    nextid = [max(list(TC) + list(VC) + [1678815]) + 1]

    def need(c):
        if c == 0:
            return 0
        if c in condmap:
            return condmap[c]
        row = VC[c]
        if row[0] in (-1, -2, -3):
            vals = list(row[1:5])
            for i in range(4 if row[0] != -3 else 1):
                if vals[i]:
                    vals[i] = need(vals[i])
            row = (row[0],) + tuple(vals) + (row[5],)
        if row in TCrev:
            condmap[c] = TCrev[row]
            return condmap[c]
        cid = c if c not in TC and c not in newcond else None
        if cid is None:
            cid = nextid[0]
            nextid[0] += 1
        newcond[cid] = row
        TCrev[row] = cid
        condmap[c] = cid
        return cid

    chain_upd = []
    for e in take:
        t, v = T[e], vchain(e)
        new = dict(zip(CHAIN[:-1], v[:-1]))
        new['RequiredCondition'] = need(new['RequiredCondition'])
        new['SpecialFlags'] = (t[ix['SpecialFlags']] & ~3) | v[-1]
        sets = [f'`{c}` = {val}' for c, val in new.items() if t[ix[c]] != val]
        if sets:
            chain_upd.append(f"UPDATE `quest_template` SET {', '.join(sets)} WHERE `entry` = {e};")
    for k, row in sorted(newcond.items()):
        stmts.append(f"INSERT INTO `conditions` (`condition_entry`, `type`, `value1`, `value2`, `value3`, "
                     f"`value4`, `flags`) VALUES ({k}, {', '.join(map(str, row))});")
    stmts += chain_upd + BY_HAND
    fl = 0
    for e in both:
        t, o, v = T[e], O[e], V[e]
        sets = [f'`{c}` = {v[ix[c]]}' for c in ('Method', 'MinLevel')
                if t[ix[c]] == o[ix[c]] and v[ix[c]] != o[ix[c]]]
        if sets:
            stmts.append(f"UPDATE `quest_template` SET {', '.join(sets)} WHERE `entry` = {e};")
            fl += 1
    rel = {}
    for table, owner in RELATIONS:
        def rd(db):
            return {(int(a), int(b)) for a, b in fetch(f'SELECT DISTINCT id, quest FROM `{db}`.`{table}`')}
        t, o, v = rd(out), rd(v19), rd(vm)
        owners = ids(f'SELECT entry FROM `{out}`.`{owner}`')
        add = sorted(x for x in v - o - t if x[0] in owners and x[1] in T and x[1] in O)
        rem = sorted((o - v) & t)
        rel[table] = (len(add), len(rem))
        stmts += [f"INSERT INTO `{table}` (`id`, `quest`, `patch_min`, `patch_max`) VALUES ({i}, {q}, 0, 10);"
                  for i, q in add]
        stmts += [f"DELETE FROM `{table}` WHERE `id` = {i} AND `quest` = {q};" for i, q in rem]

    # ---- other columns
    items = ids(f'SELECT entry FROM `{out}`.item_template')
    creatures = ids(f'SELECT entry FROM `{out}`.creature_template')
    gos = ids(f'SELECT entry FROM `{out}`.gameobject_template')
    spells = ids(f'SELECT entry FROM `{out}`.spell_template')
    sscripts = ids(f'SELECT DISTINCT id FROM `{out}`.quest_start_scripts')
    escripts = ids(f'SELECT DISTINCT id FROM `{out}`.quest_end_scripts')
    # VMaNGOS's quest scripts that Turtle's world lacks come along with the quests that
    # name them (their rows are VMaNGOS's format already).
    # What they name that Turtle's world lacks comes from VMaNGOS's world too: conditions
    # (with the ones they combine), generic scripts (with what those name), spawns and
    # their waypoints. A spawn Turtle has within 5 yards under another guid is named by
    # Turtle's guid instead. A row naming a pooled VMaNGOS spawn stays out: VMaNGOS's
    # script 8183 respawns its Felwood ore nodes 100001-100008 where it means the Heart
    # of Hakkar's spell emitters (600001-600008, which it names too). A script that names
    # something VMaNGOS's world cannot give either stays out with its quest's field.
    have = {'creature': ids(f'SELECT guid FROM `{out}`.creature'),
            'gameobject': ids(f'SELECT guid FROM `{out}`.gameobject'),
            'conditions': ids(f'SELECT condition_entry FROM `{out}`.conditions'),
            'generic_scripts': ids(f'SELECT DISTINCT id FROM `{out}`.generic_scripts'),
            'creature_movement_scripts': ids(f'SELECT DISTINCT id FROM `{out}`.creature_movement_scripts'),
            'creature_movement_special': ids(f'SELECT DISTINCT id FROM `{out}`.creature_movement_special')}
    texts = ids(f'SELECT entry FROM `{out}`.broadcast_text')
    # The second pass (scripts both worlds have) is strict: what a script names and Turtle's
    # world has under the same id has to be VMaNGOS's too, or reviewed (GENERIC_REVIEWED).
    opt = {'strict': False}
    templates = {'creature': creatures, 'gameobject': gos}
    pooled = {'creature': ids(f'SELECT guid FROM `{vm}`.pool_creature'),
              'gameobject': ids(f'SELECT guid FROM `{vm}`.pool_gameobject')}
    need = {k: set() for k in have}
    replace = {'generic_scripts': set(), 'quest_start_scripts': set(), 'quest_end_scripts': set()}
    remap = {'creature': {}, 'gameobject': {}, 'conditions': {}}
    move = {'creature': set(), 'gameobject': set()}   # Turtle's spawns on a guid VMaNGOS uses for another
    swap = set()                            # gameobjects VMaNGOS made another object at the same place
    skip_rows = {}                          # table -> set of (id, command, datalong, target_type, target_param1)
    row_cols = ('command, datalong, datalong2, datalong3, datalong4, target_param1, target_type, '
                'condition_id, dataint2, dataint4, dataint, dataint3')

    def same(table, key, value, columns, floats=0):
        """Turtle's rows of this id are VMaNGOS's (the last `floats` columns are coordinates)."""
        return same_rows(fetch(f'SELECT {columns} FROM `{out}`.{table} WHERE {key} = {value}'),
                         fetch(f'SELECT {columns} FROM `{vm}`.{table} WHERE {key} = {value}'), floats)

    def spawn(kind, guid, ctx):
        if guid in need[kind] or guid in remap[kind] or guid in ctx[kind] or guid in ctx['remap'][kind]:
            return True
        r = fetch(f'SELECT id, map, position_x, position_y, position_z FROM `{vm}`.{kind} WHERE guid = {guid}')
        if not r or int(r[0][0]) not in templates[kind]:
            return False
        e, m, x, y, z = r[0]
        if guid in have[kind]:
            if fetch(f'SELECT 1 FROM `{out}`.{kind} WHERE guid = {guid} AND id = {e}'):
                return True
            # The 2019 spawn Turtle left alone, which VMaNGOS made another object at the same
            # place (Jin'Zil's Smoke became Cauldron Steam): VMaNGOS's row replaces it.
            if kind == 'gameobject' and guid not in ctx['swap'] and fetch(
                    f'SELECT 1 FROM `{out}`.gameobject o JOIN `{v19}`.gameobject b ON b.guid = o.guid AND b.id = o.id '
                    f'AND b.map = o.map AND ABS(b.position_x - o.position_x) < 0.1 '
                    f'AND ABS(b.position_y - o.position_y) < 0.1 WHERE o.guid = {guid} AND o.map = {m} '
                    f'AND POW(o.position_x - {x}, 2) + POW(o.position_y - {y}, 2) + POW(o.position_z - {z}, 2) < 25 '
                    f'AND NOT EXISTS (SELECT 1 FROM `{out}`.pool_gameobject p WHERE p.guid = o.guid) '
                    f'AND NOT EXISTS (SELECT 1 FROM `{out}`.game_event_gameobject e WHERE e.guid = o.guid)'):
                ctx['swap'].add(guid)
                ctx[kind].add(guid)
                return True
            # VMaNGOS reused the guid for another spawn: Turtle's moves to a new guid, as
            # migration 20261204135141 does, so VMaNGOS's later changes keep finding theirs.
            ctx['move'][kind].add(guid)
        dist = f'POW(position_x - {x}, 2) + POW(position_y - {y}, 2) + POW(position_z - {z}, 2)'
        eq = fetch(f'SELECT guid FROM `{out}`.{kind} WHERE id = {e} AND map = {m} AND {dist} < 25 ORDER BY {dist} LIMIT 1')
        if eq:
            ctx['move'][kind].discard(guid)
            ctx['remap'][kind][guid] = int(eq[0][0])
            return True
        ctx[kind].add(guid)
        if kind == 'creature':              # the waypoint scripts of its path come too
            for s in ids(f'SELECT script_id FROM `{vm}`.creature_movement WHERE id = {guid} AND script_id <> 0'):
                if s not in have['creature_movement_scripts'] and s not in need['creature_movement_scripts'] \
                        and s not in ctx['creature_movement_scripts']:
                    ctx['creature_movement_scripts'].add(s)
                    if not script('creature_movement_scripts', s, ctx):
                        return False
        return True

    def already(table, sid):
        """Turtle's world has VMaNGOS's script: the same rows, whatever spawns and map event
        conditions they name (a spawn may have Turtle's guid), without the rows that name
        pooled VMaNGOS spawns."""
        columns = ('delay, priority, command, IF(command IN (9, 11, 12, 32, 81, 82, 91), 0, datalong), '
                   'IF(command = 64, 0, datalong2), datalong3, datalong4, IF(target_type IN (11, 14), 0, target_param1), '
                   'target_param2, target_type, data_flags, IF(command IN (61, 63, 69), 0, dataint), dataint2, '
                   'IF(command IN (61, 63, 69), 0, dataint3), dataint4, condition_id, x, y, z, o')
        go, npc = f'(SELECT guid FROM `{vm}`.pool_gameobject)', f'(SELECT guid FROM `{vm}`.pool_creature)'
        unpooled = (f'NOT (target_type = 14 AND target_param1 IN {go} OR target_type = 11 AND target_param1 IN {npc} '
                    f'OR command IN (9, 11, 12, 81, 82) AND datalong IN {go} OR command = 91 AND datalong IN {npc})')
        return same_rows(fetch(f'SELECT {columns} FROM `{out}`.{table} WHERE id = {sid}'),
                         fetch(f'SELECT {columns} FROM `{vm}`.{table} WHERE id = {sid} AND {unpooled}'), 4)

    def condition(c, ctx):
        if c in need['conditions'] or c in ctx['conditions']:
            return True
        r = fetch(f'SELECT type, value1, value2, value3, value4, flags FROM `{vm}`.conditions '
                  f'WHERE condition_entry = {c}')
        if c in have['conditions']:
            if not opt['strict'] or same('conditions', 'condition_entry', c,
                                         'type, value1, value2, value3, value4, flags'):
                return True
            # Turtle's world uses the id for another condition: VMaNGOS's one gets the id of an
            # equal condition there, or a new one (emit). Not for one that combines others.
            if c in remap['conditions'] or c in ctx['remap']['conditions']:
                return True
            if not r or int(r[0][0]) < 0:
                return False
            t, v1, v2, v3, v4, flags = r[0]
            twin = fetch(f'SELECT MIN(condition_entry) FROM `{out}`.conditions WHERE type = {t} AND value1 = {v1} '
                         f'AND value2 = {v2} AND value3 = {v3} AND value4 = {v4} AND flags = {flags}')
            ctx['remap']['conditions'][c] = int(twin[0][0]) if twin and twin[0][0] not in ('', 'NULL') else None
            return True
        if not r:
            return False
        ctx['conditions'].add(c)
        t, *values = map(int, r[0][:5])
        return t not in (-1, -2, -3) or all(condition(v, ctx) for v in values if v)

    def generic(g, ctx):
        if g in need['generic_scripts'] or g in ctx['generic_scripts']:
            return True
        if g in have['generic_scripts']:
            if not opt['strict'] or already('generic_scripts', g):
                return True
            if g not in GENERIC_REVIEWED:
                return False
            ctx['replace'].add(g)
        ctx['generic_scripts'].add(g)
        return script('generic_scripts', g, ctx)

    def special_path(path, ctx):
        """A creature_movement_special path a script starts, with its waypoint scripts."""
        if path in need['creature_movement_special'] or path in ctx['creature_movement_special']:
            return True
        if path in have['creature_movement_special']:
            return not opt['strict'] or same('creature_movement_special', 'id', path,
                                             'point, waittime, script_id, position_x, position_y', 2)
        if not fetch(f'SELECT 1 FROM `{vm}`.creature_movement_special WHERE id = {path} LIMIT 1'):
            return False
        ctx['creature_movement_special'].add(path)
        for s in ids(f'SELECT script_id FROM `{vm}`.creature_movement_special WHERE id = {path} AND script_id <> 0'):
            if s in need['creature_movement_scripts'] or s in ctx['creature_movement_scripts']:
                continue
            if s in have['creature_movement_scripts']:
                if opt['strict'] and not already('creature_movement_scripts', s):
                    return False
                continue
            ctx['creature_movement_scripts'].add(s)
            if not script('creature_movement_scripts', s, ctx):
                return False
        return True

    def script(table, sid, ctx):
        rows = fetch(f'SELECT {row_cols} FROM `{vm}`.{table} WHERE id = {sid}')
        if not rows:
            return False
        for r in rows:
            command, d1, d2, d3, d4, param1, target, cond, i2, i4, i1, i3 = map(int, r)
            spawns = []
            if target == 11:
                spawns.append(('creature', param1))
            if target == 14:
                spawns.append(('gameobject', param1))
            if command in (9, 11, 12, 81, 82) and d1:   # respawn, open, close, despawn, load: a gameobject guid
                spawns.append(('gameobject', d1))
            if command == 91 and d1:                # load a creature spawn
                spawns.append(('creature', d1))
            if any(g in pooled[k] for k, g in spawns):
                ctx['skip'].add((table, sid, command, d1, target, param1))
                continue
            if not all(spawn(k, g, ctx) for k, g in spawns):
                return False
            conds = [cond]
            if command == 32:                       # terminate on a condition
                conds.append(d1)
            if command in (61, 63, 69):             # a map event's success and failure conditions
                conds += [i1, i3]
            if command == 64:
                conds.append(d2)
            if not all(condition(c, ctx) for c in conds if c):
                return False
            if command == 0 and any(t and t not in texts for t in (i1, i2, i3, i4)):
                return False
            if command in (17, 40) and d1 not in items or command == 19 and any(
                    i > 0 and i not in items for i in (i1, i2, i3)):
                return False
            if command in (7, 70) and d1 not in T or command in (8, 27) and d1 not in creatures:
                return False
            if command in (14, 74) and d1 not in spells:
                return False
            if command == 60:                       # start waypoints
                if d1 == 3 and i2:
                    if not special_path(i2, ctx):
                        return False
                elif opt['strict']:                 # the creature's own path, or another spawn's: not followed
                    return False
            if target in (10, 28) and param1 not in creatures or target in (13, 29) and param1 not in gos:
                return False
            if command == 10 and d1 not in creatures or command == 76 and d1 not in gos:
                return False
            if command == 15 and d1 not in spells:
                return False
            # generic scripts, as ScriptMgr::CollectPossibleGenericIds finds them
            named = []
            if command in (39, 90):
                named += [d1, d2, d3, d4]
            if command == 10:
                named.append(i2)
            if command in (68, 92):
                named.append(d1)
            if command in (61, 63, 69):
                named += [i2, i4]
            if not all(generic(g, ctx) for g in named if g):
                return False
        return True

    usable = {}
    script_fields = ('delay, command, datalong, datalong2, datalong3, datalong4, target_param1, dataint, '
                     'dataint2, x, y, z')   # not target_type (renumbered), comments

    def turtle_changed(col, sid):
        """Turtle changed the quest's own script since 2019."""
        table = 'quest_start_scripts' if col == 'StartScript' else 'quest_end_scripts'
        return not same_rows(fetch(f'SELECT {script_fields} FROM `{out}`.{table} WHERE id = {sid}'),
                             fetch(f'SELECT {script_fields} FROM `{v19}`.{table} WHERE id = {sid}'), 3)

    def vm_script(table, sid):
        if (table, sid) not in usable:
            ctx = {'creature': set(), 'gameobject': set(), 'conditions': set(), 'generic_scripts': set(),
                   'creature_movement_scripts': set(), 'creature_movement_special': set(), 'replace': set(),
                   'remap': {'creature': {}, 'gameobject': {}, 'conditions': {}}, 'skip': set(),
                   'move': {'creature': set(), 'gameobject': set()}, 'swap': set()}
            ok = script(table, sid, ctx)
            if ok:
                for k in need:
                    need[k] |= ctx[k]
                replace['generic_scripts'] |= ctx['replace']
                for k in remap:
                    remap[k].update(ctx['remap'][k])
                for k in move:
                    move[k] |= ctx['move'][k]
                swap.update(ctx['swap'])
                for t, *key in ctx['skip']:
                    skip_rows.setdefault(t, set()).add(tuple(key))
            usable[(table, sid)] = ok
        return usable[(table, sid)]

    vscripts = {'quest_start_scripts': ids(f'SELECT DISTINCT id FROM `{vm}`.quest_start_scripts'),
                'quest_end_scripts': ids(f'SELECT DISTINCT id FROM `{vm}`.quest_end_scripts')}
    copy = {'quest_start_scripts': set(), 'quest_end_scripts': set()}
    sources = ids(' UNION '.join(
        [f'SELECT item FROM `{out}`.`{t}`' for t in (
            'creature_loot_template', 'gameobject_loot_template', 'item_loot_template', 'reference_loot_template',
            'pickpocketing_loot_template', 'skinning_loot_template', 'fishing_loot_template',
            'disenchant_loot_template', 'npc_vendor', 'npc_vendor_template', 'mail_loot_template')] +
        [f'SELECT {c} FROM `{out}`.quest_template' for c in
         ['SrcItemId'] + [f'RewItemId{i}' for i in range(1, 5)] + [f'RewChoiceItemId{i}' for i in range(1, 7)]] +
        [f'SELECT effectItemType{i} FROM `{out}`.spell_template' for i in range(1, 4)]))
    objectives = {c for c in common if c.startswith(('ReqItem', 'ReqSource', 'ReqCreatureOrGO', 'ReqSpellCast',
                                                    'ObjectiveText'))}
    groups = []
    for i in range(1, 5):
        groups += [[f'ReqItemId{i}', f'ReqItemCount{i}'], [f'ReqSourceId{i}', f'ReqSourceCount{i}'],
                   [f'ReqCreatureOrGOId{i}', f'ReqCreatureOrGOCount{i}', f'ReqSpellCast{i}', f'ObjectiveText{i}'],
                   [f'RewItemId{i}', f'RewItemCount{i}'],
                   [f'DetailsEmote{i}', f'DetailsEmoteDelay{i}'], [f'OfferRewardEmote{i}', f'OfferRewardEmoteDelay{i}']]
    groups += [[f'RewChoiceItemId{i}', f'RewChoiceItemCount{i}'] for i in range(1, 7)]
    groups += [[f'RewRepFaction{i}', f'RewRepValue{i}'] for i in range(1, 6)]
    groups += [['RepObjectiveFaction', 'RepObjectiveValue'], ['RequiredMinRepFaction', 'RequiredMinRepValue'],
               ['RequiredMaxRepFaction', 'RequiredMaxRepValue'], ['RequiredSkill', 'RequiredSkillValue'],
               ['SrcItemId', 'SrcItemCount', 'SrcSpell'], ['RewMailTemplateId', 'RewMailDelaySecs', 'RewMailMoney'],
               ['PointMapId', 'PointX', 'PointY', 'PointOpt']]
    old_cols = set(cols(v19, 'quest_template'))
    groups = [[c for c in g if c in ix and c in old_cols] for g in groups]
    groups = [g for g in groups if g]
    grouped = {c for g in groups for c in g}
    groups += [[c] for c in common if c not in grouped and c not in NOT_MERGED and c in old_cols]

    def bad(col, val, row):
        if not val:
            return False
        if col.startswith('ReqItemId'):
            return val not in items or (val not in sources and val != row[ix['SrcItemId']])
        if col.startswith(('SrcItemId', 'RewChoiceItemId', 'RewItemId', 'ReqSourceId')):
            return val not in items
        if col.startswith('ReqCreatureOrGOId'):
            return val > 0 and val not in creatures or val < 0 and -val not in gos
        if col in ('RewSpell', 'RewSpellCast', 'SrcSpell') or col.startswith('ReqSpellCast'):
            return val not in spells
        if col in ('StartScript', 'CompleteScript'):
            table, have = (('quest_start_scripts', sscripts) if col == 'StartScript'
                           else ('quest_end_scripts', escripts))
            if val in have:
                return False
            if val in vscripts[table] and vm_script(table, val):
                copy[table].add(val)
                return False
            return True
        return False

    col_upd = skipped_refs = 0
    changed_scripts = []
    for e in both:
        if e in yearly:
            continue
        t, o, v = T[e], O[e], V[e]
        new = list(t)
        for g in groups:
            gi = [ix[c] for c in g]
            if all(v[i] == o[i] for i in gi):
                continue
            if e in KEEP_OBJECTIVES and set(g) & objectives:
                continue
            if g == ['RequiredRaces']:
                i = gi[0]
                if races(v[i]) != races(o[i]) and races(t[i]) == races(o[i]) and not (v[i] == 0 and o[i] in (77, 178)):
                    new[i] = races(v[i])
                continue
            if len(g) == 1 and g[0] in BITS:
                i = gi[0]
                if None not in (t[i], o[i], v[i]):
                    new[i] = t[i] ^ ((o[i] ^ v[i]) & ~(t[i] ^ o[i]))
                continue
            if any(t[i] != o[i] for i in gi):
                continue
            if any(bad(common[i], v[i], v) for i in gi):
                skipped_refs += 1
                continue
            # VMaNGOS's script wins; Turtle's new content in its own one has to be ported on
            # top by hand, so the build names those quests.
            changed_scripts += [e for i in gi if common[i] in ('StartScript', 'CompleteScript') and t[i]
                                and turtle_changed(common[i], t[i])]
            for i in gi:
                new[i] = v[i]
        sets = [f'`{common[i]}` = {sqlval(new[i])}' for i in range(len(common)) if new[i] != t[i]]
        if sets:
            stmts.append(f"UPDATE `quest_template` SET {', '.join(sets)} WHERE `entry` = {e};")
            col_upd += 1

    def id_list(values):
        return ', '.join(map(str, sorted(values)))

    def copy_rows(table, key, wanted):
        if not wanted:
            return
        c = ', '.join(f'`{x}`' for x in cols(out, table) if x in cols(vm, table))
        skip = ''.join(f' AND NOT (`id` = {i} AND `command` = {cm} AND `datalong` = {d} AND `target_type` = {t} '
                       f'AND `target_param1` = {p})' for i, cm, d, t, p in sorted(skip_rows.get(table, ())))
        stmts.append(f"INSERT INTO `{table}` ({c}) SELECT {c} FROM `{vm}`.`{table}` "
                     f"WHERE `{key}` IN ({id_list(wanted)}){skip};")

    def emit(copy, scenes):
        """The statements that bring in the accepted scripts and what they name."""
        moved = 0
        for kind, refs in (('gameobject', [('pool_gameobject', 'guid'), ('game_event_gameobject', 'guid'),
                                           ('gameobject_battleground', 'guid')]),
                           ('creature', [('creature_addon', 'guid'), ('creature_movement', 'id'),
                                         ('pool_creature', 'guid'), ('game_event_creature', 'guid'),
                                         ('game_event_creature_data', 'guid'), ('creature_battleground', 'guid'),
                                         ('creature_linking', 'guid'), ('creature_linking', 'master_guid')])):
            if not move[kind]:
                continue
            new = int(fetch(f'SELECT MAX(guid) FROM `{out}`.{kind}')[0][0])
            for old in sorted(move[kind]):
                new += 1
                entry = fetch(f'SELECT id FROM `{out}`.{kind} WHERE guid = {old}')[0][0]
                stmts.append(f"UPDATE `{kind}` SET `guid` = {new} WHERE `guid` = {old} AND `id` = {entry};")
                for table, col in refs:
                    if fetch(f'SELECT 1 FROM `{out}`.`{table}` WHERE `{col}` = {old} LIMIT 1'):
                        stmts.append(f"UPDATE `{table}` SET `{col}` = {new} WHERE `{col}` = {old} AND EXISTS "
                                     f"(SELECT 1 FROM `{kind}` WHERE `guid` = {new} AND `id` = {entry});")
                moved += 1
        for table, wanted in replace.items():
            if wanted:
                stmts.append(f"DELETE FROM `{table}` WHERE `id` IN ({id_list(wanted)});")
        copy_rows('conditions', 'condition_entry', need['conditions'])
        # A condition that combines others has to have a higher id than they have (the core
        # skips it otherwise): the new id is the highest free one below those that name it.
        used = (ids(f'SELECT condition_entry FROM `{out}`.conditions')
                | ids(f'SELECT condition_entry FROM `{vm}`.conditions'))
        for old, new in sorted(remap['conditions'].items()):
            parents = ids(f'SELECT condition_entry FROM `{vm}`.conditions WHERE type IN (-1, -2, -3) AND {old} IN '
                          f"(value1, value2, value3, value4) AND condition_entry IN ({id_list(need['conditions'])})"
                          ) if need['conditions'] else set()
            limit = min(parents) if parents else max(used) + 2
            if new is not None and new < limit:
                continue
            new = limit - 1
            while new in used:
                new -= 1
            used.add(new)
            remap['conditions'][old] = new
            rest = ', '.join(f'`{x}`' for x in cols(out, 'conditions') if x in cols(vm, 'conditions')
                             and x != 'condition_entry')
            stmts.append(f"INSERT INTO `conditions` (`condition_entry`, {rest}) SELECT {new}, {rest} FROM "
                         f"`{vm}`.`conditions` WHERE `condition_entry` = {old};")
        for old, new in sorted(remap['conditions'].items()):
            for v in ('value1', 'value2', 'value3', 'value4'):
                if need['conditions']:
                    stmts.append(f"UPDATE `conditions` SET `{v}` = {new} WHERE `condition_entry` IN "
                                 f"({id_list(need['conditions'])}) AND `type` IN (-1, -2, -3) AND `{v}` = {old};")
        copy_rows('creature', 'guid', need['creature'])
        copy_rows('creature_movement', 'id', need['creature'])
        copy_rows('creature_movement_scripts', 'id', need['creature_movement_scripts'])
        copy_rows('creature_movement_special', 'id', need['creature_movement_special'])
        if swap:
            stmts.append(f"DELETE FROM `gameobject` WHERE `guid` IN ({id_list(swap)});")
        copy_rows('gameobject', 'guid', need['gameobject'])
        copy_rows('generic_scripts', 'id', need['generic_scripts'] | replace['generic_scripts'])
        for table, wanted in copy.items():
            copy_rows(table, 'id', wanted)
        for quest, scene in SCENES.items() if scenes else ():
            if quest not in copy['quest_end_scripts'] | copy['quest_start_scripts']:
                continue
            entry = scene['creature']
            moves = ids(f'SELECT script_id FROM `{vm}`.creature_movement_template WHERE entry = {entry} AND script_id <> 0')
            for table, key, values in (('creature_movement_template', 'entry', [entry]),
                                       ('creature_movement_scripts', 'id', moves | set(scene['old_movement_scripts'])),
                                       ('generic_scripts', 'id', scene['generic_scripts'])):
                stmts.append(f"DELETE FROM `{table}` WHERE `{key}` IN ({id_list(values)});")
            copy_rows('creature_movement_template', 'entry', [entry])
            copy_rows('creature_movement_scripts', 'id', moves)
            copy_rows('generic_scripts', 'id', scene['generic_scripts'])
        for table, wanted in [('generic_scripts', need['generic_scripts'] | replace['generic_scripts']),
                              ('creature_movement_scripts', need['creature_movement_scripts'])] + list(copy.items()):
            if not wanted:
                continue
            where = f"`id` IN ({id_list(wanted)})"

            def rename(column, new, old, rows='1'):
                test = f"{where} AND {rows} AND `{column}` = {old}"
                if fetch(f"SELECT 1 FROM `{vm}`.`{table}` WHERE {test} LIMIT 1"):
                    stmts.append(f"UPDATE `{table}` SET `{column}` = {new} WHERE {test};")

            for old, new in sorted(remap['creature'].items()):
                rename('target_param1', new, old, '`target_type` = 11')
                rename('datalong', new, old, '`command` = 91')
            for old, new in sorted(remap['conditions'].items()):
                rename('condition_id', new, old)
                rename('datalong', new, old, '`command` = 32')
                rename('datalong2', new, old, '`command` = 64')
                rename('dataint', new, old, '`command` IN (61, 63, 69)')
                rename('dataint3', new, old, '`command` IN (61, 63, 69)')
            for old, new in sorted(remap['gameobject'].items()):
                rename('target_param1', new, old, '`target_type` = 14')
                rename('datalong', new, old, '`command` IN (9, 11, 12, 81, 82)')
        return moved

    moved = emit(copy, True)
    # Quest scripts VMaNGOS deleted when it took them off their quests: once no quest of
    # the merged world names them, they go too (the core reports unreferenced ones).
    for table, col in (('quest_start_scripts', 'StartScript'), ('quest_end_scripts', 'CompleteScript')):
        stmts.append(f"DELETE s FROM `{table}` s WHERE NOT EXISTS (SELECT 1 FROM quest_template q WHERE "
                     f"q.`{col}`=s.id) AND EXISTS (SELECT 1 FROM `{v19}`.`{table}` o WHERE o.id=s.id) "
                     f"AND NOT EXISTS (SELECT 1 FROM `{vm}`.`{table}` v WHERE v.id=s.id);")

    for i in range(0, len(stmts), 200):
        sql('\n'.join(stmts[i:i + 200]))
    note(f'  quest chains from VMaNGOS: {len(chain_upd)} quests ({len(TAKE_REVIEWED)} reviewed), '
         f'{len(newcond)} conditions, {kept} kept as Turtle changed them, skipped (missing quest) {skipped}')
    note(f'  quest method or minimum level from VMaNGOS: {fl}; quest givers and enders added/removed: '
         + ', '.join(f'{t} {a}/{r}' for t, (a, r) in rel.items()))
    note(f'  other quest columns from VMaNGOS: {col_upd} quests ({skipped_refs} groups skipped for missing '
         f'references, {len(yearly)} yearly quests kept); VMaNGOS quest scripts copied: '
         f'{sum(len(w) for w in copy.values())}, with VMaNGOS\'s '
         + ', '.join(f'{k} {len(v)}' for k, v in need.items())
         + f', {len(remap["creature"]) + len(remap["gameobject"])} spawns named by Turtle\'s guid, '
         f'{moved} of Turtle\'s spawns moved off a guid VMaNGOS uses, '
         f'Turtle-changed scripts replaced (port their content on top): {sorted(set(changed_scripts)) or "none"}, '
         f'{sum(len(v) for v in skip_rows.values())} rows naming pooled spawns left out')

    # ---- second pass: quest scripts both worlds have
    # A quest's script Turtle left as it was in 2019, or of which it has an older copy
    # (each of its rows is in VMaNGOS's), becomes VMaNGOS's, with what that names; one both
    # changed stays Turtle's and is named in the build report, for its content to be ported
    # on top by hand. The reviewed generic scripts (GENERIC_REVIEWED) the same way.
    del stmts[:]
    have.update({'creature': ids(f'SELECT guid FROM `{out}`.creature'),
                 'gameobject': ids(f'SELECT guid FROM `{out}`.gameobject'),
                 'conditions': ids(f'SELECT condition_entry FROM `{out}`.conditions'),
                 'generic_scripts': ids(f'SELECT DISTINCT id FROM `{out}`.generic_scripts'),
                 'creature_movement_scripts': ids(f'SELECT DISTINCT id FROM `{out}`.creature_movement_scripts'),
                 'creature_movement_special': ids(f'SELECT DISTINCT id FROM `{out}`.creature_movement_special')})
    for d in (need, replace, remap, move):
        for k in d:
            d[k].clear()
    swap.clear()
    skip_rows.clear()
    usable.clear()
    opt['strict'] = True
    row_key = 'delay, command, datalong, datalong2, target_param1, dataint, dataint2, x, y, z'
    both_changed, refused = [], []
    scene_stmts, scene_scripts, scenes_taken = [], set(), []
    cond_users = [(t, c) for t, c in fetch(
        f"SELECT table_name, column_name FROM information_schema.columns WHERE table_schema = '{out}' "
        f"AND column_name IN ('condition_id', 'conditionId', 'required_condition', 'RequiredCondition')")]
    for quest, scene in sorted(SCENES_TAKE.items()):
        conds, entries = id_list(scene['conditions']), id_list(scene['creatures'])
        ai = set()
        for db in (out, vm):
            for row in fetch(f'SELECT action1_script, action2_script, action3_script FROM `{db}`.creature_ai_events '
                             f'WHERE creature_id IN ({entries})'):
                ai |= {int(x) for x in row if int(x)}
        parts = [('conditions', 'condition_entry', scene['conditions']),
                 ('creature_ai_events', 'creature_id', scene['creatures']), ('creature_ai_scripts', 'id', ai),
                 ('generic_scripts', 'id', scene['generic_scripts']),
                 ('quest_start_scripts', 'id', scene['quest_start_scripts'])]
        scene_scripts |= {('quest_start_scripts', s) for s in scene['quest_start_scripts']}

        def is_vmangos(t, k, v):
            floats = {r[0] for r in fetch(
                f"SELECT column_name FROM information_schema.columns WHERE table_schema = '{out}' AND "
                f"table_name = '{t}' AND data_type IN ('float', 'double')")}
            shared = [x for x in cols(out, t) if x in cols(vm, t)]
            c = ', '.join(f'`{x}`' for x in sorted(shared, key=lambda x: x in floats))
            return same_rows(fetch(f'SELECT {c} FROM `{out}`.`{t}` WHERE `{k}` IN ({id_list(v)})'),
                             fetch(f'SELECT {c} FROM `{vm}`.`{t}` WHERE `{k}` IN ({id_list(v)})'),
                             len(floats & set(shared)))

        if all(is_vmangos(*part) for part in parts):
            continue
        inside = {t: (k, v) for t, k, v in parts}
        foreign = [t for t, c in cond_users if fetch(
            f'SELECT 1 FROM `{out}`.`{t}` WHERE `{c}` IN ({conds})'
            + (f" AND `{inside[t][0]}` NOT IN ({id_list(inside[t][1])})" if t in inside else '') + ' LIMIT 1')]
        foreign += ['conditions'] * bool(fetch(
            f'SELECT 1 FROM `{out}`.conditions WHERE condition_entry NOT IN ({conds}) AND type < 0 AND '
            f'(value1 IN ({conds}) OR value2 IN ({conds}) OR value3 IN ({conds}) OR value4 IN ({conds})) LIMIT 1'))
        if foreign:
            refused.append(quest)
            continue
        for t, k, v in parts:
            scene_stmts.append(f"DELETE FROM `{t}` WHERE `{k}` IN ({id_list(v)});")
            c = ', '.join(f'`{x}`' for x in cols(out, t) if x in cols(vm, t))
            scene_stmts.append(f"INSERT INTO `{t}` ({c}) SELECT {c} FROM `{vm}`.`{t}` WHERE `{k}` IN ({id_list(v)});")
        scenes_taken.append(quest)
    for table, col in (('quest_start_scripts', 'StartScript'), ('quest_end_scripts', 'CompleteScript')):
        keep = ids(f'SELECT `{col}` FROM `{out}`.quest_template WHERE SpecialFlags & 256')
        for sid in sorted(ids(f'SELECT DISTINCT id FROM `{out}`.`{table}`') & vscripts[table] - keep):
            if already(table, sid) or (table, sid) in SCRIPTS_KEEP or (table, sid) in scene_scripts:
                continue
            mine = fetch(f'SELECT {row_key} FROM `{out}`.`{table}` WHERE id = {sid}')
            theirs = fetch(f'SELECT {row_key} FROM `{vm}`.`{table}` WHERE id = {sid}')
            if (table, sid) not in SCRIPTS_TAKE and turtle_changed(col, sid) and not all(
                    any(near(m, t, 3) for t in theirs) for m in mine):
                both_changed.append(sid)
            elif vm_script(table, sid):
                replace[table].add(sid)
            else:
                refused.append(sid)
    for g in sorted(GENERIC_REVIEWED):
        if g in have['generic_scripts'] and not already('generic_scripts', g):
            if vm_script('generic_scripts', g):
                replace['generic_scripts'].add(g)
            else:
                refused.append(g)
    taken = {k: set(v) for k, v in replace.items()}
    moved = emit({k: v for k, v in taken.items() if k != 'generic_scripts'}, False)
    stmts.extend(scene_stmts)
    for i in range(0, len(stmts), 200):
        sql('\n'.join(stmts[i:i + 200]))
    note(f"  quest scripts both worlds have: VMaNGOS's for {len(taken['quest_start_scripts'])} start and "
         f"{len(taken['quest_end_scripts'])} end scripts Turtle left alone, and for the generic scripts "
         f"{sorted(taken['generic_scripts']) or 'none'}, the whole scene of the quests "
         f"{sorted(scenes_taken) or 'none'}, with VMaNGOS's "
         + ', '.join(f'{k} {len(v)}' for k, v in need.items())
         + f", {len(remap['creature']) + len(remap['gameobject'])} spawns named by Turtle's guid, {len(remap['conditions'])} conditions under another id, {moved} of Turtle's spawns "
         f"moved, {sum(len(v) for v in skip_rows.values())} rows naming pooled spawns left out; kept as both "
         f"changed them (port by hand): {sorted(both_changed) or 'none'}; kept because VMaNGOS's names what "
         f"Turtle's world lacks or has changed: {sorted(refused) or 'none'}")
