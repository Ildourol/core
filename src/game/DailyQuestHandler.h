/*
 * TortoiseWoW daily quests: quests with SpecialFlags 4 can be done again after
 * the daily reset at midnight (server time). The next reset time is kept in
 * the world table `daily_quest_timer`.
 */

#ifndef MANGOS_DAILY_QUEST_HANDLER_H
#define MANGOS_DAILY_QUEST_HANDLER_H

#include "Common.h"

#include <ctime>
#include <vector>

class DailyQuestHandler
{
    public:
        void LoadFromDB(bool quests);
        void Update(uint32 diff);

    private:
        void Reset();

        static constexpr uint32 CheckInterval = 60 * IN_MILLISECONDS;

        time_t m_nextResetTime = 0;
        uint32 m_checkTimer = CheckInterval;
        std::vector<uint32> m_questIds;
};

extern DailyQuestHandler sDailyQuestHandler;

#endif
