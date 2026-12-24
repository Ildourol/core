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

// Synchronous world-thread character creation, shared by the packet handler
// and native modules (TortoiseWoW's CharacterCreation API on VMaNGOS's
// creation path, Player::SaveNewPlayer).

#include "CharacterCreation.h"

#include "Database/DatabaseEnv.h"
#include "World.h"
#include "WorldSession.h"
#include "ObjectMgr.h"
#include "AccountMgr.h"
#include "Player.h"
#include "DBCStores.h"
#include "Log.h"
#include "Util.h"

extern uint32 realmID;

namespace CharacterCreation
{

CharacterCreateOutcome CreateCharacter(uint32 accountId, CharacterCreateInfo const& info)
{
    CharacterCreateOutcome outcome;
    outcome.result = CHAR_CREATE_ERROR;

    std::string accountName;
    if (!accountId || !sAccountMgr.GetName(accountId, accountName))
        return outcome;

    // Transient helper for SaveNewPlayer (account id, security, logging);
    // not registered in World and without a socket.
    WorldSession session(accountId, nullptr, sAccountMgr.GetSecurity(accountId), 0, LOCALE_enUS, SessionTransport::Headless);
    session.SetUsername(accountName);
    return CreateCharacter(&session, info);
}

CharacterCreateOutcome CreateCharacter(WorldSession* session, CharacterCreateInfo const& info)
{
    CharacterCreateOutcome outcome;
    outcome.result = CHAR_CREATE_ERROR;
    if (!session)
        return outcome;

    uint32 const accountId = session->GetAccountId();
    AccountTypes const security = session->GetSecurity();

    if (security == SEC_PLAYER)
    {
        if (uint32 mask = sWorld.getConfig(CONFIG_UINT32_CHARACTERS_CREATING_DISABLED))
        {
            bool disabled = false;
            switch (Player::TeamForRace(info.race))
            {
                case ALLIANCE:
                    disabled = mask & (1 << 0);
                    break;
                case HORDE:
                    disabled = mask & (1 << 1);
                    break;
                default:
                    break;
            }

            if (disabled)
            {
                outcome.result = CHAR_CREATE_DISABLED;
                return outcome;
            }
        }
    }

    ChrClassesEntry const* classEntry = sChrClassesStore.LookupEntry(info.class_);
    ChrRacesEntry const* raceEntry = sChrRacesStore.LookupEntry(info.race);
    if (!classEntry || !raceEntry)
    {
        outcome.result = CHAR_CREATE_FAILED;
        outcome.failureReason = CharacterCreateFailureReason::InvalidClassOrRace;
        return outcome;
    }

    if (raceEntry->HasFlag(CHRRACES_FLAGS_NOT_PLAYABLE))
    {
        outcome.result = CHAR_CREATE_DISABLED;
        outcome.failureReason = CharacterCreateFailureReason::NonPlayableRace;
        return outcome;
    }

    if (!Player::ValidateAppearance(info.race, info.gender, info.hairStyle, info.hairColor, info.face, info.facialHair, info.skin))
    {
        outcome.result = CHAR_CREATE_FAILED;
        outcome.failureReason = CharacterCreateFailureReason::InvalidAppearance;
        return outcome;
    }

    std::string name = info.name;
    if (!normalizePlayerName(name))
    {
        outcome.result = CHAR_NAME_NO_NAME;
        outcome.failureReason = CharacterCreateFailureReason::InvalidName;
        return outcome;
    }

    uint8 const nameResult = ObjectMgr::CheckPlayerName(name, true);
    if (nameResult != CHAR_NAME_SUCCESS)
    {
        outcome.result = nameResult;
        return outcome;
    }

    if (security == SEC_PLAYER && sObjectMgr.IsReservedName(name))
    {
        outcome.result = CHAR_NAME_RESERVED;
        return outcome;
    }

    if (sObjectMgr.GetPlayerGuidByName(name))
    {
        outcome.result = CHAR_CREATE_NAME_IN_USE;
        return outcome;
    }

    uint32 charCount = info.currentRealmCharacterCount;
    if (!info.currentRealmCharacterCountProvided)
    {
        // module caller: count from the player cache. SaveNewPlayer inserts every new character into the cache at once,
        // while its rows are queued in a transaction: a COUNT on `characters` does not see a character created a moment
        // ago and let back-to-back creates write a stale numchars (devops-1454: 2 instead of 4).
        std::vector<PlayerCacheData const*> accountCharacters;
        sObjectMgr.GetPlayerDataForAccount(accountId, accountCharacters);
        charCount = uint32(accountCharacters.size());
    }

    if (charCount >= sWorld.getConfig(CONFIG_UINT32_CHARACTERS_PER_REALM))
    {
        outcome.result = CHAR_CREATE_SERVER_LIMIT;
        return outcome;
    }

    bool const allowTwoSideAccounts = !sWorld.IsPvPRealm() || sWorld.getConfig(CONFIG_BOOL_ALLOW_TWO_SIDE_ACCOUNTS) || security > SEC_PLAYER;
    if (!allowTwoSideAccounts)
    {
        std::vector<PlayerCacheData const*> characters;
        sObjectMgr.GetPlayerDataForAccount(accountId, characters);

        // need to check team only for first character
        if (!characters.empty())
        {
            uint8 const accountRace = characters.front()->uiRace;
            if (accountRace == 0 || Player::TeamForRace(accountRace) != Player::TeamForRace(info.race))
            {
                outcome.result = CHAR_CREATE_PVP_TEAMS_VIOLATION;
                return outcome;
            }
        }
    }

    uint32 const guidLow = sObjectMgr.GeneratePlayerLowGuid();
    if (!Player::SaveNewPlayer(session, guidLow, name, info.race, info.class_, info.gender, info.skin, info.face, info.hairStyle, info.hairColor, info.facialHair, true))
        return outcome;

    uint32 const newCount = charCount + 1;
    LoginDatabase.PExecute("REPLACE INTO `realmcharacters` (`numchars`, `acctid`, `realmid`) VALUES (%u, %u, %u)", newCount, accountId, realmID);

    // TortoiseWoW: the challenges picked on the create screen start at the first login.
    if (info.challengeMask)
        CharacterDatabase.DirectPExecute("REPLACE INTO `character_variables` (`guid`, `variable`, `value`) VALUES (%u, %u, '%u')",
            guidLow, uint32(PlayerVariables::PendingChallengeMask), info.challengeMask);

    outcome.result = CHAR_CREATE_SUCCESS;
    outcome.guid = ObjectGuid(HIGHGUID_PLAYER, guidLow);
    outcome.newCharactersCount = newCount;
    return outcome;
}

} // namespace CharacterCreation
