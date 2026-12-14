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

#ifndef SHOP_MGR_H
#define SHOP_MGR_H

#include "Common.h"
#include <map>
#include <mutex>
#include <string>
#include <unordered_map>
#include <vector>

class Player;

// TortoiseWoW's shop: account tokens (realmd shop_coins) buy the items of
// the world tables shop_categories and shop_items through TW_SHOP addon
// messages; purchases are logged in realmd shop_logs.
struct ShopEntry
{
    uint32 shopId = 0;
    uint32 category = 0;
    uint32 item = 0;
    uint32 price = 0;
};

struct ShopCategory
{
    std::string name;
    std::string icon;
    std::vector<ShopEntry> items;
    std::vector<std::string> cachedEntries;    // the "Entries:" lines the client gets
};

struct ShopLogEntry
{
    uint32 id = 0;
    std::string date;
    uint32 accountId = 0;
    uint32 charGuid = 0;
    uint32 itemEntry = 0;
    uint32 price = 0;
    bool refunded = false;
    time_t time = 0;
};

class ShopMgr
{
    public:
        void Load();
        bool HandleAddonMessage(Player* player, std::string const& msg);

        ShopEntry const* GetEntry(uint32 item) const;
        // Tokens of the account (a row is created at 0 if it has none).
        int32 GetBalance(uint32 accountId) const;
        void ModifyBalance(uint32 accountId, int32 amount) const;
        std::vector<ShopLogEntry> const* GetLogEntries(uint32 accountId) const;
        ShopLogEntry* GetLogEntry(uint32 id);
        bool MarkRefunded(uint32 id);
        // The refund NPC: purchases of the character it takes back, and the refund.
        bool CanRefund(ShopLogEntry const& log, Player* player) const;
        std::vector<ShopLogEntry const*> GetRefundable(Player* player) const;
        std::vector<ShopLogEntry> GetRefundableCopy(Player* player) const;
        bool TryGetLogEntry(uint32 id, ShopLogEntry& out) const;
        bool Refund(uint32 id, Player* player);

    private:
        void SendCategories(Player* player) const;
        void SendEntries(Player* player, uint32 category) const;
        void BuyItem(Player* player, uint32 item);

        std::map<uint32, ShopCategory> m_categories;
        std::unordered_map<uint32, ShopEntry> m_entries;    // by item
        std::unordered_map<uint32, std::vector<ShopLogEntry>> m_logs;    // by account, oldest first
        uint32 m_nextLogId = 0;
        mutable std::mutex m_logsMutex;
};

extern ShopMgr sShopMgr;

#endif
