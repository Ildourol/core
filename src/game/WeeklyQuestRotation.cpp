/*
 * Copyright (C) 2026 Turtle WoW
 *
 * This program is free software; you can redistribute it and/or modify
 * it under the terms of the GNU General Public License as published by
 * the Free Software Foundation; either version 2 of the License, or
 * (at your option) any later version.
 */

#include "WeeklyQuestRotation.h"

#include "Camera.h"
#include "Log.h"
#include "ObjectMgr.h"
#include "Player.h"
#include "WeeklyQuestLedger.h"
#include "World.h"
#include "WorldSession.h"

#include <algorithm>
#include <list>

namespace
{
    struct Rotation
    {
        explicit Rotation(WeeklyQuestRotation::Definition def)
            : definition(std::move(def)), period(0) {}

        WeeklyQuestRotation::Definition definition;
        uint64 period;
        std::vector<uint32> current;
    };

    std::list<Rotation>& Rotations()
    {
        static std::list<Rotation> rotations;
        return rotations;
    }

    bool Offered(QuestRelationsMap& relations, uint32 giver, uint32 quest)
    {
        auto const range = relations.equal_range(giver);
        for (auto it = range.first; it != range.second; ++it)
            if (it->second == quest)
                return true;
        return false;
    }

    void Rotate(Rotation& rotation, uint64 period)
    {
        WeeklyQuestRotation::Definition const& definition = rotation.definition;
        QuestRelationsMap& relations = sObjectMgr.GetCreatureQuestRelationsMap();
        bool restore = false;
        if (period == rotation.period)
        {
            for (uint32 giver : definition.givers)
                for (uint32 quest : rotation.current)
                    restore = restore || (quest && !Offered(relations, giver, quest));
            if (!restore)
                return;
        }
        else
            rotation.current = definition.draw(WeeklyRotation::WeekIndex(period));

        for (uint32 giver : definition.givers)
        {
            auto range = relations.equal_range(giver);
            for (auto it = range.first; it != range.second; )
                if (definition.owns(it->second))
                    it = relations.erase(it);
                else
                    ++it;
            for (uint32 quest : rotation.current)
                if (quest)
                    relations.emplace(giver, quest);
        }

        rotation.period = period;
        for (auto const& session : sWorld.GetAllSessions())
            if (session.second)
                if (Player* player = session.second->GetPlayer())
                    if (player->IsInWorld())
                        player->GetCamera().UpdateVisibilityForOwner();

        std::string quests;
        for (uint32 quest : rotation.current)
            quests += (quests.empty() ? "" : " / ") + std::to_string(quest);

        sLog.Out(LOG_BASIC, LOG_LVL_MINIMAL, "Weekly quest rotation %s: %s (period " UI64FMTD ")%s",
            definition.name.c_str(), quests.c_str(), period, restore ? ", restored after a reload" : "");
    }
}

void WeeklyQuestRotation::Register(Definition definition)
{
    std::list<Rotation>& rotations = Rotations();
    auto const known = std::find_if(rotations.begin(), rotations.end(),
        [&definition](Rotation const& rotation) { return rotation.definition.name == definition.name; });
    if (known != rotations.end())
        *known = Rotation(std::move(definition));
    else
        rotations.emplace_back(std::move(definition));
}

void WeeklyQuestRotation::Update()
{
    std::list<Rotation>& rotations = Rotations();
    if (rotations.empty())
        return;
    uint64 const period = WeeklyQuestLedger::GetCurrentPeriod(sWorld.GetGameTime());
    if (!period)
        return;
    for (Rotation& rotation : rotations)
        Rotate(rotation, period);
}

std::vector<uint32> WeeklyQuestRotation::Current(std::string const& name)
{
    for (Rotation const& rotation : Rotations())
        if (rotation.definition.name == name)
            return rotation.current;
    return {};
}
