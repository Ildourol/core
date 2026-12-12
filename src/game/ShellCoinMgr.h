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

#ifndef MANGOS_SHELLCOINMGR_H
#define MANGOS_SHELLCOINMGR_H

#include "Common.h"
#include <atomic>
#include <string>

class Player;

// TortoiseWoW's Shellcoin exchange: the Shell Co. investment expert buys and
// sells Shellcoins (item 81118) for 20 copper per coin that exists on the
// realm. Every coin bought raises the price, every coin sold lowers it.
class ShellCoinMgr
{
    public:
        static constexpr uint32 ITEM_SHELL_COIN = 81118;
        static constexpr uint32 BASE_PRICE = 20;

        // Counts the coins in the character database (bags, banks, mail,
        // auctions and guild banks are all item_instance rows).
        void Load();

        uint32 GetCount() const { return uint32(m_count.load()); }
        uint32 GetBuyPrice() const { return (GetCount() + 1) * BASE_PRICE; }
        uint32 GetSellPrice() const { return GetCount() * BASE_PRICE; }

        // A coin for the current buy price, or a notification why not.
        void Buy(Player* player);
        // One coin from the bags for the current sell price.
        void Sell(Player* player);

        // World thread, after the maps: every ten minutes, tells online
        // owners of a coin how the price moved.
        void Update(uint32 diff);

        static std::string MoneyToString(uint32 copper);

    private:
        // The exchange runs in the gossip of an NPC, on the map threads.
        std::atomic<int32> m_count{0};
        uint32 m_lastAnnouncedPrice = 0;
        uint32 m_announceTimer = 0;
};

extern ShellCoinMgr sShellCoinMgr;

#endif
