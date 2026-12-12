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

#include "ShellCoinMgr.h"
#include "Chat.h"
#include "Database/DatabaseEnv.h"
#include "Log.h"
#include "Player.h"
#include "World.h"
#include "WorldSession.h"

#include <sstream>

ShellCoinMgr sShellCoinMgr;

void ShellCoinMgr::Load()
{
    int64 total = 0;
    std::unique_ptr<QueryResult> result(CharacterDatabase.PQuery("SELECT SUM(`count`) FROM `item_instance` WHERE `item_id` = %u", ITEM_SHELL_COIN));
    if (result)
        total = result->Fetch()[0].GetInt64();

    m_count = int32(std::min<int64>(std::max<int64>(total, 0), INT32_MAX / BASE_PRICE - 1));
    m_lastAnnouncedPrice = GetBuyPrice();
    sLog.Out(LOG_BASIC, LOG_LVL_MINIMAL, ">> %u Shellcoins on the realm, buy price %s", GetCount(), MoneyToString(GetBuyPrice()).c_str());
}

void ShellCoinMgr::Buy(Player* player)
{
    // The coin is counted at once, so that two buyers never pay the same price.
    int32 const before = m_count.fetch_add(1);
    uint32 const price = uint32(before + 1) * BASE_PRICE;

    if (player->GetMoney() < price)
        player->GetSession()->SendNotification("You can't afford that.");
    else if (!player->AddItem(ITEM_SHELL_COIN))
        player->GetSession()->SendNotification("You are overburdened.");
    else
    {
        player->ModifyMoney(-int32(price));
        return;
    }

    --m_count;
}

void ShellCoinMgr::Sell(Player* player)
{
    if (!player->HasItemCount(ITEM_SHELL_COIN, 1, false))
    {
        player->GetSession()->SendNotification("You don't have any shell coins.");
        return;
    }

    player->DestroyItemCount(ITEM_SHELL_COIN, 1, true);

    int32 before = m_count.load();
    while (before > 0 && !m_count.compare_exchange_weak(before, before - 1))
        ;
    player->ModifyMoney(int32(std::max(before, 0)) * int32(BASE_PRICE));
}

void ShellCoinMgr::Update(uint32 diff)
{
    m_announceTimer += diff;
    if (m_announceTimer < 10 * MINUTE * IN_MILLISECONDS)
        return;
    m_announceTimer = 0;

    uint32 const price = GetBuyPrice();
    uint32 const last = m_lastAnnouncedPrice;
    m_lastAnnouncedPrice = price;
    if (!last || price == last)
        return;

    std::string message;
    if (price > last)
        message = "Shellcoin price has increased to " + MoneyToString(price) + " (up " +
                  std::to_string(int32(float(price) / float(last) * 100.0f - 100.0f)) + "%).";
    else
        message = "Shellcoin price has decreased to " + MoneyToString(price) + " (down " +
                  std::to_string(int32(100.0f - float(price) / float(last) * 100.0f)) + "%).";

    for (auto const& itr : sWorld.GetAllSessions())
    {
        Player* player = itr.second->GetPlayer();
        if (player && player->IsInWorld() && player->HasItemCount(ITEM_SHELL_COIN, 1, true))
            ChatHandler(player).SendSysMessage(message.c_str());
    }
}

std::string ShellCoinMgr::MoneyToString(uint32 copper)
{
    uint32 const gold = copper / GOLD;
    uint32 const silver = (copper % GOLD) / SILVER;
    copper %= SILVER;

    std::ostringstream ss;
    if (gold)
        ss << gold << 'g';
    if (silver || gold)
        ss << silver << 's';
    ss << copper << 'c';
    return ss.str();
}
