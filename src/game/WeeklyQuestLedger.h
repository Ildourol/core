/*
 * Copyright (C) 2026 Turtle WoW
 *
 * This program is free software; you can redistribute it and/or modify
 * it under the terms of the GNU General Public License as published by
 * the Free Software Foundation; either version 2 of the License, or
 * (at your option) any later version.
 */

#ifndef MANGOS_WEEKLY_QUEST_LEDGER_H
#define MANGOS_WEEKLY_QUEST_LEDGER_H

#include "Common.h"

#include <ctime>

class WeeklyQuestLedger
{
public:
    static uint64 GetCurrentPeriod(time_t now);
    static bool RecordCompletion(uint32 guid, uint32 quest, uint64 period);
};

#endif
