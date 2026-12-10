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
SDName: Teldrassil
SD%Complete: 100
SDComment: Sethir the Ancient (Turtle's DB still names npc_sethir; VMaNGOS moved
           him to EventAI in migration 20211224160948, which needs condition
           20264 that Turtle's world lacks). Mist is VMaNGOS's DB script.
SDCategory: Teldrassil
EndScriptData */

#include "scriptPCH.h"

/*####
# npc_sethir
####*/

struct npc_sethirAI : public ScriptedAI
{
    npc_sethirAI(Creature* pCreature) : ScriptedAI(pCreature)
    {
        Reset();
    }

    void Reset() override { }

    void Aggro(Unit* pUnit) override
    {
        m_creature->MonsterSay(66151);
        for (uint32 counter = 0; counter < 6; counter++)
        {
            if (Creature* summoned = DoSpawnCreature(6911, 8.0f, TEMPSUMMON_TIMED_OR_CORPSE_DESPAWN, 1000))
                if (summoned->AI())
                    summoned->AI()->AttackStart(pUnit);
        }
    }

    void UpdateAI(uint32 const diff) override
    {
        if (!m_creature->SelectHostileTarget() || !m_creature->GetVictim())
            return;

        DoMeleeAttackIfReady();
    }
};

CreatureAI* GetAI_npc_sethir(Creature* pCreature)
{
    return new npc_sethirAI(pCreature);
}

void AddSC_teldrassil()
{
    Script* newscript;

    newscript = new Script;
    newscript->Name = "npc_sethir";
    newscript->GetAI = &GetAI_npc_sethir;
    newscript->RegisterSelf();
}
