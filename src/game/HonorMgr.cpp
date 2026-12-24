/*
 * Copyright (C) 2016 Elysium Project <https://elysium-project.org>
 */

#include "Formulas.h"
#include "HonorMgr.h"
#include "Language.h"
#include "World.h"
#include "Creature.h"
#include "Player.h"
#include "Database/DatabaseEnv.h"
#include "Policies/SingletonImp.h"
#include "ObjectAccessor.h"
#include "ObjectMgr.h"
#include "Opcodes.h"
#include "Packets/Misc.h"

#include <fstream>

INSTANTIATE_SINGLETON_1(HonorMaintenancer);

// TortoiseWoW: rank points come from honor as it is earned, ten per point
// (Tortoise 7c67018). The weekly maintenance only decays them.
#define HONOR_TO_RANK_POINTS 10.0f

static float const RankPointBounds[POSITIVE_HONOR_RANK_COUNT][2] =
{
    { 0.0f,      0.0f       }, // padding: rank numbers start at 1
    { 0.0f,      2000.0f    }, // Rank 1
    { 2000.0f,   5000.0f    }, // Rank 2
    { 5000.0f,   10000.0f   }, // Rank 3
    { 10000.0f,  20000.0f   }, // Rank 4
    { 20000.0f,  35000.0f   }, // Rank 5
    { 35000.0f,  55000.0f   }, // Rank 6
    { 55000.0f,  80000.0f   }, // Rank 7
    { 80000.0f,  110000.0f  }, // Rank 8
    { 110000.0f, 145000.0f  }, // Rank 9
    { 145000.0f, 185000.0f  }, // Rank 10
    { 185000.0f, 300000.0f  }, // Rank 11
    { 300000.0f, 475000.0f  }, // Rank 12
    { 475000.0f, 700000.0f  }, // Rank 13
    { 700000.0f, 1000000.0f }  // Rank 14
};

void HonorMaintenancer::LoadWeeklyScores()
{
    uint32 weekBeginDay = GetWeekBeginDay();
    uint32 weekEndDay = GetWeekEndDay();

    std::ostringstream query;

    query << "SELECT `scores`.`guid`, `c`.`level`, `c`.`account`, `c`.`honor_rank_points`, `c`.`honor_highest_rank`, SUM(`hk`), SUM(`dk`), SUM(`cp`) FROM"
        "("
        "  SELECT `guid` AS `guid`, COUNT(*) AS `hk`, 0 AS `dk`, SUM(`cp`) AS `cp` FROM `character_honor_cp` WHERE `type` = " << HONORABLE <<
        "  AND (`date` BETWEEN " << weekBeginDay << " AND " << weekEndDay << ") GROUP BY `guid`"
        "  UNION"
        "  SELECT `guid` AS `guid`, 0 AS `hk`, COUNT(*) AS `dk`, 0 AS `cp` FROM `character_honor_cp` WHERE `type` = " << DISHONORABLE <<
        "  AND (`date` BETWEEN " << weekBeginDay << " AND " << weekEndDay << ") GROUP BY `guid`"
        "  UNION"
        "  SELECT `guid` AS `guid`, 0 AS `hk`, 0 AS `dk`, SUM(`cp`) AS `cp` FROM `character_honor_cp` WHERE `type` NOT IN (" << HONORABLE << ", " << DISHONORABLE << ")"
        "  AND (`date` BETWEEN " << weekBeginDay << " AND " << weekEndDay << ") GROUP BY `guid`"
        "  UNION"
        "  SELECT `guid` AS `guid`, 0 AS `hk`, 0 AS `dk`, 0 AS `cp` FROM `characters` WHERE `honor_rank_points` > 0"
        ") AS `scores` INNER JOIN `characters` AS `c` ON `scores`.`guid` = `c`.`guid` GROUP BY `guid` ORDER BY `guid` ";

    std::unique_ptr<QueryResult> result = CharacterDatabase.Query(query.str().c_str());

    if (result)
    {
        do
        {
            Field* fields = result->Fetch();
            WeeklyScore score;
            score.level  = fields[1].GetUInt32();
            score.account = fields[2].GetUInt32();
            score.oldRp  = fields[3].GetFloat();
            score.highestRank = fields[4].GetUInt32();
            score.hk  = fields[5].GetUInt32();
            score.dk  = fields[6].GetUInt32();
            score.cp  = fields[7].GetFloat();
            m_weeklyScores[fields[0].GetUInt32()] = score;
        }
        while (result->NextRow());
    }
}

void HonorMaintenancer::DecayRankPoints()
{
    for (auto& pair : m_weeklyScores)
    {
        WeeklyScore& weeklyScore = pair.second;
        weeklyScore.earning = 0.0f;
        weeklyScore.standing = 0;
        weeklyScore.newRp = finiteAlways(CalculateRpDecay(weeklyScore));
        weeklyScore.newRp = std::min(HonorMgr::MaximumRpAtLevel(weeklyScore.level), weeklyScore.newRp);
    }
}

// Decay as VMaNGOS's, without earnings; it never takes a player below the
// rank they have reached.
float HonorMaintenancer::CalculateRpDecay(WeeklyScore const& weeklyScore)
{
    float const decay = floor((sWorld.getConfig(CONFIG_FLOAT_RP_DECAY) * weeklyScore.oldRp) + 0.5f);
    float delta = -decay;
    if (delta < 0)
        delta = delta / 2;
    if (delta < -2500)
        delta = -2500;

    float newRp = weeklyScore.oldRp + delta;
    if (weeklyScore.highestRank > 1 + NEGATIVE_HONOR_RANK_COUNT)
    {
        uint8 const visualRank = std::min<uint8>(weeklyScore.highestRank - NEGATIVE_HONOR_RANK_COUNT, POSITIVE_HONOR_RANK_COUNT - 1);
        newRp = std::max(newRp, RankPointBounds[visualRank][0]);
    }
    return newRp;
}

void HonorMaintenancer::CreateCalculationReport()
{
    std::string timestamp = sLog.GetTimestampStr();
    std::string filename = "HCR_" + timestamp + ".txt";
    std::string path = sWorld.GetHonorPath() + filename;

    std::ofstream ofs;
    ofs.open(path.c_str());
    if (!ofs.is_open())
    {
        sLog.Out(LOG_BASIC, LOG_LVL_ERROR, "Can't create HCR file!");
        return;
    }

    ofs << "Honor rank point decay" << std::endl << std::endl;
    ofs << "Tracked players: " << m_weeklyScores.size() << std::endl << std::endl;

    for (auto const& pair : m_weeklyScores)
    {
        WeeklyScore const& ws = pair.second;
        ofs << "Guid: " << pair.first
            << ", HK: " << ws.hk
            << ", DK: " << ws.dk
            << ", CP: " << ws.cp
            << ", oldRp: " << ws.oldRp
            << ", newRp: " << ws.newRp
            << ", capRp: " << HonorMgr::MaximumRpAtLevel(ws.level) << std::endl;
    }

    ofs.close();
}

void HonorMaintenancer::SetCityRanks()
{
    // A direct transaction is needed to keep the clear-and-reassign sequence
    // ordered if CharacterDatabase.WorkerThreads is > 1
    if (!CharacterDatabase.BeginTransaction())
    {
        sLog.Out(LOG_BASIC, LOG_LVL_ERROR, "HonorMaintenancer::SetCityRanks: failed to start transaction.");
        return;
    }

    CharacterDatabase.Execute("UPDATE `characters` SET `extra_flags` = `extra_flags` & ~0x0400");

    std::map<uint8, std::pair<uint32, uint32>> highestStandingInRace =
    {
        {RACE_HUMAN, {0,0}},
        {RACE_ORC, {0,0}},
        {RACE_DWARF, {0,0}},
        {RACE_NIGHTELF, {0,0}},
        {RACE_UNDEAD, {0,0}},
        {RACE_TAUREN, {0,0}},
        {RACE_GNOME, {0,0}},
        {RACE_TROLL, {0,0}},
        {RACE_GOBLIN, {0,0}},
        {RACE_HIGH_ELF, {0,0}},
    };

    for (uint8 i = 1; i < MAX_RACES; ++i)
    {
        // TortoiseWoW: there is no standing; the most honorable kills last week count.
        std::unique_ptr<QueryResult> result = CharacterDatabase.PQuery("SELECT `guid`, `honor_last_week_hk` FROM `characters` WHERE `honor_last_week_hk` > 0 and `race` = %u ORDER BY `honor_last_week_hk` DESC LIMIT 1", i);

        if (result)
        {
            do
            {
                Field* fields = result->Fetch();
                uint32 guid = fields[0].GetUInt32();
                uint32 honorStanding = fields[1].GetUInt32();

                highestStandingInRace[i] = std::make_pair(guid, honorStanding);
            }
            while (result->NextRow());
        }
    }

    for (auto& standing : highestStandingInRace)
    {
        uint32 lowGuid = standing.second.first;

        if (lowGuid > 0)
            CharacterDatabase.PExecute("UPDATE `characters` SET `extra_flags` = `extra_flags` | 0x0400 WHERE `guid` = %u", standing.second.first);
    }

    CharacterDatabase.CommitTransactionDirect();
}

void HonorMaintenancer::FlushWeeklyQuests()
{
    CharacterDatabase.PExecute("DELETE FROM `character_queststatus` WHERE `quest` IN (%u, %u)", QUEST_DAILY_MOST_DK, QUEST_DAILY_MOST_HK);
}

uint32 HonorMgr::m_mostHkYesterdayGuid = 0;
uint32 HonorMgr::m_mostDkYesterdayGuid = 0;

void HonorMgr::LoadMostDkHkYesterdayPlayers()
{
    m_mostHkYesterdayGuid = 0;
    m_mostDkYesterdayGuid = 0;
    uint32 mostHk = 0;
    uint32 mostDk = 0;

    // kills per player on the last day with kills
    std::unique_ptr<QueryResult> result(CharacterDatabase.PQuery(
        "SELECT `guid`, `type`, COUNT(*) FROM `character_honor_cp` WHERE `type` IN (%u, %u) AND "
        "`date` = (SELECT MAX(`date`) FROM `character_honor_cp` WHERE `type` IN (%u, %u)) GROUP BY `guid`, `type` ORDER BY `guid`",
        HONORABLE, DISHONORABLE, HONORABLE, DISHONORABLE));
    if (result)
    {
        do
        {
            Field* fields = result->Fetch();
            uint32 guid = fields[0].GetUInt32();
            uint32 type = fields[1].GetUInt32();
            uint32 kills = fields[2].GetUInt32();
            if (type == HONORABLE && kills > mostHk)
            {
                mostHk = kills;
                m_mostHkYesterdayGuid = guid;
            }
            else if (type == DISHONORABLE && kills > mostDk)
            {
                mostDk = kills;
                m_mostDkYesterdayGuid = guid;
            }
        } while (result->NextRow());
    }

    sLog.Out(LOG_BASIC, LOG_LVL_MINIMAL, ">> Most honorable kills by %u, most dishonorable kills by %u", m_mostHkYesterdayGuid, m_mostDkYesterdayGuid);

    std::pair<uint32, uint32> const targets[] = { { QUEST_DAILY_MOST_HK, m_mostHkYesterdayGuid }, { QUEST_DAILY_MOST_DK, m_mostDkYesterdayGuid } };
    for (auto const& target : targets)
    {
        if (!target.second)
            continue;
        if (PlayerCacheData const* pData = sObjectMgr.GetPlayerDataByGUID(target.second))
            if (Quest* pQuest = const_cast<Quest*>(sObjectMgr.GetQuestTemplate(target.first)))
                pQuest->SetEndText("End " + pData->sName + "'s life.");
    }
}

void HonorMaintenancer::FlushRankPoints()
{
    // Use DirectExecute/DirectPExecute so data is committed before the next
    // maintenance period reads it back (when processing multiple outstanding
    // periods)
    CharacterDatabase.DirectExecute("UPDATE `characters` SET `honor_standing` = 0 WHERE `honor_standing` > 0");

    for (auto& pair : m_weeklyScores)
    {
        auto weeklyScore = pair.second;

        HonorRankInfo currentRank = HonorMgr::CalculateRank(weeklyScore.newRp);
        HonorRankInfo highestRank;
        HonorMgr::InitRankInfo(highestRank);
        highestRank.rank = weeklyScore.highestRank;
        HonorMgr::CalculateRankInfo(highestRank);

        if (currentRank.visualRank > 0 && (currentRank.visualRank > highestRank.visualRank))
            highestRank = currentRank;

        CharacterDatabase.DirectPExecute("UPDATE `characters` SET `honor_highest_rank` = %u, `honor_rank_points` = %.1f, `honor_standing` = %u, "
            "`honor_last_week_hk` = %u, `honor_stored_hk` = (`honor_stored_hk` + %u), `honor_stored_dk` = (`honor_stored_dk` + %u), `honor_last_week_cp` = %.1f WHERE `guid` = %u",
            highestRank.rank,
            finiteAlways(weeklyScore.newRp), weeklyScore.standing,
            weeklyScore.hk, weeklyScore.hk, weeklyScore.dk,
            finiteAlways(weeklyScore.cp), pair.first);
    }

    // Not includes weekend day, for correct view in honor tab for group "Yesterday"
    CharacterDatabase.DirectPExecute("DELETE FROM `character_honor_cp` WHERE `date` < %u", GetWeekEndDay());
}

void HonorMaintenancer::DoMaintenance()
{
    if (!m_markerToStart)
        return;

    // Process all outstanding maintenance periods in a single run, so the
    // server doesn't need multiple restarts to catch up
    uint32 const totalPeriods = (sWorld.GetGameDay() - m_nextMaintenanceDay) / 7 + 1;
    uint32 periodsProcessed = 0;
    while (m_markerToStart)
    {
        ++periodsProcessed;

        // Clear data from any previous iteration
        m_weeklyScores.clear();

        sLog.Out(LOG_HONOR, LOG_LVL_BASIC, "[MAINTENANCE] Honor maintenance starting (period %u/%u).",
            periodsProcessed, totalPeriods);

        sLog.Out(LOG_HONOR, LOG_LVL_BASIC, "[MAINTENANCE] Load weekly players scores.");
        LoadWeeklyScores();
        sLog.Out(LOG_HONOR, LOG_LVL_BASIC, "[MAINTENANCE] Decay rank points.");
        DecayRankPoints();
        sLog.Out(LOG_HONOR, LOG_LVL_BASIC, "[MAINTENANCE] Flush rank points.");
        FlushRankPoints();

        // After the flush: city titles go by last week's kills, which it writes.
        if (sWorld.getConfig(CONFIG_BOOL_ENABLE_CITY_PROTECTOR))
        {
            sLog.Out(LOG_HONOR, LOG_LVL_BASIC, "[MAINTENANCE] Assign city titles.");
            SetCityRanks();
        }
        sLog.Out(LOG_HONOR, LOG_LVL_BASIC, "[MAINTENANCE] Flush weekly quests.");
        FlushWeeklyQuests();

        CreateCalculationReport();

        sLog.Out(LOG_HONOR, LOG_LVL_BASIC, "[MAINTENANCE] Honor maintenance finished (period %u/%u).", periodsProcessed, totalPeriods);

        ToggleMaintenanceMarker();
        SetMaintenanceDays(GetNextMaintenanceDay());

        // Check if there are more outstanding periods to process
        if (sWorld.GetGameDay() >= m_nextMaintenanceDay)
            ToggleMaintenanceMarker(); // Set marker back to true for next iteration
    }

    if (periodsProcessed > 1)
        sLog.Out(LOG_HONOR, LOG_LVL_BASIC, "[MAINTENANCE] Processed %u outstanding honor maintenance periods.", periodsProcessed);
}

void HonorMaintenancer::CheckMaintenanceDay()
{
    if (sWorld.GetGameDay() >= m_nextMaintenanceDay && !m_markerToStart)
    {
        sLog.Out(LOG_BASIC, LOG_LVL_MINIMAL, "HonorMaintenancer: Server needs to be restarted to perform honor rank calculations.");

        // Restart 15 minutes after honor weekend by server time
        if (sWorld.getConfig(CONFIG_BOOL_AUTO_HONOR_RESTART))
            sWorld.ShutdownServ(900, SHUTDOWN_MASK_RESTART, RESTART_EXIT_CODE);

        ToggleMaintenanceMarker();

        // Schedule character database cleanup too.
        if (sWorld.getConfig(CONFIG_UINT32_CHARDB_CLEANUP_FLAGS))
            CharacterDatabase.DirectPExecute("UPDATE `saved_variables` SET `cleaning_flags` = (`cleaning_flags` | %u)", sWorld.getConfig(CONFIG_UINT32_CHARDB_CLEANUP_FLAGS));
    }
}

void HonorMaintenancer::ToggleMaintenanceMarker()
{
    m_markerToStart = !m_markerToStart;
    CharacterDatabase.DirectPExecute("INSERT INTO `saved_variables` (`key`, `honor_maintenance_marker`) VALUES (0, %u) "
        "ON DUPLICATE KEY UPDATE `honor_maintenance_marker` = %u", m_markerToStart, m_markerToStart);
}

void HonorMaintenancer::SetMaintenanceDays(uint32 last, uint32 next)
{
    m_lastMaintenanceDay = last;

    if (!next)
        m_nextMaintenanceDay = m_lastMaintenanceDay + 7;

    CharacterDatabase.DirectPExecute("INSERT INTO `saved_variables` (`key`, `honor_last_maintenance_day`, `honor_next_maintenance_day`) VALUES (0, %u, %u) "
        "ON DUPLICATE KEY UPDATE `honor_last_maintenance_day` = %u, `honor_next_maintenance_day` = %u",
        m_lastMaintenanceDay, m_nextMaintenanceDay, m_lastMaintenanceDay, m_nextMaintenanceDay);
}

void HonorMaintenancer::Initialize()
{
    sLog.Out(LOG_BASIC, LOG_LVL_MINIMAL, "Initialize Honor Maintenance system...");

    std::unique_ptr<QueryResult> result = CharacterDatabase.Query("SELECT `honor_last_maintenance_day`, `honor_next_maintenance_day`, `honor_maintenance_marker` FROM `saved_variables`");
    if (result)
    {
        Field* fields = result->Fetch();
        m_lastMaintenanceDay = fields[0].GetUInt32();
        m_nextMaintenanceDay = fields[1].GetUInt32();
        m_markerToStart = fields[2].GetBool();
    }

    if (!m_lastMaintenanceDay)
        SetMaintenanceDays(sWorld.GetLastMaintenanceDay());
}

void HonorMgr::ClearHonorData()
{
    m_honorCP.clear();
    m_totalHK = 0;
    m_totalDK = 0;
    m_storedHK = 0;
    m_storedDK = 0;
    m_standing = 0;
    m_lastWeekHK = 0;
    m_rankPoints = 0.0f;
    m_lastWeekCP = 0.0f;
    InitRankInfo(m_rank);
    InitRankInfo(m_highestRank);
}

void HonorMgr::Reset()
{
    if (!m_owner)
        return;

    ClearHonorData();

    // It will delete all honor cp from database imediatly
    CharacterDatabase.PExecute("DELETE FROM `character_honor_cp` WHERE `guid` = %u", m_owner->GetGUIDLow());
    SaveStoredData();

    Update();
}

void HonorMgr::ClearHonorCP()
{
    m_honorCP.clear();
}

void HonorMgr::Save()
{
    if (!m_owner)
        return;

    HonorCPMap tempCP;

    for (auto& honorCP : m_honorCP)
    {

        switch (honorCP.state)
        {
            case STATE_NEW:
                CharacterDatabase.PExecute("INSERT INTO `character_honor_cp` (`guid`, `victim_type`, `victim_id`, `cp`, `date`, `type`) "
                    " VALUES (%u, %u, %u, %.1f, %u, %u)", m_owner->GetGUIDLow(), honorCP.victimType, honorCP.victimId,
                    finiteAlways(honorCP.cp), honorCP.date, honorCP.type);
                honorCP.state = STATE_UNCHANGED;
                tempCP.push_back(honorCP);
                break;
            case STATE_UNCHANGED:
                tempCP.push_back(honorCP);
                break;
            default:
                break;
        }
    }

    m_honorCP.clear();
    m_honorCP = tempCP;
    tempCP.clear();
    SaveCurrency();

    // Static data, used for armory
    /*CharacterDatabase.PExecute("DELETE FROM `character_honor_static` WHERE `guid` = %u", m_owner->GetGUIDLow());
    std::ostringstream ss;
    ss << "INSERT INTO `character_honor_static` (`guid`, `hk`, `dk`, `today_hk`, `today_dk`, "
        "`yesterday_kills`, `yesterday_cp`, `thisWeek_kills`, `thisWeek_cp`, `lastWeek_kills`, `lastWeek_cp`) VALUES ("
        << m_owner->GetGUIDLow() << ", "
        << m_owner->GetUInt32Value(PLAYER_FIELD_LIFETIME_HONORBALE_KILLS) << ", "
        << m_owner->GetUInt32Value(PLAYER_FIELD_LIFETIME_DISHONORBALE_KILLS) << ", "
        << m_owner->GetUInt16Value(PLAYER_FIELD_SESSION_KILLS, 0) << ", "
        << m_owner->GetUInt16Value(PLAYER_FIELD_SESSION_KILLS, 1) << ", "
        << m_owner->GetUInt32Value(PLAYER_FIELD_YESTERDAY_KILLS) << ", "
        << m_owner->GetUInt32Value(PLAYER_FIELD_YESTERDAY_CONTRIBUTION) << ", "
        << m_owner->GetUInt32Value(PLAYER_FIELD_THIS_WEEK_KILLS) << ", "
        << m_owner->GetUInt32Value(PLAYER_FIELD_THIS_WEEK_CONTRIBUTION) << ", "
        << m_owner->GetUInt32Value(PLAYER_FIELD_LAST_WEEK_KILLS) << ", "
        << m_owner->GetUInt32Value(PLAYER_FIELD_LAST_WEEK_CONTRIBUTION) << ")";
    CharacterDatabase.Execute(ss.str().c_str());*/
}

void HonorMgr::SaveStoredData()
{
    if (!m_owner)
        return;

    CharacterDatabase.PExecute("UPDATE `characters` SET `honor_rank_points` = %.1f, `honor_standing` = %u, `honor_highest_rank` = %u, "
            "`honor_last_week_hk` = %u, `honor_last_week_cp` = %.1f, `honor_stored_hk` = %u, `honor_stored_dk` = %u WHERE `guid` = %u",
            finiteAlways(m_rankPoints), m_standing, m_highestRank.rank, m_lastWeekHK,
            finiteAlways(m_lastWeekCP), m_storedHK, m_storedDK, m_owner->GetGUIDLow());
}

void HonorMgr::Load(std::unique_ptr<QueryResult> result)
{
    if (result)
    {
        m_honorCP.clear();

        do
        {
            Field* fields = result->Fetch();

            HonorCP honorCP;
            honorCP.victimType = fields[0].GetUInt8();
            honorCP.victimId   = fields[1].GetUInt32();
            honorCP.cp         = fields[2].GetFloat();
            honorCP.date       = fields[3].GetUInt32();
            honorCP.type       = fields[4].GetUInt8();
            honorCP.state      = STATE_UNCHANGED;

            m_honorCP.push_back(honorCP);
        }
        while (result->NextRow());

        // result will be delete in character query holder later
    }
}

void HonorMgr::LoadCurrency(std::unique_ptr<QueryResult> result)
{
    // SELECT `honor`, `conquest`, `weekly_honor`, `week_begin_day` FROM `character_pvp_currency` WHERE `guid` = '%u'
    m_spendableHonor = 0;
    m_conquestPoints = 0;
    m_weeklySpendableHonor = 0;
    m_currencyWeekBeginDay = sHonorMaintenancer.GetWeekBeginDay();

    if (result)
    {
        Field* fields = result->Fetch();
        m_spendableHonor = fields[0].GetUInt32();
        m_conquestPoints = fields[1].GetUInt32();
        m_weeklySpendableHonor = fields[2].GetUInt32();
        m_currencyWeekBeginDay = fields[3].GetUInt32();
    }

    ResetCurrencyWeekIfNeeded();
}

void HonorMgr::SaveCurrency()
{
    if (!m_owner)
        return;

    ResetCurrencyWeekIfNeeded();
    CharacterDatabase.PExecute("REPLACE INTO `character_pvp_currency` (`guid`, `honor`, `conquest`, `weekly_honor`, `week_begin_day`) "
        "VALUES (%u, %u, %u, %u, %u)", m_owner->GetGUIDLow(), m_spendableHonor, m_conquestPoints, m_weeklySpendableHonor, m_currencyWeekBeginDay);
}

// The client's honor frame shows the spendable honor (TW_HONOR addon message).
void HonorMgr::SendHonorCurrencyUpdate() const
{
    if (m_owner)
        m_owner->SendAddonMessage("TW_HONOR", "S2C_HONOR_RESPONSE;" + std::to_string(m_spendableHonor));
}

// The weekly cap starts again with each honor week.
void HonorMgr::ResetCurrencyWeekIfNeeded()
{
    uint32 weekBeginDay = sHonorMaintenancer.GetWeekBeginDay();
    if (!weekBeginDay)
        weekBeginDay = sWorld.GetGameDay();

    if (m_currencyWeekBeginDay != weekBeginDay)
    {
        m_weeklySpendableHonor = 0;
        m_currencyWeekBeginDay = weekBeginDay;
    }
}

uint32 HonorMgr::AddSpendableHonor(uint32 amount)
{
    if (!amount)
        return 0;

    ResetCurrencyWeekIfNeeded();

    uint32 const weeklyHonorCap = sWorld.getConfig(CONFIG_UINT32_WEEKLY_HONOR_CAP);
    if (m_weeklySpendableHonor >= weeklyHonorCap)
        return 0;

    uint32 const amountToAdd = std::min(amount, weeklyHonorCap - m_weeklySpendableHonor);
    m_spendableHonor += amountToAdd;
    m_weeklySpendableHonor += amountToAdd;
    SendHonorCurrencyUpdate();
    return amountToAdd;
}

// Outside the weekly cap: GM changes and refunds.
uint32 HonorMgr::ModifySpendableHonor(int32 amount)
{
    ResetCurrencyWeekIfNeeded();

    if (amount > 0)
    {
        uint32 const amountToAdd = uint32(std::min<int64>(amount, int64(std::numeric_limits<uint32>::max() - m_spendableHonor)));
        m_spendableHonor += amountToAdd;
        SendHonorCurrencyUpdate();
        return amountToAdd;
    }

    if (amount == 0)
        return 0;

    uint32 const amountToRemove = uint32(std::min<int64>(m_spendableHonor, -int64(amount)));
    m_spendableHonor -= amountToRemove;
    SendHonorCurrencyUpdate();
    return amountToRemove;
}

bool HonorMgr::SpendSpendableHonor(uint32 amount)
{
    ResetCurrencyWeekIfNeeded();

    if (amount > m_spendableHonor)
        return false;

    m_spendableHonor -= amount;
    SendHonorCurrencyUpdate();
    return true;
}

bool HonorMgr::SpendConquestPoints(uint32 amount)
{
    if (amount > m_conquestPoints)
        return false;

    m_conquestPoints -= amount;
    return true;
}

bool HonorMgr::Add(float cp, uint8 type, Unit const* source)
{
    // Prevent give fake records to db with 0 honor
    if (!cp || !m_owner)
        return false;

    if (type != DISHONORABLE)
    {
        cp *= sWorld.getConfig(CONFIG_FLOAT_RATE_HONOR);
        if (cp <= 0.0f)
            return false;
    }

    // If not source, then give yourself
    Unit const* realSource = source;
    if (!source)
        source = m_owner;

    HonorCP honorCP;
    honorCP.date = sWorld.GetGameDay();
    honorCP.cp = cp;
    honorCP.victimId = (source->GetTypeId() == TYPEID_PLAYER ? source->GetGUIDLow() : source->GetEntry());
    honorCP.victimType = (source == m_owner ? 0 : source->GetTypeId());
    honorCP.type = type;
    honorCP.state = STATE_NEW;

    float honor = (type == DISHONORABLE) ? -cp : cp;

    // get IP if source is player
    std::string ip;
    if (Player const* victim = source->ToPlayer())
        ip = victim->GetSession()->GetRemoteAddress();

    bool plr = source->GetTypeId() == TYPEID_PLAYER;

    if (m_owner->GetMap()->IsBattleGround())
        sLog.Out(LOG_HONOR, LOG_LVL_BASIC, "[BATTLEGROUND]: Player %s (account: %u) got %f honor for type %u, source %s %s (IP: %s)",
            m_owner->GetSession()->GetPlayerName(), m_owner->GetSession()->GetAccountId(), honor, type, plr ? "player" : "unit", source->GetName(), ip.c_str());
    else
        sLog.Out(LOG_HONOR, LOG_LVL_BASIC, "[OPEN WORLD]: Player %s (account: %u) got %f honor for type %u, source %s %s (IP: %s)",
            m_owner->GetSession()->GetPlayerName(), m_owner->GetSession()->GetAccountId(), honor, type, plr ? "player" : "unit", source->GetName(), ip.c_str());

    // DK penalties are subtracted from your RP score immediately and are not
    // included in weekly adjustment. TortoiseWoW: honor earns rank points at
    // once, and is spendable currency up to the weekly cap; the record keeps
    // what was credited.
    if (type == DISHONORABLE)
        m_rankPoints -= cp;
    else
    {
        m_rankPoints = std::min(MaximumRpAtLevel(m_owner->GetLevel()), m_rankPoints + cp * HONOR_TO_RANK_POINTS);
        honor = float(AddSpendableHonor(uint32(std::max(1.0f, std::ceil(cp)))));
        honorCP.cp = honor;
    }

    m_honorCP.push_back(honorCP);

    if (honor != 0.0f)
        SendPVPCredit(realSource, honor);

    Update();
    return true;
}

void HonorMgr::Update()
{
    if (!m_owner)
        return;

    uint32 todayHK = 0;
    uint32 todayDK = 0;
    uint32 yesterdayKills = 0;
    uint32 thisWeekKills = 0;
    float yesterdayCP = 0.0f;
    float thisWeekCP = 0.0f;

    uint32 today = sWorld.GetGameDay();
    uint32 yesterday = today - 1;
    uint32 thisWeekBegin = sHonorMaintenancer.GetWeekBeginDay();

    m_totalDK = m_storedDK;
    m_totalHK = m_storedHK;

    for (auto& itr : m_honorCP)
    {
        if (itr.type == HONORABLE)
        {
            if (itr.date == today)
                ++todayHK;

            if (itr.date == yesterday)
                ++yesterdayKills;

            if (itr.date >= thisWeekBegin)
            {
                ++thisWeekKills;
                ++m_totalHK;
            }
        }

        if (itr.type != DISHONORABLE)
        {
            if (itr.date == yesterday)
                yesterdayCP += itr.cp;

            if (itr.date >= thisWeekBegin)
                thisWeekCP += itr.cp;
        }

        if (itr.type == DISHONORABLE)
        {
            if (itr.date == today)
                ++todayDK;

            ++m_totalDK;
        }
    }

    m_rank = CalculateRank(m_rankPoints, m_totalHK);
    if (m_rank.visualRank > 0 && (m_rank.visualRank > m_highestRank.visualRank))
        SetHighestRank(m_rank);

    // HIGHEST RANK
    m_owner->SetByteValue(PLAYER_FIELD_BYTES, PLAYER_FIELD_BYTES_OFFSET_HIGHEST_HONOR_RANK, m_highestRank.rank);
    // RANK (Patent). TortoiseWoW: a character can pay to hide it (and its bar).
    if (!m_owner->IsIgnoringTitles())
    {
        m_owner->SetByteValue(PLAYER_BYTES_3, PLAYER_BYTES_3_OFFSET_HONOR_RANK, m_rank.rank);

// World of Warcraft Client Patch 1.6.0 (2005-07-12)
// - There is now a progress bar on the Honor tab of your character window that displays how close you are to your next rank.
#if SUPPORTED_CLIENT_BUILD >= CLIENT_BUILD_1_6_1
        uint32 honorBar = uint32(m_rankPoints >= 0.0f ? m_rankPoints : -1 * m_rankPoints);
        // an empty or negative rank range gives an empty bar, not a division by zero
        float const rankRange = m_rank.maxRP - m_rank.minRP;
        honorBar = rankRange > 0.0f ? uint8(((honorBar - m_rank.minRP) / rankRange) * (m_rank.positive ? 255 : -255)) : 0;

        // PLAYER_FIELD_HONOR_BAR
        m_owner->SetByteValue(PLAYER_FIELD_BYTES2, PLAYER_FIELD_BYTES_2_OFFSET_HONOR_RANK_BAR, honorBar);
#endif
    }

    // TODAY
    m_owner->SetUInt16Value(PLAYER_FIELD_SESSION_KILLS, 0, todayHK);
    m_owner->SetUInt16Value(PLAYER_FIELD_SESSION_KILLS, 1, todayDK);

    // YESTERDAY
    m_owner->SetUInt32Value(PLAYER_FIELD_YESTERDAY_KILLS, yesterdayKills);
    m_owner->SetUInt32Value(PLAYER_FIELD_YESTERDAY_CONTRIBUTION, uint32(yesterdayCP > 0.0f ? yesterdayCP : 0.0f));

// World of Warcraft Client Patch 1.6.0 (2005-07-12)
// - There is a new "This Week" section of the Honor tab, which will display PvP accomplishments of the current week.
#if SUPPORTED_CLIENT_BUILD >= CLIENT_BUILD_1_6_1
    // THIS WEEK
    m_owner->SetUInt32Value(PLAYER_FIELD_THIS_WEEK_KILLS, thisWeekKills);
    m_owner->SetUInt32Value(PLAYER_FIELD_THIS_WEEK_CONTRIBUTION, uint32(thisWeekCP > 0.0f ? thisWeekCP : 0.0f));
#endif

    // LAST WEEK
    m_owner->SetUInt32Value(PLAYER_FIELD_LAST_WEEK_KILLS, m_lastWeekHK);
    m_owner->SetUInt32Value(PLAYER_FIELD_LAST_WEEK_CONTRIBUTION, uint32(m_lastWeekCP > 0.0f ? m_lastWeekCP : 0.0f));
    m_owner->SetUInt32Value(PLAYER_FIELD_LAST_WEEK_RANK, m_standing);

    // LIFE TIME
    m_owner->SetUInt32Value(PLAYER_FIELD_LIFETIME_HONORBALE_KILLS, m_totalHK);
    m_owner->SetUInt32Value(PLAYER_FIELD_LIFETIME_DISHONORBALE_KILLS, m_totalDK);
}

float HonorMgr::MaximumRpAtLevel(uint8 level)
{
    // TortoiseWoW's caps reach rank 14 at level 60.
    if (level <= 29)
        return 6500.0f;
    if (level >= 30 && level <= 35)
        return 7150.0f + 1380.0f * (level - 30);
    if (level >= 36 && level <= 39)
        return 14050.0f + 3156.25f * (level - 35);
    if (level >= 40 && level <= 43)
        return 26675.0f + 5806.25f * (level - 39);
    if (level >= 44 && level <= 52)
        return 49900.0f + 14300.0f * (level - 43);
    if (level >= 53 && level <= 60)
        return 178600.0f + 102675.0f * (level - 52);
    return 1000000.0f;
}

void HonorMgr::InitRankInfo(HonorRankInfo &prk)
{
    prk.positive = true;
    prk.rank = 0;
    prk.visualRank = 0;
    prk.maxRP = 2000.00f;
    prk.minRP = 0.00f;
}

uint32 HonorMgr::CalculateTotalKills(Unit* victim) const
{
    if (!victim)
        return 0;

    uint32 totalKills = 0;
    uint32 id = 0;
    uint32 today = sWorld.GetGameDay();
    uint8 victimType = victim->GetTypeId();

    switch (victimType)
    {
        case TYPEID_PLAYER:
            id = ((Player*)victim)->GetGUIDLow();
            break;
        case TYPEID_UNIT:
            id = victim->GetEntry();
            break;
        default:
            return 0;
    }

    for (auto& honorCP : m_honorCP)
        if (honorCP.victimType == victimType && honorCP.victimId == id && honorCP.date == today)
            totalKills++;

    return totalKills;
}

void HonorMgr::CalculateRankInfo(HonorRankInfo& prk)
{
    if (prk.rank == 0)
    {
        InitRankInfo(prk);
        return;
    }

    prk.visualRank = prk.rank > NEGATIVE_HONOR_RANK_COUNT ? prk.rank - NEGATIVE_HONOR_RANK_COUNT : prk.rank * -1;

    if (prk.positive && prk.visualRank > 0)
    {
        uint8 const visualRank = std::min<uint8>(prk.visualRank, POSITIVE_HONOR_RANK_COUNT - 1);
        prk.minRP = RankPointBounds[visualRank][0];
        prk.maxRP = RankPointBounds[visualRank][1];
        return;
    }

    int8 rank = prk.rank - NEGATIVE_HONOR_RANK_COUNT;
    prk.maxRP = (rank) * 5000.00f;
    if (prk.maxRP < 0) // in negative rank case
        prk.maxRP *= -1;
    prk.minRP = prk.maxRP > 5000.0f ? prk.maxRP  - 5000.00f : 2000.00f;
}

HonorRankInfo HonorMgr::CalculateRank(float rankPoints, uint32 /*totalHK*/)
{
    HonorRankInfo prk;
    InitRankInfo(prk);

    // rank none
    if (rankPoints == 0)
        return prk;

    prk.positive = rankPoints > 0;
    if (!prk.positive)
    {
        rankPoints *= -1;

        if (rankPoints < 2000.00f)
            prk.rank = NEGATIVE_HONOR_RANK_COUNT;
        else if (rankPoints > (NEGATIVE_HONOR_RANK_COUNT - 1) * 5000.00f)
            prk.rank = 1;
        else
            prk.rank = NEGATIVE_HONOR_RANK_COUNT - (uint32(rankPoints / 5000.00f) + 1);

        CalculateRankInfo(prk);
        return prk;
    }

    prk.rank = HONOR_RANK_COUNT - 1;
    for (uint8 visualRank = 1; visualRank < POSITIVE_HONOR_RANK_COUNT; ++visualRank)
    {
        if (rankPoints < RankPointBounds[visualRank][1])
        {
            prk.rank = NEGATIVE_HONOR_RANK_COUNT + visualRank;
            break;
        }
    }

    CalculateRankInfo(prk);
    return prk;
}

float HonorMgr::DishonorableKillPoints(uint8 level)
{
    float result = 10.0f;
    if (level >= 30 && level <= 35)
        result = result + 1.5f * (level - 29);
    if (level >= 36 && level <= 41)
        result = result + 9 + 2 * (level - 35);
    if (level >= 42 && level <= 50)
        result = result + 21 + 3.2f * (level - 41);
    if (level >= 51)
        result = result + 50 + 4 * (level - 50);
    if (result > 100)
        return 100.0f;
    else
        return result;
}

float HonorMgr::HonorableKillPoints(Player* killer, Player* victim, uint32 groupSize)
{
    if (!killer || !victim || !groupSize)
        return 0.0;

    uint32 totalKills = killer->GetHonorMgr().CalculateTotalKills(victim);
    // visualRank is int8 and runs [-4..14]: the four dishonorable ranks are
    // stored as negatives (HonorMgr.cpp:1050, prk.rank * -1). Widening that
    // to uint32 turned -1 into 4294967295, and GetHonorGain feeds the rank
    // to exp(0.05331 * rank), which overflows to +inf. int32(inf) is
    // INT_MIN, so Player::RewardHonor saw rewPoints < 0, took its
    // `rewPoints > 0` branch and threw the kill away - logging
    // "HONOR GIVEN -2147483648 NEGATIVE" instead of paying out. A victim at
    // or below rank 0 counts as rank 0: exp(0) = 1, so base honor, never a
    // bonus and never nothing.
    int8 rawVictimRank = victim->GetHonorMgr().GetRank().visualRank;
    uint32 victimRank = rawVictimRank > 0 ? uint32(rawVictimRank) : 0;
    uint8 killerLevel = killer->GetLevel();
    uint8 victimLevel = victim->GetLevel();

    return MaNGOS::Honor::GetHonorGain(killerLevel, victimLevel, victimRank, totalKills, groupSize);
}

void HonorMgr::SendPVPCredit(Unit const* victim, float honor)
{
    if (!m_owner)
        return;

    auto packet = std::make_unique<WorldPackets::Misc::PvpCredit>();
    packet->honor = static_cast<int32>(honor);

    if (victim)
    {
        packet->victimGuid = victim->GetObjectGuid();

        // Never display just "HK:" without rank name (see below)
        int32 const minimumRank = (HONOR_RANK_COUNT - POSITIVE_HONOR_RANK_COUNT) + 1; // "Scout"

        if (victim->IsCreature())
        {
            // other creatures that give honor show the lowest rank
            packet->victimRank = victim->ToCreature()->IsRacialLeader() ? 19 : minimumRank;
        }
        else if (victim->IsPlayer())
        {
            // Never display just "HK:" without rank name.
            // When killing a player with no rank,
            // we need to send first rank instead.
            // https://youtu.be/hef06Cs6Q34?t=191
            // New classic client does this on its own.
            int32 rank = victim->ToPlayer()->GetHonorMgr().GetRank().rank;
            if (!rank)
                rank = minimumRank;
            packet->victimRank = rank;
        }
    }

    m_owner->GetSession()->SendPacket(std::move(packet));
}
