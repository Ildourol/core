#include "Object.h"
#include "Player.h"
#include "BattleGround.h"
#include "BattleGroundBR.h"
#include "Creature.h"
#include "GameObject.h"
#include "ObjectMgr.h"
#include "BattleGroundMgr.h"
#include "WorldPacket.h"
#include "Language.h"
#include "MapManager.h"
#include "World.h"
#include "Database/DatabaseEnv.h"
#include <algorithm>
#include <atomic>

namespace
{
    // Tortoise's Player::GetAverageItemLevel, for the arena statistics.
    float GetAverageItemLevel(Player const* player)
    {
        float itemCount = 0;
        float itemLevel = 0;
        for (int i = EQUIPMENT_SLOT_START; i < EQUIPMENT_SLOT_END; ++i)
        {
            if (i == EQUIPMENT_SLOT_BODY || i == EQUIPMENT_SLOT_TABARD)
                continue;

            if (Item* item = player->GetItemByPos(INVENTORY_SLOT_BAG_0, i))
            {
                ++itemCount;
                itemLevel += item->GetProto()->ItemLevel;
            }
        }
        return itemCount ? itemLevel / itemCount : 0.0f;
    }

    // Tortoise's Unit::RemoveAllArenaSpellCooldown: cooldowns up to ten
    // minutes are reset on entry, except some long defensive ones.
    void RemoveArenaSpellCooldowns(Player* player)
    {
        static uint32 const excluded[] = { 12312, 12803, 20230, 1719, 633, 2800, 10310, 20608 };
        player->RemoveSomeCooldown([](SpellEntry const& spell)
        {
            if (std::find(std::begin(excluded), std::end(excluded), spell.Id) != std::end(excluded))
                return false;
            return spell.RecoveryTime <= 10 * MINUTE * IN_MILLISECONDS && spell.CategoryRecoveryTime <= 10 * MINUTE * IN_MILLISECONDS;
        });
    }

    void CheckArenaWinCondition(BattleGroundBR& bg)
    {
        if (bg.GetStatus() != STATUS_IN_PROGRESS)
            return;

        if (bg.GetAlivePlayersCountByTeam(ALLIANCE) == 0)
            bg.EndBattleGround(HORDE);
        else if (bg.GetAlivePlayersCountByTeam(HORDE) == 0)
            bg.EndBattleGround(ALLIANCE);
    }
}

uint32 BattleGroundBR::GetNextArenaId()
{
    static std::atomic<uint32> arenaId{0};
    static bool init = false;

    //initial state, query.
    if (!init)
    {
        std::unique_ptr<QueryResult> res = std::unique_ptr<QueryResult>(CharacterDatabase.Query("SELECT MAX(arena_id) FROM arena_stats_single"));

        if (res)
        {
            arenaId = (*res)[0].GetUInt32();
        }
        init = true;
    }

    return ++arenaId;
}


BattleGroundBR::BattleGroundBR()
{
    m_startMessageIds[BG_STARTING_EVENT_FIRST]  = 0;
    m_startMessageIds[BG_STARTING_EVENT_SECOND] = LANG_ARENA_THIRTY_SECONDS;
    m_startMessageIds[BG_STARTING_EVENT_THIRD]  = LANG_ARENA_FIFTEEN_SECONDS;
    m_startMessageIds[BG_STARTING_EVENT_FOURTH] = LANG_ARENA_BEGUN;
    m_startMessagesAreMangosStrings = true;

    m_startDelayTimes[BG_STARTING_EVENT_FIRST] = BG_START_DELAY_1M;
    m_startDelayTimes[BG_STARTING_EVENT_SECOND] = BG_START_DELAY_30S;
    m_startDelayTimes[BG_STARTING_EVENT_THIRD] = BG_START_DELAY_15S;
    m_startDelayTimes[BG_STARTING_EVENT_FOURTH] = BG_START_DELAY_NONE;

    m_arenaId = GetNextArenaId();
}


//somehow THIS is the reconstructuring constructor call.
BattleGroundBR::BattleGroundBR(const BattleGroundBR& br) : BattleGround(br)
{
    m_startMessageIds[BG_STARTING_EVENT_FIRST] = 0;
    m_startMessageIds[BG_STARTING_EVENT_SECOND] = LANG_ARENA_THIRTY_SECONDS;
    m_startMessageIds[BG_STARTING_EVENT_THIRD] = LANG_ARENA_FIFTEEN_SECONDS;
    m_startMessageIds[BG_STARTING_EVENT_FOURTH] = LANG_ARENA_BEGUN;
    m_startMessagesAreMangosStrings = true;

    m_startDelayTimes[BG_STARTING_EVENT_FIRST] = BG_START_DELAY_1M;
    m_startDelayTimes[BG_STARTING_EVENT_SECOND] = BG_START_DELAY_30S;
    m_startDelayTimes[BG_STARTING_EVENT_THIRD] = BG_START_DELAY_15S;
    m_startDelayTimes[BG_STARTING_EVENT_FOURTH] = BG_START_DELAY_NONE;

    m_arenaId = GetNextArenaId();
}

void BattleGroundBR::Update(uint32 diff)
{
    // prevent players from falling under the floor
    for (const auto& itr : m_players)
    {
        Player* pPlayer = sObjectMgr.GetPlayer(itr.first);
        if (!pPlayer)
            continue;

        if (pPlayer->GetPositionZ() < -1.0f)
            pPlayer->NearLandTo(pPlayer->GetPositionX(), pPlayer->GetPositionY(), 3.0f, pPlayer->GetOrientation());
    }

    if (GetStatus() == STATUS_IN_PROGRESS)
        m_totalTime += diff;

    // Execute this at the end, since it can delete the BattleGround object!
    BattleGround::Update(diff);
}

Team BattleGroundBR::GetWinningTeam() const
{
    if (m_AllianceDeaths == m_HordeDeaths)
        return TEAM_NONE;
    return m_AllianceDeaths < m_HordeDeaths ? ALLIANCE : HORDE;
}

void BattleGroundBR::StartingEventCloseDoors()
{
    if (GetStatus() != STATUS_WAIT_JOIN)
        return;

    // Plummet visibility distance so you cannot see enemy players until the match begins.
    // May be better to just update visibility code instead of this...
    // 40 is roughly to the middle of the map -- perfect area to not be able to see other team.
    //GetBgMap()->SetVisibilityDistance(45.0f);
}

inline void ResetUnitHealthAndPower(Unit* pUnit)
{
    if (!pUnit->IsAlive())
        return;

    pUnit->SetHealth(pUnit->GetMaxHealth());

    if (pUnit->GetMaxPower(POWER_MANA))
        pUnit->SetPower(POWER_MANA, pUnit->GetMaxPower(POWER_MANA));

    switch (pUnit->GetPowerType())
    {
        case POWER_FOCUS:
        case POWER_ENERGY:
            pUnit->SetPower(pUnit->GetPowerType(), pUnit->GetMaxPower(pUnit->GetPowerType()));
            break;
    }
}

void BattleGroundBR::StartingEventOpenDoors()
{
    // Reset visibility distance back to normal.
    // GetBgMap()->InitVisibilityDistance();
    OpenDoorEvent(BG_EVENT_DOOR);

    // Loop through players in BG and reset their health and mana again. This is due to the lack of Preparation spell in vanilla.
    // Notice we do not reset cooldowns here, like on AddPlayer() due to potential abuse.
    for (auto& itr : GetPlayers())
    {
        if (Player* pPlayer = sObjectMgr.GetPlayer(itr.first))
        {
            ResetUnitHealthAndPower(pPlayer);

            if (Pet* pPet = pPlayer->GetPet())
                ResetUnitHealthAndPower(pPet);
        }
    }
}

void BattleGroundBR::AddPlayer(Player *plr)
{
    BattleGround::AddPlayer(plr);
    //create score and add it to map, default values are set in constructor
    BattleGroundBRScore* sc = new BattleGroundBRScore;

    m_playerScores[plr->GetObjectGuid()] = sc;

    // When player is added, call this function to restore full hp/mana and reset cooldowns.
    RemoveArenaSpellCooldowns(plr);
}

void BattleGroundBR::RemovePlayer(Player* /*plr*/, ObjectGuid /*guid*/)
{
    CheckArenaWinCondition(*this);
}

void BattleGroundBR::UpdateTeamScore(Team team)
{
}

bool BattleGroundBR::HandleAreaTrigger(Player* /*Source*/, uint32 /*Trigger*/)
{
    return false;
}

bool BattleGroundBR::SetupBattleGround()
{
    /*doors
    for (int i = 0; i < BG_BR_NODES_MAX; ++i)
    {
        if (!AddObject(ARENA_OBJECT_DOOR + 3 * i, DOOR_ENTRY, ARENA_BR_DoorPositions[i][0], ARENA_BR_DoorPositions[i][1], ARENA_SV_DoorPositions[i][2], ARENA_BR_DoorPositions[i][3], 0, 0, sin(ARENA_BR_DoorPositions[i][3] / 2), cos(ARENA_BR_DoorPositions[i][3] / 2))
            || !AddObject(ARENA_OBJECT_DOOR + 3 * i + 1, DOOR_ENTRY, ARENA_BR_DoorPositions[i][0], ARENA_BR_DoorPositions[i][1], ARENA_SV_DoorPositions[i][2], ARENA_BR_DoorPositions[i][3], 0, 0, sin(ARENA_BR_DoorPositions[i][3] / 2), cos(ARENA_BR_DoorPositions[i][3] / 2)))
            sLog.Out(LOG_DBERROR, LOG_LVL_MINIMAL, "BatteGroundSV: Failed to spawn door objects!");
    }
    */

    return true;
}

void BattleGroundBR::Reset()
{
    //call parent's class reset
    BattleGround::Reset();

    for (uint32 i = 0; i < BG_TEAMS_COUNT; ++i)
    {
        m_teamScores[i] = 0;
    }
}

void BattleGroundBR::EndBattleGround(Team winner)
{
    if (winner == TEAM_NONE)
        return;

    Team loser = (winner == ALLIANCE) ? HORDE : ALLIANCE;

    // rewards
    bool isBGWeekend = BattleGroundMgr::IsBgWeekend(GetTypeID());

    uint32 repGain = isBGWeekend ? 90 : 60;
    RewardReputationToTeam(1008, repGain, winner);
    RewardReputationToTeam(1008, repGain / 4, loser);
    RewardHonorToTeam(isBGWeekend ? 40 : 20, winner);
    RewardHonorToTeam(isBGWeekend ? 10 : 5, loser);
    
    for (const auto& bgPlayer : m_players)
    {
        auto player = sObjectAccessor.FindPlayer(bgPlayer.first);

        if (player)
        {
            CharacterDatabase.PExecute("INSERT INTO arena_stats_single (`arena_id`, `team_id`, `level`, `item_level`, `class`, `race`, `won`, `duration`) VALUES (%u, %u, %u, %u, %u, %u, %u, %u)",
                m_arenaId, player->GetTeam() == ALLIANCE ? 0 : 1,
                player->GetLevel(), uint32(GetAverageItemLevel(player)), 
                player->GetClass(), player->GetRace(), player->GetTeam() == winner ? 1 : 0, m_totalTime / IN_MILLISECONDS);
        }
    }


    BattleGround::EndBattleGround(winner);
}

void BattleGroundBR::HandleKillPlayer(Player *player, Player *killer)
{
    if (GetStatus() != STATUS_IN_PROGRESS)
        return;

    BattleGround::HandleKillPlayer(player, killer);

    // Applied above but remove here instead.
    player->RemoveFlag(UNIT_FIELD_FLAGS, UNIT_FLAG_SKINNABLE);
}

void BattleGroundBR::UpdatePlayerScore(Player *Source, uint32 type, uint32 value)
{
    BattleGroundScoreMap::iterator itr = m_playerScores.find(Source->GetObjectGuid());
    if (itr == m_playerScores.end())                        // player not found
        return;

    BattleGround::UpdatePlayerScore(Source, type, value);

    if (type == SCORE_DEATHS)
    {
        switch (Source->GetTeam())
        {
            case ALLIANCE:
                m_AllianceDeaths++;
                break;
            case HORDE:
                m_HordeDeaths++;
                break;
        }

        // End the arena once all active/present members of a team are dead.
        CheckArenaWinCondition(*this);
    }
}

WorldSafeLocsEntry const* BattleGroundBR::GetClosestGraveYard(Player* player)
{
    return nullptr;
}

void BattleGroundBR::FillInitialWorldStates(std::vector<std::pair<uint32, int32>>& states)
{
}