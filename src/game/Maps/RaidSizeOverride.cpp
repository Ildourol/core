#include "RaidSizeOverride.h"

#include "Config/Config.h"
#include "Creature.h"
#include "Log.h"
#include "Map.h"

#include <algorithm>
#include <cstdlib>
#include <sstream>
#include <string>

RaidSizeOverride& RaidSizeOverride::Instance()
{
    static RaidSizeOverride instance;
    return instance;
}

void RaidSizeOverride::LoadFromConfig()
{
    Clear();
    if (!sConfig.GetBoolDefault("RaidSizeOverride.Enable", false))
        return;

    std::string const raw = sConfig.GetStringDefault("RaidSizeOverride.Maps", "");
    std::stringstream ss(raw);
    std::string token;
    while (std::getline(ss, token, ','))
    {
        // Format: mapId:originalMaxPlayers:maxPlayers:healthMultiplier
        std::stringstream entryStream(token);
        std::string part;
        std::string parts[4];
        int count = 0;
        while (std::getline(entryStream, part, ':') && count < 4)
            parts[count++] = part;

        if (count != 4)
        {
            if (!token.empty())
                sLog.Out(LOG_BASIC, LOG_LVL_ERROR, "RaidSizeOverride: invalid entry '%s' (expected mapId:origMax:newMax:hpMult).", token.c_str());
            continue;
        }

        uint32 const mapId = static_cast<uint32>(std::strtoul(parts[0].c_str(), nullptr, 10));
        uint32 const origMax = static_cast<uint32>(std::strtoul(parts[1].c_str(), nullptr, 10));
        uint32 const newMax = static_cast<uint32>(std::strtoul(parts[2].c_str(), nullptr, 10));
        float const hpMult = static_cast<float>(std::strtod(parts[3].c_str(), nullptr));
        if (!mapId || !newMax || hpMult <= 0.0f)
        {
            sLog.Out(LOG_BASIC, LOG_LVL_ERROR, "RaidSizeOverride: ignoring invalid values in '%s'.", token.c_str());
            continue;
        }

        Register(mapId, origMax, newMax, hpMult);
        sLog.Out(LOG_BASIC, LOG_LVL_MINIMAL, "RaidSizeOverride: map %u capped %u -> %u (hp x%.3f).",
            mapId, origMax, newMax, hpMult);
    }
}

void RaidSizeOverride::Register(uint32 mapId, uint32 originalMaxPlayers, uint32 maxPlayers, float healthMultiplier)
{
    m_entries[mapId] = Entry{ originalMaxPlayers, maxPlayers, healthMultiplier };
}

void RaidSizeOverride::Clear()
{
    m_entries.clear();
}

RaidSizeOverride::Entry const* RaidSizeOverride::Find(uint32 mapId) const
{
    if (m_entries.empty())
        return nullptr;

    auto itr = m_entries.find(mapId);
    return itr != m_entries.end() ? &itr->second : nullptr;
}

bool RaidSizeOverride::IsReduced(Map const* map) const
{
    return map && IsReduced(map->GetId());
}

uint32 RaidSizeOverride::ScaleCreatureHealth(Creature const* creature, uint32 health) const
{
    if (m_entries.empty() || !creature)
        return health;

    if (creature->IsPet() || creature->IsTotem())
        return health;

    Map const* map = creature->FindMap();
    if (!map)
        return health;

    Entry const* entry = Find(map->GetId());
    if (!entry)
        return health;

    return std::max<uint32>(1, static_cast<uint32>(health * static_cast<double>(entry->healthMultiplier)));
}
