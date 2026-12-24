/*
 * Copyright (C) 2005-2011 MaNGOS <http://getmangos.com/>
 * Copyright (C) 2009-2011 MaNGOSZero <https://github.com/mangos/zero>
 * Copyright (C) 2011-2016 Nostalrius <https://nostalrius.org>
 * Copyright (C) 2016-2017 Elysium Project <https://github.com/elysium-project>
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

#ifndef _AUCTION_HOUSE_MGR_H
#define _AUCTION_HOUSE_MGR_H

#include <vector>
#include <memory>
#include <mutex>

#include "Common.h"
#include "SharedDefines.h"
#include "Policies/Singleton.h"
#include "DBCStructure.h"

class Item;
class Player;
class Unit;
class WorldPacket;

#define MIN_AUCTION_TIME (2*HOUR)

enum AuctionError
{
    AUCTION_OK                          = 0,                // depends on enum AuctionAction
    AUCTION_ERR_INVENTORY               = 1,                // depends on enum InventoryChangeResult
    AUCTION_ERR_DATABASE                = 2,                // ERR_AUCTION_DATABASE_ERROR (default)
    AUCTION_ERR_NOT_ENOUGH_MONEY        = 3,                // ERR_NOT_ENOUGH_MONEY
    AUCTION_ERR_ITEM_NOT_FOUND          = 4,                // ERR_ITEM_NOT_FOUND
    AUCTION_ERR_HIGHER_BID              = 5,                // ERR_AUCTION_HIGHER_BID
    AUCTION_ERR_BID_INCREMENT           = 7,                // ERR_AUCTION_BID_INCREMENT
    AUCTION_ERR_BID_OWN                 = 10,               // ERR_AUCTION_BID_OWN
    AUCTION_ERR_RESTRICTED_ACCOUNT      = 13                // ERR_RESTRICTED_ACCOUNT
};

enum AuctionAction
{
    AUCTION_STARTED     = 0,                                // ERR_AUCTION_STARTED
    AUCTION_REMOVED     = 1,                                // ERR_AUCTION_REMOVED
    AUCTION_BID_PLACED  = 2                                 // ERR_AUCTION_BID_PLACED
};

enum AuctionClientQueryType
{
    AUCTION_QUERY_LIST,
    AUCTION_QUERY_LIST_OWNER,
    AUCTION_QUERY_LIST_BIDDER
};

struct AuctionEntry
{
    uint32 Id = 0;
    uint32 itemGuidLow = 0;
    uint32 itemTemplate = 0;
    uint32 owner = 0;
    uint32 ownerAccount = 0;
    uint32 startbid = 0;                                    // maybe useless
    uint32 bid = 0;
    uint32 buyout = 0;
    std::string lockedIpAddress;
    time_t depositTime = 0;
    time_t expireTime = 0;
    uint32 bidder = 0;
    uint32 deposit = 0;                                     // deposit can be calculated only when creating auction
    AuctionHouseEntry const* auctionHouseEntry = nullptr;   // in AuctionHouse.dbc

    // helpers
    uint32 GetHouseId() const { return auctionHouseEntry->houseId; }
    uint32 GetHouseFaction() const { return auctionHouseEntry->faction; }
    uint32 GetAuctionCut() const;
    uint32 GetAuctionOutBid() const;
    bool BuildAuctionInfo(WorldPacket& data) const;
    void DeleteFromDB() const;
    void SaveToDB() const;
    bool IsAvailableFor(Player* player);
};

struct AuctionHouseClientQuery
{
    uint32 accountId;
    std::wstring wsearchedname;
    uint8 levelmin;
    uint8 levelmax;
    uint8 usable;
    uint32 listfrom, auctionSlotID, auctionMainCategory, auctionSubCategory, quality;
    std::vector<uint32> outbiddedAuctionIds;
};

//this class is used as auctionhouse instance
class AuctionHouseObject
{
    public:
        using Guard = std::lock_guard<std::recursive_mutex>;

        AuctionHouseObject() {}
        ~AuctionHouseObject()
        {
            Guard guard(m_auctionsLock);
            for (const auto& itr : AuctionsMap)
                delete itr.second;
        }

        typedef std::map<uint32, AuctionEntry*> AuctionEntryMap;
        typedef std::multimap<uint32, AuctionEntry*> AuctionMultiMap;

        std::recursive_mutex& GetLock() const { return m_auctionsLock; }

        uint32 GetCount()
        {
            Guard guard(m_auctionsLock);
            return AuctionsMap.size();
        }

        AuctionEntryMap *GetAuctions() { return &AuctionsMap; }

        void AddAuction(AuctionEntry* ah);

        AuctionEntry* GetAuction(uint32 id) const
        {
            Guard guard(m_auctionsLock);
            AuctionEntryMap::const_iterator itr = AuctionsMap.find(id);
            return itr != AuctionsMap.end() ? itr->second : nullptr;
        }

        bool RemoveAuction(AuctionEntry* entry);
        // Hardcore: removes the owner's auctions that have no bidder yet (item and row deleted); returns how many.
        uint32 RemoveOwnerAuctions(uint32 ownerGuidLow);

        void Update();

        void BuildListBidderItems(WorldPacket& data, Player* player, uint32 listfrom, uint32& count, uint32& totalcount);
        void BuildListOwnerItems(WorldPacket& data, Player* player, uint32 listfrom, uint32& count, uint32& totalcount);
        void BuildListAuctionItems(WorldPacket& data, Player* player,
                AuctionHouseClientQuery const& query,
            uint32& count, uint32& totalcount);
        uint32 GetAccountAuctionCount(uint32 accountId)
        {
            Guard guard(m_auctionsLock);
            return AccountAuctionMap.count(accountId);
        }
    private:
        // Lock order: acquire m_auctionsLock before AuctionHouseMgr's item lock,
        // never the reverse. Auction queries hold both across packet building.
        mutable std::recursive_mutex m_auctionsLock;
        // Map BUYOUT prices to entry for pre-sorted results. We maintain it in
        // a map rather than build the list on query for performance reasons.
        // Similarly, maintain a map of account ID -> auction entry
        AuctionMultiMap OrderedAuctionMap;
        AuctionMultiMap AccountAuctionMap;
        AuctionEntryMap AuctionsMap;
};

class AuctionHouseMgr
{
    public:
        using ItemGuard = std::lock_guard<std::recursive_mutex>;

        AuctionHouseMgr();
        ~AuctionHouseMgr();

        typedef std::unordered_map<uint32, Item*> ItemMap;

        AuctionHouseObject* GetAuctionsMap(AuctionHouseEntry const* house);

        std::recursive_mutex& GetItemsLock() const { return m_itemsLock; }

        Item* GetAItem(uint32 id)
        {
            ItemGuard guard(m_itemsLock);
            ItemMap::const_iterator itr = mAitems.find(id);
            if (itr != mAitems.end())
            {
                return itr->second;
            }
            return nullptr;
        }

        //auction messages
        void SendAuctionWonMail(AuctionEntry* auction);
        void SendAuctionSuccessfulMail(AuctionEntry* auction);
        void SendAuctionExpiredMail(AuctionEntry* auction);
        static uint32 GetAuctionDeposit(AuctionHouseEntry const* entry, uint32 time, Item* pItem);
        // TortoiseWoW: a hardcore character gets no auction mail (it may have
        // bid or sold before it took the challenge).
        static bool IsHardcoreCharacter(ObjectGuid guid);
        // Runs RemoveOwnerAuctions on every real auction house; call on the world thread.
        uint32 RemoveOwnerAuctions(uint32 ownerGuidLow);

        static uint32 GetAuctionHouseId(uint32 factionTemplateId);
        static uint32 GetAuctionHouseTeam(AuctionHouseEntry const* house);
        static AuctionHouseEntry const* GetAuctionHouseEntry(Unit* unit);
        static AuctionHouseEntry const* GetAuctionHouseEntry(uint32 factionId);

    public:
        //load first auction items, because of check if item exists, when loading
        void LoadAuctionItems();
        void LoadAuctions();
        void LoadAuctionHouses();

        void AddAItem(Item* it);
        bool RemoveAItem(uint32 id);

        void Update();

    private:
        AuctionHouseObject* MakeNewAuctionHouseObject();
        std::unordered_map<uint32, AuctionHouseObject*> m_mAuctionHouses;
        std::vector<std::unique_ptr<AuctionHouseObject>> m_vRealAuctionHouses;

        // Auction searches hold this guard while consuming Item pointers. A
        // lookup-only lock cannot protect a raw Item after GetAItem returns.
        // Lock order when both auction and item state are needed remains
        // AuctionHouseObject::m_auctionsLock, then this mutex.
        mutable std::recursive_mutex m_itemsLock;
        ItemMap             mAitems;
};

#define sAuctionMgr MaNGOS::Singleton<AuctionHouseMgr>::Instance()

#endif
