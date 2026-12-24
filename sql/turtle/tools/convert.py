#!/usr/bin/env python3
"""Convert TortoiseWoW's world database (tw_world) to the VMaNGOS schema.

convert.py [--container NAME] [--password PW] [--report FILE]

Works inside one scratch MariaDB (default container vm-p2-scratch) that holds:
  tw   copy of Tortoise's tw_world
  v19  VMaNGOS's world as of Turtle's fork (world_full_05_october_2019 plus the
       world migrations up to 2019-12-10)
  vm   current VMaNGOS world (the `mangos` database of the test stack)
and writes `out`: Turtle's data in vm's schema. Nothing outside the scratch
container is touched. Rules (PLAN.md, phase 2):

- Shared columns keep Turtle's values.
- Columns VMaNGOS added take VMaNGOS's value for the same row where VMaNGOS has
  that row, otherwise their default.
- Where VMaNGOS replaced columns by a new model (creature stats, creature
  flags, displays), a creature Turtle never changed since the fork (tw == v19)
  takes VMaNGOS's current values; a creature Turtle changed or added gets
  values computed from Turtle's columns.
- Enum values VMaNGOS renumbered after the fork are translated.
- Turtle-only tables the code reads are copied; client DBC dumps are not.
"""
import argparse, subprocess, sys

ap = argparse.ArgumentParser()
ap.add_argument('--container', default='vm-p2-scratch')
ap.add_argument('--password', default='scratch')
ap.add_argument('--report', default=None)
ap.add_argument('--contained-until', default='99999999999999',
                help='newest tortoise-1181 world migration whose content Turtle\'s data already holds')
ap.add_argument('--heldback-dir', default=None, help='write the held-back Turtle data here as SQL')
ap.add_argument('--vmangos-src', default=None, help='VMaNGOS src/ of the core the dump is for (script names)')
ap.add_argument('--migrations', default=None,
                help='sql/migrations of tortoise-1181: its world migrations count as contained in the dump')
args = ap.parse_args()

report = []


def note(msg):
    report.append(msg)
    print(msg, flush=True)


def sql(stmt, db='out', fetch=False):
    cmd = ['docker', 'exec', '-i', args.container, 'mariadb', '-uroot', f'-p{args.password}',
           '--batch', '--skip-column-names', '--max-allowed-packet=256M', db]
    pre = "SET SESSION sql_mode='STRICT_ALL_TABLES,NO_ENGINE_SUBSTITUTION'; SET SESSION group_concat_max_len=1000000;\n"
    r = subprocess.run(cmd, input=pre + stmt, capture_output=True, text=True)
    if r.returncode:
        sys.exit(f'SQL failed: {r.stderr.strip()}\n--- statement ---\n{stmt[:3000]}')
    if fetch:
        return [line.split('\t') for line in r.stdout.splitlines()]
    return r.stdout


def columns(db, table):
    rows = sql(f"SELECT column_name, column_type, is_nullable, IFNULL(column_default,'<NULL>'), extra "
               f"FROM information_schema.columns WHERE table_schema='{db}' AND table_name='{table}' "
               f"ORDER BY ordinal_position", 'information_schema', True)
    return {r[0]: r for r in rows}


def tables(db):
    return [r[0] for r in sql(f"SELECT table_name FROM information_schema.tables WHERE table_schema='{db}' "
                              f"AND table_type='BASE TABLE' ORDER BY 1", 'information_schema', True)]


def count(db, table):
    return int(sql(f'SELECT COUNT(*) FROM `{table}`', db, True)[0][0])


def q(names):
    return ', '.join(f'`{c}`' for c in names)


# --------------------------------------------------------------------------- tables
TW, VM = set(tables('tw')), set(tables('vm'))

# Turtle-only tables that Turtle's code or TortoiseBots reads (the rest are
# empty client DBC dumps or runtime data that does not belong in a world dump).
TW_ONLY_KEEP = sorted(t for t in TW - VM if t.startswith('ai_')) + [
    'cartographer', 'chat_channels', 'collection_mount', 'collection_pet', 'collection_toy',
    'custom_character_skins', 'custom_graveyards', 'custom_merchant', 'daily_quest_timer',
    'dynamic_visibility_template', 'gm_ticket_template', 'item_transmogrify_template', 'itemextendedcost',
    'miraclerace_checkpoint', 'miraclerace_creaturespool', 'miraclerace_gameobject', 'module_string',
    'module_string_locale', 'object_scaling', 'quest_cast_objective', 'shop_categories', 'shop_items',
    'skill_race_class_info_mod', 'taxipathnode', 'tortoise_bots_hire_gear']
# spell_affect is not copied either: its masks go into spell_template (see "Class masks" below).
TW_ONLY_DROPPED_NONEMPTY = ['player_census', 'warden_checks', 'scripted_areatrigger', 'migrations']

# Turtle columns kept as extra columns, only in tables VMaNGOS loads by column
# name (tables read with SELECT * must match the VMaNGOS schema exactly).
KEEP_EXTRA = {
    'creature_template': ['unit_flags', 'dynamic_flags', 'type_flags', 'phase_quest_id'],
    'gameobject_template': ['phase_quest_id'],
    'item_template': ['script_name'],
}

# Turtle's ContentPhase (Elysium's patch bundling) to VMaNGOS's WowPatch.
PHASE_TO_PATCH = 'CASE {c} WHEN 0 THEN 0 WHEN 1 THEN 4 WHEN 2 THEN 7 WHEN 3 THEN 9 ELSE 10 END'

SCRIPT_TABLES = ['creature_ai_scripts', 'creature_movement_scripts', 'creature_spells_scripts', 'event_scripts',
                 'generic_scripts', 'gossip_scripts', 'gameobject_scripts', 'spell_scripts', 'quest_end_scripts',
                 'quest_start_scripts']

SPECIAL = {'creature_template', 'creature_equip_template', 'faction', 'areatrigger_template', 'areatrigger_teleport',
           'game_event', 'pet_levelstats', 'spell_threat', 'quest_template', 'gameobject_template', 'warden_scans',
           'migrations', 'map_template', 'creature_display_info_addon', 'creature_charm_spells'}

note('== Schema')
sql('DROP DATABASE IF EXISTS `out`; CREATE DATABASE `out` DEFAULT CHARSET utf8 COLLATE utf8_general_ci;', 'mysql')
for t in sorted(VM):
    sql(f'CREATE TABLE `out`.`{t}` LIKE `vm`.`{t}`;', 'mysql')
for t in TW_ONLY_KEEP:
    sql(f'CREATE TABLE `out`.`{t}` LIKE `tw`.`{t}`; INSERT INTO `out`.`{t}` SELECT * FROM `tw`.`{t}`;', 'mysql')
for t, cols in KEEP_EXTRA.items():
    twc = columns('tw', t)
    for c in cols:
        _, ctype, nullable, default, _ = twc[c]
        d = '' if default == '<NULL>' else f" DEFAULT {default}"
        sql(f"ALTER TABLE `{t}` ADD COLUMN `{c}` {ctype} {'NULL' if nullable == 'YES' else 'NOT NULL'}{d};")
note(f'{len(VM)} VMaNGOS tables, {len(TW_ONLY_KEEP)} Turtle-only tables copied: {", ".join(TW_ONLY_KEEP)}')
dropped = sorted(t for t in TW - VM if t not in TW_ONLY_KEEP)
note(f'{len(dropped)} Turtle-only tables left out (client DBC dumps, empty or runtime tables); '
     f'non-empty ones: {", ".join(t for t in dropped if count("tw", t))}')


# --------------------------------------------------------------------------- generic copy
def build_value(t, c, vmcols):
    """Value for a VMaNGOS-only column of a Turtle row (None: use the default)."""
    if c == 'build' and vmcols[c][3] == '<NULL>':
        return '5875'
    return None


def generic_copy(t):
    twc, vmc = columns('tw', t), columns('vm', t)
    extra = KEEP_EXTRA.get(t, [])
    common = [c for c in vmc if c in twc] + extra
    vm_only = [c for c in vmc if c not in twc]
    tw_only = [c for c in twc if c not in vmc and c not in extra]
    dst, src = list(common), [f'`{c}`' for c in common]
    for c in vm_only:
        v = build_value(t, c, vmc)
        if v is not None:
            dst.append(c)
            src.append(v)
    sql(f'INSERT INTO `{t}` ({q(dst)}) SELECT {", ".join(src)} FROM `tw`.`{t}`;')
    n_tw, n_out = count('tw', t), count('out', t)
    if n_tw != n_out:
        note(f'  {t}: {n_tw} Turtle rows, {n_out} written')
    return vm_only, tw_only


INT_BITS = {'tinyint': 8, 'smallint': 16, 'mediumint': 24, 'int': 32, 'bigint': 64}


def int_range(ctype):
    base = ctype.split('(')[0]
    if base not in INT_BITS:
        return None
    bits = INT_BITS[base]
    return (0, 2 ** bits - 1) if 'unsigned' in ctype else (-2 ** (bits - 1), 2 ** (bits - 1) - 1)


def type_for(lo, hi):
    for base, bits in INT_BITS.items():
        if lo >= 0 and hi <= 2 ** bits - 1:
            return f'{base}({ {8: 3, 16: 5, 24: 8, 32: 10, 64: 20}[bits] }) unsigned'
        if lo >= -2 ** (bits - 1) and hi <= 2 ** (bits - 1) - 1:
            return f'{base}({ {8: 4, 16: 6, 24: 9, 32: 11, 64: 20}[bits] })'


note('== Columns widened for Turtle data (VMaNGOS column too narrow)')
widened = []
for t in sorted(TW & VM):
    twc, vmc = columns('tw', t), columns('vm', t)
    for c in vmc:
        if c not in twc or twc[c][1] == vmc[c][1]:
            continue
        vr = int_range(vmc[c][1])
        if not vr or not int_range(twc[c][1]):
            continue
        lo, hi = sql(f'SELECT IFNULL(MIN(`{c}`),0), IFNULL(MAX(`{c}`),0) FROM `tw`.`{t}`', fetch=True)[0]
        lo, hi = int(lo), int(hi)
        if vr[0] <= lo and hi <= vr[1]:
            continue
        ntype = type_for(min(lo, vr[0]), max(hi, vr[1]))
        _, _, nullable, default, extra = vmc[c]
        d = '' if default == '<NULL>' else f" DEFAULT {default}"
        sql(f"ALTER TABLE `{t}` MODIFY `{c}` {ntype} {'NULL' if nullable == 'YES' else 'NOT NULL'}{d} {extra};")
        widened.append(f'{t}.{c} {vmc[c][1]} -> {ntype} (Turtle {lo}..{hi})')
for w in widened:
    note('  ' + w)

note('== Shared tables (Turtle data, VMaNGOS schema)')
shared = sorted((TW & VM) - SPECIAL)
for t in shared:
    vm_only, tw_only = generic_copy(t)
    if vm_only or tw_only:
        note(f'  {t}: VMaNGOS-only columns at default: {vm_only or "-"}; Turtle columns dropped: {tw_only or "-"}')

note('== VMaNGOS-only tables (VMaNGOS data)')
for t in sorted(VM - TW - SPECIAL):
    sql(f'INSERT INTO `{t}` SELECT * FROM `vm`.`{t}`;')
    note(f'  {t}: {count("out", t)} rows')

# --------------------------------------------------------------------------- special tables
note('== creature_template')
# Turtle's flags_extra bits (Tortoise Creature.h) and where VMaNGOS keeps them now
# (20231118120957, 20240331210907, 20240401203906): (bit, target column, target bit).
FLAGS_EXTRA_MAP = [
    (0x00000001, 'static_flags2', 0x00000004),  # INSTANCE_BIND -> LOCK_TAPPERS_TO_RAID_ON_DEATH
    (0x00000002, 'flags_extra', 0x00000002),    # NO_AGGRO
    (0x00000004, 'flags_extra', 0x00000004),    # NO_PARRY
    (0x00000008, 'static_flags1', 0x08000000),  # SUMMON_GUARD -> CALLS_GUARDS
    (0x00000010, 'flags_extra', 0x00000010),    # NO_BLOCK
    (0x00000020, 'static_flags2', 0x00000010),  # NO_CRUSH -> NO_CRUSHING_BLOWS
    (0x00000040, 'static_flags1', 0x20000000),  # FIXED_Z -> FLOATING
    (0x00000080, 'flags_extra', 0x00000080),    # INVISIBLE
    (0x00000200, 'static_flags2', 0x00000002),  # AGGRO_ZONE -> FORCE_RAID_COMBAT
    (0x00000400, 'flags_extra', 0x00000400),    # GUARD
    (0x00000800, 'flags_extra', 0x00000800),    # NO_THREAT_LIST
    (0x00001000, 'flags_extra', 0x00001000),    # KEEP_POSITIVE_AURAS_ON_EVADE
    (0x00002000, 'flags_extra', 0x00002000),    # ALWAYS_CRUSH
    (0x00008000, 'flags_extra', 0x00008000),    # CHASE_GEN_NO_BACKING
    (0x00010000, 'flags_extra', 0x00010000),    # NO_ASSIST
    (0x00020000, 'flags_extra', 0x00020000),    # NO_TARGET
    (0x00040000, 'flags_extra', 0x00040000),    # ONLY_VISIBLE_TO_FRIENDLY
    (0x00080000, 'static_flags1', 0x00400000),  # PVP -> PVP_ENABLING
    (0x00100000, 'flags_extra', 0x00080000),    # CAN_ASSIST
    (0x00200000, 'static_flags1', 0x80000000),  # LARGE_AOI
    (0x00400000, 'flags_extra', 0x00000100),    # GIGANTIC_AOI
    (0x00800000, 'flags_extra', 0x00000200),    # INFINITE_AOI
    (0x01000000, 'flags_extra', 0x00000020),    # NO_MOVEMENT_PAUSE
    (0x02000000, 'flags_extra', 0x00000040),    # ALWAYS_RUN
    (0x04000000, 'flags_extra', 0x00000008),    # NO_UNREACHABLE_EVADE
    (0x08000000, 'flags_extra', 0x00004000),    # APPEAR_DEAD
    (0x10000000, 'flags_extra', 0x00000001),    # NO_LEASH_EVADE
    (0x20000000, 'static_flags1', 0x00000800),  # DESPAWN_INSTANTLY
]
# Other Turtle columns VMaNGOS turned into static flags (20240331210907).
COLUMN_FLAG_MAP = [
    ('unit_flags', 0x00000100, 'static_flags1', 0x00000020),  # IMMUNE_TO_PLAYER
    ('unit_flags', 0x00000200, 'static_flags1', 0x00000040),  # IMMUNE_TO_NPC
    ('unit_flags', 0x02000000, 'static_flags1', 0x00000200),  # NOT_SELECTABLE -> UNINTERACTIBLE
    ('unit_flags', 0x00008000, 'static_flags1', 0x10000000),  # USE_SWIM_ANIMATION -> CAN_SWIM
    ('type_flags', 0x00000001, 'static_flags1', 0x00000010),  # TAMEABLE
    ('type_flags', 0x00000002, 'static_flags1', 0x00200000),  # VISIBLE_TO_GHOSTS
    ('type_flags', 0x00000004, 'static_flags1', 0x00010000),  # RAID_BOSS_MOB
    ('type_flags', 0x00000008, 'static_flags1', 0x00800000),  # DO_NOT_PLAY_WOUND_ANIM
    ('type_flags', 0x00000010, 'static_flags1', 0x01000000),  # NO_FACTION_TOOLTIP
    ('type_flags', 0x00000020, 'static_flags1', 0x40000000),  # MORE_AUDIBLE
    ('type_flags', 0x00000040, 'static_flags2', 0x00000008),  # NO_HARMFUL_VERTEX_COLORING
]
derived = {'static_flags1': 0, 'static_flags2': 0, 'flags_extra': 0}
for _, col, bit in FLAGS_EXTRA_MAP:
    derived[col] |= bit
for _, _, col, bit in COLUMN_FLAG_MAP:
    derived[col] |= bit
derived['static_flags1'] |= 0x00000400  # NO_AUTOMATIC_REGEN from regeneration != 3

twc, vmc = columns('tw', 'creature_template'), columns('vm', 'creature_template')
extra = KEEP_EXTRA['creature_template']
common = [c for c in vmc if c in twc and c != 'patch']
# Work table: Turtle's rows with the VMaNGOS row (patch 10 view) and the 2019 row beside them.
sql("""
DROP TABLE IF EXISTS tmp_ct;
CREATE TABLE tmp_ct ENGINE=InnoDB AS SELECT t.*, 0 AS has_vm, 0 AS stats_same, 0 AS flags_same, 0 AS disp_same,
  CAST(NULL AS DOUBLE) AS f_health, CAST(NULL AS DOUBLE) AS f_mana, CAST(NULL AS DOUBLE) AS f_armor,
  CAST(NULL AS DOUBLE) AS f_damage FROM tw.creature_template t;
ALTER TABLE tmp_ct ADD PRIMARY KEY (entry);
DROP TABLE IF EXISTS tmp_vm_ct;
CREATE TABLE tmp_vm_ct ENGINE=InnoDB AS SELECT v.* FROM vm.creature_template v
  WHERE v.patch=(SELECT MAX(patch) FROM vm.creature_template v2 WHERE v2.entry=v.entry AND v2.patch<=10);
ALTER TABLE tmp_vm_ct ADD PRIMARY KEY (entry);
DROP TABLE IF EXISTS tmp_v19_ct;
CREATE TABLE tmp_v19_ct ENGINE=InnoDB AS SELECT v.* FROM v19.creature_template v
  WHERE v.patch=(SELECT MAX(patch) FROM v19.creature_template v2 WHERE v2.entry=v.entry AND v2.patch<=10);
ALTER TABLE tmp_v19_ct ADD PRIMARY KEY (entry);
UPDATE tmp_ct t JOIN tmp_vm_ct v USING (entry) SET t.has_vm=1;
UPDATE tmp_ct t JOIN tmp_vm_ct v USING (entry) JOIN tmp_v19_ct o USING (entry) SET
  t.stats_same = (t.level_min<=>o.level_min AND t.level_max<=>o.level_max AND t.rank<=>o.rank
    AND t.unit_class<=>o.unit_class AND o.health_max>0 AND o.dmg_max>0),
  t.f_health = t.health_max/o.health_max,
  t.f_mana = IF(o.mana_max>0, t.mana_max/o.mana_max, IF(t.mana_max>0, NULL, 1)),
  t.f_armor = IF(o.armor>0, t.armor/o.armor, IF(t.armor>0, NULL, 1)),
  t.f_damage = ((t.dmg_min+t.dmg_max)*t.dmg_multiplier)/((o.dmg_min+o.dmg_max)*o.dmg_multiplier),
  t.flags_same = (t.unit_flags<=>o.unit_flags AND t.type_flags<=>o.type_flags AND t.flags_extra<=>o.flags_extra
    AND t.regeneration<=>o.regeneration),
  t.disp_same = (t.display_id1<=>o.display_id1 AND t.display_id2<=>o.display_id2 AND t.display_id3<=>o.display_id3
    AND t.display_id4<=>o.display_id4 AND t.scale<=>o.scale);
""")
stats = sql('SELECT COUNT(*), SUM(has_vm), SUM(stats_same), SUM(flags_same), SUM(disp_same) FROM tmp_ct', fetch=True)[0]
note(f'  {stats[0]} Turtle creatures, {stats[1]} also in VMaNGOS; same level, class and rank as at the fork '
     f'(VMaNGOS multipliers times Turtle\'s change): {stats[2]}; unchanged since the fork: '
     f'flags {stats[3]}, displays {stats[4]}')


sql(f"INSERT INTO creature_template (patch, {q(common + extra)}) SELECT 0, {q(common + extra)} FROM tmp_ct;")
sql("UPDATE creature_template c JOIN tmp_ct t USING (entry) SET c.pet_family=t.beast_family;")

# Unit class: VMaNGOS has base stats for warrior, paladin and mage only.
sql("""
UPDATE creature_template c JOIN tmp_vm_ct v USING (entry) SET c.unit_class=v.unit_class
  WHERE c.unit_class NOT IN (1,2,8);
UPDATE creature_template c JOIN tmp_ct t USING (entry)
  SET c.unit_class=IF(t.mana_max>0, 8, 1) WHERE c.unit_class NOT IN (1,2,8);
""")

# Tortoise takes mana from the template whatever the class, VMaNGOS from the class, and
# warriors have none. Turtle's own creatures with class 1 and mana become class 2, whose other
# stats are closest to the warrior's (migration 20261224100200). VMaNGOS's keep their class.
note('  Turtle creatures with mana and class 1, now class 2: %s' % sql("""
SELECT COUNT(*) FROM creature_template c JOIN tmp_ct t USING (entry) LEFT JOIN tmp_vm_ct v USING (entry)
  WHERE c.unit_class=1 AND t.mana_max>0 AND v.entry IS NULL""", fetch=True)[0][0])
sql("""
UPDATE creature_template c JOIN tmp_ct t USING (entry) LEFT JOIN tmp_vm_ct v USING (entry)
  SET c.unit_class=2 WHERE c.unit_class=1 AND t.mana_max>0 AND v.entry IS NULL;
""")

# Stats.
sql("""
UPDATE creature_template c JOIN tmp_ct t USING (entry) JOIN tmp_vm_ct v USING (entry)
  SET c.unit_class=v.unit_class, c.level_min=v.level_min, c.level_max=v.level_max,
      c.health_multiplier=v.health_multiplier*t.f_health, c.mana_multiplier=v.mana_multiplier*t.f_mana,
      c.armor_multiplier=v.armor_multiplier*t.f_armor, c.damage_multiplier=v.damage_multiplier*t.f_damage,
      c.damage_variance=v.damage_variance, c.damage_school=t.dmg_school
  WHERE t.stats_same AND t.f_mana IS NOT NULL AND t.f_armor IS NOT NULL;
UPDATE tmp_ct SET stats_same=0 WHERE f_mana IS NULL OR f_armor IS NULL;
UPDATE creature_template c JOIN tmp_ct t USING (entry)
  JOIN vm.creature_classlevelstats hi ON hi.class=c.unit_class AND hi.level=LEAST(GREATEST(c.level_max,1),63)
  JOIN vm.creature_classlevelstats mid ON mid.class=c.unit_class
       AND mid.level=LEAST(GREATEST(ROUND((c.level_min+c.level_max)/2),1),63)
  SET c.health_multiplier = IF(hi.health>0 AND t.health_max>0, t.health_max/hi.health, 1),
      c.mana_multiplier = IF(hi.mana>0, t.mana_max/hi.mana, 1),
      c.armor_multiplier = IF(mid.armor>0, t.armor/mid.armor, IF(t.armor>0, 1, 0)),
      c.damage_multiplier = IF(mid.melee_damage>0, (t.dmg_min+t.dmg_max)/2*t.dmg_multiplier/mid.melee_damage, 1),
      c.damage_variance = IF(t.dmg_min+t.dmg_max>0, ABS(t.dmg_max-t.dmg_min)/(t.dmg_max+t.dmg_min), 0.14),
      c.damage_school = t.dmg_school
  WHERE NOT t.stats_same;
""")

# Flags.
fe_expr = ' | '.join(f"IF(t.flags_extra & {b}, {tb}, 0)" for b, col, tb in FLAGS_EXTRA_MAP if col == 'flags_extra')
s1 = [f"IF(t.flags_extra & {b}, {tb}, 0)" for b, col, tb in FLAGS_EXTRA_MAP if col == 'static_flags1'] + \
     [f"IF(t.{c} & {b}, {tb}, 0)" for c, b, col, tb in COLUMN_FLAG_MAP if col == 'static_flags1'] + \
     ["IF(t.regeneration <> 3, 1024, 0)"]
s2 = [f"IF(t.flags_extra & {b}, {tb}, 0)" for b, col, tb in FLAGS_EXTRA_MAP if col == 'static_flags2'] + \
     [f"IF(t.{c} & {b}, {tb}, 0)" for c, b, col, tb in COLUMN_FLAG_MAP if col == 'static_flags2']
sql(f"""
UPDATE creature_template c JOIN tmp_ct t USING (entry) JOIN tmp_vm_ct v USING (entry)
  SET c.static_flags1=v.static_flags1, c.static_flags2=v.static_flags2, c.flags_extra=v.flags_extra,
      c.immunity_flags=v.immunity_flags
  WHERE t.flags_same;
UPDATE creature_template c JOIN tmp_ct t USING (entry) LEFT JOIN tmp_vm_ct v USING (entry)
  SET c.flags_extra = ({fe_expr}) | (IFNULL(v.flags_extra, 0) & ~{derived['flags_extra']}),
      c.static_flags1 = ({' | '.join(s1)}) | (IFNULL(v.static_flags1, 0) & ~{derived['static_flags1']}),
      c.static_flags2 = ({' | '.join(s2)}) | (IFNULL(v.static_flags2, 0) & ~{derived['static_flags2']})
  WHERE NOT t.flags_same;
""")
unmapped_fe = sql("SELECT COUNT(*), BIT_OR(flags_extra & ~%d) FROM tmp_ct WHERE flags_extra & ~%d"
                  % (sum(b for b, _, _ in FLAGS_EXTRA_MAP), sum(b for b, _, _ in FLAGS_EXTRA_MAP)), fetch=True)[0]
note(f'  Turtle flags_extra bits without a VMaNGOS meaning: {unmapped_fe[0]} creatures (bits {unmapped_fe[1]})')

# Displays.
sql("""
UPDATE creature_template c JOIN tmp_ct t USING (entry) JOIN tmp_vm_ct v USING (entry)
  SET c.display_id1=v.display_id1, c.display_id2=v.display_id2, c.display_id3=v.display_id3,
      c.display_id4=v.display_id4, c.display_scale1=v.display_scale1, c.display_scale2=v.display_scale2,
      c.display_scale3=v.display_scale3, c.display_scale4=v.display_scale4,
      c.display_probability1=v.display_probability1, c.display_probability2=v.display_probability2,
      c.display_probability3=v.display_probability3, c.display_probability4=v.display_probability4,
      c.display_total_probability=v.display_total_probability
  WHERE t.disp_same;
UPDATE creature_template c JOIN tmp_ct t USING (entry)
  SET c.display_scale1=IF(t.display_id1, t.scale, 0), c.display_scale2=IF(t.display_id2, t.scale, 0),
      c.display_scale3=IF(t.display_id3, t.scale, 0), c.display_scale4=IF(t.display_id4, t.scale, 0),
      c.display_probability1=(t.display_id1<>0), c.display_probability2=(t.display_id2<>0),
      c.display_probability3=(t.display_id3<>0), c.display_probability4=(t.display_id4<>0),
      c.display_total_probability=(t.display_id1<>0)+(t.display_id2<>0)+(t.display_id3<>0)+(t.display_id4<>0)
  WHERE NOT t.disp_same;
""")

# VMaNGOS-only columns without a Turtle source: VMaNGOS's value where it has the creature.
sql("""
UPDATE creature_template c JOIN tmp_vm_ct v USING (entry)
  SET c.spawn_spell_id=v.spawn_spell_id, c.totem_spell_id=v.totem_spell_id;
UPDATE creature_template c JOIN tmp_ct t USING (entry) LEFT JOIN tmp_vm_ct v USING (entry)
  SET c.totem_spell_id=t.spell_id1 WHERE v.entry IS NULL AND t.type=11 AND t.spell_id1<>0;
""")
# Spells under charm: VMaNGOS's list for its creatures, Turtle's spell_id1-4 for the others.
# Creatures on Turtle's generic_spell_ai always get Turtle's spell_id1-4: that AI casts the
# creature's charm spells (Creature::m_spells, VMaNGOS's form of the template spells), and on
# Turtle both charm and the AI use spell_id1-4.
sql("""
INSERT INTO creature_charm_spells SELECT s.* FROM vm.creature_charm_spells s JOIN tmp_ct t USING (entry)
  WHERE t.script_name<>'generic_spell_ai';
INSERT IGNORE INTO creature_charm_spells (entry, slot, spell_id)
  SELECT entry, n-1, CASE n WHEN 1 THEN spell_id1 WHEN 2 THEN spell_id2 WHEN 3 THEN spell_id3 ELSE spell_id4 END
  FROM tmp_ct JOIN (SELECT 1 n UNION SELECT 2 UNION SELECT 3 UNION SELECT 4) k
  WHERE (has_vm=0 OR script_name='generic_spell_ai') AND type<>11
    AND (CASE n WHEN 1 THEN spell_id1 WHEN 2 THEN spell_id2 WHEN 3 THEN spell_id3 ELSE spell_id4 END)<>0;
""")
note(f'  creature_charm_spells: {count("out", "creature_charm_spells")} rows')

note('== Other tables with changed columns')
# creature_equip_template: equipentryN -> itemN, one weighted row per set (20230820120331).
ec = [c for c in columns('vm', 'creature_equip_template') if c in columns('tw', 'creature_equip_template')]
sql(f"INSERT INTO creature_equip_template ({q(ec)}, probability, item1, item2, item3) "
    f"SELECT {q(ec)}, 1, equipentry1, equipentry2, equipentry3 FROM tw.creature_equip_template;")
# creature_display_info_addon: walk/run speeds from VMaNGOS where it has the display (20220419231720).
generic_copy('creature_display_info_addon')
sql("""
UPDATE creature_display_info_addon c JOIN vm.creature_display_info_addon v USING (display_id)
  SET c.speed_walk=v.speed_walk, c.speed_run=v.speed_run;
""")
# faction: Turtle keeps the eight client locales; VMaNGOS keeps one name.
fc = [c for c in columns('vm', 'faction') if c not in ('build', 'name', 'description')]
sql(f"INSERT INTO faction (build, name, description, {q(fc)}) SELECT 5875, name1, description1, {q(fc)} FROM tw.faction;")
# areatrigger_template: VMaNGOS added name, cooldown, condition and scripts (20250322221418 ff.).
ac = [c for c in columns('vm', 'areatrigger_template') if c in columns('tw', 'areatrigger_template') and c != 'build']
sql(f"""
INSERT INTO areatrigger_template (build, {q(ac)}) SELECT 5875, {q(ac)} FROM tw.areatrigger_template;
UPDATE areatrigger_template a JOIN vm.areatrigger_template v ON v.id=a.id
   AND v.build=(SELECT MAX(build) FROM vm.areatrigger_template v2 WHERE v2.id=v.id AND v2.build<=5875)
  SET a.name=v.name, a.cooldown=v.cooldown, a.condition_id=v.condition_id, a.script_id=v.script_id,
      a.script_name=v.script_name;
UPDATE areatrigger_template a JOIN tw.scripted_areatrigger s ON s.entry=a.id SET a.script_name=s.script_name;
""")
note(f'  areatrigger_template: script names from Turtle scripted_areatrigger: '
     f'{sql("SELECT COUNT(*) FROM tw.scripted_areatrigger", fetch=True)[0][0]}')
# areatrigger_teleport, game_event: Turtle content phase -> patch.
atc = [c for c in columns('vm', 'areatrigger_teleport') if c in columns('tw', 'areatrigger_teleport')]
sql(f"INSERT INTO areatrigger_teleport (patch, {q(atc)}) "
    f"SELECT {PHASE_TO_PATCH.format(c='required_phase')}, {q(atc)} FROM tw.areatrigger_teleport;")
gc = [c for c in columns('vm', 'game_event') if c in columns('tw', 'game_event')]
sql(f"INSERT INTO game_event (patch_min, {q(gc)}) "
    f"SELECT {PHASE_TO_PATCH.format(c='required_phase')}, {q(gc)} FROM tw.game_event;")
# pet_levelstats: renamed columns (20220925104959); damage from VMaNGOS where it has the row.
sql("""
INSERT INTO pet_levelstats (entry, level, health, mana, armor, strength, agility, stamina, intellect, spirit)
  SELECT creature_entry, level, hp, mana, armor, str, agi, sta, inte, spi FROM tw.pet_levelstats;
UPDATE pet_levelstats p JOIN vm.pet_levelstats v USING (entry, level) SET p.dmg_min=v.dmg_min, p.dmg_max=v.dmg_max;
""")
# spell_threat: Threat -> threat, ap_bonus dropped (20260514000111).
sql("""
INSERT INTO spell_threat (entry, threat, multiplier) SELECT entry, Threat, multiplier FROM tw.spell_threat;
UPDATE spell_threat s JOIN vm.spell_threat v USING (entry) SET s.inverse_effect_mask=v.inverse_effect_mask;
""")
apb = sql('SELECT GROUP_CONCAT(entry) FROM tw.spell_threat WHERE ap_bonus<>0', fetch=True)[0][0]
note(f'  spell_threat: Turtle ap_bonus not representable for spells {apb}')
# quest_template: breadcrumbs and spillover from VMaNGOS where it has the quest.
qc = [c for c in columns('vm', 'quest_template') if c in columns('tw', 'quest_template') and c != 'patch']
sql(f"""
INSERT INTO quest_template (patch, {q(qc)}) SELECT 0, {q(qc)} FROM tw.quest_template;
UPDATE quest_template q JOIN vm.quest_template v ON v.entry=q.entry
   AND v.patch=(SELECT MAX(patch) FROM vm.quest_template v2 WHERE v2.entry=v.entry AND v2.patch<=10)
  SET q.BreadcrumbForQuestId=v.BreadcrumbForQuestId,
      q.RewRepSpilloverMask=IF(q.RewRepFaction1<=>v.RewRepFaction1 AND q.RewRepFaction2<=>v.RewRepFaction2
        AND q.RewRepFaction3<=>v.RewRepFaction3 AND q.RewRepFaction4<=>v.RewRepFaction4
        AND q.RewRepFaction5<=>v.RewRepFaction5, v.RewRepSpilloverMask, 0);
""")
# gameobject_template: icon from VMaNGOS where it has the object.
gtc = [c for c in columns('vm', 'gameobject_template') if c in columns('tw', 'gameobject_template') and c != 'patch']
sql(f"""
INSERT INTO gameobject_template (patch, {q(gtc + KEEP_EXTRA['gameobject_template'])})
  SELECT 0, {q(gtc + KEEP_EXTRA['gameobject_template'])} FROM tw.gameobject_template;
UPDATE gameobject_template g JOIN vm.gameobject_template v ON v.entry=g.entry
   AND v.patch=(SELECT MAX(patch) FROM vm.gameobject_template v2 WHERE v2.entry=v.entry AND v2.patch<=10)
  SET g.icon=v.icon;
""")
# map_template: Turtle's time_offset comes along with the shared columns (the port's
# migration 20261214125411 adds it to VMaNGOS's table).
mc = [c for c in columns('vm', 'map_template') if c in columns('tw', 'map_template')]
sql(f"INSERT INTO map_template (patch, {q([c for c in mc if c != 'patch'])}) "
    f"SELECT 0, {q([c for c in mc if c != 'patch'])} FROM tw.map_template;")
# Warden: Turtle's Warden is off; VMaNGOS's scans.
sql('INSERT INTO warden_scans SELECT * FROM vm.warden_scans;')

# --------------------------------------------------------------------------- enum translations
note('== Enum translations')
# Script target types: VMaNGOS inserted HOSTILE_NEAREST/FARTHEST at 6 and 7 (20250319170825).
for t in SCRIPT_TABLES:
    sql(f"""
UPDATE `{t}` SET target_type=target_type+2 WHERE target_type>5;
UPDATE `{t}` SET dataint3=dataint3+2 WHERE dataint3>5 AND command=10;
UPDATE `{t}` SET datalong=datalong+2 WHERE datalong>5 AND command=29;
""")
for i in range(1, 9):
    sql(f"UPDATE creature_spells SET castTarget_{i}=castTarget_{i}+2 WHERE castTarget_{i}>5;")
note('  script target types >5 shifted by 2 (10 script tables, summon attack target, threat command, spell lists)')
# Movement generator types: VMaNGOS inserted CYCLIC_MOTION_TYPE at 3 (SCRIPT_COMMAND_MOVEMENT datalong).
for t in SCRIPT_TABLES:
    sql(f"UPDATE `{t}` SET datalong=datalong+1 WHERE command=20 AND datalong>=3;")
note('  movement types >=3 in SCRIPT_COMMAND_MOVEMENT shifted by 1')
# Turtle-only enum values move to a reserved range from 120 up, where VMaNGOS
# has nothing; phase 3 implements them under these numbers.
TURTLE_COMMANDS = {93: 120}                       # SCRIPT_COMMAND_TAKE_MONEY
TURTLE_CONDITIONS = {59: 120, 60: 121, 61: 122}   # BG_EVENT_ACTIVE, STAND_STATE, LUNATIC
for old, new in TURTLE_COMMANDS.items():
    moved = sql(' UNION ALL '.join(f"SELECT '{t}', id FROM `{t}` WHERE command={old}" for t in SCRIPT_TABLES),
                fetch=True)
    for t in SCRIPT_TABLES:
        sql(f'UPDATE `{t}` SET command={new} WHERE command={old};')
    note(f'  script command {old} -> {new} (Turtle TAKE_MONEY; {old} is FOLLOW_ESCORT in VMaNGOS): {moved}')
for old, new in TURTLE_CONDITIONS.items():
    moved = sql(f'SELECT GROUP_CONCAT(condition_entry) FROM conditions WHERE type={old}', fetch=True)[0][0]
    sql(f'UPDATE conditions SET type={new} WHERE type={old};')
    note(f'  condition type {old} -> {new} (Turtle-only): conditions {moved}')
# CONDITION_WAR_EFFORT_STAGE became CONDITION_SAVED_VARIABLE 30050 (20220316214137).
w = sql('SELECT GROUP_CONCAT(condition_entry) FROM conditions WHERE type=11', fetch=True)[0][0]
sql('UPDATE conditions SET value3=value2, value2=value1, value1=30050 WHERE type=11;')
note(f'  condition type 11 (war effort stage) -> saved variable 30050: conditions {w}')
left = sql("SELECT GROUP_CONCAT(CONCAT(condition_entry, ':', type)) FROM conditions WHERE type IN (24, 44)",
           fetch=True)[0][0]
note(f'  conditions of type 24 (Turtle CONTENT_PHASE / VMaNGOS WOW_PATCH) or 44 (IS_HOSTILE_TO / REACTION): {left}')

# Spell custom flags: Turtle's 0x1000 (PERSISTENT_NO_STACK), 0x2000 (DEATH_DUNGEON_PERSISTENT)
# and 0x8000 (TRIGGER_WEAPON_PROCS) collide with VMaNGOS's 0x1000 (SEPARATE_AURA_PER_CASTER)
# and 0x2000 (TRIGGER_WEAPON_PROCS); tortoise-1181 keeps Turtle's under 0x1000000 and
# 0x2000000. VMaNGOS's separate aura per caster comes from its rows (20231205020742,
# 20240504222324). Turtle's weapon proc list is VMaNGOS's (20250526172904) plus its own spells.
# (decimal literals: MariaDB treats 0x... as a binary string next to ~)
moved = sql('SELECT GROUP_CONCAT(entry) FROM spell_template WHERE customFlags & 12288', fetch=True)[0][0]
sql("""
UPDATE spell_template SET customFlags = (customFlags & ~45056)
    | IF(customFlags & 4096, 16777216, 0) | IF(customFlags & 8192, 33554432, 0)
    | IF(customFlags & 32768, 8192, 0)
    WHERE customFlags & 45056;
UPDATE spell_template s JOIN (SELECT entry FROM vm.spell_template WHERE customFlags & 4096 GROUP BY entry) v
    ON v.entry = s.entry SET s.customFlags = s.customFlags | 4096;
""")
sep = sql('SELECT GROUP_CONCAT(DISTINCT entry) FROM spell_template WHERE customFlags & 4096', fetch=True)[0][0]
note(f'  spell customFlags: Turtle 0x1000/0x2000 -> 0x1000000/0x2000000 ({moved}), 0x8000 -> 0x2000; '
     f'VMaNGOS separate aura per caster: {sep}')

# Proc cooldowns: Tortoise reads spell_proc_event.Cooldown in seconds, VMaNGOS in
# milliseconds. Values of 1000 and more are taken as milliseconds already (Adrift Strikes
# 51068 has 5000, which Tortoise reads as 83 minutes).
procs = sql('SELECT COUNT(*) FROM spell_proc_event WHERE Cooldown BETWEEN 1 AND 999', fetch=True)[0][0]
sql('UPDATE spell_proc_event SET Cooldown = Cooldown * 1000 WHERE Cooldown BETWEEN 1 AND 999')
note(f'  spell_proc_event: {procs} cooldowns from seconds to milliseconds')

# Blackout procs only on normal hits, not on heals (Tortoise sets this in
# SpellMgr::OverrideProcEvents; higher ranks take rank 1's row).
sql('UPDATE spell_proc_event SET procEx = 1 WHERE entry = 15268')

# Class masks of spell modifiers: Tortoise overrides Spell.dbc's EffectItemType (32 bits) with
# its spell_affect table, for flat and percent modifiers, target triggers and class scripts
# (SpellMgr::LoadSpellAffects rejects rows of other effects). VMaNGOS moved its own
# spell_affect rows into spell_template.effectItemTypeN and dropped the table (migration
# 20240926142033), and the core reads the mask only from there. Turtle's rows go the same way.
AFFECT = ' AND '.join(['s.effect{i} = 6', 's.effectApplyAuraName{i} IN (107, 108, 109, 112)'])
masks = rejected = 0
for i in (1, 2, 3):
    on = f'JOIN tw.spell_affect a ON a.entry = s.entry AND a.effectId = {i - 1}'
    ok = AFFECT.format(i=i)
    masks += int(sql(f'SELECT COUNT(*) FROM spell_template s {on} WHERE {ok} '
                     f'AND s.effectItemType{i} <> a.SpellFamilyMask', fetch=True)[0][0])
    rejected += int(sql(f'SELECT COUNT(*) FROM spell_template s {on} WHERE NOT ({ok})', fetch=True)[0][0])
    sql(f'UPDATE spell_template s {on} SET s.effectItemType{i} = a.SpellFamilyMask WHERE {ok}')
note(f'  spell_affect: {masks} class masks moved into spell_template.effectItemTypeN '
     f'({count("tw", "spell_affect")} rows; {rejected} on other effects, which Tortoise rejects too)')

# --------------------------------------------------------------------------- hold back, cleanup
import cleanup
steps = cleanup.Steps(sql, note, count, args.heldback_dir)
cleanup.hold_back(steps, args.vmangos_src)
cleanup.cleanup(steps)

# --------------------------------------------------------------------------- VMaNGOS's quest fixes since 2019
note('== quests: VMaNGOS\'s corrections where Turtle kept 2019\'s data')
import quest_merge
quest_merge.merge(sql, note)

# --------------------------------------------------------------------------- migrations
note('== migrations')
sql('INSERT INTO migrations SELECT * FROM vm.migrations;')
note(f'  {count("out", "migrations")} VMaNGOS migrations registered (the dump has their schema)')
if args.migrations:
    import os, re
    # Not those marked "turtle-dump: on top": the dump does not hold their data (the
    # maintainer's local-only features, which cleanup.py takes out, and fixes of Turtle's
    # data that TortoiseWoW's world does not have), so a realm has to apply them. Those
    # marked "turtle-dump: converter" count as contained: quest_merge.py does their work.
    ids = sorted(f[:14] for f in os.listdir(args.migrations)
                 if re.fullmatch(r'\d{14}_world\.sql', f) and f[:14] <= args.contained_until
                 and 'turtle-dump: on top' not in open(os.path.join(args.migrations, f), errors='replace').read())
    sql('INSERT IGNORE INTO migrations (id) VALUES ' + ', '.join(f"('{i}')" for i in ids) + ';')
    turtle = sql('SELECT GROUP_CONCAT(id) FROM migrations WHERE id NOT IN (SELECT id FROM vm.migrations)',
                 fetch=True)[0][0]
    note(f'  tortoise-1181 world migrations registered as contained in Turtle\'s data: {turtle}')

# --------------------------------------------------------------------------- checks
note('== Row counts (Turtle -> out)')
diffs = []
for t in sorted((TW & VM) | set(TW_ONLY_KEEP)):
    a, b = count('tw', t), count('out', t)
    if a != b:
        diffs.append(f'{t} {a}->{b}')
note('  differing: ' + (', '.join(diffs) or 'none'))
sql('DROP TABLE tmp_ct, tmp_vm_ct, tmp_v19_ct;')
if args.report:
    open(args.report, 'w').write('\n'.join(report) + '\n')
