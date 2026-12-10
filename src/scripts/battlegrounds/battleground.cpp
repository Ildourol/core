/* Copyright (C) 2006 - 2009 ScriptDev2 <https://scriptdev2.svn.sourceforge.net/>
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

/* ScriptData
SDName: Battleground
SD%Complete: 100
SDComment: Spirit guides in battlegrounds will revive all players every 30 sec
SDCategory: Battlegrounds
EndScriptData */

#include "scriptPCH.h"

// **** Script Info ****
// Spiritguides in battlegrounds resurrecting many players at once
// every 30 seconds - through a channeled spell, which gets autocasted
// the whole time
// if spiritguide despawns all players around him will get teleported
// to the next spiritguide
// here i'm not sure, if a dummyspell exist for it

// **** Quick Info ****
// battleground spiritguides - this script handles gossipHello
// and JustDied also it let autocast the channel-spell

enum
{
    SPELL_SPIRIT_HEAL_CHANNEL       = 22011,                // Spirit Heal Channel
    SPELL_SPIRIT_HEAL               = 22012,                // Spirit Heal (triggered by 22011)
    SPELL_WAITING_TO_RESURRECT      = 2584                  // players who cancel this aura don't want a resurrection
};

struct npc_spirit_guideAI : ScriptedAI
{
    explicit npc_spirit_guideAI(Creature* pCreature) : ScriptedAI(pCreature)
    {
        m_rezTimer = 0;

        npc_spirit_guideAI::Reset();
    }

    void Reset() override
    {
    }

    uint32 m_rezTimer;

    void UpdateAI(uint32 const uiDiff) override
    {
        if (m_creature->GetCurrentSpell(CURRENT_CHANNELED_SPELL))
            return;

        if (m_rezTimer < uiDiff)
        {
            m_creature->CastSpell(m_creature, SPELL_SPIRIT_HEAL_CHANNEL, false);
            m_rezTimer = std::max<uint32>(BATCHING_INTERVAL, sWorld.getConfig(CONFIG_UINT32_SPELL_EFFECT_DELAY));
        }
        else
            m_rezTimer -= uiDiff;
    }

    void CorpseRemoved(uint32 &) override
    {
        // TODO: would be better to cast a dummy spell
        Map* pMap = m_creature->GetMap();

        if (!pMap || !pMap->IsBattleGround())
            return;

        Map::PlayerList const &PlayerList = pMap->GetPlayers();

        for (const auto& itr : PlayerList)
        {
            Player* pPlayer = itr.getSource();
            if (!pPlayer || !pPlayer->IsWithinDistInMap(m_creature, 20.0f) || !pPlayer->HasAura(SPELL_WAITING_TO_RESURRECT) || pPlayer->IsAlive())
                continue;

            // repop player again - now this node won't be counted and another node is searched
            pPlayer->RepopAtGraveyard();
        }
    }

    void AttackedBy(Unit* /*pWho*/) override
    {
    }

    void AttackStart(Unit* /*pWho*/) override
    {
    }

    void DamageTaken(Unit* /*pFrom*/, uint32 &damage) override
    {
        damage = 0;
    }
};

bool GossipHello_npc_spirit_guide(Player* pPlayer, Creature* pCreature)
{
    pPlayer->CastSpell(pPlayer, SPELL_WAITING_TO_RESURRECT, true);
    return true;
}

CreatureAI* GetAI_npc_spirit_guide(Creature* pCreature)
{
    return new npc_spirit_guideAI(pCreature);
}

enum
{
    SPELL_SPAWN_EFFECT     = 23235,
    SPELL_BUFF_ALLIANCE_15 = 23033,
    SPELL_BUFF_HORDE_15    = 23033,
    SPELL_BUFF_ALLIANCE_10 = 23574,
    SPELL_BUFF_HORDE_10    = 23033,
};
/*
[SQL]
-- script_name
UPDATE creature_template SET script_name="npc_etendard" WHERE entry IN
(
-- Alliance Alterac
14752,
-- Alliance
14465,
-- Horde Alterac
14751,
-- Horde
14466
);
-- Ajout des sorts
-- Alliance Alterac
UPDATE creature_template SET spell1=23574 WHERE entry = 14752;
-- Alliance
UPDATE creature_template SET spell1=23033 WHERE entry = 14465;
-- Horde Alterac
-- Horde
UPDATE creature_template SET spell1=23576 WHERE entry = 14751;
UPDATE creature_template SET spell1=23036 WHERE entry = 14466;
*/
struct npc_etendardAI : NullCreatureAI
{
    explicit npc_etendardAI(Creature* pCreature) : NullCreatureAI(pCreature)
    {
        m_bSpawned = false;
        m_bAutoRepeatSpell = pCreature->GetCreatureInfo()->totem_spell_id;
    }

    bool m_bSpawned;
    uint32 m_bAutoRepeatSpell;

    void UpdateAI(uint32 const uiDiff) override
    {
        if (!m_bSpawned)
        {
            m_creature->SetFlag(UNIT_FIELD_FLAGS, UNIT_FLAG_IMMUNE_TO_NPC);
            m_creature->SetDefaultMovementType(IDLE_MOTION_TYPE);
            m_creature->CastSpell(m_creature, SPELL_SPAWN_EFFECT, true);
            m_creature->CastSpell(m_creature, m_bAutoRepeatSpell, true);
            m_bSpawned = true;
        }
    }
};

// Used by neutral banners in battlegrounds.
// Faction specific banners are go type 1 not 10.
// 23932 - A-Mid Trigger (Arathi Basin)
// 23935 - H-Mid Trigger (Arathi Basin)
// 23936 - Mid Trigger (Arathi Basin)
// 23937 - ALT -N Trigger (Arathi Basin)
// 23938 - ALT -S Trigger (Arathi Basin)
// 24677 - GY Mid Trigger (Alterac Valley)
struct BattlegroundBannerTriggerScript : SpellScript
{
    bool OnEffectExecute(Spell* spell, SpellEffectIndex effIdx) const final
    {
        if (effIdx == EFFECT_INDEX_0 && spell->m_casterGo)
        {
            if (Player* player = ToPlayer(spell->GetUnitTarget()))
            {
                if (BattleGround* bg = player->GetBattleGround())
                    bg->EventPlayerClickedOnFlag(player, spell->m_casterGo);
            }
        }
        return true;
    }
};

SpellScript* GetScript_BattlegroundBannerTrigger(SpellEntry const*)
{
    return new BattlegroundBannerTriggerScript();
}

CreatureAI* GetAI_npc_etendard(Creature* pCreature)
{
    return new npc_etendardAI(pCreature);
}

// Turtle: a flag carrier standing on their own flag captures it (also when the
// capture area trigger does not fire)
enum FlagSpellsWS
{
    AT_SILVERWING_FLAG   = 3646,
    AT_WARSONG_FLAG      = 3647,

    AURA_WARSONG_FLAG    = 23333,
    AURA_SILVERWING_FLAG = 23335,

    GO_SILVERWING_FLAG   = 179830,
    GO_WARSONG_FLAG      = 179831,
};

struct go_wsg_flagAI : public GameObjectAI
{
    go_wsg_flagAI(GameObject * pGo) : GameObjectAI(pGo)
    {
        m_checkForPlayerTimer = 0;
    }

    uint32 m_checkForPlayerTimer;

    void UpdateAI(uint32 const diff) override
    {
        if (m_checkForPlayerTimer < diff)
        {
            Map* pMap = me->FindMap();
            if (!pMap)
                return;

            Map::PlayerList const& playerList = pMap->GetPlayers();
            for (const auto& itr : playerList)
            {
                Player* pPlayer = itr.getSource();
                if (!pPlayer || !pPlayer->IsWithinDistInMap(me, 3.0f))
                    continue;

                BattleGround* bg = pPlayer->GetBattleGround();
                if (!bg)
                    continue;

                switch (me->GetEntry())
                {
                    case GO_SILVERWING_FLAG:
                        if (pPlayer->HasAura(AURA_WARSONG_FLAG))
                            bg->HandleAreaTrigger(pPlayer, AT_SILVERWING_FLAG);
                        break;
                    case GO_WARSONG_FLAG:
                        if (pPlayer->HasAura(AURA_SILVERWING_FLAG))
                            bg->HandleAreaTrigger(pPlayer, AT_WARSONG_FLAG);
                        break;
                    default:
                        sLog.outError("WSG flag script assigned to wrong gobject.");
                        break;
                }
            }
            m_checkForPlayerTimer = 1000;
        }
        else
            m_checkForPlayerTimer -= diff;
    }
};

GameObjectAI* GetAIgo_wsg_flag(GameObject* pGo)
{
    return new go_wsg_flagAI(pGo);
}

void AddSC_battleground()
{
    Script* newscript;

    newscript = new Script;
    newscript->Name = "npc_spirit_guide";
    newscript->GetAI = &GetAI_npc_spirit_guide;
    newscript->pGossipHello = &GossipHello_npc_spirit_guide;
    newscript->RegisterSelf();

    newscript = new Script;
    newscript->Name = "npc_etendard";
    newscript->GetAI = &GetAI_npc_etendard;
    newscript->RegisterSelf();

    newscript = new Script;
    newscript->Name = "spell_battleground_banner_trigger";
    newscript->GetSpellScript = &GetScript_BattlegroundBannerTrigger;
    newscript->RegisterSelf();

    newscript = new Script;
    newscript->Name = "go_wsg_flag";
    newscript->GOGetAI = &GetAIgo_wsg_flag;
    newscript->RegisterSelf();
}
