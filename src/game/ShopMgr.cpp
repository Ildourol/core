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

#include "ShopMgr.h"
#include "Chat.h"
#include "CollectionMgr.h"
#include "Pet.h"
#include "SpellMgr.h"
#include "TransmogMgr.h"
#include "Database/DatabaseEnv.h"
#include "Item.h"
#include "ItemPrototype.h"
#include "Log.h"
#include "ObjectMgr.h"
#include "Player.h"
#include "World.h"
#include "WorldSession.h"
#include <algorithm>
#include <cstdio>
#include <ctime>
#include <iterator>
#include <memory>

ShopMgr sShopMgr;

namespace
{
char const* const ShopPrefix = "TW_SHOP";
std::string const ShopMessagePrefix = "TW_SHOP\t";

// Tortoise's region column: 0 everywhere, 1 Europe, 2 China (its SEA network).
uint8 const ShopRegionChina = 2;

// Race change tokens are not sold on PvP realms.
uint32 const RaceChangeItems[] = { 50603, 50604, 50605, 50606, 50607, 50608, 50609, 50610, 50612, 50613 };

// The egg cannot be bought at level 1, by hardcore characters below 10 or
// with the glyph that forbids it.
uint32 const ShopItemEgg = 92010;
uint32 const ItemEggGlyph = 50745;

// shop_logs ids of this realm: Tortoise gives each realm a million.
uint32 const ShopLogRealmStart = 1000000;
uint32 const ShopLogRealmStep = 1000000;

bool ParseNumber(std::string const& text, std::string::size_type pos, uint32 maxDigits, uint32& value)
{
    pos = text.find_first_of("0123456789", pos);
    if (pos == std::string::npos)
        return false;
    std::string::size_type const end = text.find_first_not_of("0123456789", pos);
    std::string const digits = text.substr(pos, end == std::string::npos ? std::string::npos : end - pos);
    if (digits.empty() || digits.size() > maxDigits)
        return false;
    value = uint32(std::stoul(digits));
    return true;
}
}

void ShopMgr::Load()
{
    m_categories.clear();
    m_entries.clear();
    m_logs.clear();

    if (std::unique_ptr<QueryResult> result = WorldDatabase.Query("SELECT `id`, `name`, `icon` FROM `shop_categories`"))
    {
        do
        {
            Field* fields = result->Fetch();
            ShopCategory& category = m_categories[fields[0].GetUInt32()];
            category.name = fields[1].GetCppString();
            category.icon = fields[2].GetCppString();
        }
        while (result->NextRow());
    }

    uint32 count = 0;
    if (std::unique_ptr<QueryResult> result = WorldDatabase.Query(
        "SELECT `id`, `category`, `item`, `model_id`, `item_id`, `price`, `region_locked`, "
        "`position_x`, `position_y`, `position_z`, `rotation` FROM `shop_items` ORDER BY `id`"))
    {
        do
        {
            Field* fields = result->Fetch();
            ShopEntry entry;
            entry.shopId = fields[0].GetUInt32();
            entry.category = fields[1].GetUInt32();
            entry.item = fields[2].GetUInt32();
            uint32 const modelId = fields[3].GetUInt32();
            uint32 const displayId = fields[4].GetUInt32();
            entry.price = fields[5].GetUInt32();
            uint8 const region = fields[6].GetUInt8();

            if (region == ShopRegionChina)
                continue;
            if (sWorld.IsPvPRealm() && std::find(std::begin(RaceChangeItems), std::end(RaceChangeItems), entry.item) != std::end(RaceChangeItems))
                continue;

            if (!entry.price)
            {
                sLog.Out(LOG_DBERROR, LOG_LVL_MINIMAL, "Table `shop_items` entry %u has price 0, ignoring.", entry.shopId);
                continue;
            }
            if (m_entries.find(entry.item) != m_entries.end())
            {
                sLog.Out(LOG_DBERROR, LOG_LVL_MINIMAL, "Table `shop_items` entry %u sells item %u a second time, ignoring.", entry.shopId, entry.item);
                continue;
            }
            auto categoryItr = m_categories.find(entry.category);
            if (categoryItr == m_categories.end())
            {
                sLog.Out(LOG_DBERROR, LOG_LVL_MINIMAL, "Table `shop_items` entry %u has nonexistent category %u, ignoring.", entry.shopId, entry.category);
                continue;
            }
            ItemPrototype const* proto = sObjectMgr.GetItemPrototype(entry.item);
            if (!proto)
            {
                sLog.Out(LOG_DBERROR, LOG_LVL_MINIMAL, "Table `shop_items` entry %u has nonexistent item %u, ignoring.", entry.shopId, entry.item);
                continue;
            }

            // category=subcategory=name=price=description=item=model=display=x=y=z=rotation=holiday=colors=gender
            char line[1024];
            std::snprintf(line, sizeof(line), "Entries:%u=%u=%s=%u=%s=%u=%u=%u=%.02f=%.02f=%.02f=%.02f=%u=%s=%u",
                entry.category, 0u, proto->Name1 ? proto->Name1 : "", entry.price, proto->Description ? proto->Description : "",
                entry.item, modelId, displayId, fields[7].GetFloat(), fields[8].GetFloat(), fields[9].GetFloat(), fields[10].GetFloat(),
                0u, "", 0u);

            categoryItr->second.items.push_back(entry);
            categoryItr->second.cachedEntries.emplace_back(line);
            m_entries[entry.item] = entry;
            ++count;
        }
        while (result->NextRow());
    }

    if (std::unique_ptr<QueryResult> result = LoginDatabase.PQuery(
        "SELECT `id`, `time`, `account`, `guid`, `item`, `price`, `refunded`, UNIX_TIMESTAMP(`time`) FROM `shop_logs` "
        "WHERE `realm_id` = %u OR `realm_id` = 0 ORDER BY `account`, `time`", realmID))
    {
        do
        {
            Field* fields = result->Fetch();
            ShopLogEntry log;
            log.id = fields[0].GetUInt32();
            log.date = fields[1].GetCppString();
            log.accountId = fields[2].GetUInt32();
            log.charGuid = fields[3].GetUInt32();
            log.itemEntry = fields[4].GetUInt32();
            log.price = fields[5].GetUInt32();
            log.refunded = fields[6].GetBool();
            log.time = time_t(fields[7].GetUInt64());
            m_logs[log.accountId].push_back(log);
        }
        while (result->NextRow());
    }

    uint32 const logStart = ShopLogRealmStart + realmID * ShopLogRealmStep;
    m_nextLogId = logStart + 1;
    if (std::unique_ptr<QueryResult> result = LoginDatabase.PQuery("SELECT MAX(`id`) FROM `shop_logs` WHERE `id` >= %u AND `id` < %u", logStart, logStart + ShopLogRealmStep))
        if (uint32 const maxId = result->Fetch()[0].GetUInt32())
            m_nextLogId = maxId + 1;

    sLog.Out(LOG_BASIC, LOG_LVL_MINIMAL, ">> Loaded %u shop items in %u categories", count, uint32(m_categories.size()));
}

ShopEntry const* ShopMgr::GetEntry(uint32 item) const
{
    auto itr = m_entries.find(item);
    return itr != m_entries.end() ? &itr->second : nullptr;
}

int32 ShopMgr::GetBalance(uint32 accountId) const
{
    std::unique_ptr<QueryResult> result = LoginDatabase.PQuery("SELECT `coins` FROM `shop_coins` WHERE `id` = %u", accountId);
    if (!result)
    {
        LoginDatabase.DirectPExecute("INSERT IGNORE INTO `shop_coins` (`id`, `coins`) VALUES (%u, 0)", accountId);
        return 0;
    }
    return result->Fetch()[0].GetInt32();
}

void ShopMgr::ModifyBalance(uint32 accountId, int32 amount) const
{
    GetBalance(accountId);    // makes the row
    LoginDatabase.DirectPExecute("UPDATE `shop_coins` SET `coins` = GREATEST(0, `coins` + %i) WHERE `id` = %u", amount, accountId);
}

std::vector<ShopLogEntry> const* ShopMgr::GetLogEntries(uint32 accountId) const
{
    std::lock_guard<std::mutex> lock(m_logsMutex);
    auto itr = m_logs.find(accountId);
    return itr != m_logs.end() ? &itr->second : nullptr;
}

ShopLogEntry* ShopMgr::GetLogEntry(uint32 id)
{
    std::lock_guard<std::mutex> lock(m_logsMutex);
    for (auto& accountLogs : m_logs)
        for (ShopLogEntry& log : accountLogs.second)
            if (log.id == id)
                return &log;
    return nullptr;
}

bool ShopMgr::TryGetLogEntry(uint32 id, ShopLogEntry& out) const
{
    std::lock_guard<std::mutex> lock(m_logsMutex);
    for (auto const& accountLogs : m_logs)
        for (ShopLogEntry const& log : accountLogs.second)
            if (log.id == id)
            {
                out = log;
                return true;
            }
    return false;
}

bool ShopMgr::MarkRefunded(uint32 id)
{
    std::lock_guard<std::mutex> lock(m_logsMutex);
    for (auto& accountLogs : m_logs)
        for (ShopLogEntry& log : accountLogs.second)
            if (log.id == id)
            {
                if (log.refunded)
                    return false;
                log.refunded = true;
                LoginDatabase.PExecute("UPDATE `shop_logs` SET `refunded` = 1 WHERE `id` = %u", id);
                return true;
            }
    return false;
}

bool ShopMgr::HandleAddonMessage(Player* player, std::string const& msg)
{
    if (msg.compare(0, ShopMessagePrefix.size(), ShopMessagePrefix) != 0)
        return false;

    std::string const body = msg.substr(ShopMessagePrefix.size());
    std::string::size_type const entriesPos = body.find("Entries:");
    std::string::size_type const buyPos = body.find("Buy:");
    uint32 value = 0;
    if (body.find("Balance") != std::string::npos)
        player->SendAddonMessage(ShopPrefix, "Balance:" + std::to_string(GetBalance(player->GetSession()->GetAccountId())));
    else if (body.find("Categories") != std::string::npos)
        SendCategories(player);
    else if (entriesPos != std::string::npos)
    {
        if (ParseNumber(body, entriesPos, 3, value))
            SendEntries(player, value);
    }
    else if (buyPos != std::string::npos)
    {
        if (ParseNumber(body, buyPos, 6, value))
            BuyItem(player, value);
    }
    return true;
}

void ShopMgr::SendCategories(Player* player) const
{
    std::string categories = "Categories:";
    for (auto const& category : m_categories)
        categories += std::to_string(category.first) + "=0=" + category.second.name + "=" + category.second.icon + ";";
    player->SendAddonMessage(ShopPrefix, categories);
}

void ShopMgr::SendEntries(Player* player, uint32 category) const
{
    std::string const id = std::to_string(category);
    player->SendAddonMessage(ShopPrefix, "Entries:" + id + "=start");
    auto itr = m_categories.find(category);
    if (itr != m_categories.end())
        for (std::string const& line : itr->second.cachedEntries)
            player->SendAddonMessage(ShopPrefix, line);
    player->SendAddonMessage(ShopPrefix, "Entries:" + id + "=end");
}

void ShopMgr::BuyItem(Player* player, uint32 item)
{
    WorldSession* session = player->GetSession();
    uint32 const accountId = session->GetAccountId();

    ShopEntry const* entry = GetEntry(item);
    if (!entry)
    {
        player->SendAddonMessage(ShopPrefix, "BuyResult:itemnotinshop");
        return;
    }

    if (item == ShopItemEgg)
    {
        if (player->GetLevel() == 1)
        {
            session->SendNotification("You can't buy this item at level 1.");
            return;
        }
        if (player->GetLevel() < 10 && player->IsHardcore())
        {
            session->SendNotification("You can't buy this item if you are a Hardcore player under level 10.");
            return;
        }
        if (player->HasItemCount(ItemEggGlyph, 1, false))
        {
            session->SendNotification("You can't buy this item because of your glyph.");
            return;
        }
    }

    int64 const balance = GetBalance(accountId);
    if (balance < int64(entry->price))
    {
        player->SendAddonMessage(ShopPrefix, "BuyResult:notenoughtokens");
        return;
    }

    // Unlike Tortoise (which charges, then refunds), the bags are checked first.
    ItemPosCountVec dest;
    if (player->CanStoreNewItem(NULL_BAG, NULL_SLOT, dest, item, 1) != EQUIP_ERR_OK || dest.empty())
    {
        player->SendAddonMessage(ShopPrefix, "BuyResult:bagsfulloralreadyhaveitem");
        return;
    }

    // The receipt is written first, as refunded, and becomes a purchase in the
    // statement that takes the coins: both happen or neither, so that a failure
    // on the way takes no coins without an item, and coins that went elsewhere
    // since the balance was read are noticed.
    uint32 logId = 0;
    {
        std::lock_guard<std::mutex> lock(m_logsMutex);
        logId = m_nextLogId++;
    }
    bool paid = LoginDatabase.DirectPExecute("INSERT INTO `shop_logs` (`id`, `time`, `guid`, `account`, `item`, `price`, `refunded`, `realm_id`) VALUES (%u, NOW(), %u, %u, %u, %u, 1, %u)",
        logId, player->GetGUIDLow(), accountId, item, entry->price, realmID);
    if (paid)
    {
        paid = LoginDatabase.DirectPExecute("UPDATE `shop_coins`, `shop_logs` SET `shop_coins`.`coins` = `shop_coins`.`coins` - %u, `shop_logs`.`refunded` = 0 "
            "WHERE `shop_coins`.`id` = %u AND `shop_coins`.`coins` >= %u AND `shop_logs`.`id` = %u", entry->price, accountId, entry->price, logId);
        if (paid)
        {
            std::unique_ptr<QueryResult> receipt = LoginDatabase.PQuery("SELECT `refunded` FROM `shop_logs` WHERE `id` = %u", logId);
            paid = receipt && !receipt->Fetch()[0].GetUInt8();
        }
        if (!paid)
            LoginDatabase.DirectPExecute("DELETE FROM `shop_logs` WHERE `id` = %u AND `refunded` = 1", logId);
    }

    if (!paid)
    {
        int64 const balanceNow = GetBalance(accountId);
        sLog.Out(LOG_BASIC, LOG_LVL_ERROR, "Shop: purchase of item %u by account %u failed in the database (receipt %u, price %u, balance %d, now %d).",
            item, accountId, logId, entry->price, int32(balance), int32(balanceNow));
        player->SendAddonMessage(ShopPrefix, balanceNow < int64(entry->price) ? "BuyResult:notenoughtokens" : "BuyResult:dberrorcantprocess");
        return;
    }

    ShopLogEntry log;
    log.id = logId;
    log.accountId = accountId;
    log.charGuid = player->GetGUIDLow();
    log.itemEntry = item;
    log.price = entry->price;
    char date[32];
    time_t const now = time(nullptr);
    std::strftime(date, sizeof(date), "%Y-%m-%d %H:%M:%S", localtime(&now));
    log.date = date;
    log.time = now;
    {
        std::lock_guard<std::mutex> lock(m_logsMutex);
        m_logs[accountId].push_back(log);
    }

    if (Item* newItem = player->StoreNewItem(dest, item, true, Item::GenerateItemRandomPropertyId(item)))
        player->SendNewItem(newItem, 1, false, true);
    player->SendAddonMessage(ShopPrefix, "BuyResult:ok");
}

namespace
{
// Shop categories the refund NPC never takes back: skins, fashion, illusions.
bool IsRefundableCategory(uint32 category)
{
    return category != 2 && category != 7 && category != 8;
}

uint32 const ShopItemBrainwashingDevice = 51715;
uint32 const SpellAddMountToCollection = 46499;
uint32 const SpellAddCompanionToCollection = 46498;
}

bool ShopMgr::CanRefund(ShopLogEntry const& log, Player* player) const
{
    if (log.refunded || log.charGuid != player->GetGUIDLow() ||
        log.time + time_t(sWorld.getConfig(CONFIG_UINT32_SHOP_REFUND_WINDOW)) <= time(nullptr))
        return false;

    ShopEntry const* entry = GetEntry(log.itemEntry);
    if (!entry || !IsRefundableCategory(entry->category) || entry->item == ShopItemBrainwashingDevice)
        return false;

    ItemPrototype const* proto = sObjectMgr.GetItemPrototype(log.itemEntry);
    if (!proto)
        return false;

    // The item itself, or the mount or companion it taught.
    if (player->HasItemCount(log.itemEntry, 1))
        return true;
    if (proto->Spells[0].SpellId == SpellAddMountToCollection)
        if (uint32 const spellId = sCollectionMgr.GetSpellId(COLLECTION_MOUNT, log.itemEntry))
            return player->HasSpell(spellId);
    if (proto->Spells[0].SpellId == SpellAddCompanionToCollection)
        if (uint32 const spellId = sCollectionMgr.GetSpellId(COLLECTION_COMPANION, log.itemEntry))
            return player->HasSpell(spellId);
    // Tortoise also checks for an applied custom skin, but every skin token
    // in the shop is in category 2, which is never refunded.
    return false;
}

std::vector<ShopLogEntry const*> ShopMgr::GetRefundable(Player* player) const
{
    std::lock_guard<std::mutex> lock(m_logsMutex);
    std::vector<ShopLogEntry const*> refundable;
    auto itr = m_logs.find(player->GetSession()->GetAccountId());
    if (itr != m_logs.end())
        for (ShopLogEntry const& log : itr->second)
            if (CanRefund(log, player))
                refundable.push_back(&log);
    return refundable;
}

std::vector<ShopLogEntry> ShopMgr::GetRefundableCopy(Player* player) const
{
    std::lock_guard<std::mutex> lock(m_logsMutex);
    std::vector<ShopLogEntry> refundable;
    auto itr = m_logs.find(player->GetSession()->GetAccountId());
    if (itr != m_logs.end())
        for (ShopLogEntry const& log : itr->second)
            if (CanRefund(log, player))
                refundable.push_back(log);
    return refundable;
}

bool ShopMgr::Refund(uint32 id, Player* player)
{
    ShopLogEntry logCopy;
    if (!TryGetLogEntry(id, logCopy) || !CanRefund(logCopy, player))
        return false;

    ItemPrototype const* proto = sObjectMgr.GetItemPrototype(logCopy.itemEntry);
    uint32 const useSpell = proto->Spells[0].SpellId;

    // A learned mount or companion is unlearned; otherwise one item goes.
    bool effectRemoved = false;
    if (useSpell == SpellAddMountToCollection)
    {
        uint32 const spellId = sCollectionMgr.GetSpellId(COLLECTION_MOUNT, logCopy.itemEntry);
        if (spellId && player->HasSpell(spellId))
        {
            player->RemoveSpell(spellId, false, false);
            player->RemoveAurasDueToSpellByCancel(spellId);
            effectRemoved = true;
        }
    }
    else if (useSpell == SpellAddCompanionToCollection)
    {
        uint32 const spellId = sCollectionMgr.GetSpellId(COLLECTION_COMPANION, logCopy.itemEntry);
        if (spellId && player->HasSpell(spellId))
        {
            player->RemoveSpell(spellId, false, false);
            if (Pet* miniPet = player->GetMiniPet())
                miniPet->Unsummon(PET_SAVE_AS_DELETED, player);
            effectRemoved = true;
        }
    }

    if (!effectRemoved)
    {
        uint32 const countBefore = player->GetItemCount(logCopy.itemEntry);
        player->DestroyItemCount(logCopy.itemEntry, 1, true, false);
        if (player->GetItemCount(logCopy.itemEntry) == countBefore)
        {
            ChatHandler(player).SendSysMessage("Failed to remove item from inventory. Refund cancelled.");
            return false;
        }
    }

    // The look of a refunded item leaves the transmog collection.
    player->GetTransmogMgr()->RemoveFromCollection(logCopy.itemEntry);

    if (!MarkRefunded(id))
        return false;
    LoginDatabase.PExecute("UPDATE `shop_coins` SET `coins` = `coins` + %u WHERE `id` = %u", logCopy.price, player->GetSession()->GetAccountId());
    sLog.Out(LOG_BASIC, LOG_LVL_MINIMAL, "[SHOP] Player %u refunded shop id %u for %u coins through the refund NPC.", player->GetGUIDLow(), id, logCopy.price);
    ChatHandler(player).PSendSysMessage("Shop item %u has been refunded.", id);
    return true;
}
