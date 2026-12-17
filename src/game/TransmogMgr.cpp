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

#include "TransmogMgr.h"
#include "Database/DatabaseEnv.h"
#include "Item.h"
#include "ItemPrototype.h"
#include "ObjectMgr.h"
#include "Player.h"
#include "Util.h"

namespace
{
uint32 const ITEM_FASHION_COIN = 51217;
char const* const TRANSMOG_PREFIX = "TW_TRANSMOG";

bool IsChestOrRobe(uint32 invType)
{
    return invType == INVTYPE_CHEST || invType == INVTYPE_ROBE;
}

bool IsOneHandAxeMaceSword(uint32 subClass)
{
    return subClass == ITEM_SUBCLASS_WEAPON_AXE || subClass == ITEM_SUBCLASS_WEAPON_MACE || subClass == ITEM_SUBCLASS_WEAPON_SWORD;
}

bool IsTwoHandAxeMaceSword(uint32 subClass)
{
    return subClass == ITEM_SUBCLASS_WEAPON_AXE2 || subClass == ITEM_SUBCLASS_WEAPON_MACE2 || subClass == ITEM_SUBCLASS_WEAPON_SWORD2;
}

uint8 const TransmogEquipmentSlots[] =
{
    EQUIPMENT_SLOT_HEAD,
    EQUIPMENT_SLOT_SHOULDERS,
    EQUIPMENT_SLOT_BODY,
    EQUIPMENT_SLOT_CHEST,
    EQUIPMENT_SLOT_WAIST,
    EQUIPMENT_SLOT_LEGS,
    EQUIPMENT_SLOT_FEET,
    EQUIPMENT_SLOT_WRISTS,
    EQUIPMENT_SLOT_HANDS,
    EQUIPMENT_SLOT_BACK,
    EQUIPMENT_SLOT_MAINHAND,
    EQUIPMENT_SLOT_OFFHAND,
    EQUIPMENT_SLOT_RANGED,
    EQUIPMENT_SLOT_TABARD
};
}

void TransmogMgr::LoadFromDB(std::unique_ptr<QueryResult> result)
{
    // SELECT `itemId` FROM `character_transmogs` WHERE `guid` = '%u'
    m_transmogs.clear();
    if (!result)
        return;

    do
    {
        m_transmogs.insert(result->Fetch()[0].GetUInt32());
    }
    while (result->NextRow());
}

// "<request>:<arguments>" after the prefix; see the client's transmog frame.
void TransmogMgr::HandleAddonMessage(std::string const& msg)
{
    if (msg.find("DoTransmog:") != std::string::npos)
    {
        // DoTransmog:<slot>:<source item>:<client slot>
        Tokenizer params(msg, ':', 4);
        if (params.size() != 4)
        {
            m_owner->SendAddonMessage(TRANSMOG_PREFIX, "DoTransmog:Error:WrongSyntax(" + msg + ")");
            return;
        }
        uint8 const slot = atoi(params[1]);
        uint32 const sourceItemId = atoi(params[2]);
        uint32 const clientSlot = atoi(params[3]);
        m_owner->SendAddonMessage(TRANSMOG_PREFIX, "TransmogResult:" + std::to_string(slot) + ":" +
            std::to_string(clientSlot) + ":" + std::to_string(ApplyTransmog(slot, sourceItemId)));
        return;
    }

    if (msg.find("ResetTransmog:") != std::string::npos)
    {
        // ResetTransmog:<slot>:<client slot>
        Tokenizer params(msg, ':', 3);
        if (params.size() != 3)
        {
            m_owner->SendAddonMessage(TRANSMOG_PREFIX, "ResetTransmog:Error:WrongSyntax(" + msg + ")");
            return;
        }
        uint8 const slot = atoi(params[1]);
        uint32 const clientSlot = atoi(params[2]);
        m_owner->SendAddonMessage(TRANSMOG_PREFIX, "ResetResult:" + std::to_string(slot) + ":" +
            std::to_string(clientSlot) + ":" + std::to_string(ApplyTransmog(slot, 0)));
        return;
    }

    if (msg.find("GetAvailableTransmogsItemIDs:") != std::string::npos)
    {
        // GetAvailableTransmogsItemIDs:<client slot>:<inventory type>:<destination item>
        Tokenizer params(msg, ':', 4);
        if (params.size() != 4)
        {
            m_owner->SendAddonMessage(TRANSMOG_PREFIX, "GetAvailableTransmogsItemIDs:Error:WrongSyntax(" + msg + ")");
            return;
        }
        SendAvailableTransmogs(atoi(params[1]), atoi(params[3]));
        return;
    }

    if (msg.find("GetTransmogStatus") != std::string::npos)
    {
        m_owner->SendAddonMessage(TRANSMOG_PREFIX, "TransmogStatus:" + GetTransmogStatus());
        return;
    }

    // Turtle runs without the armor class restrictions ("sets" allowed).
    if (msg.find("GetSetsStatus:") != std::string::npos)
        m_owner->SendAddonMessage(TRANSMOG_PREFIX, "SetsStatus:1");
}

uint8 TransmogMgr::ApplyTransmog(uint8 slot, uint32 sourceItemId)
{
    // The slot comes from the client: only worn items have a look, and
    // the visible item fields end with the equipment slots.
    if (slot >= EQUIPMENT_SLOT_END)
        return 2;

    Item* destItem = m_owner->GetItemByPos(INVENTORY_SLOT_BAG_0, slot);
    if (!destItem || !destItem->GetProto())
        return 1;

    uint32 newTransmogId = 0;
    if (sourceItemId)
    {
        if (!m_owner->GetItemCount(ITEM_FASHION_COIN))
            return 11;
        if (!HasTransmog(sourceItemId))
            return 3;
        ItemPrototype const* sourceProto = sObjectMgr.GetItemPrototype(sourceItemId);
        if (!sourceProto)
            return 4;
        if (!IsValidTransmogForDest(sourceProto, destItem->GetProto()))
            return 5;

        newTransmogId = sObjectMgr.CreateItemTransmogrifyTemplate(destItem->GetEntry(), sourceProto->DisplayInfoID, sourceItemId);
        if (!newTransmogId)
            return 4;
        m_owner->DestroyItemCount(ITEM_FASHION_COIN, 1, true);
    }

    // The old replica goes, whether the item gets a new look or its own back.
    if (uint32 const oldTransmogId = destItem->GetTransmogrification())
        sObjectMgr.DeleteItemTransmogrifyTemplate(oldTransmogId, destItem->GetGUIDLow());

    destItem->SetTransmogrification(newTransmogId);
    if (!destItem->IsSoulBound())
        destItem->SetBinding(true);
    m_owner->TransmogSetVisibleItemSlot(slot, destItem);
    destItem->SetState(ITEM_CHANGED, m_owner);
    return 0;
}

// "<client slot>:<source item>," for each transmog slot ("0:0" when none).
std::string TransmogMgr::GetTransmogStatus() const
{
    std::string status;
    for (uint8 slot : TransmogEquipmentSlots)
    {
        Item* item = m_owner->GetItemByPos(INVENTORY_SLOT_BAG_0, slot);
        ItemPrototype const* replica = item ? sObjectMgr.GetItemTransmogrifyTemplate(item->GetTransmogrification()) : nullptr;
        if (replica)
            status += std::to_string(ServerSlotToClientSlot(slot)) + ":" + std::to_string(replica->SourceItemId) + ",";
        else
            status += "0:0,";
    }
    status.pop_back();
    return status;
}

void TransmogMgr::RemoveTransmog(Item* item)
{
    if (uint32 const oldTransmogId = item->GetTransmogrification())
        sObjectMgr.DeleteItemTransmogrifyTemplate(oldTransmogId, item->GetGUIDLow());
    item->SetTransmogrification(0);
    item->SetState(ITEM_CHANGED, m_owner);
}

// A look counts as collected when an item with the same display, class and
// subclass is in the collection.
bool TransmogMgr::HasTransmog(uint32 itemId) const
{
    ItemPrototype const* proto = sObjectMgr.GetItemPrototype(itemId);
    if (!proto)
        return true;

    for (uint32 collectedId : m_transmogs)
    {
        ItemPrototype const* collected = sObjectMgr.GetItemPrototype(collectedId);
        if (collected && collected->DisplayInfoID == proto->DisplayInfoID &&
            collected->Class == proto->Class && collected->SubClass == proto->SubClass)
            return true;
    }
    return false;
}

bool TransmogMgr::IsValidTransmogForDest(ItemPrototype const* source, ItemPrototype const* dest)
{
    if (!source || !dest)
        return false;

    if (source->Class == ITEM_CLASS_WEAPON && dest->Class == ITEM_CLASS_WEAPON)
    {
        if (dest->SubClass == ITEM_SUBCLASS_WEAPON_FIST && source->SubClass == ITEM_SUBCLASS_WEAPON_FIST)
        {
            if (dest->InventoryType == INVTYPE_WEAPON || dest->InventoryType == INVTYPE_WEAPONMAINHAND)
                return source->InventoryType == INVTYPE_WEAPON || source->InventoryType == INVTYPE_WEAPONMAINHAND;
            if (dest->InventoryType == INVTYPE_WEAPONOFFHAND)
                return source->InventoryType == INVTYPE_WEAPONOFFHAND;
        }

        if (dest->InventoryType == INVTYPE_RANGED || dest->InventoryType == INVTYPE_RANGEDRIGHT)
            return dest->InventoryType == source->InventoryType && dest->SubClass == source->SubClass;
        if (dest->SubClass == ITEM_SUBCLASS_WEAPON_DAGGER)
            return source->SubClass == ITEM_SUBCLASS_WEAPON_DAGGER;
        if (dest->SubClass == ITEM_SUBCLASS_WEAPON_STAFF)
            return source->SubClass == ITEM_SUBCLASS_WEAPON_STAFF;
        if (dest->SubClass == ITEM_SUBCLASS_WEAPON_POLEARM)
            return source->SubClass == ITEM_SUBCLASS_WEAPON_POLEARM;
        if (IsOneHandAxeMaceSword(dest->SubClass))
            return IsOneHandAxeMaceSword(source->SubClass);
        if (IsTwoHandAxeMaceSword(dest->SubClass))
            return IsTwoHandAxeMaceSword(source->SubClass);
    }
    else
    {
        if (IsChestOrRobe(dest->InventoryType))
            return IsChestOrRobe(source->InventoryType);
        return source->InventoryType == dest->InventoryType;
    }

    return false;
}

void TransmogMgr::RemoveFromCollection(uint32 itemId)
{
    m_transmogs.erase(itemId);
    CharacterDatabase.PExecute("DELETE FROM `character_transmogs` WHERE `guid` = '%u' AND `itemId` = '%u'", m_owner->GetGUIDLow(), itemId);
}

void TransmogMgr::AddToCollection(uint32 itemId)
{
    if (HasTransmog(itemId))
        return;

    ItemPrototype const* proto = sObjectMgr.GetItemPrototype(itemId);
    if (!proto || !ObjectMgr::IsItemTypeTransmoggable(proto->InventoryType) ||
        !ObjectMgr::IsItemSubClassTransmoggable(proto->SubClass))
        return;

    m_transmogs.insert(itemId);

    static SqlStatementID insTransmog;
    SqlStatement stmt = CharacterDatabase.CreateStatement(insTransmog, "INSERT IGNORE INTO `character_transmogs` (`guid`, `itemId`) VALUES (?, ?)");
    stmt.PExecute(m_owner->GetGUIDLow(), itemId);

    m_owner->SendAddonMessage(TRANSMOG_PREFIX, "NewTransmog:" + std::to_string(itemId));
}

std::vector<uint32> TransmogMgr::GetAvailableTransmogs(ItemPrototype const* dest) const
{
    std::vector<uint32> transmogs;
    for (uint32 itemId : m_transmogs)
        if (IsValidTransmogForDest(sObjectMgr.GetItemPrototype(itemId), dest))
            transmogs.push_back(itemId);
    if (transmogs.empty())
        transmogs.push_back(0);
    return transmogs;
}

// "AvailableTransmogs:<client slot>:<possible looks>:" with "start", then the
// item ids in messages of about 1000 characters, then "end".
void TransmogMgr::SendAvailableTransmogs(uint8 inventorySlot, uint32 destItemId) const
{
    ItemPrototype const* dest = sObjectMgr.GetItemPrototype(destItemId);
    if (!dest)
    {
        m_owner->SendAddonMessage(TRANSMOG_PREFIX, "SendAvailableTransmogs:Error:CantFindProto");
        return;
    }

    uint32 const possible = sObjectMgr.GetPossibleTransmogs(m_owner->GetClass(), dest->Class, dest->SubClass, dest->InventoryType);
    std::string const head = "AvailableTransmogs:" + std::to_string(inventorySlot) + ":" + std::to_string(possible) + ":";

    std::vector<std::string> messages;
    std::string message = head;
    for (uint32 itemId : GetAvailableTransmogs(dest))
    {
        message += std::to_string(itemId) + ":";
        if (message.length() > 1000)
        {
            message.pop_back();
            messages.push_back(message);
            message = head;
        }
    }
    if (message == head)
        messages.push_back(head + "end");
    else
    {
        message.pop_back();
        messages.push_back(message);
        messages.push_back(head + "end");
    }

    m_owner->SendAddonMessage(TRANSMOG_PREFIX, head + "start");
    for (auto const& text : messages)
        m_owner->SendAddonMessage(TRANSMOG_PREFIX, text);
}

uint8 TransmogMgr::ServerSlotToClientSlot(uint8 slot)
{
    switch (slot)
    {
        case EQUIPMENT_SLOT_HEAD:
        case EQUIPMENT_SLOT_SHOULDERS:
        case EQUIPMENT_SLOT_BODY:
        case EQUIPMENT_SLOT_CHEST:
        case EQUIPMENT_SLOT_WAIST:
        case EQUIPMENT_SLOT_LEGS:
        case EQUIPMENT_SLOT_FEET:
        case EQUIPMENT_SLOT_WRISTS:
        case EQUIPMENT_SLOT_HANDS:
        case EQUIPMENT_SLOT_BACK:
        case EQUIPMENT_SLOT_MAINHAND:
        case EQUIPMENT_SLOT_OFFHAND:
        case EQUIPMENT_SLOT_RANGED:
        case EQUIPMENT_SLOT_TABARD:
            return slot + 1;                                // the client's inventory slot ids start at 1
    }
    return 0;
}
