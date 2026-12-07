/*
 * TortoiseWoW daily quests, ported from TortoiseWoW.
 */

#include "DailyQuestHandler.h"
#include "Database/DatabaseEnv.h"
#include "ObjectMgr.h"
#include "Player.h"
#include "QuestDef.h"
#include "World.h"
#include "WorldSession.h"
#include "Log.h"

#include <sstream>

DailyQuestHandler sDailyQuestHandler;

void DailyQuestHandler::LoadFromDB(bool quests)
{
    if (std::unique_ptr<QueryResult> result{ WorldDatabase.Query("SELECT `nextResetTime` FROM `daily_quest_timer` LIMIT 1") })
        m_nextResetTime = time_t(result->Fetch()[0].GetUInt64());

    if (!quests)
        return;

    m_questIds.clear();
    for (auto const& itr : sObjectMgr.GetQuestTemplates())
        if (itr.second->HasSpecialFlag(QUEST_SPECIAL_FLAG_DAILY))
            m_questIds.push_back(itr.first);

    sLog.Out(LOG_BASIC, LOG_LVL_MINIMAL, ">> Loaded %u daily quests", uint32(m_questIds.size()));
}

void DailyQuestHandler::Update(uint32 diff)
{
    if (m_checkTimer > diff)
    {
        m_checkTimer -= diff;
        return;
    }
    m_checkTimer = CheckInterval;

    if (time(nullptr) >= m_nextResetTime)
        Reset();
}

void DailyQuestHandler::Reset()
{
    if (!m_questIds.empty())
    {
        for (auto const& sessionPair : sWorld.GetAllSessions())
        {
            Player* player = sessionPair.second->GetPlayer();
            if (!player || !player->IsInWorld())
                continue;

            // Only a daily that was handed in starts over. A finished one
            // that still waits in the quest log keeps its progress and items.
            QuestStatusMap& statusMap = player->GetQuestStatusMap();
            for (uint32 questId : m_questIds)
            {
                auto itr = statusMap.find(questId);
                if (itr == statusMap.end() || itr->second.m_status != QUEST_STATUS_COMPLETE || !itr->second.m_rewarded)
                    continue;

                // not started again; saved at the next save
                player->SetQuestStatus(questId, QUEST_STATUS_NONE);
                itr->second.m_rewarded = false;
            }
        }

        // offline characters
        std::ostringstream ss;
        ss << "DELETE FROM `character_queststatus` WHERE `status` = " << uint32(QUEST_STATUS_COMPLETE) << " AND `rewarded` = 1 AND `quest` IN (";
        for (size_t i = 0; i < m_questIds.size(); ++i)
            ss << (i ? "," : "") << m_questIds[i];
        ss << ")";
        CharacterDatabase.Execute(ss.str().c_str());
    }

    // next reset at the coming midnight
    WorldDatabase.DirectExecute("UPDATE `daily_quest_timer` SET `nextResetTime` = UNIX_TIMESTAMP(CURDATE() + INTERVAL 1 DAY)");
    LoadFromDB(false);
    sLog.Out(LOG_BASIC, LOG_LVL_MINIMAL, "Daily quests reset, next reset at %u", uint32(m_nextResetTime));
}
