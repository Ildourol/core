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

#ifndef CUSTOM_MERCHANT_MGR_H
#define CUSTOM_MERCHANT_MGR_H

#include "Common.h"
#include <array>
#include <string>
#include <unordered_map>
#include <vector>

class Creature;
class Player;
class WorldSession;

struct CustomMerchantItemCost
{
    uint32 item = 0;
    uint32 count = 0;
};

struct CustomMerchantItem
{
    uint32 id = 0;
    uint32 entry = 0;
    uint32 item = 0;
    uint32 count = 1;
    uint32 extendedCost = 0;
    uint32 conditionId = 0;
    uint32 honorCost = 0;
    uint32 conquestCost = 0;
    std::array<CustomMerchantItemCost, 5> itemCosts;
};

// TortoiseWoW's custom merchant: NPCs in `custom_merchant` sell for PvP
// currency (spendable honor, conquest points) and items (`itemextendedcost`)
// through the client's merchant frame, which talks with TW_Merchant addon
// messages carrying JSON ({"command":"show"|"update"|"buy","idx":<id>}).
class CustomMerchantMgr
{
    public:
        void Load();
        // True when the message was a TW_Merchant request (handled or not).
        bool HandleAddonMessage(WorldSession* session, Player* player, std::string const& msg) const;

    private:
        typedef std::vector<CustomMerchantItem> CustomMerchantItemList;

        void SendItemList(Player* player, Creature* creature) const;
        void SendCurrencyUpdate(Player* player, char const* command) const;
        void ScheduleItemCacheUpdates(Player* player, std::vector<uint32> const& itemIds) const;
        bool BuyItem(Player* player, Creature* creature, uint32 id) const;
        bool IsItemVisible(Player* player, CustomMerchantItem const& merchantItem) const;
        bool CanUseItem(Player* player, Creature* creature, CustomMerchantItem const& merchantItem) const;
        CustomMerchantItem const* GetItem(uint32 id) const;
        CustomMerchantItemList const* GetItems(uint32 entry) const;

        std::unordered_map<uint32, CustomMerchantItemList> m_itemsByEntry;
        std::unordered_map<uint32, CustomMerchantItem const*> m_itemsById;
};

extern CustomMerchantMgr sCustomMerchantMgr;

#endif
