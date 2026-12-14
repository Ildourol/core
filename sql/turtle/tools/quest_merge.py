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
            'creature_movement_scripts': ids(f'SELECT DISTINCT id FROM `{out}`.creature_movement_scripts')}
    templates = {'creature': creatures, 'gameobject': gos}
    pooled = {'creature': ids(f'SELECT guid FROM `{vm}`.pool_creature'),
              'gameobject': ids(f'SELECT guid FROM `{vm}`.pool_gameobject')}
    need = {k: set() for k in have}
    remap = {'creature': {}, 'gameobject': {}}
    move = {'creature': set(), 'gameobject': set()}   # Turtle's spawns on a guid VMaNGOS uses for another
    skip_rows = {}                          # table -> set of (id, command, datalong, target_type, target_param1)
    row_cols = ('command, datalong, datalong2, datalong3, datalong4, target_param1, target_type, '
                'condition_id, dataint2, dataint4')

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

    def condition(c, ctx):
        if c in have['conditions'] or c in need['conditions'] or c in ctx['conditions']:
            return True
        r = fetch(f'SELECT type, value1, value2, value3, value4 FROM `{vm}`.conditions WHERE condition_entry = {c}')
        if not r:
            return False
        ctx['conditions'].add(c)
        t, *values = map(int, r[0])
        return t not in (-1, -2, -3) or all(condition(v, ctx) for v in values if v)

    def generic(g, ctx):
        if g in have['generic_scripts'] or g in need['generic_scripts'] or g in ctx['generic_scripts']:
            return True
        ctx['generic_scripts'].add(g)
        return script('generic_scripts', g, ctx)

    def script(table, sid, ctx):
        rows = fetch(f'SELECT {row_cols} FROM `{vm}`.{table} WHERE id = {sid}')
        if not rows:
            return False
        for r in rows:
            command, d1, d2, d3, d4, param1, target, cond, i2, i4 = map(int, r)
            spawns = []
            if target == 11:
                spawns.append(('creature', param1))
            if target == 14:
                spawns.append(('gameobject', param1))
            if command in (9, 11, 12) and d1:       # respawn, open, close: a gameobject guid
                spawns.append(('gameobject', d1))
            if any(g in pooled[k] for k, g in spawns):
                ctx['skip'].add((table, sid, command, d1, target, param1))
                continue
            if not all(spawn(k, g, ctx) for k, g in spawns):
                return False
            if cond and not condition(cond, ctx):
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
                     'dataint2, ROUND(x, 1), ROUND(y, 1), ROUND(z, 1)')  # not target_type (renumbered), comments

    def turtle_changed(col, sid):
        """Turtle changed the quest's own script since 2019."""
        table = 'quest_start_scripts' if col == 'StartScript' else 'quest_end_scripts'
        return (sorted(map(tuple, fetch(f'SELECT {script_fields} FROM `{out}`.{table} WHERE id = {sid}')))
                != sorted(map(tuple, fetch(f'SELECT {script_fields} FROM `{v19}`.{table} WHERE id = {sid}'))))

    def vm_script(table, sid):
        if (table, sid) not in usable:
            ctx = {'creature': set(), 'gameobject': set(), 'conditions': set(), 'generic_scripts': set(),
                   'creature_movement_scripts': set(),
                   'remap': {'creature': {}, 'gameobject': {}}, 'skip': set(),
                   'move': {'creature': set(), 'gameobject': set()}}
            ok = script(table, sid, ctx)
            if ok:
                for k in need:
                    need[k] |= ctx[k]
                for k in remap:
                    remap[k].update(ctx['remap'][k])
                    move[k] |= ctx['move'][k]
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
    copy_rows('conditions', 'condition_entry', need['conditions'])
    copy_rows('creature', 'guid', need['creature'])
    copy_rows('creature_movement', 'id', need['creature'])
    copy_rows('creature_movement_scripts', 'id', need['creature_movement_scripts'])
    copy_rows('gameobject', 'guid', need['gameobject'])
    copy_rows('generic_scripts', 'id', need['generic_scripts'])
    for table, wanted in copy.items():
        copy_rows(table, 'id', wanted)
    for quest, scene in SCENES.items():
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
    for table, wanted in [('generic_scripts', need['generic_scripts']),
                          ('creature_movement_scripts', need['creature_movement_scripts'])] + list(copy.items()):
        if not wanted:
            continue
        where = f"`id` IN ({id_list(wanted)})"
        for old, new in sorted(remap['creature'].items()):
            stmts.append(f"UPDATE `{table}` SET `target_param1` = {new} WHERE {where} AND `target_type` = 11 "
                         f"AND `target_param1` = {old};")
        for old, new in sorted(remap['gameobject'].items()):
            stmts.append(f"UPDATE `{table}` SET `target_param1` = {new} WHERE {where} AND `target_type` = 14 "
                         f"AND `target_param1` = {old};")
            stmts.append(f"UPDATE `{table}` SET `datalong` = {new} WHERE {where} AND `command` IN (9, 11, 12) "
                         f"AND `datalong` = {old};")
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
         + f', {sum(len(v) for v in remap.values())} spawns named by Turtle\'s guid, '
         f'{moved} of Turtle\'s spawns moved off a guid VMaNGOS uses, '
         f'Turtle-changed scripts replaced (port their content on top): {sorted(set(changed_scripts)) or "none"}, '
         f'{sum(len(v) for v in skip_rows.values())} rows naming pooled spawns left out')
