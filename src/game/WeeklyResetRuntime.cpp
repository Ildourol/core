/*
 * Copyright (C) 2026 Turtle WoW
 *
 * This program is free software; you can redistribute it and/or modify
 * it under the terms of the GNU General Public License as published by
 * the Free Software Foundation; either version 2 of the License, or
 * (at your option) any later version.
 */

#include "WeeklyResetSchedule.h"

#include "Log.h"
#include "ScriptObjects.h"
#include "WeeklyQuestRotation.h"
#include "World.h"

#include <cstdio>

namespace
{
    char const* BoundaryText(time_t timestamp, std::tm& local, char (&buffer)[32])
    {
#ifdef _WIN32
        localtime_s(&local, &timestamp);
#else
        localtime_r(&timestamp, &local);
#endif
        std::snprintf(buffer, sizeof(buffer), "%04d-%02d-%02d %02d:%02d:%02d",
            local.tm_year + 1900, local.tm_mon + 1, local.tm_mday,
            local.tm_hour, local.tm_min, local.tm_sec);
        return buffer;
    }

    class WeeklyResetRuntimeScript final : public WorldScript
    {
    public:
        WeeklyResetRuntimeScript()
            : WorldScript("WeeklyResetRuntimeScript", { WORLDHOOK_ON_AFTER_CONFIG_LOAD, WORLDHOOK_ON_STARTUP, WORLDHOOK_ON_UPDATE }) {}

        void OnAfterConfigLoad(bool /*reload*/) override
        {
            Configure();
        }

        void OnStartup() override
        {
            Configure();
            m_started = true;
            Observe();
            WeeklyQuestRotation::Update();
        }

        void OnUpdate(uint32 diff) override
        {
            if (!m_started)
                return;

            WeeklyQuestRotation::Update();

            if (m_checkTimer > diff)
            {
                m_checkTimer -= diff;
                return;
            }

            m_checkTimer = 60 * IN_MILLISECONDS;
            Observe();
        }

    private:
        void Configure()
        {
            uint32 const resetDay = sWorld.getConfig(CONFIG_UINT32_MAINTENANCE_DAY);
            uint32 const resetHour = sWorld.getConfig(CONFIG_UINT32_INSTANCE_RESET_TIME_HOUR);
            if (!m_observer.Configure(resetDay, resetHour))
            {
                sLog.Out(LOG_BASIC, LOG_LVL_ERROR, "Weekly quest schedule disabled: reset day %u and hour %u are invalid (expected day 0-6 and hour 0-23).", resetDay, resetHour);
                return;
            }

            sLog.Out(LOG_BASIC, LOG_LVL_MINIMAL, "Weekly quest schedule configured for day %u at %02u:00 server local time.", resetDay, resetHour);
        }

        void Observe()
        {
            m_observer.Observe(sWorld.GetGameTime(), [](WeeklyResetSchedule::Period const& period, bool startup)
            {
                char currentText[32] = {};
                char nextText[32] = {};
                std::tm currentLocal{};
                std::tm nextLocal{};
                BoundaryText(period.current, currentLocal, currentText);
                BoundaryText(period.next, nextLocal, nextText);

                sLog.Out(LOG_BASIC, LOG_LVL_MINIMAL, "Weekly quest period " UI64FMTD " observed%s (boundary %s; next boundary %s).",
                    period.Id(), startup ? " at startup" : " after boundary",
                    currentText, nextText);
            });
        }

        WeeklyResetObserver m_observer;
        uint32 m_checkTimer = 0;
        bool m_started = false;
    };
}

// Called from ScriptLoader.cpp so the static game library keeps this script registered.
void AddWeeklyResetRuntimeScript()
{
    new WeeklyResetRuntimeScript();
}
