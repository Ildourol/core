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

#include "CustomMerchantMgr.h"
#include "Conditions.h"
#include "Creature.h"
#include "Database/DatabaseEnv.h"
#include "HonorMgr.h"
#include "Item.h"
#include "ItemPrototype.h"
#include "Log.h"
#include "ObjectMgr.h"
#include "Player.h"
#include "WorldSession.h"
#include "Server/Packets/Item.h"
#include <algorithm>
#include <memory>
#include <unordered_set>
#include <nlohmann/json.hpp>

using json = nlohmann::json;

CustomMerchantMgr sCustomMerchantMgr;

namespace
{
char const* const CustomMerchantPrefix = "TW_Merchant";
std::string const CustomMerchantMessagePrefix = "TW_Merchant\t";
uint32 const CostTypeItem = 1;
uint32 const CostTypeHonor = 2;
uint32 const CostTypeConquest = 3;
size_t const ItemsPerBatch = 8;
size_t const ItemCacheUpdatesPerTick = 10;
uint32 const ItemCacheUpdateInitialDelayMs = 100;
uint32 const ItemCacheUpdateIntervalMs = 50;

// Puts an item's template into the client's cache, as an item query would.
void SendItemToCache(WorldSession* session, uint32 itemId)
{
    WorldPackets::Item::QueryItem query;
    query.itemEntry = itemId;
    session->HandleItemQuerySingleOpcode(query);
}
}

void CustomMerchantMgr::Load()
{
    m_itemsByEntry.clear();
    m_itemsById.clear();
    std::unordered_set<uint32> itemIds;

    std::unique_ptr<QueryResult> result = WorldDatabase.Query(
        "SELECT cm.`id`, cm.`entry`, cm.`item`, cm.`count`, cm.`extendedcost`, cm.`condition_id`, "
        "IFNULL(iec.`costHonour`, 0), IFNULL(iec.`costArena`, 0), "
        "IFNULL(iec.`requiredItem1`, 0), IFNULL(iec.`requiredItem2`, 0), IFNULL(iec.`requiredItem3`, 0), IFNULL(iec.`requiredItem4`, 0), IFNULL(iec.`requiredItem5`, 0), "
        "IFNULL(iec.`requiredItemCount1`, 0), IFNULL(iec.`requiredItemCount2`, 0), IFNULL(iec.`requiredItemCount3`, 0), IFNULL(iec.`requiredItemCount4`, 0), IFNULL(iec.`requiredItemCount5`, 0) "
        "FROM `custom_merchant` cm "
        "LEFT JOIN `itemextendedcost` iec ON iec.`id` = cm.`extendedcost` "
        "ORDER BY cm.`entry`, cm.`slot`, cm.`id`");

    if (!result)
    {
        sLog.Out(LOG_BASIC, LOG_LVL_MINIMAL, ">> Loaded 0 custom merchant items");
        return;
    }

    uint32 count = 0;
    do
    {
        Field* fields = result->Fetch();

        CustomMerchantItem merchantItem;
        merchantItem.id = fields[0].GetUInt32();
        merchantItem.entry = fields[1].GetUInt32();
        merchantItem.item = fields[2].GetUInt32();
        merchantItem.count = fields[3].GetUInt32();
        merchantItem.extendedCost = fields[4].GetUInt32();
        merchantItem.conditionId = fields[5].GetUInt32();
        merchantItem.honorCost = fields[6].GetUInt32();
        merchantItem.conquestCost = fields[7].GetUInt32();
        for (uint32 i = 0; i < merchantItem.itemCosts.size(); ++i)
        {
            merchantItem.itemCosts[i].item = fields[8 + i].GetUInt32();
            merchantItem.itemCosts[i].count = fields[13 + i].GetUInt32();
        }

        if (!merchantItem.id || !merchantItem.entry || !merchantItem.count)
        {
            sLog.Out(LOG_DBERROR, LOG_LVL_MINIMAL, "Table `custom_merchant` has item %u with id, entry or count 0, ignoring.", merchantItem.id);
            continue;
        }
        if (!sObjectMgr.GetCreatureTemplate(merchantItem.entry))
        {
            sLog.Out(LOG_DBERROR, LOG_LVL_MINIMAL, "Table `custom_merchant` has item %u for nonexistent creature entry %u, ignoring.", merchantItem.id, merchantItem.entry);
            continue;
        }
        if (ItemPrototype const* proto = sObjectMgr.GetItemPrototype(merchantItem.item))
            proto->Discovered = true;
        else
        {
            sLog.Out(LOG_DBERROR, LOG_LVL_MINIMAL, "Table `custom_merchant` has item %u with nonexistent item %u, ignoring.", merchantItem.id, merchantItem.item);
            continue;
        }
        if (!itemIds.insert(merchantItem.id).second)
        {
            sLog.Out(LOG_DBERROR, LOG_LVL_MINIMAL, "Table `custom_merchant` has duplicate id %u, ignoring.", merchantItem.id);
            continue;
        }

        for (CustomMerchantItemCost const& itemCost : merchantItem.itemCosts)
        {
            if (!itemCost.item)
                continue;
            if (ItemPrototype const* proto = sObjectMgr.GetItemPrototype(itemCost.item))
                proto->Discovered = true;
            else
                sLog.Out(LOG_DBERROR, LOG_LVL_MINIMAL, "Table `custom_merchant` item %u references nonexistent required item %u.", merchantItem.id, itemCost.item);
        }

        m_itemsByEntry[merchantItem.entry].push_back(merchantItem);
        ++count;
    }
    while (result->NextRow());

    for (auto const& entryItems : m_itemsByEntry)
        for (CustomMerchantItem const& item : entryItems.second)
            m_itemsById[item.id] = &item;

    sLog.Out(LOG_BASIC, LOG_LVL_MINIMAL, ">> Loaded %u custom merchant items", count);
}

bool CustomMerchantMgr::HandleAddonMessage(WorldSession* session, Player* player, std::string const& msg) const
{
    if (msg.compare(0, CustomMerchantMessagePrefix.size(), CustomMerchantMessagePrefix) != 0)
        return false;

    json const document = json::parse(msg.substr(CustomMerchantMessagePrefix.size()), nullptr, false);
    if (document.is_discarded() || !document.is_object() || !document.contains("command") || !document["command"].is_string())
        return true;

    // The merchant is the NPC the player talks to, which the click selected.
    Creature* creature = player->GetNPCIfCanInteractWith(player->GetSelectionGuid(), UNIT_NPC_FLAG_NONE);
    if (!creature || !GetItems(creature->GetEntry()))
        return true;

    std::string const command = document["command"].get<std::string>();
    if (command == "show")
    {
        SendItemList(player, creature);
        SendCurrencyUpdate(player, "show");
    }
    else if (command == "update")
        SendCurrencyUpdate(player, "update");
    else if (command == "buy" && document.contains("idx") && document["idx"].is_number_unsigned())
        BuyItem(player, creature, document["idx"].get<uint32>());

    return true;
}

CustomMerchantMgr::CustomMerchantItemList const* CustomMerchantMgr::GetItems(uint32 entry) const
{
    auto itr = m_itemsByEntry.find(entry);
    return itr != m_itemsByEntry.end() ? &itr->second : nullptr;
}

CustomMerchantItem const* CustomMerchantMgr::GetItem(uint32 id) const
{
    auto itr = m_itemsById.find(id);
    return itr != m_itemsById.end() ? itr->second : nullptr;
}

bool CustomMerchantMgr::CanUseItem(Player* player, Creature* creature, CustomMerchantItem const& merchantItem) const
{
    ItemPrototype const* proto = sObjectMgr.GetItemPrototype(merchantItem.item);
    if (!proto)
        return false;

    uint32 reqFaction = proto->RequiredReputationFaction;
    if (!reqFaction && proto->RequiredReputationRank > 0)
        reqFaction = creature->GetFactionId();
    if (uint32(player->GetReputationRank(reqFaction)) < proto->RequiredReputationRank)
        return false;

    if (proto->RequiredHonorRank && (player->GetHonorMgr().GetRank().rank < uint8(proto->RequiredHonorRank) || player->GetLevel() < proto->RequiredLevel))
        return false;

    if (merchantItem.conditionId && !player->IsGameMaster() &&
        !IsConditionSatisfied(merchantItem.conditionId, player, creature->GetMap(), creature, CONDITION_FROM_VENDOR))
        return false;

    return true;
}

bool CustomMerchantMgr::IsItemVisible(Player* player, CustomMerchantItem const& merchantItem) const
{
    ItemPrototype const* proto = sObjectMgr.GetItemPrototype(merchantItem.item);
    if (!proto)
        return false;
    if (player->IsGameMaster())
        return true;
    if ((proto->AllowableClass & player->GetClassMask()) == 0 && proto->Bonding == BIND_WHEN_PICKED_UP)
        return false;
    return (proto->AllowableRace & player->GetRaceMask()) != 0;
}

void CustomMerchantMgr::SendItemList(Player* player, Creature* creature) const
{
    CustomMerchantItemList const* items = GetItems(creature->GetEntry());
    if (!items)
        return;

    std::vector<CustomMerchantItem const*> visibleItems;
    for (CustomMerchantItem const& item : *items)
        if (IsItemVisible(player, item))
            visibleItems.push_back(&item);

    // The frame needs the sold items and the item costs in the client's cache.
    std::vector<uint32> queryItemList;
    std::unordered_set<uint32> queryItems;
    for (CustomMerchantItem const* item : visibleItems)
        if (queryItems.insert(item->item).second)
            queryItemList.push_back(item->item);
    for (CustomMerchantItem const* item : visibleItems)
        for (CustomMerchantItemCost const& itemCost : item->itemCosts)
            if (itemCost.item && itemCost.count && queryItems.insert(itemCost.item).second)
                queryItemList.push_back(itemCost.item);
    ScheduleItemCacheUpdates(player, queryItemList);

    for (size_t begin = 0; begin < visibleItems.size(); begin += ItemsPerBatch)
    {
        json batch = json::array();
        size_t const end = std::min(begin + ItemsPerBatch, visibleItems.size());
        for (size_t i = begin; i < end; ++i)
        {
            CustomMerchantItem const& item = *visibleItems[i];
            json extCost = json::array();
            if (item.honorCost)
                extCost.push_back({ { "type", CostTypeHonor }, { "value", item.honorCost } });
            if (item.conquestCost)
                extCost.push_back({ { "type", CostTypeConquest }, { "value", item.conquestCost } });
            for (CustomMerchantItemCost const& itemCost : item.itemCosts)
                if (itemCost.item && itemCost.count)
                    extCost.push_back({ { "type", CostTypeItem }, { "value", itemCost.item }, { "amount", itemCost.count } });

            uint32 const extCostCount = uint32(extCost.size());
            batch.push_back({
                { "id", item.id },
                { "item_id", item.item },
                { "cost", 0 },
                { "count", item.count },
                { "ext_cost", std::move(extCost) },
                { "ext_cost_count", extCostCount },
                { "can_use", CanUseItem(player, creature, item) },
            });
        }

        json const message = { { "command", "itemBatch" }, { "items", std::move(batch) } };
        player->SendAddonMessage(CustomMerchantPrefix, message.dump());
    }
}

void CustomMerchantMgr::ScheduleItemCacheUpdates(Player* player, std::vector<uint32> const& itemIds) const
{
    size_t const first = std::min(ItemCacheUpdatesPerTick, itemIds.size());
    for (size_t i = 0; i < first; ++i)
        SendItemToCache(player->GetSession(), itemIds[i]);

    uint32 delay = ItemCacheUpdateInitialDelayMs;
    for (size_t begin = first; begin < itemIds.size(); begin += ItemCacheUpdatesPerTick)
    {
        std::vector<uint32> batch(itemIds.begin() + begin, itemIds.begin() + std::min(begin + ItemCacheUpdatesPerTick, itemIds.size()));
        player->m_Events.AddLambdaEventAtOffset([player, batch]()
        {
            if (!player->IsInWorld() || !player->GetSession())
                return;
            for (uint32 item : batch)
                SendItemToCache(player->GetSession(), item);
        }, delay);
        delay += ItemCacheUpdateIntervalMs;
    }
}

void CustomMerchantMgr::SendCurrencyUpdate(Player* player, char const* command) const
{
    json const message = {
        { "command", command },
        { "totalHonor", player->GetHonorMgr().GetSpendableHonor() },
        { "totalArena", player->GetHonorMgr().GetConquestPoints() },
    };
    player->SendAddonMessage(CustomMerchantPrefix, message.dump());
}

bool CustomMerchantMgr::BuyItem(Player* player, Creature* creature, uint32 id) const
{
    CustomMerchantItem const* merchantItem = GetItem(id);
    if (!merchantItem || merchantItem->entry != creature->GetEntry())
    {
        player->SendBuyError(BUY_ERR_CANT_FIND_ITEM, creature, 0, 0);
        return false;
    }

    if (!sObjectMgr.GetItemPrototype(merchantItem->item) || !IsItemVisible(player, *merchantItem))
    {
        player->SendBuyError(BUY_ERR_CANT_FIND_ITEM, creature, merchantItem->item, 0);
        return false;
    }

    if (!CanUseItem(player, creature, *merchantItem))
    {
        player->SendBuyError(BUY_ERR_RANK_REQUIRE, creature, merchantItem->item, 0);
        return false;
    }

    HonorMgr& honor = player->GetHonorMgr();
    if (merchantItem->honorCost > honor.GetSpendableHonor() || merchantItem->conquestCost > honor.GetConquestPoints())
    {
        player->SendBuyError(BUY_ERR_NOT_ENOUGHT_MONEY, creature, merchantItem->item, 0);
        return false;
    }

    for (CustomMerchantItemCost const& itemCost : merchantItem->itemCosts)
    {
        if (itemCost.item && itemCost.count && !player->HasItemCount(itemCost.item, itemCost.count))
        {
            player->SendBuyError(BUY_ERR_NOT_ENOUGHT_MONEY, creature, merchantItem->item, 0);
            return false;
        }
    }

    ItemPosCountVec dest;
    InventoryResult msg = player->CanStoreNewItem(NULL_BAG, NULL_SLOT, dest, merchantItem->item, merchantItem->count);
    if (msg != EQUIP_ERR_OK)
    {
        player->SendEquipError(msg, nullptr, nullptr, 0, merchantItem->item);
        return false;
    }

    honor.SpendSpendableHonor(merchantItem->honorCost);
    honor.SpendConquestPoints(merchantItem->conquestCost);
    for (CustomMerchantItemCost const& itemCost : merchantItem->itemCosts)
        if (itemCost.item && itemCost.count)
            player->DestroyItemCount(itemCost.item, itemCost.count, true);

    Item* item = player->StoreNewItem(dest, merchantItem->item, true, Item::GenerateItemRandomPropertyId(merchantItem->item));
    if (!item)
    {
        // Give the currency back; the items are gone, as on Turtle.
        honor.ModifySpendableHonor(int32(merchantItem->honorCost));
        honor.AddConquestPoints(merchantItem->conquestCost);
        return false;
    }

    player->SendNewItem(item, merchantItem->count, true, false, false);
    honor.SaveCurrency();
    SendCurrencyUpdate(player, "update");
    return true;
}
