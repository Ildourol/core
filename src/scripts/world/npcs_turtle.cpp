/*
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

// NPCs of TortoiseWoW's own systems (titles, challenges, ...), from
// TortoiseWoW's random_scripts.

#include "scriptPCH.h"

/*
 * title_masker: Clyde "The Shaddy" (50073) and Bustus "The Rascal" (50074)
 * hide a character's PvP rank for 5 gold and show it again for free.
 */

enum
{
    GOSSIP_TEXT_TITLE_MASKER    = 90003,
    TEXT_MASKER_GOODBYE         = 66847,
    TEXT_MASKER_SHOW_RANK       = 66848,
    TEXT_MASKER_HIDE_RANK       = 66849,
    TITLE_MASKER_PRICE          = 5 * GOLD,
};

bool GossipHello_title_masker(Player* pPlayer, Creature* pCreature)
{
    pPlayer->ADD_GOSSIP_ITEM(GOSSIP_ICON_CHAT, TEXT_MASKER_GOODBYE, GOSSIP_SENDER_MAIN, GOSSIP_ACTION_INFO_DEF);
    if (pPlayer->IsIgnoringTitles())
        pPlayer->ADD_GOSSIP_ITEM(GOSSIP_ICON_CHAT, TEXT_MASKER_SHOW_RANK, GOSSIP_SENDER_MAIN, GOSSIP_ACTION_INFO_DEF + 1);
    else if (pPlayer->GetMoney() >= TITLE_MASKER_PRICE)
        pPlayer->ADD_GOSSIP_ITEM(GOSSIP_ICON_CHAT, TEXT_MASKER_HIDE_RANK, GOSSIP_SENDER_MAIN, GOSSIP_ACTION_INFO_DEF + 2);
    pPlayer->SEND_GOSSIP_MENU(GOSSIP_TEXT_TITLE_MASKER, pCreature->GetGUID());
    return true;
}

bool GossipSelect_title_masker(Player* pPlayer, Creature* /*pCreature*/, uint32 /*uiSender*/, uint32 uiAction)
{
    if (uiAction == GOSSIP_ACTION_INFO_DEF + 1 && pPlayer->IsIgnoringTitles())
    {
        pPlayer->SetIgnoringTitles(false);
        ChatHandler(pPlayer).SendSysMessage("Please logout and login again!");
    }
    else if (uiAction == GOSSIP_ACTION_INFO_DEF + 2 && !pPlayer->IsIgnoringTitles() && pPlayer->GetMoney() >= TITLE_MASKER_PRICE)
    {
        pPlayer->SetIgnoringTitles(true);
        pPlayer->ModifyMoney(-int32(TITLE_MASKER_PRICE));
        ChatHandler(pPlayer).PSendSysMessage("|cffff8040You carefully place 5 gold coins in the dealer's hand.|r");
        ChatHandler(pPlayer).SendSysMessage("Please logout and login again!");
    }

    pPlayer->CLOSE_GOSSIP_MENU();
    return true;
}

/*
 * glyph_master: the glyph masters (51540-51547) sell the challenge glyphs and
 * take challenges away again.
 */

enum
{
    GOSSIP_TEXT_GLYPH_MASTER        = 51547,
    TEXT_GLYPH_BROWSE               = 66628,
    TEXT_GLYPH_DROP_SLOW_AND_STEADY = 66629,
    TEXT_GLYPH_DROP_EXHAUSTION      = 66630,
    TEXT_GLYPH_DROP_WAR_MODE        = 66631,
    TEXT_GLYPH_DROP_VAGRANT         = 67035,
    TEXT_GLYPH_DROP_BOARING         = 67037,
    TEXT_GLYPH_INFO_FIRST           = 66632,                // to 66635
    GOSSIP_TEXT_GLYPH_INFO_FIRST    = 52129,                // to 52132
    QUEST_WAR_MODE                  = 55055,
};

bool GossipHello_glyph_master(Player* pPlayer, Creature* pCreature)
{
    if (pCreature->IsVendor())
        pPlayer->ADD_GOSSIP_ITEM(GOSSIP_ICON_VENDOR, TEXT_GLYPH_BROWSE, GOSSIP_SENDER_MAIN, GOSSIP_ACTION_INFO_DEF + 1);

    if (pPlayer->HasChallenge(CHALLENGE_SLOW_AND_STEADY))
        pPlayer->ADD_GOSSIP_ITEM(GOSSIP_ICON_CHAT, TEXT_GLYPH_DROP_SLOW_AND_STEADY, GOSSIP_SENDER_MAIN, GOSSIP_ACTION_INFO_DEF + 2);

    if (pPlayer->HasChallenge(CHALLENGE_EXHAUSTION_MODE))
        pPlayer->ADD_GOSSIP_ITEM(GOSSIP_ICON_CHAT, TEXT_GLYPH_DROP_EXHAUSTION, GOSSIP_SENDER_MAIN, GOSSIP_ACTION_INFO_DEF + 3);

    // Turtle offers this at level 60 or while the War Mode quest was never taken.
    if (pPlayer->HasChallenge(CHALLENGE_WAR_MODE) &&
        (pPlayer->GetLevel() == PLAYER_MAX_LEVEL || pPlayer->GetQuestStatus(QUEST_WAR_MODE) == QUEST_STATUS_NONE))
        pPlayer->ADD_GOSSIP_ITEM(GOSSIP_ICON_CHAT, TEXT_GLYPH_DROP_WAR_MODE, GOSSIP_SENDER_MAIN, GOSSIP_ACTION_INFO_DEF + 4);

    if (pPlayer->HasChallenge(CHALLENGE_VAGRANT_MODE) && pPlayer->GetLevel() < PLAYER_MAX_LEVEL)
        pPlayer->ADD_GOSSIP_ITEM(GOSSIP_ICON_CHAT, TEXT_GLYPH_DROP_VAGRANT, GOSSIP_SENDER_MAIN, GOSSIP_ACTION_INFO_DEF + 9);

    if (pPlayer->HasChallenge(CHALLENGE_BOARING_MODE) && pPlayer->GetLevel() < PLAYER_MAX_LEVEL)
        pPlayer->ADD_GOSSIP_ITEM(GOSSIP_ICON_CHAT, TEXT_GLYPH_DROP_BOARING, GOSSIP_SENDER_MAIN, GOSSIP_ACTION_INFO_DEF + 10);

    for (uint32 i = 0; i < 4; ++i)
        pPlayer->ADD_GOSSIP_ITEM(GOSSIP_ICON_CHAT, TEXT_GLYPH_INFO_FIRST + i, GOSSIP_SENDER_MAIN, GOSSIP_ACTION_INFO_DEF + 5 + i);

    pPlayer->SEND_GOSSIP_MENU(GOSSIP_TEXT_GLYPH_MASTER, pCreature->GetGUID());
    return true;
}

bool GossipSelect_glyph_master(Player* pPlayer, Creature* pCreature, uint32 /*uiSender*/, uint32 uiAction)
{
    switch (uiAction)
    {
        case GOSSIP_ACTION_INFO_DEF + 1:
            pPlayer->SEND_VENDORLIST(pCreature->GetGUID());
            return true;
        case GOSSIP_ACTION_INFO_DEF + 2:
            if (pPlayer->HasChallenge(CHALLENGE_SLOW_AND_STEADY))
                pPlayer->RemoveSpell(SPELL_SLOW_AND_STEADY, false, false);
            break;
        case GOSSIP_ACTION_INFO_DEF + 3:
            if (pPlayer->HasChallenge(CHALLENGE_EXHAUSTION_MODE))
                pPlayer->RemoveSpell(SPELL_EXHAUSTION_MODE, false, false);
            break;
        case GOSSIP_ACTION_INFO_DEF + 4:
            if (pPlayer->HasChallenge(CHALLENGE_WAR_MODE))
            {
                pPlayer->CompleteQuest(QUEST_WAR_MODE);
                pPlayer->RemoveSpell(SPELL_WAR_MODE, false, false);
            }
            break;
        case GOSSIP_ACTION_INFO_DEF + 5:
        case GOSSIP_ACTION_INFO_DEF + 6:
        case GOSSIP_ACTION_INFO_DEF + 7:
        case GOSSIP_ACTION_INFO_DEF + 8:
            pPlayer->SEND_GOSSIP_MENU(GOSSIP_TEXT_GLYPH_INFO_FIRST + uiAction - (GOSSIP_ACTION_INFO_DEF + 5), pCreature->GetGUID());
            return true;
        case GOSSIP_ACTION_INFO_DEF + 9:
            if (pPlayer->HasChallenge(CHALLENGE_VAGRANT_MODE))
                pPlayer->RemoveSpell(SPELL_VAGRANT_MODE, false, false);
            break;
        case GOSSIP_ACTION_INFO_DEF + 10:
            if (pPlayer->HasChallenge(CHALLENGE_BOARING_MODE))
                pPlayer->RemoveSpell(SPELL_BOARING_MODE, false, false);
            break;
    }

    pPlayer->CLOSE_GOSSIP_MENU();
    return true;
}

/*
 * npc_mysterious_stranger (81030): his quest "Stay awhile and listen..."
 * (80388) starts hardcore mode.
 */

enum
{
    QUEST_STAY_AWHILE_AND_LISTEN = 80388,
};

bool QuestAccept_npc_mysterious_stranger(Player* pPlayer, Creature* pQuestGiver, Quest const* pQuest)
{
    if (pQuest->GetQuestId() == QUEST_STAY_AWHILE_AND_LISTEN)
    {
        pQuestGiver->HandleEmote(EMOTE_ONESHOT_LAUGH);
        pQuestGiver->MonsterSay("What would misery, frustration, and pain bring you? Fame? Glory?", LANG_UNIVERSAL, pPlayer);
        ChatHandler(pPlayer).SendSysMessage("If you complete this quest you will become mortal. In this mode you only have one life and can only trade and group up with other mortal players. Your bag, bank and mail items will be destroyed.");
    }
    return false;
}

bool QuestRewarded_npc_mysterious_stranger(Player* pPlayer, Creature* pQuestGiver, Quest const* pQuest)
{
    if (pQuest->GetQuestId() == QUEST_STAY_AWHILE_AND_LISTEN)
    {
        pQuestGiver->HandleEmote(EMOTE_ONESHOT_TALK);
        pQuestGiver->MonsterSay("You are aware this won't be easy, now go and stay safe on your journey.", LANG_UNIVERSAL, pPlayer);
        return pPlayer->SetupHardcoreMode();
    }
    return false;
}

void AddSC_turtle_npcs()
{
    Script* newscript;

    newscript = new Script;
    newscript->Name = "title_masker";
    newscript->pGossipHello = &GossipHello_title_masker;
    newscript->pGossipSelect = &GossipSelect_title_masker;
    newscript->RegisterSelf();

    newscript = new Script;
    newscript->Name = "glyph_master";
    newscript->pGossipHello = &GossipHello_glyph_master;
    newscript->pGossipSelect = &GossipSelect_glyph_master;
    newscript->RegisterSelf();

    newscript = new Script;
    newscript->Name = "npc_mysterious_stranger";
    newscript->pQuestAcceptNPC = &QuestAccept_npc_mysterious_stranger;
    newscript->pQuestRewardedNPC = &QuestRewarded_npc_mysterious_stranger;
    newscript->RegisterSelf();
}
