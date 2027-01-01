/*
 * Copyright (C) 2026 Turtle WoW
 *
 * This program is free software; you can redistribute it and/or modify
 * it under the terms of the GNU General Public License as published by
 * the Free Software Foundation; either version 2 of the License, or
 * (at your option) any later version.
 */

#ifndef MANGOS_WEEKLY_QUEST_ROTATION_H
#define MANGOS_WEEKLY_QUEST_ROTATION_H

#include "Common.h"
#include "WeeklyRotationDraw.h"

#include <functional>
#include <string>
#include <vector>

class WeeklyQuestRotation
{
public:
    struct Definition
    {
        std::string name;
        std::vector<uint32> givers;
        std::function<bool(uint32)> owns;
        std::function<std::vector<uint32>(uint64)> draw;
    };

    static void Register(Definition definition);
    static void Update();
    static std::vector<uint32> Current(std::string const& name);
};

#endif
