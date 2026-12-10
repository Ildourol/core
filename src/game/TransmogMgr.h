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

#ifndef TRANSMOG_MGR_H
#define TRANSMOG_MGR_H

#include "Common.h"
#include <memory>
#include <string>
#include <unordered_set>
#include <vector>

class Player;
class Item;
class QueryResult;
struct ItemPrototype;

// TortoiseWoW's transmogrification. A character collects the looks of the items
// it equips (character_transmogs). At a fashion NPC (UNIT_NPC_FLAG_TRANSMOG)
// the client's transmog frame talks to the server with TW_TRANSMOG addon
// messages; giving an equipped item a collected look costs one Fashion Coin
// and makes a replica item template (ObjectMgr, item_transmogs) whose display
// the item shows from then on (item_instance.transmogrify_id).
class TransmogMgr
{
    public:
        explicit TransmogMgr(Player* owner) : m_owner(owner) {}

        void LoadFromDB(std::unique_ptr<QueryResult> result);
        void HandleAddonMessage(std::string const& msg);

        // Result codes as the client's frame knows them: 0 done, 1 no item,
        // 2 bad slot, 3 look not collected, 4 unknown item, 5 look does not
        // fit, 11 no Fashion Coin.
        uint8 ApplyTransmog(uint8 slot, uint32 sourceItemId);
        std::string GetTransmogStatus() const;

        bool HasTransmog(uint32 itemId) const;
        void AddToCollection(uint32 itemId);
        void RemoveFromCollection(uint32 itemId);
        void RemoveTransmog(Item* item);

        static bool IsValidTransmogForDest(ItemPrototype const* source, ItemPrototype const* dest);

    private:
        std::vector<uint32> GetAvailableTransmogs(ItemPrototype const* dest) const;
        void SendAvailableTransmogs(uint8 inventorySlot, uint32 destItemId) const;
        static uint8 ServerSlotToClientSlot(uint8 slot);

        Player* m_owner;
        std::unordered_set<uint32> m_transmogs;
};

#endif
