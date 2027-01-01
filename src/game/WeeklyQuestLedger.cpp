/*
 * Copyright (C) 2026 Turtle WoW
 *
 * This program is free software; you can redistribute it and/or modify
 * it under the terms of the GNU General Public License as published by
 * the Free Software Foundation; either version 2 of the License, or
 * (at your option) any later version.
 */

#include "WeeklyQuestLedger.h"

#include "Database/DatabaseEnv.h"
#include "WeeklyResetSchedule.h"
#include "World.h"

uint64 WeeklyQuestLedger::GetCurrentPeriod(time_t now)
{
    WeeklyResetSchedule schedule(
        sWorld.getConfig(CONFIG_UINT32_MAINTENANCE_DAY),
        sWorld.getConfig(CONFIG_UINT32_INSTANCE_RESET_TIME_HOUR));
    return schedule.CurrentPeriodId(now);
}

bool WeeklyQuestLedger::RecordCompletion(uint32 guid, uint32 quest, uint64 period)
{
    if (!guid || !quest || !period)
        return false;

    return CharacterDatabase.DirectPExecute(
        "INSERT INTO `character_weekly_quest` (`guid`, `quest`, `completed_period`) VALUES (%u, %u, " UI64FMTD ") "
        "ON DUPLICATE KEY UPDATE `completed_period` = IF(`completed_period` <> VALUES(`completed_period`), VALUES(`completed_period`), `completed_period`)",
        guid, quest, uint64(period));
}
