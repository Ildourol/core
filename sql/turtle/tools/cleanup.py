"""Hold-back and cleanup steps of convert.py, run on `out` after the conversion.

Hold back: Turtle data for features the VMaNGOS core does not have yet is taken
out of the dump and written to SQL files (one per feature) that restore it. The
phase that ports a feature turns its file into a migration.

Cleanup: rows the core skips or values it corrects while loading are removed or
corrected the same way in the data, so the server starts without errors and
behaves exactly as it would with them. Each rule names the load check it
mirrors.
"""
import os, re


class Steps:
    def __init__(self, sql, note, count, heldback_dir):
        self.sql, self.note, self.count = sql, note, count
        self.dir = heldback_dir
        self.files = {}
        if self.dir:
            os.makedirs(self.dir, exist_ok=True)
            for f in os.listdir(self.dir):
                if f.endswith('.sql'):
                    os.remove(os.path.join(self.dir, f))

    def one(self, stmt):
        r = self.sql(stmt, fetch=True)
        return r[0][0] if r else None

    def keep(self, name, header, lines):
        """Append restore statements to heldback/<name>.sql."""
        if not self.dir or not lines:
            return
        path = os.path.join(self.dir, name + '.sql')
        new = not os.path.exists(path)
        with open(path, 'a') as f:
            if new:
                f.write(f'-- {header}\n-- Held back from the Turtle world dump by tools/convert.py.\n')
            f.write('\n'.join(lines) + '\n')

    def hold_rows(self, name, header, table, where):
        """Move rows out of the dump; the file re-inserts them."""
        cols = [r[0] for r in self.sql(f"SELECT column_name FROM information_schema.columns WHERE "
                                       f"table_schema='out' AND table_name='{table}' ORDER BY ordinal_position",
                                       fetch=True)]
        vals = ", ', ', ".join(f"QUOTE(`{c}`)" for c in cols)
        rows = self.sql(f"SELECT CONCAT('INSERT INTO `{table}` (" + ', '.join(f'`{c}`' for c in cols) +
                        f") VALUES (', {vals}, ');') FROM `{table}` WHERE {where}", fetch=True)
        self.keep(name, header, [r[0] for r in rows])
        self.sql(f'DELETE FROM `{table}` WHERE {where};')
        return len(rows)

    def hold_values(self, name, header, table, key, column, where, new_value):
        """Replace a column value; the file sets it back."""
        keys = key.split(',')
        kexpr = ", ' AND ', ".join(f"'`{k}`=', QUOTE(`{k}`)" for k in keys)
        rows = self.sql(f"SELECT CONCAT('UPDATE `{table}` SET `{column}`=', QUOTE(`{column}`), ' WHERE ', {kexpr}, ';') "
                        f"FROM `{table}` WHERE {where}", fetch=True)
        self.keep(name, header, [r[0] for r in rows])
        self.sql(f'UPDATE `{table}` SET `{column}`={new_value} WHERE {where};')
        return len(rows)

    def rule(self, label, stmts):
        """Run cleanup statements and report the rows they changed."""
        n = 0
        for st in stmts if isinstance(stmts, list) else [stmts]:
            r = self.sql(st + '\nSELECT ROW_COUNT();', fetch=True)
            n += int(r[-1][0]) if r else 0
        self.note(f'  {label}: {n}')
        return n


SCRIPT_TABLES = [  # table, key columns, VMaNGOS row filter (latest patch/build)
    ('creature_template', 'entry', 'patch'),
    ('gameobject_template', 'entry', 'patch'),
    ('spell_template', 'entry', 'build'),
    ('map_template', 'entry', 'patch'),
    ('areatrigger_template', 'id', 'build'),
    ('scripted_event_id', 'id', None),
    ('item_template', 'entry', None),   # Turtle's column, read by the core's item scripts
]


ITEM_SCRIPT_SPELLS = {  # Turtle item script name: spell script of the port
    'item_character_rename': 'spell_item_turtle_character_token',  # both on spell 1575,
    'shop_racechange': 'spell_item_turtle_character_token',        # one script for both
    'item_chronoboon_displacer': 'spell_item_chronoboon_displacer',
    'item_supercharged_chronoboon_displacer': 'spell_item_supercharged_chronoboon_displacer',
}


def known_script_names(src):
    """Script names the VMaNGOS source registers (`newscript->Name = "..."`, the
    `Register...("...", ...)` helpers of the spell scripts ported from
    TortoiseWoW: RegisterSpellScript, RegisterAuraScript,
    RegisterSpellAndAuraScript, RegisterGameObjectAI, or a DB-bound script
    object's constructor, `CreatureScript("...")` and the like), in the core and
    in the modules checked out under `modules/` (TortoiseBots' recruiters). A name registered inside a
    `void AddSC_x()` counts only when AddSC_x is called somewhere (ScriptLoader.cpp),
    so a restored script whose call was forgotten stays held back. Comments are
    ignored."""
    lit = re.compile(r'->Name\s*=\s*"([A-Za-z0-9_]+)"|\bRegister[A-Za-z]+\(\s*"([A-Za-z0-9_]+)"'
                     r'|\b(?:Creature|GameObject|Item|AreaTrigger|InstanceMap)Script\(\s*"([A-Za-z0-9_]+)"')
    addsc = re.compile(r'^void\s+(AddSC_\w+)\s*\(\s*\)\s*\{', re.M)
    texts = []
    for root in ('scripts', 'game', '../modules'):
        for d, _, fs in os.walk(os.path.join(src, root)):
            for f in fs:
                if f.endswith(('.cpp', '.h')):
                    t = open(os.path.join(d, f), errors='replace').read()
                    t = re.sub(r'/\*.*?\*/', lambda m: re.sub(r'[^\n]', ' ', m.group(0)), t, flags=re.S)
                    texts.append(re.sub(r'//[^\n]*', '', t))
    every = '\n'.join(texts)
    called = set(re.findall(r'^\s+(AddSC_\w+)\s*\(\s*\)\s*;', every, re.M))
    names = set()
    for t in texts:
        skip = []  # bodies of AddSC_ functions nobody calls
        for m in addsc.finditer(t):
            depth, i = 0, m.end() - 1
            while i < len(t):
                depth += {'{': 1, '}': -1}.get(t[i], 0)
                if depth == 0:
                    break
                i += 1
            if m.group(1) not in called:
                skip.append((m.start(), i))
        for m in lit.finditer(t):
            if not any(a <= m.start() <= b for a, b in skip):
                names.add(m.group(1) or m.group(2) or m.group(3))
    return names


# VMaNGOS migration 20250319170825 inserted two script target types after 5 and renumbered
# the rows of the day (target types, summon targets, threat targets, spell list targets).
# Rows from older migrations are renumbered the same way before they are applied.
TARGET_RENUMBER = '20250319170825'
SCRIPT_TARGET_TABLES = ('creature_ai_scripts', 'creature_movement_scripts', 'creature_spells_scripts',
                        'event_scripts', 'generic_scripts', 'gossip_scripts', 'gameobject_scripts',
                        'spell_scripts', 'quest_end_scripts', 'quest_start_scripts')


def _sql_tuples(text):
    """The value tuples of an INSERT's VALUES part, as lists of SQL literals."""
    rows, i = [], 0
    while i < len(text):
        if text[i] != '(':
            i += 1
            continue
        vals, cur, quoted, i = [], '', False, i + 1
        while True:
            c = text[i]
            if quoted:
                cur += c
                if c == '\\':
                    cur += text[i + 1]
                    i += 1
                elif c == "'":
                    quoted = False
            elif c == "'":
                quoted, cur = True, cur + c
            elif c in ',)':
                vals.append(cur.strip())
                cur = ''
                if c == ')':
                    break
            else:
                cur += c
            i += 1
        rows.append(vals)
        i += 1
    return rows


def renumber_script_targets(stmt):
    """`stmt` from a migration older than TARGET_RENUMBER, in today's target numbering."""
    tables = SCRIPT_TARGET_TABLES + ('creature_spells',)
    m = re.match(r"(INSERT|REPLACE) INTO `(\w+)` \(([^)]*)\) VALUES\s*(.*);$", stmt, re.S)
    if not m or m.group(2) not in tables:
        if re.match(r"UPDATE `(%s)`" % '|'.join(tables), stmt) and re.search(r'target_type|castTarget|dataint3|datalong', stmt):
            raise ValueError(f'renumber_script_targets: cannot translate {stmt[:120]}')
        return stmt
    table, cols = m.group(2), [c.strip(' `') for c in m.group(3).split(',')]
    rows = _sql_tuples(m.group(4))

    def bump(row, col):
        k = cols.index(col)
        if int(row[k]) > 5:
            row[k] = str(int(row[k]) + 2)
    for row in rows:
        if table == 'creature_spells':
            for c in cols:
                if c.startswith('castTarget_'):
                    bump(row, c)
            continue
        bump(row, 'target_type')
        command = int(row[cols.index('command')])
        if command == 10:
            bump(row, 'dataint3')
        elif command == 29:
            bump(row, 'datalong')
    return (f"{m.group(1)} INTO `{table}` (" + ', '.join(f'`{c}`' for c in cols) + ') VALUES\n' +
            ',\n'.join('(' + ', '.join(r) + ')' for r in rows) + ';')


def vmangos_migration(src, mid):
    """The statements of VMaNGOS world migration `mid` (between its "Add your query
    below" and "End of migration" markers), from the source tree `src` (its src/),
    in today's script target numbering."""
    text = open(os.path.join(src, '..', 'sql', 'migrations', f'{mid}_world.sql')).read()
    body = text.split('-- Add your query below.', 1)[1].split('-- End of migration.', 1)[0]
    body = '\n'.join(l for l in body.splitlines() if not l.lstrip().startswith('--'))
    stmts = [s.strip() + ';' for s in re.split(r';[ \t]*(?:--[^\n]*)?\n', body) if s and s.strip()]
    if mid < TARGET_RENUMBER:
        stmts = [renumber_script_targets(s) for s in stmts]
    return stmts


def hold_back(st, vmangos_src):
    note, sql = st.note, st.sql
    note('== Held back for later phases (Turtle features the core does not have yet)')

    # Script name '0' (Turtle data) means none.
    for table, _, _ in SCRIPT_TABLES:
        st.sql(f"UPDATE `{table}` SET script_name='' WHERE script_name='0';")

    # Turtle item scripts that need the cast item are spell scripts on the item's use spell
    # (one script for all the items that cast it); the others run as item scripts.
    for item_script, spell_script in ITEM_SCRIPT_SPELLS.items():
        st.rule(f'    {item_script}: spell script {spell_script} on the item\'s spell',
                f"UPDATE spell_template s JOIN item_template i ON i.spellid_1=s.entry SET s.script_name='{spell_script}' "
                f"WHERE i.script_name='{item_script}' AND s.script_name='';")
    st.rule('    the item script names that became spell scripts',
            f"UPDATE item_template SET script_name='' WHERE script_name IN "
            f"({', '.join(repr(n) for n in ITEM_SCRIPT_SPELLS)});")

    # Magmadar: VMaNGOS moved his script into the database (migration 20251227011307, which also
    # stops his own Conflagration from hitting him); Turtle's DB still names boss_magmadar, whose
    # Turtle copy is VMaNGOS's old script unchanged (phase 5).
    if vmangos_src:
        st.rule('Magmadar: VMaNGOS\'s EventAI and spell list instead of boss_magmadar',
                vmangos_migration(vmangos_src, '20251227011307'))

    # Thekal and his zealots likewise (migration 20240408140703: EventAI, spell lists, the
    # resurrection conditions, and Thekal's spawn moved from the duplicate template 14599 to
    # 14509, as in VMaNGOS); Turtle's boss_thekal is VMaNGOS's last C++ script unchanged.
    if vmangos_src:
        st.rule('Thekal, Lor\'Khan, Zath: VMaNGOS\'s EventAI and spell lists instead of boss_thekal',
                vmangos_migration(vmangos_src, '20240408140703'))

    # Sunken Temple's Atal'ai statues: VMaNGOS replaced go_atalai_light with event scripts that
    # send the statue entry to the instance (migration 20230203200739); Turtle's DB still names
    # go_atalai_light, whose Turtle copy is VMaNGOS's old script unchanged.
    if vmangos_src:
        st.rule('Atal\'ai statues: VMaNGOS\'s event scripts instead of go_atalai_light',
                vmangos_migration(vmangos_src, '20230203200739'))

    # Uldaman's summoning altars: VMaNGOS replaced event_awaken_stone_keeper and
    # event_awaken_archaedas (unchanged in Turtle) with event scripts (migration 20260826000552).
    if vmangos_src:
        st.rule('Uldaman altars: VMaNGOS\'s event scripts instead of event_awaken_*',
                vmangos_migration(vmangos_src, '20260826000552'))

    # Quest scripts VMaNGOS moved into the database whose C++ Turtle kept unchanged (phase 5):
    # Tharnariun Treetender's Plagued Lands completion (20211208124935, npc_tharnariun_treetender),
    # Corporal Keeshan's Missing In Action escort (20260508224449, npc_corporal_keeshan) and
    # Mist's escort with Treshala's completion (20260903140414, npc_mist, npc_treshala_fallowbrook).
    # Not Sethir the Ancient (20211224160948): it needs condition 20264, which Turtle's world
    # lacks, so npc_sethir stays a C++ script.
    if vmangos_src:
        st.rule('Tharnariun, Keeshan, Mist: VMaNGOS\'s quest scripts instead of the old C++',
                vmangos_migration(vmangos_src, '20211208124935') +
                vmangos_migration(vmangos_src, '20260508224449') +
                vmangos_migration(vmangos_src, '20260903140414'))

    # Alterac Valley: VMaNGOS replaced AV_commander and AV_dismount (Turtle's copies are its old
    # code unchanged) with spell lists, auras and mount displays (migration 20260405055556).
    if vmangos_src:
        st.rule('Alterac Valley commanders and riders: VMaNGOS\'s data instead of AV_commander, AV_dismount',
                vmangos_migration(vmangos_src, '20260405055556'))

    # Zul'Gurub's Edge of Madness, also VMaNGOS's old code and data in Turtle: the Brazier of
    # Madness lightning moved from the custom Madness Trigger (npc_brazier, 987800) into generic
    # scripts, which also fixes the Maws event that used it (20230315053727); the custom
    # duplicate tablets (987654-987657, go_table_madness) went, with the brazier scripts redone
    # (20240623033029; the real tablets already have VMaNGOS's gossip menus in Turtle's data);
    # the Jinxed Hoodoo Pile moved from go_pile_dechets to trap objects (20250731071647).
    if vmangos_src:
        st.rule('Edge of Madness: VMaNGOS\'s scripts instead of npc_brazier and go_pile_dechets',
                vmangos_migration(vmangos_src, '20230315053727') +
                vmangos_migration(vmangos_src, '20240623033029') +
                vmangos_migration(vmangos_src, '20250731071647') +
                # Turtle's other spawn of a removed tablet (GM test map)
                ['DELETE FROM gameobject WHERE id IN (987654, 987655, 987656, 987657);'] +
                # the piles keep Turtle's loot (VMaNGOS's 17259 is not in Turtle's loot tables)
                ["UPDATE gameobject_template SET data1=5000105 WHERE entry IN (180228, 180229) AND data1=17259 "
                 "AND EXISTS (SELECT 1 FROM gameobject_loot_template WHERE entry=5000105);"])

    # Script names Tortoise has no script for either (its data names them, its core does not
    # register them; npc_teslinah's function is never registered, nor the radio's and the
    # bronze disc's item scripts): they did nothing there.
    # Turtle's dungeons are entered through areatriggers, so custom_dungeon_portal is a
    # leftover too. Dropped, not held back (decided 2026-12-14).
    dead = ('custom_dungeon_portal', 'duplicate_tirion_fordring', 'go_airplane', 'go_curious_leaf',
            'npc_alexandros_mograine', 'npc_breanna_darrowmont', 'npc_chieftain_icepaw',
            'npc_chromie_dialogue', 'npc_distance_trigger', 'npc_frostshiv', 'npc_kitten',
            'npc_lady_ripper', 'npc_nasuna', 'npc_surgeon_go', 'npc_teslinah', 'spell_druid_wrath',
            'item_radio', 'item_temporal_bronze_disc')
    st.rule('Script names without a script in Tortoise either',
            [f"UPDATE `{table}` SET script_name='' WHERE script_name IN ({', '.join(repr(n) for n in dead)});"
             for table, _, _ in SCRIPT_TABLES])

    # Turtle's copies of 2019 VMaNGOS scripts that VMaNGOS has since replaced: the
    # suppression devices (go_suppression, from sniffs), the Battle of Darrowshire (run from
    # the Relic Bundle, below), Saean's ambush (the areatrigger script), the Edge of Madness
    # tablets (database scripts of VMaNGOS migration 20240623033029) and Heigan's plague
    # cloud (only Tortoise's own Heigan summons it; VMaNGOS's Naxxramas runs here), and the
    # Orb of Draconic Energy's item script (VMaNGOS's spell_script_target keeps its spell to
    # Emberstrife). Not held
    # back: VMaNGOS's script, where it has one, takes the object (decided 2026-12-14).
    superseded = ('go_engin_suppression', 'go_table_madness', 'mob_plague_cloud',
                  'npc_darrowshire_trigger', 'npc_saean', 'item_orb_of_draconic_energy')
    st.rule('Script names of 2019 VMaNGOS scripts that VMaNGOS replaced',
            [f"UPDATE `{table}` SET script_name='' WHERE script_name IN ({', '.join(repr(n) for n in superseded)});"
             for table, _, _ in SCRIPT_TABLES])

    # Script names the core does not register.
    if vmangos_src:
        known = known_script_names(vmangos_src)
        sql('DROP TABLE IF EXISTS tmp_known; CREATE TABLE tmp_known (name VARBINARY(255) PRIMARY KEY);')
        names = sorted(known)
        for i in range(0, len(names), 2000):
            sql('INSERT IGNORE INTO tmp_known VALUES ' + ', '.join(f"('{n}')" for n in names[i:i + 2000]) + ';')
        total = 0
        for table, key, _ in SCRIPT_TABLES:
            total += st.hold_values('scripts', 'Script names of Turtle scripts (phases 3 and 5)', table, key,
                                    'script_name', "script_name<>'' AND CAST(script_name AS BINARY) NOT IN (SELECT name FROM tmp_known)",
                                    "''")
        note(f'  script names without a script in the core: {total} (heldback/scripts.sql)')
        # Until Turtle's script is ported, VMaNGOS's script for the same object runs,
        # unless Turtle removed it on purpose (the 2019 row had it).
        used = 0
        for table, key, ver in SCRIPT_TABLES:
            if table == 'item_template':
                continue   # VMaNGOS has no item scripts
            vsel = (f"(SELECT v.* FROM vm.`{table}` v WHERE v.`{ver}`=(SELECT MAX(`{ver}`) FROM vm.`{table}` v2 "
                    f"WHERE v2.`{key}`=v.`{key}` AND v2.`{ver}`<={'5875' if ver == 'build' else '10'}))") if ver \
                else f'vm.`{table}`'
            has19 = st.one(f"SELECT COUNT(*) FROM information_schema.columns WHERE table_schema='v19' "
                           f"AND table_name='{table}' AND column_name='script_name'")
            removed = (f" AND NOT EXISTS (SELECT 1 FROM v19.`{table}` o WHERE o.`{key}`=o2.`{key}` "
                       f"AND o.script_name=o2.script_name)") if int(has19) else ''
            removed = removed.replace('o2.', 'v.')
            used += st.rule(f'    {table}: VMaNGOS script where Turtle has none',
                            f"UPDATE `{table}` t JOIN {vsel} v ON v.`{key}`=t.`{key}` SET t.script_name=v.script_name "
                            f"WHERE t.script_name='' AND CAST(v.script_name AS BINARY) IN (SELECT name FROM tmp_known){removed};")
        sql('DROP TABLE tmp_known;')
        # Waypoints of escort scripts that were held back (useless without the script).
        n = st.hold_rows('scripts', 'Script names of Turtle scripts (phases 3 and 5)', 'script_waypoint',
                         "NOT EXISTS (SELECT 1 FROM creature_template t WHERE t.entry=script_waypoint.entry "
                         "AND t.script_name<>'')")
        note(f'  script_waypoint rows of creatures without a script: {n}')

    # Battle of Darrowshire: VMaNGOS runs it from the Relic Bundle (GO 177526,
    # go_darrowshire_trigger, set above as VMaNGOS's script). Turtle still has the old custom
    # script effect of spell 18987 that also summons Invisible Trigger One (14495, part of the
    # 1.4 priest quest) to run it; VMaNGOS migration 20210820002058 removed it (phase 5).
    st.rule('Darrowshire: Turtle\'s custom script effect of spell 18987',
            ['DELETE FROM spell_scripts WHERE id=18987;', 'DELETE FROM spell_effect_mod WHERE Id=18987;'])

    # Turtle's battlegrounds (Blood Ring arena, Sunnyglade Valley) are known to the core
    # since phase 4.

    # Turtle-only condition types (moved to 120+) are known to the core since phase 4.

    # Turtle's script command TAKE_MONEY (moved to 120) is known to the core since phase 8.

    # SCRIPT_COMMAND_CAST_SPELL: VMaNGOS skips lines with unknown cast flags. Turtle's
    # CF_IGNORE_LOS (0x200) and CF_IGNORE_HARDCORE_TARGETS (0x400) are ported; anything above
    # is held back. (creature_spells keeps all bits: unknown ones are ignored there.)
    n = 0
    for t in SCRIPT_COMMAND_TABLES:
        n += st.hold_values('script_commands', 'Turtle script commands (phase 3)', t, 'id,delay,command,datalong',
                            'datalong2', 'command=15 AND datalong2 & ~2047', 'datalong2 & 2047')
    note(f'  cast spell lines with Turtle cast flags (flags removed): {n}')

    # Scripts nothing in the data starts (the core's "not referenced"/"unused" checks on the
    # converted data). Turtle's C++ scripts may start them, so they wait for phases 3 and 5.
    n = 0
    for t, ids in UNREFERENCED_SCRIPTS.items():
        n += st.hold_rows('scripts', 'Script names of Turtle scripts (phases 3 and 5)', t,
                          f"id IN ({', '.join(map(str, ids))})")
    note(f'  script lines no data refers to: {n}')

    # Loot tables nothing in the data uses, gossip menus with a missing text, Ryson's Beacon (AV
    # events without spawns), the 0 % AI event: what Turtle's C++ scripts may still use.
    n = 0
    for t, where in HELD_FOR_SCRIPTS:
        n += st.hold_rows('scripts', 'Script names of Turtle scripts (phases 3 and 5)', t, where)
    note(f'  rows only Turtle scripts can use: {n}')

    # The maintainer's own changes in the Tortoise world the dump is built from (local commits of
    # that checkout, not Turtle's data) do not belong in the dump.
    # A local item feature (Tortoise local commit afa4e48): Turtle's item 17182 comes back (the
    # values of Tortoise's sql/base), the feature's six spells and display rows go. The
    # maintainer's realm adds it again with a local migration marked "turtle-dump: on top".
    st.rule("Item 17182: Turtle's item instead of the maintainer's local version", [
        'DELETE FROM spell_template WHERE entry IN (460335, 460336, 460338, 460339, 460340, 460341);',
        'DELETE FROM spell_proc_event WHERE entry=460340;',
        'DELETE FROM creature_display_info_addon WHERE display_id IN (99001, 99002);',
        'UPDATE item_template SET dmg_min1=223, dmg_max1=372, delay=3700, fire_res=30, '
        'spellid_1=0, spelltrigger_1=0, spellcharges_1=0, spellppmrate_1=3, spellcooldown_1=-1, '
        'spellcategory_1=0, spellcategorycooldown_1=-1, '
        'spellid_2=21162, spelltrigger_2=2, spellcharges_2=0, spellppmrate_2=0, spellcooldown_2=-1, '
        'spellcategory_2=0, spellcategorycooldown_2=-1, '
        'spellid_3=21142, spelltrigger_3=1, spellcharges_3=0, spellppmrate_3=0, spellcooldown_3=-1, '
        'spellcategory_3=0, spellcategorycooldown_3=-1, '
        'spellid_4=0, spelltrigger_4=0, spellcharges_4=0, spellppmrate_4=0, spellcooldown_4=-1, '
        'spellcategory_4=0, spellcategorycooldown_4=-1, '
        'spellid_5=0, spelltrigger_5=0, spellcharges_5=0, spellppmrate_5=0, spellcooldown_5=0, '
        'spellcategory_5=0, spellcategorycooldown_5=0 WHERE entry=17182 AND spellid_1=460339;'])
    # Moon Priestess Amara's Dolanaar patrol: Turtle never changed it (Tortoise's base rows are
    # VMaNGOS's). The maintainer's recorded route around the inn (Tortoise local commit 2bc8287)
    # is this branch's migration 20261211140000, which build_dump.sh applies to `vm`. The rule
    # takes the rows from there, so the dump does not depend on the source world having the route.
    st.rule("Moon Priestess Amara: the branch's patrol route (migration 20261211140000)", [
        'UPDATE creature o JOIN vm.creature v ON v.guid=o.guid AND v.id=o.id SET o.position_x=v.position_x, '
        'o.position_y=v.position_y, o.position_z=v.position_z, o.orientation=v.orientation, '
        'o.wander_distance=v.wander_distance, o.movement_type=v.movement_type '
        'WHERE o.guid IN (46394, 46414, 46416);',
        'UPDATE creature_groups o JOIN vm.creature_groups v ON v.leader_guid=o.leader_guid '
        'AND v.member_guid=o.member_guid SET o.dist=v.dist WHERE o.leader_guid=46394;',
        'DELETE FROM creature_movement WHERE id=46394;',
        'INSERT INTO creature_movement SELECT v.* FROM vm.creature_movement v WHERE v.id=46394;'])
    # The Alah'Thalas Sentinel at Windrunner Pier (d04ac4b) is a fix of Turtle's data: it stays,
    # and the rule makes the dump independent of whether the source world has it.
    st.rule("Alah'Thalas Sentinel 2581365 stands on the pier deck", [
        'UPDATE creature SET position_z=4.48 WHERE guid=2581365 AND id=61771 AND position_z > 10;'])

    # Turtle quest flags beyond the core's: reward swap (0x200). The core knows daily (0x4) since its
    # DailyQuestHandler port, hardcore (0x80, 0x400) since phase 4 and the yearly reset flag (0x100,
    # without a reset, as on Tortoise) since the backlog.
    n = st.hold_values('quest_flags', "Turtle quest SpecialFlags (reward swap)",
                       'quest_template', 'entry,patch', 'SpecialFlags', 'SpecialFlags & ~0x587', 'SpecialFlags & 0x587')
    note(f'  quests with Turtle SpecialFlags: {n}')

    # Turtle item features: account binding (bonding 6) and items created broken
    # (ITEM_EXTRA_CREATE_BROKEN 0x08) are known to the core since phase 4.

    # mangos_string texts of ported Turtle code whose ids VMaNGOS uses for others: the
    # core's Language.h has them at new ids in the custom range 11000-11999.
    moved = {701: 11101, 702: 11102, 703: 11103,          # arena countdown (Blood Ring)
             10051: 11104, 10052: 11105}                    # Sunnyglade Valley countdown
    cols = [r[0] for r in st.sql("SELECT column_name FROM information_schema.columns WHERE "
                                 "table_schema='out' AND table_name='mangos_string' AND column_name<>'entry' "
                                 "ORDER BY ordinal_position", fetch=True)]
    clist = ', '.join(f'`{c}`' for c in cols)
    case = ' '.join(f'WHEN {a} THEN {b}' for a, b in moved.items())
    st.rule('Turtle mangos_string texts copied to their new ids',
            f"INSERT INTO mangos_string (entry, {clist}) SELECT CASE entry {case} END, {clist} "
            f"FROM mangos_string WHERE entry IN ({', '.join(map(str, moved))}) "
            f"AND CASE entry {case} END NOT IN (SELECT entry FROM (SELECT entry FROM mangos_string) m);")

    # mangos_string: the core's own texts, looked up by the ids of its Language.h and filled
    # with its format arguments. Where Turtle's text under such an id differs, VMaNGOS's wins (its
    # row comes back with the rows Turtle lacks), except where Turtle's is the same message with
    # the same arguments in Turtle's own look: the system message (3), the GM warning (283), the
    # battleground queue and start announcements (712, 717) and the GM announcement (6615).
    # The others (decided 2026-12-14): 11, 338 and 339 differ in wording only, 1025 is broken in
    # Turtle's world, Tortoise's 616, 617, 618 and 640 are VMaNGOS's own texts at 600, 601, 602
    # and 372, 636-638 are Eye of the Storm's, and 701-703, 10051 and 10052 are copied above.
    turtle_look = (3, 283, 712, 717, 6615)
    n = st.rule("Turtle mangos_string texts under ids VMaNGOS uses for others, replaced by VMaNGOS's",
                f"DELETE FROM mangos_string WHERE entry NOT IN ({', '.join(map(str, turtle_look))}) "
                "AND entry IN (SELECT v.entry FROM vm.mangos_string v WHERE "
                "BINARY v.content_default <> BINARY mangos_string.content_default);")


def renumber_pools(st):
    """Turtle has pools numbered above 65535; Tortoise and VMaNGOS keep pool ids in
    16 bits, so those pools alias lower ones there. Give them free numbers."""
    sql = st.sql
    big = sql('SELECT entry FROM pool_template WHERE entry>65535 ORDER BY entry', fetch=True)
    if not big:
        return
    sql('DROP TABLE IF EXISTS tmp_pool_map; CREATE TABLE tmp_pool_map (old INT UNSIGNED PRIMARY KEY, new INT UNSIGNED);')
    free = int(st.one('SELECT MAX(entry) FROM pool_template WHERE entry<=65535')) + 1
    sql('INSERT INTO tmp_pool_map VALUES ' + ', '.join(f'({b[0]}, {free + i})' for i, b in enumerate(big)) + ';')
    for table, col in (('pool_template', 'entry'), ('pool_creature', 'pool_entry'), ('pool_gameobject', 'pool_entry'),
                       ('pool_creature_template', 'pool_entry'), ('pool_gameobject_template', 'pool_entry'),
                       ('pool_pool', 'pool_id'), ('pool_pool', 'mother_pool')):
        sql(f'UPDATE `{table}` t JOIN tmp_pool_map m ON m.old=t.`{col}` SET t.`{col}`=m.new;')
    for ref in sql("SELECT table_name, column_name FROM information_schema.columns WHERE table_schema='out' "
                   "AND column_name IN ('pool_id','pool_entry','mother_pool') AND table_name NOT LIKE 'pool_%'",
                   fetch=True):
        st.note(f'  note: {ref[0]}.{ref[1]} also names pools; not renumbered')
    sql('DROP TABLE tmp_pool_map;')
    st.note(f'  pools above 65535 renumbered: {len(big)} (from {free})')


# Periods TransportMgr computes from Turtle's TaxiPathNode.dbc (ms), from its startup check
# (177233, Feathermoon: only the consecutive records 0-19 of path 122, as the client reads it).
TRANSPORT_PERIODS = {20808: 363975, 176244: 316411, 176231: 329312, 181646: 234534, 177233: 255387,
                     175080: 303462, 190549: 566763, 190550: 245034, 190552: 374052, 176250: 300039,
                     20809: 355554}

# Script ids the core reports as never started (from its startup checks on the converted data).
UNREFERENCED_SCRIPTS = {
    'generic_scripts': [5677, 10731, 46212, 46213, 46214, 46215, 1213802, 2168101, 4547701, 4552101, 4552102,
                        4552104, 4552401],
    'creature_movement_scripts': [4113, 5907, 446101, 849301, 849910, 1271713, 1377301],
    'creature_ai_scripts': [429904, 727602, 728602, 1077801, 1443402, 16001501, 16001502],
    'quest_end_scripts': [330],
}

# Rows the core reports as unused or unusable on the converted data (from its startup checks).
HELD_FOR_SCRIPTS = [
    ('creature_loot_template', 'entry IN (4062, 5715, 12050, 13359)'),
    ('gameobject_loot_template', 'entry IN (2265, 2954, 2959, 5212, 181366, 5000124)'),
    ('reference_loot_template', 'entry=30576'),
    ('gossip_menu_option', 'menu_id IN (62403, 62987)'),
    ('gossip_menu', 'entry=62987'),
    ('battleground_events', 'map=30 AND event1 IN (104, 105)'),
    ('creature_ai_scripts', 'id=970701'),
    ('creature_ai_events', 'id=970701'),
]

SCRIPT_COMMAND_TABLES = ('areatrigger_scripts', 'creature_ai_scripts', 'creature_movement_scripts',
                         'creature_spells_scripts', 'event_scripts', 'gameobject_scripts', 'generic_scripts',
                         'gossip_scripts', 'quest_end_scripts', 'quest_start_scripts', 'spell_scripts')
SCRIPT_TEXT_BASE = 9000000  # broadcast_text id = base + (-entry - 1000000); Turtle's own texts end at 8.1M


def script_texts_to_broadcast(st):
    """Turtle's database scripts say script_texts lines (negative ids, as Tortoise allows);
    VMaNGOS's SCRIPT_COMMAND_TALK only takes broadcast_text ids. Copy the lines used there."""
    talk = [(t, c) for t in SCRIPT_COMMAND_TABLES for c in ('dataint', 'dataint2', 'dataint3', 'dataint4')]
    used = ' UNION '.join(f'SELECT `{c}` e FROM `{t}` WHERE command=0 AND `{c}`<0' for t, c in talk)
    b = SCRIPT_TEXT_BASE - 1000000
    st.sql(f'DROP TABLE IF EXISTS tmp_st; CREATE TABLE tmp_st AS SELECT s.* FROM script_texts s '
           f'WHERE s.entry IN (SELECT e FROM ({used}) u);')
    st.sql(f'INSERT INTO broadcast_text (entry, male_text, female_text, chat_type, sound_id, language_id, emote_id1) '
           f'SELECT {b}-entry, content_default, content_default, type, sound, language, emote FROM tmp_st;')
    locs = ', '.join(f'content_loc{i}' for i in range(1, 9))
    st.sql(f'INSERT INTO locales_broadcast_text (entry, ' +
           ', '.join(f'male_text_loc{i}, female_text_loc{i}' for i in range(1, 9)) +
           f') SELECT {b}-entry, ' + ', '.join(f'content_loc{i}, content_loc{i}' for i in range(1, 9)) +
           f' FROM tmp_st WHERE COALESCE({locs}) IS NOT NULL;')
    n = int(st.one('SELECT COUNT(*) FROM tmp_st'))
    st.sql('DROP TABLE tmp_st;')
    st.rule(f'script lines saying script_texts lines ({n} texts copied to broadcast_text from {SCRIPT_TEXT_BASE})', [
        f'UPDATE `{t}` s JOIN script_texts x ON x.entry=s.`{c}` SET s.`{c}`={b}-s.`{c}` '
        f'WHERE s.command=0 AND s.`{c}`<0;' for t, c in talk])


def cleanup(st):
    note = st.note
    note('== Cleanup (rows the core skips, values it corrects while loading)')
    script_texts_to_broadcast(st)
    renumber_pools(st)
    # Turtle put Jed Runewatcher (Blackrock Spire, 95 %) into pool 5004, a thorium vein pool under
    # 5665 ("Thorium Veins in Eastern Kingdoms Instance 2", all open world). The mixed maps make the
    # core skip the thorium of all ten child pools (Tortoise logs the same). Jed gets a pool of his own,
    # with equal chance: a single member below 100 % cannot spawn in VMaNGOS (Turtle had 95 %).
    if int(st.one("SELECT COUNT(*) FROM pool_creature WHERE guid=40461 AND pool_entry=5004")) == 1:
        jed = int(st.one('SELECT MAX(entry) FROM pool_template WHERE entry<=65535')) + 1
        st.sql(f"INSERT INTO pool_template (entry, max_limit, description) VALUES ({jed}, 1, 'Jed Runewatcher'); "
               f"UPDATE pool_creature SET pool_entry={jed}, chance=0 WHERE guid=40461;")
        st.note(f'  Jed Runewatcher moved from thorium pool 5004 to pool {jed}')
    for t, c, vt in (('pool_template', 'entry', 'smallint(5) unsigned'),
                     ('pool_gameobject', 'pool_entry', 'smallint(5) unsigned')):
        st.sql(f"ALTER TABLE `{t}` MODIFY `{c}` {vt} NOT NULL DEFAULT 0;")
    r = st.rule
    r('creature_movement for missing spawns (LoadCreatureMovement)',
      'DELETE m FROM creature_movement m LEFT JOIN creature c ON c.guid=m.id WHERE c.guid IS NULL;')
    r('creature_addon for missing spawns', 'DELETE a FROM creature_addon a LEFT JOIN creature c USING (guid) WHERE c.guid IS NULL;')
    r('pool members whose spawn does not exist', [
        'DELETE p FROM pool_creature p LEFT JOIN creature c USING (guid) WHERE c.guid IS NULL;',
        'DELETE p FROM pool_gameobject p LEFT JOIN gameobject g USING (guid) WHERE g.guid IS NULL;'])
    r('pool members of pools that do not exist', [
        f'DELETE p FROM `{t}` p LEFT JOIN pool_template t ON t.entry=p.pool_entry WHERE t.entry IS NULL;'
        for t in ('pool_creature', 'pool_gameobject', 'pool_creature_template', 'pool_gameobject_template')] +
      ['DELETE p FROM pool_pool p LEFT JOIN pool_template t ON t.entry=p.pool_id WHERE t.entry IS NULL;',
       'DELETE p FROM pool_pool p LEFT JOIN pool_template t ON t.entry=p.mother_pool WHERE t.entry IS NULL;'])
    empty = ("SELECT entry FROM pool_template t WHERE NOT EXISTS (SELECT 1 FROM pool_creature WHERE pool_entry=t.entry) "
             "AND NOT EXISTS (SELECT 1 FROM pool_gameobject WHERE pool_entry=t.entry) "
             "AND NOT EXISTS (SELECT 1 FROM pool_creature_template WHERE pool_entry=t.entry) "
             "AND NOT EXISTS (SELECT 1 FROM pool_gameobject_template WHERE pool_entry=t.entry) "
             "AND NOT EXISTS (SELECT 1 FROM pool_pool WHERE mother_pool=t.entry)")
    total = 0
    while True:
        st.sql(f'DROP TABLE IF EXISTS tmp_empty; CREATE TABLE tmp_empty AS {empty};')
        n = int(st.one('SELECT COUNT(*) FROM tmp_empty'))
        if not n:
            break
        st.sql('DELETE p FROM pool_pool p JOIN tmp_empty e ON e.entry=p.pool_id; '
               'DELETE t FROM pool_template t JOIN tmp_empty e USING (entry);')
        total += n
    st.sql('DROP TABLE IF EXISTS tmp_empty;')
    note(f'  empty pools (PoolManager: "Pool Id is empty"): {total}')
    r('creature_linking with a missing master or slave', [
        'DELETE l FROM creature_linking l LEFT JOIN creature c ON c.guid=l.guid WHERE c.guid IS NULL;',
        'DELETE l FROM creature_linking l LEFT JOIN creature c ON c.guid=l.master_guid WHERE c.guid IS NULL;'])
    r('game_event_creature_data / game_event_quest for missing spawns or quests', [
        'DELETE d FROM game_event_creature_data d LEFT JOIN creature c USING (guid) WHERE c.guid IS NULL;',
        'DELETE g FROM game_event_quest g LEFT JOIN quest_template q ON q.entry=g.quest WHERE q.entry IS NULL;'])
    r('creature_groups with a missing leader or member', [
        'DELETE g FROM creature_groups g LEFT JOIN creature c ON c.guid=g.leader_guid WHERE c.guid IS NULL;',
        'DELETE g FROM creature_groups g LEFT JOIN creature c ON c.guid=g.member_guid WHERE c.guid IS NULL;'])
    r('creature_groups members on another map than their leader',
      'DELETE g FROM creature_groups g JOIN creature l ON l.guid=g.leader_guid JOIN creature m ON m.guid=g.member_guid '
      'WHERE l.map<>m.map;')
    r('creature_charm_spells for creatures that do not exist (skipped at load)',
      'DELETE s FROM creature_charm_spells s LEFT JOIN creature_template t USING (entry) WHERE t.entry IS NULL;')
    r('locales for missing rows', [
        'DELETE l FROM locales_gameobject l LEFT JOIN gameobject_template t USING (entry) WHERE t.entry IS NULL;',
        'DELETE l FROM locales_creature l LEFT JOIN creature_template t USING (entry) WHERE t.entry IS NULL;',
        'DELETE l FROM locales_item l LEFT JOIN item_template t USING (entry) WHERE t.entry IS NULL;',
        'DELETE l FROM locales_quest l LEFT JOIN quest_template t USING (entry) WHERE t.entry IS NULL;',
        'DELETE l FROM locales_page_text l LEFT JOIN page_text t USING (entry) WHERE t.entry IS NULL;',
        'DELETE l FROM locales_gossip_menu_option l LEFT JOIN gossip_menu_option o USING (menu_id, id) '
        'WHERE o.menu_id IS NULL;'])
    loot = ['creature_loot_template', 'gameobject_loot_template', 'item_loot_template', 'pickpocketing_loot_template',
            'skinning_loot_template', 'disenchant_loot_template', 'fishing_loot_template', 'mail_loot_template',
            'reference_loot_template']
    r('loot references to missing reference loot', [
        f'DELETE l FROM `{t}` l LEFT JOIN (SELECT DISTINCT entry FROM reference_loot_template) r '
        f'ON r.entry=-l.mincountOrRef WHERE l.mincountOrRef<0 AND r.entry IS NULL;' for t in loot])
    r('loot and vendor rows for items that do not exist (skipped at load)', [
        f'DELETE l FROM `{t}` l LEFT JOIN (SELECT DISTINCT entry FROM item_template) i ON i.entry=l.item '
        f'WHERE l.mincountOrRef>=0 AND i.entry IS NULL;' for t in loot] + [
        f'DELETE v FROM `{t}` v LEFT JOIN (SELECT DISTINCT entry FROM item_template) i ON i.entry=v.item '
        f'WHERE i.entry IS NULL;' for t in ('npc_vendor', 'npc_vendor_template')])
    r('collection rows for items that do not exist (skipped at load; Turtle has no such items either)', [
        f'DELETE c FROM `{t}` c LEFT JOIN (SELECT DISTINCT entry FROM item_template) i ON i.entry=c.itemId '
        f'WHERE i.entry IS NULL;' for t in ('collection_mount', 'collection_pet', 'collection_toy')])
    r('creature loot ids without loot (LoadLootTemplates: "not exist but used as loot id")', [
        'UPDATE creature_template t LEFT JOIN (SELECT DISTINCT entry FROM creature_loot_template) l ON l.entry=t.loot_id '
        'SET t.loot_id=0 WHERE t.loot_id<>0 AND l.entry IS NULL;',
        'UPDATE creature_template t LEFT JOIN (SELECT DISTINCT entry FROM pickpocketing_loot_template) l '
        'ON l.entry=t.pickpocket_loot_id SET t.pickpocket_loot_id=0 WHERE t.pickpocket_loot_id<>0 AND l.entry IS NULL;',
        'UPDATE creature_template t LEFT JOIN (SELECT DISTINCT entry FROM skinning_loot_template) l '
        'ON l.entry=t.skinning_loot_id SET t.skinning_loot_id=0 WHERE t.skinning_loot_id<>0 AND l.entry IS NULL;',
        'UPDATE item_template t LEFT JOIN (SELECT DISTINCT entry FROM disenchant_loot_template) l '
        'ON l.entry=t.disenchant_id SET t.disenchant_id=0 WHERE t.disenchant_id<>0 AND l.entry IS NULL;'])
    r('condition ids that do not exist (the core ignores the condition)', [
        f'UPDATE `{t}` x LEFT JOIN conditions c ON c.condition_entry=x.condition_id SET x.condition_id=0 '
        f'WHERE x.condition_id<>0 AND c.condition_entry IS NULL;'
        for t in loot + ['gossip_menu', 'gossip_menu_option', 'npc_vendor', 'npc_vendor_template']])
    spells = int(st.one("SELECT COUNT(*) FROM information_schema.columns WHERE table_schema='out' "
                        "AND table_name='creature_spells' AND column_name LIKE 'spellId\\_%'"))
    r('creature_spells probabilities outside 1..100 (set to 100 at load)', [
        f'UPDATE creature_spells SET probability_{i}=100 WHERE spellId_{i}<>0 '
        f'AND (probability_{i}=0 OR probability_{i}>100);' for i in range(1, spells + 1)])
    r('creature_spells entries whose repeat minimum exceeds the maximum (skipped at load)', [
        f'UPDATE creature_spells SET spellId_{i}=0 WHERE spellId_{i}<>0 AND delayRepeatMin_{i}>delayRepeatMax_{i};'
        for i in range(1, spells + 1)])
    r('creature spell lists, pet spell lists, equipment and gossip menus that do not exist', [
        # LoadCreatureSpells keeps only lists with at least one spell.
        'UPDATE creature_template t LEFT JOIN (SELECT entry FROM creature_spells WHERE '
        'spellId_1+spellId_2+spellId_3+spellId_4+spellId_5+spellId_6+spellId_7+spellId_8>0) s ON s.entry=t.spell_list_id '
        'SET t.spell_list_id=0 WHERE t.spell_list_id<>0 AND s.entry IS NULL;',
        # pet_spell_list_id names a pet_spell_data row (CreatureSpellData.dbc), not creature_spells.
        'UPDATE creature_template t LEFT JOIN (SELECT DISTINCT entry FROM pet_spell_data) s '
        'ON s.entry=t.pet_spell_list_id SET t.pet_spell_list_id=0 WHERE t.pet_spell_list_id<>0 AND s.entry IS NULL;',
        'UPDATE creature_template t LEFT JOIN (SELECT DISTINCT entry FROM creature_equip_template) e '
        'ON e.entry=t.equipment_id SET t.equipment_id=0 WHERE t.equipment_id<>0 AND e.entry IS NULL;',
        'UPDATE creature_template t LEFT JOIN (SELECT DISTINCT entry FROM gossip_menu) g ON g.entry=t.gossip_menu_id '
        'SET t.gossip_menu_id=0 WHERE t.gossip_menu_id<>0 AND g.entry IS NULL;',
        # GameObjectInfo::GetGossipMenuId: questgiver (type 2) data3, goober (type 10) data19
        'UPDATE gameobject_template t LEFT JOIN (SELECT DISTINCT entry FROM gossip_menu) g ON g.entry=t.data3 '
        'SET t.data3=0 WHERE t.type=2 AND t.data3<>0 AND g.entry IS NULL;',
        'UPDATE gameobject_template t LEFT JOIN (SELECT DISTINCT entry FROM gossip_menu) g ON g.entry=t.data19 '
        'SET t.data19=0 WHERE t.type=10 AND t.data19<>0 AND g.entry IS NULL;'])
    # GameObject linked traps (CheckGOLinkedTrapId): button data3, chest data7, spell focus data2,
    # goober data12; a missing or non-trap target is never spawned.
    r('linked trap ids naming no trap gameobject', [
        f'UPDATE gameobject_template t LEFT JOIN gameobject_template x ON x.entry=t.{c} AND x.type=6 '
        f'SET t.{c}=0 WHERE t.type={ty} AND t.{c}<>0 AND x.entry IS NULL;'
        for ty, c in ((1, 'data3'), (3, 'data7'), (8, 'data2'), (10, 'data12'))])
    r('npc_vendor items its vendor template already sells (ignored as duplicates)',
      'DELETE v FROM npc_vendor v JOIN creature_template t ON t.entry=v.entry '
      'JOIN npc_vendor_template vt ON vt.entry=t.vendor_id AND vt.item=v.item;')
    r('npc_vendor_template lists no vendor uses',
      'DELETE vt FROM npc_vendor_template vt WHERE NOT EXISTS '
      '(SELECT 1 FROM creature_template t WHERE t.vendor_id=vt.entry);')
    r('creature auras "0" (no spell; reported as a wrong spell)', [
        "UPDATE creature_template SET auras=NULL WHERE TRIM(auras)='0';",
        "UPDATE creature_addon SET auras=NULL WHERE TRIM(auras)='0';"])
    # TransportMgr compares `transports`.period with the time it computes from the
    # TaxiPathNode.dbc path; Turtle changed paths, so the column gets the computed values
    # (taken from the core's own error message on Turtle's DBCs).
    r('transport periods for Turtle\'s taxi paths', [
        f'UPDATE transports SET period={p} WHERE entry={e};' for e, p in TRANSPORT_PERIODS.items()])
    r('trainer reqlevel equal to the spell level (the default; LoadTrainers: "redundant reqlevel")', [
        f'UPDATE `{t}` n JOIN spell_template s ON s.entry=n.spell AND s.build=(SELECT MAX(build) FROM spell_template s2 '
        f'WHERE s2.entry=s.entry AND s2.build<=5875) SET n.reqlevel=0 WHERE n.reqlevel<>0 AND n.reqlevel=s.spellLevel;'
        for t in ('npc_trainer', 'npc_trainer_template')])
    # BreadcrumbForQuestId comes from VMaNGOS; where Turtle chains the quest itself (next quest,
    # exclusive group, or a quest that needs it first), Turtle's chain stays and the breadcrumb goes.
    r('VMaNGOS breadcrumbs on quests Turtle chains itself', [
        'UPDATE quest_template SET BreadcrumbForQuestId=0 WHERE BreadcrumbForQuestId<>0 '
        'AND (NextQuestId<>0 OR ExclusiveGroup<>0);',
        'UPDATE quest_template b JOIN quest_template q ON ABS(q.PrevQuestId)=b.entry SET b.BreadcrumbForQuestId=0 '
        'WHERE b.BreadcrumbForQuestId<>0;'])
    r('quest reputation factions with no reputation value (never rewarded)', [
        f'UPDATE quest_template SET RewRepFaction{i}=0 WHERE RewRepFaction{i}<>0 AND RewRepValue{i}=0;'
        for i in range(1, 6)])
    r('item corrections made at load (BuyCount 0 -> 1, unknown reputation faction -> 0, empty entry 0)', [
        'UPDATE item_template SET buy_count=1 WHERE buy_count=0;',
        'UPDATE item_template i LEFT JOIN faction f ON f.id=i.required_reputation_faction SET i.required_reputation_faction=0 '
        'WHERE i.required_reputation_faction<>0 AND f.id IS NULL;',
        "DELETE FROM item_template WHERE entry=0 AND name='';"])
    r('disenchant loot ids on items that cannot be disenchanted (removed at load)',
      'UPDATE item_template SET disenchant_id=0 WHERE disenchant_id<>0 '
      'AND (quality NOT BETWEEN 2 AND 4 OR class NOT IN (2, 4));')
    # LoadEquipmentTemplates: only weapons, shields, ranged, held-in-hand items and relics.
    r('creature_equip_template items that are no hand items (forced to 0)', [
        f'UPDATE creature_equip_template e LEFT JOIN (SELECT DISTINCT entry FROM item_template '
        f'WHERE inventory_type IN (13, 14, 15, 17, 21, 22, 23, 25, 26, 28)) i ON i.entry=e.item{n} '
        f'SET e.item{n}=0 WHERE e.item{n}<>0 AND i.entry IS NULL;' for n in (1, 2, 3)])
    r('inhabit_type outside 1..7 (set to anywhere at load)',
      'UPDATE creature_template SET inhabit_type=7 WHERE inhabit_type=0 OR inhabit_type>7;')
    r('creature_groups_entry_limit for leaders without a group (LoadCreatureGroups: "Bad leader guid")',
      'DELETE l FROM creature_groups_entry_limit l WHERE NOT EXISTS '
      '(SELECT 1 FROM creature_groups g JOIN creature c ON c.guid=g.leader_guid WHERE g.leader_guid=l.leader_guid);')
    # ScriptMgr::CheckScriptTargets: TARGET_T_CREATURE_WITH_GUID (11) / GAMEOBJECT_WITH_GUID (14)
    # naming no spawn makes the core skip the line.
    r('script lines targeting a spawn that does not exist (skipped at load)', [
        f'DELETE s FROM `{t}` s WHERE (s.target_type=11 AND NOT EXISTS (SELECT 1 FROM creature c WHERE c.guid=s.target_param1)) '
        f'OR (s.target_type=14 AND NOT EXISTS (SELECT 1 FROM gameobject g WHERE g.guid=s.target_param1));'
        for t in SCRIPT_COMMAND_TABLES])
    r('creature_ai_events actions naming a missing script (ignored at load)', [
        f'UPDATE creature_ai_events e LEFT JOIN (SELECT DISTINCT id FROM creature_ai_scripts) s ON s.id=e.action{i}_script '
        f'SET e.action{i}_script=0 WHERE e.action{i}_script<>0 AND s.id IS NULL;' for i in (1, 2, 3)])
    # Generic scripts Turtle's lines start (summon script, START_SCRIPT) that only VMaNGOS has.
    refs = ' UNION '.join([f'SELECT dataint2 i FROM `{t}` WHERE command=10 AND dataint2>0' for t in SCRIPT_COMMAND_TABLES] +
                          [f'SELECT `{c}` FROM `{t}` WHERE command=39 AND `{c}`>0' for t in SCRIPT_COMMAND_TABLES
                           for c in ('datalong', 'datalong2', 'datalong3', 'datalong4')])
    r('generic scripts Turtle refers to, taken from VMaNGOS',
      f'INSERT INTO generic_scripts SELECT v.* FROM vm.generic_scripts v WHERE v.id IN (SELECT i FROM ({refs}) u) '
      f'AND NOT EXISTS (SELECT 1 FROM generic_scripts g WHERE g.id=v.id);')
    r('AI event repeat flags the core removes (one-shot event types; percent events without timers)', [
        'UPDATE creature_ai_events SET event_flags=event_flags & ~1 WHERE event_flags & 1 AND event_type IN (4, 6, 7, 21, 30);',
        'UPDATE creature_ai_events SET event_flags=event_flags & ~1 WHERE event_flags & 1 AND event_type IN (2, 3, 12, 18) '
        'AND event_param3=0 AND event_param4=0;'])
    r('creature_ai_events of creatures that do not exist (skipped)',
      'DELETE e FROM creature_ai_events e LEFT JOIN creature_template t ON t.entry=e.creature_id WHERE t.entry IS NULL;')
    r('quest corrections made at load (missing kill/use targets, next quest in chain, spillover bits)', [
        *[f'UPDATE quest_template q SET q.ReqCreatureOrGOId{i}=0 WHERE q.ReqCreatureOrGOId{i}>0 AND NOT EXISTS '
          f'(SELECT 1 FROM creature_template t WHERE t.entry=q.ReqCreatureOrGOId{i});' for i in range(1, 5)],
        *[f'UPDATE quest_template q SET q.ReqCreatureOrGOId{i}=0 WHERE q.ReqCreatureOrGOId{i}<0 AND NOT EXISTS '
          f'(SELECT 1 FROM gameobject_template t WHERE t.entry=-q.ReqCreatureOrGOId{i});' for i in range(1, 5)],
        *[f'UPDATE quest_template SET ReqCreatureOrGOCount{i}=0 WHERE ReqCreatureOrGOId{i}=0 AND ReqCreatureOrGOCount{i}<>0;'
          for i in range(1, 5)],
        'UPDATE quest_template q SET q.NextQuestInChain=0 WHERE q.NextQuestInChain<>0 AND NOT EXISTS '
        '(SELECT 1 FROM quest_template n WHERE n.entry=q.NextQuestInChain);',
        *[f'UPDATE quest_template SET RewRepSpilloverMask=RewRepSpilloverMask & ~{1 << (i - 1)} '
          f'WHERE RewRepFaction{i}=0 AND RewRepSpilloverMask & {1 << (i - 1)};' for i in range(1, 6)]])
    r('spell_proc_event procFlags equal to the spell\'s own (0 means "use the spell\'s")',
      'UPDATE spell_proc_event p JOIN spell_template s ON s.entry=p.entry AND s.build=(SELECT MAX(build) FROM '
      'spell_template s2 WHERE s2.entry=s.entry AND s2.build<=5875) SET p.procFlags=0 '
      'WHERE p.procFlags<>0 AND p.procFlags=s.procFlags;')
    r('rows naming spawns, creatures or gameobjects that do not exist (skipped at load)', [
        'DELETE n FROM npc_gossip n LEFT JOIN creature c ON c.guid=n.npc_guid WHERE c.guid IS NULL;',
        'DELETE r FROM item_required_target r LEFT JOIN creature_template t ON t.entry=r.target_entry WHERE t.entry IS NULL;',
        'DELETE r FROM gameobject_questrelation r LEFT JOIN gameobject_template t ON t.entry=r.id WHERE t.entry IS NULL;',
        'DELETE r FROM gameobject_involvedrelation r LEFT JOIN gameobject_template t ON t.entry=r.id WHERE t.entry IS NULL;',
        'DELETE a FROM areatrigger_tavern a LEFT JOIN areatrigger_template t ON t.id=a.id WHERE t.id IS NULL;'])
    r('gossip options leading to a menu that does not exist (the core ignores the link)',
      'UPDATE gossip_menu_option o LEFT JOIN (SELECT DISTINCT entry FROM gossip_menu) g ON g.entry=o.action_menu_id '
      'SET o.action_menu_id=0 WHERE o.action_menu_id>0 AND g.entry IS NULL;')
    r('area trigger conditions that do not exist',
      'UPDATE areatrigger_template a LEFT JOIN conditions c ON c.condition_entry=a.condition_id SET a.condition_id=0 '
      'WHERE a.condition_id<>0 AND c.condition_entry IS NULL;')
    r('item pages that do not exist',
      'UPDATE item_template i LEFT JOIN page_text p ON p.entry=i.page_text SET i.page_text=0 '
      'WHERE i.page_text<>0 AND p.entry IS NULL;')
    # LootGroup::Verify: a group's chances must not add up to more than 101 %; scaled as the
    # core's own fix suggests (otherwise the last items of the group could never drop).
    r('loot groups whose chances add up to more than 101 % (scaled to 100)', [
        f'UPDATE `{t}` l JOIN (SELECT entry, groupid, SUM(ChanceOrQuestChance) s FROM `{t}` WHERE groupid>0 '
        f'AND ChanceOrQuestChance>0 GROUP BY entry, groupid HAVING s>101) g USING (entry, groupid) '
        f'SET l.ChanceOrQuestChance=l.ChanceOrQuestChance*100/g.s WHERE l.ChanceOrQuestChance>0;' for t in loot])
    # CreatureEventAI starts its scripts directly (ScriptCommandStartDirect): delays never apply.
    r('creature_ai_scripts delays (not supported; the lines run at once)',
      'UPDATE creature_ai_scripts SET delay=0 WHERE delay<>0;')
    r('battleground player loot ids without reference loot (set to 0 at load)',
      'UPDATE battleground_template b LEFT JOIN (SELECT DISTINCT entry FROM reference_loot_template) r '
      'ON r.entry=b.player_loot_id SET b.player_loot_id=0 WHERE b.player_loot_id<>0 AND r.entry IS NULL;')
    # SpellMgr: script targets need an implicit target the core can fill; 4170 has none.
    r('spell_script_target rows of spells without a script target (skipped)',
      'DELETE FROM spell_script_target WHERE entry=4170;')
    # Texts the core's code asks for by id: VMaNGOS's rows where Turtle has none (Turtle's own rows stay).
    r("VMaNGOS's mangos_string and broadcast_text rows that Turtle lacks (the core's code uses them)", [
        'INSERT INTO mangos_string SELECT v.* FROM vm.mangos_string v LEFT JOIN mangos_string m ON m.entry=v.entry '
        'WHERE m.entry IS NULL;',
        'INSERT INTO broadcast_text SELECT v.* FROM vm.broadcast_text v LEFT JOIN broadcast_text b ON b.entry=v.entry '
        'WHERE b.entry IS NULL;'])
    # Unit::UpdateModelData: a display without bounding radius gets 1.5 yd radius and reach (Tortoise
    # does the same without logging).
    r('display info without bounding radius (1.5 yd radius and reach, as the core falls back to)',
      'UPDATE creature_display_info_addon SET bounding_radius=1.5, combat_reach=1.5 WHERE bounding_radius=0;')
    # CreatureEventAI with an empty event map does nothing an AI without a name would not; the core
    # then picks the AI it picks for any creature without one (guard, critter, aggressor, ...).
    r('EventAI on creatures without events (no AI name)',
      "UPDATE creature_template t SET t.ai_name='' WHERE t.ai_name='EventAI' AND NOT EXISTS "
      "(SELECT 1 FROM creature_ai_events e WHERE e.creature_id=t.entry);")
    # WaypointMovementGenerator::LoadPath: without a path for the spawn or its entry it stays put.
    r('waypoint spawns without a path (idle, as the core leaves them)',
      'UPDATE creature c SET c.movement_type=0, c.wander_distance=0 WHERE c.movement_type=2 '
      'AND NOT EXISTS (SELECT 1 FROM creature_movement m WHERE m.id=c.guid) '
      'AND NOT EXISTS (SELECT 1 FROM creature_movement_template m WHERE m.entry IN (c.id, c.id2, c.id3, c.id4, c.id5) AND m.entry<>0);')
    r('npc_trainer rows of creatures without the trainer flag (ignored)',
      'DELETE n FROM npc_trainer n JOIN creature_template t ON t.entry=n.entry WHERE NOT (t.npc_flags & 16);')
    r('spawn movement corrected as at load (idle with wander distance, random without)', [
        'UPDATE creature SET wander_distance=0 WHERE movement_type=0 AND wander_distance<>0;',
        'UPDATE creature SET movement_type=0 WHERE movement_type=1 AND wander_distance=0;'])
    # LoadCreatures checks every entry a spawn can pick (id..id5), against the latest patch row.
    latest = ('(SELECT t.* FROM creature_template t WHERE t.patch=(SELECT MAX(patch) FROM creature_template t2 '
              'WHERE t2.entry=t.entry))')
    ids = 't.entry IN (c.id, c.id2, c.id3, c.id4, c.id5) AND t.entry<>0'
    r('spawn mana below 100 % for creatures that regenerate mana (set to 100 at load)',
      f'UPDATE creature c SET c.mana_percent=100 WHERE c.mana_percent<100 AND EXISTS '
      f'(SELECT 1 FROM {latest} t WHERE {ids} AND t.unit_class<>1 AND NOT (t.static_flags1 & 1024));')
    r('spawn health below 100 % for living creatures that regenerate health (set to 100 at load)',
      f'UPDATE creature c SET c.health_percent=100 WHERE c.health_percent<100 AND NOT (c.spawn_flags & 128) AND EXISTS '
      f'(SELECT 1 FROM {latest} t WHERE {ids} AND NOT (t.static_flags1 & 1024));')
