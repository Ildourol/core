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

void AddSC_turtle_npcs()
{
    Script* newscript;

    newscript = new Script;
    newscript->Name = "title_masker";
    newscript->pGossipHello = &GossipHello_title_masker;
    newscript->pGossipSelect = &GossipSelect_title_masker;
    newscript->RegisterSelf();
}
