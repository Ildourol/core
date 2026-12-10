/*
 * Copyright (C) 2020-2021 Turtle WoW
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

#ifndef GUILD_BANK_H
#define GUILD_BANK_H

#include "Common.h"
#include "ItemDefines.h"
#include <string>
#include <unordered_map>
#include <vector>

class Field;
class Guild;
class Item;
class Player;

// TortoiseWoW's guild bank: up to five tabs of 98 slots and a money store per
// guild (a second one for its Inferno characters), driven by the client's
// guild bank frame through TW_GUILDBANK addon messages. Tables guild_bank,
// guild_bank_tabs, guild_bank_money and guild_bank_log, as Tortoise stores them.
struct BankItem
{
    uint32 guildid = 0;
    uint32 guid = 0;
    std::string Name;                       // with the random property suffix
    uint32 tab = 0;
    uint32 slot = 0;
    uint32 item_template = 0;
    uint32 creatorGuid = 0;
    uint32 giftCreatorGuid = 0;
    uint32 count = 0;
    uint32 maxStackSize = 1;
    int32 duration = 0;
    std::string charges;
    uint32 flags = 0;
    std::string enchantments;
    uint32 enchant = 0;
    int32 randomPropertyId = 0;
    uint32 transmogrifyId = 0;
    uint32 durability = 0;
    uint32 text = 0;
    int8 generated_loot = 0;
    bool is_inferno = false;
    uint32 quality = 0;
    ItemUpdateState state = ITEM_UNCHANGED;

    void LoadFromDB(Field* fields);
    void AddToDB() const;
    void SaveToDB() const;
    void DeleteFromDB() const;
};

struct BankLog
{
    uint32 player = 0;
    uint8 action = 0;
    uint8 tab = 0;
    uint32 item = 0;
    uint32 enchant = 0;
    int32 randomPropertyId = 0;
    uint32 count = 0;
    uint32 stamp = 0;
    std::string playerName;
    std::string itemName;
    std::string itemQuality;
    uint32 state = 0;
};

struct MoneyLog
{
    uint32 player = 0;
    uint8 action = 0;
    uint32 money = 0;
    uint32 stamp = 0;
    std::string playerName;
    uint32 state = 0;
};

struct BankTab
{
    std::string name;
    std::string icon;
    uint8 withdrawals = 0;
    uint8 minrank = 0;
};

typedef std::unordered_map<uint32, BankLog> LogMap;
typedef std::unordered_map<uint32, MoneyLog> MoneyLogMap;

class GuildBank
{
    public:
        GuildBank(Guild* guild, bool isInfernoBank);
        ~GuildBank();

        void HandleAddonMessages(std::string const& msg, Player* player);
        void SaveToDB();
        void DeleteFromDB();
        // A rank was deleted: tabs that needed it now need the rank above.
        void UpdateMinranks(uint32 rank, Player* player);

    private:
        std::string prefix = "TW_GUILDBANK";
        uint32 b_tabs = 0;
        std::vector<BankItem*> b_items;
        std::unordered_map<uint32, BankTab> b_tabInfo;
        std::unordered_map<uint32, LogMap> b_log;
        MoneyLogMap b_moneyLog;
        std::vector<BankItem> b_itemUpdateQueue;
        bool b_saveLock = false;
        bool b_tabs_changed = false;
        bool b_money_changed = false;
        bool b_moneyLog_changed = false;
        bool b_log_changed = false;
        bool b_infernoBank = false;
        Guild* _guild = nullptr;
        Player* _player = nullptr;
        uint32 guildid = 0;
        uint32 playerGuid = 0;
        uint32 playerRankIndex = 0;
        uint32 b_money = 0;

        // startup
        void SetPlayer(Player* player);
        void LoadBank();
        // bank and tabs
        void UnlockGuildBank(std::string msg);
        void UnlockTab(std::string msg);
        void UnlockTabCost(std::string msg);
        void UpdateTab(std::string msg);
        bool IsUnlockedTab(uint32 tab) const { return tab >= 1 && tab <= b_tabs; }
        // money
        void SendBankMoney();
        void SendBankInfo();
        void DepositMoney(std::string msg);
        void WithdrawMoney(std::string msg);
        // access
        bool CanAccessTab(uint8 tab, uint8 action);
        bool IsItemBankable(Item* bItem);
        // item actions
        void SendTabItems(std::string msg);
        void DepositItem(std::string msg);
        void DepositItemInFreeSlot(uint32 bankTab, Item* pItem);
        void DepositItemInSlot(uint32 bankTab, uint32 bankSlot, Item* pItem, uint32 count, uint32 remainer, ItemUpdateState state, bool stack);
        void WithdrawItem(std::string msg);
        void WithdrawItem(uint32 bankTab, uint32 bankSlot, uint32 count, uint32 playerBag, uint32 playerSlot, BankItem* bItem, Item* pItem, uint32 remainer, bool swap);
        void SwapItems(Item* bagItem, BankItem* bankItem);
        void MoveItem(std::string msg);
        void MoveItem(BankItem* sItem, BankItem* dItem, uint8 bankTab, uint8 fromSlot, uint8 toSlot);
        void SplitItem(std::string msg);
        void DestroyItem(std::string msg);
        // weekly withdrawals
        void SendTabWithdrawalsLeft(uint8 tab);
        void SendTabWithdrawalsLeft(std::string msg);
        uint8 GetTabWithdrawalsLeft(uint8 tab);
        // log
        void LoadLog();
        void AppendLog(uint32 index, uint32 tab, Field* fields, uint32 state);
        void SendTabLog(std::string msg);
        void SendMoneyLog(std::string msg);
        void LogAction(uint8 action, uint32 tab, uint32 itemID, uint32 count, BankItem* bItem);
        // helpers
        void SendGuildMessage(std::string message);
        uint32 GetNewGuid();
        static std::string GetItemName(uint32 itemId, int32 randomPropertyId);
        // item handlers
        void AddItem(BankItem* pItem);
        void DeleteItem(BankItem* pItem);
        BankItem* CloneBankItem(BankItem* sItem);
        void CloneItem(Item* item, BankItem* bItem);
        void CloneItem(BankItem* bItem, Item* pItem);
        BankItem* GetItem(uint32 tab, uint32 slot);
};

#endif
