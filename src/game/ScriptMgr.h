/*
 * Copyright (C) 2005-2011 MaNGOS <http://getmangos.com/>
 * Copyright (C) 2009-2011 MaNGOSZero <https://github.com/mangos/zero>
 *
 * This program is free software; you can redistribute it and/or modify
 * it under the terms of the GNU General Public License as published by
 * the Free Software Foundation; either version 2 of the License, or
 * (at your option) any later version.
 *
 * This program is distributed in the hope that it will be useful,
 * but WITHOUT ANY WARRANTY; without even the implied warranty of
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
 * GNU General Public License for more details.
 *
 * You should have received a copy of the GNU General Public License
 * along with this program; if not, write to the Free Software
 * Foundation, Inc., 59 Temple Place, Suite 330, Boston, MA  02111-1307  USA
 */

#ifndef _SCRIPTMGR_H
#define _SCRIPTMGR_H

#include "Common.h"
#include "Policies/Singleton.h"
#include "DBCEnums.h"
#include "ScriptCommands.h"
#include "UnitDefines.h"
#include "SpellDefines.h"
#include "SharedDefines.h"
#include "nonstd/optional.hpp"
#include "Log.h"
#include <algorithm>
#include <atomic>
#include <list>
#include <map>
#include <set>
#include <string>
#include <vector>

using nonstd::optional;
using nonstd::nullopt;

struct AreaTriggerEntry;
class Aura;
class Object;
class Unit;
class Player;
class Creature;
class CreatureAI;
class GameObject;
class WorldObject;
class GameObjectAI;
class InstanceData;
class Item;
struct ItemPrototype;
class Map;
class Quest;
class SpellAuraHolder;
class Pet;
class Totem;
class ObjectGuid;
struct CleanDamage;
class SpellCastTargets;
class SpellEntry;
class Spell;

typedef std::multimap<uint32, ScriptInfo> ScriptMap;
typedef std::map<uint32, ScriptMap > ScriptMapMap;

extern ScriptMapMap sAreaTriggerScripts;
extern ScriptMapMap sCreatureAIScripts;
extern ScriptMapMap sCreatureMovementScripts;
extern ScriptMapMap sCreatureSpellScripts;
extern ScriptMapMap sEventScripts;
extern ScriptMapMap sGameObjectScripts;
extern ScriptMapMap sGenericScripts;
extern ScriptMapMap sGossipScripts;
extern ScriptMapMap sQuestEndScripts;
extern ScriptMapMap sQuestStartScripts;
extern ScriptMapMap sSpellScripts;

#define MAX_SCRIPTS         5000                            //72 bytes each (approx 351kb)
#define VISIBLE_RANGE       (166.0f)                        //MAX visible range (size of grid)
#define DEFAULT_TEXT        "<ScriptDev2 Text Entry Missing!>"

#define TEXT_SOURCE_RANGE (-1000000)                        //the amount of entries each text source has available

#define TEXT_SOURCE_TEXT_START      TEXT_SOURCE_RANGE
#define TEXT_SOURCE_TEXT_END        TEXT_SOURCE_RANGE*2 + 1

#define TEXT_SOURCE_CUSTOM_START    TEXT_SOURCE_RANGE*2
#define TEXT_SOURCE_CUSTOM_END      TEXT_SOURCE_RANGE*3 + 1

//Generic scripting functions
// TortoiseWoW: rangeOverride (> 0) sets the hearing range of text emotes
void DoScriptText(int32 textId, WorldObject* pSource, Unit* pTarget = nullptr, int32 chatTypeOverride = -1, float rangeOverride = 0.0f);
void DoOrSimulateScriptTextForMap(int32 textId, uint32 creatureId, Map* pMap, Creature* pSource = nullptr, Unit* pTarget = nullptr);

// Returns a target based on the type specified.
WorldObject* GetTargetByType(WorldObject* pSource, WorldObject* pTarget, Map* pMap, uint8 targetType, uint32 param1 = 0u, uint32 param2 = 0u, SpellEntry const* pSpellEntry = nullptr);

//TODO: find better namings and definitions.
//N=Neutral, A=Alliance, H=Horde.
//NEUTRAL or FRIEND = Hostility to player surroundings (not a good definition)
//ACTIVE or PASSIVE = Hostility to environment surroundings.
enum eEscortFaction
{
    FACTION_ESCORT_A_NEUTRAL_PASSIVE    = 10,
    FACTION_ESCORT_H_NEUTRAL_PASSIVE    = 33,
    FACTION_ESCORT_N_NEUTRAL_PASSIVE    = 113,

    FACTION_ESCORT_A_NEUTRAL_ACTIVE     = 231,
    FACTION_ESCORT_H_NEUTRAL_ACTIVE     = 232,
    FACTION_ESCORT_N_NEUTRAL_ACTIVE     = 250,

    FACTION_ESCORT_N_FRIEND_PASSIVE     = 290,
    FACTION_ESCORT_N_FRIEND_ACTIVE      = 495,

    FACTION_ESCORT_A_PASSIVE            = 774,
    FACTION_ESCORT_H_PASSIVE            = 775,

    FACTION_ESCORT_N_ACTIVE             = 1986,
    FACTION_ESCORT_H_ACTIVE             = 2046
};

struct ScriptPointMove
{
    uint32 uiCreatureEntry;
    uint32 uiPointId;
    float  fX;
    float  fY;
    float  fZ;
    uint32 uiWaitTime;
};

struct StringTextData
{
    uint32 SoundId;
    uint8  Type;
    uint32 Language;
    uint32 Emote;
};

struct CreatureEscortData
{
    uint32 uiCreatureEntry;
    uint32 uiQuestEntry;
    uint32 uiEscortFaction;
    uint32 uiLastWaypointEntry;
};

struct SpellScript
{
    virtual ~SpellScript() = default;

    // called on spell init
    virtual void OnInit(Spell* /*spell*/) {}
    // called on success during Spell::Prepare
    virtual void OnSuccessfulStart(Spell* /*spell*/) const {}
    // called on success inside Spell::finish - for channels this only happens if whole channel went through
    virtual void OnSuccessfulFinish(Spell* /*spell*/) const {}
    // TortoiseWoW: called in Spell::finish, ok or not
    virtual void OnFinish(Spell* /*spell*/, bool /*ok*/) const {}
    // TortoiseWoW: called when a finished spell clears the caster's combo points
    virtual void OnComboPointsSpent(Spell* /*spell*/, uint8 /*comboPoints*/) const {}
    // called at end of Spell::CheckCast - strict is true in Spell::Prepare
    virtual SpellCastResult OnCheckCast(Spell* /*spell*/, bool /*strict*/) const { return SPELL_CAST_OK; }
    // TortoiseWoW: lets a non-combat spell be cast in combat
    virtual bool OnCanCastNonCombatSpellInCombat(Spell* /*spell*/) const { return false; }
    // TortoiseWoW: replaces the power cost (spell can be nullptr)
    virtual optional<uint32> OnCalculatePowerCost(SpellEntry const* /*spellInfo*/, Unit* /*caster*/, Spell* /*spell*/, Item* /*castItem*/) const { return nullopt; }
    // TortoiseWoW: called on the script of the triggering spell; false keeps the triggered spell from taking power
    virtual bool OnTakePower(Spell* /*spell*/) const { return true; }
    // TortoiseWoW: false keeps the spell from taking ammo
    virtual bool OnTakeAmmo(Spell* /*spell*/) const { return true; }
    // TortoiseWoW: changes the damage of a damage effect (school damage, weapon damage)
    virtual void OnEffectDamageCalculate(Spell* /*spell*/, SpellEffectIndex /*effIdx*/, float& /*damage*/) const {}
    // TortoiseWoW: changes the spell's crit chance against a victim
    virtual void OnSpellCritChanceCalculate(Spell* /*spell*/, Unit const* /*victim*/, float& /*critChance*/) const {}
    // TortoiseWoW: changes the heal of a heal effect; false skips the effect
    virtual bool OnEffectHealCalculate(Spell* /*spell*/, SpellEffectIndex /*effIdx*/, int32& /*heal*/) const { return true; }
    // called before effect execution
    virtual bool OnEffectExecute(Spell* /*spell*/, SpellEffectIndex /*effIdx*/) const { return true; }
    // TortoiseWoW: called after effect execution
    virtual void OnEffectExecuted(Spell* /*spell*/, SpellEffectIndex /*effIdx*/) const {}
    // TortoiseWoW: mount checks; a result other than SPELL_CAST_OK fails the cast, SPELL_CAST_OK allows the mount where the map does not
    virtual optional<SpellCastResult> OnCheckMount(Spell* /*spell*/) const { return nullopt; }
    // called in targeting to determine radius for spell
    virtual void OnSetTargetMap(Spell* /*spell*/, SpellEffectIndex /*effIdx*/, uint32& /*targetMode*/, float& /*radius*/, uint32& /*unMaxTargets*/, bool& /*selectClosestTargets*/) const {}
    // TortoiseWoW: called with the unit targets of an effect, before they are cut to the maximum count
    virtual void OnTargetMapFilled(Spell* /*spell*/, SpellEffectIndex /*effIdx*/, uint32 /*targetMode*/, std::list<Unit*>& /*targets*/) const {}
    // called on Unit Spell::CheckTarget
    virtual bool OnCheckTarget(Spell const* /*spell*/, GameObject* /*target*/, SpellEffectIndex /*eff*/) const { return true; }
    // called on GO Spell::AddGOTarget
    virtual bool OnCheckTarget(Spell const* /*spell*/, Unit* /*target*/, SpellEffectIndex /*eff*/) const { return true; }
    // called in Spell::cast on all successful checks and after taking reagents
    virtual void OnCast(Spell* /*spell*/) const {}
    // TortoiseWoW: changes the proc flags the spell triggers
    virtual void OnPrepareProcFlags(Spell* /*spell*/, bool& /*canTrigger*/, uint32& /*procAttacker*/, uint32& /*procVictim*/) const {}
    // TortoiseWoW: called on each target right before its procs
    virtual void OnBeforeProc(Spell* /*spell*/, Unit* /*target*/, SpellMissInfo /*missInfo*/, uint32& /*procAttacker*/, uint32& /*procVictim*/, uint32& /*procEx*/, bool& /*triggerWeaponProcs*/) const {}
    // called in Spell::DoAllEffectOnTarget, for Unit case right before damage/heal is dealt and procs happen
    virtual void OnHit(Spell* /*spell*/, SpellMissInfo /*missInfo*/) const {}
    // called in Spell::DoAllEffectOnTarget for Unit targets only, after damage/heal is dealt and procs have happened
    virtual void OnAfterHit(Spell* /*spell*/) const {}
    // TortoiseWoW: called after a spell's heal is dealt
    virtual void OnAfterHeal(Spell* /*spell*/, Unit* /*target*/, uint32 /*heal*/, int32 /*gain*/, bool /*crit*/) const {}
    // TortoiseWoW: true when the script sent the loot itself
    virtual bool OnSendLoot(Spell* /*spell*/, GameObject* /*target*/, uint32 /*lootType*/, LockType /*lockType*/) const { return false; }
    // TortoiseWoW: called on a summoned pet before it is added to the map
    virtual void OnSummonBeforeAdd(Spell* /*spell*/, Pet* /*summon*/, uint32 /*summonIndex*/) const {}
    // called after summoning a creature
    virtual void OnSummon(Spell* /*spell*/, Creature* /*summon*/) const {}
    // called after summoning a gameobject
    virtual void OnSummon(Spell* /*spell*/, GameObject* /*summon*/) const {}
    // called from dispel effect handler if we successfully remove a debuff
    virtual void OnSuccessfulDispel(Spell* /*spell*/, SpellEffectIndex /*effIdx*/) const {}
    // TortoiseWoW: called for each aura a dispel removes (OnSuccessfulDispel still comes once after them)
    virtual void OnSuccessfulSpecificDispel(Spell* /*spell*/, SpellEffectIndex /*effIdx*/, uint32 /*removedAura*/, ObjectGuid const& /*removedAuraCasterGuid*/, uint32 /*dispelCount*/) const {}
    // TortoiseWoW: called for each totem a spell destroys
    virtual void OnDestroyTotem(Spell* /*spell*/, Totem* /*totem*/) const {}
};

struct AuraScript
{
    virtual ~AuraScript() = default;

    // called on SpellAuraHolder creation - caster can be nullptr
    virtual void OnHolderInit(SpellAuraHolder* /*holder*/, WorldObject* /*caster*/) {}
    // called after end of aura object constructor
    virtual void OnAuraInit(Aura* /*aura*/) {}
    // called during any event that calculates aura modifier amount - caster can be nullptr
    virtual int32 OnAuraValueCalculate(Aura* /*aura*/, Unit* /*caster*/, Unit* /*target*/, SpellEntry const* /*spellProto*/, SpellEffectIndex /*effIdx*/, Item* /*castItem*/, int32 value) { return value; }
    // called during duration calculation - target can be nullptr for channel duration calculation
    virtual int32 OnDurationCalculate(WorldObject const* /*caster*/, Unit const* /*target*/, int32 duration) { return duration; }
    //called in Aura::ApplyModifier
    virtual void OnBeforeApply(Aura* /*aura*/, bool /*apply*/) {}
    // called in Aura::ApplyModifier
    virtual void OnAfterApply(Aura* /*aura*/, bool /*apply*/) {}
    // TortoiseWoW: called on the target player when a new skill line is learned while this aura is on it
    virtual void OnSkillLearned(Aura* /*aura*/, uint16 /*skillId*/) {}
    // TortoiseWoW: called when a charm aura is applied or removed
    virtual void OnCharmStateChanged(Aura* /*aura*/, Unit* /*caster*/, Unit* /*target*/, bool /*apply*/) {}
    // TortoiseWoW: called on the auras of a unit that changed shapeshift form
    virtual void OnAfterShapeshift(Aura* /*aura*/, ShapeshiftForm /*oldForm*/, ShapeshiftForm /*newForm*/) {}
    // TortoiseWoW: called on the auras of a unit whose casting speed changed
    virtual void OnCastSpeedChanged(Aura* /*aura*/) {}
    // lets the script change this aura's share of the casting speed (TortoiseWoW changes the field directly)
    virtual void OnCastSpeedCalculate(Aura* /*aura*/, float& /*amount*/) {}
    // TortoiseWoW: called when a dispel removes this holder
    virtual void OnDispel(SpellAuraHolder* /*holder*/, Unit* /*target*/, Spell* /*dispelSpell*/, uint32 /*dispelCount*/) {}
    // called during proc eligibility checking, pOwner is the unit on which the aura is applied
    virtual optional<SpellProcEventTriggerCheck> OnCheckProc(Unit const* /*pOwner*/, Unit* /*pVictim*/, SpellAuraHolder* /*holder*/, SpellEntry const* /*procSpell*/, uint32 /*procFlag*/, uint32 /*procExtra*/, WeaponAttackType /*attType*/, bool /*isVictim*/) { optional<SpellProcEventTriggerCheck> nothing; return nothing; }
    // called before proc handler, pOwner is the unit on which the aura is applied
    virtual optional<SpellAuraProcResult> OnProc(Unit* /*pOwner*/, Unit* /*pVictim*/, uint32 /*amount*/, int32 /*originalAmount*/, Aura* /*triggeredByAura*/, SpellEntry const* /*procSpell*/, uint32 /*procFlag*/, uint32 /*procEx*/, uint32 /*cooldown*/) { optional<SpellAuraProcResult> nothing; return nothing; }
    // The optional list belongs to the current damage event and runs after its damage and combat log.
    virtual optional<SpellAuraProcResult> OnProcWithAfterHit(Unit* pOwner, Unit* pVictim, uint32 amount, int32 originalAmount, Aura* triggeredByAura, SpellEntry const* procSpell, uint32 procFlag, uint32 procEx, uint32 cooldown, AfterHitActions* /*afterHit*/)
    {
        return OnProc(pOwner, pVictim, amount, originalAmount, triggeredByAura, procSpell, procFlag, procEx, cooldown);
    }
    // called on absorb of this aura
    virtual void OnAbsorb(Aura* /*aura*/, int32& /*currentAbsorb*/, int32& /*remainingDamage*/, bool& /*dropCharge*/, DamageEffectType /*damageType*/) {}
    // called on mana shield absorb of this aura
    virtual void OnManaAbsorb(Aura* /*aura*/, int32& /*currentAbsorb*/, int32& /*remainingDamage*/) {}
    // called on periodic auras which need amount calculation (damage, heal, burn, drain)
    virtual void OnPeriodicCalculateAmount(Aura* /*aura*/, float& /*amount*/) {}
    // TortoiseWoW: periodic damage hooks
    virtual void OnPeriodicDamageCalculateAmount(Aura* /*aura*/, float& /*amount*/) {}
    virtual void OnPeriodicDamageBeforeDeal(Aura* /*aura*/, uint32 /*damage*/, CleanDamage const* /*cleanDamage*/, bool& /*addThreat*/) {}
    virtual void OnPeriodicDamageAfterDeal(Aura* /*aura*/, uint32 /*damage*/, CleanDamage const* /*cleanDamage*/) {}
    virtual void OnPeriodicLeechAfterDeal(Aura* /*aura*/, uint32 /*healthDrained*/) {}
    // TortoiseWoW: called on a target's auras for each periodic heal it receives
    virtual void OnPeriodicHealingBonus(Aura* /*periodicAura*/, Aura* /*modifierAura*/, Unit* /*caster*/, Unit* /*target*/, uint32& /*amount*/) {}
    // TortoiseWoW: called on a target's auras when healing taken is calculated
    virtual void OnSpellHealingBonusTaken(Aura* /*aura*/, WorldObject* /*caster*/, SpellEntry const* /*spellInfo*/, SpellEffectIndex /*effIdx*/, int32 /*healAmount*/, DamageEffectType /*damageType*/, uint32 /*stack*/, Spell* /*spell*/, float& /*takenTotalMod*/) {}
    // TortoiseWoW: called on a player's auras when mana regeneration is calculated
    virtual void OnManaRegenCalculate(Aura* /*aura*/, float& /*baseRegen*/, float& /*mp5Regen*/) {}
    // TortoiseWoW: called when the holder's charges change
    virtual void OnAuraChargesChanged(SpellAuraHolder* /*holder*/) {}
    // TortoiseWoW: called on an attacker's auras when threat is calculated
    virtual void OnThreatCalculate(Aura* /*aura*/, SpellEntry const* /*threatSpell*/, SpellSchoolMask /*schoolMask*/, float& /*threat*/) {}
    // TortoiseWoW: called at the start of each periodic tick
    virtual void OnPeriodicTick(Aura* /*aura*/) {}
    // called on periodic spell trigger
    virtual void OnPeriodicTrigger(Aura* /*aura*/, Unit* caster, Unit* target, WorldObject* targetObject, SpellEntry const*& spellInfo) {}
    // called on periodic dummy
    virtual void OnPeriodicDummy(Aura* /*aura*/) {}
    // called on periodic tick end
    virtual void OnPeriodicTickEnd(Aura* /*aura*/) {}
    // called on AreaAura target checking
    virtual bool OnAreaAuraCheckTarget(Aura const* aura, Unit* target) { return true; }
};

struct Script
{
    Script() :
        Name(""), pGossipHello(nullptr), pGOGossipHello(nullptr), pQuestAcceptNPC(nullptr),
        pGossipSelect(nullptr), pGOGossipSelect(nullptr),
        pGossipSelectWithCode(nullptr), pGOGossipSelectWithCode(nullptr), pQuestComplete(nullptr),
        pNPCDialogStatus(nullptr), pGODialogStatus(nullptr), pQuestRewardedNPC(nullptr), pQuestRewardedGO(nullptr), pGOHello(nullptr), pAreaTrigger(nullptr),
        pProcessEventId(nullptr), pGOQuestAccept(nullptr),
        pEffectDummyCreature(nullptr), pEffectDummyGameObj(nullptr),
        pEffectAuraDummy(nullptr), pGOOpen(nullptr), pItemUseSpell(nullptr),
        GOGetAI(nullptr), GetAI(nullptr), GetInstanceData(nullptr), GetSpellScript(nullptr), GetAuraScript(nullptr)
    {}

    std::string Name;

    // Methods to be scripted
    bool (*pGossipHello             )(Player*, Creature*);
    bool (*pGOGossipHello           )(Player*, GameObject*);
    bool (*pQuestAcceptNPC          )(Player*, Creature*, Quest const*);
    bool (*pGossipSelect            )(Player*, Creature*, uint32, uint32);
    bool (*pGOGossipSelect          )(Player*, GameObject*, uint32, uint32);
    bool (*pGossipSelectWithCode    )(Player*, Creature*, uint32, uint32, char const*);
    bool (*pGOGossipSelectWithCode  )(Player*, GameObject*, uint32, uint32, char const*);
    bool (*pQuestComplete           )(Player*, Creature*, Quest const*);
    uint32 (*pNPCDialogStatus       )(Player*, Creature*);
    uint32 (*pGODialogStatus        )(Player*, GameObject*);
    bool (*pQuestRewardedNPC        )(Player*, Creature*, Quest const*);
    bool (*pQuestRewardedGO         )(Player*, GameObject*, Quest const*);
    bool (*pGOHello                 )(Player*, GameObject*);
    bool (*pAreaTrigger             )(Player*, AreaTriggerEntry const*);
    bool (*pProcessEventId          )(uint32, Object*, Object*, bool);
    bool (*pGOQuestAccept           )(Player*, GameObject*, Quest const*);
    bool (*pEffectDummyCreature     )(WorldObject*, uint32, SpellEffectIndex, Creature*);
    bool (*pEffectDummyGameObj      )(WorldObject*, uint32, SpellEffectIndex, GameObject*);
    bool (*pEffectAuraDummy         )(Aura const*, bool);
    bool (*pGOOpen                   )(Player* pUser, GameObject* gobj);
    // TortoiseWoW's item scripts, run once the item's use spell has started. They get the
    // item's template: a use spell may have used up the item itself already.
    bool (*pItemUseSpell            )(Player*, ItemPrototype const*, SpellCastTargets const&);

    GameObjectAI* (*GOGetAI)(GameObject* pGo);
    CreatureAI* (*GetAI)(Creature*);
    InstanceData* (*GetInstanceData)(Map*);
    SpellScript* (*GetSpellScript)(SpellEntry const*);
    AuraScript* (*GetAuraScript)(SpellEntry const*);

    void RegisterSelf(bool reportUnused = true);
};

class ScriptMgr
{
    public:
        ScriptMgr();
        ~ScriptMgr();

        void LoadAreaTriggerScripts();
        void LoadGameObjectScripts();
        void LoadQuestEndScripts();
        void LoadQuestStartScripts();
        void LoadEventScripts();
        void LoadSpellScripts();
        void LoadCreatureSpellScripts();
        void LoadGenericScripts();
        void LoadGossipScripts();
        void LoadCreatureMovementScripts();
        void LoadCreatureEventAIScripts();

        void CheckAllScriptTexts();
        bool CheckScriptTargets(uint32 targetType, uint32 targetParam1, uint32 targetParam2, char const* tableName, uint32 tableEntry);

        void LoadScriptNames();
        void LoadEventIdScripts();
        uint32 GetEventIdScriptId(uint32 eventId) const;

        char const* GetScriptName(uint32 id) const { return id < m_scriptNames.size() ? m_scriptNames[id].c_str() : ""; }
        uint32 GetScriptId(char const* name) const;
        uint32 GetScriptIdsCount() const { return m_scriptNames.size(); }
        
        void Initialize();
        void LoadDatabase();

        typedef void(*ScriptLoaderCallbackType)();
        typedef void(*ModulesLoaderCallbackType)();

        void SetScriptLoader(ScriptLoaderCallbackType scriptLoaderCallback) { m_scriptLoaderCallback = scriptLoaderCallback; }
        void SetModulesLoader(ModulesLoaderCallbackType modulesLoaderCallback) { m_modulesLoaderCallback = modulesLoaderCallback; }

        void LoadScriptTexts();
        void LoadScriptTextsCustom();
        void LoadScriptWaypoints();
        void LoadEscortData();

        StringTextData const* GetTextData(int32 uiTextId) const
        {
            TextDataMap::const_iterator itr = m_mTextDataMap.find(uiTextId);

            if (itr == m_mTextDataMap.end())
                return nullptr;

            return &itr->second;
        }
        
        CreatureEscortData const* GetEscortData(int32 creature_id) const
        {
            EscortDataMap::const_iterator itr = m_mEscortDataMap.find(creature_id);

            if (itr == m_mEscortDataMap.end())
                return nullptr;

            return &itr->second;
        }

        std::vector<ScriptPointMove> const& GetPointMoveList(uint32 uiCreatureEntry) const
        {
            static std::vector<ScriptPointMove> vEmpty;

            auto itr = m_mPointMoveMap.find(uiCreatureEntry);

            if (itr == m_mPointMoveMap.end())
                return vEmpty;

            return itr->second;
        }

        bool IsCreatureGuidReferencedInScripts(uint32 dbGuid) const
        {
            return m_referencedCreatureGuids.find(dbGuid) != m_referencedCreatureGuids.end();
        }

        bool IsGameObjectGuidReferencedInScripts(uint32 dbGuid) const
        {
            return m_referencedGameObjectGuids.find(dbGuid) != m_referencedGameObjectGuids.end();
        }

        uint32 IncreaseScheduledScriptsCount() { return (uint32)++m_scheduledScripts; }
        uint32 DecreaseScheduledScriptCount() { return (uint32)--m_scheduledScripts; }
        uint32 DecreaseScheduledScriptCount(size_t count) { return (uint32)(m_scheduledScripts -= count); }
        bool IsScriptScheduled() const { return m_scheduledScripts > 0; }

        CreatureAI* GetCreatureAI(Creature* pCreature);
        GameObjectAI* GetGameObjectAI(GameObject* pGob);
        InstanceData* CreateInstanceData(Map* pMap);
        SpellScript* GetSpellScript(SpellEntry const* pSpell);
        AuraScript* GetAuraScript(SpellEntry const* pSpell);

        bool OnGossipHello(Player* pPlayer, Creature* pCreature);
        bool OnGossipHello(Player* pPlayer, GameObject* pGameObject);
        bool IsBotManaged(Player* who);
        uint8 GetBotRoles(Player* who);
        uint32 GetBotRepopEntrance(Player* bot, uint32 mapId, float x, float y, float z);
        bool OnAddonMessage(Player* from, std::string const& msg);
        void OnBotLogin(Player* bot);
        void OnBotLogout(Player* bot);
        bool OnGossipSelect(Player* pPlayer, Creature* pCreature, uint32 sender, uint32 action, char const* code);
        bool OnGossipSelect(Player* pPlayer, GameObject* pGameObject, uint32 sender, uint32 action, char const* code);
        bool OnQuestAccept(Player* pPlayer, Creature* pCreature, Quest const* pQuest);
        bool OnQuestAccept(Player* pPlayer, GameObject* pGameObject, Quest const* pQuest);
        bool OnQuestRewarded(Player* pPlayer, Creature* pCreature, Quest const* pQuest);
        bool OnQuestRewarded(Player* pPlayer, GameObject* pGameObject, Quest const* pQuest);
        uint32 GetDialogStatus(Player* pPlayer, Creature* pCreature);
        uint32 GetDialogStatus(Player* pPlayer, GameObject* pGameObject);
        bool OnGameObjectUse(Player* pPlayer, GameObject* pGameObject);
        bool OnGameObjectOpen(Player* pPlayer, GameObject* pGameObject);
        bool OnAreaTrigger(Player* pPlayer, AreaTriggerEntry const* atEntry);
        bool OnProcessEvent(uint32 eventId, Object* pSource, Object* pTarget, bool isStart);
        bool OnEffectDummy(WorldObject* pCaster, uint32 spellId, SpellEffectIndex effIndex, Creature* pTarget);
        bool OnEffectDummy(WorldObject* pCaster, uint32 spellId, SpellEffectIndex effIndex, GameObject* pTarget);
        bool OnAuraDummy(Aura const* pAura, bool apply);
        bool OnItemUseSpell(Player* pPlayer, ItemPrototype const* pProto, ObjectGuid itemGuid, SpellCastTargets const& targets);

    private:
        void CollectPossibleEventIds(std::set<uint32>& eventIds);
        void CollectPossibleGenericIds(std::set<uint32>& eventIds);
        void LoadScripts(ScriptMapMap& scripts, char const* tablename);
        void CheckScriptTexts(ScriptMapMap const& scripts);

        typedef std::vector<std::string> ScriptNameMap;
        typedef std::unordered_map<uint32, uint32> AreaTriggerScriptMap;
        typedef std::unordered_map<uint32, uint32> EventIdScriptMap;
        
        //Maps and lists
        typedef std::unordered_map<int32, StringTextData> TextDataMap;
        typedef std::unordered_map<uint32, std::vector<ScriptPointMove> > PointMoveMap;
        typedef std::unordered_map<int32, CreatureEscortData> EscortDataMap;

        EventIdScriptMap        m_EventIdScripts;
        ScriptNameMap           m_scriptNames;
        
        TextDataMap     m_mTextDataMap;                     //additional data for text strings
        PointMoveMap    m_mPointMoveMap;                    //coordinates for waypoints
        EscortDataMap   m_mEscortDataMap;                   // Data for escort quests scripted via DB
        std::set<uint32> m_referencedCreatureGuids;
        std::set<uint32> m_referencedGameObjectGuids;

        //atomic op counter for active scripts amount
        std::atomic<int> m_scheduledScripts;
        ScriptLoaderCallbackType m_scriptLoaderCallback = nullptr;
        ModulesLoaderCallbackType m_modulesLoaderCallback = nullptr;
};

#define sScriptMgr MaNGOS::Singleton<ScriptMgr>::Instance()

extern int num_sc_scripts;

// Script objects of the module system (AzerothCore-style hooks, from TortoiseWoW):
// a script registers itself on construction, for the hooks it lists.

class ScriptObject
{
    public:
        virtual bool IsDatabaseBound() const { return false; }
        virtual bool IsAfterDatabaseLoad() const { return IsDatabaseBound(); }
        virtual void CheckValidity() {}

        std::string const& GetName() const { return m_name; }
        uint16 GetTotalAvailableHooks() const { return m_totalAvailableHooks; }

    protected:
        explicit ScriptObject(char const* name, uint16 totalAvailableHooks = 0)
            : m_name(name), m_totalAvailableHooks(totalAvailableHooks)
        {
        }

        virtual ~ScriptObject() = default;

    private:
        std::string const m_name;
        uint16 const m_totalAvailableHooks;
};

template<class TScript>
class ScriptRegistry
{
    public:
        typedef std::map<uint32, TScript*> ScriptMap;
        typedef std::vector<std::pair<TScript*, std::vector<uint16>>> AfterDatabaseLoadScriptList;
        typedef std::vector<std::vector<TScript*>> EnabledHooksList;

        static ScriptMap ScriptPointerList;
        static ScriptMap BoundScriptPointerList;
        static AfterDatabaseLoadScriptList AfterDatabaseLoadScripts;
        static EnabledHooksList EnabledHooks;

        static void InitEnabledHooksIfNeeded(uint16 totalAvailableHooks)
        {
            if (EnabledHooks.size() < totalAvailableHooks)
                EnabledHooks.resize(totalAvailableHooks);
        }

        static void AddScript(TScript* script, std::vector<uint16> enabledHooks = {})
        {
            if (!script)
                return;

            if (!CheckMemory(script))
                return;

            InitEnabledHooksIfNeeded(script->GetTotalAvailableHooks());

            if (script->IsAfterDatabaseLoad())
            {
                AfterDatabaseLoadScripts.emplace_back(script, std::move(enabledHooks));
                return;
            }

            AddLoadedScript(script, _scriptIdCounter++, std::move(enabledHooks), false);
        }

        static void AddAfterDatabaseLoadScripts()
        {
            for (auto& scriptData : AfterDatabaseLoadScripts)
            {
                TScript* script = scriptData.first;

                if (!script)
                    continue;

                if (!CheckMemory(script, script))
                {
                    scriptData.first = nullptr;
                    continue;
                }

                if (script->IsDatabaseBound())
                {
                    uint32 const scriptId = sScriptMgr.GetScriptId(script->GetName().c_str());
                    if (!scriptId)
                    {
                        sLog.Out(LOG_BASIC, LOG_LVL_ERROR, "Script named %s is not assigned in the database.", script->GetName().c_str());
                        delete script;
                        scriptData.first = nullptr;
                        continue;
                    }

                    TScript* oldScript = GetScriptByName(script->GetName());
                    if (oldScript)
                        RemoveScript(oldScript);

                    AddLoadedScript(script, scriptId, std::move(scriptData.second), true);
                    scriptData.first = nullptr;
                }
                else
                {
                    AddLoadedScript(script, _scriptIdCounter++, std::move(scriptData.second), false);
                    scriptData.first = nullptr;
                }
            }

            AfterDatabaseLoadScripts.clear();
        }

        static TScript* GetScriptById(uint32 id)
        {
            auto itr = BoundScriptPointerList.find(id);
            return itr != BoundScriptPointerList.end() ? itr->second : nullptr;
        }

        static TScript* GetScriptByName(std::string const& name)
        {
            for (auto const& scriptPair : ScriptPointerList)
                if (scriptPair.second && scriptPair.second->GetName() == name)
                    return scriptPair.second;

            for (auto const& scriptPair : BoundScriptPointerList)
                if (scriptPair.second && scriptPair.second->GetName() == name)
                    return scriptPair.second;

            return nullptr;
        }

        template<class Callback>
        static void ForEach(Callback&& callback)
        {
            if (ScriptPointerList.empty() && BoundScriptPointerList.empty())
                return;

            std::vector<TScript*> scripts;
            scripts.reserve(ScriptPointerList.size() + BoundScriptPointerList.size());
            for (auto const& scriptPair : ScriptPointerList)
                if (scriptPair.second)
                    scripts.push_back(scriptPair.second);
            for (auto const& scriptPair : BoundScriptPointerList)
                if (scriptPair.second)
                    scripts.push_back(scriptPair.second);

            for (TScript* script : scripts)
                callback(script);
        }

        // VMaNGOS port: lets a caller skip work done only for a hook's scripts.
        static bool HasEnabledHook(uint16 hook)
        {
            return hook < EnabledHooks.size() && !EnabledHooks[hook].empty();
        }

        template<class Callback>
        static void ForEachEnabledHook(uint16 hook, Callback&& callback)
        {
            if (hook >= EnabledHooks.size() || EnabledHooks[hook].empty())
                return;

            std::vector<TScript*> const scripts = EnabledHooks[hook];
            for (TScript* script : scripts)
                if (script)
                    callback(script);
        }

        template<class Callback>
        static bool ForEachWithReturn(Callback&& callback)
        {
            if (ScriptPointerList.empty() && BoundScriptPointerList.empty())
                return false;

            std::vector<TScript*> scripts;
            scripts.reserve(ScriptPointerList.size() + BoundScriptPointerList.size());
            for (auto const& scriptPair : ScriptPointerList)
                if (scriptPair.second)
                    scripts.push_back(scriptPair.second);
            for (auto const& scriptPair : BoundScriptPointerList)
                if (scriptPair.second)
                    scripts.push_back(scriptPair.second);

            for (TScript* script : scripts)
                if (callback(script))
                    return true;

            return false;
        }

        template<class Callback>
        static bool ForEachEnabledHookWithReturn(uint16 hook, Callback&& callback)
        {
            if (hook >= EnabledHooks.size() || EnabledHooks[hook].empty())
                return false;

            std::vector<TScript*> const scripts = EnabledHooks[hook];
            for (TScript* script : scripts)
                if (script && callback(script))
                    return true;

            return false;
        }

        static void Unload()
        {
            std::set<TScript*> deletedScripts;

            for (auto const& scriptPair : ScriptPointerList)
            {
                TScript* script = scriptPair.second;
                if (script && deletedScripts.insert(script).second)
                    delete script;
            }

            for (auto const& scriptPair : BoundScriptPointerList)
            {
                TScript* script = scriptPair.second;
                if (script && deletedScripts.insert(script).second)
                    delete script;
            }

            for (auto const& scriptData : AfterDatabaseLoadScripts)
            {
                TScript* script = scriptData.first;
                if (script && deletedScripts.insert(script).second)
                    delete script;
            }

            ScriptPointerList.clear();
            BoundScriptPointerList.clear();
            AfterDatabaseLoadScripts.clear();
            EnabledHooks.clear();
            _scriptIdCounter = 0;
        }

    private:
        static bool CheckMemory(TScript* script, TScript* allowedDuplicate = nullptr)
        {
            for (auto const& scriptPair : ScriptPointerList)
            {
                if (scriptPair.second == script && scriptPair.second != allowedDuplicate)
                {
                    sLog.Out(LOG_BASIC, LOG_LVL_ERROR, "Script %s uses the same memory pointer as an already registered script.", script->GetName().c_str());
                    return false;
                }
            }

            for (auto const& scriptPair : BoundScriptPointerList)
            {
                if (scriptPair.second == script && scriptPair.second != allowedDuplicate)
                {
                    sLog.Out(LOG_BASIC, LOG_LVL_ERROR, "Script %s uses the same memory pointer as an already registered bound script.", script->GetName().c_str());
                    return false;
                }
            }

            for (auto const& scriptData : AfterDatabaseLoadScripts)
            {
                if (scriptData.first == script && scriptData.first != allowedDuplicate)
                {
                    sLog.Out(LOG_BASIC, LOG_LVL_ERROR, "Script %s uses the same memory pointer as an already registered after-load script.", script->GetName().c_str());
                    return false;
                }
            }

            return true;
        }

        static void AddLoadedScript(TScript* script, uint32 scriptId, std::vector<uint16> enabledHooks, bool isDatabaseBound)
        {
            script->CheckValidity();
            RegisterEnabledHooks(script, enabledHooks);
            if (isDatabaseBound)
                BoundScriptPointerList[scriptId] = script;
            else
                ScriptPointerList[scriptId] = script;
            ++num_sc_scripts;
        }

        static void RegisterEnabledHooks(TScript* script, std::vector<uint16> const& enabledHooks)
        {
            InitEnabledHooksIfNeeded(script->GetTotalAvailableHooks());

            for (uint16 hook : enabledHooks)
            {
                if (hook >= EnabledHooks.size())
                {
                    sLog.Out(LOG_BASIC, LOG_LVL_ERROR, "Script %s tried to register invalid hook index %u.", script->GetName().c_str(), hook);
                    continue;
                }

                std::vector<TScript*>& hookScripts = EnabledHooks[hook];
                if (std::find(hookScripts.begin(), hookScripts.end(), script) == hookScripts.end())
                    hookScripts.push_back(script);
            }
        }

        static void RemoveScript(TScript* script)
        {
            for (auto itr = ScriptPointerList.begin(); itr != ScriptPointerList.end();)
            {
                if (itr->second == script)
                    itr = ScriptPointerList.erase(itr);
                else
                    ++itr;
            }

            for (auto itr = BoundScriptPointerList.begin(); itr != BoundScriptPointerList.end();)
            {
                if (itr->second == script)
                    itr = BoundScriptPointerList.erase(itr);
                else
                    ++itr;
            }

            for (std::vector<TScript*>& hookScripts : EnabledHooks)
                hookScripts.erase(std::remove(hookScripts.begin(), hookScripts.end(), script), hookScripts.end());

            delete script;
        }

        static uint32 _scriptIdCounter;
};

template<class TScript> typename ScriptRegistry<TScript>::ScriptMap ScriptRegistry<TScript>::ScriptPointerList;
template<class TScript> typename ScriptRegistry<TScript>::ScriptMap ScriptRegistry<TScript>::BoundScriptPointerList;
template<class TScript> typename ScriptRegistry<TScript>::AfterDatabaseLoadScriptList ScriptRegistry<TScript>::AfterDatabaseLoadScripts;
template<class TScript> typename ScriptRegistry<TScript>::EnabledHooksList ScriptRegistry<TScript>::EnabledHooks;
template<class TScript> uint32 ScriptRegistry<TScript>::_scriptIdCounter = 0;


uint32 GetEventIdScriptId(uint32 eventId);
uint32 GetScriptId(char const* name);
char const* GetScriptName(uint32 id);
uint32 GetScriptIdsCount();

#endif
