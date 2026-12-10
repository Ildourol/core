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

#pragma once

#include "Common.h"
#include "ObjectGuid.h"
#include "SharedDefines.h"
#include <string>

class WorldSession;

// Input bundle for synchronous character creation (TortoiseWoW module API).
// Mirrors the data of CMSG_CHAR_CREATE; all validation is the packet path's.
struct CharacterCreateInfo
{
    std::string name;
    uint8 race = 0;
    uint8 class_ = 0;
    uint8 gender = 0;
    uint8 skin = 0;
    uint8 face = 0;
    uint8 hairStyle = 0;
    uint8 hairColor = 0;
    uint8 facialHair = 0;
    uint8 outfitId = 0;
    uint32 challengeMask = 0;
    // Kept for module compatibility. The packet path logs through its own
    // session (with the client's address); a module call logs "<HEADLESS>".
    std::string remoteAddress = "127.0.0.1";

    // Packet callers pass their session's character count; module callers
    // leave this false and the core counts synchronously.
    uint32 currentRealmCharacterCount = 0;
    bool currentRealmCharacterCountProvided = false;
};

// Exact cause, so the packet adapter keeps its anticheat log lines.
enum class CharacterCreateFailureReason : uint8
{
    None,
    InvalidClassOrRace,
    NonPlayableRace,
    InvalidName,
    InvalidAppearance,      // VMaNGOS: Player::ValidateAppearance
};

// `result` uses the ResponseCodes values (CHAR_CREATE_*/CHAR_NAME_*). `guid`
// is valid only on CHAR_CREATE_SUCCESS. `newCharactersCount` is the account's
// count after creation.
struct CharacterCreateOutcome
{
    uint8 result = 0;
    ObjectGuid guid;
    uint32 newCharactersCount = 0;
    CharacterCreateFailureReason failureReason = CharacterCreateFailureReason::None;
};

namespace CharacterCreation
{
    // Synchronous, world thread only. The `characters` row is committed
    // before the call returns, so a headless login may follow at once.
    // The module form uses a transient helper session that is not registered
    // in World. VMaNGOS creates the character as rows, without a Player
    // object, so PlayerScript::OnCreate is not called.
    CharacterCreateOutcome CreateCharacter(uint32 accountId, CharacterCreateInfo const& info);
    CharacterCreateOutcome CreateCharacter(WorldSession* session, CharacterCreateInfo const& info);
}
