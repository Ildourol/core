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
#include "ShopMgr.h"
#include "BattleGroundMgr.h"
#include <mutex>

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

// TortoiseWoW: the Goblin Brainwashing Device (gameobject 1000333, summoned
// with spell 46002) resets talents and saves and activates up to four specs;
// the third and fourth tabs are bought for 100 and 200 gold.
enum
{
    GOSSIP_BRAINWASHING_DEVICE  = 90350,
    BCT_RESET_TALENTS           = 66833,
    BCT_SAVE_PRIMARY_SPEC       = 66834,
    BCT_SAVE_SECONDARY_SPEC     = 66835,
    SPELL_BRAINWASHING_DEVICE   = 46002,
    SPELL_TALENT_RESET_STUN     = 27880,

    ACTION_RESET_TALENTS        = GOSSIP_ACTION_INFO_DEF + 1,
    // Spec n (1 to 4): activate at INFO_DEF + 2n, save at INFO_DEF + 2n + 1.
    ACTION_BUY_THIRD_TAB        = GOSSIP_ACTION_INFO_DEF + 10,
    ACTION_BUY_FOURTH_TAB       = GOSSIP_ACTION_INFO_DEF + 11,
};

bool GOHello_go_brainwashing_device(Player* pPlayer, GameObject* pGo)
{
    if (pPlayer->GetLevel() >= 10 && pPlayer->HasSpell(SPELL_BRAINWASHING_DEVICE) && pPlayer->IsAlive())
    {
        if (pPlayer->IsInCombat())
        {
            pPlayer->GetSession()->SendNotification("You're in combat.");
            return false;
        }

        uint32 const tabs = pPlayer->GetUnlockedSpecTabs();
        static char const* const ordinals[MAX_SAVED_TALENT_SPECS] = { "1st", "2nd", "3rd", "4th" };

        pPlayer->ADD_GOSSIP_ITEM(GOSSIP_ICON_TRAINER, int32(BCT_RESET_TALENTS), GOSSIP_SENDER_MAIN, ACTION_RESET_TALENTS);
        for (uint8 spec = 1; spec <= MAX_SAVED_TALENT_SPECS && spec <= tabs; ++spec)
        {
            if (pPlayer->HasSavedTalentSpec(spec))
            {
                std::string const text = std::string("Activate ") + ordinals[spec - 1] + " Specialization " + pPlayer->SpecTalentPoints(spec);
                pPlayer->ADD_GOSSIP_ITEM(GOSSIP_ICON_INTERACT_1, text.c_str(), GOSSIP_SENDER_MAIN, GOSSIP_ACTION_INFO_DEF + 2 * spec);
            }
            if (spec == 1)
                pPlayer->ADD_GOSSIP_ITEM(GOSSIP_ICON_TRAINER, int32(BCT_SAVE_PRIMARY_SPEC), GOSSIP_SENDER_MAIN, GOSSIP_ACTION_INFO_DEF + 3);
            else if (spec == 2)
                pPlayer->ADD_GOSSIP_ITEM(GOSSIP_ICON_TRAINER, int32(BCT_SAVE_SECONDARY_SPEC), GOSSIP_SENDER_MAIN, GOSSIP_ACTION_INFO_DEF + 5);
            else
            {
                std::string const text = std::string("Save ") + ordinals[spec - 1] + " Specialization.";
                pPlayer->ADD_GOSSIP_ITEM(GOSSIP_ICON_TRAINER, text.c_str(), GOSSIP_SENDER_MAIN, GOSSIP_ACTION_INFO_DEF + 2 * spec + 1);
            }
        }

        if (tabs < 3)
            pPlayer->ADD_GOSSIP_ITEM(GOSSIP_ICON_MONEY_BAG, "Buy 3rd Specialization tab for 100 gold.", GOSSIP_SENDER_MAIN, ACTION_BUY_THIRD_TAB);
        else if (tabs < 4)
            pPlayer->ADD_GOSSIP_ITEM(GOSSIP_ICON_MONEY_BAG, "Buy 4th Specialization tab for 200 gold.", GOSSIP_SENDER_MAIN, ACTION_BUY_FOURTH_TAB);
    }

    pPlayer->SEND_GOSSIP_MENU(GOSSIP_BRAINWASHING_DEVICE, pGo->GetGUID());
    return true;
}

bool GOSelect_go_brainwashing_device(Player* pPlayer, GameObject* /*pGo*/, uint32 /*uiSender*/, uint32 uiAction)
{
    if (!pPlayer->IsAlive() || pPlayer->GetLevel() < 10 || !pPlayer->HasSpell(SPELL_BRAINWASHING_DEVICE))
    {
        pPlayer->CLOSE_GOSSIP_MENU();
        return true;
    }

    if (pPlayer->IsInCombat())
    {
        pPlayer->GetSession()->SendNotification("You're in combat.");
        pPlayer->CLOSE_GOSSIP_MENU();
        return true;
    }

    if (uiAction == ACTION_RESET_TALENTS)
    {
        pPlayer->RemoveSpellsCausingAura(SPELL_AURA_MOD_DISARM);
        if (pPlayer->ResetTalents(false))
            pPlayer->AddAura(SPELL_TALENT_RESET_STUN);
    }
    else if (uiAction >= GOSSIP_ACTION_INFO_DEF + 2 && uiAction <= GOSSIP_ACTION_INFO_DEF + 2 * MAX_SAVED_TALENT_SPECS + 1)
    {
        uint8 const spec = (uiAction - GOSSIP_ACTION_INFO_DEF) / 2;
        bool const save = (uiAction - GOSSIP_ACTION_INFO_DEF) % 2;
        if (spec > pPlayer->GetUnlockedSpecTabs())
        {
            // a tab the character has not bought
        }
        else if (!save)
        {
            pPlayer->RemoveSpellsCausingAura(SPELL_AURA_MOD_DISARM);
            pPlayer->ActivateTalentSpec(spec);
        }
        else if (pPlayer->GetFreeTalentPoints())
            pPlayer->GetSession()->SendNotification("You have unspent talent points.");
        else
            pPlayer->SaveTalentSpec(spec);
    }
    else if (uiAction == ACTION_BUY_THIRD_TAB || uiAction == ACTION_BUY_FOURTH_TAB)
    {
        uint32 const cost = (uiAction == ACTION_BUY_THIRD_TAB ? 100 : 200) * GOLD;
        uint32 const tab = uiAction == ACTION_BUY_THIRD_TAB ? 3 : 4;
        // Only the next tab can be bought.
        if (tab == pPlayer->GetUnlockedSpecTabs() + 1)
        {
            if (pPlayer->GetMoney() < cost)
                pPlayer->GetSession()->SendNotification("Not enough money.");
            else
            {
                pPlayer->LogModifyMoney(-int32(cost), "Spec Machine");
                pPlayer->SetUnlockedSpecTabs(tab);
                ChatHandler(pPlayer).SendSysMessage("Specialization tab bought.");
            }
        }
    }

    pPlayer->CLOSE_GOSSIP_MENU();
    return true;
}

/*######
## npc_shop_refund: takes back shop purchases of the last days (ShopMgr)
######*/

enum
{
    GOSSIP_SHOP_WHICH_ITEM     = 61905,
    GOSSIP_SHOP_CONFIRM_REFUND = 61906,
};

// The purchase each character picked, until it says yes or no. Baron Bobby
// stands on both continents, whose maps update on different threads.
static std::unordered_map<uint32, uint32> g_shopRefundChoice;
static std::mutex g_shopRefundChoiceMutex;

bool GossipHello_npc_shop_refund(Player* pPlayer, Creature* pCreature)
{
    {
        std::lock_guard<std::mutex> lock(g_shopRefundChoiceMutex);
        g_shopRefundChoice.erase(pPlayer->GetGUIDLow());
    }

    uint32 count = 0;
    for (ShopLogEntry const& log : sShopMgr.GetRefundableCopy(pPlayer))
    {
        ItemPrototype const* pProto = sObjectMgr.GetItemPrototype(log.itemEntry);
        if (!pProto)
            continue;

        std::string name = pProto->Name1 ? pProto->Name1 : "";
        int const locIdx = pPlayer->GetSession()->GetSessionDbLocaleIndex();
        if (locIdx >= 0)
            if (ItemLocale const* il = sObjectMgr.GetItemLocale(pProto->ItemId))
                if (il->Name.size() > size_t(locIdx) && !il->Name[locIdx].empty())
                    name = il->Name[locIdx];

        pPlayer->ADD_GOSSIP_ITEM(GOSSIP_ICON_INTERACT_2, name.c_str(), GOSSIP_SENDER_MAIN, log.id);
        if (++count >= GOSSIP_MAX_MENU_ITEMS)
            break;
    }

    pPlayer->SEND_GOSSIP_MENU(GOSSIP_SHOP_WHICH_ITEM, pCreature->GetGUID());
    return true;
}

bool GossipSelect_npc_shop_refund(Player* pPlayer, Creature* pCreature, uint32 /*uiSender*/, uint32 uiAction)
{
    uint32 shopId = 0;
    {
        std::lock_guard<std::mutex> lock(g_shopRefundChoiceMutex);
        auto itr = g_shopRefundChoice.find(pPlayer->GetGUIDLow());
        if (itr == g_shopRefundChoice.end())
            g_shopRefundChoice[pPlayer->GetGUIDLow()] = uiAction;
        else
        {
            shopId = itr->second;
            g_shopRefundChoice.erase(itr);
        }
    }

    if (!shopId)
    {
        // A purchase was picked: ask before taking it back.
        pPlayer->ADD_GOSSIP_ITEM(GOSSIP_ICON_CHAT, "No", GOSSIP_SENDER_MAIN, GOSSIP_ACTION_INFO_DEF + 0);
        pPlayer->ADD_GOSSIP_ITEM(GOSSIP_ICON_CHAT, "Yes", GOSSIP_SENDER_MAIN, GOSSIP_ACTION_INFO_DEF + 1);
        pPlayer->SEND_GOSSIP_MENU(GOSSIP_SHOP_CONFIRM_REFUND, pCreature->GetGUID());
        return true;
    }

    if (uiAction == GOSSIP_ACTION_INFO_DEF + 1)
    {
        ShopLogEntry logCopy;
        if (!sShopMgr.TryGetLogEntry(shopId, logCopy))
            ChatHandler(pPlayer).PSendSysMessage("Shop item %u not found.", shopId);
        else if (!sShopMgr.CanRefund(logCopy, pPlayer))
            ChatHandler(pPlayer).SendSysMessage("This shop item is not eligible for refund.");
        else
            sShopMgr.Refund(shopId, pPlayer);
    }
    pPlayer->CLOSE_GOSSIP_MENU();
    return true;
}

// TortoiseWoW's Blood Ring arena master (Tortoise's arena_master): solo or as a
// group of three. The queue join runs on the world thread.
enum
{
    TEXT_ARENA_MASTER_SOLO   = 66862,
    TEXT_ARENA_MASTER_GROUP  = 66863,
    GOSSIP_TEXT_ARENA_MASTER = 195007,
};

bool GossipHello_arena_master(Player* pPlayer, Creature* pCreature)
{
    pPlayer->ADD_GOSSIP_ITEM(GOSSIP_ICON_BATTLE, TEXT_ARENA_MASTER_SOLO, GOSSIP_SENDER_MAIN, 1);
    if (pPlayer->GetGroup())
        pPlayer->ADD_GOSSIP_ITEM(GOSSIP_ICON_BATTLE, TEXT_ARENA_MASTER_GROUP, GOSSIP_SENDER_MAIN, 2);
    pPlayer->SEND_GOSSIP_MENU(GOSSIP_TEXT_ARENA_MASTER, pCreature->GetGUID());
    return true;
}

bool GossipSelect_arena_master(Player* pPlayer, Creature* /*pCreature*/, uint32 /*uiSender*/, uint32 uiAction)
{
    if (uiAction == 1 || uiAction == 2)
        sBattleGroundMgr.ScheduleArenaQueueJoin(pPlayer->GetObjectGuid(), uiAction == 2);

    pPlayer->CLOSE_GOSSIP_MENU();
    return true;
}

void AddSC_turtle_npcs()
{
    Script* newscript;

    newscript = new Script;
    newscript->Name = "arena_master";
    newscript->pGossipHello = &GossipHello_arena_master;
    newscript->pGossipSelect = &GossipSelect_arena_master;
    newscript->RegisterSelf();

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

    newscript = new Script;
    newscript->Name = "go_brainwashing_device";
    newscript->pGOHello = &GOHello_go_brainwashing_device;
    newscript->pGOGossipSelect = &GOSelect_go_brainwashing_device;
    newscript->RegisterSelf();

    newscript = new Script;
    newscript->Name = "npc_shop_refund";
    newscript->pGossipHello = &GossipHello_npc_shop_refund;
    newscript->pGossipSelect = &GossipSelect_npc_shop_refund;
    newscript->RegisterSelf();
}
